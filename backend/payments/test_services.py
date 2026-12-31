"""Deferred COD integration and PostgreSQL serialization coverage."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from secrets import token_urlsafe
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import User
from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from cart import services as cart
from inventory.models import StockReservation
from orders import services as orders
from orders.models import Order
from orders.tests import Fixtures

from . import services as ledger
from .models import CODCollection, Payment


# Settlement Fixtures
class SettlementFixtures(Fixtures):
    def setUp(self):
        super().setUp()
        self.reviewer = User.objects.create_user(
            email="reviewer@example.com", password=token_urlsafe(), first_name="Independent",
            last_name="Reviewer", email_verified=True, is_staff=True, status=User.AccountStatus.ACTIVE,
        )
        self.role = Role.objects.create(name="Test reviewer", code="test_reviewer")
        UserRoleAssignment.objects.create(role=self.role, user=self.reviewer)

    def grant(self, *actions):
        for action in actions:
            perm, _ = Permission.objects.get_or_create(
                code="payments." + action,
                defaults=dict(name=action, module="payments", action=action.split(".")[-1]),
            )
            RolePermission.objects.get_or_create(role=self.role, permission=perm)

    def delivered(self):
        order = self.place()
        for step in (orders.confirm_order, orders.process_order, orders.pack_order,
                     orders.ship_order, orders.deliver_order):
            order = step(order=order, actor=self.actor)
            self.assertEqual(order.payment_status, "UNPAID")
            self.assertEqual(order.payment.status, "PENDING")
        return order

    def record(self, order, **changes):
        fields = dict(actor=self.actor, idempotency_key="collect-1", collected_amount=order.grand_total,
                      currency=order.currency, collector_type="STAFF", collection_method="CASH")
        return ledger.record_cod_collection(order=order, **{**fields, **changes})

    def verify(self, order):
        return ledger.verify_cod_collection(order=order, actor=self.reviewer)


# Payment Services Tests
class PaymentServicesTests(SettlementFixtures, TestCase):
    def test_order_snapshot_replay_and_ownership(self):
        order = self.place()
        self.assertEqual(self.place(), order)
        payment = Payment.objects.get()
        self.assertEqual((payment.amount, payment.currency, payment.method),
                         (order.grand_total, order.currency, order.payment_method))
        self.assertEqual(payment.amount_minor, int(order.grand_total * 100))
        self.assertEqual(ledger.get_payment(order=order, actor=self.customer)["id"], payment.pk)
        with self.assertRaises(ledger.PaymentError):
            ledger.get_payment(order=order, actor=self.reviewer)
        self.grant("payment.view")
        self.assertNotIn("gateway", ledger.get_payment(order=order, actor=self.reviewer))
        with self.assertRaises(ledger.PaymentError):
            self.record(order)

    def test_failed_creation_rolls_back_placement(self):
        with patch.object(ledger, "_initialize_payment", side_effect=ledger.PaymentError("failure")):
            with self.assertRaises(orders.OrderError):
                self.place()
        self.assertFalse(Order.objects.exists())
        self.assertFalse(Payment.objects.exists())
        self.assertFalse(StockReservation.objects.exists())
        self.assertEqual(cart.get_cart_summary(user=self.customer)["total_quantity"], 2)

    def test_record_replay_duplicate_and_invalid_evidence(self):
        order = self.delivered()
        for change in (dict(currency="USD"), dict(collected_amount=1.5),
                       dict(collected_amount=Decimal("1.001")), dict(collected_amount=Decimal("-1")),
                       dict(collector_type="COURIER"), dict(courier_reference="unexpected")):
            with self.assertRaises(ledger.PaymentError):
                self.record(order, **change)
        self.assertFalse(CODCollection.objects.exists())
        row, created = self.record(order)
        self.assertTrue(created)
        self.assertEqual(self.record(order), (row, False))
        for change in (dict(idempotency_key="other"), dict(collection_method="DIGITAL")):
            with self.assertRaises(ledger.PaymentError):
                self.record(order, **change)
        self.assertEqual(CODCollection.objects.count(), 1)
        self.assertEqual(Payment.objects.get().captured_amount, 0)

    def test_separation_and_action_specific_permissions(self):
        order = self.delivered()
        with self.assertRaises(ledger.PaymentError):
            self.record(order, actor=self.reviewer)
        self.record(order)
        with self.assertRaises(ledger.PaymentError):
            self.verify(order)
        with self.assertRaises(ledger.PaymentError):
            ledger.verify_cod_collection(order=order, actor=self.actor)
        self.grant("cod.verify")
        self.verify(order)
        with self.assertRaises(ledger.PaymentError):
            ledger.reconcile_cod_collection(order=order, actor=self.reviewer)

    def test_scoped_read_permissions_do_not_grant_verification(self):
        order = self.delivered()
        self.record(order)
        for read in (ledger.get_transaction, ledger.get_cod_collection):
            with self.assertRaises(ledger.PaymentError):
                read(order=order, actor=self.reviewer)
        self.grant("transaction.view", "cod.view")
        self.assertEqual(ledger.get_transaction(order=order, actor=self.reviewer)["captured_amount"], 0)
        self.assertEqual(ledger.get_cod_collection(order=order, actor=self.reviewer)["status"], "RECORDED")
        with self.assertRaises(ledger.PaymentError):
            self.verify(order)

    def test_courier_capture_remittance_and_paid_cancellation(self):
        order = self.delivered()
        self.grant("cod.verify", "cod.reconcile", "transaction.reconcile")
        row, _ = self.record(order, collector_type="COURIER", courier_name="Test Logistics",
                             courier_reference="parcel-123")
        self.assertEqual(self.verify(order).status, "VERIFIED")
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "PAID")
        self.assertEqual(order.payment.captured_amount, order.grand_total)
        self.assertTrue(order.payment.reconciliation_required)
        with self.assertRaises(orders.InvalidTransition):
            orders.cancel_order(order=order, actor=self.actor, reason="Stop")
        with self.assertRaises(ledger.PaymentError):
            ledger.reconcile_cod_collection(order=order, actor=self.reviewer)
        opts = dict(order=order, actor=self.reviewer, remittance_reference="batch-1")
        first = ledger.reconcile_cod_collection(**opts)
        self.assertEqual(first.status, "RECONCILED")
        self.assertEqual(ledger.reconcile_cod_collection(**opts).reconciled_at, first.reconciled_at)
        self.assertFalse(ledger.reconcile_payment(order=order, actor=self.reviewer)["reconciliation_required"])
        self.assertEqual(LogEntry.objects.filter(object_id=str(row.pk), change_message="COD RECONCILED").count(), 1)
        with self.assertRaises(ledger.PaymentError):
            ledger.reconcile_cod_collection(**{**opts, "remittance_reference": "different"})

    def test_dispute_after_verification_preserves_capture(self):
        order = self.delivered()
        self.grant("cod.verify", "cod.reconcile")
        self.record(order)
        verified = self.verify(order)
        disputed = ledger.dispute_cod_collection(order=order, actor=self.reviewer, reason="SOURCE_CONFLICT")
        self.assertEqual(disputed.verified_at, verified.verified_at)
        self.assertEqual(disputed.status, "DISPUTED")
        self.assertEqual(Payment.objects.get().captured_amount, order.grand_total)
        with self.assertRaises(ledger.PaymentError):
            ledger.reconcile_cod_collection(order=order, actor=self.reviewer)

    def test_rejection_is_terminal(self):
        order = self.delivered()
        self.grant("cod.verify")
        self.record(order)
        result = ledger.reject_cod_collection(order=order, actor=self.reviewer, reason="INVALID_RECEIPT")
        self.assertEqual(result.status, "REJECTED")
        with self.assertRaises(ledger.PaymentError):
            self.verify(order)
        self.assertEqual(Payment.objects.get().status, "PENDING")

    def mismatch(self, delta):
        order = self.delivered()
        self.grant("cod.verify")
        row, _ = self.record(order, collected_amount=order.grand_total + delta)
        self.assertEqual(row.status, "DISPUTED")
        self.assertTrue(Payment.objects.get().reconciliation_required)
        with self.assertRaises(ledger.PaymentError):
            self.verify(order)
        self.assertEqual(Order.objects.get().payment_status, "UNPAID")

    def test_partial(self):
        self.mismatch(Decimal("-0.01"))

    def test_excess(self):
        self.mismatch(Decimal("0.01"))

    def test_late_verification_failure_rolls_back(self):
        order = self.delivered()
        self.grant("cod.verify")
        self.record(order)
        with patch.object(ledger, "_audit", side_effect=ValidationError("failure")):
            with self.assertRaises(ledger.PaymentError):
                self.verify(order)
        self.assertEqual(Order.objects.get().payment_status, "UNPAID")
        self.assertEqual(Payment.objects.get().status, "PENDING")
        self.assertEqual(CODCollection.objects.get().status, "RECORDED")

    def test_cancellation(self):
        order = self.place()
        orders.cancel_order(order=order, actor=self.customer, reason="Changed")
        self.assertEqual(Payment.objects.get().status, "CANCELLED")
        self.assertEqual(StockReservation.objects.get().status, "RELEASED")

    def test_confirmed_cancellation_restores_inventory_and_closes_payment(self):
        order = orders.confirm_order(order=self.place(), actor=self.actor)
        orders.cancel_order(order=order, actor=self.actor, reason="Stopped before processing")
        self.assertEqual(Payment.objects.get().status, "CANCELLED")
        self.simple_inventory.refresh_from_db()
        self.assertEqual(self.simple_inventory.quantity, 10)

    def test_expiration(self):
        order = self.place()
        with patch.object(timezone, "now", return_value=order.payment_expires_at + timedelta(seconds=1)):
            orders.expire_order(order=order)
        self.assertEqual(Payment.objects.get().status, "EXPIRED")
        self.assertEqual(StockReservation.objects.get().status, "EXPIRED")

    def test_historical_replay_does_not_backfill(self):
        order = self.historical_order()
        self.assertEqual(self.place(), order)
        with self.assertRaises(ledger.PaymentError):
            ledger.get_payment(order=order, actor=self.customer)
        orders.cancel_order(order=order, actor=self.customer, reason="Changed")
        self.assertFalse(Payment.objects.exists())

    def test_online_disabled(self):
        with self.assertRaises(orders.OrderError):
            self.place(payment_method="ONLINE")
        self.assertFalse(Payment.objects.exists())
        self.assertFalse(Order.objects.exists())

    def test_model_write_guards(self):
        order = self.place()
        payment = order.payment
        payment.captured_amount = payment.amount
        with self.assertRaises(ValidationError):
            payment.save()
        order.payment_status = "PAID"
        with self.assertRaises(ValidationError):
            order.save()


# Settlement Race Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL locks")
class SettlementRaceTests(SettlementFixtures, TransactionTestCase):
    def race(self, operation):
        barrier = Barrier(2)

        def run():
            try:
                barrier.wait(timeout=10)
                return operation()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(run) for _ in range(2)]
            return [future.result(timeout=30) for future in futures]

    def test_concurrent_retries(self):
        order = self.delivered()
        self.grant("cod.verify", "cod.reconcile")
        records = self.race(lambda: self.record(order))
        self.assertEqual(sum(created for _, created in records), 1)
        verifications = self.race(lambda: self.verify(order))
        self.assertEqual(verifications[0].verified_at, verifications[1].verified_at)
        settled = self.race(lambda: ledger.reconcile_cod_collection(order=order, actor=self.reviewer))
        self.assertEqual(settled[0].reconciled_at, settled[1].reconciled_at)
        self.assertEqual(LogEntry.objects.filter(object_id=str(settled[0].pk)).count(), 3)
        self.assertEqual(Payment.objects.get().captured_amount, order.grand_total)
