"""Thin DRF views for Marketplace Coupon & Promotion REST APIs (MV-1F.14B).

Three strictly separated surfaces:
1. Customer: ``/api/v1/promotions/marketplace/`` (preview only, feature-gated)
2. Vendor:   ``/api/v1/vendor/coupons/`` (active OWNER only, feature-gated)
3. Admin:    ``/api/v1/admin/promotions/marketplace/`` (gate-independent, explicit RBAC)

No DELETE routes, no public redemption mutation routes, no checkout/order/payment
discount application, and no raw DB error exposure.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from django.db import DatabaseError
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import exceptions, status
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from cart.permissions import IsActiveCustomer
from promotions import services as ps
from promotions.marketplace_permissions import (
    HasMarketplacePromotionAdminPermission,
    IsActiveVendorCouponOwner,
    marketplace_promotions_disabled_response,
)
from promotions.marketplace_serializers import (
    AdminCouponCreateInputSerializer,
    AdminCouponListSerializer,
    AdminCouponRedemptionListSerializer,
    AdminCouponSerializer,
    CouponUpdateInputSerializer,
    CustomerCouponPreviewInputSerializer,
    CustomerCouponPreviewResponseSerializer,
    EmptyPromoActionSerializer,
    PromotionErrorSerializer,
    PublicOfferListSerializer,
    PublicOfferSerializer,
    VendorCouponCreateInputSerializer,
    VendorCouponListSerializer,
    VendorCouponSerializer,
    VendorCouponSummarySerializer,
)
from promotions.models import (
    Coupon,
    CouponRedemption,
    CouponRedemptionStatus,
    DiscountType,
    PromotionFundingSource,
    PromotionOwnerType,
)
from vendors.models import Vendor, VendorStatus

_ERR_MAP = {
    "authentication_required": (status.HTTP_401_UNAUTHORIZED, "Authentication required."),
    "inactive_customer": (status.HTTP_403_FORBIDDEN, "Active customer account required."),
    "access_denied": (status.HTTP_403_FORBIDDEN, "Access denied."),
    "owner_required": (status.HTTP_403_FORBIDDEN, "Active vendor owner membership required."),
    "vendor_not_active": (status.HTTP_403_FORBIDDEN, "Suspended or inactive vendor cannot manage coupons."),
    "not_found": (status.HTTP_404_NOT_FOUND, "Coupon not found."),
    "coupon_not_found": (status.HTTP_404_NOT_FOUND, "Coupon not found."),
    "offer_not_found": (status.HTTP_404_NOT_FOUND, "Public offer not found."),
    "invalid_identifier": (status.HTTP_400_BAD_REQUEST, "Invalid identifier or filter."),
    "invalid_coupon_code": (status.HTTP_400_BAD_REQUEST, "Invalid coupon code."),
    "invalid_amount": (status.HTTP_400_BAD_REQUEST, "Invalid monetary value."),
    "invalid_currency": (status.HTTP_400_BAD_REQUEST, "Invalid ISO 4217 currency code."),
    "invalid_ownership": (status.HTTP_400_BAD_REQUEST, "Invalid coupon ownership."),
    "invalid_funding": (status.HTTP_400_BAD_REQUEST, "Unsupported coupon funding source."),
    "invalid_coupon": (status.HTTP_400_BAD_REQUEST, "Invalid coupon configuration."),
    "invalid_filter": (status.HTTP_400_BAD_REQUEST, "Invalid filter value."),
    "invalid_pagination": (status.HTTP_400_BAD_REQUEST, "Invalid pagination parameters."),
    "immutable_field": (status.HTTP_400_BAD_REQUEST, "Protected coupon fields cannot be modified."),
    "coupon_conflict": (status.HTTP_409_CONFLICT, "Duplicate or conflicting coupon configuration."),
    "stacking_not_supported": (status.HTTP_409_CONFLICT, "Multiple coupon stacking is not approved."),
    "free_shipping_policy_unresolved": (status.HTTP_409_CONFLICT, "Free shipping policy is not yet approved."),
    "first_order_policy_unresolved": (status.HTTP_409_CONFLICT, "First-order eligibility policy is not yet approved."),
    "coupon_checkout_integration_disabled": (status.HTTP_409_CONFLICT, "Checkout coupon integration is disabled."),
    "empty_cart": (status.HTTP_409_CONFLICT, "Marketplace cart is empty."),
    "unavailable_items": (status.HTTP_409_CONFLICT, "Cart contains unavailable items."),
}

_PREVIEW_SOFT_REASONS = frozenset({
    "coupon_not_found",
    "coupon_inactive",
    "coupon_not_started",
    "coupon_expired",
    "currency_mismatch",
    "vendor_not_active",
    "global_usage_limit_exceeded",
    "customer_usage_limit_exceeded",
    "no_eligible_items",
    "min_purchase_not_met",
    "free_shipping_policy_unresolved",
    "first_order_policy_unresolved",
})

_OPENAPI_ERRORS = {
    code: OpenApiResponse(PromotionErrorSerializer, description=desc)
    for code, desc in {
        400: "Invalid input, filter, or rejected protected field.",
        401: "Authentication required.",
        403: "Insufficient role/permission or suspended vendor.",
        404: "Feature disabled or coupon not found.",
        409: "Conflict or unresolved promotion policy.",
        429: "Rate limit exceeded.",
        503: "Promotions service temporarily unavailable.",
    }.items()
}

_COUPON_ID = OpenApiParameter("coupon_id", OpenApiTypes.UUID, OpenApiParameter.PATH, required=True)
_EFFECTIVE_STATUS_VALUES = ("ACTIVE", "SCHEDULED", "EXPIRED", "INACTIVE")
_ALLOWED_ORDERING = (
    "created_at", "-created_at",
    "starts_at", "-starts_at",
    "ends_at", "-ends_at",
    "code", "-code",
    "discount_value", "-discount_value",
)
_VENDOR_LIST_PARAMS = [
    OpenApiParameter("code", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("search", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("currency", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("is_active", OpenApiTypes.BOOL, OpenApiParameter.QUERY),
    OpenApiParameter("effective_status", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=list(_EFFECTIVE_STATUS_VALUES)),
    OpenApiParameter("discount_type", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=DiscountType.values),
    OpenApiParameter("valid_from", OpenApiTypes.DATE, OpenApiParameter.QUERY),
    OpenApiParameter("valid_to", OpenApiTypes.DATE, OpenApiParameter.QUERY),
    OpenApiParameter("expired", OpenApiTypes.BOOL, OpenApiParameter.QUERY),
    OpenApiParameter("ordering", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=list(_ALLOWED_ORDERING)),
    OpenApiParameter("page", OpenApiTypes.INT, OpenApiParameter.QUERY),
    OpenApiParameter("page_size", OpenApiTypes.INT, OpenApiParameter.QUERY),
]
_ADMIN_LIST_PARAMS = _VENDOR_LIST_PARAMS + [
    OpenApiParameter("owner_type", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=PromotionOwnerType.values),
    OpenApiParameter("vendor_id", OpenApiTypes.UUID, OpenApiParameter.QUERY),
    OpenApiParameter("funding_source", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=PromotionFundingSource.values),
]
_REDEMPTION_LIST_PARAMS = [
    OpenApiParameter("status", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=CouponRedemptionStatus.values),
    OpenApiParameter("page", OpenApiTypes.INT, OpenApiParameter.QUERY),
    OpenApiParameter("page_size", OpenApiTypes.INT, OpenApiParameter.QUERY),
]


def _fail(http_status: int, code: str, detail: str) -> Response:
    return Response({"error_code": code, "detail": detail}, status=http_status)


# Parse Bool
def _parse_bool(raw: str | None) -> bool | None:
    if raw is None or raw == "":
        return None
    norm = str(raw).strip().lower()
    if norm in ("true", "1"):
        return True
    if norm in ("false", "0"):
        return False
    raise ps.PromotionError("Invalid boolean filter.", code="invalid_filter")


# Parse Date
def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw).strip())
    except ValueError as exc:
        raise ps.PromotionError("Invalid date filter.", code="invalid_filter") from exc


# Parse UUID
def _parse_uuid(raw: str | None) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(str(raw).strip())
    except ValueError as exc:
        raise ps.PromotionError("Invalid identifier.", code="invalid_identifier") from exc


# Parse Pagination
def _parse_pagination(params) -> tuple[int, int]:
    try:
        page = int(params.get("page", "1"))
        page_size = int(params.get("page_size", "20"))
    except (TypeError, ValueError) as exc:
        raise ps.PromotionError("Invalid pagination parameters.", code="invalid_pagination") from exc
    if page < 1 or not (1 <= page_size <= 50):
        raise ps.PromotionError("Invalid pagination parameters.", code="invalid_pagination")
    return page, page_size


# Apply Coupon Filters
def _apply_coupon_filters(qs, params, *, allow_admin: bool = False):
    allowed = {
        "code", "search", "currency", "is_active", "effective_status",
        "discount_type", "valid_from", "valid_to", "expired", "ordering",
        "page", "page_size",
    }
    if allow_admin:
        allowed |= {"owner_type", "vendor_id", "funding_source"}
    if set(params.keys()) - allowed:
        raise ps.PromotionError("Unsupported query parameter.", code="invalid_filter")
    now = timezone.now()
    if params.get("code"):
        qs = qs.filter(code=params["code"].strip().upper())
    search = (params.get("search") or "").strip()
    if search:
        qs = qs.filter(Q(code__icontains=search) | Q(name__icontains=search))
    curr = (params.get("currency") or "").strip().upper()
    if curr:
        if len(curr) != 3 or not curr.isalpha():
            raise ps.PromotionError("Invalid currency filter.", code="invalid_currency")
        qs = qs.filter(currency=curr)
    is_act = _parse_bool(params.get("is_active"))
    if is_act is not None:
        qs = qs.filter(is_active=is_act)
    eff = (params.get("effective_status") or "").strip().upper()
    if eff:
        if eff not in _EFFECTIVE_STATUS_VALUES:
            raise ps.PromotionError("Invalid effective_status filter.", code="invalid_filter")
        not_expired = Q(ends_at__isnull=True) | Q(ends_at__gt=now)
        if eff == "EXPIRED":
            qs = qs.filter(ends_at__isnull=False, ends_at__lte=now)
        elif eff == "INACTIVE":
            qs = qs.filter(Q(is_active=False) & not_expired)
        elif eff == "SCHEDULED":
            qs = qs.filter(Q(is_active=True, starts_at__gt=now) & not_expired)
        else:
            qs = qs.filter(Q(is_active=True, starts_at__lte=now) & not_expired)
    dt = params.get("discount_type")
    if dt:
        if dt not in DiscountType.values:
            raise ps.PromotionError("Invalid discount_type filter.", code="invalid_filter")
        qs = qs.filter(discount_type=dt)
    v_from = _parse_date(params.get("valid_from"))
    if v_from:
        qs = qs.filter(starts_at__date__gte=v_from)
    v_to = _parse_date(params.get("valid_to"))
    if v_to:
        qs = qs.filter(Q(ends_at__isnull=True) | Q(ends_at__date__lte=v_to))
    expired = _parse_bool(params.get("expired"))
    if expired is not None:
        qs = qs.filter(ends_at__isnull=False, ends_at__lte=now) if expired else qs.filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
    if allow_admin:
        ot = params.get("owner_type")
        if ot:
            if ot not in PromotionOwnerType.values:
                raise ps.PromotionError("Invalid owner_type filter.", code="invalid_filter")
            qs = qs.filter(owner_type=ot)
        fs = params.get("funding_source")
        if fs:
            if fs not in PromotionFundingSource.values:
                raise ps.PromotionError("Invalid funding_source filter.", code="invalid_filter")
            qs = qs.filter(funding_source=fs)
        vid = _parse_uuid(params.get("vendor_id"))
        if vid:
            qs = qs.filter(vendor_id=vid)
    ordering = (params.get("ordering") or "-created_at").strip()
    if ordering not in _ALLOWED_ORDERING:
        raise ps.PromotionError("Invalid ordering filter.", code="invalid_filter")
    return qs.order_by(ordering, "-id")


# Serialize Coupon
def _serialize_coupon(
    coupon: Coupon,
    *,
    include_admin: bool = False,
    vendor_status: str | None = None,
    now=None,
) -> dict:
    ts = now or timezone.now()
    eff_vendor_status = VendorStatus.ACTIVE if include_admin else vendor_status
    data = {
        "id": coupon.pk,
        "code": coupon.code,
        "name": coupon.name,
        "description": coupon.description,
        "owner_type": coupon.owner_type,
        "funding_source": coupon.funding_source,
        "discount_type": coupon.discount_type,
        "discount_value": coupon.discount_value,
        "currency": coupon.currency,
        "min_purchase_amount": coupon.min_purchase_amount,
        "max_discount_amount": coupon.max_discount_amount,
        "starts_at": coupon.starts_at,
        "ends_at": coupon.ends_at,
        "is_active": coupon.is_active,
        "is_public": coupon.is_public,
        "public_terms": coupon.public_terms,
        "effective_status": ps.compute_coupon_effective_status(coupon, now=ts),
        "allowed_actions": ps.compute_vendor_coupon_allowed_actions(coupon, vendor_status=eff_vendor_status, now=ts),
        "global_usage_limit": coupon.global_usage_limit,
        "per_customer_usage_limit": coupon.per_customer_usage_limit,
        "first_order_only": coupon.first_order_only,
        "target_product_ids": list(coupon.target_products.values_list("pk", flat=True)),
        "target_category_ids": list(coupon.target_categories.values_list("pk", flat=True)),
        "created_at": coupon.created_at,
        "updated_at": coupon.updated_at,
    }
    if include_admin:
        data["vendor_id"] = coupon.vendor_id
        data["created_by_id"] = coupon.created_by_id
    return data


# Serialize Redemption
def _serialize_redemption(r: CouponRedemption) -> dict:
    return {
        "id": r.pk,
        "coupon_id": r.coupon_id,
        "customer_id": r.customer_id,
        "checkout_session_id": r.checkout_session_id,
        "order_id": r.order_id,
        "status": r.status,
        "currency": r.currency,
        "discount_amount": r.discount_amount,
        "funding_source": r.funding_source,
        "reserved_at": r.reserved_at,
        "expires_at": r.expires_at,
        "redeemed_at": r.redeemed_at,
        "released_at": r.released_at,
        "release_reason": r.release_reason,
    }


# Base Promo Endpoint
class _BasePromoView(APIView):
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
        except ps.PromotionError as exc:
            http_status, detail = _ERR_MAP.get(exc.code, (status.HTTP_400_BAD_REQUEST, "Promotion request failed."))
            return _fail(http_status, exc.code, detail)
        except exceptions.ValidationError as exc:
            return Response({"error_code": "invalid_input", "detail": exc.detail}, status=status.HTTP_400_BAD_REQUEST)
        except DatabaseError:
            return _fail(status.HTTP_503_SERVICE_UNAVAILABLE, "service_unavailable", "Promotions service temporarily unavailable.")

    def _validate(self, serializer_cls, data):
        ser = serializer_cls(data=data)
        ser.is_valid(raise_exception=True)
        return ser.validated_data


# ---------------------------------------------------------------------------
# 1. Customer Public Offer Discovery & Coupon Preview APIs (feature-gated)
# ---------------------------------------------------------------------------

_PUBLIC_OFFER_LIST_PARAMS = [
    OpenApiParameter("search", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("scope", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=PromotionOwnerType.values),
    OpenApiParameter("vendor_id", OpenApiTypes.UUID, OpenApiParameter.QUERY),
    OpenApiParameter("vendor_slug", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("category_id", OpenApiTypes.UUID, OpenApiParameter.QUERY),
    OpenApiParameter("product_id", OpenApiTypes.UUID, OpenApiParameter.QUERY),
    OpenApiParameter(
        "discount_type",
        OpenApiTypes.STR,
        OpenApiParameter.QUERY,
        enum=[DiscountType.PERCENTAGE, DiscountType.FIXED_AMOUNT],
    ),
    OpenApiParameter("currency", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter(
        "ordering",
        OpenApiTypes.STR,
        OpenApiParameter.QUERY,
        enum=[
            "starts_at", "-starts_at",
            "ends_at", "-ends_at",
            "discount_value", "-discount_value",
            "code", "-code",
        ],
    ),
    OpenApiParameter("page", OpenApiTypes.INT, OpenApiParameter.QUERY),
    OpenApiParameter("page_size", OpenApiTypes.INT, OpenApiParameter.QUERY),
]
_PUBLIC_OFFER_CODE = OpenApiParameter("code", OpenApiTypes.STR, OpenApiParameter.PATH, required=True)
_ALLOWED_PUBLIC_OFFER_QUERY = frozenset({
    "search", "scope", "vendor_id", "vendor_slug", "category_id", "product_id",
    "discount_type", "currency", "ordering", "page", "page_size",
})


# Public Offer List Endpoint
class PublicOfferListView(_BasePromoView):
    """Publicly discoverable, active, published marketplace offers (read-only)."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "mkt_promotions_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="marketplace_public_offers_list",
        tags=["Marketplace Promotions (Public)"],
        parameters=_PUBLIC_OFFER_LIST_PARAMS,
        responses={200: PublicOfferListSerializer, **_OPENAPI_ERRORS},
        description=(
            "List active, published, non-expired, non-private platform and active-vendor offers. "
            "Excludes inactive, unpublished/private, scheduled, expired, suspended-vendor, "
            "customer-specific (`first_order_only`), policy-unresolved (`FREE_SHIPPING`), and "
            "globally exhausted coupons. Discovery only — always returns `discovery_only=true`, "
            "`tax_policy_resolved=false`, and `checkout_application_enabled=false`. "
            "Feature-gated (404 when marketplace promotions are disabled)."
        ),
    )
    # GET Handler
    def get(self, request):
        if (blocked := marketplace_promotions_disabled_response()) is not None:
            return blocked

        def _op():
            query = request.query_params
            if any(len(values) != 1 for _, values in query.lists()):
                raise ps.PromotionError("Repeated query parameters are not allowed.", code="invalid_filter")
            if set(query.keys()) - _ALLOWED_PUBLIC_OFFER_QUERY:
                raise ps.PromotionError("Unsupported query parameter.", code="invalid_filter")
            page, page_size = _parse_pagination(query)
            payload = ps.list_public_offers(
                search=query.get("search", ""),
                scope=query.get("scope", ""),
                vendor_id=query.get("vendor_id") or None,
                vendor_slug=query.get("vendor_slug", ""),
                category_id=query.get("category_id") or None,
                product_id=query.get("product_id") or None,
                discount_type=query.get("discount_type", ""),
                currency=query.get("currency", ""),
                ordering=query.get("ordering") or "-starts_at",
                page=page,
                page_size=page_size,
            )
            return Response(PublicOfferListSerializer(payload).data)

        return self._run(_op)


# Public Offer Detail Endpoint
class PublicOfferDetailView(_BasePromoView):
    """Public details for a single published offer by normalized coupon code."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "mkt_promotions_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="marketplace_public_offer_detail",
        tags=["Marketplace Promotions (Public)"],
        parameters=[_PUBLIC_OFFER_CODE],
        responses={200: PublicOfferSerializer, **_OPENAPI_ERRORS},
        description=(
            "Return public offer details by normalized coupon code (trimmed uppercase). "
            "Missing, private, inactive, scheduled, expired, suspended-vendor, customer-specific, "
            "policy-unresolved, and exhausted coupons all return masked `404 offer_not_found`. "
            "Discovery only — always returns `discovery_only=true`, `tax_policy_resolved=false`, "
            "and `checkout_application_enabled=false`. Feature-gated (404 when disabled)."
        ),
    )
    # GET Handler
    def get(self, request, code: str):
        if (blocked := marketplace_promotions_disabled_response()) is not None:
            return blocked

        def _op():
            payload = ps.get_public_offer(code=code)
            return Response(PublicOfferSerializer(payload).data)

        return self._run(_op)


# Customer Coupon Preview Endpoint
class CustomerCouponPreviewView(_BasePromoView):
    permission_classes = [IsAuthenticated, IsActiveCustomer]
    throttle_scope = "mkt_promotions_read"

    @extend_schema(
        operation_id="marketplace_customer_coupon_preview",
        tags=["Marketplace Promotions (Customer)"],
        request=CustomerCouponPreviewInputSerializer,
        responses={200: CustomerCouponPreviewResponseSerializer, **_OPENAPI_ERRORS},
        description="Read-only coupon preview against the authenticated customer's marketplace cart. Zero redemption/stock/checkout/order/payment writes. Feature-gated (404 when disabled). Always returns `tax_policy_resolved=false` and `checkout_application_enabled=false`.",
    )
    # POST Handler
    def post(self, request):
        if (blocked := marketplace_promotions_disabled_response()) is not None:
            return blocked

        def _op():
            data = self._validate(CustomerCouponPreviewInputSerializer, request.data)
            norm_code = data["coupon_code"].strip().upper()
            try:
                res = ps.preview_cart_coupon(user=request.user, code=norm_code)
            except ps.PromotionError as exc:
                if exc.code in _PREVIEW_SOFT_REASONS:
                    return Response({
                        "coupon_code": norm_code,
                        "discount_type": None,
                        "eligible": False,
                        "eligible_subtotal": Decimal("0.00"),
                        "estimated_discount": Decimal("0.00"),
                        "currency": "",
                        "reason": exc.code,
                        "tax_policy_resolved": False,
                        "checkout_application_enabled": False,
                    })
                raise
            return Response({
                "coupon_code": res["code"],
                "discount_type": res["discount_type"],
                "eligible": True,
                "eligible_subtotal": res["eligible_subtotal"],
                "estimated_discount": res["discount_amount"],
                "currency": res["currency"],
                "reason": None,
                "tax_policy_resolved": False,
                "checkout_application_enabled": False,
            })

        return self._run(_op)


# ---------------------------------------------------------------------------
# 2. Vendor Coupon APIs (active OWNER only, feature-gated)
# ---------------------------------------------------------------------------


# Vendor Coupon Base
class _VendorCouponBase(_BasePromoView):
    permission_classes = [IsAuthenticated, IsActiveVendorCouponOwner]

    def _gate(self):
        return marketplace_promotions_disabled_response()

    def _scoped_qs(self, user):
        from vendors.services import get_current_vendor_membership

        membership = get_current_vendor_membership(user=user)
        vendor_status = Vendor.objects.filter(pk=membership.vendor_id).values_list("status", flat=True).first()
        return (
            Coupon.objects.filter(owner_type=PromotionOwnerType.VENDOR, vendor_id=membership.vendor_id),
            vendor_status,
        )


# Vendor Coupon Summary Endpoint
class VendorCouponSummaryView(_VendorCouponBase):
    throttle_scope = "mkt_promotions_read"

    @extend_schema(
        operation_id="marketplace_vendor_coupons_summary",
        tags=["Marketplace Promotions (Vendor)"],
        responses={200: VendorCouponSummarySerializer, **_OPENAPI_ERRORS},
        description="Server-derived coupon status counts and confirmed redemption totals grouped by currency for the authenticated vendor OWNER. Redemption analytics and checkout coupon application remain disabled.",
    )
    # GET Handler
    def get(self, request):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            summary = ps.get_vendor_coupon_summary(actor=request.user)
            return Response(VendorCouponSummarySerializer(summary).data)

        return self._run(_op)


# Vendor Coupon List Create Endpoint
class VendorCouponListCreateView(_VendorCouponBase):
    def get_throttles(self):
        self.throttle_scope = "mkt_promotions_read" if self.request.method == "GET" else "mkt_promotions_write"
        return super().get_throttles()

    @extend_schema(
        operation_id="marketplace_vendor_coupons_list",
        tags=["Marketplace Promotions (Vendor)"],
        parameters=_VENDOR_LIST_PARAMS,
        responses={200: VendorCouponListSerializer, **_OPENAPI_ERRORS},
        description="List coupons owned by the authenticated active vendor OWNER. Supports search, currency, effective_status, discount_type, date range, and ordering filters. Feature-gated.",
    )
    # GET Handler
    def get(self, request):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            page, page_size = _parse_pagination(request.query_params)
            base_qs, vendor_status = self._scoped_qs(request.user)
            qs = _apply_coupon_filters(base_qs, request.query_params).prefetch_related(
                "target_products", "target_categories",
            )
            total = qs.count()
            offset = (page - 1) * page_size
            now = timezone.now()
            return Response({
                "count": total,
                "page": page,
                "page_size": page_size,
                "results": [
                    _serialize_coupon(c, vendor_status=vendor_status, now=now)
                    for c in qs[offset : offset + page_size]
                ],
            })

        return self._run(_op)

    @extend_schema(
        operation_id="marketplace_vendor_coupons_create",
        tags=["Marketplace Promotions (Vendor)"],
        request=VendorCouponCreateInputSerializer,
        responses={201: VendorCouponSerializer, **_OPENAPI_ERRORS},
        description="Create a vendor-owned, vendor-funded coupon. Ownership and funding derive strictly server-side.",
    )
    # POST Handler
    def post(self, request):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            data = self._validate(VendorCouponCreateInputSerializer, request.data)
            coupon = ps.create_coupon(
                actor=request.user,
                owner_type=PromotionOwnerType.VENDOR,
                funding_source=PromotionFundingSource.VENDOR,
                admin_mode=False,
                **data,
            )
            return Response(_serialize_coupon(coupon, vendor_status=VendorStatus.ACTIVE), status=status.HTTP_201_CREATED)

        return self._run(_op)


# Vendor Coupon Detail Update Endpoint
class VendorCouponDetailUpdateView(_VendorCouponBase):
    def get_throttles(self):
        self.throttle_scope = "mkt_promotions_read" if self.request.method == "GET" else "mkt_promotions_write"
        return super().get_throttles()

    @extend_schema(
        operation_id="marketplace_vendor_coupons_retrieve",
        tags=["Marketplace Promotions (Vendor)"],
        parameters=[_COUPON_ID],
        responses={200: VendorCouponSerializer, **_OPENAPI_ERRORS},
        description="Retrieve a single vendor-owned coupon. Cross-vendor returns masked 404.",
    )
    # GET Handler
    def get(self, request, coupon_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            coupon = ps.get_coupon(actor=request.user, coupon_id=coupon_id, admin_mode=False)
            vendor_status = Vendor.objects.filter(pk=coupon.vendor_id).values_list("status", flat=True).first()
            return Response(_serialize_coupon(coupon, vendor_status=vendor_status))

        return self._run(_op)

    @extend_schema(
        operation_id="marketplace_vendor_coupons_partial_update",
        tags=["Marketplace Promotions (Vendor)"],
        parameters=[_COUPON_ID],
        request=CouponUpdateInputSerializer,
        responses={200: VendorCouponSerializer, **_OPENAPI_ERRORS},
        description="Update allowed fields on a vendor-owned coupon. Protected identity/funding fields are rejected.",
    )
    # PATCH Handler
    def patch(self, request, coupon_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            data = self._validate(CouponUpdateInputSerializer, request.data)
            coupon = ps.update_coupon(coupon_id=coupon_id, actor=request.user, admin_mode=False, **data)
            return Response(_serialize_coupon(coupon, vendor_status=VendorStatus.ACTIVE))

        return self._run(_op)


# Vendor Coupon Activate Endpoint
class VendorCouponActivateView(_VendorCouponBase):
    throttle_scope = "mkt_promotions_write"

    @extend_schema(
        operation_id="marketplace_vendor_coupons_activate",
        tags=["Marketplace Promotions (Vendor)"],
        parameters=[_COUPON_ID],
        request=EmptyPromoActionSerializer,
        responses={200: VendorCouponSerializer, **_OPENAPI_ERRORS},
        description="Activate a vendor-owned coupon.",
    )
    # POST Handler
    def post(self, request, coupon_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            self._validate(EmptyPromoActionSerializer, request.data)
            coupon = ps.activate_coupon(coupon_id=coupon_id, actor=request.user, admin_mode=False)
            return Response(_serialize_coupon(coupon, vendor_status=VendorStatus.ACTIVE))

        return self._run(_op)


# Vendor Coupon Deactivate Endpoint
class VendorCouponDeactivateView(_VendorCouponBase):
    throttle_scope = "mkt_promotions_write"

    @extend_schema(
        operation_id="marketplace_vendor_coupons_deactivate",
        tags=["Marketplace Promotions (Vendor)"],
        parameters=[_COUPON_ID],
        request=EmptyPromoActionSerializer,
        responses={200: VendorCouponSerializer, **_OPENAPI_ERRORS},
        description="Deactivate a vendor-owned coupon.",
    )
    # POST Handler
    def post(self, request, coupon_id: UUID):
        if (blocked := self._gate()) is not None:
            return blocked

        def _op():
            self._validate(EmptyPromoActionSerializer, request.data)
            coupon = ps.deactivate_coupon(coupon_id=coupon_id, actor=request.user, admin_mode=False)
            return Response(_serialize_coupon(coupon, vendor_status=VendorStatus.ACTIVE))

        return self._run(_op)


# ---------------------------------------------------------------------------
# 3. Admin Coupon APIs (gate-independent, explicit RBAC perms)
# ---------------------------------------------------------------------------


# Admin Promo Base
class _AdminPromoBase(_BasePromoView):
    permission_classes = [IsAuthenticated, HasMarketplacePromotionAdminPermission]
    throttle_scope = "mkt_promotions_admin"


# Admin Coupon List Create Endpoint
class AdminCouponListCreateView(_AdminPromoBase):
    # Endpoint Permissions
    def get_permissions(self):
        self.required_permission = (
            ps.PERM_MARKETPLACE_PROMO_VIEW if self.request.method == "GET" else ps.PERM_MARKETPLACE_PROMO_MANAGE
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="marketplace_admin_coupons_list",
        tags=["Marketplace Promotions (Admin)"],
        parameters=_ADMIN_LIST_PARAMS,
        responses={200: AdminCouponListSerializer, **_OPENAPI_ERRORS},
        description="Gate-independent administrative coupon list (requires `promotions.marketplace.view`).",
    )
    # GET Handler
    def get(self, request):
        def _op():
            page, page_size = _parse_pagination(request.query_params)
            qs = _apply_coupon_filters(Coupon.objects.all(), request.query_params, allow_admin=True).prefetch_related(
                "target_products", "target_categories",
            )
            total = qs.count()
            offset = (page - 1) * page_size
            return Response({
                "count": total,
                "page": page,
                "page_size": page_size,
                "results": [_serialize_coupon(c, include_admin=True) for c in qs[offset : offset + page_size]],
            })

        return self._run(_op)

    @extend_schema(
        operation_id="marketplace_admin_coupons_create",
        tags=["Marketplace Promotions (Admin)"],
        request=AdminCouponCreateInputSerializer,
        responses={201: AdminCouponSerializer, **_OPENAPI_ERRORS},
        description="Create a platform or vendor coupon (requires `promotions.marketplace.manage`). Blocks vendor-funded platform promotions.",
    )
    # POST Handler
    def post(self, request):
        def _op():
            data = self._validate(AdminCouponCreateInputSerializer, request.data)
            coupon = ps.create_coupon(actor=request.user, admin_mode=True, **data)
            return Response(_serialize_coupon(coupon, include_admin=True), status=status.HTTP_201_CREATED)

        return self._run(_op)


# Admin Coupon Detail Update Endpoint
class AdminCouponDetailUpdateView(_AdminPromoBase):
    # Endpoint Permissions
    def get_permissions(self):
        self.required_permission = (
            ps.PERM_MARKETPLACE_PROMO_VIEW if self.request.method == "GET" else ps.PERM_MARKETPLACE_PROMO_MANAGE
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="marketplace_admin_coupons_retrieve",
        tags=["Marketplace Promotions (Admin)"],
        parameters=[_COUPON_ID],
        responses={200: AdminCouponSerializer, **_OPENAPI_ERRORS},
        description="Retrieve coupon details (requires `promotions.marketplace.view`).",
    )
    # GET Handler
    def get(self, request, coupon_id: UUID):
        def _op():
            coupon = ps.get_coupon(actor=request.user, coupon_id=coupon_id, admin_mode=True)
            return Response(_serialize_coupon(coupon, include_admin=True))

        return self._run(_op)

    @extend_schema(
        operation_id="marketplace_admin_coupons_partial_update",
        tags=["Marketplace Promotions (Admin)"],
        parameters=[_COUPON_ID],
        request=CouponUpdateInputSerializer,
        responses={200: AdminCouponSerializer, **_OPENAPI_ERRORS},
        description="Update allowed fields on a coupon (requires `promotions.marketplace.manage`).",
    )
    # PATCH Handler
    def patch(self, request, coupon_id: UUID):
        def _op():
            data = self._validate(CouponUpdateInputSerializer, request.data)
            coupon = ps.update_coupon(coupon_id=coupon_id, actor=request.user, admin_mode=True, **data)
            return Response(_serialize_coupon(coupon, include_admin=True))

        return self._run(_op)


# Admin Coupon Activate Endpoint
class AdminCouponActivateView(_AdminPromoBase):
    required_permission = ps.PERM_MARKETPLACE_PROMO_MANAGE

    @extend_schema(
        operation_id="marketplace_admin_coupons_activate",
        tags=["Marketplace Promotions (Admin)"],
        parameters=[_COUPON_ID],
        request=EmptyPromoActionSerializer,
        responses={200: AdminCouponSerializer, **_OPENAPI_ERRORS},
        description="Activate a coupon (requires `promotions.marketplace.manage`).",
    )
    # POST Handler
    def post(self, request, coupon_id: UUID):
        def _op():
            self._validate(EmptyPromoActionSerializer, request.data)
            coupon = ps.activate_coupon(coupon_id=coupon_id, actor=request.user, admin_mode=True)
            return Response(_serialize_coupon(coupon, include_admin=True))

        return self._run(_op)


# Admin Coupon Deactivate Endpoint
class AdminCouponDeactivateView(_AdminPromoBase):
    required_permission = ps.PERM_MARKETPLACE_PROMO_MANAGE

    @extend_schema(
        operation_id="marketplace_admin_coupons_deactivate",
        tags=["Marketplace Promotions (Admin)"],
        parameters=[_COUPON_ID],
        request=EmptyPromoActionSerializer,
        responses={200: AdminCouponSerializer, **_OPENAPI_ERRORS},
        description="Deactivate a coupon (requires `promotions.marketplace.manage`).",
    )
    # POST Handler
    def post(self, request, coupon_id: UUID):
        def _op():
            self._validate(EmptyPromoActionSerializer, request.data)
            coupon = ps.deactivate_coupon(coupon_id=coupon_id, actor=request.user, admin_mode=True)
            return Response(_serialize_coupon(coupon, include_admin=True))

        return self._run(_op)


# Admin Coupon Redemption List Endpoint
class AdminCouponRedemptionListView(_AdminPromoBase):
    required_permission = ps.PERM_MARKETPLACE_PROMO_VIEW

    @extend_schema(
        operation_id="marketplace_admin_coupon_redemptions_list",
        tags=["Marketplace Promotions (Admin)"],
        parameters=[_COUPON_ID, *_REDEMPTION_LIST_PARAMS],
        responses={200: AdminCouponRedemptionListSerializer, **_OPENAPI_ERRORS},
        description="Read-only redemption monitoring for a coupon (requires `promotions.marketplace.view`). No redemption mutation/reset endpoints exist.",
    )
    # GET Handler
    def get(self, request, coupon_id: UUID):
        def _op():
            coupon = ps.get_coupon(actor=request.user, coupon_id=coupon_id, admin_mode=True)
            page, page_size = _parse_pagination(request.query_params)
            if set(request.query_params.keys()) - {"status", "page", "page_size"}:
                raise ps.PromotionError("Unsupported query parameter.", code="invalid_filter")
            qs = CouponRedemption.objects.filter(coupon=coupon).order_by("-reserved_at", "-id")
            st = request.query_params.get("status")
            if st:
                if st not in CouponRedemptionStatus.values:
                    raise ps.PromotionError("Invalid redemption status filter.", code="invalid_filter")
                qs = qs.filter(status=st)
            total = qs.count()
            offset = (page - 1) * page_size
            return Response({
                "count": total,
                "page": page,
                "page_size": page_size,
                "results": [_serialize_redemption(r) for r in qs[offset : offset + page_size]],
            })

        return self._run(_op)
