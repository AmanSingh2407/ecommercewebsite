from rest_framework import serializers as s

from catalog.models import validate_iso_4217_currency
from .vendor_analytics_periods import INTERVALS, PRESETS


# Stock Filters
class StockFilters(s.Serializer):
    warehouse_id = s.UUIDField(required=False)


# Period Filters
class PeriodFilters(StockFilters):
    period = s.ChoiceField(choices=PRESETS, default="last_30_days",
                           help_text="Custom requires both inclusive dates. Asia/Kolkata.")
    date_from = s.DateField(required=False)
    date_to = s.DateField(required=False)
    currency = s.CharField(max_length=3, required=False)

    def validate_currency(self, value):
        return validate_iso_4217_currency(value)

    # Input Validation
    def validate(self, attrs):
        dates = {"date_from", "date_to"}.intersection(attrs)
        if len(dates) != (2 if attrs["period"] == "custom" else 0):
            raise s.ValidationError("Use both dates with custom only.")
        return attrs


# Comparison Filters
class ComparisonFilters(PeriodFilters):
    compare_previous = s.BooleanField(default=True)


# Graph Filters
class GraphFilters(PeriodFilters):
    interval = s.ChoiceField(choices=list(INTERVALS), default="daily")


# Product Filters
class ProductFilters(PeriodFilters):
    product_id = s.UUIDField(required=False)
    group_by = s.ChoiceField(choices=["product", "variant"], default="product")
    ordering = s.ChoiceField(choices=["quantity_sold", "-quantity_sold", "gross_sales", "-gross_sales"],
                             default="-quantity_sold", help_text="Gross sales ranked within currency.")
    page = s.IntegerField(min_value=1, max_value=2147483647, default=1)
    page_size = s.IntegerField(min_value=1, max_value=50, default=20)


# Decimal
def decimal(**kwargs):
    return s.DecimalField(38, 2, **kwargs)


# Window
class Window(s.Serializer):
    start = s.DateTimeField(help_text="Inclusive local start.")
    end = s.DateTimeField(help_text="Exclusive end, capped at query time.")


# Sales Total
class SalesTotal(s.Serializer):
    currency = s.CharField()
    gross_sales = decimal(help_text="Sum of confirmed qualifying suborder grand totals before refunds.")
    orders = s.IntegerField(help_text="Distinct qualifying parent orders.")
    suborders = s.IntegerField()
    products_sold = s.IntegerField()
    refunded_amount = decimal(help_text="Processed allocations to these purchases, including later refunds.")
    average_order_value = decimal(allow_null=True, help_text="Gross divided by distinct qualifying orders.")
    product_subtotal = decimal()
    product_tax = decimal()
    shipping = decimal()
    shipping_tax = decimal()
    coupon_discount = decimal()
    cod_fee = decimal()
    cod_tax = decimal()


# Sales Point
class SalesPoint(SalesTotal):
    period_start = s.DateTimeField()
    period_end = s.DateTimeField()


# Sales Graph
class SalesGraph(Window):
    interval = s.CharField()
    points = SalesPoint(many=True)


# Duration Metric
class DurationMetric(s.Serializer):
    samples = s.IntegerField()
    average_seconds = s.FloatField(allow_null=True)


# Order Metrics
class OrderMetrics(s.Serializer):
    suborders = s.IntegerField()
    distinct_orders = s.IntegerField()
    status_counts = s.DictField(child=s.IntegerField())
    delivery_rate = decimal(allow_null=True)
    cancellation_rate = decimal(allow_null=True)
    fulfillment = DurationMetric()
    delivery = DurationMetric()


# Order Report
class OrderReport(Window, OrderMetrics):
    pass


# Customer Metrics
class CustomerMetrics(s.Serializer):
    customers = s.IntegerField()
    new_customers = s.IntegerField()
    returning_customers = s.IntegerField()
    repeat_customers = s.IntegerField()
    repeat_purchase_rate = decimal(allow_null=True)
    orders_per_customer = decimal(allow_null=True)
    qualifying_orders = s.IntegerField()
    sales = SalesTotal(many=True)


# Dashboard Metrics
class DashboardMetrics(CustomerMetrics):
    operations = OrderMetrics()
    products_sold = s.IntegerField()
    returned_quantity = s.IntegerField()


# Growth
class Growth(s.Serializer):
    current = s.IntegerField()
    previous = s.IntegerField()
    change = s.IntegerField()
    percentage = decimal(allow_null=True)
    direction = s.CharField(help_text="new, up, down or flat. Zero baseline has null percentage.")


# Sales Growth
class SalesGrowth(Growth):
    currency = s.CharField()
    current = decimal()
    previous = decimal()
    change = decimal()


# Comparison
class Comparison(Window):
    customers = Growth()
    new_customers = Growth()
    returning_customers = Growth()
    repeat_customers = Growth()
    qualifying_orders = Growth()
    gross_sales = SalesGrowth(many=True)


# Customer Report
class CustomerReport(Window):
    current = CustomerMetrics()
    comparison = Comparison(allow_null=True)


# Stock Cards
class StockCards(s.Serializer):
    active_offers = s.IntegerField()
    low_stock_offers = s.IntegerField()
    out_of_stock_offers = s.IntegerField()


# Conversion Availability
class ConversionAvailability(s.Serializer):
    available = s.BooleanField()
    conversion_rate = decimal(allow_null=True)
    reason = s.CharField()


# Dashboard Report
class DashboardReport(CustomerReport):
    current = DashboardMetrics()
    stock = StockCards()
    conversion = ConversionAvailability()


# Stock Counts
class StockCounts(s.Serializer):
    tracked_records = s.IntegerField()
    active_records = s.IntegerField()
    physical_quantity = s.IntegerField()
    reserved_quantity = s.IntegerField(help_text="Effective reserved on eligible sites after expired holds.")
    available_quantity = s.IntegerField()


# Warehouse Counts
class WarehouseCounts(StockCounts):
    warehouse_id = s.UUIDField()


# Inventory Report
class InventoryReport(StockCards, StockCounts):
    offers = s.IntegerField()
    in_stock_offers = s.IntegerField()
    warehouses = WarehouseCounts(many=True)


# Return Cohort
class ReturnCohort(s.Serializer):
    products_sold = s.IntegerField()
    returned_quantity = s.IntegerField()
    return_rate = decimal(allow_null=True)


# Reason Count
class ReasonCount(s.Serializer):
    code = s.CharField()
    count = s.IntegerField()


# Request Activity
class RequestActivity(s.Serializer):
    requests = s.IntegerField()
    pending_reviews = s.IntegerField()
    approved = s.IntegerField()
    rejected = s.IntegerField()
    reasons = ReasonCount(many=True)


# Inspection Activity
class InspectionActivity(s.Serializer):
    accepted_quantity = s.IntegerField()
    partially_accepted_quantity = s.IntegerField()
    rejected_quantity = s.IntegerField()


# Refund Activity
class RefundActivity(s.Serializer):
    currency = s.CharField()
    refund_count = s.IntegerField()
    refunded_amount = decimal()


# Return Report
class ReturnReport(Window):
    activity = RequestActivity()
    inspections = InspectionActivity()
    refunds = RefundActivity(many=True)
    cohort = ReturnCohort()


# Ranked Product
class RankedProduct(s.Serializer):
    product_id = s.UUIDField(allow_null=True)
    product_name = s.CharField()
    product_image = s.CharField(allow_null=True)
    variant_id = s.UUIDField(allow_null=True)
    variant_sku = s.CharField(allow_null=True)
    variant_attributes = s.JSONField(allow_null=True)
    offer_id = s.UUIDField(allow_null=True)
    seller_sku = s.CharField(allow_null=True)
    currency = s.CharField()
    quantity_sold = s.IntegerField()
    gross_sales = decimal(help_text="Line totals including line tax less item coupon allocations, before refunds.")
    orders = s.IntegerField()
    returned_quantity = s.IntegerField()
    return_rate = decimal(allow_null=True)


# Product Report
class ProductReport(Window):
    count = s.IntegerField()
    page = s.IntegerField()
    page_size = s.IntegerField()
    results = RankedProduct(many=True)
