"""DRF input and output serializers for Customer Cart and Wishlist APIs.

Strictly follows the thin-serializer boundary:
- Write serializers validate primitive shapes (UUIDs, strict non-boolean integer
  quantities within ``[1, get_max_cart_item_quantity()]``) and never accept
  client-supplied user IDs, prices, taxes, discounts, or totals.
- Read serializers map directly onto ``cart.services`` summary payloads with zero
  database queries, reusing Catalog's ``ProductPriceCalculatedSerializer`` and
  ``ProductPriceRangeSerializer``.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from django.core.files.storage import default_storage
from drf_spectacular.utils import extend_schema_field, extend_schema_serializer
from rest_framework import serializers

from cart.services import get_max_cart_item_quantity
from catalog.serializers import (
    ProductPriceCalculatedSerializer,
    ProductPriceRangeSerializer,
)


# Build Thumbnail URL
def _build_thumbnail_url(obj: dict, request) -> str | None:
    """Resolve storage URL for a prefetched thumbnail path without hitting the DB."""
    path = obj.get("thumbnail") if isinstance(obj, dict) else getattr(obj, "thumbnail", None)
    if not path:
        return None
    url = default_storage.url(path)
    if request is not None:
        return request.build_absolute_uri(url)
    return url


# Strict Quantity Field
class StrictQuantityField(serializers.IntegerField):
    """Integer quantity field rejecting booleans, floats, and values outside [1, max_limit]."""

    def __init__(self, **kwargs):
        kwargs.setdefault("min_value", 1)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, (bool, float, Decimal)):
            self.fail("invalid")
        if isinstance(data, str):
            stripped = data.strip()
            unsigned = stripped[1:] if stripped[:1] in ("+", "-") else stripped
            if not unsigned.isdigit():
                self.fail("invalid")
        value = super().to_internal_value(data)
        max_qty = get_max_cart_item_quantity()
        if value > max_qty:
            raise serializers.ValidationError(
                f"Quantity cannot exceed maximum allowed limit of {max_qty}."
            )
        return value


# Strict Input Serializer
class StrictInputSerializer(serializers.Serializer):
    """Base write serializer rejecting unknown or client-tampered request fields."""

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown_fields = sorted(
                str(key) for key in data.keys() if key not in self.fields
            )
            if unknown_fields:
                raise serializers.ValidationError(
                    {
                        field: ["This field is not allowed."]
                        for field in unknown_fields
                    }
                )
        return super().to_internal_value(data)


# Write Serializers


# Add To Cart Serializer
@extend_schema_serializer(component_name="CartAddItemInput")
class AddToCartSerializer(StrictInputSerializer):
    """Input payload for adding/merging an item into the customer's Cart."""

    product = serializers.UUIDField(help_text="Catalog Product UUID.")
    variant = serializers.UUIDField(
        required=False,
        allow_null=True,
        default=None,
        help_text="Optional ProductVariant UUID (required when product has active variants).",
    )
    quantity = StrictQuantityField(
        required=False,
        default=1,
        help_text="Quantity to add (integer >= 1, up to MAX_CART_ITEM_QUANTITY).",
    )


# Update Cart Item Serializer
@extend_schema_serializer(component_name="CartUpdateItemQuantityInput")
class UpdateCartItemSerializer(StrictInputSerializer):
    """Input payload for replacing a CartItem's quantity."""

    quantity = StrictQuantityField(
        required=True,
        help_text="Updated line quantity (integer >= 1, up to MAX_CART_ITEM_QUANTITY).",
    )


# Add To Wishlist Serializer
@extend_schema_serializer(component_name="WishlistAddItemInput")
class AddToWishlistSerializer(StrictInputSerializer):
    """Input payload for idempotently adding a product or variant to the Wishlist."""

    product = serializers.UUIDField(help_text="Catalog Product UUID.")
    variant = serializers.UUIDField(
        required=False,
        allow_null=True,
        default=None,
        help_text="Optional ProductVariant UUID (null allowed for product-level saves).",
    )


# Move To Cart Serializer
@extend_schema_serializer(component_name="WishlistMoveToCartInput")
class MoveToCartSerializer(StrictInputSerializer):
    """Input payload for atomically transferring a WishlistItem into the Cart."""

    variant = serializers.UUIDField(
        required=False,
        allow_null=True,
        default=None,
        help_text="Optional ProductVariant UUID when moving a product-level wishlist item.",
    )
    quantity = StrictQuantityField(
        required=False,
        default=1,
        help_text="Quantity to add to cart (integer >= 1, up to MAX_CART_ITEM_QUANTITY).",
    )


# Read Serializers (Zero DB Queries)


# Cart Product Summary Serializer
@extend_schema_serializer(component_name="CartProductSummary")
class CartProductSummarySerializer(serializers.Serializer):
    """Lightweight read-only Catalog Product projection for Cart and Wishlist items."""

    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(read_only=True)
    slug = serializers.CharField(read_only=True)
    sku = serializers.CharField(read_only=True)


# Cart Variant Summary Serializer
@extend_schema_serializer(component_name="CartVariantSummary")
class CartVariantSummarySerializer(serializers.Serializer):
    """Lightweight read-only Catalog ProductVariant projection for Cart and Wishlist items."""

    id = serializers.UUIDField(read_only=True)
    sku = serializers.CharField(read_only=True)
    attributes = serializers.DictField(read_only=True)


# Cart Line Stock Serializer
@extend_schema_serializer(component_name="CartLineStockSummary")
class CartLineStockSerializer(serializers.Serializer):
    """Live stock status projection attached to each CartItem."""

    stock_status = serializers.CharField(read_only=True)
    available_quantity = serializers.IntegerField(read_only=True)
    is_in_stock = serializers.BooleanField(read_only=True)
    can_fulfill = serializers.BooleanField(read_only=True)


# Wishlist Item Availability Serializer
@extend_schema_serializer(component_name="WishlistItemAvailability")
class WishlistItemAvailabilitySerializer(serializers.Serializer):
    """Live stock and catalog availability projection attached to each WishlistItem."""

    stock_status = serializers.CharField(read_only=True)
    is_in_stock = serializers.BooleanField(read_only=True, allow_null=True)
    available_quantity = serializers.IntegerField(read_only=True, allow_null=True)
    is_available = serializers.BooleanField(read_only=True)
    reason = serializers.CharField(read_only=True, allow_null=True)


# Cart Item Read Serializer
@extend_schema_serializer(component_name="CartItemRead")
class CartItemReadSerializer(serializers.Serializer):
    """Read-only Cart line item with live unit pricing, line totals, and stock status."""

    id = serializers.UUIDField(read_only=True)
    product = CartProductSummarySerializer(read_only=True)
    variant = CartVariantSummarySerializer(read_only=True, allow_null=True)
    thumbnail = serializers.SerializerMethodField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    unit_pricing = ProductPriceCalculatedSerializer(read_only=True, allow_null=True)
    line_mrp = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, allow_null=True
    )
    line_subtotal = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, allow_null=True
    )
    line_tax_amount = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, allow_null=True
    )
    line_savings = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, allow_null=True
    )
    line_total = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True, allow_null=True
    )
    stock = CartLineStockSerializer(read_only=True)
    is_available = serializers.BooleanField(read_only=True)
    unavailable_reason = serializers.CharField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_thumbnail(self, obj: dict) -> str | None:
        return _build_thumbnail_url(obj, self.context.get("request"))


# Cart Read Serializer
@extend_schema_serializer(component_name="CartRead")
class CartReadSerializer(serializers.Serializer):
    """Read-only persistent Cart summary with dynamic totals and item availability."""

    id = serializers.UUIDField(source="cart_id", read_only=True, allow_null=True)
    currency = serializers.CharField(read_only=True)
    total_items = serializers.IntegerField(read_only=True)
    total_quantity = serializers.IntegerField(read_only=True)
    mrp_total = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    subtotal = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    tax_total = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    savings_total = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    final_total = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)
    has_unavailable_items = serializers.BooleanField(read_only=True)
    items = CartItemReadSerializer(many=True, read_only=True)
    created_at = serializers.DateTimeField(read_only=True, allow_null=True)
    updated_at = serializers.DateTimeField(read_only=True, allow_null=True)


# Wishlist Item Read Serializer
@extend_schema_serializer(component_name="WishlistItemRead")
class WishlistItemReadSerializer(serializers.Serializer):
    """Read-only Wishlist item with live pricing/price range and availability info."""

    id = serializers.UUIDField(read_only=True)
    product = CartProductSummarySerializer(read_only=True)
    variant = CartVariantSummarySerializer(read_only=True, allow_null=True)
    thumbnail = serializers.SerializerMethodField(read_only=True)
    requires_variant_selection = serializers.BooleanField(read_only=True)
    pricing = ProductPriceCalculatedSerializer(read_only=True, allow_null=True)
    price_range = ProductPriceRangeSerializer(read_only=True, allow_null=True)
    availability = WishlistItemAvailabilitySerializer(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_thumbnail(self, obj: dict) -> str | None:
        return _build_thumbnail_url(obj, self.context.get("request"))


# Wishlist Read Serializer
@extend_schema_serializer(component_name="WishlistRead")
class WishlistReadSerializer(serializers.Serializer):
    """Read-only persistent Wishlist summary with live pricing and availability."""

    id = serializers.UUIDField(source="wishlist_id", read_only=True, allow_null=True)
    currency = serializers.CharField(read_only=True)
    total_items = serializers.IntegerField(read_only=True)
    items = WishlistItemReadSerializer(many=True, read_only=True)
    created_at = serializers.DateTimeField(read_only=True, allow_null=True)
    updated_at = serializers.DateTimeField(read_only=True, allow_null=True)


# Wishlist Add Response Serializer
@extend_schema_serializer(component_name="WishlistAddResponse")
class WishlistAddResponseSerializer(serializers.Serializer):
    """Idempotent add-to-wishlist response wrapper exposing created flag."""

    created = serializers.BooleanField(read_only=True)
    item = WishlistItemReadSerializer(read_only=True, allow_null=True)
    wishlist = WishlistReadSerializer(read_only=True)


# Move To Cart Response Serializer
@extend_schema_serializer(component_name="WishlistMoveToCartResponse")
class MoveToCartResponseSerializer(serializers.Serializer):
    """Response payload after atomically transferring a WishlistItem into the Cart."""

    moved_item_id = serializers.UUIDField(read_only=True)
    cart = CartReadSerializer(read_only=True)
    wishlist = WishlistReadSerializer(read_only=True)


# Cart Error Response Serializer
@extend_schema_serializer(component_name="CartErrorResponse")
class CartErrorResponseSerializer(serializers.Serializer):
    """Structured error response payload for Cart and Wishlist API endpoints."""

    error_code = serializers.CharField(
        read_only=True,
        required=False,
        help_text="Machine-readable error code for domain or permission failures.",
    )
    detail = serializers.CharField(
        read_only=True,
        help_text="Human-readable error description.",
    )
    errors = serializers.DictField(
        child=serializers.ListField(child=serializers.CharField()),
        read_only=True,
        required=False,
        help_text="Optional field-level validation errors.",
    )
