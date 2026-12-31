"""Shared HTTP handling and JWT customer order endpoints. All state changes go through orders.services."""
from django.db import DatabaseError
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, PolymorphicProxySerializer, extend_schema
from rest_framework import generics, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from accounts.authentication import AccountJWTAuthentication

from cart.permissions import IsActiveCustomer
from checkout import quotations
from payments.gateways.exceptions import GatewayError
from . import services
from .models import Order
from .serializers import (
    CancelOrderSerializer, OrderDetailSerializer, OrderErrorSerializer, OrderHistorySerializer,
    OrderListSerializer, OrderQuerySerializer, PlaceOrderSerializer, ReconfirmationSerializer,
)


# Order Pagination
class OrderPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


# Orders Base
class OrdersBase(generics.GenericAPIView):
    """Common HTTP behavior. Subclasses must supply an explicitly scoped queryset."""

    transition_error = "This order cannot be cancelled."
    validation_error = "Check your cart, addresses and shipping selection."
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsAuthenticated, IsActiveCustomer]
    serializer_class = OrderDetailSerializer
    pagination_class = None
    lookup_url_kwarg = "id"

    def get_throttles(self):
        self.throttle_scope = "orders_write" if self.request.method == "POST" else "orders_read"
        return [*super().get_throttles(), ScopedRateThrottle()]

    def filter_order_list(self, orders, params):
        return orders

    def order_page(self, request, query_class, result_class):
        query = query_class(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data
        orders = self.get_queryset()
        for key, lookup in (("status", "status"), ("payment_status", "payment_status"),
                            ("date_from", "placed_at__date__gte"), ("date_to", "placed_at__date__lte"),
                            ("search", "order_number__icontains")):
            if key in params:
                orders = orders.filter(**{lookup: params[key]})
        orders = self.filter_order_list(orders, params)
        page = self.paginate_queryset(orders.order_by(params["ordering"], "-pk"))
        return self.get_paginated_response(result_class(page, many=True).data)

    def detail(self, pk, code=200):
        orders = self.get_queryset().prefetch_related("items", "addresses")
        return Response(self.get_serializer(get_object_or_404(orders, pk=pk)).data, status=code)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def handle_exception(self, exc):
        if isinstance(exc, GatewayError):
            code = 400 if exc.code in ("online_disabled", "unsupported_currency", "invalid_intent") else 503
            return Response({"error_code": "payment_unavailable", "detail": "Payment method unavailable."}, status=code)
        if isinstance(exc, quotations.SigningUnavailable):
            return Response({"error_code": "quotation_unavailable",
                             "detail": "Checkout quotation temporarily unavailable."}, status=503)
        if isinstance(exc, quotations.InvalidQuotation):
            return Response({"error_code": "invalid_quotation", "detail": "Invalid checkout quotation."}, status=400)
        if isinstance(exc, quotations.ReconfirmationRequired):
            return Response({
                "code": "checkout_reconfirmation_required",
                "detail": "Checkout details have changed or the quotation has expired. Please review your checkout again.",
                "requires_reconfirmation": True,
            }, status=409)
        if isinstance(exc, services.IdempotencyConflict):
            return Response({"error_code": "idempotency_conflict",
                             "detail": "This key was used with different order inputs."}, status=409)
        if isinstance(exc, services.InvalidTransition):
            return Response({"error_code": "invalid_transition",
                             "detail": self.transition_error}, status=409)
        if isinstance(exc, services.OrderError):
            code = getattr(exc, "code", None) or "order_validation"
            if code in ("unauthorized", "forbidden"):
                return Response({"error_code": code, "detail": "Access denied."}, status=403)
            return Response({"error_code": code, "detail": self.validation_error},
                            status=400)
        if isinstance(exc, DatabaseError):
            return Response({"error_code": "orders_unavailable", "detail": "Orders temporarily unavailable."},
                            status=503)
        response = super().handle_exception(exc)
        if response.status_code == 400:
            response.data = {"error_code": "validation_error", "detail": "Invalid request.",
                             "errors": response.data}
        else:
            code = {401: "unauthenticated", 403: "forbidden", 404: "not_found",
                    429: "throttled"}.get(response.status_code, "request_error")
            response.data = {"error_code": code, "detail": response.data.get("detail", "Request failed.")}
        return response


# Customer Orders Base
class CustomerOrdersBase(OrdersBase):
    # Filter Queryset
    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Order.objects.none()
        return Order.objects.filter(customer=self.request.user, order_scope=Order.Scope.LEGACY)


_TAGS = ["Customer Orders"]
_ERRORS = {
    400: OpenApiResponse(OrderErrorSerializer, description="Invalid input or unavailable cart, address or rate.",
                         examples=[OpenApiExample("Invalid input", value={
                             "error_code": "validation_error", "detail": "Invalid request.",
                             "errors": {"payment_method": ["Payment method unavailable."]},
                         })]),
    401: OpenApiResponse(OrderErrorSerializer, description="Missing or invalid access JWT."),
    403: OpenApiResponse(OrderErrorSerializer, description="Inactive or locked account."),
    404: OpenApiResponse(OrderErrorSerializer, description="Order or page unavailable."),
    429: OpenApiResponse(OrderErrorSerializer, description="Request rate exceeded."),
    503: OpenApiResponse(OrderErrorSerializer, description="Database or required signing configuration unavailable."),
}
_SAMPLE = {
    "id": "01adff68-525f-4c1c-bf43-fc945edc14b6", "order_number": "ORD-0123456789ABCDEF0123456789ABCDEF",
    "status": "PENDING", "payment_method": "COD", "payment_status": "UNPAID", "currency": "INR",
    "grand_total": "1180.00", "placed_at": "2026-12-21T09:30:00+05:30",
}
_DETAIL = {**_SAMPLE, "financials": {"subtotal": "1000.00", "tax_total": "180.00",
           "shipping_charge": "0.00", "cod_fee": "0.00", "grand_total": "1180.00", "currency": "INR"},
           "items": [{"product_name": "Notebook", "quantity": 2, "line_total": "1180.00"}]}


# Customer Orders Endpoint
class CustomerOrdersView(CustomerOrdersBase):
    pagination_class = OrderPagination

    @extend_schema(tags=_TAGS, operation_id="customer_orders_list", parameters=[OrderQuerySerializer],
                   description="Own orders only. Dates are inclusive in store application time. "
                               "Search matches part of the order number. Default page size 20, maximum 100.",
                   responses={200: OrderListSerializer(many=True), **_ERRORS},
                   examples=[OpenApiExample("Order", value=_SAMPLE, response_only=True)])
    # GET Handler
    def get(self, request):
        return self.order_page(request, OrderQuerySerializer, OrderListSerializer)

    @extend_schema(tags=_TAGS, operation_id="customer_orders_place", request=PlaceOrderSerializer,
                   description="Submit the active cart as COD or enabled ONLINE. Send idempotency_key in "
                               "the JSON body. Identical retries return the existing order even after clearing "
                               "the cart. Use a fresh key for a new purchase. New ONLINE orders require a signed preview. "
                               "Send quotation_token after customer confirmation. Legacy COD without it has no "
                               "reconfirmation protection. On checkout_reconfirmation_required, preview again, "
                               "display the updated amount and obtain explicit confirmation. Never silently retry.",
                   responses={201: OpenApiResponse(OrderDetailSerializer, description="Created pending order."),
                              200: OpenApiResponse(OrderDetailSerializer, description="Idempotent replay."),
                              409: OpenApiResponse(PolymorphicProxySerializer(
                                  component_name="CustomerOrderConflict",
                                  serializers=[OrderErrorSerializer, ReconfirmationSerializer],
                                  resource_type_field_name=None, many=False,
                              ), description="Idempotency conflict or checkout reconfirmation required."),
                              **_ERRORS},
                   examples=[OpenApiExample("COD request", request_only=True, value={
                       "quotation_token": "<opaque token from preview>",
                       "shipping_address_id": 12, "shipping_method_id": "c12b26d1-d24b-428f-886e-e2fc1842cb78",
                       "payment_method": "COD", "idempotency_key": "checkout-127", "customer_note": "Ring bell",
                   }), OpenApiExample("ONLINE request", request_only=True, value={
                       "quotation_token": "<opaque token from preview>",
                       "shipping_address_id": 12, "shipping_method_id": "c12b26d1-d24b-428f-886e-e2fc1842cb78",
                       "payment_method": "ONLINE", "idempotency_key": "checkout-128", "customer_note": "Ring bell",
                   }), OpenApiExample("Pending order excerpt", value=_DETAIL, response_only=True,
                                      status_codes=["200", "201"])])
    # POST Handler
    def post(self, request):
        serializer = PlaceOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order, created = services.place_order(user=request.user, **serializer.validated_data)
        return self.detail(order.pk, status.HTTP_201_CREATED if created else status.HTTP_200_OK)


# Customer Order Endpoint
class CustomerOrderView(CustomerOrdersBase):
    @extend_schema(tags=_TAGS, operation_id="customer_orders_detail",
                   description="Purchase-time snapshots. Shipping is also billing when no separate billing was saved.",
                   responses={200: OrderDetailSerializer, **_ERRORS},
                   examples=[OpenApiExample("Order excerpt", value=_DETAIL, response_only=True)])
    # GET Handler
    def get(self, request, id):
        return self.detail(id)


# Customer Cancel Endpoint
class CustomerCancelView(CustomerOrdersBase):
    @extend_schema(tags=_TAGS, operation_id="customer_orders_cancel", request=CancelOrderSerializer,
                   description="Cancel an eligible pending order before expiry. Requires a reason. "
                               "Releases holds. No refunds or cancellation of confirmed orders.",
                   responses={200: OrderDetailSerializer, 409: OpenApiResponse(
                       OrderErrorSerializer, description="Already cancelled or no longer eligible."), **_ERRORS},
                   examples=[OpenApiExample("Cancel", request_only=True, value={"reason": "Ordered by mistake"}),
                             OpenApiExample("Cancelled order excerpt", response_only=True,
                                            value={**_DETAIL, "status": "CANCELLED"})])
    # POST Handler
    def post(self, request, id):
        order = self.get_object()
        serializer = CancelOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        cancelled = services.cancel_order(order=order, actor=request.user, customer_only=True,
                                          reason=serializer.validated_data["reason"])
        return self.detail(cancelled.pk)


# Customer History Endpoint
class CustomerHistoryView(CustomerOrdersBase):
    @extend_schema(tags=_TAGS, operation_id="customer_orders_history",
                   description="Chronological status changes without operational notes or staff identifiers.",
                   responses={200: OrderHistorySerializer(many=True), **_ERRORS},
                   examples=[OpenApiExample("Placed", response_only=True, value={
                       "previous_status": None, "new_status": "PENDING", "created_at": _SAMPLE["placed_at"],
                   })])
    # GET Handler
    def get(self, request, id):
        events = self.get_object().status_history.order_by("created_at", "pk")
        return Response(OrderHistorySerializer(events, many=True).data)
