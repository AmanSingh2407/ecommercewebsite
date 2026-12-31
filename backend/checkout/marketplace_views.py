"""Thin DRF views for feature-gated Marketplace Checkout REST APIs (MV-1F.10B).

Reuses ``AccountJWTAuthentication``, ``IsActiveCustomer``, ``ScopedRateThrottle``,
``checkout.quotations``, and ``checkout.marketplace_services``.

All routes fail closed (404 ``marketplace_checkout_disabled``) unless all three gates
are enabled: ``MARKETPLACE_PUBLIC_CATALOG_ENABLED``, ``MARKETPLACE_CART_ENABLED``, and
``MARKETPLACE_CHECKOUT_ENABLED``.

No DELETE endpoints, no ModelViewSet CRUD, no public reservation release/consume/expiry
mutation routes, no order conversion, and no payment initiation.
"""

from __future__ import annotations

from decimal import DecimalException
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import DatabaseError
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import exceptions, status
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from cart import services as cart_svc
from cart.permissions import IsActiveCustomer
from checkout import marketplace_services as mco
from checkout import quotations
from checkout.marketplace_serializers import (
    MarketplaceCheckoutCancelInputSerializer,
    MarketplaceCheckoutErrorSerializer,
    MarketplaceCheckoutInitResponseSerializer,
    MarketplaceCheckoutPreviewInputSerializer,
    MarketplaceCheckoutPreviewResponseSerializer,
    MarketplaceCheckoutReserveInputSerializer,
    MarketplaceCheckoutSessionListResponseSerializer,
    MarketplaceCheckoutSessionResponseSerializer,
)
from payments.gateways.exceptions import GatewayError
from shipping import services as shipping_svc

_ERR_MAP = {
    "authentication_required": (status.HTTP_401_UNAUTHORIZED, "Authentication required."),
    "inactive_customer": (status.HTTP_403_FORBIDDEN, "Active customer account required."),
    "session_not_found": (status.HTTP_404_NOT_FOUND, "Checkout session not found."),
    "invalid_address": (status.HTTP_404_NOT_FOUND, "Address unavailable."),
    "mixed_cart_scope": (status.HTTP_409_CONFLICT, "Cart contains legacy items."),
    "empty_cart": (status.HTTP_409_CONFLICT, "Marketplace cart is empty."),
    "unavailable_items": (status.HTTP_409_CONFLICT, "One or more cart items are unavailable."),
    "offer_ineligible": (status.HTTP_409_CONFLICT, "One or more offers are no longer eligible."),
    "insufficient_stock": (status.HTTP_409_CONFLICT, "Insufficient stock available."),
    "cart_already_reserved": (status.HTTP_409_CONFLICT, "Cart already has an active checkout reservation."),
    "idempotency_conflict": (status.HTTP_409_CONFLICT, "Idempotency key conflicts with existing request."),
    "reconfirmation_required": (status.HTTP_409_CONFLICT, "Quotation changed or expired; preview again."),
    "session_expired": (status.HTTP_409_CONFLICT, "Checkout session has expired."),
    "session_terminal": (status.HTTP_409_CONFLICT, "Terminal checkout session cannot be modified."),
    "session_converted": (status.HTTP_409_CONFLICT, "Converted checkout session cannot be cancelled."),
    "checkout_conflict": (status.HTTP_409_CONFLICT, "Checkout session conflict."),
    "allocation_policy_unavailable": (
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Trusted server-side warehouse allocation policy is not yet configured.",
    ),
    "coupons_unsupported": (
        status.HTTP_400_BAD_REQUEST,
        "Coupon codes are not supported until the promotions engine is implemented.",
    ),
    "invalid_allocation": (status.HTTP_400_BAD_REQUEST, "Invalid fulfillment allocation."),
    "allocation_required": (status.HTTP_400_BAD_REQUEST, "Fulfillment allocation is required."),
    "allocation_ambiguous": (status.HTTP_409_CONFLICT, "Warehouse allocation is ambiguous."),
    "invalid_shipping_selection": (status.HTTP_400_BAD_REQUEST, "Invalid shipping method selection."),
    "shipping_required": (status.HTTP_400_BAD_REQUEST, "Shipping method selection is required."),
    "shipping_unavailable": (status.HTTP_400_BAD_REQUEST, "Shipping quote unavailable for destination."),
    "invalid_warehouse": (status.HTTP_400_BAD_REQUEST, "Selected warehouse is invalid."),
    "warehouse_unavailable": (status.HTTP_400_BAD_REQUEST, "Selected warehouse is unavailable."),
    "inventory_not_found": (status.HTTP_409_CONFLICT, "Offer inventory unavailable."),
    "payment_unavailable": (status.HTTP_400_BAD_REQUEST, "Selected payment method is unavailable."),
    "invalid_payment_method": (status.HTTP_400_BAD_REQUEST, "Unsupported payment method."),
    "invalid_idempotency_key": (status.HTTP_400_BAD_REQUEST, "Valid idempotency_key is required."),
    "invalid_identifier": (status.HTTP_400_BAD_REQUEST, "Invalid identifier."),
    "invalid_pagination": (status.HTTP_400_BAD_REQUEST, "Invalid pagination parameters."),
    "reservation_failed": (status.HTTP_409_CONFLICT, "Stock reservation could not be completed."),
}

_OPENAPI_ERRORS = {
    code: OpenApiResponse(MarketplaceCheckoutErrorSerializer, description=desc)
    for code, desc in {
        400: "Invalid input, shipping/payment selection, or unsupported coupon.",
        401: "Customer JWT missing or invalid.",
        403: "Inactive or forbidden account.",
        404: "Feature disabled, session not found, or address unavailable.",
        409: "Cart conflict, stale quotation, insufficient stock, or idempotency conflict.",
        429: "Rate limit exceeded.",
        503: "Warehouse allocation policy, quotation signing, or checkout unavailable.",
    }.items()
}

_SESSION_ID_PARAM = OpenApiParameter("session_id", OpenApiTypes.UUID, OpenApiParameter.PATH, required=True)
_IDEM_HEADER = OpenApiParameter(
    "Idempotency-Key",
    OpenApiTypes.STR,
    OpenApiParameter.HEADER,
    required=False,
    description="Optional header; if supplied it must match body idempotency_key.",
)
_PAGE_PARAM = OpenApiParameter("page", OpenApiTypes.INT, OpenApiParameter.QUERY, required=False)
_PAGE_SIZE_PARAM = OpenApiParameter("page_size", OpenApiTypes.INT, OpenApiParameter.QUERY, required=False)


# Checkout Inputs
def _checkout_inputs(data):
    return {
        "shipping_address_id": data["shipping_address_id"],
        "billing_address_id": data["billing_address_id"],
        "payment_method": data["payment_method"],
        "coupon_code": data["coupon_code"],
        "shipping_methods_by_vendor": {
            selection["vendor_id"]: selection["shipping_method_id"]
            for selection in data["shipping_method_selections"]
        },
    }


def _fail(http_status: int, code: str, detail: str) -> Response:
    return Response({"error_code": code, "detail": detail}, status=http_status)


# Gates Enabled
def _gates_enabled() -> bool:
    return bool(
        getattr(settings, "MARKETPLACE_PUBLIC_CATALOG_ENABLED", False)
        and getattr(settings, "MARKETPLACE_CART_ENABLED", False)
        and getattr(settings, "MARKETPLACE_CHECKOUT_ENABLED", False)
    )


# Feature Disabled Response
def _feature_disabled_response() -> Response | None:
    if not _gates_enabled():
        return _fail(
            status.HTTP_404_NOT_FOUND,
            "marketplace_checkout_disabled",
            "Marketplace checkout is not enabled.",
        )
    return None


# Marketplace Checkout Base Endpoint
class _MarketplaceCheckoutBaseView(APIView):
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsAuthenticated, IsActiveCustomer]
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
        if isinstance(exc, mco.MarketplaceCheckoutError):
            http_status, safe_detail = _ERR_MAP.get(
                exc.code, (status.HTTP_400_BAD_REQUEST, "Checkout request could not be processed.")
            )
            return _fail(http_status, exc.code, safe_detail)
        if isinstance(exc, quotations.SigningUnavailable):
            return _fail(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "quotation_unavailable",
                "Checkout quotation temporarily unavailable.",
            )
        if isinstance(exc, quotations.InvalidQuotation):
            return _fail(
                status.HTTP_400_BAD_REQUEST,
                "invalid_quotation",
                "Invalid quotation token.",
            )
        if isinstance(exc, quotations.ReconfirmationRequired):
            return _fail(
                status.HTTP_409_CONFLICT,
                "reconfirmation_required",
                "Quotation changed or expired; preview again.",
            )
        if isinstance(exc, GatewayError):
            code_status = (
                status.HTTP_400_BAD_REQUEST
                if exc.code in ("online_disabled", "unsupported_currency", "invalid_intent")
                else status.HTTP_503_SERVICE_UNAVAILABLE
            )
            return _fail(code_status, "payment_unavailable", "Payment method unavailable.")
        if isinstance(exc, cart_svc.InvalidCartUserError):
            return _fail(status.HTTP_403_FORBIDDEN, "account_unavailable", "Active customer account required.")
        if isinstance(exc, cart_svc.CartError):
            return _fail(status.HTTP_409_CONFLICT, exc.error_code, "Review your cart before checkout.")
        if isinstance(exc, (
            shipping_svc.AmbiguousShippingConfigurationError,
            shipping_svc.InvalidShippingTaxConfigurationError,
            shipping_svc.InvalidShippingCurrencyError,
        )):
            return _fail(status.HTTP_503_SERVICE_UNAVAILABLE, "delivery_unavailable", "Delivery configuration unavailable.")
        if isinstance(exc, shipping_svc.ShippingError):
            return _fail(status.HTTP_400_BAD_REQUEST, exc.error_code, "Check your destination and shipping selection.")
        if isinstance(exc, (ValidationError, DatabaseError, DecimalException)):
            return _fail(status.HTTP_503_SERVICE_UNAVAILABLE, "checkout_unavailable", "Checkout is temporarily unavailable.")

        response = super().handle_exception(exc)
        code, detail = {
            400: ("invalid_request", "Check the checkout request fields."),
            401: ("unauthorized", "Sign in with a valid customer token."),
            403: ("forbidden", "An active customer account is required."),
            404: ("not_found", "Resource not found."),
            405: ("method_not_allowed", "HTTP method not allowed."),
            415: ("unsupported_media_type", "Send a JSON object."),
            429: ("throttled", "Too many requests. Try again later."),
        }.get(response.status_code, ("request_failed", "Request unavailable."))
        response.data = {"error_code": code, "detail": detail}
        return response


# Marketplace Checkout Init Endpoint
class MarketplaceCheckoutInitView(_MarketplaceCheckoutBaseView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "marketplace_checkout_read"

    @extend_schema(
        operation_id="marketplace_checkout_initialize",
        tags=["Marketplace Checkout"],
        summary="Initialize marketplace checkout (read-only)",
        description=(
            "Returns live marketplace cart summary, saved address summaries, payment capabilities, "
            "and policy availability flags. Performs zero locks, DB writes, or reservations. "
            "Always reports is_customer_purchasable=false and shipping_origin_supported=false."
        ),
        responses={200: MarketplaceCheckoutInitResponseSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        result = mco.initialize_marketplace_checkout(user=request.user)
        return Response(MarketplaceCheckoutInitResponseSerializer(result).data)


# Marketplace Checkout Preview Endpoint
class MarketplaceCheckoutPreviewView(_MarketplaceCheckoutBaseView):
    http_method_names = ["post", "options"]
    throttle_scope = "marketplace_checkout_preview"

    @extend_schema(
        operation_id="marketplace_checkout_preview",
        tags=["Marketplace Checkout"],
        summary="Preview marketplace checkout totals and quotation (read-only)",
        description=(
            "Validates customer addresses, payment method, and shipping selections. Never accepts "
            "client-supplied warehouse_id or allocations. Fails closed with 503 "
            "allocation_policy_unavailable until an approved server-side warehouse allocation "
            "policy is configured. Origin-aware shipping is not yet supported."
        ),
        request=MarketplaceCheckoutPreviewInputSerializer,
        responses={200: MarketplaceCheckoutPreviewResponseSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        serializer = MarketplaceCheckoutPreviewInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = mco.preview_marketplace_checkout(
            user=request.user, include_quotation=True, **_checkout_inputs(serializer.validated_data),
        )
        return Response(MarketplaceCheckoutPreviewResponseSerializer(result).data)


# Marketplace Checkout Reservation Endpoint
class MarketplaceCheckoutReserveView(_MarketplaceCheckoutBaseView):
    http_method_names = ["post", "options"]
    throttle_scope = "marketplace_checkout_reserve"

    @extend_schema(
        operation_id="marketplace_checkout_reserve",
        tags=["Marketplace Checkout"],
        summary="Create or retry a 15-minute marketplace checkout reservation",
        description=(
            "Requires customer-scoped idempotency_key and signed quotation_token. Never accepts "
            "client-supplied warehouse_id, allocations, prices, taxes, or expires_at. Fails closed "
            "with 503 allocation_policy_unavailable until an approved server-side warehouse "
            "allocation policy is configured. Does not create orders or initiate payment."
        ),
        parameters=[_IDEM_HEADER],
        request=MarketplaceCheckoutReserveInputSerializer,
        responses={
            200: MarketplaceCheckoutSessionResponseSerializer,
            201: MarketplaceCheckoutSessionResponseSerializer,
            **_OPENAPI_ERRORS,
        },
    )
    # POST Handler
    def post(self, request):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        serializer = MarketplaceCheckoutReserveInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        header_idem = request.headers.get("Idempotency-Key")
        if header_idem is not None and header_idem.strip() != d["idempotency_key"]:
            return _fail(
                status.HTTP_400_BAD_REQUEST,
                "invalid_idempotency_key",
                "Idempotency-Key header does not match body idempotency_key.",
            )
        mco._validate_coupon_absent(d.get("coupon_code"))
        # Verify quotation authenticity/customer binding before policy resolution.
        fingerprint = mco.verify_marketplace_quotation(user=request.user, token=d["quotation_token"], replay=False)
        result = mco.reserve_marketplace_checkout(
            user=request.user,
            idempotency_key=d["idempotency_key"],
            expected_request_fingerprint=fingerprint,
            **_checkout_inputs(d),
        )
        detail = mco.get_marketplace_checkout_session_detail(user=request.user, session_id=result["id"])
        return Response(
            MarketplaceCheckoutSessionResponseSerializer(detail).data,
            status=status.HTTP_200_OK if result.get("reused") else status.HTTP_201_CREATED,
        )


# Marketplace Checkout Session List Endpoint
class MarketplaceCheckoutSessionListView(_MarketplaceCheckoutBaseView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "marketplace_checkout_read"
    allowed_query_params = frozenset({"page", "page_size"})

    @extend_schema(
        operation_id="marketplace_checkout_sessions_list",
        tags=["Marketplace Checkout"],
        summary="List customer-owned marketplace checkout sessions",
        description="Read-only deterministic pagination scoped strictly to the authenticated customer.",
        parameters=[_PAGE_PARAM, _PAGE_SIZE_PARAM],
        responses={200: MarketplaceCheckoutSessionListResponseSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        raw_page = request.query_params.get("page", "1")
        raw_size = request.query_params.get("page_size", "20")
        try:
            page = int(raw_page)
            page_size = int(raw_size)
        except (TypeError, ValueError):
            return _fail(status.HTTP_400_BAD_REQUEST, "invalid_pagination", "Invalid pagination parameters.")
        data = mco.list_marketplace_checkout_sessions(user=request.user, page=page, page_size=page_size)
        return Response(MarketplaceCheckoutSessionListResponseSerializer(data).data)


# Marketplace Checkout Session Detail Endpoint
class MarketplaceCheckoutSessionDetailView(_MarketplaceCheckoutBaseView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "marketplace_checkout_read"

    @extend_schema(
        operation_id="marketplace_checkout_sessions_retrieve",
        tags=["Marketplace Checkout"],
        summary="Retrieve a customer-owned marketplace checkout session",
        description=(
            "Strictly customer-scoped read-only snapshot. Cross-customer access returns 404. "
            "Does not mutate session status on GET. Exposes zero internal warehouse/inventory/reservation IDs."
        ),
        parameters=[_SESSION_ID_PARAM],
        responses={200: MarketplaceCheckoutSessionResponseSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, session_id: UUID):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        data = mco.get_marketplace_checkout_session_detail(user=request.user, session_id=session_id)
        return Response(MarketplaceCheckoutSessionResponseSerializer(data).data)


# Marketplace Checkout Session Cancel Endpoint
class MarketplaceCheckoutSessionCancelView(_MarketplaceCheckoutBaseView):
    http_method_names = ["post", "options"]
    throttle_scope = "marketplace_checkout_cancel"

    @extend_schema(
        operation_id="marketplace_checkout_sessions_cancel",
        tags=["Marketplace Checkout"],
        summary="Idempotently cancel a customer-owned checkout session",
        description=(
            "Atomically releases all active stock holds (including after vendor suspension or "
            "warehouse deactivation). Cross-customer access returns 404. Cannot cancel converted "
            "or expired sessions."
        ),
        parameters=[_SESSION_ID_PARAM],
        request=MarketplaceCheckoutCancelInputSerializer,
        responses={200: MarketplaceCheckoutSessionResponseSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request, session_id: UUID):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        serializer = MarketplaceCheckoutCancelInputSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        mco.cancel_marketplace_checkout(user=request.user, session_id=session_id)
        detail = mco.get_marketplace_checkout_session_detail(user=request.user, session_id=session_id)
        return Response(MarketplaceCheckoutSessionResponseSerializer(detail).data)
