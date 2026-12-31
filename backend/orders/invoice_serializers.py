from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers

from .marketplace_serializers import _StrictOrderInputSerializer
from .models import Invoice, InvoiceItem, InvoiceStatus


# Prepare Invoice
class PrepareInvoice(_StrictOrderInputSerializer):
    suborder_id = serializers.UUIDField()


# Invoice Pagination
class InvoicePagination(_StrictOrderInputSerializer):
    page = serializers.IntegerField(min_value=1, max_value=2147483647, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)


# Invoice Filters
class InvoiceFilters(InvoicePagination):
    invoice_number = serializers.CharField(max_length=80, required=False)
    order_number = serializers.CharField(max_length=100, required=False)
    suborder_number = serializers.CharField(max_length=100, required=False)
    status = serializers.ChoiceField(choices=InvoiceStatus.choices, required=False)
    financial_year = serializers.CharField(max_length=16, required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)

    # Input Validation
    def validate(self, attrs):
        if "date_from" in attrs and "date_to" in attrs and attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError("Invalid date range.")
        return attrs


# Admin Invoice Filters
class AdminInvoiceFilters(InvoiceFilters):
    vendor_id = serializers.UUIDField(required=False)


# Invoice Address
class InvoiceAddress(serializers.Serializer):
    full_name = serializers.CharField(required=False)
    address_line_1 = serializers.CharField(required=False)
    address_line_2 = serializers.CharField(required=False)
    city = serializers.CharField(required=False)
    state = serializers.CharField(required=False)
    postal_code = serializers.CharField(required=False)
    country = serializers.CharField(required=False)


# Invoice Snapshot
class InvoiceSnapshot(serializers.ModelSerializer):
    order_number = serializers.CharField(source="order.order_number")
    suborder_number = serializers.CharField(source="suborder.suborder_number")
    vendor_id = serializers.UUIDField()
    billing_address_snapshot = InvoiceAddress(read_only=True)
    shipping_address_snapshot = InvoiceAddress(read_only=True)

    class Meta:
        model = Invoice
        fields = (
            "id", "invoice_number", "order_number", "suborder_number", "vendor_id",
            "financial_year", "status", "is_legal_tax_invoice", "issue_date", "created_at",
            "supplier_legal_name", "supplier_gstin_masked", "supplier_is_gst_registered",
            "supplier_state", "place_of_supply_state", "buyer_name",
            "billing_address_snapshot", "shipping_address_snapshot", "currency",
            "gross_merchandise_total", "product_discount_total", "coupon_discount_total",
            "taxable_value", "cgst_total", "sgst_total", "igst_total", "utgst_total",
            "cess_total", "tax_total", "shipping_charge", "shipping_discount", "shipping_tax",
            "cod_fee", "cod_tax", "grand_total",
        )
        read_only_fields = fields


# Invoice Line
class InvoiceLine(serializers.ModelSerializer):
    class Meta:
        model = InvoiceItem
        fields = (
            "id", "product_name", "seller_sku", "variant_sku", "hsn_sac_code", "quantity",
            "unit_price", "product_discount", "coupon_discount", "taxable_value",
            "tax_percentage", "cgst_amount", "sgst_amount", "igst_amount", "utgst_amount",
            "cess_amount", "tax_amount", "line_total",
        )
        read_only_fields = fields


# Invoice Page
@extend_schema_serializer(many=False)
class InvoicePage(InvoicePagination):
    count = serializers.IntegerField()
    results = InvoiceSnapshot(many=True)


# Invoice Line Page
class InvoiceLinePage(InvoicePagination):
    count = serializers.IntegerField()
    results = InvoiceLine(many=True)
