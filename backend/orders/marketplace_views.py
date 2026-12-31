"""Thin DRF views for feature-gated Marketplace Order REST APIs (MV-1F.11C).

Three strictly separated API surfaces:
1. Customer: ``/api/v1/orders/marketplace/``
2. Vendor:   ``/api/v1/vendor/orders/``
3. Admin:    ``/api/v1/admin/orders/marketplace/``

All routes fail closed (404 ``marketplace_orders_disabled``) unless all four
marketplace feature gates are enabled. Zero DELETE routes, zero ModelViewSet
CRUD, zero public consume/expire mutation endpoints, and zero payment initiation.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from django.db import DatabaseError
from django.db.models import Count, Exists, F, OuterRef, Q, Subquery, Sum
from django.core.files.storage import default_storage
from catalog.models import ProductImage
from vendors.models import VendorStatus
from shipping.fulfillment_permissions import marketplace_shipments_disabled_response
from shipping.models import ShipmentItem, ShipmentStatus
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import exceptions, status
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from cart.permissions import IsActiveCustomer
from inventory.models import StockReservation
from orders import marketplace_services as mo
from orders.marketplace_permissions import (
    HasMarketplaceOrderAdminPermission,
    IsActiveVendorOrderOwner,
    marketplace_orders_disabled_response,
)
from orders.marketplace_serializers import (
    SellerOrderFilters, SellerOrderItemSerializer,
    AdminMarketplaceOrderDetailSerializer,
    AdminMarketplaceOrderListSerializer,
    AdminSubOrderDetailSerializer,
    AdminSubOrderListSerializer,
    ConvertCheckoutInputSerializer,
    CustomerMarketplaceOrderDetailSerializer,
    CustomerMarketplaceOrderListSerializer,
    CustomerMarketplaceSubOrderSerializer,
    MarketplaceCancelInputSerializer,
    MarketplaceOrderErrorSerializer,
    MarketplaceStatusHistorySerializer,
    MarketplaceSubOrderTransitionInputSerializer,
    VendorSubOrderDetailSerializer,
    VendorSubOrderListSerializer,
)
from orders.models import (
    Order,
    OrderAddress,
    OrderItem,
    OrderScope,
    OrderStatus,
    OrderStatusHistory,
    PaymentStatus,
    VendorSubOrder,
    VendorSubOrderStatusHistory,
)

_ERR_MAP = {
    "authentication_required": (status.HTTP_401_UNAUTHORIZED, "Authentication required."),
    "inactive_customer": (status.HTTP_403_FORBIDDEN, "Active customer account required."),
    "access_denied": (status.HTTP_403_FORBIDDEN, "Access denied."),
    "vendor_inactive": (403, "Active vendor required."),
    "owner_required": (status.HTTP_403_FORBIDDEN, "Active vendor owner membership required."),
    "order_not_found": (status.HTTP_404_NOT_FOUND, "Order not found."),
    "session_not_found": (status.HTTP_404_NOT_FOUND, "Checkout session not found."),
    "idempotency_conflict": (status.HTTP_409_CONFLICT, "Idempotency key conflicts with existing order."),
    "session_already_converted": (status.HTTP_409_CONFLICT, "Checkout session is already converted."),
    "session_not_reserved": (status.HTTP_409_CONFLICT, "Checkout session must be RESERVED."),
    "session_expired": (status.HTTP_409_CONFLICT, "Checkout reservation has expired."),
    "cart_not_active": (status.HTTP_409_CONFLICT, "Source cart is no longer active."),
    "cart_changed": (status.HTTP_409_CONFLICT, "Cart contents or pricing changed since reservation."),
    "mixed_cart_scope": (status.HTTP_409_CONFLICT, "Cart contains legacy items."),
    "empty_cart": (status.HTTP_409_CONFLICT, "Source cart is empty."),
    "offer_ineligible": (status.HTTP_409_CONFLICT, "One or more offers are no longer eligible."),
    "warehouse_unavailable": (status.HTTP_409_CONFLICT, "Fulfillment warehouse is unavailable."),
    "missing_reservation": (status.HTTP_409_CONFLICT, "Missing required stock reservation."),
    "reservation_already_used": (status.HTTP_409_CONFLICT, "Reservation is already attached to an order."),
    "invalid_reservation": (status.HTTP_409_CONFLICT, "Stock reservation is invalid or expired."),
    "reservation_consumed": (status.HTTP_409_CONFLICT, "Consumed stock reservation cannot be released."),
    "financial_mismatch": (status.HTTP_409_CONFLICT, "Order totals failed reconciliation."),
    "conversion_conflict": (status.HTTP_409_CONFLICT, "Order conversion conflict."),
    "fulfillment_not_enabled": (
        status.HTTP_409_CONFLICT,
        "Fulfillment transitions require authorized payment/COD capture and stock consumption.",
    ),
    "invalid_transition": (status.HTTP_409_CONFLICT, "Invalid lifecycle transition."),
    "payment_protected": (status.HTTP_409_CONFLICT, "Paid or settled orders cannot be cancelled here."),
    "payment_reconciliation_required": (
        status.HTTP_409_CONFLICT,
        "Order payment state requires reconciliation review.",
    ),
    "coupons_unsupported": (status.HTTP_400_BAD_REQUEST, "Coupons are not supported."),
    "reason_required": (status.HTTP_400_BAD_REQUEST, "Cancellation reason is required."),
    "invalid_status": (status.HTTP_400_BAD_REQUEST, "Invalid status value."),
    "invalid_idempotency_key": (status.HTTP_400_BAD_REQUEST, "Valid idempotency_key is required."),
    "invalid_identifier": (status.HTTP_400_BAD_REQUEST, "Invalid identifier."),
    "invalid_pagination": (status.HTTP_400_BAD_REQUEST, "Invalid pagination parameters."),
    "invalid_input": (status.HTTP_400_BAD_REQUEST, "Invalid request payload."),
}

_OPENAPI_ERRORS = {
    code: OpenApiResponse(MarketplaceOrderErrorSerializer, description=desc)
    for code, desc in {
        400: "Invalid request fields, filters, or parameters.",
        401: "Authentication required.",
        403: "Insufficient role or permission.",
        404: "Feature disabled or resource not found.",
        409: "Conflict, expired reservation, invalid transition, or payment safeguard.",
        429: "Rate limit exceeded.",
        503: "Orders temporarily unavailable.",
    }.items()
}

_ORDER_ID = OpenApiParameter("order_id", OpenApiTypes.UUID, OpenApiParameter.PATH, required=True)
_SUBORDER_ID = OpenApiParameter("suborder_id", OpenApiTypes.UUID, OpenApiParameter.PATH, required=True)
_IDEM_HEADER = OpenApiParameter(
    "Idempotency-Key", OpenApiTypes.STR, OpenApiParameter.HEADER, required=False,
    description="Optional header; if supplied it must match body idempotency_key.",
)


def _fail(http_status: int, code: str, detail: str) -> Response:
    return Response({"error_code": code, "detail": detail}, status=http_status)


# Parse Pagination
def _parse_pagination(params) -> tuple[int, int]:
    try:
        page = int(params.get("page", "1"))
        page_size = int(params.get("page_size", "20"))
    except (TypeError, ValueError) as exc:
        raise mo.MarketplaceOrderError("Invalid pagination parameters.", code="invalid_pagination") from exc
    if page < 1 or not (1 <= page_size <= 50):
        raise mo.MarketplaceOrderError("Invalid pagination parameters.", code="invalid_pagination")
    return page, page_size


# Parse Date
def _parse_date(raw: str | None, name: str) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise mo.MarketplaceOrderError(f"Invalid {name} date (expected YYYY-MM-DD).", code="invalid_input") from exc


# Is Order Reservation Valid
def _is_order_reservation_valid(order: Order, *, now) -> bool:
    if order.status != OrderStatus.PENDING or order.payment_expires_at is None or order.payment_expires_at <= now:
        return False
    return not OrderItem.objects.filter(
        order=order, stock_reservation__isnull=False,
    ).exclude(stock_reservation__status=StockReservation.Status.ACTIVE).exists()


# Payment Safety Flags
def _payment_safety_flags(order: Order, agg: dict, *, now) -> dict:
    from payments.models import GatewayOrderState, Payment, PaymentStatus as LedgerPayStatus

    pay = Payment.objects.filter(order_id=order.pk).only(
        "status", "gateway_order_state", "reconciliation_required", "expires_at", "method",
    ).first() if order.pk else None

    if agg.get("is_partially_cancelled"):
        pay_state = "blocked_partially_cancelled"
    elif order.status == OrderStatus.CANCELLED:
        pay_state = "blocked_cancelled"
    elif order.status == OrderStatus.EXPIRED or (
        order.status == OrderStatus.PENDING and (order.payment_expires_at is None or order.payment_expires_at <= now)
    ):
        pay_state = "blocked_expired"
    elif pay is not None and (pay.reconciliation_required or pay.gateway_order_state == GatewayOrderState.UNKNOWN):
        pay_state = "reconciliation_required"
    elif order.payment_status == PaymentStatus.PAID or (
        pay is not None and pay.status in (LedgerPayStatus.CAPTURED, LedgerPayStatus.PARTIALLY_REFUNDED, LedgerPayStatus.REFUNDED)
    ):
        pay_state = "payment_completed"
    elif pay is not None and (
        pay.status == LedgerPayStatus.AUTHORIZED or pay.gateway_order_state == GatewayOrderState.CREATING
    ):
        pay_state = "payment_verification_pending"
    elif order.payment_method == "COD":
        pay_state = "cod_authorization_pending"
    elif pay is not None and pay.gateway_order_state == GatewayOrderState.CREATED:
        pay_state = "gateway_order_available"
    else:
        pay_state = "eligible_to_initialize" if _is_order_reservation_valid(order, now=now) else "payment_not_enabled"

    return {
        "is_reservation_valid": _is_order_reservation_valid(order, now=now),
        "is_payment_ready": False,
        "payment_eligibility_status": pay_state,
        "is_adjusted_payable_available": False,
        "is_customer_purchasable": False,
    }


# Serialize Item
def _serialize_item(item: OrderItem) -> dict:
    return {
        "id": item.pk,
        "offer_id": item.offer_id,
        "product_id": item.product_id,
        "variant_id": item.variant_id,
        "seller_sku": item.seller_sku,
        "product_name": item.product_name,
        "product_sku": item.product_sku,
        "variant_sku": item.variant_sku,
        "variant_attributes": item.variant_attributes,
        "quantity": item.quantity,
        "unit_mrp": item.unit_mrp,
        "unit_selling_price": item.unit_selling_price,
        "unit_base_price": item.unit_base_price,
        "unit_tax_amount": item.unit_tax_amount,
        "tax_percentage": item.tax_percentage,
        "tax_rate_code": item.tax_rate_code,
        "hsn_sac_code": item.hsn_sac_code,
        "is_tax_inclusive": item.is_tax_inclusive,
        "line_subtotal": item.line_subtotal,
        "line_discount": item.line_discount,
        "line_tax": item.line_tax,
        "line_total": item.line_total,
    }


# Serialize Customer Order Summary
def _serialize_customer_order_summary(order: Order, *, now, include_customer_id: bool = False) -> dict:
    sub_statuses = list(VendorSubOrder.objects.filter(order=order).values_list("status", flat=True))
    agg = mo._compute_parent_status(sub_statuses)
    data = {
        "id": order.pk,
        "order_number": order.order_number,
        "status": order.status,
        "payment_status": order.payment_status,
        "payment_method": order.payment_method,
        "payment_expires_at": order.payment_expires_at,
        "currency": order.currency,
        "grand_total": order.grand_total,
        "placed_at": order.placed_at,
        **_payment_safety_flags(order, agg, now=now),
    }
    if include_customer_id:
        data["customer_id"] = order.customer_id
    return data


# Fulfillment Summary
def _fulfillment_summary(sub: VendorSubOrder) -> dict:
    from shipping.fulfillment_services import _compute_suborder_fulfillment

    metrics = _compute_suborder_fulfillment(sub)
    return {
        "ordered_qty": metrics["ordered_qty"],
        "allocated_qty": metrics["allocated_qty"],
        "remaining_qty": metrics["remaining_qty"],
        "packed_qty": metrics["packed_qty"],
        "shipped_qty": metrics["shipped_qty"],
        "delivered_qty": metrics["delivered_qty"],
        "rto_qty": metrics["rto_qty"],
        "is_partially_allocated": metrics["is_partially_allocated"],
        "is_partially_packed": metrics["is_partially_packed"],
        "is_partially_shipped": metrics["is_partially_shipped"],
        "is_partially_delivered": metrics["is_partially_delivered"],
        "has_rto": metrics["has_rto"],
    }


# Serialize Customer Suborder
def _serialize_customer_suborder(sub: VendorSubOrder, items: list[OrderItem]) -> dict:
    return {
        "id": sub.pk,
        "suborder_number": sub.suborder_number,
        "vendor_id": sub.vendor_id,
        "vendor_store_name": sub.vendor.store_name,
        "vendor_slug": sub.vendor.slug,
        "status": sub.status,
        "currency": sub.currency,
        "shipping_method_code": sub.shipping_method_code,
        "shipping_method_name": sub.shipping_method_name,
        "carrier_name": sub.carrier_name,
        "estimated_min_days": sub.estimated_min_days,
        "estimated_max_days": sub.estimated_max_days,
        "mrp_total": sub.mrp_total,
        "subtotal": sub.subtotal,
        "discount_total": sub.discount_total,
        "coupon_discount_total": sub.coupon_discount_total,
        "tax_total": sub.tax_total,
        "shipping_charge": sub.shipping_charge,
        "shipping_discount": sub.shipping_discount,
        "shipping_tax": sub.shipping_tax,
        "cod_fee": sub.cod_fee,
        "cod_tax": sub.cod_tax,
        "grand_total": sub.grand_total,
        "fulfillment": _fulfillment_summary(sub),
        "items": [_serialize_item(i) for i in items],
    }


# Serialize Customer Order Detail
def _serialize_customer_order_detail(order: Order, *, now, include_customer_id: bool = False) -> dict:
    subs = list(VendorSubOrder.objects.filter(order=order).select_related("vendor").order_by("created_at", "id"))
    all_items = list(OrderItem.objects.filter(order=order).order_by("suborder_id", "id"))
    by_sub: dict[UUID, list[OrderItem]] = {}
    for item in all_items:
        by_sub.setdefault(item.suborder_id, []).append(item)
    agg = mo._compute_parent_status([s.status for s in subs])
    addresses = list(OrderAddress.objects.filter(order=order).order_by("address_type"))
    data = {
        **_serialize_customer_order_summary(order, now=now, include_customer_id=include_customer_id),
        "customer_note": order.customer_note,
        "mrp_total": order.mrp_total,
        "subtotal": order.subtotal,
        "discount_total": order.discount_total,
        "tax_total": order.tax_total,
        "shipping_charge": order.shipping_charge,
        "shipping_discount": order.shipping_discount,
        "shipping_tax": order.shipping_tax,
        "cod_fee": order.cod_fee,
        "cod_tax": order.cod_tax,
        "shipping_method_code": order.shipping_method_code,
        "shipping_method_name": order.shipping_method_name,
        "estimated_min_days": order.estimated_min_days,
        "estimated_max_days": order.estimated_max_days,
        "aggregation": agg,
        "addresses": addresses,
        "suborders": [_serialize_customer_suborder(s, by_sub.get(s.pk, [])) for s in subs],
    }
    return data


# Seller Rows
def _seller_rows(vendor_id):
    recipient = OrderAddress.objects.filter(
        order_id=OuterRef("order_id"), address_type=OrderAddress.AddressType.SHIPPING)
    lines = OrderItem.objects.filter(
        suborder_id=OuterRef("pk"), order_id=OuterRef("order_id")).values("suborder_id")
    allocated = ShipmentItem.objects.filter(
        shipment__suborder_id=OuterRef("pk"), order_item__suborder_id=OuterRef("pk")
    ).exclude(shipment__status=ShipmentStatus.CANCELLED).values("shipment__suborder_id")
    return VendorSubOrder.objects.filter(
        vendor_id=vendor_id, order__order_scope=OrderScope.MARKETPLACE
    ).select_related("order").annotate(
        recipient=Subquery(recipient.values("full_name")[:1]),
        line_count=Subquery(lines.annotate(n=Count("pk")).values("n")),
        units=Subquery(lines.annotate(n=Sum("quantity")).values("n")),
        blocked=Exists(mo.blocking_payments().filter(order_id=OuterRef("order_id"))),
        vendor_state=F("vendor__status"),
        allocated=Subquery(allocated.annotate(n=Sum("quantity")).values("n")),
        captured=Exists(mo.Payment.objects.filter(
            order_id=OuterRef("order_id"), status=mo.LedgerPaymentStatus.CAPTURED,
            captured_amount=OuterRef("order__grand_total"), currency=OuterRef("order__currency"),
            reconciliation_required=False,
        )),
    )


# Seller Items
def _seller_items(sub):
    primary = ProductImage.objects.filter(product_id=OuterRef("product_id"), is_primary=True)
    rows = OrderItem.objects.filter(suborder=sub, order_id=sub.order_id).annotate(
        variant_image=Subquery(primary.filter(variant_id=OuterRef("variant_id")).values("image")[:1]),
        catalog_image=Subquery(primary.filter(variant__isnull=True).values("image")[:1]),
    ).order_by("id")
    for item in rows:
        path = item.variant_image or item.catalog_image
        yield {**_serialize_item(item), "product_image": item.product_image or (default_storage.url(path) if path else None)}


# Serialize Vendor Suborder Summary
def _serialize_vendor_suborder_summary(sub: VendorSubOrder, *, include_admin_ids: bool = False) -> dict:
    data = {
        "id": sub.pk,
        "suborder_number": sub.suborder_number,
        "order_number": sub.order.order_number,
        "warehouse_id": sub.warehouse_id,
        "status": sub.status,
        "currency": sub.currency,
        "grand_total": sub.grand_total,
        "shipping_method_code": sub.shipping_method_code,
        "shipping_method_name": sub.shipping_method_name,
        "estimated_min_days": sub.estimated_min_days,
        "estimated_max_days": sub.estimated_max_days,
        "created_at": sub.created_at,
    }
    if include_admin_ids:
        data["vendor_id"] = sub.vendor_id
        data["order_id"] = sub.order_id
    data.update(
        order_date=sub.order.created_at, payment_method=sub.order.payment_method,
        payment_status=sub.order.payment_status,
    )
    for field in ("subtotal", "discount_total", "coupon_discount_total", "tax_total",
                  "shipping_charge", "shipping_discount", "shipping_tax", "cod_fee", "cod_tax"):
        data[field] = getattr(sub, field)
    if not include_admin_ids:
        from shipping.fulfillment_services import _FULFILLABLE_ORDER_STATUSES

        cancellable = (
            sub.status == OrderStatus.PENDING and sub.vendor_state == VendorStatus.ACTIVE
            and sub.order.payment_status in mo._UNPAID_PAYMENT_STATUSES and not sub.blocked
        )
        actions = ["cancel"] if cancellable else []
        if (sub.vendor_state == VendorStatus.ACTIVE and sub.status in _FULFILLABLE_ORDER_STATUSES
                and sub.order.status in _FULFILLABLE_ORDER_STATUSES and sub.captured
                and sub.order.payment_method == "ONLINE" and sub.order.payment_status == PaymentStatus.PAID
                and (sub.units or 0) > (sub.allocated or 0)
                and marketplace_shipments_disabled_response() is None):
            actions.append("create_shipment")
        data.update(customer_display_name=sub.recipient, item_count=sub.line_count or 0,
                    total_quantity=sub.units or 0, allowed_actions=actions)
    return data


# Serialize Vendor Suborder Detail
def _serialize_vendor_suborder_detail(sub: VendorSubOrder, *, include_admin_ids: bool = False) -> dict:
    if not include_admin_ids:
        sub = _seller_rows(sub.vendor_id).get(pk=sub.pk)
    ship_addr = OrderAddress.objects.filter(
        order_id=sub.order_id, address_type=OrderAddress.AddressType.SHIPPING,
    ).first()
    items = ([_serialize_item(i) for i in OrderItem.objects.filter(suborder=sub).order_by("id")]
             if include_admin_ids else list(_seller_items(sub)))
    data = {
        **_serialize_vendor_suborder_summary(sub, include_admin_ids=include_admin_ids),
        "carrier_name": sub.carrier_name,
        "cancellation_reason": sub.cancellation_reason if include_admin_ids else "",
        "confirmed_at": sub.confirmed_at,
        "shipped_at": sub.shipped_at,
        "delivered_at": sub.delivered_at,
        "cancelled_at": sub.cancelled_at,
        "mrp_total": sub.mrp_total,
        "shipping_address": ship_addr,
        "fulfillment": _fulfillment_summary(sub),
        "items": items,
    }
    return data


# Marketplace Order Base Endpoint
class _MarketplaceOrderBaseView(APIView):
    authentication_classes = [AccountJWTAuthentication]
    parser_classes = [JSONParser]
    allowed_query_params: frozenset[str] = frozenset()

    def get_throttles(self):
        return [*super().get_throttles(), ScopedRateThrottle()]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        extra = set(request.query_params.keys()) - self.allowed_query_params
        if extra:
            raise exceptions.ValidationError("Unexpected query parameters.")

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def handle_exception(self, exc):
        if isinstance(exc, mo.MarketplaceOrderError):
            http_status, detail = _ERR_MAP.get(exc.code, (status.HTTP_400_BAD_REQUEST, "Order request failed."))
            return _fail(http_status, exc.code, detail)
        if isinstance(exc, DatabaseError):
            return _fail(status.HTTP_503_SERVICE_UNAVAILABLE, "orders_unavailable", "Orders temporarily unavailable.")
        response = super().handle_exception(exc)
        code, detail = {
            400: ("invalid_request", "Check the request fields."),
            401: ("unauthorized", "Sign in with a valid token."),
            403: ("forbidden", "Access denied."),
            404: ("not_found", "Resource not found."),
            405: ("method_not_allowed", "HTTP method not allowed."),
            415: ("unsupported_media_type", "Send a JSON object."),
            429: ("throttled", "Too many requests."),
        }.get(response.status_code, ("request_failed", "Request unavailable."))
        response.data = {"error_code": code, "detail": detail}
        return response


# ---------------------------------------------------------------------------
# 1. Customer Marketplace Order APIs (/api/v1/orders/marketplace/...)
# ---------------------------------------------------------------------------


# Customer Mkt Order Endpoint
class _CustomerMktOrderView(_MarketplaceOrderBaseView):
    permission_classes = [IsAuthenticated, IsActiveCustomer]


# Customer Marketplace Order List Create Endpoint
class CustomerMarketplaceOrderListCreateView(_CustomerMktOrderView):
    http_method_names = ["get", "post", "head", "options"]
    allowed_query_params = frozenset({"page", "page_size", "status", "payment_status", "order_number", "date_from", "date_to"})

    def get_throttles(self):
        self.throttle_scope = "mkt_orders_convert" if self.request.method == "POST" else "mkt_orders_read"
        return super().get_throttles()

    @extend_schema(
        operation_id="marketplace_orders_list",
        tags=["Marketplace Orders (Customer)"],
        summary="List authenticated customer's marketplace orders",
        responses={200: CustomerMarketplaceOrderListSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        page, page_size = _parse_pagination(request.query_params)
        qs = Order.objects.filter(customer=request.user, order_scope=OrderScope.MARKETPLACE).order_by("-placed_at", "-id")
        if raw_st := request.query_params.get("status"):
            if raw_st not in OrderStatus.values:
                return _fail(400, "invalid_status", "Invalid status filter.")
            qs = qs.filter(status=raw_st)
        if raw_ps := request.query_params.get("payment_status"):
            if raw_ps not in PaymentStatus.values:
                return _fail(400, "invalid_status", "Invalid payment_status filter.")
            qs = qs.filter(payment_status=raw_ps)
        if raw_num := request.query_params.get("order_number"):
            qs = qs.filter(order_number__icontains=raw_num.strip())
        if d_from := _parse_date(request.query_params.get("date_from"), "date_from"):
            qs = qs.filter(placed_at__date__gte=d_from)
        if d_to := _parse_date(request.query_params.get("date_to"), "date_to"):
            qs = qs.filter(placed_at__date__lte=d_to)
        total = qs.count()
        rows = list(qs[(page - 1) * page_size : page * page_size])
        now = timezone.now()
        payload = {
            "count": total,
            "page": page,
            "page_size": page_size,
            "results": [_serialize_customer_order_summary(o, now=now) for o in rows],
        }
        return Response(CustomerMarketplaceOrderListSerializer(payload).data)

    @extend_schema(
        operation_id="marketplace_orders_convert",
        tags=["Marketplace Orders (Customer)"],
        summary="Atomically convert a RESERVED checkout session into a marketplace order",
        description="Preserves existing StockReservations, original payment deadline, and immutable snapshots. Does not initialize Payment records.",
        parameters=[_IDEM_HEADER],
        request=ConvertCheckoutInputSerializer,
        responses={200: CustomerMarketplaceOrderDetailSerializer, 201: CustomerMarketplaceOrderDetailSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        ser = ConvertCheckoutInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        header_idem = request.headers.get("Idempotency-Key")
        if header_idem is not None and header_idem.strip() != d["idempotency_key"]:
            return _fail(400, "invalid_idempotency_key", "Idempotency-Key header does not match body idempotency_key.")
        order, created = mo.convert_checkout_to_order(
            user=request.user,
            checkout_session_id=d["checkout_session_id"],
            idempotency_key=d["idempotency_key"],
            customer_note=d.get("customer_note", ""),
        )
        now = timezone.now()
        data = _serialize_customer_order_detail(order, now=now)
        return Response(
            CustomerMarketplaceOrderDetailSerializer(data).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


# Customer Marketplace Order Detail Endpoint
class CustomerMarketplaceOrderDetailView(_CustomerMktOrderView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_orders_read"

    @extend_schema(
        operation_id="marketplace_orders_retrieve",
        tags=["Marketplace Orders (Customer)"],
        summary="Retrieve customer-owned marketplace order details",
        parameters=[_ORDER_ID],
        responses={200: CustomerMarketplaceOrderDetailSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, order_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        order = mo.get_marketplace_order(user=request.user, order_id=order_id)
        return Response(CustomerMarketplaceOrderDetailSerializer(_serialize_customer_order_detail(order, now=timezone.now())).data)


# Customer Marketplace Order Sub Orders Endpoint
class CustomerMarketplaceOrderSubOrdersView(_CustomerMktOrderView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_orders_read"

    @extend_schema(
        operation_id="marketplace_orders_suborders_list",
        tags=["Marketplace Orders (Customer)"],
        summary="List customer-safe suborders for a marketplace order",
        parameters=[_ORDER_ID],
        responses={200: CustomerMarketplaceSubOrderSerializer(many=True), **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, order_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        order = mo.get_marketplace_order(user=request.user, order_id=order_id)
        subs = list(VendorSubOrder.objects.filter(order=order).select_related("vendor").order_by("created_at", "id"))
        by_sub: dict[UUID, list[OrderItem]] = {}
        for item in OrderItem.objects.filter(order=order).order_by("suborder_id", "id"):
            by_sub.setdefault(item.suborder_id, []).append(item)
        data = [_serialize_customer_suborder(s, by_sub.get(s.pk, [])) for s in subs]
        return Response(CustomerMarketplaceSubOrderSerializer(data, many=True).data)


# Customer Marketplace Order History Endpoint
class CustomerMarketplaceOrderHistoryView(_CustomerMktOrderView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_orders_read"

    @extend_schema(
        operation_id="marketplace_orders_history",
        tags=["Marketplace Orders (Customer)"],
        summary="Retrieve customer-safe status history for a marketplace order",
        parameters=[_ORDER_ID],
        responses={200: MarketplaceStatusHistorySerializer(many=True), **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, order_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        order = mo.get_marketplace_order(user=request.user, order_id=order_id)
        events = list(OrderStatusHistory.objects.filter(order=order).order_by("created_at", "id"))
        return Response(MarketplaceStatusHistorySerializer(events, many=True).data)


# Customer Marketplace Order Cancel Endpoint
class CustomerMarketplaceOrderCancelView(_CustomerMktOrderView):
    http_method_names = ["post", "options"]
    throttle_scope = "mkt_orders_write"

    @extend_schema(
        operation_id="marketplace_orders_cancel",
        tags=["Marketplace Orders (Customer)"],
        summary="Idempotently cancel an eligible unpaid marketplace order",
        parameters=[_ORDER_ID],
        request=MarketplaceCancelInputSerializer,
        responses={200: CustomerMarketplaceOrderDetailSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request, order_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        ser = MarketplaceCancelInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        order, _ = mo.cancel_unpaid_marketplace_order(
            order_id=order_id, actor=request.user, reason=ser.validated_data["reason"],
        )
        return Response(CustomerMarketplaceOrderDetailSerializer(_serialize_customer_order_detail(order, now=timezone.now())).data)


# ---------------------------------------------------------------------------
# 2. Vendor Order APIs (/api/v1/vendor/orders/...)
# ---------------------------------------------------------------------------


_SELLER_ACCESS = (
    "Bearer JWT, active OWNER membership. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS}_ENABLED. "
    "Writes require ACTIVE vendor and only allow eligible unpaid PENDING cancellation."
)


# Vendor Order Endpoint
class _VendorOrderView(_MarketplaceOrderBaseView):
    permission_classes = [IsAuthenticated, IsActiveVendorOrderOwner]


# Vendor Sub Order List Endpoint
class VendorSubOrderListView(_VendorOrderView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_orders_read"
    allowed_query_params = frozenset(SellerOrderFilters().fields)

    @extend_schema(
        operation_id="vendor_orders_list",
        tags=["Marketplace Orders (Vendor)"],
        description=_SELLER_ACCESS,
        parameters=[SellerOrderFilters],
        examples=[OpenApiExample("Empty page", response_only=True, value={
            "count": 0, "page": 1, "page_size": 20, "results": [],
        })],
        summary="List vendor-owned suborders (active OWNER only)",
        responses={200: VendorSubOrderListSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        _, membership = mo._require_vendor_owner(request.user)
        qs = _seller_rows(membership.vendor_id)
        if any(len(values) != 1 for _, values in request.query_params.lists()):
            return _fail(400, "invalid_input", "Invalid request payload.")
        filters = SellerOrderFilters(data=request.query_params.dict())
        filters.is_valid(raise_exception=True)
        params = filters.validated_data
        for key, lookup in {
            "status": "status", "payment_status": "order__payment_status",
            "warehouse_id": "warehouse_id", "order_number": "order__order_number__icontains",
            "suborder_number": "suborder_number__icontains",
            "date_from": "created_at__date__gte", "date_to": "created_at__date__lte",
        }.items():
            if key in params:
                qs = qs.filter(**{lookup: params[key]})
        if term := params.get("search"):
            qs = qs.filter(Q(order__order_number__icontains=term)
                           | Q(suborder_number__icontains=term) | Q(recipient__icontains=term))
        qs = qs.order_by(params["ordering"], "-id")
        page, page_size = params["page"], params["page_size"]
        total = qs.count()
        rows = list(qs[(page - 1) * page_size : page * page_size])
        payload = {
            "count": total, "page": page, "page_size": page_size,
            "results": [_serialize_vendor_suborder_summary(s) for s in rows],
        }
        return Response(VendorSubOrderListSerializer(payload).data)


# Vendor Sub Order Detail Endpoint
class VendorSubOrderDetailView(_VendorOrderView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_orders_read"

    @extend_schema(
        operation_id="vendor_orders_retrieve",
        tags=["Marketplace Orders (Vendor)"],
        description=_SELLER_ACCESS,
        summary="Retrieve vendor-owned suborder detail (masked 404 cross-vendor)",
        parameters=[_SUBORDER_ID],
        responses={200: VendorSubOrderDetailSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, suborder_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        sub = mo.get_vendor_suborder(actor=request.user, suborder_id=suborder_id)
        return Response(VendorSubOrderDetailSerializer(_serialize_vendor_suborder_detail(sub)).data)


# Vendor Sub Order Items Endpoint
class VendorSubOrderItemsView(_VendorOrderView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_orders_read"

    @extend_schema(
        operation_id="vendor_orders_items_list",
        tags=["Marketplace Orders (Vendor)"],
        description=_SELLER_ACCESS,
        summary="List vendor-owned items inside a suborder",
        parameters=[_SUBORDER_ID],
        responses={200: SellerOrderItemSerializer(many=True), **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, suborder_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        sub = mo.get_vendor_suborder(actor=request.user, suborder_id=suborder_id)
        items = list(_seller_items(sub))
        return Response(SellerOrderItemSerializer(items, many=True).data)


# Vendor Sub Order History Endpoint
class VendorSubOrderHistoryView(_VendorOrderView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_orders_read"

    @extend_schema(
        operation_id="vendor_orders_history",
        tags=["Marketplace Orders (Vendor)"],
        description=_SELLER_ACCESS,
        summary="List append-only status history for a vendor-owned suborder",
        parameters=[_SUBORDER_ID],
        responses={200: MarketplaceStatusHistorySerializer(many=True), **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, suborder_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        sub = mo.get_vendor_suborder(actor=request.user, suborder_id=suborder_id)
        events = list(VendorSubOrderStatusHistory.objects.filter(suborder=sub).order_by("created_at", "id"))
        for event in events:
            event.reason = ""
        return Response(MarketplaceStatusHistorySerializer(events, many=True).data)


# Vendor Sub Order Transition Endpoint
class VendorSubOrderTransitionView(_VendorOrderView):
    http_method_names = ["post", "options"]
    throttle_scope = "mkt_orders_write"

    @extend_schema(
        operation_id="vendor_orders_transition",
        examples=[OpenApiExample("Cancellation", value={"reason": "Out of stock", "target_status": "CANCELLED"}, request_only=True)],
        tags=["Marketplace Orders (Vendor)"],
        description=_SELLER_ACCESS,
        summary="Cancel a pending suborder (direct fulfillment transitions denied)",
        parameters=[_SUBORDER_ID],
        request=MarketplaceSubOrderTransitionInputSerializer,
        responses={200: VendorSubOrderDetailSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request, suborder_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        ser = MarketplaceSubOrderTransitionInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        sub, _ = mo.transition_vendor_suborder(
            suborder_id=suborder_id,
            target_status=ser.validated_data["target_status"],
            actor=request.user,
            reason=ser.validated_data.get("reason", ""),
        )
        return Response(VendorSubOrderDetailSerializer(_serialize_vendor_suborder_detail(sub)).data)


# Vendor Sub Order Cancel Endpoint
class VendorSubOrderCancelView(_VendorOrderView):
    http_method_names = ["post", "options"]
    throttle_scope = "mkt_orders_write"

    @extend_schema(
        operation_id="vendor_orders_cancel",
        examples=[OpenApiExample("Cancellation", value={"reason": "Out of stock"}, request_only=True)],
        tags=["Marketplace Orders (Vendor)"],
        description=_SELLER_ACCESS,
        summary="Cancel an eligible unpaid vendor-owned suborder",
        parameters=[_SUBORDER_ID],
        request=MarketplaceCancelInputSerializer,
        responses={200: VendorSubOrderDetailSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request, suborder_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        ser = MarketplaceCancelInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        sub, _ = mo.transition_vendor_suborder(
            suborder_id=suborder_id,
            target_status=OrderStatus.CANCELLED,
            actor=request.user,
            reason=ser.validated_data["reason"],
        )
        return Response(VendorSubOrderDetailSerializer(_serialize_vendor_suborder_detail(sub)).data)


# ---------------------------------------------------------------------------
# 3. Administrative Marketplace Order APIs (/api/v1/admin/orders/marketplace/...)
# ---------------------------------------------------------------------------


# Admin Mkt Order Endpoint
class _AdminMktOrderView(_MarketplaceOrderBaseView):
    permission_classes = [IsAuthenticated, HasMarketplaceOrderAdminPermission]
    throttle_scope = "mkt_orders_admin"


# Admin Marketplace Order List Endpoint
class AdminMarketplaceOrderListView(_AdminMktOrderView):
    http_method_names = ["get", "head", "options"]
    required_permission = mo.PERM_MARKETPLACE_VIEW
    allowed_query_params = frozenset({"page", "page_size", "status", "payment_status", "order_number", "date_from", "date_to"})

    @extend_schema(
        operation_id="admin_marketplace_orders_list",
        tags=["Marketplace Orders (Admin)"],
        summary="List marketplace parent orders (requires orders.marketplace.view)",
        responses={200: AdminMarketplaceOrderListSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        page, page_size = _parse_pagination(request.query_params)
        qs = Order.objects.filter(order_scope=OrderScope.MARKETPLACE).order_by("-placed_at", "-id")
        if raw_st := request.query_params.get("status"):
            if raw_st not in OrderStatus.values:
                return _fail(400, "invalid_status", "Invalid status filter.")
            qs = qs.filter(status=raw_st)
        if raw_ps := request.query_params.get("payment_status"):
            if raw_ps not in PaymentStatus.values:
                return _fail(400, "invalid_status", "Invalid payment_status filter.")
            qs = qs.filter(payment_status=raw_ps)
        if raw_num := request.query_params.get("order_number"):
            qs = qs.filter(order_number__icontains=raw_num.strip())
        if d_from := _parse_date(request.query_params.get("date_from"), "date_from"):
            qs = qs.filter(placed_at__date__gte=d_from)
        if d_to := _parse_date(request.query_params.get("date_to"), "date_to"):
            qs = qs.filter(placed_at__date__lte=d_to)
        total = qs.count()
        rows = list(qs[(page - 1) * page_size : page * page_size])
        now = timezone.now()
        payload = {
            "count": total, "page": page, "page_size": page_size,
            "results": [_serialize_customer_order_summary(o, now=now, include_customer_id=True) for o in rows],
        }
        return Response(AdminMarketplaceOrderListSerializer(payload).data)


# Admin Marketplace Order Detail Endpoint
class AdminMarketplaceOrderDetailView(_AdminMktOrderView):
    http_method_names = ["get", "head", "options"]
    required_permission = mo.PERM_MARKETPLACE_VIEW

    @extend_schema(
        operation_id="admin_marketplace_orders_retrieve",
        tags=["Marketplace Orders (Admin)"],
        summary="Retrieve marketplace parent order details (requires orders.marketplace.view)",
        parameters=[_ORDER_ID],
        responses={200: AdminMarketplaceOrderDetailSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, order_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        order = mo.get_marketplace_order(user=request.user, order_id=order_id, admin_mode=True)
        return Response(AdminMarketplaceOrderDetailSerializer(
            _serialize_customer_order_detail(order, now=timezone.now(), include_customer_id=True)
        ).data)


# Admin Marketplace Order Cancel Endpoint
class AdminMarketplaceOrderCancelView(_AdminMktOrderView):
    http_method_names = ["post", "options"]
    required_permission = mo.PERM_MARKETPLACE_CANCEL

    @extend_schema(
        operation_id="admin_marketplace_orders_cancel",
        tags=["Marketplace Orders (Admin)"],
        summary="Cancel an eligible unpaid marketplace parent order (requires orders.marketplace.cancel)",
        parameters=[_ORDER_ID],
        request=MarketplaceCancelInputSerializer,
        responses={200: AdminMarketplaceOrderDetailSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request, order_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        ser = MarketplaceCancelInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        order, _ = mo.cancel_unpaid_marketplace_order(
            order_id=order_id, actor=request.user, reason=ser.validated_data["reason"], admin_mode=True,
        )
        return Response(AdminMarketplaceOrderDetailSerializer(
            _serialize_customer_order_detail(order, now=timezone.now(), include_customer_id=True)
        ).data)


# Admin Sub Order List Endpoint
class AdminSubOrderListView(_AdminMktOrderView):
    http_method_names = ["get", "head", "options"]
    required_permission = mo.PERM_SUBORDER_VIEW
    allowed_query_params = frozenset({"page", "page_size", "vendor_id", "warehouse_id", "status", "suborder_number", "date_from", "date_to"})

    @extend_schema(
        operation_id="admin_marketplace_suborders_list",
        tags=["Marketplace Orders (Admin)"],
        summary="List marketplace vendor suborders (requires orders.suborder.view)",
        responses={200: AdminSubOrderListSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        page, page_size = _parse_pagination(request.query_params)
        qs = VendorSubOrder.objects.select_related("order").order_by("-created_at", "-id")
        if raw_v := request.query_params.get("vendor_id"):
            qs = qs.filter(vendor_id=mo._uuid(raw_v, "vendor_id"))
        if raw_w := request.query_params.get("warehouse_id"):
            qs = qs.filter(warehouse_id=mo._uuid(raw_w, "warehouse_id"))
        if raw_st := request.query_params.get("status"):
            if raw_st not in OrderStatus.values:
                return _fail(400, "invalid_status", "Invalid status filter.")
            qs = qs.filter(status=raw_st)
        if raw_num := request.query_params.get("suborder_number"):
            qs = qs.filter(suborder_number__icontains=raw_num.strip())
        if d_from := _parse_date(request.query_params.get("date_from"), "date_from"):
            qs = qs.filter(created_at__date__gte=d_from)
        if d_to := _parse_date(request.query_params.get("date_to"), "date_to"):
            qs = qs.filter(created_at__date__lte=d_to)
        total = qs.count()
        rows = list(qs[(page - 1) * page_size : page * page_size])
        payload = {
            "count": total, "page": page, "page_size": page_size,
            "results": [_serialize_vendor_suborder_summary(s, include_admin_ids=True) for s in rows],
        }
        return Response(AdminSubOrderListSerializer(payload).data)


# Admin Sub Order Detail Endpoint
class AdminSubOrderDetailView(_AdminMktOrderView):
    http_method_names = ["get", "head", "options"]
    required_permission = mo.PERM_SUBORDER_VIEW

    @extend_schema(
        operation_id="admin_marketplace_suborders_retrieve",
        tags=["Marketplace Orders (Admin)"],
        summary="Retrieve marketplace vendor suborder detail (requires orders.suborder.view)",
        parameters=[_SUBORDER_ID],
        responses={200: AdminSubOrderDetailSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, suborder_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        sub = mo.get_vendor_suborder(actor=request.user, suborder_id=suborder_id, admin_mode=True)
        return Response(AdminSubOrderDetailSerializer(_serialize_vendor_suborder_detail(sub, include_admin_ids=True)).data)


# Admin Sub Order History Endpoint
class AdminSubOrderHistoryView(_AdminMktOrderView):
    http_method_names = ["get", "head", "options"]
    required_permission = mo.PERM_SUBORDER_VIEW

    @extend_schema(
        operation_id="admin_marketplace_suborders_history",
        tags=["Marketplace Orders (Admin)"],
        summary="Retrieve suborder status history (requires orders.suborder.view)",
        parameters=[_SUBORDER_ID],
        responses={200: MarketplaceStatusHistorySerializer(many=True), **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, suborder_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        sub = mo.get_vendor_suborder(actor=request.user, suborder_id=suborder_id, admin_mode=True)
        events = list(VendorSubOrderStatusHistory.objects.filter(suborder=sub).order_by("created_at", "id"))
        return Response(MarketplaceStatusHistorySerializer(events, many=True).data)


# Admin Sub Order Transition Endpoint
class AdminSubOrderTransitionView(_AdminMktOrderView):
    http_method_names = ["post", "options"]
    required_permission = mo.PERM_SUBORDER_MANAGE

    @extend_schema(
        operation_id="admin_marketplace_suborders_transition",
        tags=["Marketplace Orders (Admin)"],
        summary="Controlled admin suborder transition (requires orders.suborder.manage; fulfillment fails closed)",
        parameters=[_SUBORDER_ID],
        request=MarketplaceSubOrderTransitionInputSerializer,
        responses={200: AdminSubOrderDetailSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request, suborder_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        ser = MarketplaceSubOrderTransitionInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        sub, _ = mo.transition_vendor_suborder(
            suborder_id=suborder_id,
            target_status=ser.validated_data["target_status"],
            actor=request.user,
            reason=ser.validated_data.get("reason", ""),
            admin_mode=True,
        )
        return Response(AdminSubOrderDetailSerializer(_serialize_vendor_suborder_detail(sub, include_admin_ids=True)).data)


# Admin Sub Order Cancel Endpoint
class AdminSubOrderCancelView(_AdminMktOrderView):
    http_method_names = ["post", "options"]
    required_permission = mo.PERM_SUBORDER_CANCEL

    @extend_schema(
        operation_id="admin_marketplace_suborders_cancel",
        tags=["Marketplace Orders (Admin)"],
        summary="Cancel an eligible unpaid suborder (requires orders.suborder.cancel)",
        parameters=[_SUBORDER_ID],
        request=MarketplaceCancelInputSerializer,
        responses={200: AdminSubOrderDetailSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request, suborder_id: UUID):
        disabled = marketplace_orders_disabled_response()
        if disabled is not None:
            return disabled
        ser = MarketplaceCancelInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        sub, _ = mo.transition_vendor_suborder(
            suborder_id=suborder_id,
            target_status=OrderStatus.CANCELLED,
            actor=request.user,
            reason=ser.validated_data["reason"],
            admin_mode=True,
        )
        return Response(AdminSubOrderDetailSerializer(_serialize_vendor_suborder_detail(sub, include_admin_ids=True)).data)
