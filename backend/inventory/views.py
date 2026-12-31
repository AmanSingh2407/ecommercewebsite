"""DRF views and API endpoints for the inventory module."""

from __future__ import annotations

from uuid import UUID

from django.db.models import (
    Case,
    ExpressionWrapper,
    F,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import filters, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from inventory import services
from inventory.models import Inventory, StockMovement, StockReservation
from inventory.permissions import HasInventoryPermission
from inventory.serializers import (
    InventoryConfigurationSerializer,
    InventoryCreateSerializer,
    InventorySerializer,
    PublicAvailabilityQuerySerializer,
    PublicAvailabilityResponseSerializer,
    StockAdjustmentSerializer,
    StockInSerializer,
    StockMovementSerializer,
    StockMutationResponseSerializer,
    StockOutSerializer,
    StockReservationSerializer,
)


# Inventory Pagination
class InventoryPagination(PageNumberPagination):
    """
    Standard pagination for staff inventory, movement, and reservation endpoints.
    """

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


# Inventory Ordering Filter
class InventoryOrderingFilter(filters.OrderingFilter):
    """
    Supports sorting by calculated DB-annotated available_quantity alongside model fields.
    """

    def get_ordering(self, request, queryset, view):
        ordering = super().get_ordering(request, queryset, view)
        if not ordering:
            return ordering
        mapped: list[str] = []
        for field in ordering:
            if field == "available_quantity":
                mapped.append("annotated_available_quantity")
            elif field == "-available_quantity":
                mapped.append("-annotated_available_quantity")
            elif field == "reserved_quantity":
                mapped.append("annotated_effective_reserved_quantity")
            elif field == "-reserved_quantity":
                mapped.append("-annotated_effective_reserved_quantity")
            else:
                mapped.append(field)
        return mapped


# Parse Bool Query Param
def _parse_bool_query_param(raw_value: str | None, param_name: str) -> bool | None:
    """Strictly parse 'true'/'false' query parameters."""
    if raw_value is None or raw_value == "":
        return None
    normalized = raw_value.strip().lower()
    if normalized in {"true", "1", "yes"}:
        return True
    if normalized in {"false", "0", "no"}:
        return False
    raise services.InvalidInventoryInputError(
        f"Invalid boolean value '{raw_value}' for query parameter '{param_name}'."
    )


# Parse UUID Query Param
def _parse_uuid_query_param(raw_value: str | None, param_name: str) -> UUID | None:
    """Strictly parse UUID query parameters."""
    if raw_value is None or raw_value == "":
        return None
    try:
        return UUID(str(raw_value).strip())
    except (ValueError, TypeError) as exc:
        raise services.InvalidInventoryInputError(
            f"Invalid UUID '{raw_value}' for query parameter '{param_name}'."
        ) from exc


# Inventory Exception Mixin
class InventoryExceptionMixin:
    """Translate inventory domain exceptions into structured HTTP error responses."""

    def handle_exception(self, exc):
        if isinstance(exc, services.InventoryNotFoundError):
            return Response(
                {"detail": exc.messages[0] if hasattr(exc, "messages") else str(exc)},
                status=status.HTTP_404_NOT_FOUND,
            )
        if isinstance(
            exc,
            (
                services.DuplicateInventoryError,
                services.InsufficientStockError,
                services.InvalidReservationStateError,
            ),
        ):
            return Response(
                {"detail": exc.messages[0] if hasattr(exc, "messages") else str(exc)},
                status=status.HTTP_409_CONFLICT,
            )
        if isinstance(exc, services.InventoryError):
            return Response(
                {"detail": exc.messages[0] if hasattr(exc, "messages") else str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().handle_exception(exc)


# Legacy Inventory Management APIs
class InventoryViewSet(
    InventoryExceptionMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Staff RBAC-protected inventory management endpoints.

    Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
    stock movement and reservation audit history; use ``deactivate`` instead.
    """

    permission_classes = [HasInventoryPermission]
    pagination_class = InventoryPagination
    filter_backends = [filters.SearchFilter, InventoryOrderingFilter]
    search_fields = ["product__name", "product__sku", "variant__sku", "product__slug"]
    ordering_fields = [
        "created_at",
        "updated_at",
        "quantity",
        "reserved_quantity",
        "low_stock_threshold",
        "available_quantity",
    ]
    ordering = ["-created_at"]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    # Select Serializer
    def get_serializer_class(self):
        if self.action == "create":
            return InventoryCreateSerializer
        if self.action in ("update", "partial_update"):
            return InventoryConfigurationSerializer
        if self.action == "stock_in":
            return StockInSerializer
        if self.action == "stock_out":
            return StockOutSerializer
        if self.action == "adjust_stock":
            return StockAdjustmentSerializer
        if self.action == "movements":
            return StockMovementSerializer
        if self.action == "reservations":
            return StockReservationSerializer
        return InventorySerializer

    # Filter Queryset
    def get_queryset(self):
        current_time = timezone.now()
        due_expired_subquery = (
            StockReservation.objects.filter(
                inventory_id=OuterRef("pk"),
                status=StockReservation.Status.ACTIVE,
                expires_at__lte=current_time,
            )
            .values("inventory_id")
            .annotate(total=Sum("quantity"))
            .values("total")[:1]
        )
        due_expired_qty = Coalesce(
            Subquery(due_expired_subquery, output_field=IntegerField()),
            Value(0),
        )
        effective_reserved_expr = Case(
            When(
                reserved_quantity__gt=due_expired_qty,
                then=ExpressionWrapper(
                    F("reserved_quantity") - due_expired_qty,
                    output_field=IntegerField(),
                ),
            ),
            default=Value(0),
            output_field=IntegerField(),
        )
        available_expr = Case(
            When(
                quantity__gt=effective_reserved_expr,
                then=ExpressionWrapper(
                    F("quantity") - effective_reserved_expr,
                    output_field=IntegerField(),
                ),
            ),
            default=Value(0),
            output_field=IntegerField(),
        )
        qs = (
            Inventory.objects.filter(offer__isnull=True, warehouse__isnull=True)
            .select_related("product", "variant")
            .annotate(
                annotated_effective_reserved_quantity=effective_reserved_expr,
                annotated_available_quantity=available_expr,
                annotated_stock_status=Case(
                    When(is_active=False, then=Value(Inventory.StockStatus.INACTIVE)),
                    When(
                        track_inventory=False,
                        then=Value(Inventory.StockStatus.UNTRACKED),
                    ),
                    When(
                        annotated_available_quantity__lte=0,
                        then=Value(Inventory.StockStatus.OUT_OF_STOCK),
                    ),
                    When(
                        Q(low_stock_threshold__gt=0)
                        & Q(annotated_available_quantity__lte=F("low_stock_threshold")),
                        then=Value(Inventory.StockStatus.LOW_STOCK),
                    ),
                    default=Value(Inventory.StockStatus.IN_STOCK),
                ),
            )
            .all()
        )

        # Skip query parameter filters on detail routes that look up by pk directly.
        if self.detail:
            return qs

        params = self.request.query_params
        product_id = _parse_uuid_query_param(
            params.get("product_id") or params.get("product"), "product"
        )
        if product_id is not None:
            qs = qs.filter(product_id=product_id)

        variant_id = _parse_uuid_query_param(
            params.get("variant_id") or params.get("variant"), "variant"
        )
        if variant_id is not None:
            qs = qs.filter(variant_id=variant_id)

        has_variant = _parse_bool_query_param(params.get("has_variant"), "has_variant")
        if has_variant is True:
            qs = qs.filter(variant__isnull=False)
        elif has_variant is False:
            qs = qs.filter(variant__isnull=True)

        is_active = _parse_bool_query_param(params.get("is_active"), "is_active")
        if is_active is not None:
            qs = qs.filter(is_active=is_active)

        track_inventory = _parse_bool_query_param(
            params.get("track_inventory"), "track_inventory"
        )
        if track_inventory is not None:
            qs = qs.filter(track_inventory=track_inventory)

        stock_status = params.get("stock_status")
        if stock_status:
            normalized_status = stock_status.strip().upper()
            valid_statuses = {choice for choice, _ in Inventory.StockStatus.choices}
            if normalized_status not in valid_statuses:
                raise services.InvalidInventoryInputError(
                    f"Invalid stock_status '{stock_status}'. Must be one of: {', '.join(sorted(valid_statuses))}."
                )
            qs = qs.filter(annotated_stock_status=normalized_status)

        return qs

    @extend_schema(
        summary="List inventory records",
        parameters=[
            OpenApiParameter("product_id", OpenApiTypes.UUID, description="Filter by product UUID"),
            OpenApiParameter("variant_id", OpenApiTypes.UUID, description="Filter by variant UUID"),
            OpenApiParameter("has_variant", OpenApiTypes.BOOL, description="Filter variant-level vs product-level inventory"),
            OpenApiParameter("is_active", OpenApiTypes.BOOL, description="Filter by active flag"),
            OpenApiParameter("track_inventory", OpenApiTypes.BOOL, description="Filter by tracking mode"),
            OpenApiParameter(
                "stock_status",
                OpenApiTypes.STR,
                enum=[choice for choice, _ in Inventory.StockStatus.choices],
                description="Filter by calculated stock status",
            ),
            OpenApiParameter("search", OpenApiTypes.STR, description="Search by product name, SKU, slug, or variant SKU"),
            OpenApiParameter("ordering", OpenApiTypes.STR, description="Sort by available_quantity, quantity, reserved_quantity, low_stock_threshold, created_at, updated_at"),
        ],
        responses={200: InventorySerializer(many=True)},
    )
    # List Endpoint
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(
        summary="Initialize inventory record",
        request=InventoryCreateSerializer,
        responses={201: InventorySerializer},
    )
    # Create Operation
    def create(self, request, *args, **kwargs):
        serializer = InventoryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        inventory = services.create_inventory(
            product=data["product"],
            variant=data.get("variant"),
            initial_quantity=data.get("initial_quantity", 0),
            low_stock_threshold=data.get("low_stock_threshold", 0),
            track_inventory=data.get("track_inventory", True),
            is_active=data.get("is_active", True),
            reason=data.get("reason", "Initial stock configuration"),
            reference_type=data.get("reference_type", "INITIAL_SETUP"),
            reference_id=data.get("reference_id", ""),
            changed_by=request.user,
        )
        return Response(InventorySerializer(inventory).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        summary="Update inventory configuration",
        request=InventoryConfigurationSerializer,
        responses={200: InventorySerializer},
    )
    # Update Operation
    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = InventoryConfigurationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        updated = services.update_inventory_configuration(
            inventory=instance,
            low_stock_threshold=data.get("low_stock_threshold"),
            track_inventory=data.get("track_inventory"),
            is_active=data.get("is_active"),
        )
        return Response(InventorySerializer(updated).data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Partially update inventory configuration",
        request=InventoryConfigurationSerializer,
        responses={200: InventorySerializer},
    )
    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    @extend_schema(
        summary="Deactivate an inventory record",
        request=None,
        responses={200: InventorySerializer},
    )
    @action(detail=True, methods=["post"], url_path="deactivate")
    def deactivate(self, request, pk=None):
        instance = self.get_object()
        updated = services.update_inventory_configuration(
            inventory=instance,
            is_active=False,
        )
        return Response(InventorySerializer(updated).data, status=status.HTTP_200_OK)

    @extend_schema(
        summary="Increase stock (Stock In or Return)",
        request=StockInSerializer,
        responses={200: StockMutationResponseSerializer},
    )
    @action(detail=True, methods=["post"], url_path="stock-in")
    def stock_in(self, request, pk=None):
        instance = self.get_object()
        serializer = StockInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        updated_inventory, movement = services.add_stock(
            inventory=instance,
            quantity=data["quantity"],
            movement_type=data.get("movement_type", StockMovement.MovementType.STOCK_IN),
            reason=data.get("reason", ""),
            reference_type=data.get("reference_type", ""),
            reference_id=data.get("reference_id", ""),
            changed_by=request.user,
        )
        return Response(
            {
                "inventory": InventorySerializer(updated_inventory).data,
                "movement": StockMovementSerializer(movement).data,
            },
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        summary="Decrease stock (Stock Out, Damage, or Order Fulfillment)",
        request=StockOutSerializer,
        responses={200: StockMutationResponseSerializer},
    )
    @action(detail=True, methods=["post"], url_path="stock-out")
    def stock_out(self, request, pk=None):
        instance = self.get_object()
        serializer = StockOutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        updated_inventory, movement = services.remove_stock(
            inventory=instance,
            quantity=data["quantity"],
            movement_type=data.get("movement_type", StockMovement.MovementType.STOCK_OUT),
            reason=data.get("reason", ""),
            reference_type=data.get("reference_type", ""),
            reference_id=data.get("reference_id", ""),
            changed_by=request.user,
        )
        return Response(
            {
                "inventory": InventorySerializer(updated_inventory).data,
                "movement": StockMovementSerializer(movement).data,
            },
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        summary="Adjust physical stock quantity to a target count",
        request=StockAdjustmentSerializer,
        responses={200: StockMutationResponseSerializer},
    )
    @action(detail=True, methods=["post"], url_path="adjust-stock")
    def adjust_stock(self, request, pk=None):
        instance = self.get_object()
        serializer = StockAdjustmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        updated_inventory, movement = services.adjust_stock(
            inventory=instance,
            new_quantity=data["new_quantity"],
            reason=data["reason"],
            reference_type=data.get("reference_type", "MANUAL_ADJUSTMENT"),
            reference_id=data.get("reference_id", ""),
            changed_by=request.user,
        )
        return Response(
            {
                "inventory": InventorySerializer(updated_inventory).data,
                "movement": StockMovementSerializer(movement).data,
            },
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        summary="List stock movement audit history for an inventory record",
        parameters=[
            OpenApiParameter(
                "movement_type",
                OpenApiTypes.STR,
                enum=[choice for choice, _ in StockMovement.MovementType.choices],
            )
        ],
        responses={200: StockMovementSerializer(many=True)},
    )
    @action(detail=True, methods=["get"], url_path="movements")
    def movements(self, request, pk=None):
        instance = self.get_object()
        qs = (
            StockMovement.objects.filter(inventory=instance)
            .select_related("changed_by")
            .order_by("-created_at", "-id")
        )
        movement_type = request.query_params.get("movement_type")
        if movement_type:
            normalized = movement_type.strip().upper()
            valid = {choice for choice, _ in StockMovement.MovementType.choices}
            if normalized not in valid:
                raise services.InvalidInventoryInputError(
                    f"Invalid movement_type '{movement_type}'."
                )
            qs = qs.filter(movement_type=normalized)

        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = StockMovementSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        return Response(StockMovementSerializer(qs, many=True).data)

    @extend_schema(
        summary="List stock reservations for an inventory record",
        parameters=[
            OpenApiParameter(
                "status",
                OpenApiTypes.STR,
                enum=[choice for choice, _ in StockReservation.Status.choices],
            )
        ],
        responses={200: StockReservationSerializer(many=True)},
    )
    @action(detail=True, methods=["get"], url_path="reservations")
    def reservations(self, request, pk=None):
        instance = self.get_object()
        qs = StockReservation.objects.filter(inventory=instance).order_by(
            "-created_at", "-id"
        )
        res_status = request.query_params.get("status")
        if res_status:
            normalized = res_status.strip().upper()
            valid = {choice for choice, _ in StockReservation.Status.choices}
            if normalized not in valid:
                raise services.InvalidInventoryInputError(
                    f"Invalid reservation status '{res_status}'."
                )
            qs = qs.filter(status=normalized)

        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = StockReservationSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        return Response(StockReservationSerializer(qs, many=True).data)

    @extend_schema(
        summary="List active tracked inventory records currently at or below low-stock threshold",
        responses={200: InventorySerializer(many=True)},
    )
    @action(detail=False, methods=["get"], url_path="low-stock")
    def low_stock(self, request):
        qs = self.filter_queryset(
            self.get_queryset().filter(
                annotated_stock_status=Inventory.StockStatus.LOW_STOCK
            )
        )
        page = self.paginate_queryset(qs)
        if page is not None:
            return self.get_paginated_response(InventorySerializer(page, many=True).data)
        return Response(InventorySerializer(qs, many=True).data)

    @extend_schema(
        summary="List active tracked inventory records currently out of stock",
        responses={200: InventorySerializer(many=True)},
    )
    @action(detail=False, methods=["get"], url_path="out-of-stock")
    def out_of_stock(self, request):
        qs = self.filter_queryset(
            self.get_queryset().filter(
                annotated_stock_status=Inventory.StockStatus.OUT_OF_STOCK
            )
        )
        page = self.paginate_queryset(qs)
        if page is not None:
            return self.get_paginated_response(InventorySerializer(page, many=True).data)
        return Response(InventorySerializer(qs, many=True).data)


# Public Availability Endpoint
class PublicAvailabilityView(InventoryExceptionMixin, APIView):
    """Public read-only storefront endpoint to check product or variant stock availability."""

    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle, UserRateThrottle]

    @extend_schema(
        summary="Check public stock availability",
        parameters=[
            OpenApiParameter(
                "product_id",
                OpenApiTypes.UUID,
                required=True,
                description="Target product UUID",
            ),
            OpenApiParameter(
                "variant_id",
                OpenApiTypes.UUID,
                required=False,
                description="Optional product variant UUID",
            ),
            OpenApiParameter(
                "quantity",
                OpenApiTypes.INT,
                required=False,
                description="Requested purchase quantity (default 1)",
            ),
        ],
        responses={200: PublicAvailabilityResponseSerializer},
    )
    # GET Handler
    def get(self, request):
        query_serializer = PublicAvailabilityQuerySerializer(data=request.query_params)
        query_serializer.is_valid(raise_exception=True)
        params = query_serializer.validated_data

        availability = services.get_stock_availability(
            product=params["product_id"],
            variant=params.get("variant_id"),
            requested_quantity=params.get("quantity", 1),
        )

        # Mask raw available count when inactive or untracked so internal warehouse stock
        # numbers are not leaked on inactive/untracked storefront items.
        if availability["stock_status"] in (
            Inventory.StockStatus.INACTIVE,
            Inventory.StockStatus.UNTRACKED,
        ):
            public_available = 0
        else:
            public_available = availability["available_quantity"]

        payload = {
            "inventory_id": availability["inventory_id"],
            "product_id": availability["product_id"],
            "variant_id": availability["variant_id"],
            "is_active": availability["is_active"],
            "catalog_active": availability["catalog_active"],
            "track_inventory": availability["track_inventory"],
            "available_quantity": public_available,
            "low_stock_threshold": availability["low_stock_threshold"],
            "stock_status": availability["stock_status"],
            "is_in_stock": availability["is_in_stock"],
            "is_out_of_stock": availability["is_out_of_stock"],
            "is_low_stock": availability["is_low_stock"],
            "is_available": availability["is_available"],
            "requested_quantity": availability["requested_quantity"],
            "can_fulfill": availability["can_fulfill"],
        }
        return Response(payload, status=status.HTTP_200_OK)
