"""Explicit DRF serializers for Marketplace Payment REST APIs (MV-1F.12C).

Strict input allowlists reject unknown/protected financial fields.
Response allowlists never expose gateway secrets, raw signatures, raw webhook
payloads, internal reconciliation notes, or unrelated vendor details.
"""

from __future__ import annotations

from rest_framework import serializers

from orders.models import PaymentMethod
from payments.models import AttemptStatus, GatewayOrderState, PaymentStatus


from core.serializers import StrictDictInputSerializer


# Strict Payment Input Serializer
class _StrictPaymentInputSerializer(StrictDictInputSerializer):
    """Compatibility alias for shared ``StrictDictInputSerializer``."""


# ---------------------------------------------------------------------------
# Strict Request Serializers
# ---------------------------------------------------------------------------


# Marketplace Payment Initiate Input Serializer
class MarketplacePaymentInitiateInputSerializer(_StrictPaymentInputSerializer):
    order_id = serializers.UUIDField()


# Marketplace Payment Verify Input Serializer
class MarketplacePaymentVerifyInputSerializer(_StrictPaymentInputSerializer):
    razorpay_order_id = serializers.RegexField(r"^order_[A-Za-z0-9]{1,90}\Z", max_length=100)
    razorpay_payment_id = serializers.RegexField(r"^pay_[A-Za-z0-9]{1,90}\Z", max_length=100)
    razorpay_signature = serializers.RegexField(r"^[a-f0-9]{64}\Z", max_length=64)


# Empty Marketplace Payment Action Serializer
class EmptyMarketplacePaymentActionSerializer(_StrictPaymentInputSerializer):
    """Strict empty body for COD authorization boundary."""


# Marketplace Payment Reconcile Input Serializer
class MarketplacePaymentReconcileInputSerializer(_StrictPaymentInputSerializer):
    gateway_order_id = serializers.RegexField(
        r"^order_[A-Za-z0-9]{1,90}\Z", max_length=100, required=False, allow_null=True, default=None,
    )
    payment_id = serializers.RegexField(
        r"^pay_[A-Za-z0-9]{1,90}\Z", max_length=100, required=False, allow_null=True, default=None,
    )

    # Input Validation
    def validate(self, attrs):
        has_order = bool(attrs.get("gateway_order_id"))
        has_payment = bool(attrs.get("payment_id"))
        if has_order == has_payment:
            raise serializers.ValidationError(
                "Provide exactly one of 'gateway_order_id' or 'payment_id'."
            )
        return attrs


# ---------------------------------------------------------------------------
# Customer & Admin Response Serializers (NO secrets or raw signatures)
# ---------------------------------------------------------------------------


# Marketplace Payment Error Serializer
class MarketplacePaymentErrorSerializer(serializers.Serializer):
    error_code = serializers.CharField(read_only=True)
    detail = serializers.CharField(read_only=True)


# Marketplace Attempt Summary Serializer
class MarketplaceAttemptSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    attempt_number = serializers.IntegerField(read_only=True)
    status = serializers.ChoiceField(choices=AttemptStatus.choices, read_only=True)
    is_settlement = serializers.BooleanField(read_only=True)
    reconciliation_required = serializers.BooleanField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    captured_at = serializers.DateTimeField(read_only=True, allow_null=True)
    failed_at = serializers.DateTimeField(read_only=True, allow_null=True)


# Marketplace Payment Init Response Serializer
class MarketplacePaymentInitResponseSerializer(serializers.Serializer):
    payment_id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    method = serializers.ChoiceField(choices=PaymentMethod.choices, read_only=True)
    status = serializers.ChoiceField(choices=PaymentStatus.choices, read_only=True)
    gateway = serializers.CharField(read_only=True, allow_null=True)
    gateway_mode = serializers.CharField(read_only=True, allow_null=True)
    gateway_order_state = serializers.ChoiceField(choices=GatewayOrderState.choices, read_only=True)
    gateway_order_id = serializers.CharField(read_only=True, allow_null=True)
    public_key_id = serializers.CharField(read_only=True, allow_null=True)
    amount_minor = serializers.IntegerField(read_only=True)
    currency = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True, allow_null=True)
    reused = serializers.BooleanField(read_only=True)


# Marketplace Payment Detail Serializer
class MarketplacePaymentDetailSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    order_number = serializers.CharField(read_only=True)
    method = serializers.ChoiceField(choices=PaymentMethod.choices, read_only=True)
    status = serializers.ChoiceField(choices=PaymentStatus.choices, read_only=True)
    currency = serializers.CharField(read_only=True)
    amount = serializers.DecimalField(18, 2, read_only=True)
    captured_amount = serializers.DecimalField(18, 2, read_only=True)
    refunded_amount = serializers.DecimalField(18, 2, read_only=True)
    expires_at = serializers.DateTimeField(read_only=True, allow_null=True)
    gateway = serializers.CharField(read_only=True, allow_null=True)
    gateway_mode = serializers.CharField(read_only=True, allow_null=True)
    gateway_order_state = serializers.ChoiceField(choices=GatewayOrderState.choices, read_only=True)
    gateway_order_id = serializers.CharField(read_only=True, allow_null=True)
    reconciliation_required = serializers.BooleanField(read_only=True)
    payment_eligibility_status = serializers.CharField(read_only=True)
    is_payment_ready = serializers.BooleanField(read_only=True)
    is_customer_purchasable = serializers.BooleanField(read_only=True)
    attempts = MarketplaceAttemptSummarySerializer(many=True, read_only=True)


# Marketplace Payment Verify Response Serializer
class MarketplacePaymentVerifyResponseSerializer(serializers.Serializer):
    payment_id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    order_status = serializers.CharField(read_only=True)
    order_payment_status = serializers.CharField(read_only=True)
    payment_status = serializers.ChoiceField(choices=PaymentStatus.choices, read_only=True)
    attempt_id = serializers.UUIDField(read_only=True)
    attempt_status = serializers.ChoiceField(choices=AttemptStatus.choices, read_only=True)
    is_settlement = serializers.BooleanField(read_only=True)
    reconciliation_required = serializers.BooleanField(read_only=True)


# Admin Marketplace Payment Summary Serializer
class AdminMarketplacePaymentSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    order_number = serializers.CharField(read_only=True)
    method = serializers.ChoiceField(choices=PaymentMethod.choices, read_only=True)
    status = serializers.ChoiceField(choices=PaymentStatus.choices, read_only=True)
    currency = serializers.CharField(read_only=True)
    amount = serializers.DecimalField(18, 2, read_only=True)
    captured_amount = serializers.DecimalField(18, 2, read_only=True)
    refunded_amount = serializers.DecimalField(18, 2, read_only=True)
    gateway = serializers.CharField(read_only=True, allow_null=True)
    gateway_mode = serializers.CharField(read_only=True, allow_null=True)
    gateway_order_state = serializers.ChoiceField(choices=GatewayOrderState.choices, read_only=True)
    gateway_order_id = serializers.CharField(read_only=True, allow_null=True)
    reconciliation_required = serializers.BooleanField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True, allow_null=True)


# Admin Marketplace Payment List Serializer
class AdminMarketplacePaymentListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = AdminMarketplacePaymentSummarySerializer(many=True, read_only=True)


# Admin Marketplace Attempt Serializer
class AdminMarketplaceAttemptSerializer(MarketplaceAttemptSummarySerializer):
    gateway = serializers.CharField(read_only=True)
    gateway_mode = serializers.CharField(read_only=True)
    gateway_payment_id = serializers.CharField(read_only=True, allow_null=True)
    observed_amount_minor = serializers.IntegerField(read_only=True, allow_null=True)
    observed_currency = serializers.CharField(read_only=True, allow_null=True)
    verification_source = serializers.CharField(read_only=True, allow_null=True)
    authorized_at = serializers.DateTimeField(read_only=True, allow_null=True)
    gateway_verified_at = serializers.DateTimeField(read_only=True, allow_null=True)


# Admin Marketplace Payment Detail Serializer
class AdminMarketplacePaymentDetailSerializer(AdminMarketplacePaymentSummarySerializer):
    reconciliation_reason = serializers.CharField(read_only=True)
    last_reconciled_at = serializers.DateTimeField(read_only=True, allow_null=True)
    order_status = serializers.CharField(read_only=True)
    order_payment_status = serializers.CharField(read_only=True)
    attempts = AdminMarketplaceAttemptSerializer(many=True, read_only=True)
