"""Explicit DRF serializers for Marketplace Order REST APIs (MV-1F.11C).

Separate customer, vendor, and administrative schemas with strict input allowlists.
Zero ``fields = "__all__"``. Never exposes internal warehouse addresses,
StockReservation IDs, Inventory IDs, internal fingerprints, or cross-vendor data.
"""

from __future__ import annotations

from rest_framework import serializers

from orders.models import OrderStatus, PaymentMethod, PaymentStatus


from core.serializers import StrictDictInputSerializer


# Strict Order Input Serializer
class _StrictOrderInputSerializer(StrictDictInputSerializer):
    """Compatibility alias for shared ``StrictDictInputSerializer``."""


# ---------------------------------------------------------------------------
# Strict Request Serializers
# ---------------------------------------------------------------------------


# Convert Checkout Input Serializer
class ConvertCheckoutInputSerializer(_StrictOrderInputSerializer):
    checkout_session_id = serializers.UUIDField()
    idempotency_key = serializers.CharField(
        min_length=1,
        max_length=128,
        trim_whitespace=True,
        help_text="Customer-scoped key preventing duplicate order creation.",
    )
    customer_note = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default="",
    )


# Marketplace Cancel Input Serializer
class MarketplaceCancelInputSerializer(_StrictOrderInputSerializer):
    reason = serializers.CharField(min_length=1, max_length=500, trim_whitespace=True)


# Marketplace Sub Order Transition Input Serializer
class MarketplaceSubOrderTransitionInputSerializer(_StrictOrderInputSerializer):
    target_status = serializers.ChoiceField(choices=OrderStatus.choices)
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


# ---------------------------------------------------------------------------
# Shared Error & Status History Serializers
# ---------------------------------------------------------------------------


# Marketplace Order Error Serializer
class MarketplaceOrderErrorSerializer(serializers.Serializer):
    error_code = serializers.CharField(read_only=True)
    detail = serializers.CharField(read_only=True)


# Marketplace Status History Serializer
class MarketplaceStatusHistorySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    previous_status = serializers.CharField(read_only=True, allow_null=True)
    new_status = serializers.CharField(read_only=True)
    reason = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


# Marketplace Order Aggregation Serializer
class MarketplaceOrderAggregationSerializer(serializers.Serializer):
    derived_status = serializers.ChoiceField(choices=OrderStatus.choices, read_only=True)
    status_counts = serializers.DictField(child=serializers.IntegerField(), read_only=True)
    has_active_suborders = serializers.BooleanField(read_only=True)
    has_mixed_outcomes = serializers.BooleanField(read_only=True)
    is_partially_cancelled = serializers.BooleanField(read_only=True)
    is_fully_delivered = serializers.BooleanField(read_only=True)


# Marketplace Fulfillment Summary Serializer
class MarketplaceFulfillmentSummarySerializer(serializers.Serializer):
    ordered_qty = serializers.IntegerField(read_only=True)
    allocated_qty = serializers.IntegerField(read_only=True)
    remaining_qty = serializers.IntegerField(read_only=True)
    packed_qty = serializers.IntegerField(read_only=True)
    shipped_qty = serializers.IntegerField(read_only=True)
    delivered_qty = serializers.IntegerField(read_only=True)
    rto_qty = serializers.IntegerField(read_only=True)
    is_partially_allocated = serializers.BooleanField(read_only=True)
    is_partially_packed = serializers.BooleanField(read_only=True)
    is_partially_shipped = serializers.BooleanField(read_only=True)
    is_partially_delivered = serializers.BooleanField(read_only=True)
    has_rto = serializers.BooleanField(read_only=True)


# Marketplace Address Snapshot Serializer
class MarketplaceAddressSnapshotSerializer(serializers.Serializer):
    address_type = serializers.CharField(read_only=True)
    full_name = serializers.CharField(read_only=True)
    phone = serializers.CharField(read_only=True)
    address_line_1 = serializers.CharField(read_only=True)
    address_line_2 = serializers.CharField(read_only=True, allow_blank=True)
    landmark = serializers.CharField(read_only=True, allow_blank=True)
    city = serializers.CharField(read_only=True)
    state = serializers.CharField(read_only=True)
    postal_code = serializers.CharField(read_only=True)
    country = serializers.CharField(read_only=True)


# ---------------------------------------------------------------------------
# Customer-Safe Response Serializers (ZERO warehouse/inventory/reservation IDs)
# ---------------------------------------------------------------------------


# Customer Marketplace Order Item Serializer
class CustomerMarketplaceOrderItemSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    offer_id = serializers.UUIDField(read_only=True)
    product_id = serializers.UUIDField(read_only=True, allow_null=True)
    variant_id = serializers.UUIDField(read_only=True, allow_null=True)
    seller_sku = serializers.CharField(read_only=True)
    product_name = serializers.CharField(read_only=True)
    product_sku = serializers.CharField(read_only=True)
    variant_sku = serializers.CharField(read_only=True)
    variant_attributes = serializers.JSONField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    unit_mrp = serializers.DecimalField(18, 2, read_only=True)
    unit_selling_price = serializers.DecimalField(18, 2, read_only=True)
    unit_base_price = serializers.DecimalField(18, 2, read_only=True)
    unit_tax_amount = serializers.DecimalField(18, 2, read_only=True)
    tax_percentage = serializers.DecimalField(5, 2, read_only=True)
    tax_rate_code = serializers.CharField(read_only=True)
    hsn_sac_code = serializers.CharField(read_only=True)
    is_tax_inclusive = serializers.BooleanField(read_only=True)
    line_subtotal = serializers.DecimalField(18, 2, read_only=True)
    line_discount = serializers.DecimalField(18, 2, read_only=True)
    line_tax = serializers.DecimalField(18, 2, read_only=True)
    line_total = serializers.DecimalField(18, 2, read_only=True)


# Customer Marketplace Sub Order Serializer
class CustomerMarketplaceSubOrderSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    suborder_number = serializers.CharField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    vendor_store_name = serializers.CharField(read_only=True, allow_null=True)
    vendor_slug = serializers.CharField(read_only=True, allow_null=True)
    status = serializers.ChoiceField(choices=OrderStatus.choices, read_only=True)
    currency = serializers.CharField(read_only=True)
    shipping_method_code = serializers.CharField(read_only=True)
    shipping_method_name = serializers.CharField(read_only=True)
    carrier_name = serializers.CharField(read_only=True)
    estimated_min_days = serializers.IntegerField(read_only=True)
    estimated_max_days = serializers.IntegerField(read_only=True)
    mrp_total = serializers.DecimalField(18, 2, read_only=True)
    subtotal = serializers.DecimalField(18, 2, read_only=True)
    discount_total = serializers.DecimalField(18, 2, read_only=True)
    coupon_discount_total = serializers.DecimalField(18, 2, read_only=True)
    tax_total = serializers.DecimalField(18, 2, read_only=True)
    shipping_charge = serializers.DecimalField(18, 2, read_only=True)
    shipping_discount = serializers.DecimalField(18, 2, read_only=True)
    shipping_tax = serializers.DecimalField(18, 2, read_only=True)
    cod_fee = serializers.DecimalField(18, 2, read_only=True)
    cod_tax = serializers.DecimalField(18, 2, read_only=True)
    grand_total = serializers.DecimalField(18, 2, read_only=True)
    fulfillment = MarketplaceFulfillmentSummarySerializer(read_only=True)
    items = CustomerMarketplaceOrderItemSerializer(many=True, read_only=True)


# Customer Marketplace Order Summary Serializer
class CustomerMarketplaceOrderSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    order_number = serializers.CharField(read_only=True)
    status = serializers.ChoiceField(choices=OrderStatus.choices, read_only=True)
    payment_status = serializers.ChoiceField(choices=PaymentStatus.choices, read_only=True)
    payment_method = serializers.ChoiceField(choices=PaymentMethod.choices, read_only=True)
    payment_expires_at = serializers.DateTimeField(read_only=True, allow_null=True)
    currency = serializers.CharField(read_only=True)
    grand_total = serializers.DecimalField(18, 2, read_only=True)
    placed_at = serializers.DateTimeField(read_only=True)
    is_reservation_valid = serializers.BooleanField(read_only=True)
    is_payment_ready = serializers.BooleanField(read_only=True)
    payment_eligibility_status = serializers.CharField(read_only=True)
    is_adjusted_payable_available = serializers.BooleanField(read_only=True)
    is_customer_purchasable = serializers.BooleanField(read_only=True)


# Customer Marketplace Order Detail Serializer
class CustomerMarketplaceOrderDetailSerializer(CustomerMarketplaceOrderSummarySerializer):
    customer_note = serializers.CharField(read_only=True)
    mrp_total = serializers.DecimalField(18, 2, read_only=True)
    subtotal = serializers.DecimalField(18, 2, read_only=True)
    discount_total = serializers.DecimalField(18, 2, read_only=True)
    tax_total = serializers.DecimalField(18, 2, read_only=True)
    shipping_charge = serializers.DecimalField(18, 2, read_only=True)
    shipping_discount = serializers.DecimalField(18, 2, read_only=True)
    shipping_tax = serializers.DecimalField(18, 2, read_only=True)
    cod_fee = serializers.DecimalField(18, 2, read_only=True)
    cod_tax = serializers.DecimalField(18, 2, read_only=True)
    shipping_method_code = serializers.CharField(read_only=True)
    shipping_method_name = serializers.CharField(read_only=True)
    estimated_min_days = serializers.IntegerField(read_only=True)
    estimated_max_days = serializers.IntegerField(read_only=True)
    aggregation = MarketplaceOrderAggregationSerializer(read_only=True)
    addresses = MarketplaceAddressSnapshotSerializer(many=True, read_only=True)
    suborders = CustomerMarketplaceSubOrderSerializer(many=True, read_only=True)


# Customer Marketplace Order List Serializer
class CustomerMarketplaceOrderListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = CustomerMarketplaceOrderSummarySerializer(many=True, read_only=True)


# ---------------------------------------------------------------------------
# Vendor-Isolated SubOrder Serializers (NO other vendors' items or parent totals)
# ---------------------------------------------------------------------------


# Vendor Fulfillment Address Serializer
class VendorFulfillmentAddressSerializer(serializers.Serializer):
    full_name = serializers.CharField(read_only=True)
    phone = serializers.CharField(read_only=True)
    address_line_1 = serializers.CharField(read_only=True)
    address_line_2 = serializers.CharField(read_only=True, allow_blank=True)
    landmark = serializers.CharField(read_only=True, allow_blank=True)
    city = serializers.CharField(read_only=True)
    state = serializers.CharField(read_only=True)
    postal_code = serializers.CharField(read_only=True)
    country = serializers.CharField(read_only=True)


# Seller Order Filters
class SellerOrderFilters(serializers.Serializer):
    search = serializers.CharField(max_length=150, required=False)
    order_number = serializers.CharField(max_length=100, required=False)
    suborder_number = serializers.CharField(max_length=100, required=False)
    status = serializers.ChoiceField(choices=OrderStatus.choices, required=False)
    payment_status = serializers.ChoiceField(choices=PaymentStatus.choices, required=False,
                                             help_text="Parent order payment, never settlement.")
    warehouse_id = serializers.UUIDField(required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    ordering = serializers.ChoiceField(
        choices=[prefix + key for key in ("created_at", "grand_total", "suborder_number", "status")
                 for prefix in ("", "-")], default="-created_at")
    page = serializers.IntegerField(min_value=1, max_value=2147483647, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)

    # Input Validation
    def validate(self, attrs):
        if "date_from" in attrs and "date_to" in attrs and attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError("Reversed date range.")
        return attrs


# Seller Order Item Serializer
class SellerOrderItemSerializer(CustomerMarketplaceOrderItemSerializer):
    product_image = serializers.CharField(read_only=True, allow_null=True)


# Sub Order Summary
class _SubOrderSummary(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    suborder_number = serializers.CharField(read_only=True)
    order_number = serializers.CharField(read_only=True)
    warehouse_id = serializers.UUIDField(read_only=True)
    status = serializers.ChoiceField(choices=OrderStatus.choices, read_only=True)
    currency = serializers.CharField(read_only=True)
    grand_total = serializers.DecimalField(18, 2, read_only=True)
    shipping_method_code = serializers.CharField(read_only=True)
    shipping_method_name = serializers.CharField(read_only=True)
    estimated_min_days = serializers.IntegerField(read_only=True)
    estimated_max_days = serializers.IntegerField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


# Sub Order Financials
class _SubOrderFinancials(serializers.Serializer):
    subtotal = serializers.DecimalField(18, 2, read_only=True)
    discount_total = serializers.DecimalField(18, 2, read_only=True)
    coupon_discount_total = serializers.DecimalField(18, 2, read_only=True)
    tax_total = serializers.DecimalField(18, 2, read_only=True)
    shipping_charge = serializers.DecimalField(18, 2, read_only=True)
    shipping_discount = serializers.DecimalField(18, 2, read_only=True)
    shipping_tax = serializers.DecimalField(18, 2, read_only=True)
    cod_fee = serializers.DecimalField(18, 2, read_only=True)
    cod_tax = serializers.DecimalField(18, 2, read_only=True)


# Vendor Sub Order Summary Serializer
class VendorSubOrderSummarySerializer(_SubOrderSummary, _SubOrderFinancials):
    customer_display_name = serializers.CharField(read_only=True, allow_null=True)
    order_date = serializers.DateTimeField(read_only=True)
    item_count = serializers.IntegerField(read_only=True)
    total_quantity = serializers.IntegerField(read_only=True)
    payment_method = serializers.ChoiceField(choices=PaymentMethod.choices, read_only=True)
    payment_status = serializers.ChoiceField(choices=PaymentStatus.choices, read_only=True,
                                             help_text="Parent order payment status only.")
    allowed_actions = serializers.ListField(
        child=serializers.ChoiceField(choices=["cancel", "create_shipment"]), read_only=True)


# Sub Order Detail
class _SubOrderDetail(serializers.Serializer):
    carrier_name = serializers.CharField(read_only=True)
    cancellation_reason = serializers.CharField(read_only=True)
    confirmed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    shipped_at = serializers.DateTimeField(read_only=True, allow_null=True)
    delivered_at = serializers.DateTimeField(read_only=True, allow_null=True)
    cancelled_at = serializers.DateTimeField(read_only=True, allow_null=True)
    mrp_total = serializers.DecimalField(18, 2, read_only=True)
    shipping_address = VendorFulfillmentAddressSerializer(read_only=True, allow_null=True)
    fulfillment = MarketplaceFulfillmentSummarySerializer(read_only=True)


# Vendor Sub Order Detail Serializer
class VendorSubOrderDetailSerializer(VendorSubOrderSummarySerializer, _SubOrderDetail):
    items = SellerOrderItemSerializer(many=True, read_only=True)


# Vendor Sub Order List Serializer
class VendorSubOrderListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = VendorSubOrderSummarySerializer(many=True, read_only=True)


# ---------------------------------------------------------------------------
# Administrative Serializers
# ---------------------------------------------------------------------------


# Admin Sub Order Summary Serializer
class AdminSubOrderSummarySerializer(_SubOrderSummary):
    vendor_id = serializers.UUIDField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)


# Admin Sub Order Detail Serializer
class AdminSubOrderDetailSerializer(AdminSubOrderSummarySerializer, _SubOrderFinancials, _SubOrderDetail):
    items = CustomerMarketplaceOrderItemSerializer(many=True, read_only=True)


# Admin Sub Order List Serializer
class AdminSubOrderListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = AdminSubOrderSummarySerializer(many=True, read_only=True)


# Admin Marketplace Order Summary Serializer
class AdminMarketplaceOrderSummarySerializer(CustomerMarketplaceOrderSummarySerializer):
    customer_id = serializers.IntegerField(read_only=True)


# Admin Marketplace Order Detail Serializer
class AdminMarketplaceOrderDetailSerializer(CustomerMarketplaceOrderDetailSerializer):
    customer_id = serializers.IntegerField(read_only=True)


# Admin Marketplace Order List Serializer
class AdminMarketplaceOrderListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = AdminMarketplaceOrderSummarySerializer(many=True, read_only=True)
