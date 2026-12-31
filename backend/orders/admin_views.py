"""Store-wide Orders access through dynamic permissions, independent of customer routes."""
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema, extend_schema_view
from rest_framework.response import Response

from authorization.permissions import HasDynamicPermission
from . import services
from .models import Order
from .serializers import (
    AdminOrderDetailSerializer, AdminOrderHistorySerializer, AdminOrderListSerializer,
    AdminOrderQuerySerializer, CancelOrderSerializer, OrderActionSerializer, OrderErrorSerializer,
    OrderListSerializer,
)
from .views import OrderPagination, OrdersBase

_TAGS = ["Admin Orders"]
_ERRORS = {
    400: OpenApiResponse(OrderErrorSerializer, description="Invalid parameters or request body."),
    401: OpenApiResponse(OrderErrorSerializer, description="Valid JWT required."),
    403: OpenApiResponse(OrderErrorSerializer, description="Inactive, locked or missing the required permission."),
    404: OpenApiResponse(OrderErrorSerializer, description="Order or page unavailable."),
    429: OpenApiResponse(OrderErrorSerializer, description="Order request throttle exceeded."),
    503: OpenApiResponse(OrderErrorSerializer, description="Orders temporarily unavailable."),
}


# Admin Orders Base
class AdminOrdersBase(OrdersBase):
    permission_classes = [*OrdersBase.permission_classes, HasDynamicPermission]
    required_permission = "orders.order.view"
    serializer_class = AdminOrderDetailSerializer
    transition_error = "Order state, payment or stock prevents this action."
    validation_error = "Order operation failed validation."

    # Filter Queryset
    def get_queryset(self):
        return Order.objects.filter(order_scope=Order.Scope.LEGACY)


# Admin Order List
class AdminOrderList(AdminOrdersBase):
    pagination_class = OrderPagination

    def filter_order_list(self, orders, params):
        for key, lookup in (("customer_id", "customer_id"), ("customer_email", "customer_email__iexact"),
                            ("payment_method", "payment_method")):
            if key in params:
                orders = orders.filter(**{lookup: params[key]})
        return orders

    @extend_schema(tags=_TAGS, operation_id="admin_orders_list", parameters=[AdminOrderQuerySerializer],
                   description="Requires orders.order.view. Search by partial order number. "
                               "Dates are inclusive local placement dates. Page size defaults to 20, maximum 100.",
                   responses={200: AdminOrderListSerializer(many=True), **_ERRORS})
    # GET Handler
    def get(self, request):
        return self.order_page(request, AdminOrderQuerySerializer, AdminOrderListSerializer)


# Admin Order Detail
class AdminOrderDetail(AdminOrdersBase):
    @extend_schema(tags=_TAGS, operation_id="admin_orders_detail",
                   description="Requires orders.order.view. Read the original snapshots and customer instructions.",
                   responses={200: AdminOrderDetailSerializer, **_ERRORS})
    # GET Handler
    def get(self, request, id):
        return self.detail(id)


# Admin Order History
class AdminOrderHistory(AdminOrdersBase):
    @extend_schema(tags=_TAGS, operation_id="admin_orders_history",
                   description="Requires orders.order.view. Chronological events with actor IDs and reasons.",
                   responses={200: AdminOrderHistorySerializer(many=True), **_ERRORS})
    # GET Handler
    def get(self, request, id):
        events = self.get_object().status_history.order_by("created_at", "pk")
        return Response(AdminOrderHistorySerializer(events, many=True).data)


# Order Command
class OrderCommand(AdminOrdersBase):
    required_permission = "orders.order.update"
    input_class = OrderActionSerializer
    operation = None

    # POST Handler
    def post(self, request, id):
        order = self.get_object()
        payload = self.input_class(data=request.data)
        payload.is_valid(raise_exception=True)
        updated = self.operation(order=order, actor=request.user, **payload.validated_data)
        # A write permission alone must not expose customer contact details or staff notes.
        return Response(OrderListSerializer(updated).data)


# Command Schema
def command_schema(action, description):
    cancel = action == "cancel"
    permission = "orders.order.cancel" if cancel else "orders.order.update"
    return extend_schema_view(post=extend_schema(
        tags=_TAGS, operation_id=f"admin_orders_{action}",
        description=f"Requires {permission}. {description}",
        request=CancelOrderSerializer if cancel else None,
        examples=[OpenApiExample("Cancel", request_only=True,
                                 value={"reason": "Customer requested cancellation"})] if cancel else [],
        responses={200: OrderListSerializer, **_ERRORS,
                   409: OpenApiResponse(OrderErrorSerializer, description="Ineligible or duplicate transition.")},
    ))


# Confirm Order
@command_schema("confirm", "Confirm a pending COD order and consume valid stock holds. No payment capture.")
class ConfirmOrder(OrderCommand):
    operation = staticmethod(services.confirm_order)


# Process Order
@command_schema("process", "Start processing a confirmed order.")
class ProcessOrder(OrderCommand):
    operation = staticmethod(services.process_order)


# Pack Order
@command_schema("pack", "Mark a processing order packed.")
class PackOrder(OrderCommand):
    operation = staticmethod(services.pack_order)


# Ship Order
@command_schema("ship", "Mark a packed order shipped.")
class ShipOrder(OrderCommand):
    operation = staticmethod(services.ship_order)


# Deliver Order
@command_schema("deliver", "Mark a shipped order delivered without changing payment status.")
class DeliverOrder(OrderCommand):
    operation = staticmethod(services.deliver_order)


@command_schema("cancel", "Cancel eligible pending orders or confirmed unpaid COD before processing. "
                "Release holds or restore consumed stock with an audit movement. No refunds.")
# Cancel Order
class CancelOrder(OrderCommand):
    required_permission = "orders.order.cancel"
    input_class = CancelOrderSerializer
    operation = staticmethod(services.cancel_order)
