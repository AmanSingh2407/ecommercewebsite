"""Model-only boundaries. No gateway, balance updates or database fixtures."""
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from django.utils.timezone import now

from orders.models import Order
from .models import (
    Payment, PaymentAttempt, Refund, RefundAllocation, RefundChannel, RefundReconciliation,
    RefundSource, RefundStatus, RefundStatusHistory,
)


# Marketplace Refund Tests
class MarketplaceRefundTests(SimpleTestCase):
    def setUp(self):
        order = Order(order_scope="MARKETPLACE")
        self.payment = Payment(order=order, method="ONLINE", gateway="DEMO", gateway_mode="TEST", currency="USD")
        self.capture = PaymentAttempt(payment=self.payment, status="CAPTURED", reconciliation_required=True,
                                      observed_amount_minor=2500, observed_currency="USD", gateway_verified_at=now())
        self.row = Refund(payment=self.payment, attempt=self.capture, gateway="DEMO", gateway_mode="TEST",
                          amount=Decimal("25.00"), amount_minor=2500, currency="USD",
                          channel=RefundChannel.ORIGINAL_GATEWAY, source_type=RefundSource.EXTRA_CAPTURE,
                          source_reference=str(self.capture.pk))

    def validate(self):
        with patch("payments.models._linked_payment", return_value=self.payment), \
             patch.object(PaymentAttempt.objects, "filter") as captures:
            captures.return_value.first.return_value = self.capture
            self.row.clean()

    def test_capture_amount_and_lineage(self):
        self.validate()
        self.row.amount = Decimal("25.01")
        self.row.amount_minor = 2501
        with self.assertRaises(ValidationError):
            self.validate()
        self.row.amount, self.row.amount_minor = Decimal("25.00"), 2500
        self.row.source_reference = str(uuid4())
        with self.assertRaises(ValidationError):
            self.validate()

    def test_recovery_cannot_target_winner(self):
        self.capture.is_settlement = True
        with self.assertRaises(ValidationError):
            self.validate()

    def test_currency_and_cod(self):
        self.row.currency = "EUR"
        with self.assertRaises(ValidationError):
            self.validate()
        self.row.currency = "USD"
        self.payment.method = "COD"
        self.row.channel = RefundChannel.MANUAL
        with self.assertRaises(ValidationError):
            self.validate()

    def test_money_and_outcomes(self):
        with self.assertRaises(ValidationError):
            RefundAllocation(amount=1.5).clean_fields(exclude=["refund", "suborder"])
        self.assertIsNone(self.row.approved_amount)
        self.row.approved_at = now()
        self.row.status = RefundStatus.UNKNOWN
        self.assertEqual(self.row.approved_amount, Decimal("25.00"))
        self.assertEqual(self.row.successfully_refunded_amount, Decimal("0.00"))
        self.row.status = RefundStatus.PROCESSED
        self.assertEqual(self.row.successfully_refunded_amount, Decimal("25.00"))

    def test_append_only_evidence(self):
        observation = RefundReconciliation()
        observation._state.adding = False
        with self.assertRaises(ValidationError):
            observation.save()
        with self.assertRaises(ValidationError):
            RefundStatusHistory().save()
        with self.assertRaises(ValidationError):
            self.row.delete()
