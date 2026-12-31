"""Strict DRF serializers for Gift Card Customer REST APIs (FE-1F Phase 2).

Never accepts client-supplied balances, statuses, payment states, or card IDs
during purchase initiation. Never exposes ``code_blind_index``,
``code_key_version``, ``pin_hash``, internal ``actor_id``, or plaintext codes.
"""

from __future__ import annotations

from rest_framework import serializers

from core.serializers import StrictDictInputSerializer
from gift_cards.models import (
    GiftCardDeliveryMode,
    GiftCardPurchaseStatus,
    GiftCardStatus,
    GiftCardTransactionType,
    MAX_MINOR,
)


# Gift Card List Query Serializer
class GiftCardListQuerySerializer(StrictDictInputSerializer):
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)
    status = serializers.ChoiceField(choices=GiftCardStatus.choices, required=False)
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False)


# Gift Card Pagination Query Serializer
class GiftCardPaginationQuerySerializer(StrictDictInputSerializer):
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)


# Gift Card Purchase Create Input Serializer
class GiftCardPurchaseCreateInputSerializer(StrictDictInputSerializer):
    currency = serializers.RegexField(r"^[A-Za-z]{3}$")
    amount_minor = serializers.IntegerField(min_value=1, max_value=MAX_MINOR)
    delivery_mode = serializers.ChoiceField(
        choices=GiftCardDeliveryMode.choices,
        required=False,
        default=GiftCardDeliveryMode.SELF,
    )
    recipient_email = serializers.EmailField(
        max_length=254, required=False, allow_blank=True, default="",
    )


# Gift Card Balance Check Input Serializer
class GiftCardBalanceCheckInputSerializer(StrictDictInputSerializer):
    code = serializers.CharField(min_length=20, max_length=64, trim_whitespace=True)
    pin = serializers.RegexField(
        r"^[0-9]{6}$", required=False, allow_blank=True, default="",
    )


# Gift Card Redeem Input Serializer
class GiftCardRedeemInputSerializer(StrictDictInputSerializer):
    card_id = serializers.UUIDField(required=False, allow_null=True)
    code = serializers.CharField(
        min_length=20, max_length=64, required=False, allow_blank=True, default="",
        trim_whitespace=True,
    )
    pin = serializers.RegexField(
        r"^[0-9]{6}$", required=False, allow_blank=True, default="",
    )
    amount_minor = serializers.IntegerField(min_value=1, max_value=MAX_MINOR)
    currency = serializers.RegexField(r"^[A-Za-z]{3}$")
    checkout_session_id = serializers.UUIDField(required=False, allow_null=True, default=None)


# ---------------------------------------------------------------------------
# Safe Read-Only Response Serializers
# ---------------------------------------------------------------------------


# Gift Card Customer Serializer
class GiftCardCustomerSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    serial_number = serializers.CharField(read_only=True)
    masked_code = serializers.CharField(read_only=True)
    currency = serializers.CharField(read_only=True)
    initial_amount_minor = serializers.IntegerField(read_only=True)
    available_balance_minor = serializers.IntegerField(read_only=True)
    reserved_balance_minor = serializers.IntegerField(read_only=True)
    status = serializers.ChoiceField(choices=GiftCardStatus.choices, read_only=True)
    claimed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    activated_at = serializers.DateTimeField(read_only=True, allow_null=True)
    expires_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)


# Gift Card Page Serializer
class GiftCardPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = GiftCardCustomerSerializer(many=True, read_only=True)


# Gift Card Purchase Serializer
class GiftCardPurchaseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    purchase_number = serializers.CharField(read_only=True)
    currency = serializers.CharField(read_only=True)
    amount_minor = serializers.IntegerField(read_only=True)
    delivery_mode = serializers.ChoiceField(choices=GiftCardDeliveryMode.choices, read_only=True)
    recipient_email = serializers.CharField(read_only=True)
    status = serializers.ChoiceField(choices=GiftCardPurchaseStatus.choices, read_only=True)
    payment_required = serializers.BooleanField(read_only=True)
    live_purchase_enabled = serializers.BooleanField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)
    activated_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)


# Gift Card Purchase Page Serializer
class GiftCardPurchasePageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = GiftCardPurchaseSerializer(many=True, read_only=True)


# Gift Card Balance Response Serializer
class GiftCardBalanceResponseSerializer(serializers.Serializer):
    serial_number = serializers.CharField(read_only=True)
    masked_code = serializers.CharField(read_only=True)
    currency = serializers.CharField(read_only=True)
    available_balance_minor = serializers.IntegerField(read_only=True)
    reserved_balance_minor = serializers.IntegerField(read_only=True)
    status = serializers.ChoiceField(choices=GiftCardStatus.choices, read_only=True)
    is_usable = serializers.BooleanField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True, allow_null=True)
    live_redemption_enabled = serializers.BooleanField(read_only=True)


# Gift Card Transaction Customer Serializer
class GiftCardTransactionCustomerSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    sequence = serializers.IntegerField(read_only=True)
    tx_type = serializers.ChoiceField(choices=GiftCardTransactionType.choices, read_only=True)
    currency = serializers.CharField(read_only=True)
    amount_minor = serializers.IntegerField(read_only=True)
    available_delta_minor = serializers.IntegerField(read_only=True)
    reserved_delta_minor = serializers.IntegerField(read_only=True)
    available_after_minor = serializers.IntegerField(read_only=True)
    reserved_after_minor = serializers.IntegerField(read_only=True)
    reason = serializers.CharField(read_only=True)
    recorded_at = serializers.DateTimeField(read_only=True)


# Gift Card Transaction Page Serializer
class GiftCardTransactionPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = GiftCardTransactionCustomerSerializer(many=True, read_only=True)


# Gift Card Error Serializer
class GiftCardErrorSerializer(serializers.Serializer):
    error_code = serializers.CharField(read_only=True)
    detail = serializers.CharField(read_only=True)
