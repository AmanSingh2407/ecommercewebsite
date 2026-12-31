"""Explicit DRF serializers for Marketplace Checkout REST APIs (MV-1F.10B).

Security guarantees:
- Zero ``fields = "__all__"``.
- All input serializers reject unknown and protected fields (e.g. ``customer_id``,
  ``vendor_id`` as ownership, ``warehouse_id``, ``allocations``, ``cart_id``,
  ``unit_price``, ``tax_amount``, ``discount_total``, ``shipping_charge``,
  ``cod_fee``, ``grand_total``, ``reservation_quantity``, ``status``,
  ``expires_at``, ``ttl_seconds``, ``is_customer_purchasable``).
- Response serializers expose strictly customer-safe fields: zero internal
  warehouse IDs/addresses, inventory IDs, StockReservation IDs, reservation
  idempotency keys, exact stock balances, or internal fingerprints.
"""

from __future__ import annotations

from rest_framework import serializers

from cart.marketplace_serializers import MarketplaceCartSummarySerializer
from checkout.models import MarketplaceCheckoutStatus, MarketplacePaymentMethod
from checkout.serializers import CheckoutAddressSerializer, PaymentCapabilitySerializer


from core.serializers import StrictDictInputSerializer


# Strict Checkout Input Serializer
class _StrictCheckoutInputSerializer(StrictDictInputSerializer):
    """Compatibility alias for shared ``StrictDictInputSerializer``."""


# ---------------------------------------------------------------------------
# Strict Request Serializers
# ---------------------------------------------------------------------------


# Shipping Method Selection Serializer
class ShippingMethodSelectionSerializer(_StrictCheckoutInputSerializer):
    """Public shipping selection per vendor (never accepts warehouse_id)."""

    vendor_id = serializers.UUIDField()
    shipping_method_id = serializers.UUIDField()


# Marketplace Checkout Preview Input Serializer
class MarketplaceCheckoutPreviewInputSerializer(_StrictCheckoutInputSerializer):
    shipping_address_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    billing_address_id = serializers.IntegerField(
        min_value=1,
        max_value=2**63 - 1,
        required=False,
        allow_null=True,
        default=None,
        help_text="Defaults to shipping_address_id when omitted.",
    )
    payment_method = serializers.ChoiceField(choices=MarketplacePaymentMethod.choices)
    shipping_method_selections = ShippingMethodSelectionSerializer(
        many=True,
        allow_empty=False,
        help_text="Exactly one shipping_method_id per vendor in the marketplace cart.",
    )
    coupon_code = serializers.CharField(
        max_length=64,
        required=False,
        allow_blank=True,
        allow_null=True,
        default=None,
        help_text="Coupons are not supported yet; non-empty values are rejected explicitly.",
    )

    def validate_shipping_method_selections(self, value):
        seen_vendors = set()
        for entry in value:
            vid = entry["vendor_id"]
            if vid in seen_vendors:
                raise serializers.ValidationError(
                    f"Duplicate shipping method selection for vendor '{vid}'."
                )
            seen_vendors.add(vid)
        return value


# Marketplace Checkout Reserve Input Serializer
class MarketplaceCheckoutReserveInputSerializer(MarketplaceCheckoutPreviewInputSerializer):
    idempotency_key = serializers.CharField(
        min_length=1,
        max_length=128,
        trim_whitespace=True,
        help_text="Customer-scoped unique key preventing duplicate checkout reservations.",
    )
    quotation_token = serializers.CharField(
        min_length=1,
        max_length=512,
        trim_whitespace=True,
        help_text="Opaque signed quotation token returned by POST /preview/.",
    )


# Marketplace Checkout Cancel Input Serializer
class MarketplaceCheckoutCancelInputSerializer(_StrictCheckoutInputSerializer):
    """Strict empty body for checkout cancellation."""


# ---------------------------------------------------------------------------
# Customer-Safe Response Serializers
# ---------------------------------------------------------------------------


# Marketplace Checkout Error Serializer
class MarketplaceCheckoutErrorSerializer(serializers.Serializer):
    error_code = serializers.CharField(read_only=True)
    detail = serializers.CharField(read_only=True)


# Marketplace Checkout Init Response Serializer
class MarketplaceCheckoutInitResponseSerializer(serializers.Serializer):
    cart = MarketplaceCartSummarySerializer(read_only=True)
    addresses = CheckoutAddressSerializer(many=True, read_only=True)
    checkout_eligible = serializers.BooleanField(read_only=True)
    reason = serializers.CharField(read_only=True, allow_null=True)
    payment_capabilities = PaymentCapabilitySerializer(many=True, read_only=True)
    allocation_policy_available = serializers.BooleanField(read_only=True)
    shipping_origin_supported = serializers.BooleanField(read_only=True)
    is_customer_purchasable = serializers.BooleanField(read_only=True)


# Marketplace Checkout Totals Serializer
class MarketplaceCheckoutTotalsSerializer(serializers.Serializer):
    mrp_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    tax_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    discount_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    coupon_discount_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_charge = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_discount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_tax = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    cod_fee = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    cod_tax = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    grand_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)


# Marketplace Checkout Preview Group Serializer
class MarketplaceCheckoutPreviewGroupSerializer(serializers.Serializer):
    vendor_id = serializers.UUIDField(read_only=True)
    shipping_method_id = serializers.UUIDField(read_only=True)
    shipping_method_code = serializers.CharField(read_only=True)
    shipping_method_name = serializers.CharField(read_only=True)
    carrier_name = serializers.CharField(read_only=True)
    estimated_min_days = serializers.IntegerField(read_only=True)
    estimated_max_days = serializers.IntegerField(read_only=True)
    item_count = serializers.IntegerField(read_only=True)
    mrp_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    tax_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    discount_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_charge = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_discount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_tax = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    cod_fee = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    cod_tax = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    grand_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)


# Marketplace Checkout Preview Response Serializer
class MarketplaceCheckoutPreviewResponseSerializer(serializers.Serializer):
    quotation_token = serializers.CharField(read_only=True)
    quotation_expires_at = serializers.DateTimeField(read_only=True)
    currency = serializers.CharField(read_only=True)
    payment_method = serializers.ChoiceField(choices=MarketplacePaymentMethod.choices, read_only=True)
    fulfillment_groups = MarketplaceCheckoutPreviewGroupSerializer(many=True, read_only=True)
    totals = MarketplaceCheckoutTotalsSerializer(read_only=True)
    shipping_origin_supported = serializers.BooleanField(read_only=True)
    is_customer_purchasable = serializers.BooleanField(read_only=True)


# Marketplace Checkout Address Snapshot Serializer
class MarketplaceCheckoutAddressSnapshotSerializer(serializers.Serializer):
    source_address_id = serializers.IntegerField(read_only=True)
    address_type = serializers.CharField(read_only=True)
    full_name = serializers.CharField(read_only=True)
    phone = serializers.CharField(read_only=True)
    address_line_1 = serializers.CharField(read_only=True)
    address_line_2 = serializers.CharField(read_only=True, allow_blank=True, default="")
    landmark = serializers.CharField(read_only=True, allow_blank=True, default="")
    city = serializers.CharField(read_only=True)
    state = serializers.CharField(read_only=True)
    postal_code = serializers.CharField(read_only=True)
    country = serializers.CharField(read_only=True)


# Marketplace Checkout Item Response Serializer
class MarketplaceCheckoutItemResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    offer_id = serializers.UUIDField(read_only=True)
    product_id = serializers.UUIDField(read_only=True)
    variant_id = serializers.UUIDField(read_only=True, allow_null=True)
    seller_sku = serializers.CharField(read_only=True)
    product_name = serializers.CharField(read_only=True)
    product_sku = serializers.CharField(read_only=True)
    variant_sku = serializers.CharField(read_only=True)
    variant_attributes = serializers.JSONField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    unit_mrp = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    unit_selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    unit_base_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    unit_tax_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    tax_percentage = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True)
    tax_rate_code = serializers.CharField(read_only=True)
    hsn_sac_code = serializers.CharField(read_only=True)
    is_tax_inclusive = serializers.BooleanField(read_only=True)
    line_subtotal = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    line_tax = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    line_discount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    line_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)


# Marketplace Checkout Group Response Serializer
class MarketplaceCheckoutGroupResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    vendor_store_name = serializers.CharField(read_only=True, allow_null=True)
    vendor_slug = serializers.CharField(read_only=True, allow_null=True)
    shipping_method_code = serializers.CharField(read_only=True)
    shipping_method_name = serializers.CharField(read_only=True)
    carrier_name = serializers.CharField(read_only=True)
    estimated_min_days = serializers.IntegerField(read_only=True)
    estimated_max_days = serializers.IntegerField(read_only=True)
    mrp_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    tax_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    discount_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_charge = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_discount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_tax = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    cod_fee = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    cod_tax = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    grand_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    items = MarketplaceCheckoutItemResponseSerializer(many=True, read_only=True)


# Marketplace Checkout Session Response Serializer
class MarketplaceCheckoutSessionResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    status = serializers.ChoiceField(choices=MarketplaceCheckoutStatus.choices, read_only=True)
    is_reservation_valid = serializers.BooleanField(
        read_only=True,
        help_text="Server-derived read-only validity of stock holds. RESERVED is not a confirmed order or completed payment.",
    )
    currency = serializers.CharField(read_only=True)
    payment_method = serializers.ChoiceField(choices=MarketplacePaymentMethod.choices, read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True, allow_null=True)
    shipping_address_snapshot = MarketplaceCheckoutAddressSnapshotSerializer(read_only=True)
    billing_address_snapshot = MarketplaceCheckoutAddressSnapshotSerializer(read_only=True)
    mrp_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    tax_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    discount_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    coupon_discount_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_charge = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_discount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    shipping_tax = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    cod_fee = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    cod_tax = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    grand_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    fulfillment_groups = MarketplaceCheckoutGroupResponseSerializer(many=True, read_only=True)
    is_customer_purchasable = serializers.BooleanField(read_only=True)


# Marketplace Checkout Session Summary Serializer
class MarketplaceCheckoutSessionSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    status = serializers.ChoiceField(choices=MarketplaceCheckoutStatus.choices, read_only=True)
    is_reservation_valid = serializers.BooleanField(read_only=True)
    currency = serializers.CharField(read_only=True)
    payment_method = serializers.ChoiceField(choices=MarketplacePaymentMethod.choices, read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True, allow_null=True)
    grand_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    is_customer_purchasable = serializers.BooleanField(read_only=True)


# Marketplace Checkout Session List Response Serializer
class MarketplaceCheckoutSessionListResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = MarketplaceCheckoutSessionSummarySerializer(many=True, read_only=True)
