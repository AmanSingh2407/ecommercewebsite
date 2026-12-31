"""Deferred refund regression coverage. OnlineFixtures blocks outbound HTTP."""
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from secrets import token_hex
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from orders import services as orders
from . import refunds, webhooks
from .gateways.base import GatewayRefund
from .gateways.exceptions import GatewayError
from .gateways.registry import get_refund_gateway, get_verification_gateway
from .models import Refund
from .services import PaymentError
from .test_services import SettlementFixtures
from .test_settlement import OnlineFixtures, _PostgresFlushMixin


# Refund Tests
class RefundTests(_PostgresFlushMixin, OnlineFixtures, SettlementFixtures, TransactionTestCase):
    def setUp(self):
        super().setUp()
        for name in ("get_verification_gateway", "get_refund_gateway"):
            self.enterContext(patch.object(refunds, name, return_value=self.gateway))

    def request_refund(self, **changes):
        args = dict(actor=self.actor, payment_id=self.payment.pk, amount=self.payment.amount,
                    currency="INR", reason_code="ADJUSTMENT", source_reference="case1",
                    idempotency_key="refund1")
        return refunds.request_refund(**{**args, **changes})

    def approve(self, **changes):
        self.grant("refund.approve")
        row = self.request_refund(**changes)
        self.gateway.create_refund.return_value = self.gateway.fetch_refund.return_value = GatewayRefund(
            "rfnd_One", row.attempt.gateway_payment_id, row.amount_minor, "INR", row.refund_number, "PROCESSED")
        return refunds.decide(actor=self.reviewer, refund_id=row.pk, action="approve")

    def settle(self, row):
        args = dict(actor=self.actor, refund_id=row.pk)
        for _ in range(2):
            self.assertEqual(refunds.execute(**args).status, "PENDING")
        self.gateway.create_refund.assert_called_once()
        for _ in range(2):
            self.assertEqual(refunds.reconcile(**args).status, "PROCESSED")
        self.payment.refresh_from_db()
        self.order.refresh_from_db()

    def test_partial(self):
        self.verify()
        total = self.order.grand_total
        self.settle(self.approve(amount=Decimal("1.23")))
        self.assertEqual(self.payment.refunded_amount, Decimal("1.23"))
        self.assertEqual(self.payment.status, "PARTIALLY_REFUNDED")
        self.assertEqual(self.order.payment_status, self.payment.status)
        self.assertEqual(self.order.grand_total, total)
        self.assertEqual(refunds.refundable_balance(actor=self.actor, payment_id=self.payment.pk),
                         total - Decimal("1.23"))

    def test_full(self):
        self.verify()
        self.settle(self.approve(reason_code="CANCELLATION"))
        self.assertEqual(self.payment.refunded_amount, self.payment.amount)
        self.assertEqual((self.order.status, self.order.payment_status), ("CONFIRMED", "REFUNDED"))

    def test_amount_and_reservations(self):
        self.verify()
        for value in (0.1, Decimal("0"), Decimal("-1"), Decimal("NaN"), Decimal("0.001"),
                      self.payment.amount + 1):
            with self.assertRaises(PaymentError):
                self.request_refund(amount=value)
        with self.assertRaises(PaymentError):
            self.request_refund(currency="USD")
        row = self.request_refund()
        self.assertEqual(self.request_refund(), row)
        for args in (dict(source_reference="other"), dict(idempotency_key="other"),
                     dict(source_reference="other", idempotency_key="other")):
            with self.assertRaises(PaymentError):
                self.request_refund(**args)
        with self.assertRaises(PaymentError):
            refunds.decide(actor=self.actor, refund_id=row.pk, action="approve")
        refunds.decide(actor=self.actor, refund_id=row.pk, action="reject")
        approved = self.approve(idempotency_key="replacement")
        refunds.decide(actor=self.actor, refund_id=approved.pk, action="cancel")
        self.assertEqual(refunds.refundable_balance(actor=self.actor, payment_id=self.payment.pk),
                         self.payment.amount)

    def test_timeout_and_recovery(self):
        self.verify()
        row = self.approve()
        args = dict(actor=self.actor, refund_id=row.pk)
        self.gateway.create_refund.side_effect = TimeoutError
        with self.assertRaises(GatewayError):
            refunds.execute(**args)
        self.assertEqual(refunds.execute(**args).status, "UNKNOWN")
        self.gateway.create_refund.assert_called_once()
        self.assertEqual(refunds.refundable_balance(actor=self.actor, payment_id=self.payment.pk), 0)
        self.assertEqual(refunds.reconcile(**args, gateway_refund_id="rfnd_One").status, "PROCESSED")

    def test_pending_then_failed(self):
        self.verify()
        args = dict(actor=self.actor, refund_id=self.approve().pk)
        refunds.execute(**args)
        lookup = self.gateway.fetch_refund
        lookup.return_value = replace(lookup.return_value, status="PENDING")
        self.assertEqual(refunds.reconcile(**args).status, "PENDING")
        self.assertEqual(refunds.refundable_balance(actor=self.actor, payment_id=self.payment.pk), 0)
        lookup.return_value = replace(lookup.return_value, status="FAILED")
        self.assertEqual(refunds.reconcile(**args).status, "FAILED")
        self.assertEqual(refunds.refundable_balance(actor=self.actor, payment_id=self.payment.pk),
                         self.payment.amount)

    def test_atomic_rollback_and_mismatch(self):
        self.verify()
        args = dict(actor=self.actor, refund_id=self.approve().pk)
        refunds.execute(**args)
        with patch.object(Refund, "save", side_effect=PaymentError("rollback")):
            with self.assertRaises(PaymentError):
                refunds.reconcile(**args)
        self.payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual((self.payment.refunded_amount, self.order.payment_status), (0, "PAID"))
        self.gateway.fetch_refund.return_value = replace(self.gateway.fetch_refund.return_value, payment_id="pay_X")
        with self.assertRaises(PaymentError):
            refunds.reconcile(**args)
        self.assertTrue(Refund.objects.get().reconciliation_required)

    def test_duplicate_and_out_of_order_events(self):
        self.verify()
        row = self.approve()
        refunds.execute(actor=self.actor, refund_id=row.pk)
        entity = dict(entity="refund", id="rfnd_One", payment_id="pay_One",
                      amount=row.amount_minor, currency="INR")
        for kind in ("refund.processed", "refund.created"):
            body = json.dumps(dict(event=kind, account_id="acc_Fixture",
                                   payload=dict(refund=dict(entity=entity)))).encode()
            for _ in range(2):
                self.assertEqual(self.post(body, event=kind.replace(".", "_")).status_code, 200)
            self.assertTrue(webhooks.process_next_event())
            self.assertFalse(webhooks.process_next_event())
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.refunded_amount, row.amount)

    def test_additional(self):
        self.verify()
        self.gateway.fetch_payment.return_value = replace(self.gateway.fetch_payment.return_value, payment_id="pay_Two")
        extra = self.verify(payment_id="pay_Two")
        self.settle(self.approve(attempt_id=extra.pk, reason_code="DUPLICATE"))
        self.assert_paid_once()
        self.assertEqual(self.payment.refunded_amount, 0)

    def test_late(self):
        orders.cancel_order(order=self.order, actor=self.customer, reason="Stop")
        extra = self.verify()
        self.settle(self.approve(attempt_id=extra.pk, reason_code="LATE"))
        self.assertEqual((self.payment.status, self.payment.refunded_amount), ("CANCELLED", 0))

    def test_ownership_and_permissions(self):
        self.verify()
        row = self.request_refund()
        client = APIClient()
        url = f"/api/v1/payments/refunds/{row.pk}/"
        client.force_authenticate(self.customer)
        self.assertNotIn("source_reference", client.get(url).data)
        client.force_authenticate(self.reviewer)
        self.assertEqual(client.get(url).status_code, 404)
        admin = url.replace("/refunds/", "/admin/refunds/")
        for action in ("approve", "reject", "execute", "cancel", "reconcile"):
            self.assertEqual(client.post(admin + action + "/", {}, format="json").status_code, 403)
        self.grant("refund.approve")
        self.assertEqual(client.post(admin + "approve/", {"status": "PROCESSED"}, format="json").status_code, 400)

    @skipUnless(connection.vendor == "postgresql", "Requires row locks")
    def test_concurrent_requests(self):
        self.verify()
        self.grant("refund.request")
        barrier = Barrier(2)

        def reserve(actor):
            try:
                barrier.wait(timeout=10)
                key = str(actor.pk)
                self.request_refund(actor=actor, idempotency_key=key, source_reference=key)
                return True
            except PaymentError as exc:
                self.assertEqual(exc.code, "insufficient_refundable_balance")
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(reserve, (self.actor, self.reviewer))), 1)


# Manual Refund Tests
class ManualRefundTests(_PostgresFlushMixin, SettlementFixtures, TransactionTestCase):
    def test_verified_collection_preserved(self):
        order = self.delivered()
        self.record(order)
        self.grant("cod.verify")
        self.verify(order)
        with self.assertRaises(PaymentError) as error:
            refunds.request_refund(actor=self.actor, payment_id=order.payment.pk, amount=order.grand_total,
                                   currency="INR", reason_code="RETURN", source_reference="case",
                                   idempotency_key="manual")
        self.assertEqual(error.exception.code, "manual_evidence_unavailable")
        self.assertFalse(Refund.objects.exists())
        order.payment.refresh_from_db()
        self.assertEqual(order.payment.refunded_amount, 0)


# Refund Adapter Tests
class RefundAdapterTests(_PostgresFlushMixin, TransactionTestCase):
    def test_sdk_create_and_fetch(self):
        receipt = "mmr_" + token_hex(16)
        payload = dict(entity="refund", id="rfnd_One", payment_id="pay_One", status="pending",
                       amount=500, currency="INR", receipt=receipt)
        self.enterContext(self.settings(
            PAYMENTS_ONLINE_ENABLED=False, PAYMENTS_REFUNDS_ENABLED=True,
            PAYMENTS_DEFAULT_GATEWAY="razorpay", PAYMENTS_VERIFICATION_ENABLED=True,
            RAZORPAY_MODE="test", RAZORPAY_KEY_ID="rzp_test_" + token_hex(8),
            RAZORPAY_KEY_SECRET=token_hex(24), RAZORPAY_ACCOUNT_ID=""))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("No network")))
        http = self.enterContext(patch("requests.Session.request"))
        http.return_value.status_code = 200
        http.return_value.json.return_value = payload
        writer, reader = get_refund_gateway(), get_verification_gateway()
        self.assertEqual(writer.create_refund("pay_One", 500, "INR", receipt).status, "PENDING")
        self.assertEqual(http.call_count, 1)
        http.return_value.json.return_value = dict(payload, status="processed")
        self.assertEqual(reader.fetch_refund("rfnd_One").status, "PROCESSED")
        with self.assertRaises(GatewayError):
            reader.fetch_refund("rfnd_Other")
        with self.assertRaises(GatewayError):
            writer.create_refund("pay_Other", 500, "INR", receipt)
        with self.assertRaises(GatewayError):
            writer.create_refund("pay_One", 501, "INR", receipt)
        with self.assertRaises(GatewayError):
            reader.create_refund("pay_One", 500, "INR", receipt)
