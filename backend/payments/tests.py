"""Deferred financial model regression tests. No gateway or network required."""
from decimal import Decimal
from types import SimpleNamespace

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from orders.tests import Fixtures

from .models import CODCollection, Payment, PaymentAttempt, PaymentWebhookEvent, Refund


# Financial Evidence Tests
class FinancialEvidenceTests(Fixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()

    def payment(self, method="ONLINE"):
        if method == "COD":
            return self.place().payment
        order = self.historical_order(payment_method=method)
        payment = Payment(order=order, method=method, amount=order.grand_total,
                          amount_minor=int(order.grand_total * 100), currency=order.currency,
                          gateway="razorpay", gateway_mode="TEST", gateway_order_state="CREATED",
                          gateway_receipt="demo-001", gateway_order_id="order_demo", expires_at=order.payment_expires_at)
        payment._save_financial_state()
        return payment

    def attempt(self, payment, number=1, **changes):
        fields = dict(payment=payment, attempt_number=number, gateway="razorpay", gateway_mode="TEST",
                      gateway_payment_id=f"pay_{number}", amount=payment.amount, currency=payment.currency,
                      amount_minor=payment.amount_minor, idempotency_key=f"attempt-{number}", request_fingerprint="a"*64,
                      status="CAPTURED", observed_amount_minor=payment.amount_minor, observed_currency=payment.currency,
                      gateway_verified_at=self.now, verification_source="WEBHOOK", captured_at=self.now,
                      is_settlement=True)
        row = PaymentAttempt(**{**fields, **changes})
        row._save_financial_state()
        return row

    def refund(self, attempt, /, **changes):
        fields = dict(payment=attempt.payment, attempt=attempt, refund_number="refund-1", channel="ORIGINAL_GATEWAY",
                      gateway="razorpay", gateway_mode="TEST", amount=Decimal("10"), amount_minor=1000,
                      currency=attempt.observed_currency, reason_code="RETURN", reason="Returned item",
                      source_type="RETURN", source_reference="return-1", idempotency_key="request-1",
                      request_fingerprint="b"*64, requested_at=self.now)
        return Refund.objects.create(**{**fields, **changes})

    def collection(self, payment, **changes):
        fields = dict(payment=payment, collection_number="C1", expected_amount=payment.amount,
                      collected_amount=payment.amount, currency=payment.currency, collection_method="CASH",
                      collector_type="STAFF", recorded_by=self.actor, collected_at=self.now,
                      idempotency_key="cod-1", request_fingerprint="c"*64)
        row = CODCollection(**{**fields, **changes})
        row._save_financial_state()
        return row

    def event(self, **changes):
        fields = dict(gateway="razorpay", gateway_mode="TEST", gateway_event_id="evt_demo",
                      event_type="payment.captured", payload_digest="d"*64, signature_verified_at=self.now)
        row = PaymentWebhookEvent(**{**fields, **changes})
        row._save_financial_state()
        return row

    def test_one_payment_per_order(self):
        payment = self.payment("COD")
        with self.assertRaises(ValidationError):
            Payment(order=payment.order, method="COD", amount=payment.amount,
                    amount_minor=payment.amount_minor, currency=payment.currency)._save_financial_state()

    def test_order_amount_currency_and_deadline(self):
        payment = self.payment()
        for field, value in (("currency", "USD"), ("amount_minor", 1), ("currency", "JPY"),
                             ("amount", -1), ("expires_at", None), ("amount", 1.25)):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                setattr(payment, field, value)
                payment.full_clean()
            payment.refresh_from_db()

    def test_database_checks_even_when_save_bypassed(self):
        payment = self.payment()
        for change in ({"amount_minor": 0}, {"refunded_amount": 1}, {"captured_amount": -1},
                       {"status": "CAPTURED"}, {"status": "INVALID"}, {"gateway_mode": None}):
            with self.subTest(change=change), self.assertRaises(IntegrityError), transaction.atomic():
                Payment.objects.filter(pk=payment.pk).update(**change)

    def test_duplicate_provider_payment_and_attempt_identity(self):
        payment = self.payment()
        self.attempt(payment)
        for change in ({"gateway_payment_id": "pay_1"}, {"idempotency_key": "attempt-1"}):
            with self.assertRaises(ValidationError):
                self.attempt(payment, 2, is_settlement=False, reconciliation_required=True, **change)

    def test_only_one_winner_including_database_updates(self):
        payment = self.payment()
        self.attempt(payment)
        with self.assertRaises(ValidationError):
            self.attempt(payment, 2)
        extra = self.attempt(payment, 2, is_settlement=False, reconciliation_required=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaymentAttempt.objects.filter(pk=extra.pk).update(is_settlement=True)

    def test_multiple_failed_attempts(self):
        payment = self.payment()
        for number in (1, 2):
            self.attempt(payment, number, status="FAILED", is_settlement=False, captured_at=None,
                         failed_at=self.now, failure_code="DECLINED")
        self.assertEqual(payment.attempts.count(), 2)

    def test_additional_capture_refunded_against_actual_amount(self):
        payment = self.payment()
        self.attempt(payment)
        extra = self.attempt(payment, 2, is_settlement=False, reconciliation_required=True,
                             observed_amount_minor=1200, verification_source="RECONCILIATION")
        self.refund(extra, amount=Decimal("12"), amount_minor=1200)
        payment.refresh_from_db()
        self.assertEqual(payment.refunded_amount, 0)
        with self.assertRaises(ValidationError):
            self.refund(extra, amount=Decimal("13"), amount_minor=1300,
                        refund_number="refund-2", idempotency_key="request-2")

    def test_invalid_capture_evidence(self):
        payment = self.payment()
        for change in ({"observed_currency": "USD"}, {"observed_amount_minor": 1}, {"gateway_mode": "LIVE"},
                       {"gateway_verified_at": None}, {"verification_source": "CALLBACK"}, {"captured_at": None}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                self.attempt(payment, **change)

    def test_duplicate_webhook_and_sensitive_data(self):
        event = self.event(event_data={"captured": True})
        with self.assertRaises(ValidationError):
            self.event()
        for data in ({"raw": {}}, {"card": {}}, {"amount_minor": True}, {"currency": {"nested": 1}}):
            with self.assertRaises(ValidationError):
                self.event(gateway_event_id="evt_other", event_data=data)
        event.event_data = {}
        with self.assertRaises(ValidationError):
            event._save_financial_state()

    def test_invalid_event_processing_and_mode(self):
        payment = self.payment()
        for values in ({"status": "PROCESSED"}, {"status": "RETRY_PENDING"}, {"payment": payment, "gateway_mode": "LIVE"}):
            with self.assertRaises(ValidationError):
                self.event(**values)

    def test_collection_requires_cod_and_verification(self):
        with self.assertRaises(ValidationError):
            self.collection(self.payment())

    def test_dispute_preserves_cash_evidence(self):
        payment = self.payment("COD")
        with self.assertRaises(ValidationError):
            self.collection(payment, status="VERIFIED")
        collection = self.collection(payment, collected_amount=Decimal("5"), status="DISPUTED",
                                     discrepancy_reason="Short collection")
        collection.collected_amount = payment.amount
        with self.assertRaises(ValidationError):
            collection._save_financial_state()
        payment.order.refresh_from_db()
        self.assertEqual(payment.order.payment_status, "UNPAID")

    def test_refund_requires_valid_capture_and_approval(self):
        payment = self.payment()
        attempt = self.attempt(payment)
        for values in ({"status": "PROCESSED"}, {"attempt": None}, {"gateway_mode": "LIVE"},
                       {"currency": "USD"}, {"amount": Decimal("0"), "amount_minor": 0}):
            with self.assertRaises(ValidationError):
                self.refund(attempt, **values)

    def test_attempt_and_refund_immutability(self):
        attempt = self.attempt(self.payment())
        refund = self.refund(attempt)
        attempt.gateway_payment_id = "pay_other"
        with self.assertRaises(ValidationError):
            attempt._save_financial_state()
        refund.amount, refund.amount_minor = Decimal("9"), 900
        with self.assertRaises(ValidationError):
            refund.save()

    def test_protected_deletion(self):
        payment = self.payment()
        self.attempt(payment)
        with self.assertRaises(ProtectedError):
            Payment.objects.filter(pk=payment.pk).delete()
        with self.assertRaises(ProtectedError):
            type(payment.order).objects.filter(pk=payment.order_id).delete()
        with self.assertRaises(ValidationError):
            payment.delete()

    def test_admin_is_inspection_only(self):
        request = SimpleNamespace(user=self.actor)
        for model in (Payment, PaymentAttempt, PaymentWebhookEvent, CODCollection, Refund):
            site = admin.site._registry[model]
            self.assertTrue(site.has_view_permission(request))
            self.assertFalse(site.has_add_permission(request))
            self.assertFalse(site.has_change_permission(request))
            self.assertFalse(site.has_delete_permission(request))
            self.assertIsNone(site.actions)

