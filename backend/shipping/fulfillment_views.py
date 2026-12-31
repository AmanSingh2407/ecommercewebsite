"""Thin DRF views for Marketplace Shipment & Fulfillment REST APIs (MV-1F.13C).

Three strictly separated surfaces:
1. Customer: ``/api/v1/shipping/marketplace/shipments/`` (read-only, feature-gated)
2. Vendor:   ``/api/v1/vendor/shipments/`` (active OWNER only, feature-gated)
3. Admin:    ``/api/v1/admin/shipments/`` (gate-independent, explicit RBAC perms)

No ModelViewSet CRUD, no public carrier webhook endpoint, no forged delivery
confirmation, and no inventory or payment mutations.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from django.db import DatabaseError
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
from orders.models import OrderScope
from shipping import fulfillment_services as fs
from shipping.fulfillment_permissions import (
    HasMarketplaceShipmentAdminPermission,
    IsActiveVendorShipmentOwner,
    marketplace_shipments_disabled_response,
)
from shipping.fulfillment_serializers import (
    AdminShipmentActionResponseSerializer,
    AdminShipmentDetailSerializer,
    AdminShipmentListSerializer,
    AdminTrackingEventSerializer,
    AssignTrackingInputSerializer,
    CreateShipmentInputSerializer,
    CustomerShipmentDetailSerializer,
    CustomerShipmentListSerializer,
    CustomerTrackingEventSerializer,
    ShipmentCancelInputSerializer,
    ShipmentErrorSerializer,
    ShipmentReadyInputSerializer,
    ShipmentTransitionInputSerializer,
    VendorShipmentActionResponseSerializer,
    VendorShipmentDetailSerializer,
    VendorShipmentListSerializer,
    VendorTrackingEventSerializer,
)
from shipping.models import Shipment, ShipmentEvent, ShipmentEventSource, ShipmentStatus

_ERR_MAP = {
    "invalid_pickup_warehouse": (409, "The original pickup warehouse is unavailable or incomplete."),
    "missing_shipping_address": (409, "A complete shipping snapshot is required."),
    "tracking_required": (409, "Assign tracking before dispatch."),
    "courier_disabled": (404, "Courier tracking is disabled."),
    "courier_conflict": (409, "Courier evidence conflicts with this shipment."),
    "stale_notice": (409, "A newer shipment event is already recorded."),
    "authentication_required": (status.HTTP_401_UNAUTHORIZED, "Authentication required."),
    "inactive_customer": (status.HTTP_403_FORBIDDEN, "Active customer account required."),
    "access_denied": (status.HTTP_403_FORBIDDEN, "Access denied."),
    "owner_required": (status.HTTP_403_FORBIDDEN, "Active vendor owner membership required."),
    "vendor_not_active": (status.HTTP_403_FORBIDDEN, "Suspended or inactive vendor cannot perform shipment mutations."),
    "not_found": (status.HTTP_404_NOT_FOUND, "Shipment not found."),
    "invalid_identifier": (status.HTTP_400_BAD_REQUEST, "Invalid identifier."),
    "invalid_idempotency_key": (status.HTTP_400_BAD_REQUEST, "Valid idempotency_key is required."),
    "empty_items": (status.HTTP_400_BAD_REQUEST, "At least one shipment item is required."),
    "invalid_items": (status.HTTP_400_BAD_REQUEST, "Invalid shipment items payload."),
    "invalid_quantity": (status.HTTP_400_BAD_REQUEST, "Quantity must be a positive integer."),
    "duplicate_item": (status.HTTP_400_BAD_REQUEST, "Duplicate order_item_id in shipment request."),
    "invalid_tracking": (status.HTTP_400_BAD_REQUEST, "Invalid carrier code or AWB number."),
    "invalid_status": (status.HTTP_400_BAD_REQUEST, "Invalid shipment status."),
    "invalid_event_source": (status.HTTP_400_BAD_REQUEST, "Invalid event source."),
    "invalid_event_id": (status.HTTP_400_BAD_REQUEST, "Invalid provider event identifier."),
    "invalid_metadata": (status.HTTP_400_BAD_REQUEST, "Invalid tracking event metadata."),
    "invalid_pagination": (status.HTTP_400_BAD_REQUEST, "Invalid pagination parameters."),
    "reason_required": (status.HTTP_400_BAD_REQUEST, "Cancellation reason is required."),
    "invalid_order_item": (status.HTTP_400_BAD_REQUEST, "Order item does not belong to suborder."),
    "legacy_order": (status.HTTP_400_BAD_REQUEST, "Legacy orders cannot use marketplace shipments."),
    "idempotency_conflict": (status.HTTP_409_CONFLICT, "Idempotency key conflicts with existing shipment."),
    "shipment_conflict": (status.HTTP_409_CONFLICT, "Shipment creation conflict."),
    "duplicate_tracking_number": (status.HTTP_409_CONFLICT, "AWB number is already assigned under this carrier."),
    "over_shipment": (status.HTTP_409_CONFLICT, "Shipment quantity exceeds remaining unallocated quantity."),
    "order_not_fulfillable": (status.HTTP_409_CONFLICT, "Order and suborder must be confirmed before fulfillment."),
    "cod_not_authorized": (status.HTTP_409_CONFLICT, "COD authorization policy is not yet approved for fulfillment."),
    "payment_required": (status.HTTP_409_CONFLICT, "Verified online payment is required before fulfillment."),
    "payment_reconciliation_required": (status.HTTP_409_CONFLICT, "Payment requires reconciliation before fulfillment."),
    "missing_reservation": (status.HTTP_409_CONFLICT, "Order item is missing stock reservation lineage."),
    "reservation_not_consumed": (status.HTTP_409_CONFLICT, "Consumed stock reservation is required."),
    "tracking_locked": (status.HTTP_409_CONFLICT, "Tracking identity cannot be modified after dispatch."),
    "terminal_state": (status.HTTP_409_CONFLICT, "Shipment is in a terminal state."),
    "invalid_transition": (status.HTTP_409_CONFLICT, "Invalid shipment lifecycle transition."),
    "delivery_evidence_required": (
        status.HTTP_409_CONFLICT,
        "Customer delivery confirmation requires a trusted carrier-verified evidence source.",
    ),
    "untrusted_evidence": (status.HTTP_403_FORBIDDEN, "Untrusted verification evidence rejected."),
}

_OPENAPI_ERRORS = {
    code: OpenApiResponse(ShipmentErrorSerializer, description=desc)
    for code, desc in {
        400: "Invalid input, identifier, filter, or forbidden client-supplied field.",
        401: "Authentication required.",
        403: "Insufficient role/permission or suspended vendor.",
        404: "Feature disabled or shipment not found.",
        409: "Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.",
        429: "Rate limit exceeded.",
        503: "Shipment service temporarily unavailable.",
    }.items()
}

_SHIPMENT_ID = OpenApiParameter("shipment_id", OpenApiTypes.UUID, OpenApiParameter.PATH, required=True)
_LIST_PARAMS = [
    OpenApiParameter("status", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=ShipmentStatus.values),
    OpenApiParameter("shipment_number", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("order_number", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("suborder_id", OpenApiTypes.UUID, OpenApiParameter.QUERY),
    OpenApiParameter("order_id", OpenApiTypes.UUID, OpenApiParameter.QUERY),
    OpenApiParameter("carrier_code", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("awb_number", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("created_from", OpenApiTypes.DATE, OpenApiParameter.QUERY),
    OpenApiParameter("created_to", OpenApiTypes.DATE, OpenApiParameter.QUERY),
    OpenApiParameter("page", OpenApiTypes.INT, OpenApiParameter.QUERY),
    OpenApiParameter("page_size", OpenApiTypes.INT, OpenApiParameter.QUERY),
]
_ADMIN_LIST_PARAMS = _LIST_PARAMS + [
    OpenApiParameter("vendor_id", OpenApiTypes.UUID, OpenApiParameter.QUERY),
    OpenApiParameter("warehouse_id", OpenApiTypes.UUID, OpenApiParameter.QUERY),
]


def _fail(http_status: int, code: str, detail: str) -> Response:
    return Response({"error_code": code, "detail": detail}, status=http_status)


# Parse UUID
def _parse_uuid(raw: str | None) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(str(raw).strip())
    except ValueError as exc:
        raise fs.ShipmentError("Invalid identifier.", code="invalid_identifier") from exc


# Parse Date
def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw).strip())
    except ValueError as exc:
        raise fs.ShipmentError("Invalid date filter.", code="invalid_identifier") from exc


# Parse Pagination
def _parse_pagination(params) -> tuple[int, int]:
    try:
        page = int(params.get("page", "1"))
        page_size = int(params.get("page_size", "20"))
    except (TypeError, ValueError) as exc:
        raise fs.ShipmentError("Invalid pagination parameters.", code="invalid_pagination") from exc
    if page < 1 or not (1 <= page_size <= 50):
        raise fs.ShipmentError("Invalid pagination parameters.", code="invalid_pagination")
    return page, page_size


# Apply Filters
def _apply_filters(qs, params, *, allow_admin_ids: bool = False):
    allowed = {
        "status",
        "shipment_number",
        "order_number",
        "suborder_id",
        "order_id",
        "carrier_code",
        "awb_number",
        "created_from",
        "created_to",
        "page",
        "page_size",
    }
    if allow_admin_ids:
        allowed |= {"vendor_id", "warehouse_id"}
    unexpected = set(params.keys()) - allowed
    if unexpected:
        raise fs.ShipmentError("Unsupported query parameter.", code="invalid_identifier")

    st = params.get("status")
    if st:
        if st not in ShipmentStatus.values:
            raise fs.ShipmentError("Invalid status filter.", code="invalid_status")
        qs = qs.filter(status=st)
    if params.get("shipment_number"):
        qs = qs.filter(shipment_number=params["shipment_number"].strip().upper())
    if params.get("order_number"):
        qs = qs.filter(suborder__order__order_number=params["order_number"].strip().upper())
    sub_id = _parse_uuid(params.get("suborder_id"))
    if sub_id:
        qs = qs.filter(suborder_id=sub_id)
    ord_id = _parse_uuid(params.get("order_id"))
    if ord_id:
        qs = qs.filter(suborder__order_id=ord_id)
    if params.get("carrier_code"):
        qs = qs.filter(carrier_code=params["carrier_code"].strip().lower())
    if params.get("awb_number"):
        qs = qs.filter(awb_number=params["awb_number"].strip().upper())
    d_from = _parse_date(params.get("created_from"))
    if d_from:
        qs = qs.filter(created_at__date__gte=d_from)
    d_to = _parse_date(params.get("created_to"))
    if d_to:
        qs = qs.filter(created_at__date__lte=d_to)
    if allow_admin_ids:
        vid = _parse_uuid(params.get("vendor_id"))
        if vid:
            qs = qs.filter(suborder__vendor_id=vid)
        wid = _parse_uuid(params.get("warehouse_id"))
        if wid:
            qs = qs.filter(warehouse_id=wid)
    return qs


# Serialize Items
def _serialize_items(shp: Shipment) -> list[dict]:
    return [
        {
            "order_item_id": si.order_item_id,
            "product_name": si.order_item.product_name,
            "product_sku": si.order_item.product_sku,
            "variant_sku": si.order_item.variant_sku,
            "quantity": si.quantity,
        }
        for si in shp.items.all()
        if si.order_item.suborder_id == shp.suborder_id
    ]


# Serialize Customer Events
def _serialize_customer_events(events) -> list[dict]:
    return [
        {
            "previous_status": e.previous_status,
            "new_status": e.new_status,
            "carrier_verified": e.carrier_verified,
            "occurred_at": e.occurred_at,
            "location": e.location,
        }
        for e in events
    ]


# Serialize Vendor Events
def _serialize_vendor_events(events, *, include_admin: bool = False) -> list[dict]:
    rows = []
    for e in events:
        row = {
            "id": e.pk,
            "previous_status": e.previous_status,
            "new_status": e.new_status,
            "event_source": e.event_source,
            "carrier_verified": e.carrier_verified,
            "occurred_at": e.occurred_at,
            "recorded_at": e.recorded_at,
            "reason": e.reason if include_admin else "",
            "location": e.location,
            "metadata": e.metadata if include_admin else {},
        }
        if include_admin:
            row["provider_event_id"] = e.provider_event_id
            row["actor_id"] = e.actor_id
        rows.append(row)
    return rows


# Serialize Customer Summary
def _serialize_customer_summary(shp: Shipment) -> dict:
    sub = shp.suborder
    return {
        "id": shp.pk,
        "shipment_number": shp.shipment_number,
        "order_id": sub.order_id,
        "order_number": sub.order.order_number,
        "vendor_id": sub.vendor_id,
        "vendor_store_name": sub.vendor.store_name,
        "vendor_slug": sub.vendor.slug,
        "carrier_code": shp.carrier_code,
        "awb_number": shp.awb_number,
        "tracking_verified": shp.tracking_verified,
        "status": shp.status,
        "estimated_min_days": sub.estimated_min_days,
        "estimated_max_days": sub.estimated_max_days,
        "ready_at": shp.ready_at,
        "picked_up_at": shp.picked_up_at,
        "shipped_at": shp.shipped_at,
        "delivered_at": shp.delivered_at,
        "cancelled_at": shp.cancelled_at,
        "created_at": shp.created_at,
    }


# Serialize Vendor Summary
def _serialize_vendor_summary(shp: Shipment, *, include_admin: bool = False) -> dict:
    sub = shp.suborder
    data = {
        "id": shp.pk,
        "shipment_number": shp.shipment_number,
        "suborder_id": sub.pk,
        "suborder_number": sub.suborder_number,
        "order_number": sub.order.order_number,
        "warehouse_id": shp.warehouse_id,
        "carrier_code": shp.carrier_code,
        "awb_number": shp.awb_number,
        "tracking_verified": shp.tracking_verified,
        "tracking_source": shp.tracking_source,
        "status": shp.status,
        "ready_at": shp.ready_at,
        "picked_up_at": shp.picked_up_at,
        "shipped_at": shp.shipped_at,
        "delivered_at": shp.delivered_at,
        "rto_initiated_at": shp.rto_initiated_at,
        "rto_delivered_at": shp.rto_delivered_at,
        "cancelled_at": shp.cancelled_at,
        "cancellation_reason": shp.cancellation_reason if include_admin else "",
        "created_at": shp.created_at,
    }
    if include_admin:
        data["order_id"] = sub.order_id
        data["vendor_id"] = sub.vendor_id
    return data


# Extract Metrics
def _extract_metrics(raw: dict) -> dict:
    return {
        k: raw[k]
        for k in (
            "ordered_qty",
            "allocated_qty",
            "remaining_qty",
            "packed_qty",
            "shipped_qty",
            "delivered_qty",
            "rto_qty",
            "is_partially_allocated",
            "is_partially_packed",
            "is_partially_shipped",
            "is_partially_delivered",
            "has_rto",
        )
    }


def _detail_qs(qs):
    return qs.select_related("suborder__order", "suborder__vendor").prefetch_related("items__order_item", "events")


# Base Shipment Endpoint
class _BaseShipmentView(APIView):
    authentication_classes = [AccountJWTAuthentication]
    parser_classes = [JSONParser]
    throttle_classes = [ScopedRateThrottle]

    def finalize_response(self, request, response, *args, **kwargs):
        resp = super().finalize_response(request, response, *args, **kwargs)
        resp["Cache-Control"] = "private, no-store"
        return resp

    def _run(self, fn):
        try:
            return fn()
        except fs.ShipmentError as exc:
            http_status, detail = _ERR_MAP.get(exc.code, (status.HTTP_400_BAD_REQUEST, "Shipment request failed."))
            return _fail(http_status, exc.code, detail)
        except exceptions.ValidationError as exc:
            return Response({"error_code": "invalid_input", "detail": exc.detail}, status=status.HTTP_400_BAD_REQUEST)
        except DatabaseError:
            return _fail(status.HTTP_503_SERVICE_UNAVAILABLE, "service_unavailable", "Shipment service temporarily unavailable.")

    def _validate(self, serializer_cls, data):
        ser = serializer_cls(data=data)
        ser.is_valid(raise_exception=True)
        return ser.validated_data


# ---------------------------------------------------------------------------
# 1. Customer Shipment APIs (read-only, feature-gated)
# ---------------------------------------------------------------------------


# Customer Shipment Base
class _CustomerShipmentBase(_BaseShipmentView):
    permission_classes = [IsAuthenticated, IsActiveCustomer]
    throttle_scope = "mkt_shipments_read"

    def _gate(self):
        return marketplace_shipments_disabled_response()

    def _scoped_qs(self, user):
        return Shipment.objects.filter(
            suborder__order__customer_id=user.pk,
            suborder__order__order_scope=OrderScope.MARKETPLACE,
        )


# Customer Shipment List Endpoint
class CustomerShipmentListView(_CustomerShipmentBase):
    @extend_schema(
        operation_id="marketplace_customer_shipments_list",
        tags=["Marketplace Shipments (Customer)"],
        parameters=_LIST_PARAMS,
        responses={200: CustomerShipmentListSerializer, **_OPENAPI_ERRORS},
        description="Read-only list of shipments belonging to the authenticated customer's marketplace orders. Feature-gated (404 when disabled).",
    )
    # GET Handler
    def get(self, request):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            page, page_size = _parse_pagination(request.query_params)
            qs = _apply_filters(self._scoped_qs(request.user), request.query_params).select_related(
                "suborder__order", "suborder__vendor",
            ).order_by("-created_at", "-id")
            total = qs.count()
            offset = (page - 1) * page_size
            rows = [_serialize_customer_summary(s) for s in qs[offset : offset + page_size]]
            return Response({"count": total, "page": page, "page_size": page_size, "results": rows})

        return self._run(_op)


# Customer Shipment Detail Endpoint
class CustomerShipmentDetailView(_CustomerShipmentBase):
    @extend_schema(
        operation_id="marketplace_customer_shipments_retrieve",
        tags=["Marketplace Shipments (Customer)"],
        parameters=[_SHIPMENT_ID],
        responses={200: CustomerShipmentDetailSerializer, **_OPENAPI_ERRORS},
        description="Customer-safe shipment detail (excludes private warehouse addresses, inventory/reservation IDs, and internal notes). Masked 404 on cross-customer access.",
    )
    # GET Handler
    def get(self, request, shipment_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            shp = _detail_qs(self._scoped_qs(request.user)).filter(pk=shipment_id).first()
            if shp is None:
                raise fs.ShipmentError("Shipment not found.", code="not_found")
            payload = {
                **_serialize_customer_summary(shp),
                "items": _serialize_items(shp),
                "tracking_events": _serialize_customer_events(shp.events.all()),
            }
            return Response(payload)

        return self._run(_op)


# Customer Shipment Tracking Endpoint
class CustomerShipmentTrackingView(_CustomerShipmentBase):
    @extend_schema(
        operation_id="marketplace_customer_shipments_tracking",
        tags=["Marketplace Shipments (Customer)"],
        parameters=[_SHIPMENT_ID],
        responses={200: CustomerTrackingEventSerializer(many=True), **_OPENAPI_ERRORS},
        description="Customer-safe append-only tracking timeline. Clearly distinguishes manual unverified entries from future carrier-verified events via `carrier_verified`.",
    )
    # GET Handler
    def get(self, request, shipment_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            shp = self._scoped_qs(request.user).filter(pk=shipment_id).first()
            if shp is None:
                raise fs.ShipmentError("Shipment not found.", code="not_found")
            events = ShipmentEvent.objects.filter(shipment=shp).order_by("occurred_at", "recorded_at", "id")
            return Response(_serialize_customer_events(events))

        return self._run(_op)


# ---------------------------------------------------------------------------
# 2. Vendor Shipment APIs (active OWNER only, feature-gated)
# ---------------------------------------------------------------------------


_VENDOR_ACCESS = (
    "JWT OWNER, ACTIVE vendor for writes. Requires "
    "MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS,PAYMENTS,SHIPPING,FULFILLMENT}_ENABLED. "
)


# Vendor Shipment Base
class _VendorShipmentBase(_BaseShipmentView):
    permission_classes = [IsAuthenticated, IsActiveVendorShipmentOwner]

    def _gate(self):
        return marketplace_shipments_disabled_response()

    def _scoped_qs(self, user):
        from vendors.services import get_current_vendor_membership

        membership = get_current_vendor_membership(user=user)
        return Shipment.objects.filter(suborder__vendor_id=membership.vendor_id)


# Vendor Shipment List Create Endpoint
class VendorShipmentListCreateView(_VendorShipmentBase):
    def get_throttles(self):
        self.throttle_scope = "mkt_shipments_read" if self.request.method == "GET" else "mkt_shipments_write"
        return super().get_throttles()

    @extend_schema(
        operation_id="marketplace_vendor_shipments_list",
        examples=[OpenApiExample("Empty page", response_only=True, value={
            "count": 0, "page": 1, "page_size": 20, "results": [],
        })],
        tags=["Marketplace Shipments (Vendor)"],
        parameters=_LIST_PARAMS,
        responses={200: VendorShipmentListSerializer, **_OPENAPI_ERRORS},
        description=_VENDOR_ACCESS + "List shipments scoped strictly to the authenticated active vendor OWNER. Feature-gated.",
    )
    # GET Handler
    def get(self, request):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            page, page_size = _parse_pagination(request.query_params)
            qs = _apply_filters(self._scoped_qs(request.user), request.query_params).select_related(
                "suborder__order",
            ).order_by("-created_at", "-id")
            total = qs.count()
            offset = (page - 1) * page_size
            rows = [_serialize_vendor_summary(s) for s in qs[offset : offset + page_size]]
            return Response({"count": total, "page": page, "page_size": page_size, "results": rows})

        return self._run(_op)

    @extend_schema(
        operation_id="marketplace_vendor_shipments_create",
        tags=["Marketplace Shipments (Vendor)"],
        request=CreateShipmentInputSerializer,
        responses={
            200: VendorShipmentActionResponseSerializer,
            201: VendorShipmentActionResponseSerializer,
            **_OPENAPI_ERRORS,
        },
        description=_VENDOR_ACCESS + "Create a partial or full shipment for a confirmed, paid marketplace VendorSubOrder (201 created, 200 idempotent retry). Rejects over-shipment, unpaid/COD orders, and client-supplied verification fields.",
    )
    # POST Handler
    def post(self, request):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            data = self._validate(CreateShipmentInputSerializer, request.data)
            shp, created = fs.create_shipment(
                suborder_id=data["suborder_id"],
                items=data["items"],
                idempotency_key=data["idempotency_key"],
                actor=request.user,
                admin_mode=False,
            )
            shp = _detail_qs(Shipment.objects.filter(pk=shp.pk)).first()
            metrics = _extract_metrics(fs._compute_suborder_fulfillment(shp.suborder))
            detail = {
                **_serialize_vendor_summary(shp),
                "shipping_snapshot": shp.shipping_snapshot,
                "tracking_snapshot": shp.tracking_snapshot,
                "items": _serialize_items(shp),
                "tracking_events": _serialize_vendor_events(shp.events.all()),
            }
            return Response(
                {"shipment": detail, "fulfillment": metrics},
                status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
            )

        return self._run(_op)


# Vendor Shipment Detail Endpoint
class VendorShipmentDetailView(_VendorShipmentBase):
    throttle_scope = "mkt_shipments_read"

    @extend_schema(
        operation_id="marketplace_vendor_shipments_retrieve",
        tags=["Marketplace Shipments (Vendor)"],
        parameters=[_SHIPMENT_ID],
        responses={200: VendorShipmentDetailSerializer, **_OPENAPI_ERRORS},
        description=_VENDOR_ACCESS + "Retrieve vendor-isolated shipment detail. Cross-vendor returns masked 404.",
    )
    # GET Handler
    def get(self, request, shipment_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            shp = _detail_qs(self._scoped_qs(request.user)).filter(pk=shipment_id).first()
            if shp is None:
                raise fs.ShipmentError("Shipment not found.", code="not_found")
            return Response({
                **_serialize_vendor_summary(shp),
                "shipping_snapshot": shp.shipping_snapshot,
                "tracking_snapshot": shp.tracking_snapshot,
                "items": _serialize_items(shp),
                "tracking_events": _serialize_vendor_events(shp.events.all()),
            })

        return self._run(_op)


# Vendor Shipment Tracking Endpoint
class VendorShipmentTrackingView(_VendorShipmentBase):
    throttle_scope = "mkt_shipments_read"

    @extend_schema(
        operation_id="marketplace_vendor_shipments_tracking",
        tags=["Marketplace Shipments (Vendor)"],
        parameters=[_SHIPMENT_ID],
        responses={200: VendorTrackingEventSerializer(many=True), **_OPENAPI_ERRORS},
        description=_VENDOR_ACCESS + "Append-only shipment tracking history scoped to the owning vendor.",
    )
    # GET Handler
    def get(self, request, shipment_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            shp = self._scoped_qs(request.user).filter(pk=shipment_id).first()
            if shp is None:
                raise fs.ShipmentError("Shipment not found.", code="not_found")
            events = ShipmentEvent.objects.filter(shipment=shp).order_by("occurred_at", "recorded_at", "id")
            return Response(_serialize_vendor_events(events))

        return self._run(_op)


# Vendor Shipment Assign Tracking Endpoint
class VendorShipmentAssignTrackingView(_VendorShipmentBase):
    throttle_scope = "mkt_shipments_write"

    @extend_schema(
        operation_id="marketplace_vendor_shipments_assign_tracking",
        examples=[OpenApiExample("Manual tracking", request_only=True, value={
            "carrier_code": "demo", "awb_number": "DEMO123",
        })],
        tags=["Marketplace Shipments (Vendor)"],
        parameters=[_SHIPMENT_ID],
        request=AssignTrackingInputSerializer,
        responses={200: VendorShipmentDetailSerializer, **_OPENAPI_ERRORS},
        description=_VENDOR_ACCESS + "Assign manual provider-neutral carrier_code and AWB pre-dispatch. Always recorded with `tracking_verified=false` and `tracking_source=MANUAL`.",
    )
    # POST Handler
    def post(self, request, shipment_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            data = self._validate(AssignTrackingInputSerializer, request.data)
            shp = fs.assign_shipment_tracking(
                shipment_id=shipment_id,
                carrier_code=data["carrier_code"],
                awb_number=data["awb_number"],
                actor=request.user,
                admin_mode=False,
            )
            shp = _detail_qs(Shipment.objects.filter(pk=shp.pk)).first()
            return Response({
                **_serialize_vendor_summary(shp),
                "shipping_snapshot": shp.shipping_snapshot,
                "tracking_snapshot": shp.tracking_snapshot,
                "items": _serialize_items(shp),
                "tracking_events": _serialize_vendor_events(shp.events.all()),
            })

        return self._run(_op)


# Vendor Shipment Ready Endpoint
class VendorShipmentReadyView(_VendorShipmentBase):
    throttle_scope = "mkt_shipments_write"

    @extend_schema(
        operation_id="marketplace_vendor_shipments_ready",
        tags=["Marketplace Shipments (Vendor)"],
        parameters=[_SHIPMENT_ID],
        request=ShipmentReadyInputSerializer,
        responses={200: VendorShipmentActionResponseSerializer, **_OPENAPI_ERRORS},
        description=_VENDOR_ACCESS + "Mark a CREATED shipment READY_TO_SHIP without deducting inventory again.",
    )
    # POST Handler
    def post(self, request, shipment_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            data = self._validate(ShipmentReadyInputSerializer, request.data)
            shp, metrics = fs.mark_shipment_ready(
                shipment_id=shipment_id,
                actor=request.user,
                admin_mode=False,
                reason=data["reason"] or "Packed and ready to ship",
            )
            shp = _detail_qs(Shipment.objects.filter(pk=shp.pk)).first()
            return Response({
                "shipment": {
                    **_serialize_vendor_summary(shp),
                    "shipping_snapshot": shp.shipping_snapshot,
                    "tracking_snapshot": shp.tracking_snapshot,
                    "items": _serialize_items(shp),
                    "tracking_events": _serialize_vendor_events(shp.events.all()),
                },
                "fulfillment": _extract_metrics(metrics),
            })

        return self._run(_op)


# Vendor Shipment Transition Endpoint
class VendorShipmentTransitionView(_VendorShipmentBase):
    throttle_scope = "mkt_shipments_write"

    @extend_schema(
        operation_id="marketplace_vendor_shipments_transition",
        tags=["Marketplace Shipments (Vendor)"],
        parameters=[_SHIPMENT_ID],
        request=ShipmentTransitionInputSerializer,
        responses={200: VendorShipmentActionResponseSerializer, **_OPENAPI_ERRORS},
        description=_VENDOR_ACCESS + "Apply an allowlisted operational transition. Event source is strictly derived server-side (`MANUAL`). `DELIVERED` fails closed (409 `delivery_evidence_required`) until trusted carrier verification exists.",
    )
    # POST Handler
    def post(self, request, shipment_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            data = self._validate(ShipmentTransitionInputSerializer, request.data)
            shp, _, _, metrics = fs.record_shipment_event(
                shipment_id=shipment_id,
                new_status=data["target_status"],
                event_source=ShipmentEventSource.MANUAL,
                occurred_at=fs.timezone.now(),
                actor=request.user,
                reason=data["reason"],
                location=data["location"],
                metadata=data["metadata"],
                carrier_verified=False,
                admin_mode=False,
            )
            shp = _detail_qs(Shipment.objects.filter(pk=shp.pk)).first()
            return Response({
                "shipment": {
                    **_serialize_vendor_summary(shp),
                    "shipping_snapshot": shp.shipping_snapshot,
                    "tracking_snapshot": shp.tracking_snapshot,
                    "items": _serialize_items(shp),
                    "tracking_events": _serialize_vendor_events(shp.events.all()),
                },
                "fulfillment": _extract_metrics(metrics),
            })

        return self._run(_op)


# Vendor Shipment Cancel Endpoint
class VendorShipmentCancelView(_VendorShipmentBase):
    throttle_scope = "mkt_shipments_write"

    @extend_schema(
        operation_id="marketplace_vendor_shipments_cancel",
        tags=["Marketplace Shipments (Vendor)"],
        parameters=[_SHIPMENT_ID],
        request=ShipmentCancelInputSerializer,
        responses={200: VendorShipmentActionResponseSerializer, **_OPENAPI_ERRORS},
        description=_VENDOR_ACCESS + "Idempotently cancel a pre-dispatch (CREATED/READY_TO_SHIP) shipment. Does not restock inventory, refund payments, or cancel the parent order.",
    )
    # POST Handler
    def post(self, request, shipment_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            data = self._validate(ShipmentCancelInputSerializer, request.data)
            shp, metrics = fs.cancel_shipment(
                shipment_id=shipment_id,
                reason=data["reason"],
                actor=request.user,
                admin_mode=False,
            )
            shp = _detail_qs(Shipment.objects.filter(pk=shp.pk)).first()
            return Response({
                "shipment": {
                    **_serialize_vendor_summary(shp),
                    "shipping_snapshot": shp.shipping_snapshot,
                    "tracking_snapshot": shp.tracking_snapshot,
                    "items": _serialize_items(shp),
                    "tracking_events": _serialize_vendor_events(shp.events.all()),
                },
                "fulfillment": _extract_metrics(metrics),
            })

        return self._run(_op)


# ---------------------------------------------------------------------------
# 3. Administrative Shipment APIs (gate-independent, explicit RBAC perms)
# ---------------------------------------------------------------------------


# Admin Shipment Base
class _AdminShipmentBase(_BaseShipmentView):
    permission_classes = [IsAuthenticated, HasMarketplaceShipmentAdminPermission]
    throttle_scope = "mkt_shipments_admin"


# Admin Shipment List Create Endpoint
class AdminShipmentListCreateView(_AdminShipmentBase):
    # Endpoint Permissions
    def get_permissions(self):
        self.required_permission = (
            fs.PERM_SHIPMENT_VIEW if self.request.method == "GET" else fs.PERM_SHIPMENT_MANAGE
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="marketplace_admin_shipments_list",
        tags=["Marketplace Shipments (Admin)"],
        parameters=_ADMIN_LIST_PARAMS,
        responses={200: AdminShipmentListSerializer, **_OPENAPI_ERRORS},
        description="Gate-independent administrative shipment list (requires `shipping.shipment.view`, no superuser bypass, no conflicted vendor membership).",
    )
    # GET Handler
    def get(self, request):
        def _op():
            page, page_size = _parse_pagination(request.query_params)
            qs = _apply_filters(Shipment.objects.all(), request.query_params, allow_admin_ids=True).select_related(
                "suborder__order",
            ).order_by("-created_at", "-id")
            total = qs.count()
            offset = (page - 1) * page_size
            rows = [_serialize_vendor_summary(s, include_admin=True) for s in qs[offset : offset + page_size]]
            return Response({"count": total, "page": page, "page_size": page_size, "results": rows})

        return self._run(_op)

    @extend_schema(
        operation_id="marketplace_admin_shipments_create",
        tags=["Marketplace Shipments (Admin)"],
        request=CreateShipmentInputSerializer,
        responses={
            200: AdminShipmentActionResponseSerializer,
            201: AdminShipmentActionResponseSerializer,
            **_OPENAPI_ERRORS,
        },
        description="Authorized administrative shipment creation (requires `shipping.shipment.manage`). Preserves paid/consumed/quantity/idempotency protections.",
    )
    # POST Handler
    def post(self, request):
        def _op():
            data = self._validate(CreateShipmentInputSerializer, request.data)
            shp, created = fs.create_shipment(
                suborder_id=data["suborder_id"],
                items=data["items"],
                idempotency_key=data["idempotency_key"],
                actor=request.user,
                admin_mode=True,
            )
            shp = _detail_qs(Shipment.objects.filter(pk=shp.pk)).first()
            metrics = _extract_metrics(fs._compute_suborder_fulfillment(shp.suborder))
            return Response(
                {
                    "shipment": {
                        **_serialize_vendor_summary(shp, include_admin=True),
                        "shipping_snapshot": shp.shipping_snapshot,
                        "tracking_snapshot": shp.tracking_snapshot,
                        "items": _serialize_items(shp),
                        "tracking_events": _serialize_vendor_events(shp.events.all(), include_admin=True),
                    },
                    "fulfillment": metrics,
                },
                status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
            )

        return self._run(_op)


# Admin Shipment Detail Endpoint
class AdminShipmentDetailView(_AdminShipmentBase):
    required_permission = fs.PERM_SHIPMENT_VIEW

    @extend_schema(
        operation_id="marketplace_admin_shipments_retrieve",
        tags=["Marketplace Shipments (Admin)"],
        parameters=[_SHIPMENT_ID],
        responses={200: AdminShipmentDetailSerializer, **_OPENAPI_ERRORS},
        description="Gate-independent administrative shipment detail including suspended-vendor paid obligations (requires `shipping.shipment.view`).",
    )
    # GET Handler
    def get(self, request, shipment_id: UUID):
        def _op():
            shp = _detail_qs(Shipment.objects.all()).filter(pk=shipment_id).first()
            if shp is None:
                raise fs.ShipmentError("Shipment not found.", code="not_found")
            return Response({
                **_serialize_vendor_summary(shp, include_admin=True),
                "shipping_snapshot": shp.shipping_snapshot,
                "tracking_snapshot": shp.tracking_snapshot,
                "items": _serialize_items(shp),
                "tracking_events": _serialize_vendor_events(shp.events.all(), include_admin=True),
            })

        return self._run(_op)


# Admin Shipment Tracking Endpoint
class AdminShipmentTrackingView(_AdminShipmentBase):
    required_permission = fs.PERM_SHIPMENT_VIEW

    @extend_schema(
        operation_id="marketplace_admin_shipments_tracking",
        tags=["Marketplace Shipments (Admin)"],
        parameters=[_SHIPMENT_ID],
        responses={200: AdminTrackingEventSerializer(many=True), **_OPENAPI_ERRORS},
        description="Administrative tracking event history (requires `shipping.shipment.view`).",
    )
    # GET Handler
    def get(self, request, shipment_id: UUID):
        def _op():
            shp = Shipment.objects.filter(pk=shipment_id).first()
            if shp is None:
                raise fs.ShipmentError("Shipment not found.", code="not_found")
            events = ShipmentEvent.objects.filter(shipment=shp).order_by("occurred_at", "recorded_at", "id")
            return Response(_serialize_vendor_events(events, include_admin=True))

        return self._run(_op)


# Admin Shipment Assign Tracking Endpoint
class AdminShipmentAssignTrackingView(_AdminShipmentBase):
    required_permission = fs.PERM_SHIPMENT_TRACK

    @extend_schema(
        operation_id="marketplace_admin_shipments_assign_tracking",
        tags=["Marketplace Shipments (Admin)"],
        parameters=[_SHIPMENT_ID],
        request=AssignTrackingInputSerializer,
        responses={200: AdminShipmentDetailSerializer, **_OPENAPI_ERRORS},
        description="Administrative manual carrier/AWB assignment pre-dispatch (requires `shipping.shipment.track`). Always recorded unverified (`MANUAL`).",
    )
    # POST Handler
    def post(self, request, shipment_id: UUID):
        def _op():
            data = self._validate(AssignTrackingInputSerializer, request.data)
            shp = fs.assign_shipment_tracking(
                shipment_id=shipment_id,
                carrier_code=data["carrier_code"],
                awb_number=data["awb_number"],
                actor=request.user,
                admin_mode=True,
            )
            shp = _detail_qs(Shipment.objects.filter(pk=shp.pk)).first()
            return Response({
                **_serialize_vendor_summary(shp, include_admin=True),
                "shipping_snapshot": shp.shipping_snapshot,
                "tracking_snapshot": shp.tracking_snapshot,
                "items": _serialize_items(shp),
                "tracking_events": _serialize_vendor_events(shp.events.all(), include_admin=True),
            })

        return self._run(_op)


# Admin Shipment Ready Endpoint
class AdminShipmentReadyView(_AdminShipmentBase):
    required_permission = fs.PERM_SHIPMENT_MANAGE

    @extend_schema(
        operation_id="marketplace_admin_shipments_ready",
        tags=["Marketplace Shipments (Admin)"],
        parameters=[_SHIPMENT_ID],
        request=ShipmentReadyInputSerializer,
        responses={200: AdminShipmentActionResponseSerializer, **_OPENAPI_ERRORS},
        description="Mark a CREATED shipment READY_TO_SHIP (requires `shipping.shipment.manage`).",
    )
    # POST Handler
    def post(self, request, shipment_id: UUID):
        def _op():
            data = self._validate(ShipmentReadyInputSerializer, request.data)
            shp, metrics = fs.mark_shipment_ready(
                shipment_id=shipment_id,
                actor=request.user,
                admin_mode=True,
                reason=data["reason"] or "Packed and ready to ship",
            )
            shp = _detail_qs(Shipment.objects.filter(pk=shp.pk)).first()
            return Response({
                "shipment": {
                    **_serialize_vendor_summary(shp, include_admin=True),
                    "shipping_snapshot": shp.shipping_snapshot,
                    "tracking_snapshot": shp.tracking_snapshot,
                    "items": _serialize_items(shp),
                    "tracking_events": _serialize_vendor_events(shp.events.all(), include_admin=True),
                },
                "fulfillment": _extract_metrics(metrics),
            })

        return self._run(_op)


# Admin Shipment Transition Endpoint
class AdminShipmentTransitionView(_AdminShipmentBase):
    required_permission = fs.PERM_SHIPMENT_TRACK

    @extend_schema(
        operation_id="marketplace_admin_shipments_transition",
        tags=["Marketplace Shipments (Admin)"],
        parameters=[_SHIPMENT_ID],
        request=ShipmentTransitionInputSerializer,
        responses={200: AdminShipmentActionResponseSerializer, **_OPENAPI_ERRORS},
        description="Administrative operational transition (requires `shipping.shipment.track`). `DELIVERED` remains fail-closed until trusted carrier verification exists.",
    )
    # POST Handler
    def post(self, request, shipment_id: UUID):
        def _op():
            data = self._validate(ShipmentTransitionInputSerializer, request.data)
            shp, _, _, metrics = fs.record_shipment_event(
                shipment_id=shipment_id,
                new_status=data["target_status"],
                event_source=ShipmentEventSource.MANUAL,
                occurred_at=fs.timezone.now(),
                actor=request.user,
                reason=data["reason"],
                location=data["location"],
                metadata=data["metadata"],
                carrier_verified=False,
                admin_mode=True,
            )
            shp = _detail_qs(Shipment.objects.filter(pk=shp.pk)).first()
            return Response({
                "shipment": {
                    **_serialize_vendor_summary(shp, include_admin=True),
                    "shipping_snapshot": shp.shipping_snapshot,
                    "tracking_snapshot": shp.tracking_snapshot,
                    "items": _serialize_items(shp),
                    "tracking_events": _serialize_vendor_events(shp.events.all(), include_admin=True),
                },
                "fulfillment": _extract_metrics(metrics),
            })

        return self._run(_op)


# Admin Shipment Cancel Endpoint
class AdminShipmentCancelView(_AdminShipmentBase):
    required_permission = fs.PERM_SHIPMENT_CANCEL

    @extend_schema(
        operation_id="marketplace_admin_shipments_cancel",
        tags=["Marketplace Shipments (Admin)"],
        parameters=[_SHIPMENT_ID],
        request=ShipmentCancelInputSerializer,
        responses={200: AdminShipmentActionResponseSerializer, **_OPENAPI_ERRORS},
        description="Idempotent administrative pre-dispatch shipment cancellation (requires `shipping.shipment.cancel`). Does not restock inventory or refund payments.",
    )
    # POST Handler
    def post(self, request, shipment_id: UUID):
        def _op():
            data = self._validate(ShipmentCancelInputSerializer, request.data)
            shp, metrics = fs.cancel_shipment(
                shipment_id=shipment_id,
                reason=data["reason"],
                actor=request.user,
                admin_mode=True,
            )
            shp = _detail_qs(Shipment.objects.filter(pk=shp.pk)).first()
            return Response({
                "shipment": {
                    **_serialize_vendor_summary(shp, include_admin=True),
                    "shipping_snapshot": shp.shipping_snapshot,
                    "tracking_snapshot": shp.tracking_snapshot,
                    "items": _serialize_items(shp),
                    "tracking_events": _serialize_vendor_events(shp.events.all(), include_admin=True),
                },
                "fulfillment": _extract_metrics(metrics),
            })

        return self._run(_op)
