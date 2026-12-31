"""Explicit DRF serializers for Marketplace Cart & Wishlist REST APIs (MV-1F.9B).

Security guarantees:
- Zero ``fields = "__all__"``.
- All input serializers reject unknown and protected fields (e.g. ``vendor_id``,
  ``customer_id``, ``unit_final_price``, ``added_unit_price``, ``tax_amount``,
  ``discount_amount``, ``reserved_quantity``, ``warehouse_id``,
  ``is_customer_purchasable``).
"""

from __future__ import annotations

from rest_framework import serializers


from core.serializers import StrictDictInputSerializer


# Strict Cart Input Serializer
class _StrictCartInputSerializer(StrictDictInputSerializer):
    """Compatibility alias for shared ``StrictDictInputSerializer``."""


# ---------------------------------------------------------------------------
# Marketplace Cart Request Serializers
# ---------------------------------------------------------------------------


# Add Offer To Cart Serializer
class AddOfferToCartSerializer(_StrictCartInputSerializer):
    offer_id = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1, required=False, default=1)


# Update Marketplace Cart Item Serializer
class UpdateMarketplaceCartItemSerializer(_StrictCartInputSerializer):
    quantity = serializers.IntegerField(min_value=1)


# Empty Marketplace Cart Action Serializer
class EmptyMarketplaceCartActionSerializer(_StrictCartInputSerializer):
    """Strict empty body for validate / merge actions."""


# ---------------------------------------------------------------------------
# Marketplace Cart Response Serializers
# ---------------------------------------------------------------------------


# Marketplace Line Pricing Serializer
class MarketplaceLinePricingSerializer(serializers.Serializer):
    mrp = serializers.CharField(read_only=True)
    unit_selling_price = serializers.CharField(read_only=True)
    unit_base_price = serializers.CharField(read_only=True)
    unit_tax_amount = serializers.CharField(read_only=True)
    unit_final_price = serializers.CharField(read_only=True)
    unit_discount_amount = serializers.CharField(read_only=True)
    discount_percentage = serializers.CharField(read_only=True)
    tax_percentage = serializers.CharField(read_only=True)
    is_tax_inclusive = serializers.BooleanField(read_only=True)
    bulk_tier_applied = serializers.BooleanField(read_only=True)


# Marketplace Cart Item Response Serializer
class MarketplaceCartItemResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    offer_id = serializers.UUIDField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    vendor_store_name = serializers.CharField(read_only=True, allow_null=True)
    vendor_slug = serializers.CharField(read_only=True, allow_null=True)
    product_id = serializers.UUIDField(read_only=True)
    variant_id = serializers.UUIDField(read_only=True, allow_null=True)
    seller_sku = serializers.CharField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    currency = serializers.CharField(read_only=True)
    is_available = serializers.BooleanField(read_only=True)
    unavailable_reason = serializers.CharField(read_only=True, allow_null=True)
    stock_status = serializers.CharField(read_only=True)
    in_stock = serializers.BooleanField(read_only=True)
    available_for_requested_quantity = serializers.BooleanField(read_only=True)
    reference_unit_price = serializers.CharField(read_only=True, allow_null=True)
    reference_currency = serializers.CharField(read_only=True, allow_null=True)
    price_changed = serializers.BooleanField(read_only=True)
    price_change_kind = serializers.CharField(read_only=True)
    pricing = MarketplaceLinePricingSerializer(read_only=True, allow_null=True)
    line_subtotal = serializers.CharField(read_only=True, allow_null=True)
    line_tax = serializers.CharField(read_only=True, allow_null=True)
    line_discount = serializers.CharField(read_only=True, allow_null=True)
    line_total = serializers.CharField(read_only=True, allow_null=True)


# Marketplace Vendor Group Serializer
class MarketplaceVendorGroupSerializer(serializers.Serializer):
    vendor_id = serializers.UUIDField(read_only=True)
    store_name = serializers.CharField(read_only=True, allow_null=True)
    slug = serializers.CharField(read_only=True, allow_null=True)
    item_count = serializers.IntegerField(read_only=True)
    total_quantity = serializers.IntegerField(read_only=True)
    subtotal = serializers.CharField(read_only=True)
    tax_total = serializers.CharField(read_only=True)
    discount_total = serializers.CharField(read_only=True)
    final_total = serializers.CharField(read_only=True)
    has_unavailable_items = serializers.BooleanField(read_only=True)
    availability_status = serializers.CharField(read_only=True)
    items = MarketplaceCartItemResponseSerializer(many=True, read_only=True)


# Marketplace Cart Summary Serializer
class MarketplaceCartSummarySerializer(serializers.Serializer):
    cart_id = serializers.UUIDField(read_only=True, allow_null=True)
    scope = serializers.CharField(read_only=True)
    currency = serializers.CharField(read_only=True)
    item_count = serializers.IntegerField(read_only=True)
    total_quantity = serializers.IntegerField(read_only=True)
    available_subtotal = serializers.CharField(read_only=True)
    available_tax_total = serializers.CharField(read_only=True)
    available_discount_total = serializers.CharField(read_only=True)
    available_final_total = serializers.CharField(read_only=True)
    has_unavailable_items = serializers.BooleanField(read_only=True)
    is_valid_for_checkout = serializers.BooleanField(read_only=True)
    is_customer_purchasable = serializers.BooleanField(read_only=True)
    vendor_groups = MarketplaceVendorGroupSerializer(many=True, read_only=True)
    items = MarketplaceCartItemResponseSerializer(many=True, read_only=True)


# Marketplace Merge Item Report Serializer
class MarketplaceMergeItemReportSerializer(serializers.Serializer):
    item_id = serializers.UUIDField(read_only=True)
    offer_id = serializers.UUIDField(read_only=True)
    requested = serializers.IntegerField(read_only=True)
    added = serializers.IntegerField(read_only=True)
    reason = serializers.CharField(read_only=True, required=False)


# Marketplace Guest Merge Response Serializer
class MarketplaceGuestMergeResponseSerializer(serializers.Serializer):
    items = MarketplaceMergeItemReportSerializer(many=True, read_only=True)
    cart = MarketplaceCartSummarySerializer(read_only=True)


# ---------------------------------------------------------------------------
# Marketplace Wishlist Serializers
# ---------------------------------------------------------------------------


# Add To Marketplace Wishlist Serializer
class AddToMarketplaceWishlistSerializer(_StrictCartInputSerializer):
    product_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    preferred_offer_id = serializers.UUIDField(required=False, allow_null=True, default=None)


# Update Wishlist Preferred Offer Serializer
class UpdateWishlistPreferredOfferSerializer(_StrictCartInputSerializer):
    preferred_offer_id = serializers.UUIDField(allow_null=True)


# Move Marketplace Wishlist To Cart Serializer
class MoveMarketplaceWishlistToCartSerializer(_StrictCartInputSerializer):
    offer_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    use_preferred_offer = serializers.BooleanField(required=False, default=False)
    quantity = serializers.IntegerField(min_value=1, required=False, default=1)

    # Input Validation
    def validate(self, attrs):
        if attrs.get("offer_id") is None and not attrs.get("use_preferred_offer"):
            raise serializers.ValidationError(
                "Provide an explicit 'offer_id' or set 'use_preferred_offer=true'."
            )
        return attrs


# Marketplace Wishlist Item Response Serializer
class MarketplaceWishlistItemResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    product_id = serializers.UUIDField(read_only=True)
    variant_id = serializers.UUIDField(read_only=True, allow_null=True)
    preferred_offer_id = serializers.UUIDField(read_only=True, allow_null=True)
    preferred_offer_available = serializers.BooleanField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


# Marketplace Wishlist Response Serializer
class MarketplaceWishlistResponseSerializer(serializers.Serializer):
    currency = serializers.CharField(read_only=True)
    item_count = serializers.IntegerField(read_only=True)
    items = MarketplaceWishlistItemResponseSerializer(many=True, read_only=True)


# Move Marketplace Wishlist Response Serializer
class MoveMarketplaceWishlistResponseSerializer(serializers.Serializer):
    moved_item_id = serializers.UUIDField(read_only=True)
    cart = MarketplaceCartSummarySerializer(read_only=True)
    wishlist = MarketplaceWishlistResponseSerializer(read_only=True)
