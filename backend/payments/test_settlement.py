"""Deferred tests. Real network access is forbidden throughout these fixtures."""
import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from secrets import token_hex
from threading import Barrier
from unittest import skipUnless
from unittest.mock import Mock, patch

from django.core.exceptions import ValidationError
from django.db import connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from inventory.models import StockReservation
from orders import services as orders
from orders.tests import Fixtures
from . import settlement, webhooks
from .gateways.base import GatewayOrder, GatewayPayment
from .gateways.exceptions import GatewayError
from .models import Payment, PaymentAttempt, PaymentWebhookEvent
from .services import PaymentError


# Online Fixtures
class OnlineFixtures(Fixtures):
    url = "/api/v1/payments/webhooks/razorpay/"

    def setUp(self):
        super().setUp()
        self.secret, self.old = token_hex(32), token_hex(32)
        self.enterContext(self.settings(
            RAZORPAY_WEBHOOK_SECRET=self.secret, RAZORPAY_PREVIOUS_WEBHOOK_SECRET=self.old,
            RAZORPAY_ACCOUNT_ID="acc_Fixture", RAZORPAY_MODE="test", PAYMENTS_ONLINE_ENABLED=False,
        ))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("Network disabled")))
        self.order = self.historical_order(payment_method="ONLINE")
        amount = int(self.order.grand_total * 100)
        self.payment = Payment(order=self.order, method="ONLINE", amount=self.order.grand_total,
                               amount_minor=amount, currency=self.order.currency, gateway="razorpay",
                               gateway_mode="TEST", expires_at=self.order.payment_expires_at,
                               gateway_order_state="CREATED", gateway_order_id="order_Abc",
                               gateway_receipt="fixture")
        self.payment._save_financial_state()
        gateway = self.gateway = Mock(mode="TEST")
        gateway.name = "razorpay"
        gateway.verify_signature.return_value = True
        gateway.fetch_payment.return_value = GatewayPayment("pay_One", "order_Abc", amount, "INR",
                                                            "CAPTURED", True, 0)
        gateway.fetch_order.return_value = GatewayOrder("order_Abc", amount, "INR", "fixture", "PAID", amount, 0)
        for module in (settlement, webhooks):
            self.enterContext(patch.object(module, "get_verification_gateway", return_value=gateway))

    def verify(self, **changes):
        params = dict(order=self.order, actor=self.customer, reported_order_id="order_Abc",
                      payment_id="pay_One", signature=token_hex(32))
        return settlement.verify_payment(**{**params, **changes})

    def body(self, kind="payment.captured", account="acc_Fixture"):
        entity = dict(entity="payment", id="pay_One", order_id="order_Abc", currency="INR",
                      captured=True, amount=self.payment.amount_minor, email="excluded@example.invalid")
        return json.dumps(dict(event=kind, account_id=account,
                               payload=dict(payment=dict(entity=entity), order=dict(entity={"id": "order_Abc"})))).encode()

    def post(self, body=None, key=None, event="evt_one", signature=None):
        body = body or self.body()
        digest = hmac.new((key or self.secret).encode(), body, hashlib.sha256).hexdigest()
        return self.client.post(self.url, data=body, content_type="application/json",
                                HTTP_X_RAZORPAY_SIGNATURE=signature or digest,
                                HTTP_X_RAZORPAY_EVENT_ID=event)

    def assert_paid_once(self):
        self.order.refresh_from_db()
        self.payment.refresh_from_db()
        self.assertEqual((self.order.status, self.order.payment_status), ("CONFIRMED", "PAID"))
        self.assertEqual(self.payment.captured_amount, self.order.grand_total)
        self.assertEqual(PaymentAttempt.objects.filter(is_settlement=True).count(), 1)
        self.assertEqual(StockReservation.objects.get().status, "CONSUMED")
        self.assertEqual(self.order.status_history.filter(new_status="CONFIRMED").count(), 1)


# Postgres Flush Mixin
class _PostgresFlushMixin:
    """Allow TransactionTestCase teardown on PostgreSQL without weakening triggers."""

    def _fixture_teardown(self):
        if connection.vendor != "postgresql":
            return super()._fixture_teardown()
        with connection.cursor() as cur:
            cur.execute("""
                SELECT tablename FROM pg_tables
                WHERE schemaname = 'public' AND tablename NOT LIKE 'django_%'
            """)
            tables = [row[0] for row in cur.fetchall()]
            if tables:
                cur.execute("SET session_replication_role = 'replica'")
                try:
                    joined = ", ".join(f'public."{t}"' for t in tables)
                    cur.execute(f"TRUNCATE TABLE {joined} CASCADE")
                finally:
                    cur.execute("SET session_replication_role = 'origin'")


# Trusted Settlement Tests
class TrustedSettlementTests(_PostgresFlushMixin, OnlineFixtures, TransactionTestCase):
    def test_raw_bytes_signature_and_account(self):
        signature = hmac.new(self.secret.encode(), self.body(), hashlib.sha256).hexdigest()
        self.assertEqual(self.post(self.body() + b" ", signature=signature).status_code, 401)
        self.assertEqual(self.post(self.body(account="acc_Other")).status_code, 403)
        self.assertEqual(self.post(b"{").status_code, 400)
        self.assertEqual(self.post(event="").status_code, 400)
        with self.settings(RAZORPAY_WEBHOOK_SECRET=""):
            self.assertEqual(self.post().status_code, 503)
        with self.settings(RAZORPAY_MODE="live"):
            self.assertEqual(self.post().status_code, 503)
        self.assertFalse(PaymentWebhookEvent.objects.exists())

    def test_secret_rotation_idempotency_and_minimization(self):
        self.assertEqual(self.post(key=self.old).status_code, 200)
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.post(self.body("payment.failed")).status_code, 409)
        row = PaymentWebhookEvent.objects.get()
        self.assertEqual(row.status, "RECEIVED")
        self.assertEqual(set(row.event_data), {"currency", "amount_minor", "captured"})
        self.assertFalse(PaymentAttempt.objects.exists())
        self.gateway.fetch_payment.assert_not_called()

    def test_webhook_and_callback_deduplicate(self):
        self.assertEqual(self.post().status_code, 200)
        self.assertTrue(webhooks.process_next_event())
        self.verify()
        self.post(self.body("order.paid"), event="evt_two")
        self.assertTrue(webhooks.process_next_event())
        self.assertFalse(webhooks.process_next_event())
        self.assertEqual(PaymentWebhookEvent.objects.filter(status="PROCESSED").count(), 2)
        self.assertEqual(PaymentAttempt.objects.count(), 1)
        self.assert_paid_once()
        self.assertEqual(orders.process_order(order=self.order, actor=self.actor).status, "PROCESSING")

    def test_signature_or_ownership_failure_never_fetches(self):
        with self.assertRaises(PaymentError):
            self.verify(actor=self.actor)
        self.gateway.verify_signature.return_value = False
        with self.assertRaises(PaymentError):
            self.verify()
        self.gateway.fetch_payment.assert_not_called()

    def test_pending_authorization_then_capture_and_stale_failure(self):
        captured = self.gateway.fetch_payment.return_value
        self.gateway.fetch_payment.return_value = replace(captured, status="AUTHORIZED", captured=False)
        self.assertFalse(self.verify().is_settlement)
        self.assertEqual(StockReservation.objects.get().status, "ACTIVE")
        self.gateway.fetch_payment.return_value = captured
        self.verify()
        self.gateway.fetch_payment.return_value = replace(captured, status="FAILED", captured=False)
        self.verify()
        self.assert_paid_once()

    def test_mismatched_amount_never_allocates(self):
        self.gateway.fetch_payment.return_value = replace(self.gateway.fetch_payment.return_value, amount_minor=123)
        row = self.verify()
        self.assertTrue(row.reconciliation_required)
        self.assertFalse(row.is_settlement)
        self.assertEqual(row.observed_amount_minor, 123)
        self.assertEqual(StockReservation.objects.get().status, "ACTIVE")

    def test_wrong_order_and_paid_status(self):
        remote = self.gateway.fetch_payment.return_value
        self.gateway.fetch_payment.return_value = replace(remote, order_id="order_Other")
        with self.assertRaises(PaymentError):
            self.verify()
        self.gateway.fetch_payment.return_value = remote
        self.gateway.fetch_order.return_value = replace(self.gateway.fetch_order.return_value, receipt="other")
        self.assertTrue(self.verify().reconciliation_required)
        self.assertFalse(PaymentAttempt.objects.filter(is_settlement=True).exists())

    def test_refund_prevents_fulfillment(self):
        self.gateway.fetch_payment.return_value = replace(self.gateway.fetch_payment.return_value, refunded_minor=100)
        self.assertTrue(self.verify().reconciliation_required)
        self.assertEqual(StockReservation.objects.get().status, "ACTIVE")

    def test_second_capture_preserves_both(self):
        self.verify()
        self.gateway.fetch_payment.return_value = replace(self.gateway.fetch_payment.return_value, payment_id="pay_Two")
        extra = self.verify(payment_id="pay_Two")
        self.assertFalse(extra.is_settlement)
        self.assertTrue(extra.reconciliation_required)
        self.assertEqual(PaymentAttempt.objects.count(), 2)
        self.assert_paid_once()

    def test_cancelled_order_late_capture(self):
        orders.cancel_order(order=self.order, actor=self.customer, reason="Stop")
        self.assertTrue(self.verify().reconciliation_required)
        self.assertEqual(StockReservation.objects.get().status, "RELEASED")
        self.assertEqual(Payment.objects.get().status, "CANCELLED")

    def test_expired_order_late_capture(self):
        with patch.object(timezone, "now", return_value=self.payment.expires_at + timedelta(seconds=1)):
            orders.expire_order(order=self.order)
        self.assertTrue(self.verify().reconciliation_required)
        self.assertEqual(StockReservation.objects.get().status, "EXPIRED")

    def test_inventory_rollback_retains_capture_evidence(self):
        with patch.object(orders.OrderStatusHistory.objects, "create", side_effect=ValidationError("conflict")):
            row = self.verify()
        self.assertTrue(row.reconciliation_required)
        self.assertFalse(row.is_settlement)
        self.assertEqual(row.status, "CAPTURED")
        self.assertEqual(StockReservation.objects.get().status, "ACTIVE")
        self.assertEqual(Payment.objects.get().captured_amount, 0)

    def test_retry_and_recovery_permissions(self):
        self.post()
        self.gateway.fetch_payment.side_effect = GatewayError("gateway_timeout")
        with self.settings(PAYMENTS_WEBHOOK_MAX_TRIES=1):
            webhooks.process_next_event()
        row = PaymentWebhookEvent.objects.get()
        self.assertEqual(row.status, "DEAD_LETTER")
        with self.assertRaises(PaymentError):
            webhooks.requeue_event(actor=self.customer, event_id=row.pk)
        webhooks.requeue_event(actor=self.actor, event_id=row.pk)
        self.gateway.fetch_payment.side_effect = None
        webhooks.process_next_event()
        self.assert_paid_once()

    def test_reconciliation_requires_authority_and_no_transaction(self):
        with self.assertRaises(PaymentError):
            settlement.reconcile_online_payment(order=self.order, actor=self.customer, payment_id="pay_One")
        with transaction.atomic(), self.assertRaises(PaymentError):
            self.verify()
        self.gateway.fetch_payment.assert_not_called()
        settlement.reconcile_online_payment(order=self.order, actor=self.actor, payment_id="pay_One")
        self.assert_paid_once()

    def test_stale_worker_and_delayed_order_visibility(self):
        self.post()
        first = webhooks._claim()
        with patch.object(timezone, "now", return_value=first.processing_started_at + timedelta(minutes=6)):
            actual = self.gateway.fetch_order.return_value
            self.gateway.fetch_order.return_value = replace(actual, status="ATTEMPTED")
            webhooks.process_next_event()
            self.assertEqual(PaymentWebhookEvent.objects.get().status, "RETRY_PENDING")
            self.assertFalse(PaymentAttempt.objects.exists())
        self.gateway.fetch_order.return_value = actual
        with patch.object(timezone, "now", return_value=first.processing_started_at + timedelta(minutes=8)):
            webhooks.process_next_event()
        self.assertEqual(PaymentWebhookEvent.objects.get().status, "PROCESSED")

    def test_recover_unknown_gateway_order_by_receipt(self):
        from cart import services as cart
        cart.add_to_cart(user=self.customer, product=self.simple_product, quantity=1)
        other = self.historical_order(payment_method="ONLINE", idempotency_key="other")
        payment = Payment(order=other, method="ONLINE", amount=other.grand_total,
                          amount_minor=int(other.grand_total * 100), currency=other.currency,
                          expires_at=other.payment_expires_at, gateway="razorpay", gateway_mode="TEST",
                          gateway_order_state="UNKNOWN", reconciliation_required=True,
                          reconciliation_reason="GATEWAY_CREATION_UNCERTAIN")
        payment.gateway_receipt = "mm_" + payment.pk.hex
        payment._save_financial_state()
        args = dict(order=other, actor=self.actor, gateway_order_id="order_Second")
        with self.assertRaises(PaymentError):
            settlement.recover_gateway_order(**args)
        self.gateway.fetch_order.return_value = GatewayOrder(
            "order_Second", payment.amount_minor, payment.currency, payment.gateway_receipt, "CREATED")
        self.assertEqual(settlement.recover_gateway_order(**args), payment.pk)
        payment.refresh_from_db()
        self.assertEqual(payment.gateway_order_state, "CREATED")
        self.assertEqual(payment.captured_amount, 0)
        self.gateway.create_order.assert_not_called()

    def test_model_writes_blocked(self):
        row = self.verify()
        with self.assertRaises(ValidationError):
            row.save()

    @skipUnless(connection.vendor == "postgresql", "Requires row locks")
    def test_callback_races_worker(self):
        self.post()
        barrier = Barrier(2)
        result = self.gateway.fetch_payment.return_value

        def fetch(*args):
            self.assertFalse(connection.in_atomic_block)
            barrier.wait(timeout=10)
            return result

        def run(operation):
            try:
                return operation()
            finally:
                connections.close_all()

        self.gateway.fetch_payment.side_effect = fetch
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(run, fn) for fn in (self.verify, webhooks.process_next_event)]
            for future in futures:
                future.result(timeout=30)
        self.assert_paid_once()

    def test_failed_attempt_and_unknown_timeout(self):
        captured = self.gateway.fetch_payment.return_value
        self.gateway.fetch_payment.side_effect = GatewayError("gateway_timeout")
        with self.assertRaises(GatewayError):
            self.verify()
        unknown = PaymentAttempt.objects.get()
        self.assertEqual(unknown.status, "UNKNOWN")
        self.assertIsNone(unknown.gateway_verified_at)
        self.gateway.fetch_payment.side_effect = None
        self.gateway.fetch_payment.return_value = replace(captured, status="FAILED", captured=False)
        self.assertEqual(self.verify().status, "FAILED")
        self.assertEqual(PaymentAttempt.objects.count(), 1)
        self.assertEqual(StockReservation.objects.get().status, "ACTIVE")

    def test_currency_mismatch_preserves_unallocated_capture(self):
        self.gateway.fetch_payment.return_value = replace(self.gateway.fetch_payment.return_value, currency="USD")
        row = self.verify()
        self.assertEqual(row.observed_currency, "USD")
        self.assertTrue(row.reconciliation_required)
        self.assertFalse(row.is_settlement)

    def test_refunds_are_queued_without_inline_settlement(self):
        for kind in ("refund.created", "refund.processed", "refund.failed"):
            entity = dict(entity="refund", id="rfnd_One", payment_id="pay_One", currency="INR",
                          amount=100, notes={"private": "excluded"})
            body = json.dumps(dict(event=kind, account_id="acc_Fixture",
                                   payload=dict(refund=dict(entity=entity)))).encode()
            self.assertEqual(self.post(body, event=kind.replace(".", "_")).status_code, 200)
        self.assertEqual(PaymentWebhookEvent.objects.filter(gateway_refund_id="rfnd_One",
                         error_code="", status="RECEIVED").count(), 3)
        self.gateway.fetch_refund.assert_not_called()
        self.assertFalse(self.payment.refunds.exists())
        self.assertEqual(Payment.objects.get().refunded_amount, 0)

    def test_size_limit_and_storage_failure(self):
        from django.db import OperationalError
        with self.settings(PAYMENTS_WEBHOOK_MAX_BYTES=8):
            self.assertEqual(self.post().status_code, 413)
        with patch.object(PaymentWebhookEvent, "_save_financial_state", side_effect=OperationalError()):
            self.assertEqual(self.post().status_code, 503)
        self.assertFalse(PaymentWebhookEvent.objects.exists())
        self.assertEqual(self.post().status_code, 200)

    def test_unknown_signed_event_is_ignored(self):
        self.assertEqual(self.post(self.body("unrelated.event")).status_code, 200)
        self.assertEqual(PaymentWebhookEvent.objects.get().status, "IGNORED")
        self.assertFalse(webhooks.process_next_event())

    def test_batch_reconciles_conversion_of_authorization(self):
        captured = self.gateway.fetch_payment.return_value
        self.gateway.fetch_payment.return_value = replace(captured, status="AUTHORIZED", captured=False)
        self.verify()
        self.gateway.fetch_payment.return_value = captured
        self.gateway.list_payment_ids.return_value = ("pay_One",)
        with self.assertRaises(PaymentError):
            settlement.reconcile_batch(actor=self.customer)
        results = settlement.reconcile_batch(actor=self.actor, limit=1)
        self.assertEqual(results, [(self.payment.pk, "VERIFIED")])
        self.assert_paid_once()

    def test_stale_creation_is_not_reposted(self):
        from cart import services as cart
        cart.add_to_cart(user=self.customer, product=self.simple_product, quantity=1)
        other = self.historical_order(payment_method="ONLINE", idempotency_key="other")
        pending = Payment(order=other, method="ONLINE", amount=other.grand_total,
                          amount_minor=int(other.grand_total * 100), currency=other.currency,
                          expires_at=other.payment_expires_at, gateway="razorpay", gateway_mode="TEST",
                          gateway_order_state="CREATING")
        pending.gateway_receipt = "mm_" + pending.pk.hex
        pending._save_financial_state()
        self.gateway.list_payment_ids.return_value = ()
        with patch.object(timezone, "now", return_value=timezone.now() + timedelta(minutes=6)):
            results = settlement.reconcile_batch(actor=self.actor)
        self.assertIn((pending.pk, "PROVIDER_ID_REQUIRED"), results)
        pending.refresh_from_db()
        self.assertEqual(pending.gateway_order_state, "UNKNOWN")
        self.assertTrue(pending.reconciliation_required)
        self.gateway.create_order.assert_not_called()

    def test_online_placement_remains_disabled_and_cod_survives(self):
        from cart import services as cart
        cart.add_to_cart(user=self.customer, product=self.simple_product, quantity=1)
        with self.assertRaises(orders.OrderError):
            self.place(payment_method="ONLINE", idempotency_key="another")
        cod = self.place(idempotency_key="cod")
        self.assertEqual(cod.payment.method, "COD")
        with self.assertRaises(PaymentError):
            self.verify(order=cod)
        self.gateway.fetch_payment.assert_not_called()
