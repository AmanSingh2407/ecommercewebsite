"""Explicit allowlists for seller purchase history."""
from rest_framework import serializers

from .models import OrderStatus, PaymentStatus


# Filters
class _Filters(serializers.Serializer):
    search = serializers.CharField(required=False, max_length=150)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    page = serializers.IntegerField(min_value=1, max_value=2147483647, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)

    # Input Validation
    def validate(self, attrs):
        for low, high in (("date_from", "date_to"), ("min_orders", "max_orders")):
            if low in attrs and high in attrs and attrs[low] > attrs[high]:
                raise serializers.ValidationError("Reversed range.")
        return attrs


def _ordering(*fields):
    return serializers.ChoiceField(choices=[s + k for k in fields for s in ("", "-")], default="-" + fields[0])


# Customer Filters
class CustomerFilters(_Filters):
    date_from = serializers.DateField(required=False, help_text="Earliest allowed first purchase (inclusive).")
    date_to = serializers.DateField(required=False, help_text="Latest allowed last purchase (inclusive).")
    search = serializers.CharField(required=False, max_length=150, help_text="Seller alias or purchase references.")
    min_orders = serializers.IntegerField(required=False, min_value=1, max_value=2147483647)
    max_orders = serializers.IntegerField(required=False, min_value=1, max_value=2147483647)
    repeat_customer = serializers.BooleanField(required=False)
    ordering = _ordering("last_purchase", "first_purchase", "total_orders")


# History Filters
class HistoryFilters(_Filters):
    status = serializers.ChoiceField(choices=OrderStatus.choices, required=False)
    payment_status = serializers.ChoiceField(choices=PaymentStatus.choices, required=False)
    ordering = _ordering("order_date", "grand_total", "suborder_number", "status")


# Customer Currency Total Serializer
class CustomerCurrencyTotalSerializer(serializers.Serializer):
    currency = serializers.CharField()
    gross_amount = serializers.DecimalField(38, 2, help_text="Qualifying seller snapshots before refunds.")
    refunded_amount = serializers.DecimalField(38, 2, help_text="Processed purchase allocations only.")


# Vendor Customer Serializer
class VendorCustomerSerializer(serializers.Serializer):
    customer_id = serializers.UUIDField(help_text="Opaque seller relationship key. Never an account ID.")
    display_name = serializers.CharField(help_text="Seller-specific alias. No profile or shipping information.")
    first_purchase = serializers.DateTimeField()
    last_purchase = serializers.DateTimeField()
    total_orders = serializers.IntegerField(help_text="Distinct qualifying parent purchases with this seller.")
    total_quantity = serializers.IntegerField()
    repeat_customer = serializers.BooleanField()
    purchase_totals = CustomerCurrencyTotalSerializer(many=True)


# Customer Fulfillment Serializer
class CustomerFulfillmentSerializer(serializers.Serializer):
    allocated_qty = serializers.IntegerField()
    packed_qty = serializers.IntegerField()
    shipped_qty = serializers.IntegerField()
    delivered_qty = serializers.IntegerField()


# Vendor Customer Order Serializer
class VendorCustomerOrderSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    suborder_number = serializers.CharField()
    order_number = serializers.CharField()
    order_date = serializers.DateTimeField()
    status = serializers.ChoiceField(choices=OrderStatus.choices)
    payment_status = serializers.ChoiceField(choices=PaymentStatus.choices, help_text="Parent payment state.")
    item_count = serializers.IntegerField()
    total_quantity = serializers.IntegerField()
    grand_total = serializers.DecimalField(18, 2)
    currency = serializers.CharField()
    fulfillment = CustomerFulfillmentSerializer()
    returned_quantity = serializers.IntegerField(help_text="Units accepted after return inspection.")


# Vendor Customer Detail Serializer
class VendorCustomerDetailSerializer(VendorCustomerSerializer):
    cancelled_orders = serializers.IntegerField(help_text="Distinct orders with a cancelled seller suborder.")
    returned_quantity = serializers.IntegerField()
    recent_orders = VendorCustomerOrderSerializer(many=True)


# Page
class _Page(serializers.Serializer):
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()


# Vendor Customer Page Serializer
class VendorCustomerPageSerializer(_Page):
    results = VendorCustomerSerializer(many=True)


# Vendor Customer History Serializer
class VendorCustomerHistorySerializer(_Page):
    results = VendorCustomerOrderSerializer(many=True)
