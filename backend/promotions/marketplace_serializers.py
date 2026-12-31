"""Explicit DRF serializers for Marketplace Coupon & Promotion REST APIs (MV-1F.14B).

Strict request allowlists reject protected fields (``created_by``, unauthorized
``vendor_id``, usage counters, redemption status, calculated discount amounts,
allocation records, prices, and totals). Separate customer-safe, vendor, and
admin response allowlists prevent leaking funding allocations or private usage.
"""

from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers

from promotions.models import (
    CouponRedemptionStatus,
    DiscountType,
    PromotionFundingSource,
    PromotionOwnerType,
)


from core.serializers import StrictDictInputSerializer


# Strict Promo Input Serializer
class _StrictPromoInputSerializer(StrictDictInputSerializer):
    """Compatibility alias for shared ``StrictDictInputSerializer``."""


# ---------------------------------------------------------------------------
# Strict Request Serializers
# ---------------------------------------------------------------------------


# Customer Coupon Preview Input Serializer
class CustomerCouponPreviewInputSerializer(_StrictPromoInputSerializer):
    coupon_code = serializers.CharField(min_length=1, max_length=64, trim_whitespace=True)


# Vendor Coupon Create Input Serializer
class VendorCouponCreateInputSerializer(_StrictPromoInputSerializer):
    code = serializers.CharField(min_length=3, max_length=64, trim_whitespace=True)
    name = serializers.CharField(min_length=1, max_length=150, trim_whitespace=True)
    description = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    discount_type = serializers.ChoiceField(choices=DiscountType.choices)
    discount_value = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"))
    currency = serializers.CharField(max_length=3, required=False, allow_blank=True, default="")
    min_purchase_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False, default=Decimal("0.00"),
    )
    max_discount_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0.01"), required=False, allow_null=True, default=None,
    )
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    is_active = serializers.BooleanField(required=False, default=False)
    is_public = serializers.BooleanField(required=False, default=False)
    public_terms = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    global_usage_limit = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    per_customer_usage_limit = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    first_order_only = serializers.BooleanField(required=False, default=False)
    target_product_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, default=list,
    )
    target_category_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, default=list,
    )


# Admin Coupon Create Input Serializer
class AdminCouponCreateInputSerializer(VendorCouponCreateInputSerializer):
    owner_type = serializers.ChoiceField(choices=PromotionOwnerType.choices, default=PromotionOwnerType.PLATFORM)
    funding_source = serializers.ChoiceField(
        choices=PromotionFundingSource.choices, required=False, allow_null=True, default=None,
    )
    vendor_id = serializers.UUIDField(required=False, allow_null=True, default=None)


# Coupon Update Input Serializer
class CouponUpdateInputSerializer(_StrictPromoInputSerializer):
    name = serializers.CharField(min_length=1, max_length=150, trim_whitespace=True, required=False)
    description = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    discount_value = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False)
    min_purchase_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False)
    max_discount_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0.01"), allow_null=True, required=False,
    )
    starts_at = serializers.DateTimeField(required=False)
    ends_at = serializers.DateTimeField(allow_null=True, required=False)
    is_public = serializers.BooleanField(required=False)
    public_terms = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    global_usage_limit = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    per_customer_usage_limit = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    first_order_only = serializers.BooleanField(required=False)


# Empty Promo Action Serializer
class EmptyPromoActionSerializer(_StrictPromoInputSerializer):
    pass


# ---------------------------------------------------------------------------
# Shared Error & Response Serializers
# ---------------------------------------------------------------------------


# Promotion Error Serializer
class PromotionErrorSerializer(serializers.Serializer):
    error_code = serializers.CharField(read_only=True)
    detail = serializers.CharField(read_only=True)


# Customer Coupon Preview Response Serializer
class CustomerCouponPreviewResponseSerializer(serializers.Serializer):
    coupon_code = serializers.CharField(read_only=True)
    discount_type = serializers.ChoiceField(choices=DiscountType.choices, read_only=True, allow_null=True)
    eligible = serializers.BooleanField(read_only=True)
    eligible_subtotal = serializers.DecimalField(12, 2, read_only=True)
    estimated_discount = serializers.DecimalField(12, 2, read_only=True)
    currency = serializers.CharField(read_only=True, allow_blank=True)
    reason = serializers.CharField(read_only=True, allow_null=True)
    tax_policy_resolved = serializers.BooleanField(read_only=True)
    checkout_application_enabled = serializers.BooleanField(read_only=True)


# Vendor Coupon Serializer
class VendorCouponSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    code = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    owner_type = serializers.ChoiceField(choices=PromotionOwnerType.choices, read_only=True)
    funding_source = serializers.ChoiceField(choices=PromotionFundingSource.choices, read_only=True)
    discount_type = serializers.ChoiceField(choices=DiscountType.choices, read_only=True)
    discount_value = serializers.DecimalField(12, 2, read_only=True)
    currency = serializers.CharField(read_only=True)
    min_purchase_amount = serializers.DecimalField(12, 2, read_only=True)
    max_discount_amount = serializers.DecimalField(12, 2, read_only=True, allow_null=True)
    starts_at = serializers.DateTimeField(read_only=True)
    ends_at = serializers.DateTimeField(read_only=True, allow_null=True)
    is_active = serializers.BooleanField(read_only=True)
    is_public = serializers.BooleanField(read_only=True)
    public_terms = serializers.CharField(read_only=True)
    effective_status = serializers.ChoiceField(
        choices=("ACTIVE", "SCHEDULED", "EXPIRED", "INACTIVE"),
        read_only=True,
    )
    allowed_actions = serializers.ListField(child=serializers.CharField(), read_only=True)
    global_usage_limit = serializers.IntegerField(read_only=True, allow_null=True)
    per_customer_usage_limit = serializers.IntegerField(read_only=True, allow_null=True)
    first_order_only = serializers.BooleanField(read_only=True)
    target_product_ids = serializers.ListField(child=serializers.UUIDField(), read_only=True)
    target_category_ids = serializers.ListField(child=serializers.UUIDField(), read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


# Vendor Coupon Currency Total Serializer
class VendorCouponCurrencyTotalSerializer(serializers.Serializer):
    currency = serializers.CharField(read_only=True)
    redemption_count = serializers.IntegerField(read_only=True)
    total_discount = serializers.DecimalField(12, 2, read_only=True)


# Vendor Coupon Summary Serializer
class VendorCouponSummarySerializer(serializers.Serializer):
    vendor_status = serializers.CharField(read_only=True)
    as_of = serializers.DateTimeField(read_only=True)
    total_coupons = serializers.IntegerField(read_only=True)
    active_coupons = serializers.IntegerField(read_only=True)
    scheduled_coupons = serializers.IntegerField(read_only=True)
    expired_coupons = serializers.IntegerField(read_only=True)
    inactive_coupons = serializers.IntegerField(read_only=True)
    redeemed_count = serializers.IntegerField(read_only=True)
    redeemed_discount_by_currency = VendorCouponCurrencyTotalSerializer(many=True, read_only=True)
    redemption_analytics_available = serializers.BooleanField(read_only=True)
    checkout_application_enabled = serializers.BooleanField(read_only=True)


# Vendor Coupon List Serializer
class VendorCouponListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = VendorCouponSerializer(many=True, read_only=True)


# Admin Coupon Serializer
class AdminCouponSerializer(VendorCouponSerializer):
    vendor_id = serializers.UUIDField(read_only=True, allow_null=True)
    created_by_id = serializers.IntegerField(read_only=True, allow_null=True)


# Admin Coupon List Serializer
class AdminCouponListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = AdminCouponSerializer(many=True, read_only=True)


# Admin Coupon Redemption Serializer
class AdminCouponRedemptionSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    coupon_id = serializers.UUIDField(read_only=True)
    customer_id = serializers.IntegerField(read_only=True)
    checkout_session_id = serializers.UUIDField(read_only=True, allow_null=True)
    order_id = serializers.UUIDField(read_only=True, allow_null=True)
    status = serializers.ChoiceField(choices=CouponRedemptionStatus.choices, read_only=True)
    currency = serializers.CharField(read_only=True)
    discount_amount = serializers.DecimalField(12, 2, read_only=True)
    funding_source = serializers.ChoiceField(choices=PromotionFundingSource.choices, read_only=True)
    reserved_at = serializers.DateTimeField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True, allow_null=True)
    redeemed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    released_at = serializers.DateTimeField(read_only=True, allow_null=True)
    release_reason = serializers.CharField(read_only=True)


# Admin Coupon Redemption List Serializer
class AdminCouponRedemptionListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = AdminCouponRedemptionSerializer(many=True, read_only=True)


# ---------------------------------------------------------------------------
# Public Offer Discovery Serializers (FE-1C — zero internal/private fields)
# ---------------------------------------------------------------------------


# Public Offer Vendor Serializer
class PublicOfferVendorSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    store_name = serializers.CharField(read_only=True)
    slug = serializers.CharField(read_only=True)


# Public Offer Entity Ref Serializer
class PublicOfferEntityRefSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(read_only=True)
    slug = serializers.CharField(read_only=True)


# Public Offer Eligibility Scope Serializer
class PublicOfferEligibilityScopeSerializer(serializers.Serializer):
    applies_to_all_products = serializers.BooleanField(read_only=True)
    applies_to_all_categories = serializers.BooleanField(read_only=True)
    products = PublicOfferEntityRefSerializer(many=True, read_only=True)
    categories = PublicOfferEntityRefSerializer(many=True, read_only=True)


# Public Offer Serializer
class PublicOfferSerializer(serializers.Serializer):
    code = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    public_terms = serializers.CharField(read_only=True)
    scope = serializers.ChoiceField(choices=PromotionOwnerType.choices, read_only=True)
    vendor = PublicOfferVendorSerializer(read_only=True, allow_null=True)
    discount_type = serializers.ChoiceField(
        choices=(DiscountType.PERCENTAGE, DiscountType.FIXED_AMOUNT),
        read_only=True,
    )
    discount_value = serializers.DecimalField(12, 2, read_only=True)
    currency = serializers.CharField(read_only=True, allow_blank=True)
    min_purchase_amount = serializers.DecimalField(12, 2, read_only=True)
    max_discount_amount = serializers.DecimalField(12, 2, read_only=True, allow_null=True)
    starts_at = serializers.DateTimeField(read_only=True)
    ends_at = serializers.DateTimeField(read_only=True, allow_null=True)
    eligibility_scope = PublicOfferEligibilityScopeSerializer(read_only=True)
    discovery_only = serializers.BooleanField(read_only=True)
    tax_policy_resolved = serializers.BooleanField(read_only=True)
    checkout_application_enabled = serializers.BooleanField(read_only=True)


# Public Offer List Serializer
class PublicOfferListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    discovery_only = serializers.BooleanField(read_only=True)
    tax_policy_resolved = serializers.BooleanField(read_only=True)
    checkout_application_enabled = serializers.BooleanField(read_only=True)
    results = PublicOfferSerializer(many=True, read_only=True)
