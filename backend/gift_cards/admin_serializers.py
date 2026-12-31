"""Strict DRF serializers for Admin Gift Card Management APIs (FE-1F Phase 3)."""

from __future__ import annotations

from rest_framework import serializers

from core.serializers import StrictDictInputSerializer
from gift_cards.admin_services import CARD_ORDERINGS, PURCHASE_ORDERINGS
from gift_cards.models import (
    GiftCardDeliveryMode,
    GiftCardPurchaseStatus,
    GiftCardStatus,
    GiftCardTransactionType,
)


# Admin Gift Card List Query Serializer
class AdminGiftCardListQuerySerializer(StrictDictInputSerializer):
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)
    search = serializers.CharField(max_length=100, required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=GiftCardStatus.choices, required=False)
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False)
    customer_id = serializers.IntegerField(min_value=1, required=False)
    created_from = serializers.DateField(required=False)
    created_to = serializers.DateField(required=False)
    ordering = serializers.ChoiceField(
        choices=sorted(CARD_ORDERINGS.keys()), required=False, default="-created_at",
    )

    # Input Validation
    def validate(self, attrs):
        d1, d2 = attrs.get("created_from"), attrs.get("created_to")
        if d1 and d2 and d1 > d2:
            raise serializers.ValidationError({"created_from": "created_from must be on or before created_to."})
        return attrs


# Admin Gift Card Purchase List Query Serializer
class AdminGiftCardPurchaseListQuerySerializer(StrictDictInputSerializer):
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)
    search = serializers.CharField(max_length=100, required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=GiftCardPurchaseStatus.choices, required=False)
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False)
    customer_id = serializers.IntegerField(min_value=1, required=False)
    created_from = serializers.DateField(required=False)
    created_to = serializers.DateField(required=False)
    ordering = serializers.ChoiceField(
        choices=sorted(PURCHASE_ORDERINGS.keys()), required=False, default="-created_at",
    )

    # Input Validation
    def validate(self, attrs):
        d1, d2 = attrs.get("created_from"), attrs.get("created_to")
        if d1 and d2 and d1 > d2:
            raise serializers.ValidationError({"created_from": "created_from must be on or before created_to."})
        return attrs


# Admin Gift Card Stats Query Serializer
class AdminGiftCardStatsQuerySerializer(StrictDictInputSerializer):
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False)


# Admin Gift Card Reconciliation Query Serializer
class AdminGiftCardReconciliationQuerySerializer(StrictDictInputSerializer):
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False)
    card_id = serializers.UUIDField(required=False)
    mismatches_only = serializers.BooleanField(required=False, default=False)
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)


# Admin Gift Card Reason Input Serializer
class AdminGiftCardReasonInputSerializer(StrictDictInputSerializer):
    reason = serializers.CharField(min_length=5, max_length=500, trim_whitespace=True)


# ---------------------------------------------------------------------------
# Response Serializers (masked codes only — never PIN hashes or blind indexes)
# ---------------------------------------------------------------------------


# Admin Gift Card Audit Entry Serializer
class AdminGiftCardAuditEntrySerializer(serializers.Serializer):
    action = serializers.CharField(read_only=True)
    previous_status = serializers.CharField(read_only=True)
    new_status = serializers.CharField(read_only=True)
    reason = serializers.CharField(read_only=True)
    actor_id = serializers.IntegerField(read_only=True, allow_null=True)
    acted_at = serializers.DateTimeField(read_only=True)


# Admin Gift Card Summary Serializer
class AdminGiftCardSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    serial_number = serializers.CharField(read_only=True)
    masked_code = serializers.CharField(read_only=True)
    currency = serializers.CharField(read_only=True)
    initial_amount_minor = serializers.IntegerField(read_only=True)
    available_balance_minor = serializers.IntegerField(read_only=True)
    reserved_balance_minor = serializers.IntegerField(read_only=True)
    status = serializers.ChoiceField(choices=GiftCardStatus.choices, read_only=True)
    purchase_id = serializers.UUIDField(read_only=True, allow_null=True)
    original_purchaser_id = serializers.IntegerField(read_only=True, allow_null=True)
    claimed_by_id = serializers.IntegerField(read_only=True, allow_null=True)
    claimed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    activated_at = serializers.DateTimeField(read_only=True, allow_null=True)
    expires_at = serializers.DateTimeField(read_only=True, allow_null=True)
    suspended_at = serializers.DateTimeField(read_only=True, allow_null=True)
    suspension_reason = serializers.CharField(read_only=True)
    has_pin = serializers.BooleanField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


# Admin Gift Card Detail Serializer
class AdminGiftCardDetailSerializer(AdminGiftCardSummarySerializer):
    audit_history = AdminGiftCardAuditEntrySerializer(many=True, read_only=True)


# Admin Gift Card Page Serializer
class AdminGiftCardPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = AdminGiftCardSummarySerializer(many=True, read_only=True)


# Admin Gift Card Transaction Serializer
class AdminGiftCardTransactionSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    sequence = serializers.IntegerField(read_only=True)
    tx_type = serializers.ChoiceField(choices=GiftCardTransactionType.choices, read_only=True)
    currency = serializers.CharField(read_only=True)
    amount_minor = serializers.IntegerField(read_only=True)
    available_delta_minor = serializers.IntegerField(read_only=True)
    reserved_delta_minor = serializers.IntegerField(read_only=True)
    available_after_minor = serializers.IntegerField(read_only=True)
    reserved_after_minor = serializers.IntegerField(read_only=True)
    source_domain = serializers.CharField(read_only=True)
    source_id = serializers.CharField(read_only=True)
    actor_id = serializers.IntegerField(read_only=True, allow_null=True)
    reason = serializers.CharField(read_only=True)
    recorded_at = serializers.DateTimeField(read_only=True)


# Admin Gift Card Transaction Page Serializer
class AdminGiftCardTransactionPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = AdminGiftCardTransactionSerializer(many=True, read_only=True)


# Admin Gift Card Purchase Serializer
class AdminGiftCardPurchaseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    purchase_number = serializers.CharField(read_only=True)
    purchaser_id = serializers.IntegerField(read_only=True)
    payment_id = serializers.UUIDField(read_only=True, allow_null=True)
    currency = serializers.CharField(read_only=True)
    amount_minor = serializers.IntegerField(read_only=True)
    delivery_mode = serializers.ChoiceField(choices=GiftCardDeliveryMode.choices, read_only=True)
    recipient_email = serializers.CharField(read_only=True)
    status = serializers.ChoiceField(choices=GiftCardPurchaseStatus.choices, read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)
    activated_at = serializers.DateTimeField(read_only=True, allow_null=True)
    cancelled_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


# Admin Gift Card Purchase Detail Serializer
class AdminGiftCardPurchaseDetailSerializer(AdminGiftCardPurchaseSerializer):
    gift_card = AdminGiftCardSummarySerializer(read_only=True, allow_null=True)


# Admin Gift Card Purchase Page Serializer
class AdminGiftCardPurchasePageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = AdminGiftCardPurchaseSerializer(many=True, read_only=True)


# Admin Gift Card Currency Balance Serializer
class AdminGiftCardCurrencyBalanceSerializer(serializers.Serializer):
    currency = serializers.CharField(read_only=True)
    card_count = serializers.IntegerField(read_only=True)
    initial_total_minor = serializers.IntegerField(read_only=True)
    available_total_minor = serializers.IntegerField(read_only=True)
    reserved_total_minor = serializers.IntegerField(read_only=True)


# Admin Gift Card Stats Serializer
class AdminGiftCardStatsSerializer(serializers.Serializer):
    total_cards = serializers.IntegerField(read_only=True)
    pending_activation_cards = serializers.IntegerField(read_only=True)
    active_cards = serializers.IntegerField(read_only=True)
    depleted_cards = serializers.IntegerField(read_only=True)
    suspended_cards = serializers.IntegerField(read_only=True)
    expired_cards = serializers.IntegerField(read_only=True)
    cancelled_cards = serializers.IntegerField(read_only=True)
    refunded_cards = serializers.IntegerField(read_only=True)
    total_purchases = serializers.IntegerField(read_only=True)
    pending_payment_purchases = serializers.IntegerField(read_only=True)
    activated_purchases = serializers.IntegerField(read_only=True)
    balances_by_currency = AdminGiftCardCurrencyBalanceSerializer(many=True, read_only=True)


# Admin Gift Card Reconciliation Currency Serializer
class AdminGiftCardReconciliationCurrencySerializer(serializers.Serializer):
    currency = serializers.CharField(read_only=True)
    card_count = serializers.IntegerField(read_only=True)
    card_available_minor = serializers.IntegerField(read_only=True)
    card_reserved_minor = serializers.IntegerField(read_only=True)
    ledger_available_minor = serializers.IntegerField(read_only=True)
    ledger_reserved_minor = serializers.IntegerField(read_only=True)
    balanced = serializers.BooleanField(read_only=True)


# Admin Gift Card Reconciliation Item Serializer
class AdminGiftCardReconciliationItemSerializer(serializers.Serializer):
    card_id = serializers.UUIDField(read_only=True)
    serial_number = serializers.CharField(read_only=True)
    masked_code = serializers.CharField(read_only=True)
    status = serializers.ChoiceField(choices=GiftCardStatus.choices, read_only=True)
    currency = serializers.CharField(read_only=True)
    initial_amount_minor = serializers.IntegerField(read_only=True)
    card_available_minor = serializers.IntegerField(read_only=True)
    card_reserved_minor = serializers.IntegerField(read_only=True)
    ledger_available_minor = serializers.IntegerField(read_only=True)
    ledger_reserved_minor = serializers.IntegerField(read_only=True)
    transaction_count = serializers.IntegerField(read_only=True)
    sequence_contiguous = serializers.BooleanField(read_only=True)
    balanced = serializers.BooleanField(read_only=True)


# Admin Gift Card Reconciliation Response Serializer
class AdminGiftCardReconciliationResponseSerializer(serializers.Serializer):
    all_balanced = serializers.BooleanField(read_only=True)
    checked_count = serializers.IntegerField(read_only=True)
    balanced_count = serializers.IntegerField(read_only=True)
    mismatch_count = serializers.IntegerField(read_only=True)
    currency_totals = AdminGiftCardReconciliationCurrencySerializer(many=True, read_only=True)
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = AdminGiftCardReconciliationItemSerializer(many=True, read_only=True)
