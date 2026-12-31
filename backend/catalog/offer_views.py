"""Thin DRF views for Vendor Offer, Pricing, Admin Moderation, and Customer Catalog APIs (MV-1F.7F).

All business logic, authorization checks, locking, and calculations reside in:
- ``catalog.offer_services``
- ``catalog.offer_pricing``
- ``catalog.admin_offer_services``
- ``catalog.customer_catalog``

Customer marketplace routes remain disabled (404) until
``settings.MARKETPLACE_PUBLIC_CATALOG_ENABLED`` is explicitly enabled.
"""

from __future__ import annotations

import json
from uuid import UUID

from django.conf import settings
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import permissions, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorServiceError,
    VendorValidationError,
)

from . import admin_offer_services as admin_svc
from . import customer_catalog as cust_svc
from . import offer_pricing as pricing_svc
from . import offer_services as offer_svc
from .models import VendorOfferPrice
from .offer_permissions import IsActiveVendorOwnerForOffers, OfferAdminPermission
from .offer_serializers import (
    AdminOfferApproveSerializer,
    AdminOfferHistorySerializer,
    AdminOfferReasonSerializer,
    AdminOfferRejectSerializer,
    AdminOfferSummarySerializer,
    BulkPriceTierReplaceSerializer,
    BulkPriceTierResponseSerializer,
    CustomerOfferSelectSerializer,
    CustomerOfferSerializer,
    CustomerProductDetailSerializer,
    CustomerProductPageSerializer,
    MasterProductDetailSerializer,
    MasterProductSummarySerializer,
    MasterVariantSummarySerializer,
    OfferPriceCreateSerializer,
    OfferPriceHistoryResponseSerializer,
    OfferPriceResponseSerializer,
    OfferPriceUpdateSerializer,
    SelectedCustomerOfferSerializer,
    SellerReviewSummarySerializer,
    VendorOfferActionSerializer,
    VendorOfferCreateSerializer,
    VendorOfferSummarySerializer,
    VendorOfferUpdateSerializer,
)

_ERROR_SCHEMA = {
    "type": "object",
    "properties": {"code": {"type": "string"}, "detail": {"type": "string"}},
}
_STD_ERRORS = {
    400: OpenApiResponse(response=_ERROR_SCHEMA, description="Invalid input or filter."),
    401: OpenApiResponse(response=_ERROR_SCHEMA, description="Authentication required."),
    403: OpenApiResponse(response=_ERROR_SCHEMA, description="Permission denied."),
    404: OpenApiResponse(response=_ERROR_SCHEMA, description="Resource not found or inaccessible."),
    409: OpenApiResponse(response=_ERROR_SCHEMA, description="Lifecycle, duplicate, or pricing conflict."),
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


# Parse Bool Param
def _parse_bool_param(value: str | None, name: str) -> bool | None:
    if value is None or value == "":
        return None
    low = value.strip().lower()
    if low in ("true", "1"):
        return True
    if low in ("false", "0"):
        return False
    raise VendorValidationError(f"Query parameter '{name}' must be a boolean.", code="INVALID_FILTER")


# Parse Int Param
def _parse_int_param(value: str | None, name: str, *, default: int) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise VendorValidationError(f"Query parameter '{name}' must be an integer.", code="INVALID_FILTER") from exc


# Parse UUID Param
def _parse_uuid_param(value: str | None, name: str) -> UUID | None:
    if value is None or value == "":
        return None
    try:
        return UUID(value.strip())
    except ValueError as exc:
        raise VendorValidationError(f"Query parameter '{name}' must be a valid UUID.", code="INVALID_FILTER") from exc


# Marketplace Disabled Response
def _marketplace_disabled_response() -> Response | None:
    if not getattr(settings, "MARKETPLACE_PUBLIC_CATALOG_ENABLED", False):
        return Response(
            {"code": "MARKETPLACE_DISABLED", "detail": "Marketplace catalog is not enabled."},
            status=status.HTTP_404_NOT_FOUND,
        )
    return None


# Offer Pagination
class _OfferPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


# ===========================================================================
# Vendor Master Discovery & Offer Views (/api/v1/vendor/offers/...)
# ===========================================================================


# Vendor Master Search Endpoint
class VendorMasterSearchView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_read"

    @extend_schema(
        tags=["Vendor Offers"],
        summary="Search available master products",
        parameters=[OpenApiParameter("search", str, required=False, description="Name, slug, or master SKU search.")],
        responses={200: MasterProductSummarySerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request):
        try:
            rows = offer_svc.search_available_master_products(
                actor=request.user, search=request.query_params.get("search", ""),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        paginator = _OfferPagination()
        page = paginator.paginate_queryset(list(rows), request, view=self)
        return paginator.get_paginated_response(MasterProductSummarySerializer(page, many=True).data)


# Vendor Master Detail Endpoint
class VendorMasterDetailView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_read"

    @extend_schema(
        tags=["Vendor Offers"],
        summary="Retrieve master product details",
        responses={200: MasterProductDetailSerializer, **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, product_id: UUID):
        try:
            row = offer_svc.get_master_product_details(actor=request.user, product_id=product_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(MasterProductDetailSerializer(row).data)


# Vendor Master Variants Endpoint
class VendorMasterVariantsView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_read"

    @extend_schema(
        tags=["Vendor Offers"],
        summary="List active variants for a master product",
        responses={200: MasterVariantSummarySerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, product_id: UUID):
        try:
            rows = offer_svc.list_available_product_variants(actor=request.user, product_id=product_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(MasterVariantSummarySerializer(rows, many=True).data)


# Vendor Offer List Create Endpoint
class VendorOfferListCreateView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "offers_write" if self.request.method == "POST" else "offers_read"
        return super().get_throttles()

    @extend_schema(
        tags=["Vendor Offers"],
        summary="List authenticated vendor's offers (paginated)",
        responses={200: VendorOfferSummarySerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request):
        try:
            rows = offer_svc.list_vendor_offers(actor=request.user)
        except VendorServiceError as exc:
            return _error_response(exc)
        paginator = _OfferPagination()
        page = paginator.paginate_queryset(list(rows), request, view=self)
        return paginator.get_paginated_response(VendorOfferSummarySerializer(page, many=True).data)

    @extend_schema(
        tags=["Vendor Offers"],
        summary="Create a private vendor offer draft",
        request=VendorOfferCreateSerializer,
        responses={201: VendorOfferSummarySerializer, **_STD_ERRORS},
        examples=[
            OpenApiExample(
                "CreateOffer",
                value={
                    "product_id": "00000000-0000-4000-8000-000000000001",
                    "variant_id": None,
                    "seller_sku": "MY-SKU-001",
                },
                request_only=True,
            )
        ],
    )
    # POST Handler
    def post(self, request):
        serializer = VendorOfferCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            summary = offer_svc.create_vendor_offer(
                actor=request.user,
                product_id=serializer.validated_data["product_id"],
                variant_id=serializer.validated_data.get("variant_id"),
                seller_sku=serializer.validated_data["seller_sku"],
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorOfferSummarySerializer(summary).data, status=status.HTTP_201_CREATED)


# Vendor Offer Detail Endpoint
class VendorOfferDetailView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "offers_write" if self.request.method == "PATCH" else "offers_read"
        return super().get_throttles()

    @extend_schema(
        tags=["Vendor Offers"],
        summary="Retrieve one vendor offer",
        responses={200: VendorOfferSummarySerializer, **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, offer_id: UUID):
        try:
            summary = offer_svc.get_vendor_offer(actor=request.user, offer_id=offer_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorOfferSummarySerializer(summary).data)

    @extend_schema(
        tags=["Vendor Offers"],
        summary="Update editable offer attributes (identity fields are immutable)",
        description="Offer identity is permanent; returns 409 UNSUPPORTED_OFFER_CHANGE.",
        request=VendorOfferUpdateSerializer,
        responses={200: VendorOfferSummarySerializer, **_STD_ERRORS},
    )
    # PATCH Handler
    def patch(self, request, offer_id: UUID):
        serializer = VendorOfferUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            offer_svc.update_vendor_offer(
                actor=request.user, offer_id=offer_id, changes=serializer.validated_data,
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(status=status.HTTP_409_CONFLICT)


# Vendor Offer Lifecycle Endpoint
class _VendorOfferLifecycleView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_write"
    service_fn = None

    def _run(self, request, offer_id: UUID):
        serializer = VendorOfferActionSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            summary = type(self).service_fn(actor=request.user, offer_id=offer_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorOfferSummarySerializer(summary).data)


# Vendor Offer Submit Endpoint
class VendorOfferSubmitView(_VendorOfferLifecycleView):
    service_fn = staticmethod(offer_svc.submit_vendor_offer)

    @extend_schema(
        tags=["Vendor Offers"],
        summary="Submit a DRAFT offer for review",
        request=VendorOfferActionSerializer,
        responses={200: VendorOfferSummarySerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, offer_id: UUID):
        return self._run(request, offer_id)


# Vendor Offer Resubmit Endpoint
class VendorOfferResubmitView(_VendorOfferLifecycleView):
    service_fn = staticmethod(offer_svc.resubmit_vendor_offer)

    @extend_schema(
        tags=["Vendor Offers"],
        summary="Resubmit a REJECTED or WITHDRAWN offer",
        request=VendorOfferActionSerializer,
        responses={200: VendorOfferSummarySerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, offer_id: UUID):
        return self._run(request, offer_id)


# Vendor Offer Withdraw Endpoint
class VendorOfferWithdrawView(_VendorOfferLifecycleView):
    service_fn = staticmethod(offer_svc.withdraw_vendor_offer)

    @extend_schema(
        tags=["Vendor Offers"],
        summary="Withdraw a PENDING_REVIEW submission",
        request=VendorOfferActionSerializer,
        responses={200: VendorOfferSummarySerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, offer_id: UUID):
        return self._run(request, offer_id)


# Vendor Offer Deactivate Endpoint
class VendorOfferDeactivateView(_VendorOfferLifecycleView):
    service_fn = staticmethod(offer_svc.deactivate_vendor_offer)

    @extend_schema(
        tags=["Vendor Offers"],
        summary="Deactivate an APPROVED offer (seller-controlled)",
        request=VendorOfferActionSerializer,
        responses={200: VendorOfferSummarySerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, offer_id: UUID):
        return self._run(request, offer_id)


# Vendor Offer Reactivate Endpoint
class VendorOfferReactivateView(_VendorOfferLifecycleView):
    service_fn = staticmethod(offer_svc.reactivate_vendor_offer)

    @extend_schema(
        tags=["Vendor Offers"],
        summary="Reactivate a seller-deactivated APPROVED offer",
        request=VendorOfferActionSerializer,
        responses={200: VendorOfferSummarySerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, offer_id: UUID):
        return self._run(request, offer_id)


# Vendor Offer History Endpoint
class VendorOfferHistoryView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_read"

    @extend_schema(
        tags=["Vendor Offers"],
        summary="Retrieve seller-safe review history for an offer",
        responses={200: SellerReviewSummarySerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, offer_id: UUID):
        try:
            history = offer_svc.get_vendor_offer_review_history(actor=request.user, offer_id=offer_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(SellerReviewSummarySerializer(history, many=True).data)


# ===========================================================================
# Vendor Offer Pricing Views (/api/v1/vendor/offers/<offer_id>/prices/...)
# ===========================================================================


# Vendor Offer Price List Create Endpoint
class VendorOfferPriceListCreateView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "offers_write" if self.request.method == "POST" else "offers_read"
        return super().get_throttles()

    @extend_schema(
        tags=["Vendor Offer Pricing"],
        summary="List prices for an authorized vendor offer",
        parameters=[
            OpenApiParameter("currency", str, required=False, description="ISO 4217 currency code."),
            OpenApiParameter("include_inactive", bool, required=False, description="Include inactive prices."),
        ],
        responses={200: OfferPriceResponseSerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, offer_id: UUID):
        try:
            membership = request._vendor_membership
            # Validate offer belongs to owner before querying list.
            offer_svc.get_vendor_offer(actor=request.user, offer_id=offer_id)
            include_inactive = _parse_bool_param(request.query_params.get("include_inactive"), "include_inactive") or False
            currency = request.query_params.get("currency")
            qs = (
                VendorOfferPrice.objects.filter(offer_id=offer_id, offer__vendor_id=membership.vendor_id)
                .select_related("tax_rate")
                .prefetch_related("bulk_tiers")
                .order_by("-is_active", "currency", "-updated_at")
            )
            if currency:
                qs = qs.filter(currency=currency.strip().upper())
            if not include_inactive:
                qs = qs.filter(is_active=True)
            dtos = [pricing_svc._to_price_dto(row, vendor_id=membership.vendor_id) for row in qs]
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferPriceResponseSerializer(dtos, many=True).data)

    @extend_schema(
        tags=["Vendor Offer Pricing"],
        summary="Create an offer price (Decimal monetary strings, explicit ISO 4217 currency)",
        request=OfferPriceCreateSerializer,
        responses={201: OfferPriceResponseSerializer, **_STD_ERRORS},
        examples=[
            OpenApiExample(
                "CreateOfferPrice",
                value={"currency": "USD", "mrp": "120.00", "selling_price": "99.00", "is_tax_inclusive": True},
                request_only=True,
            )
        ],
    )
    # POST Handler
    def post(self, request, offer_id: UUID):
        serializer = OfferPriceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            dto = pricing_svc.create_offer_price(
                actor=request.user,
                offer_id=offer_id,
                currency=d["currency"],
                mrp=d["mrp"],
                selling_price=d["selling_price"],
                tax_rate_id=d.get("tax_rate_id"),
                is_tax_inclusive=d.get("is_tax_inclusive"),
                effective_from=d.get("effective_from"),
                effective_until=d.get("effective_until"),
                is_active=d.get("is_active", True),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferPriceResponseSerializer(dto).data, status=status.HTTP_201_CREATED)


# Vendor Offer Price Detail Endpoint
class VendorOfferPriceDetailView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "offers_write" if self.request.method == "PATCH" else "offers_read"
        return super().get_throttles()

    @extend_schema(
        tags=["Vendor Offer Pricing"],
        summary="Retrieve a single offer price",
        responses={200: OfferPriceResponseSerializer, **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, offer_id: UUID, price_id: UUID):
        try:
            dto = pricing_svc.get_offer_price(
                actor=request.user, offer_id=offer_id, offer_price_id=price_id, include_inactive=True,
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferPriceResponseSerializer(dto).data)

    @extend_schema(
        tags=["Vendor Offer Pricing"],
        summary="Update mutable fields on an offer price",
        request=OfferPriceUpdateSerializer,
        responses={200: OfferPriceResponseSerializer, **_STD_ERRORS},
    )
    # PATCH Handler
    def patch(self, request, offer_id: UUID, price_id: UUID):
        serializer = OfferPriceUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        kwargs = {k: d[k] for k in ("mrp", "selling_price", "tax_rate_id", "is_tax_inclusive", "effective_from", "effective_until") if k in d}
        try:
            dto = pricing_svc.update_offer_price(actor=request.user, offer_id=offer_id, offer_price_id=price_id, **kwargs)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferPriceResponseSerializer(dto).data)


# Vendor Offer Price Activate Endpoint
class VendorOfferPriceActivateView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_write"

    @extend_schema(
        tags=["Vendor Offer Pricing"],
        summary="Activate an offer price",
        request=VendorOfferActionSerializer,
        responses={200: OfferPriceResponseSerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, offer_id: UUID, price_id: UUID):
        serializer = VendorOfferActionSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            dto = pricing_svc.activate_offer_price(actor=request.user, offer_id=offer_id, offer_price_id=price_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferPriceResponseSerializer(dto).data)


# Vendor Offer Price Deactivate Endpoint
class VendorOfferPriceDeactivateView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_write"

    @extend_schema(
        tags=["Vendor Offer Pricing"],
        summary="Deactivate an offer price",
        request=VendorOfferActionSerializer,
        responses={200: OfferPriceResponseSerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, offer_id: UUID, price_id: UUID):
        serializer = VendorOfferActionSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            dto = pricing_svc.deactivate_offer_price(actor=request.user, offer_id=offer_id, offer_price_id=price_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferPriceResponseSerializer(dto).data)


# Vendor Offer Bulk Tiers Endpoint
class VendorOfferBulkTiersView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "offers_write" if self.request.method == "PUT" else "offers_read"
        return super().get_throttles()

    @extend_schema(
        tags=["Vendor Offer Pricing"],
        summary="Retrieve bulk pricing tiers for an offer price",
        responses={200: BulkPriceTierResponseSerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, offer_id: UUID, price_id: UUID):
        try:
            dto = pricing_svc.get_offer_price(
                actor=request.user, offer_id=offer_id, offer_price_id=price_id, include_inactive=True,
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(BulkPriceTierResponseSerializer(dto.bulk_tiers, many=True).data)

    @extend_schema(
        tags=["Vendor Offer Pricing"],
        summary="Atomically replace active bulk pricing tiers",
        request=BulkPriceTierReplaceSerializer,
        responses={200: OfferPriceResponseSerializer, **_STD_ERRORS},
    )
    # PUT Handler
    def put(self, request, offer_id: UUID, price_id: UUID):
        serializer = BulkPriceTierReplaceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            dto = pricing_svc.set_offer_bulk_price_tiers(
                actor=request.user,
                offer_id=offer_id,
                offer_price_id=price_id,
                tiers=serializer.validated_data["tiers"],
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferPriceResponseSerializer(dto).data)


# Vendor Offer Price History Endpoint
class VendorOfferPriceHistoryView(APIView):
    permission_classes = [IsActiveVendorOwnerForOffers]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_read"

    @extend_schema(
        tags=["Vendor Offer Pricing"],
        summary="Retrieve append-only price history for an offer",
        parameters=[OpenApiParameter("currency", str, required=False, description="Optional ISO 4217 filter.")],
        responses={200: OfferPriceHistoryResponseSerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, offer_id: UUID):
        try:
            history = pricing_svc.get_offer_price_history(
                actor=request.user, offer_id=offer_id, currency=request.query_params.get("currency"),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(OfferPriceHistoryResponseSerializer(history, many=True).data)


# ===========================================================================
# Administrative Offer Moderation Views (/api/v1/admin/offers/...)
# ===========================================================================


# Admin Offer List Endpoint
class AdminOfferListView(APIView):
    permission_classes = [OfferAdminPermission]
    required_permissions = (offer_svc.VIEW_OFFERS,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_admin"

    @extend_schema(
        tags=["Admin Offer Moderation"],
        summary="List vendor offers (filterable; excludes conflicted memberships)",
        parameters=[
            OpenApiParameter("status", str, required=False),
            OpenApiParameter("vendor_id", UUID, required=False),
            OpenApiParameter("product_id", UUID, required=False),
            OpenApiParameter("variant_id", UUID, required=False),
            OpenApiParameter("seller_disabled", bool, required=False),
            OpenApiParameter("admin_suspended", bool, required=False),
        ],
        responses={200: AdminOfferSummarySerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request):
        try:
            rows = admin_svc.list_admin_offers(
                actor=request.user,
                status=request.query_params.get("status") or None,
                vendor_id=_parse_uuid_param(request.query_params.get("vendor_id"), "vendor_id"),
                product_id=_parse_uuid_param(request.query_params.get("product_id"), "product_id"),
                variant_id=_parse_uuid_param(request.query_params.get("variant_id"), "variant_id"),
                seller_disabled=_parse_bool_param(request.query_params.get("seller_disabled"), "seller_disabled"),
                admin_suspended=_parse_bool_param(request.query_params.get("admin_suspended"), "admin_suspended"),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        paginator = _OfferPagination()
        page = paginator.paginate_queryset(list(rows), request, view=self)
        return paginator.get_paginated_response(AdminOfferSummarySerializer(page, many=True).data)


# Admin Pending Offer Queue Endpoint
class AdminPendingOfferQueueView(APIView):
    permission_classes = [OfferAdminPermission]
    required_permissions = (offer_svc.VIEW_OFFERS,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_admin"

    @extend_schema(
        tags=["Admin Offer Moderation"],
        summary="List offers awaiting review (oldest submission first)",
        parameters=[
            OpenApiParameter("vendor_id", UUID, required=False),
            OpenApiParameter("product_id", UUID, required=False),
            OpenApiParameter("variant_id", UUID, required=False),
        ],
        responses={200: AdminOfferSummarySerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request):
        try:
            rows = admin_svc.list_pending_offers(
                actor=request.user,
                vendor_id=_parse_uuid_param(request.query_params.get("vendor_id"), "vendor_id"),
                product_id=_parse_uuid_param(request.query_params.get("product_id"), "product_id"),
                variant_id=_parse_uuid_param(request.query_params.get("variant_id"), "variant_id"),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        paginator = _OfferPagination()
        page = paginator.paginate_queryset(list(rows), request, view=self)
        return paginator.get_paginated_response(AdminOfferSummarySerializer(page, many=True).data)


# Admin Offer Detail Endpoint
class AdminOfferDetailView(APIView):
    permission_classes = [OfferAdminPermission]
    required_permissions = (offer_svc.VIEW_OFFERS,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_admin"

    @extend_schema(
        tags=["Admin Offer Moderation"],
        summary="Retrieve administrative offer details",
        responses={200: AdminOfferSummarySerializer, **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, offer_id: UUID):
        try:
            summary = admin_svc.get_admin_offer(actor=request.user, offer_id=offer_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(AdminOfferSummarySerializer(summary).data)


# Admin Offer History Endpoint
class AdminOfferHistoryView(APIView):
    permission_classes = [OfferAdminPermission]
    required_permissions = (offer_svc.VIEW_OFFER_HISTORY,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_admin"

    @extend_schema(
        tags=["Admin Offer Moderation"],
        summary="Retrieve full review and lifecycle event history",
        responses={200: AdminOfferHistorySerializer, **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, offer_id: UUID):
        try:
            history = admin_svc.get_admin_offer_history(actor=request.user, offer_id=offer_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(AdminOfferHistorySerializer(history).data)


# Admin Offer Approve Endpoint
class AdminOfferApproveView(APIView):
    permission_classes = [OfferAdminPermission]
    required_permissions = (offer_svc.APPROVE_OFFER,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_admin"

    @extend_schema(
        tags=["Admin Offer Moderation"],
        summary="Approve a pending vendor offer (does not publish)",
        request=AdminOfferApproveSerializer,
        responses={200: AdminOfferSummarySerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, offer_id: UUID):
        serializer = AdminOfferApproveSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            summary = admin_svc.approve_vendor_offer(
                actor=request.user,
                offer_id=offer_id,
                review_id=serializer.validated_data.get("review_id"),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(AdminOfferSummarySerializer(summary).data)


# Admin Offer Reject Endpoint
class AdminOfferRejectView(APIView):
    permission_classes = [OfferAdminPermission]
    required_permissions = (offer_svc.REJECT_OFFER,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_admin"

    @extend_schema(
        tags=["Admin Offer Moderation"],
        summary="Reject a pending vendor offer (mandatory reason)",
        request=AdminOfferRejectSerializer,
        responses={200: AdminOfferSummarySerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, offer_id: UUID):
        serializer = AdminOfferRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            summary = admin_svc.reject_vendor_offer(
                actor=request.user,
                offer_id=offer_id,
                rejection_reason=serializer.validated_data["rejection_reason"],
                review_id=serializer.validated_data.get("review_id"),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(AdminOfferSummarySerializer(summary).data)


# Admin Offer Suspend Endpoint
class AdminOfferSuspendView(APIView):
    permission_classes = [OfferAdminPermission]
    required_permissions = (offer_svc.SUSPEND_OFFER,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_admin"

    @extend_schema(
        tags=["Admin Offer Moderation"],
        summary="Administratively suspend an offer (mandatory reason)",
        request=AdminOfferReasonSerializer,
        responses={200: AdminOfferSummarySerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, offer_id: UUID):
        serializer = AdminOfferReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            summary = admin_svc.suspend_vendor_offer(
                actor=request.user, offer_id=offer_id, reason=serializer.validated_data["reason"],
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(AdminOfferSummarySerializer(summary).data)


# Admin Offer Unsuspend Endpoint
class AdminOfferUnsuspendView(APIView):
    permission_classes = [OfferAdminPermission]
    required_permissions = (offer_svc.UNSUSPEND_OFFER,)
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "offers_admin"

    @extend_schema(
        tags=["Admin Offer Moderation"],
        summary="Lift administrative suspension (mandatory reason; preserves seller availability)",
        request=AdminOfferReasonSerializer,
        responses={200: AdminOfferSummarySerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request, offer_id: UUID):
        serializer = AdminOfferReasonSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            summary = admin_svc.unsuspend_vendor_offer(
                actor=request.user, offer_id=offer_id, reason=serializer.validated_data["reason"],
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(AdminOfferSummarySerializer(summary).data)


# ===========================================================================
# Customer Marketplace Catalog Views (/api/v1/catalog/marketplace/...)
# Feature-gated OFF by default (MARKETPLACE_PUBLIC_CATALOG_ENABLED=False).
# ===========================================================================


# Marketplace Product List Endpoint
class MarketplaceProductListView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "marketplace_read"

    @extend_schema(
        operation_id="marketplace_products_list",
        tags=["Marketplace Catalog"],
        summary="Discover deduplicated master products with eligible marketplace offers",
        description="Disabled (404) until MARKETPLACE_PUBLIC_CATALOG_ENABLED is enabled.",
        parameters=[
            OpenApiParameter("currency", str, required=True, description="ISO 4217 currency code."),
            OpenApiParameter("category_id", UUID, required=False),
            OpenApiParameter("brand_id", UUID, required=False),
            OpenApiParameter("search", str, required=False),
            OpenApiParameter("attributes", str, required=False, description="JSON object for attribute filtering."),
            OpenApiParameter("min_price", str, required=False),
            OpenApiParameter("max_price", str, required=False),
            OpenApiParameter("sort", str, required=False, description="name | price_asc | price_desc | newest"),
            OpenApiParameter("quantity", int, required=False),
            OpenApiParameter("page", int, required=False),
            OpenApiParameter("page_size", int, required=False),
        ],
        responses={200: CustomerProductPageSerializer, **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request):
        disabled = _marketplace_disabled_response()
        if disabled is not None:
            return disabled
        try:
            raw_attrs = request.query_params.get("attributes")
            attrs = None
            if raw_attrs:
                try:
                    attrs = json.loads(raw_attrs)
                except ValueError as exc:
                    raise VendorValidationError("attributes must be valid JSON.", code="INVALID_ATTRIBUTES") from exc
            page = cust_svc.list_customer_products(
                currency=request.query_params.get("currency", ""),
                category_id=_parse_uuid_param(request.query_params.get("category_id"), "category_id"),
                brand_id=_parse_uuid_param(request.query_params.get("brand_id"), "brand_id"),
                search=request.query_params.get("search", ""),
                attributes=attrs,
                min_price=request.query_params.get("min_price") or None,
                max_price=request.query_params.get("max_price") or None,
                sort=request.query_params.get("sort", "name"),
                quantity=_parse_int_param(request.query_params.get("quantity"), "quantity", default=1),
                page=_parse_int_param(request.query_params.get("page"), "page", default=1),
                page_size=_parse_int_param(request.query_params.get("page_size"), "page_size", default=20),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(CustomerProductPageSerializer(page).data)


# Marketplace Product Detail Endpoint
class MarketplaceProductDetailView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "marketplace_read"

    @extend_schema(
        operation_id="marketplace_products_detail",
        tags=["Marketplace Catalog"],
        summary="Public master product detail with eligible variants and seller offers",
        parameters=[
            OpenApiParameter("currency", str, required=True),
            OpenApiParameter("variant_id", UUID, required=False),
            OpenApiParameter("quantity", int, required=False),
        ],
        responses={200: CustomerProductDetailSerializer, **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, product_id: UUID):
        disabled = _marketplace_disabled_response()
        if disabled is not None:
            return disabled
        try:
            detail = cust_svc.get_customer_product_detail(
                product_id=product_id,
                currency=request.query_params.get("currency", ""),
                variant_id=_parse_uuid_param(request.query_params.get("variant_id"), "variant_id"),
                quantity=_parse_int_param(request.query_params.get("quantity"), "quantity", default=1),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(CustomerProductDetailSerializer(detail).data)


# Marketplace Product Offers Endpoint
class MarketplaceProductOffersView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "marketplace_read"

    @extend_schema(
        tags=["Marketplace Catalog"],
        summary="List eligible seller offers for a product or exact variant",
        parameters=[
            OpenApiParameter("currency", str, required=True),
            OpenApiParameter("variant_id", UUID, required=False),
            OpenApiParameter("quantity", int, required=False),
        ],
        responses={200: CustomerOfferSerializer(many=True), **_STD_ERRORS},
    )
    # GET Handler
    def get(self, request, product_id: UUID):
        disabled = _marketplace_disabled_response()
        if disabled is not None:
            return disabled
        try:
            offers = cust_svc.get_eligible_offers_for_product(
                product_id=product_id,
                currency=request.query_params.get("currency", ""),
                variant_id=_parse_uuid_param(request.query_params.get("variant_id"), "variant_id"),
                quantity=_parse_int_param(request.query_params.get("quantity"), "quantity", default=1),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(CustomerOfferSerializer(offers, many=True).data)


# Marketplace Offer Select Endpoint
class MarketplaceOfferSelectView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "marketplace_read"

    @extend_schema(
        tags=["Marketplace Catalog"],
        summary="Validate and resolve a specific customer-selected offer (no cart/stock side effects)",
        request=CustomerOfferSelectSerializer,
        responses={200: SelectedCustomerOfferSerializer, **_STD_ERRORS},
    )
    # POST Handler
    def post(self, request):
        disabled = _marketplace_disabled_response()
        if disabled is not None:
            return disabled
        serializer = CustomerOfferSelectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            selected = cust_svc.select_customer_offer(
                offer_id=d["offer_id"],
                product_id=d["product_id"],
                variant_id=d.get("variant_id"),
                currency=d["currency"],
                quantity=d.get("quantity", 1),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(SelectedCustomerOfferSerializer(selected).data)
