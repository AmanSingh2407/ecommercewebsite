from django.conf import settings
from drf_spectacular.utils import OpenApiExample, extend_schema, extend_schema_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from orders.marketplace_permissions import marketplace_orders_disabled_response
from orders.marketplace_views import _OPENAPI_ERRORS, _VendorOrderView
from . import vendor_analytics_serializers as schema
from .vendor_analytics_services import report


# Analytics Endpoint
class AnalyticsView(_VendorOrderView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_orders_read"

    # GET Handler
    def get(self, request):
        if self.kind != "inventory":
            if (disabled := marketplace_orders_disabled_response()) is not None:
                return disabled
        if self.kind == "returns" and not settings.MARKETPLACE_RETURNS_ENABLED:
            return Response({"error_code": "marketplace_returns_disabled",
                             "detail": "Marketplace returns are not enabled."}, status=404)
        query = request.query_params
        if any(len(values) != 1 for _, values in query.lists()):
            raise ValidationError("Duplicate filter.")
        filters = self.filters(data=query.dict())
        filters.is_valid(raise_exception=True)
        payload = report(request.user, self.kind, filters.validated_data)
        return Response(self.output(payload).data)


_GRAPH = {
    "start": "2026-06-01T00:00:00+05:30", "end": "2026-06-02T00:00:00+05:30", "interval": "daily",
    "points": [{
        "period_start": "2026-06-01T00:00:00+05:30", "period_end": "2026-06-02T00:00:00+05:30",
        "currency": "INR", "orders": 1, "suborders": 1, "products_sold": 2,
        "gross_sales": "120.00", "average_order_value": "120.00", "product_subtotal": "100.00",
        "product_tax": "10.00", "shipping": "10.00", "shipping_tax": "0.00",
        "coupon_discount": "0.00", "cod_fee": "0.00", "cod_tax": "0.00", "refunded_amount": "0.00",
    }],
}


# Endpoint
def endpoint(kind, tag, filters, output, description):
    """Bind one validated query allowlist and one response schema to each read."""
    def decorate(cls):
        cls.kind, cls.filters, cls.output = kind, filters, output
        cls.allowed_query_params = frozenset(filters().fields)
        access = "JWT, current OWNER of an ACTIVE vendor. "
        if kind != "inventory":
            access += ("Requires public catalog, cart, checkout and orders gates. Asia/Kolkata, "
                       f"maximum {settings.VENDOR_ANALYTICS_MAX_DAYS} days. Example: "
                       "?period=custom&date_from=2026-06-01&date_to=2026-06-30. "
                       "Amounts are grouped by currency and never indicate settlement. ")
        errors = {k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}
        examples = [OpenApiExample("Invalid filter", response_only=True, status_codes=["400"],
                                   value={"error_code": "invalid_request", "detail": "Check the request fields."})]
        if kind == "sales":
            examples.append(OpenApiExample("One day", response_only=True, value=_GRAPH))
        return extend_schema_view(get=extend_schema(
            operation_id="vendor_analytics_" + kind.replace("-", "_"), tags=["Vendor " + tag],
            summary=tag, description=access + description, parameters=[filters],
            responses={200: output, **errors}, examples=examples,
        ))(cls)
    return decorate


@endpoint("summary", "Dashboard", schema.ComparisonFilters, schema.DashboardReport,
          "Confirmation sales, placement operations, live stock. Conversion unavailable without visitor tracking.")
# Summary
class Summary(AnalyticsView):
    pass


@endpoint("sales", "Sales Analytics", schema.GraphFilters, schema.SalesGraph,
          "Continuous confirmation-date buckets per currency. A selected currency also fills an empty range.")
# Sales
class Sales(AnalyticsView):
    pass


@endpoint("orders", "Order Analytics", schema.PeriodFilters, schema.OrderReport,
          "Current status of suborders created in range. Rates use all suborders. Durations omit missing timestamps.")
# Orders
class Orders(AnalyticsView):
    pass


@endpoint("top-products", "Product Analytics", schema.ProductFilters, schema.ProductReport,
          "Confirmed sales by product or seller offer. One-based pages of 20, maximum 50. Gross ranked within currency.")
# Products
class Products(AnalyticsView):
    pass


@endpoint("customers", "Customer Analytics", schema.ComparisonFilters, schema.CustomerReport,
          "First-ever seller purchase defines new buyers. Repeat requires two purchases within the period.")
# Customers
class Customers(AnalyticsView):
    pass


@endpoint("returns", "Return Analytics", schema.PeriodFilters, schema.ReturnReport,
          "Requires MARKETPLACE_RETURNS_ENABLED. Activity by request, inspection and refund processing time. "
          "Cohort by confirmation date.")
# Returns
class Returns(AnalyticsView):
    pass


@endpoint("inventory", "Inventory Analytics", schema.StockFilters, schema.InventoryReport,
          "Current effective inventory for tracked seller offers. Uses existing inventory read access.")
# Inventory
class Inventory(AnalyticsView):
    throttle_scope = "vendor_inventory_read"
