"""Thin DRF views for Vendor & Admin Offer Inventory APIs (MV-1F.8B).

Delegates all stock calculations, locking, and movement writes to
``inventory.offer_inventory``. Exposes zero ``DELETE`` endpoints and zero
reservation mutation endpoints (reservations remain internal workflows).
"""

from __future__ import annotations

from uuid import UUID

from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from vendors.models import VendorMembership
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorServiceError,
    VendorValidationError,
)

from . import offer_inventory as oi
from .models import Inventory, StockMovement, StockReservation
from .offer_permissions import IsActiveVendorOwnerForInventory, OfferInventoryAdminPermission
from .offer_serializers import (
    OfferAvailabilityResponseSerializer,
    OfferInventoryConfigUpdateSerializer,
    OfferInventoryCreateSerializer,
    OfferInventoryResponseSerializer,
    OfferStockAdjustSerializer,
    OfferStockDeltaSerializer,
    OfferStockMovementResponseSerializer,
    OfferStockMutationResponseSerializer,
    OfferStockReasonDeltaSerializer,
    OfferStockReservationResponseSerializer,
)

_ERROR_SCHEMA = {
    "type": "object",
    "properties": {"code": {"type": "string"}, "detail": {"type": "string"}},
}
_STD_ERRORS = {
    400: OpenApiResponse(response=_ERROR_SCHEMA, description="Invalid input or filter."),
    401: OpenApiResponse(response=_ERROR_SCHEMA, description="Authentication required."),
    403: OpenApiResponse(response=_ERROR_SCHEMA, description="Permission denied."),
    404: OpenApiResponse(response=_ERROR_SCHEMA, description="Inventory or offer not found / inaccessible."),
    409: OpenApiResponse(response=_ERROR_SCHEMA, description="Duplicate, insufficient stock, or conflict."),
}


# Error Response
def _error_response(exc: VendorServiceError) -> Response:
    if isinstance(exc, VendorPermissionError):
        return Response({"code": exc.code, "detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
    if isinstance(exc, VendorNotFoundError):
        return Response({"code": exc.code, "detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
    if isinstance(exc, VendorConflictError):
        return Response({"code": exc.code, "detail": str(exc)}, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, VendorValidationError):
        return Response({"code": exc.code, "detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response({"code": exc.code, "detail": "Request could not be completed."}, status=status.HTTP_400_BAD_REQUEST)


# Parse Bool
def _parse_bool(value: str | None, name: str) -> bool | None:
    if value is None or value == "":
        return None
    low = value.strip().lower()
    if low in ("true", "1"):
        return True
    if low in ("false", "0"):
        return False
    raise VendorValidationError(f"Query parameter '{name}' must be a boolean.", code="INVALID_FILTER")


# Parse UUID
def _parse_uuid(value: str | None, name: str) -> UUID | None:
    if value is None or value == "":
        return None
    try:
        return UUID(value.strip())
    except ValueError as exc:
        raise VendorValidationError(f"Query parameter '{name}' must be a valid UUID.", code="INVALID_FILTER") from exc


# Parse Int
def _parse_int(value: str | None, name: str, *, default: int) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise VendorValidationError(f"Query parameter '{name}' must be an integer.", code="INVALID_FILTER") from exc


# Apply Inventory Filters
def _apply_inventory_filters(qs, params, *, allow_vendor_filter: bool = False):
    if allow_vendor_filter:
        vid = _parse_uuid(params.get("vendor_id"), "vendor_id")
        if vid is not None:
            qs = qs.filter(offer__vendor_id=vid)
    for param, field in (
        ("offer_id", "offer_id"),
        ("product_id", "product_id"),
        ("variant_id", "variant_id"),
        ("warehouse_id", "warehouse_id"),
    ):
        uid = _parse_uuid(params.get(param), param)
        if uid is not None:
            qs = qs.filter(**{field: uid})
    is_active = _parse_bool(params.get("is_active"), "is_active")
    if is_active is not None:
        qs = qs.filter(is_active=is_active)
    rows = list(qs.order_by("-created_at", "id"))
    status_filter = params.get("stock_status")
    if status_filter:
        if status_filter not in Inventory.StockStatus.values:
            raise VendorValidationError("Invalid stock_status filter.", code="INVALID_FILTER")
        rows = [r for r in rows if r.stock_status == status_filter]
    return rows


# Resolve Marketplace Inventory Ref
def _resolve_marketplace_inventory_ref(inventory_id: UUID) -> tuple[UUID, UUID]:
    """Resolve strictly marketplace (offer, vendor) pair; legacy rows return 404."""
    row = (
        Inventory.objects.filter(pk=inventory_id, offer__isnull=False, warehouse__isnull=False)
        .values_list("offer_id", "offer__vendor_id")
        .first()
    )
    if row is None:
        raise VendorNotFoundError("Offer inventory not found.", code="INVENTORY_NOT_FOUND")
    return row[0], row[1]


# Inventory Pagination
class _InventoryPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


_FILTER_PARAMS = [
    OpenApiParameter("offer_id", UUID, required=False),
    OpenApiParameter("product_id", UUID, required=False),
    OpenApiParameter("variant_id", UUID, required=False),
    OpenApiParameter("warehouse_id", UUID, required=False),
    OpenApiParameter("stock_status", str, required=False),
    OpenApiParameter("is_active", bool, required=False),
]


# ===========================================================================
# Vendor Offer Inventory APIs (/api/v1/vendor/inventory/...)
# ===========================================================================


# Vendor Inventory List Create Endpoint
class VendorInventoryListCreateView(APIView):
    permission_classes = [IsActiveVendorOwnerForInventory]
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "vendor_inventory_write" if self.request.method == "POST" else "vendor_inventory_read"
        return super().get_throttles()

    @extend_schema(
        operation_id="vendor_inventory_list",
        tags=["Vendor Inventory"],
        summary="List authenticated vendor's marketplace offer inventory",
        parameters=_FILTER_PARAMS,
        responses={200: OfferInventoryResponseSerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request):
        membership = request._vendor_membership
        try:
            qs = Inventory.objects.filter(
                offer__isnull=False, warehouse__isnull=False, offer__vendor_id=membership.vendor_id,
            ).select_related("offer")
            rows = _apply_inventory_filters(qs, request.query_params, allow_vendor_filter=False)
            dtos = [oi._to_dto(r, vendor_id=membership.vendor_id) for r in rows]
        except VendorServiceError as exc:
            return _error_response(exc)
        paginator = _InventoryPagination()
        page = paginator.paginate_queryset(dtos, request, view=self)
        return paginator.get_paginated_response(OfferInventoryResponseSerializer(page, many=True).data)

    @extend_schema(
        operation_id="vendor_inventory_create",
        tags=["Vendor Inventory"],
        summary="Create offer+warehouse inventory record (tracked)",
        request=OfferInventoryCreateSerializer,
        responses={201: OfferInventoryResponseSerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request):
        serializer = OfferInventoryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            dto = oi.create_offer_inventory(
                actor=request.user,
                offer_id=d["offer_id"],
                warehouse_id=d["warehouse_id"],
                initial_quantity=d.get("initial_quantity", 0),
                low_stock_threshold=d.get("low_stock_threshold", 0),
                track_inventory=True,
                is_active=d.get("is_active", True),
                reason=d.get("reason", "Initial offer warehouse stock"),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferInventoryResponseSerializer(dto).data, status=status.HTTP_201_CREATED)


# Vendor Inventory Detail Endpoint
class VendorInventoryDetailView(APIView):
    permission_classes = [IsActiveVendorOwnerForInventory]
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "vendor_inventory_write" if self.request.method == "PATCH" else "vendor_inventory_read"
        return super().get_throttles()

    @extend_schema(
        operation_id="vendor_inventory_detail",
        tags=["Vendor Inventory"],
        summary="Retrieve one authorized offer inventory record",
        responses={200: OfferInventoryResponseSerializer, **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, inventory_id: UUID):
        try:
            offer_id, _ = _resolve_marketplace_inventory_ref(inventory_id)
            dto = oi.get_offer_inventory(actor=request.user, offer_id=offer_id, inventory_id=inventory_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferInventoryResponseSerializer(dto).data)

    @extend_schema(
        operation_id="vendor_inventory_update_config",
        tags=["Vendor Inventory"],
        summary="Update supported offer inventory configuration fields",
        request=OfferInventoryConfigUpdateSerializer,
        responses={200: OfferInventoryResponseSerializer, **_STD_ERRORS},
    )
    # PATCH Handler
    def patch(self, request, inventory_id: UUID):
        serializer = OfferInventoryConfigUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            offer_id, _ = _resolve_marketplace_inventory_ref(inventory_id)
            dto = oi.update_offer_inventory_config(
                actor=request.user,
                offer_id=offer_id,
                inventory_id=inventory_id,
                low_stock_threshold=d.get("low_stock_threshold"),
                is_active=d.get("is_active"),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferInventoryResponseSerializer(dto).data)


# Vendor Stock Mutation Endpoint
class _VendorStockMutationView(APIView):
    permission_classes = [IsActiveVendorOwnerForInventory]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendor_inventory_write"
    serializer_cls = None
    service_fn = None

    def _mutate(self, request, inventory_id: UUID):
        serializer = self.serializer_cls(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            offer_id, _ = _resolve_marketplace_inventory_ref(inventory_id)
            inv_dto, movement = type(self).service_fn(
                actor=request.user,
                offer_id=offer_id,
                inventory_id=inventory_id,
                **serializer.validated_data,
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(
            OfferStockMutationResponseSerializer({"inventory": inv_dto, "movement": movement}).data
        )


# Vendor Inventory Stock In Endpoint
class VendorInventoryStockInView(_VendorStockMutationView):
    serializer_cls = OfferStockDeltaSerializer
    service_fn = staticmethod(oi.add_offer_stock)

    @extend_schema(
        operation_id="vendor_inventory_stock_in",
        tags=["Vendor Inventory"],
        summary="Add physical stock to an offer inventory record",
        request=OfferStockDeltaSerializer,
        responses={200: OfferStockMutationResponseSerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, inventory_id: UUID):
        return self._mutate(request, inventory_id)


# Vendor Inventory Stock Out Endpoint
class VendorInventoryStockOutView(_VendorStockMutationView):
    serializer_cls = OfferStockDeltaSerializer
    service_fn = staticmethod(oi.remove_offer_stock)

    @extend_schema(
        operation_id="vendor_inventory_stock_out",
        tags=["Vendor Inventory"],
        summary="Remove unreserved physical stock from an offer inventory record",
        request=OfferStockDeltaSerializer,
        responses={200: OfferStockMutationResponseSerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, inventory_id: UUID):
        return self._mutate(request, inventory_id)


# Vendor Inventory Adjust Endpoint
class VendorInventoryAdjustView(_VendorStockMutationView):
    serializer_cls = OfferStockAdjustSerializer
    service_fn = staticmethod(oi.adjust_offer_stock)

    @extend_schema(
        operation_id="vendor_inventory_adjust",
        tags=["Vendor Inventory"],
        summary="Adjust on-hand stock quantity (mandatory reason)",
        request=OfferStockAdjustSerializer,
        responses={200: OfferStockMutationResponseSerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, inventory_id: UUID):
        return self._mutate(request, inventory_id)


# Vendor Inventory Damage Endpoint
class VendorInventoryDamageView(_VendorStockMutationView):
    serializer_cls = OfferStockReasonDeltaSerializer
    service_fn = staticmethod(oi.record_offer_damaged_stock)

    @extend_schema(
        operation_id="vendor_inventory_damage",
        tags=["Vendor Inventory"],
        summary="Record damaged stock write-off (mandatory reason)",
        request=OfferStockReasonDeltaSerializer,
        responses={200: OfferStockMutationResponseSerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, inventory_id: UUID):
        return self._mutate(request, inventory_id)


# Vendor Inventory Movements Endpoint
class VendorInventoryMovementsView(APIView):
    permission_classes = [IsActiveVendorOwnerForInventory]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendor_inventory_read"

    @extend_schema(
        operation_id="vendor_inventory_movements",
        tags=["Vendor Inventory"],
        summary="Retrieve append-only stock movement history for an offer inventory record",
        responses={200: OfferStockMovementResponseSerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, inventory_id: UUID):
        try:
            offer_id, _ = _resolve_marketplace_inventory_ref(inventory_id)
            inv_dto = oi.get_offer_inventory(actor=request.user, offer_id=offer_id, inventory_id=inventory_id)
            qs = StockMovement.objects.filter(inventory_id=inv_dto.id).order_by("-created_at", "id")
        except VendorServiceError as exc:
            return _error_response(exc)
        paginator = _InventoryPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(OfferStockMovementResponseSerializer(page, many=True).data)


# Vendor Inventory Reservations Endpoint
class VendorInventoryReservationsView(APIView):
    permission_classes = [IsActiveVendorOwnerForInventory]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendor_inventory_read"

    @extend_schema(
        operation_id="vendor_inventory_reservations",
        tags=["Vendor Inventory"],
        summary="Retrieve read-only reservation history for an offer inventory record",
        responses={200: OfferStockReservationResponseSerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, inventory_id: UUID):
        try:
            offer_id, _ = _resolve_marketplace_inventory_ref(inventory_id)
            inv_dto = oi.get_offer_inventory(actor=request.user, offer_id=offer_id, inventory_id=inventory_id)
            qs = StockReservation.objects.filter(inventory_id=inv_dto.id).order_by("-created_at", "id")
        except VendorServiceError as exc:
            return _error_response(exc)
        paginator = _InventoryPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(OfferStockReservationResponseSerializer(page, many=True).data)


# Vendor Offer Availability Endpoint
class VendorOfferAvailabilityView(APIView):
    permission_classes = [IsActiveVendorOwnerForInventory]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendor_inventory_read"

    @extend_schema(
        operation_id="vendor_offer_availability",
        tags=["Vendor Inventory"],
        summary="Retrieve aggregate and per-warehouse availability for an authorized offer",
        parameters=[
            OpenApiParameter("warehouse_id", UUID, required=False),
            OpenApiParameter("quantity", int, required=False),
        ],
        responses={200: OfferAvailabilityResponseSerializer, **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, offer_id: UUID):
        try:
            # Verify ownership before returning availability breakdown.
            oi.list_offer_inventory(actor=request.user, offer_id=offer_id)
            dto = oi.resolve_offer_availability(
                offer_id=offer_id,
                warehouse_id=_parse_uuid(request.query_params.get("warehouse_id"), "warehouse_id"),
                requested_quantity=_parse_int(request.query_params.get("quantity"), "quantity", default=1),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferAvailabilityResponseSerializer(dto).data)


# ===========================================================================
# Administrative Offer Inventory APIs (/api/v1/admin/inventory/...)
# ===========================================================================


# Admin Inventory List Endpoint
class AdminInventoryListView(APIView):
    permission_classes = [OfferInventoryAdminPermission]
    required_permissions = (oi.PERM_VIEW_OFFER_INVENTORY,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_inventory"

    @extend_schema(
        operation_id="admin_inventory_list",
        tags=["Admin Inventory"],
        summary="List marketplace offer inventory (excludes conflicted vendor memberships)",
        parameters=[OpenApiParameter("vendor_id", UUID, required=False), *_FILTER_PARAMS],
        responses={200: OfferInventoryResponseSerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request):
        try:
            conflicted = VendorMembership.objects.filter(user_id=request.user.pk).values("vendor_id")
            qs = (
                Inventory.objects.filter(offer__isnull=False, warehouse__isnull=False)
                .exclude(offer__vendor_id__in=conflicted)
                .select_related("offer")
            )
            rows = _apply_inventory_filters(qs, request.query_params, allow_vendor_filter=True)
            dtos = [oi._to_dto(r, vendor_id=r.offer.vendor_id) for r in rows]
        except VendorServiceError as exc:
            return _error_response(exc)
        paginator = _InventoryPagination()
        page = paginator.paginate_queryset(dtos, request, view=self)
        return paginator.get_paginated_response(OfferInventoryResponseSerializer(page, many=True).data)


# Admin Inventory Detail Endpoint
class AdminInventoryDetailView(APIView):
    permission_classes = [OfferInventoryAdminPermission]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_inventory"

    # Endpoint Permissions
    def get_permissions(self):
        self.required_permissions = (
            (oi.PERM_MANAGE_OFFER_INVENTORY,) if self.request.method == "PATCH" else (oi.PERM_VIEW_OFFER_INVENTORY,)
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="admin_inventory_detail",
        tags=["Admin Inventory"],
        summary="Retrieve marketplace offer inventory details (admin)",
        responses={200: OfferInventoryResponseSerializer, **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, inventory_id: UUID):
        try:
            offer_id, _ = _resolve_marketplace_inventory_ref(inventory_id)
            dto = oi.get_offer_inventory(actor=request.user, offer_id=offer_id, inventory_id=inventory_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferInventoryResponseSerializer(dto).data)

    @extend_schema(
        operation_id="admin_inventory_update_config",
        tags=["Admin Inventory"],
        summary="Update offer inventory configuration (admin, explicit permission)",
        request=OfferInventoryConfigUpdateSerializer,
        responses={200: OfferInventoryResponseSerializer, **_STD_ERRORS},
    )
    # PATCH Handler
    def patch(self, request, inventory_id: UUID):
        serializer = OfferInventoryConfigUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            offer_id, _ = _resolve_marketplace_inventory_ref(inventory_id)
            dto = oi.update_offer_inventory_config(
                actor=request.user,
                offer_id=offer_id,
                inventory_id=inventory_id,
                low_stock_threshold=d.get("low_stock_threshold"),
                is_active=d.get("is_active"),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferInventoryResponseSerializer(dto).data)


# Admin Inventory Adjust Endpoint
class AdminInventoryAdjustView(APIView):
    permission_classes = [OfferInventoryAdminPermission]
    required_permissions = (oi.PERM_MANAGE_OFFER_INVENTORY,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_inventory"

    @extend_schema(
        operation_id="admin_inventory_adjust",
        tags=["Admin Inventory"],
        summary="Authorized administrative stock adjustment (mandatory reason)",
        request=OfferStockAdjustSerializer,
        responses={200: OfferStockMutationResponseSerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, inventory_id: UUID):
        serializer = OfferStockAdjustSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            offer_id, _ = _resolve_marketplace_inventory_ref(inventory_id)
            inv_dto, movement = oi.adjust_offer_stock(
                actor=request.user,
                offer_id=offer_id,
                inventory_id=inventory_id,
                **serializer.validated_data,
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(
            OfferStockMutationResponseSerializer({"inventory": inv_dto, "movement": movement}).data
        )


# Admin Inventory Movements Endpoint
class AdminInventoryMovementsView(APIView):
    permission_classes = [OfferInventoryAdminPermission]
    required_permissions = (oi.PERM_VIEW_OFFER_INVENTORY,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_inventory"

    @extend_schema(
        operation_id="admin_inventory_movements",
        tags=["Admin Inventory"],
        summary="Retrieve stock movement history (admin)",
        responses={200: OfferStockMovementResponseSerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, inventory_id: UUID):
        try:
            offer_id, _ = _resolve_marketplace_inventory_ref(inventory_id)
            inv_dto = oi.get_offer_inventory(actor=request.user, offer_id=offer_id, inventory_id=inventory_id)
            qs = StockMovement.objects.filter(inventory_id=inv_dto.id).order_by("-created_at", "id")
        except VendorServiceError as exc:
            return _error_response(exc)
        paginator = _InventoryPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(OfferStockMovementResponseSerializer(page, many=True).data)


# Admin Inventory Reservations Endpoint
class AdminInventoryReservationsView(APIView):
    permission_classes = [OfferInventoryAdminPermission]
    required_permissions = (oi.PERM_VIEW_OFFER_INVENTORY,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "admin_inventory"

    @extend_schema(
        operation_id="admin_inventory_reservations",
        tags=["Admin Inventory"],
        summary="Retrieve reservation history (admin, read-only)",
        responses={200: OfferStockReservationResponseSerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, inventory_id: UUID):
        try:
            offer_id, _ = _resolve_marketplace_inventory_ref(inventory_id)
            inv_dto = oi.get_offer_inventory(actor=request.user, offer_id=offer_id, inventory_id=inventory_id)
            qs = StockReservation.objects.filter(inventory_id=inv_dto.id).order_by("-created_at", "id")
        except VendorServiceError as exc:
            return _error_response(exc)
        paginator = _InventoryPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        return paginator.get_paginated_response(OfferStockReservationResponseSerializer(page, many=True).data)
