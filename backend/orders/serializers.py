"""Customer-facing order contracts. Only explicitly listed snapshot fields leave Orders."""
from rest_framework import serializers

from cart.serializers import StrictInputSerializer
from .models import Order, OrderAddress, OrderItem, OrderStatusHistory


# Text Field
class TextField(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


# Reconfirmation Serializer
class ReconfirmationSerializer(serializers.Serializer):
    code = serializers.ChoiceField(choices=["checkout_reconfirmation_required"])
    detail = serializers.CharField()
    requires_reconfirmation = serializers.BooleanField()


# Place Order Serializer
class PlaceOrderSerializer(StrictInputSerializer):
    quotation_token = TextField(required=False, max_length=256, trim_whitespace=False,
                                help_text="Required for new ONLINE orders. COD without a token has no reconfirmation.")
    shipping_address_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    billing_address_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1,
                                                  required=False, allow_null=True)
    shipping_method_id = serializers.UUIDField()
    payment_method = serializers.ChoiceField(choices=Order.PaymentMethod.choices)
    customer_note = TextField(required=False, allow_blank=True, max_length=2000)
    idempotency_key = TextField(max_length=128, help_text="Reuse only for retries of this submission.")


# Cancel Order Serializer
class CancelOrderSerializer(StrictInputSerializer):
    reason = TextField(max_length=500)


# Order Query Serializer
class OrderQuerySerializer(StrictInputSerializer):
    status = serializers.ChoiceField(choices=Order.Status.choices, required=False)
    payment_status = serializers.ChoiceField(choices=Order.PaymentStatus.choices, required=False)
    date_from = serializers.DateField(required=False, help_text="Inclusive local placement date.")
    date_to = serializers.DateField(required=False, help_text="Inclusive local placement date.")
    search = serializers.CharField(required=False, max_length=50, help_text="Partial order number.")
    ordering = serializers.ChoiceField(
        choices=["placed_at", "-placed_at", "order_number", "-order_number", "grand_total", "-grand_total"],
        default="-placed_at",
    )
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)

    # Input Validation
    def validate(self, attrs):
        if "date_from" in attrs and "date_to" in attrs and attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError({"date_to": "End date precedes start date."})
        return attrs


# Order List Serializer
class OrderListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = ("id", "order_number", "status", "payment_status", "payment_method",
                  "currency", "grand_total", "placed_at")
        read_only_fields = fields


# Order Financial Serializer
class OrderFinancialSerializer(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = ("currency", "mrp_total", "subtotal", "discount_total", "tax_total",
                  "shipping_charge", "shipping_discount", "shipping_tax", "cod_fee", "cod_tax", "grand_total")
        read_only_fields = fields


# Order Item Snapshot Serializer
class OrderItemSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = ("id", "product_name", "product_sku", "variant_sku", "variant_attributes",
                  "product_image", "brand_name", "quantity", "unit_mrp", "unit_selling_price",
                  "unit_base_price", "unit_tax_amount", "tax_percentage", "tax_rate_code",
                  "hsn_sac_code", "is_tax_inclusive", "line_subtotal", "line_discount", "line_tax", "line_total")
        read_only_fields = fields


# Order Address Snapshot Serializer
class OrderAddressSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderAddress
        fields = ("full_name", "phone", "address_line_1", "address_line_2", "landmark",
                  "city", "state", "postal_code", "country")
        read_only_fields = fields


    def get_attribute(self, order):
        addresses = {row.address_type: row for row in order.addresses.all()}
        shipping = addresses.get(OrderAddress.AddressType.SHIPPING)
        if self.field_name == "billing_address":
            return addresses.get(OrderAddress.AddressType.BILLING, shipping)
        return shipping


# Order Detail Serializer
class OrderDetailSerializer(OrderListSerializer):
    items = OrderItemSnapshotSerializer(many=True, read_only=True)
    financials = OrderFinancialSerializer(source="*", read_only=True)
    shipping_address = OrderAddressSnapshotSerializer(read_only=True, allow_null=True)
    billing_address = OrderAddressSnapshotSerializer(read_only=True, allow_null=True)

    class Meta(OrderListSerializer.Meta):
        fields = OrderListSerializer.Meta.fields + (
            "items", "financials", "shipping_address", "billing_address", "shipping_method_code",
            "shipping_method_name", "carrier_name", "estimated_min_days", "estimated_max_days",
            "payment_expires_at", "confirmed_at", "cancelled_at", "delivered_at", "created_at", "updated_at",
        )
        read_only_fields = fields

# Order History Serializer
class OrderHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderStatusHistory
        fields = ("previous_status", "new_status", "created_at")
        read_only_fields = fields


# Order Error Serializer
class OrderErrorSerializer(serializers.Serializer):
    error_code = serializers.CharField()
    detail = serializers.CharField()
    errors = serializers.JSONField(required=False)


# Admin Order Query Serializer
class AdminOrderQuerySerializer(OrderQuerySerializer):
    customer_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    customer_email = serializers.EmailField(required=False, help_text="Exact purchase-time email.")
    payment_method = serializers.ChoiceField(choices=Order.PaymentMethod.choices, required=False)


# Admin Order List Serializer
class AdminOrderListSerializer(OrderListSerializer):
    customer_id = serializers.IntegerField(read_only=True)

    class Meta(OrderListSerializer.Meta):
        fields = OrderListSerializer.Meta.fields + ("customer_id", "customer_email")
        read_only_fields = fields


# Admin Order Detail Serializer
class AdminOrderDetailSerializer(OrderDetailSerializer):
    customer_id = serializers.IntegerField(read_only=True)

    class Meta(OrderDetailSerializer.Meta):
        fields = OrderDetailSerializer.Meta.fields + (
            "customer_id", "customer_email", "customer_note", "cancellation_reason",
        )
        read_only_fields = fields


# Admin Order History Serializer
class AdminOrderHistorySerializer(OrderHistorySerializer):
    changed_by_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta(OrderHistorySerializer.Meta):
        fields = OrderHistorySerializer.Meta.fields + ("changed_by_id", "reason")
        read_only_fields = fields


# Order Action Serializer
class OrderActionSerializer(StrictInputSerializer):
    """Lifecycle commands accept no field overrides."""
