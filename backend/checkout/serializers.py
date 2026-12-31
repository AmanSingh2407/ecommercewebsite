from rest_framework import serializers

from cart.serializers import StrictInputSerializer
from orders.models import Order
from orders.serializers import OrderFinancialSerializer


# Checkout Preview Input Serializer
class CheckoutPreviewInputSerializer(StrictInputSerializer):
    shipping_address_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    billing_address_id = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, required=False, allow_null=True,
        help_text="Defaults to the customer shipping address.",
    )
    shipping_method_id = serializers.UUIDField()
    payment_method = serializers.ChoiceField(choices=Order.PaymentMethod.choices)


# Checkout Line Serializer
class CheckoutLineSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    product_name = serializers.CharField()
    variant_id = serializers.UUIDField(allow_null=True)
    variant_sku = serializers.CharField(allow_null=True)
    quantity = serializers.IntegerField()
    is_available = serializers.BooleanField()
    line_subtotal = serializers.DecimalField(18, 2, allow_null=True)
    line_tax = serializers.DecimalField(18, 2, allow_null=True)
    line_total = serializers.DecimalField(18, 2, allow_null=True)


# Checkout Cart Serializer
class CheckoutCartSerializer(serializers.Serializer):
    currency = serializers.CharField()
    total_items = serializers.IntegerField()
    total_quantity = serializers.IntegerField(help_text="Quantity of available items.")
    has_unavailable_items = serializers.BooleanField()
    mrp_total = serializers.DecimalField(18, 2)
    subtotal = serializers.DecimalField(18, 2)
    tax_total = serializers.DecimalField(18, 2)
    savings_total = serializers.DecimalField(18, 2)
    final_total = serializers.DecimalField(18, 2)
    items = CheckoutLineSerializer(many=True)


# Checkout Address Serializer
class CheckoutAddressSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    address_type = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()
    postal_code = serializers.CharField()
    country = serializers.CharField()
    is_default = serializers.BooleanField()


# Payment Capability Serializer
class PaymentCapabilitySerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=Order.PaymentMethod.choices)
    enabled = serializers.BooleanField(help_text="Store capability, subject to shipping eligibility.")


# Checkout Init Serializer
class CheckoutInitSerializer(serializers.Serializer):
    cart = CheckoutCartSerializer()
    addresses = CheckoutAddressSerializer(many=True)
    checkout_eligible = serializers.BooleanField(help_text="Ready for preview, subject to a live quote.")
    reason = serializers.CharField(allow_null=True)
    payment_capabilities = PaymentCapabilitySerializer(many=True)


# Checkout Preview Serializer
class CheckoutPreviewSerializer(serializers.Serializer):
    quotation_token = serializers.CharField(help_text="Opaque signed quotation for the confirmed purchase.")
    quotation_expires_at = serializers.DateTimeField()
    items = CheckoutLineSerializer(many=True)
    financials = OrderFinancialSerializer(help_text=(
        "Net subtotal, shipping and COD fees. Tax_total covers merchandise only. "
        "Discounts are already included in the grand total."
    ))
    shipping_method_id = serializers.UUIDField()
    shipping_method_name = serializers.CharField()
    estimated_min_days = serializers.IntegerField()
    estimated_max_days = serializers.IntegerField()
    payment_method = serializers.ChoiceField(choices=Order.PaymentMethod.choices)
    checkout_eligible = serializers.BooleanField()


# Checkout Error Serializer
class CheckoutErrorSerializer(serializers.Serializer):
    error_code = serializers.CharField()
    detail = serializers.CharField()
