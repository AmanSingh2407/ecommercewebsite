"""Explicit DRF serializers for Vendor Offer, Admin Moderation, Pricing, and Customer Catalog APIs.

Security rules:
- Zero ``fields = "__all__"``.
- Input serializers inherit ``_StrictOfferInputSerializer`` and reject unknown
  or protected fields (e.g. ``vendor_id``, ``status``, ``reviewed_by``,
  ``admin_suspended``, ``calculated_price``).
- Customer response serializers expose strictly public fields — zero KYC, bank,
  private contacts, rejection/suspension reasons, review history, or permissions.
"""

from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers


from core.serializers import StrictDictInputSerializer


# Strict Offer Input Serializer
class _StrictOfferInputSerializer(StrictDictInputSerializer):
    """Compatibility alias for shared ``StrictDictInputSerializer``."""


# ---------------------------------------------------------------------------
# Master discovery serializers (Vendor-facing)
# ---------------------------------------------------------------------------


# Master Product Summary Serializer
class MasterProductSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(read_only=True)
    slug = serializers.CharField(read_only=True)
    sku = serializers.CharField(read_only=True)
    category_id = serializers.UUIDField(read_only=True)
    brand_id = serializers.UUIDField(read_only=True, allow_null=True)


# Master Product Detail Serializer
class MasterProductDetailSerializer(MasterProductSummarySerializer):
    description = serializers.CharField(read_only=True)
    attributes = serializers.JSONField(read_only=True)


# Master Variant Summary Serializer
class MasterVariantSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    product_id = serializers.UUIDField(read_only=True)
    sku = serializers.CharField(read_only=True)
    attributes = serializers.JSONField(read_only=True)


# ---------------------------------------------------------------------------
# Vendor offer & lifecycle serializers
# ---------------------------------------------------------------------------


# Vendor Offer Create Serializer
class VendorOfferCreateSerializer(_StrictOfferInputSerializer):
    product_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    seller_sku = serializers.CharField(max_length=100, allow_blank=False, trim_whitespace=True)


# Vendor Offer Update Serializer
class VendorOfferUpdateSerializer(_StrictOfferInputSerializer):
    """Identity fields are immutable; any submitted field delegates to service refusal."""

    seller_sku = serializers.CharField(max_length=100, required=False, allow_blank=False, trim_whitespace=True)


# Vendor Offer Action Serializer
class VendorOfferActionSerializer(_StrictOfferInputSerializer):
    """Empty strict body for submit / resubmit / withdraw / deactivate / reactivate."""


# Seller Review Summary Serializer
class SellerReviewSummarySerializer(serializers.Serializer):
    revision = serializers.IntegerField(read_only=True)
    status = serializers.CharField(read_only=True)
    submitted_at = serializers.DateTimeField(read_only=True)
    reviewed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    rejection_reason = serializers.CharField(read_only=True, allow_null=True)


# Vendor Offer Summary Serializer
class VendorOfferSummarySerializer(serializers.Serializer):
    offer_id = serializers.UUIDField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    product_id = serializers.UUIDField(read_only=True)
    variant_id = serializers.UUIDField(read_only=True, allow_null=True)
    seller_sku = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    seller_disabled = serializers.BooleanField(read_only=True)
    admin_suspended = serializers.BooleanField(read_only=True)
    available_actions = serializers.ListField(child=serializers.CharField(), read_only=True)
    latest_submission = SellerReviewSummarySerializer(read_only=True, allow_null=True)
    review_history = SellerReviewSummarySerializer(many=True, read_only=True)


# ---------------------------------------------------------------------------
# Vendor offer pricing & bulk tier serializers
# ---------------------------------------------------------------------------


# Bulk Price Tier Input Serializer
class BulkPriceTierInputSerializer(_StrictOfferInputSerializer):
    min_quantity = serializers.IntegerField(min_value=1)
    max_quantity = serializers.IntegerField(min_value=1, required=False, allow_null=True, default=None)
    unit_selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"))


# Bulk Price Tier Replace Serializer
class BulkPriceTierReplaceSerializer(_StrictOfferInputSerializer):
    tiers = BulkPriceTierInputSerializer(many=True)


# Bulk Price Tier Response Serializer
class BulkPriceTierResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    min_quantity = serializers.IntegerField(read_only=True)
    max_quantity = serializers.IntegerField(read_only=True, allow_null=True)
    unit_selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    is_active = serializers.BooleanField(read_only=True)


# Offer Price Create Serializer
class OfferPriceCreateSerializer(_StrictOfferInputSerializer):
    currency = serializers.RegexField(r"\A[A-Za-z]{3}\Z", trim_whitespace=True)
    mrp = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"))
    selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"))
    tax_rate_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    is_tax_inclusive = serializers.BooleanField(required=False, allow_null=True, default=None)
    effective_from = serializers.DateTimeField(required=False, allow_null=True, default=None)
    effective_until = serializers.DateTimeField(required=False, allow_null=True, default=None)
    is_active = serializers.BooleanField(required=False, default=True)


# Offer Price Update Serializer
class OfferPriceUpdateSerializer(_StrictOfferInputSerializer):
    mrp = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False)
    selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.00"), required=False)
    tax_rate_id = serializers.UUIDField(required=False, allow_null=True)
    is_tax_inclusive = serializers.BooleanField(required=False, allow_null=True)
    effective_from = serializers.DateTimeField(required=False, allow_null=True)
    effective_until = serializers.DateTimeField(required=False, allow_null=True)

    # Input Validation
    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one updatable pricing field.")
        return attrs


# Offer Price Response Serializer
class OfferPriceResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    offer_id = serializers.UUIDField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    currency = serializers.CharField(read_only=True)
    mrp = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    tax_rate_id = serializers.UUIDField(read_only=True, allow_null=True)
    tax_rate_code = serializers.CharField(read_only=True, allow_null=True)
    is_tax_inclusive = serializers.BooleanField(read_only=True, allow_null=True)
    effective_from = serializers.DateTimeField(read_only=True, allow_null=True)
    effective_until = serializers.DateTimeField(read_only=True, allow_null=True)
    is_active = serializers.BooleanField(read_only=True)
    bulk_tiers = BulkPriceTierResponseSerializer(many=True, read_only=True)


# Offer Price History Response Serializer
class OfferPriceHistoryResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    offer_id = serializers.UUIDField(read_only=True)
    offer_price_id = serializers.UUIDField(read_only=True, allow_null=True)
    sequence = serializers.IntegerField(read_only=True)
    action = serializers.CharField(read_only=True)
    actor_id = serializers.IntegerField(read_only=True)
    currency = serializers.CharField(read_only=True)
    mrp = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    tax_rate_id = serializers.UUIDField(read_only=True, allow_null=True)
    is_tax_inclusive = serializers.BooleanField(read_only=True, allow_null=True)
    effective_from = serializers.DateTimeField(read_only=True, allow_null=True)
    effective_until = serializers.DateTimeField(read_only=True, allow_null=True)
    is_active = serializers.BooleanField(read_only=True)
    bulk_tiers_snapshot = serializers.ListField(child=serializers.DictField(), read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


# ---------------------------------------------------------------------------
# Administrative offer moderation serializers
# ---------------------------------------------------------------------------


# Admin Offer Approve Serializer
class AdminOfferApproveSerializer(_StrictOfferInputSerializer):
    review_id = serializers.UUIDField(required=False, allow_null=True, default=None)


# Admin Offer Reject Serializer
class AdminOfferRejectSerializer(_StrictOfferInputSerializer):
    rejection_reason = serializers.CharField(max_length=255, allow_blank=False, trim_whitespace=True)
    review_id = serializers.UUIDField(required=False, allow_null=True, default=None)


# Admin Offer Reason Serializer
class AdminOfferReasonSerializer(_StrictOfferInputSerializer):
    reason = serializers.CharField(max_length=255, allow_blank=False, trim_whitespace=True)


# Admin Review Entry Serializer
class AdminReviewEntrySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    revision = serializers.IntegerField(read_only=True)
    status = serializers.CharField(read_only=True)
    submitted_by_id = serializers.IntegerField(read_only=True)
    submitted_at = serializers.DateTimeField(read_only=True)
    reviewed_by_id = serializers.IntegerField(read_only=True, allow_null=True)
    reviewed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    rejection_reason = serializers.CharField(read_only=True, allow_null=True)


# Admin Event Entry Serializer
class AdminEventEntrySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    sequence = serializers.IntegerField(read_only=True)
    action = serializers.CharField(read_only=True)
    actor_id = serializers.IntegerField(read_only=True)
    withdrawal_id = serializers.UUIDField(read_only=True, allow_null=True)
    reason = serializers.CharField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)


# Admin Offer Summary Serializer
class AdminOfferSummarySerializer(serializers.Serializer):
    offer_id = serializers.UUIDField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    product_id = serializers.UUIDField(read_only=True)
    variant_id = serializers.UUIDField(read_only=True, allow_null=True)
    seller_sku = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    seller_disabled = serializers.BooleanField(read_only=True)
    admin_suspended = serializers.BooleanField(read_only=True)
    vendor_eligible = serializers.BooleanField(read_only=True)
    target_visible = serializers.BooleanField(read_only=True)
    is_customer_purchasable = serializers.BooleanField(read_only=True)
    latest_submission = AdminReviewEntrySerializer(read_only=True, allow_null=True)
    latest_event = AdminEventEntrySerializer(read_only=True, allow_null=True)
    available_admin_actions = serializers.ListField(child=serializers.CharField(), read_only=True)


# Admin Offer History Serializer
class AdminOfferHistorySerializer(serializers.Serializer):
    offer_id = serializers.UUIDField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    reviews = AdminReviewEntrySerializer(many=True, read_only=True)
    events = AdminEventEntrySerializer(many=True, read_only=True)


# ---------------------------------------------------------------------------
# Customer marketplace catalog serializers (strictly public fields)
# ---------------------------------------------------------------------------


# Public Seller Serializer
class PublicSellerSerializer(serializers.Serializer):
    vendor_id = serializers.UUIDField(read_only=True)
    store_name = serializers.CharField(read_only=True, allow_null=True)
    slug = serializers.CharField(read_only=True, allow_null=True)


# Public Image Serializer
class PublicImageSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    url = serializers.CharField(read_only=True)
    alt_text = serializers.CharField(read_only=True)
    is_primary = serializers.BooleanField(read_only=True)
    display_order = serializers.IntegerField(read_only=True)
    variant_id = serializers.UUIDField(read_only=True, allow_null=True)


# Public Offer Price Serializer
class PublicOfferPriceSerializer(serializers.Serializer):
    offer_price_id = serializers.UUIDField(read_only=True)
    currency = serializers.CharField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    applied_bulk_tier_id = serializers.UUIDField(read_only=True, allow_null=True)
    mrp = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    unit_selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    unit_base_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    unit_tax_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    unit_final_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    unit_discount_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    discount_percentage = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True)
    tax_rate_code = serializers.CharField(read_only=True, allow_null=True)
    tax_percentage = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True)
    is_tax_inclusive = serializers.BooleanField(read_only=True)
    line_base_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    line_tax_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    line_final_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    line_discount_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)


# Public Stock Availability Serializer
class PublicStockAvailabilitySerializer(serializers.Serializer):
    stock_status = serializers.CharField(read_only=True)
    in_stock = serializers.BooleanField(read_only=True)
    available_for_requested_quantity = serializers.BooleanField(read_only=True)


# Customer Offer Serializer
class CustomerOfferSerializer(serializers.Serializer):
    offer_id = serializers.UUIDField(read_only=True)
    product_id = serializers.UUIDField(read_only=True)
    variant_id = serializers.UUIDField(read_only=True, allow_null=True)
    seller_sku = serializers.CharField(read_only=True)
    seller = PublicSellerSerializer(read_only=True)
    price = PublicOfferPriceSerializer(read_only=True)
    is_catalog_eligible = serializers.BooleanField(read_only=True)
    is_customer_purchasable = serializers.BooleanField(read_only=True)
    stock_availability = PublicStockAvailabilitySerializer(read_only=True, allow_null=True)


# Product Price Summary Serializer
class ProductPriceSummarySerializer(serializers.Serializer):
    currency = serializers.CharField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    min_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    max_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    eligible_seller_count = serializers.IntegerField(read_only=True)


# Customer Variant Serializer
class CustomerVariantSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    sku = serializers.CharField(read_only=True)
    attributes = serializers.JSONField(read_only=True)
    display_order = serializers.IntegerField(read_only=True)
    price_summary = ProductPriceSummarySerializer(read_only=True, allow_null=True)
    images = PublicImageSerializer(many=True, read_only=True)
    stock_availability = PublicStockAvailabilitySerializer(read_only=True, allow_null=True)


# Customer Product Card Serializer
class CustomerProductCardSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(read_only=True)
    slug = serializers.CharField(read_only=True)
    sku = serializers.CharField(read_only=True)
    category_id = serializers.UUIDField(read_only=True)
    category_name = serializers.CharField(read_only=True)
    brand_id = serializers.UUIDField(read_only=True, allow_null=True)
    brand_name = serializers.CharField(read_only=True, allow_null=True)
    primary_image_url = serializers.CharField(read_only=True, allow_null=True)
    price_summary = ProductPriceSummarySerializer(read_only=True)
    stock_availability = PublicStockAvailabilitySerializer(read_only=True, allow_null=True)


# Customer Product Page Serializer
class CustomerProductPageSerializer(serializers.Serializer):
    results = CustomerProductCardSerializer(many=True, read_only=True)
    total_count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)


# Customer Product Detail Serializer
class CustomerProductDetailSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(read_only=True)
    slug = serializers.CharField(read_only=True)
    sku = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    attributes = serializers.JSONField(read_only=True)
    category = serializers.DictField(read_only=True)
    brand = serializers.DictField(read_only=True, allow_null=True)
    images = PublicImageSerializer(many=True, read_only=True)
    variants = CustomerVariantSerializer(many=True, read_only=True)
    offers = CustomerOfferSerializer(many=True, read_only=True)
    price_summary = ProductPriceSummarySerializer(read_only=True, allow_null=True)
    is_customer_purchasable = serializers.BooleanField(read_only=True)
    stock_availability = PublicStockAvailabilitySerializer(read_only=True, allow_null=True)


# Customer Offer Select Serializer
class CustomerOfferSelectSerializer(_StrictOfferInputSerializer):
    offer_id = serializers.UUIDField()
    product_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    currency = serializers.RegexField(r"\A[A-Za-z]{3}\Z", trim_whitespace=True)
    quantity = serializers.IntegerField(min_value=1, required=False, default=1)


# Selected Customer Offer Serializer
class SelectedCustomerOfferSerializer(serializers.Serializer):
    offer_id = serializers.UUIDField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    product_id = serializers.UUIDField(read_only=True)
    variant_id = serializers.UUIDField(read_only=True, allow_null=True)
    seller_sku = serializers.CharField(read_only=True)
    seller = PublicSellerSerializer(read_only=True)
    price = PublicOfferPriceSerializer(read_only=True)
    as_of = serializers.DateTimeField(read_only=True)
    is_price_reservation = serializers.BooleanField(read_only=True)
    is_customer_purchasable = serializers.BooleanField(read_only=True)
    stock_availability = PublicStockAvailabilitySerializer(read_only=True, allow_null=True)
