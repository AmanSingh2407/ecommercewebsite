"""Read-only customer projections under the existing vendor order gates."""
from drf_spectacular.utils import OpenApiExample, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from . import vendor_customer_services as service
from .marketplace_permissions import marketplace_orders_disabled_response
from .marketplace_views import _OPENAPI_ERRORS, _VendorOrderView
from .vendor_customer_serializers import (
    CustomerFilters, HistoryFilters, VendorCustomerDetailSerializer,
    VendorCustomerHistorySerializer, VendorCustomerPageSerializer,
)

_CUSTOMER = {
    "customer_id": "a1234567-0000-4000-8000-000000000001", "display_name": "Customer a1234567",
    "first_purchase": "2026-06-02T10:05:00+05:30", "last_purchase": "2026-06-02T10:05:00+05:30",
    "total_orders": 1, "total_quantity": 2, "repeat_customer": False,
    "purchase_totals": [{"currency": "INR", "gross_amount": "400.00", "refunded_amount": "0.00"}],
}
_ORDER = {
    "id": _CUSTOMER["customer_id"], "suborder_number": "SUB-101", "order_number": "TEST-101",
    "order_date": "2026-06-02T10:00:00+05:30", "status": "CONFIRMED", "payment_status": "PAID",
    "item_count": 1, "total_quantity": 2, "grand_total": "400.00", "currency": "INR",
    "fulfillment": {"allocated_qty": 0, "packed_qty": 0, "shipped_qty": 0, "delivered_qty": 0},
    "returned_quantity": 0,
}
_PAGE = {"count": 1, "page": 1, "page_size": 20}


# Schema
def _schema(operation, summary, response, example, filters=None):
    return extend_schema(
        operation_id="vendor_customers_" + operation, tags=["Vendor Customers"], summary=summary,
        description=(
            "Bearer JWT and current OWNER of an ACTIVE vendor. Requires marketplace public catalog, cart, "
            "checkout and orders gates. Seller-only aliases, no contacts or account IDs. Confirmed paid "
            "purchases include subsequent refunds. History also shows cancellations. Gross by currency "
            "is purchase value, never settlement. Dates are inclusive, page size 1-50 (default 20)."
        ),
        parameters=[filters] if filters else [],
        responses={200: response, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        examples=[
            OpenApiExample("Synthetic purchase", value=example, response_only=True),
            OpenApiExample("Invalid filters", value={"error_code": "invalid_request",
                           "detail": "Check the request fields."}, status_codes=["400"], response_only=True),
            OpenApiExample("Hidden resource", value={"error_code": "not_found",
                           "detail": "Resource not found."}, status_codes=["404"], response_only=True),
        ],
    )


# Customers
class _Customers(_VendorOrderView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_orders_read"

    def filters(self, serializer):
        query = self.request.query_params
        if any(len(values) != 1 for _, values in query.lists()):
            raise ValidationError("Repeated parameter.")
        filters = serializer(data=query.dict())
        filters.is_valid(raise_exception=True)
        return filters.validated_data


# Customer List
class CustomerList(_Customers):
    allowed_query_params = frozenset(CustomerFilters().fields)

    @_schema("list", "List customers by first and last confirmed purchase", VendorCustomerPageSerializer,
             {**_PAGE, "results": [_CUSTOMER]}, CustomerFilters)
    # GET Handler
    def get(self, request):
        if (disabled := marketplace_orders_disabled_response()) is not None:
            return disabled
        result = service.list_vendor_customers(request.user, self.filters(CustomerFilters))
        return Response(VendorCustomerPageSerializer(result).data)


# Customer Detail
class CustomerDetail(_Customers):
    @_schema("retrieve", "Customer purchase summary and five latest suborders", VendorCustomerDetailSerializer,
             {**_CUSTOMER, "cancelled_orders": 0, "returned_quantity": 0, "recent_orders": [_ORDER]})
    # GET Handler
    def get(self, request, customer_id):
        if (disabled := marketplace_orders_disabled_response()) is not None:
            return disabled
        result = service.get_vendor_customer(request.user, customer_id)
        return Response(VendorCustomerDetailSerializer(result).data)


# Customer History
class CustomerHistory(_Customers):
    allowed_query_params = frozenset(HistoryFilters().fields)

    @_schema("orders", "Seller suborders by placement date and purchase reference",
             VendorCustomerHistorySerializer, {**_PAGE, "results": [_ORDER]}, HistoryFilters)
    # GET Handler
    def get(self, request, customer_id):
        if (disabled := marketplace_orders_disabled_response()) is not None:
            return disabled
        result = service.get_vendor_customer_orders(request.user, customer_id, self.filters(HistoryFilters))
        return Response(VendorCustomerHistorySerializer(result).data)
