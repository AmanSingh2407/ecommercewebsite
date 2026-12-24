"""Explicit request and response contracts. Never serialize raw provider data."""
from rest_framework import serializers as s

from cart.serializers import StrictInputSerializer
from orders.models import Order
from orders.serializers import TextField
from .models import CODCollection, Payment, PaymentAttempt, PaymentWebhookEvent


class Empty(StrictInputSerializer):
    pass


class Identifier(s.RegexField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class RetryInput(StrictInputSerializer):
    idempotency_key = Identifier(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]*\Z", max_length=128,
                                help_text="Reuse this key only for the same operation and payment.")


class InitiateInput(RetryInput):
    order_id = s.UUIDField()


class VerifyInput(StrictInputSerializer):
    razorpay_order_id = Identifier(r"^order_[A-Za-z0-9]{1,90}\Z", trim_whitespace=False)
    razorpay_payment_id = Identifier(r"^pay_[A-Za-z0-9]{1,90}\Z", trim_whitespace=False)
    razorpay_signature = Identifier(r"^[a-f0-9]{64}\Z", trim_whitespace=False, write_only=True)


class ReconcileInput(StrictInputSerializer):
    gateway_payment_id = Identifier(r"^pay_[A-Za-z0-9]{1,90}\Z", required=False,
                                   help_text="Required for ONLINE. Omit for COD.")


class RecoverInput(StrictInputSerializer):
    gateway_order_id = Identifier(r"^order_[A-Za-z0-9]{1,90}\Z")


class RecordInput(RetryInput):
    collected_amount = s.DecimalField(max_digits=18, decimal_places=2, min_value=0,
                                      help_text="Observed amount, supplied as a decimal string.")
    currency = Identifier(r"^[A-Z]{3}\Z")
    collection_method = s.ChoiceField(choices=["CASH", "DIGITAL"])
    collector_type = s.ChoiceField(choices=["STAFF", "COURIER"])
    courier_name = TextField(max_length=100, required=False)
    courier_reference = Identifier(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]*\Z", max_length=100, required=False)

    def validate_collected_amount(self, value):
        if not isinstance(self.initial_data.get("collected_amount"), str):
            raise s.ValidationError("Use a decimal string.")
        return value

    def validate(self, attrs):
        provided = {"courier_name", "courier_reference"}.intersection(attrs)
        if len(provided) != (2 if attrs["collector_type"] == "COURIER" else 0):
            raise s.ValidationError("Provide both courier fields only for courier collections.")
        return attrs


class RemittanceInput(StrictInputSerializer):
    remittance_reference = Identifier(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]*\Z", max_length=100, required=False)


class ReasonInput(StrictInputSerializer):
    reason = Identifier(r"^[A-Z][A-Z0-9_]{1,79}\Z", help_text="Non-sensitive reason code.")


class PageQuery(StrictInputSerializer):
    page = s.IntegerField(min_value=1, required=False)
    page_size = s.IntegerField(min_value=1, max_value=100, required=False)
    search = TextField(max_length=80, required=False)


class PaymentQuery(PageQuery):
    status = s.ChoiceField(choices=Payment.Status.choices, required=False)
    method = s.ChoiceField(choices=Order.PaymentMethod.choices, required=False)
    order_id = s.UUIDField(required=False)
    ordering = s.ChoiceField(choices=["created_at", "-created_at", "amount", "-amount",
                                     "updated_at", "-updated_at"], default="-created_at")


class AdminPaymentQuery(PaymentQuery):
    reconciliation_required = s.BooleanField(required=False)


class WebhookQuery(PageQuery):
    status = s.ChoiceField(choices=PaymentWebhookEvent.Status.choices, required=False)
    event_type = TextField(max_length=100, required=False)
    ordering = s.ChoiceField(choices=["received_at", "-received_at"], default="-received_at")


class AttemptSummary(s.ModelSerializer):
    class Meta:
        model = PaymentAttempt
        fields = ("attempt_number", "status", "created_at", "updated_at")


class PaymentSummary(s.ModelSerializer):
    order_id = s.UUIDField()
    order_number = s.CharField(source="order.order_number")
    order_status = s.ChoiceField(source="order.status", choices=Order.Status.choices)
    order_payment_status = s.ChoiceField(source="order.payment_status", choices=Order.PaymentStatus.choices)
    attempts = AttemptSummary(many=True, read_only=True)
    cod_status = s.ChoiceField(source="cod_collection.status", choices=CODCollection.Status.choices,
                               allow_null=True, default=None)
    retry_eligible = s.BooleanField(read_only=True, help_text="Subject to a fresh provider check.")

    class Meta:
        model = Payment
        fields = ("id", "order_id", "order_number", "method", "status", "order_status",
                  "order_payment_status", "amount", "currency", "captured_amount", "refunded_amount",
                  "created_at", "updated_at", "expires_at", "attempts", "cod_status", "retry_eligible")


class AdminPaymentSummary(PaymentSummary):
    class Meta(PaymentSummary.Meta):
        fields = PaymentSummary.Meta.fields + ("gateway", "gateway_mode", "gateway_order_state",
                                               "reconciliation_required", "last_reconciled_at")


class AdminAttempt(AttemptSummary):
    class Meta(AttemptSummary.Meta):
        fields = AttemptSummary.Meta.fields + ("id", "gateway_payment_id", "observed_amount_minor",
                  "observed_currency", "verification_source", "gateway_verified_at", "is_settlement",
                  "reconciliation_required")


class AdminPaymentDetail(AdminPaymentSummary):
    attempts = AdminAttempt(many=True, read_only=True)

    class Meta(AdminPaymentSummary.Meta):
        fields = AdminPaymentSummary.Meta.fields + ("gateway_order_id", "gateway_receipt",
                                                    "reconciliation_reason", "captured_at")


class CheckoutConfiguration(s.Serializer):
    payment_id = s.UUIDField()
    order_id = s.UUIDField()
    gateway = s.CharField()
    key_id = s.CharField(help_text="Public Checkout Key ID only.")
    gateway_order_id = s.CharField()
    amount_minor = s.IntegerField()
    currency = s.CharField()
    status = s.ChoiceField(choices=Payment.Status.choices)
    expires_at = s.DateTimeField()


class CollectionSummary(s.ModelSerializer):
    class Meta:
        model = CODCollection
        fields = ("id", "status", "currency", "expected_amount", "collected_amount",
                  "collected_at", "verified_at", "reconciled_at")


class CollectionDetail(CollectionSummary):
    class Meta(CollectionSummary.Meta):
        fields = CollectionSummary.Meta.fields + ("collection_number", "collection_method",
                "collector_type", "courier_name", "courier_reference", "remittance_reference", "discrepancy_reason")


class ReviewResult(s.Serializer):
    payment_id = s.UUIDField()
    status = s.ChoiceField(choices=Payment.Status.choices)
    reconciliation_required = s.BooleanField()


class RetryResult(s.Serializer):
    id = s.UUIDField()
    status = s.ChoiceField(choices=PaymentWebhookEvent.Status.choices)


class EventSummary(s.ModelSerializer):
    class Meta:
        model = PaymentWebhookEvent
        fields = ("id", "gateway_event_id", "event_type", "gateway_mode", "status", "received_at",
                  "processing_attempts", "next_retry_at", "processed_at", "error_code")


class EventDetail(EventSummary):
    class Meta(EventSummary.Meta):
        fields = EventSummary.Meta.fields + ("gateway_order_id", "gateway_payment_id",
                                             "gateway_refund_id", "signature_verified_at", "gateway_created_at")


class PaymentAPIError(s.Serializer):
    error_code = s.CharField()
    detail = s.CharField()
    errors = s.JSONField(required=False)
