"""Thin DRF views for Marketplace Payment REST APIs (MV-1F.12C).

Customer surface (``/api/v1/payments/marketplace/``):
- Gated by all 5 marketplace feature flags (default False -> 404).
- Strictly owner-scoped; cross-customer returns masked 404.
- Never wraps external gateway HTTP inside request-level DB transactions.

Admin surface (``/api/v1/admin/payments/marketplace/``):
- Independent of customer-facing feature gates so authorized internal financial
  reconciliation remains available even while public marketplace is disabled.
- Requires explicit unaffiliated granular permissions (no superuser bypass,
  no conflicted active vendor membership).

No ModelViewSet CRUD, no DELETE endpoints, no manual capture/refund/status edits.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from django.db import DatabaseError
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import exceptions, status
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from cart.permissions import IsActiveCustomer
from orders.models import Order, OrderScope, OrderStatus, PaymentMethod
from payments import marketplace_services as mp
from payments.gateways.exceptions import GatewayError
from payments.gateways.registry import get_gateway
from payments.marketplace_permissions import (
    HasMarketplacePaymentAdminPermission,
    marketplace_payments_disabled_response,
)
from payments.marketplace_serializers import (
    AdminMarketplaceAttemptSerializer,
    AdminMarketplacePaymentDetailSerializer,
    AdminMarketplacePaymentListSerializer,
    EmptyMarketplacePaymentActionSerializer,
    MarketplacePaymentDetailSerializer,
    MarketplacePaymentErrorSerializer,
    MarketplacePaymentInitResponseSerializer,
    MarketplacePaymentInitiateInputSerializer,
    MarketplacePaymentReconcileInputSerializer,
    MarketplacePaymentVerifyInputSerializer,
    MarketplacePaymentVerifyResponseSerializer,
)
from payments.models import GatewayOrderState, Payment, PaymentAttempt, PaymentStatus
from payments.services import PaymentError

_ERR_MAP = {
    "forbidden": (status.HTTP_403_FORBIDDEN, "Access denied."),
    "payment_unavailable": (status.HTTP_404_NOT_FOUND, "Payment not found."),
    "invalid_signature": (status.HTTP_400_BAD_REQUEST, "Invalid payment signature."),
    "invalid_identifier": (status.HTTP_400_BAD_REQUEST, "Invalid identifier."),
    "online_required": (status.HTTP_400_BAD_REQUEST, "Online payment order required."),
    "invalid_payment_method": (status.HTTP_400_BAD_REQUEST, "Unsupported payment method."),
    "unsupported_currency": (status.HTTP_400_BAD_REQUEST, "Unsupported payment currency."),
    "invalid_amount": (status.HTTP_400_BAD_REQUEST, "Invalid payment amount."),
    "online_disabled": (status.HTTP_503_SERVICE_UNAVAILABLE, "Online payments are disabled."),
    "marketplace_payments_disabled": (status.HTTP_404_NOT_FOUND, "Marketplace payments are not enabled."),
    "partially_cancelled_order": (status.HTTP_409_CONFLICT, "Partially cancelled orders cannot be paid."),
    "order_not_payable": (status.HTTP_409_CONFLICT, "Order is not eligible for payment."),
    "payment_expired": (status.HTTP_409_CONFLICT, "Payment deadline has expired."),
    "reservation_unavailable": (status.HTTP_409_CONFLICT, "Stock reservation is no longer available."),
    "gateway_in_progress": (status.HTTP_409_CONFLICT, "Gateway order creation already in progress."),
    "gateway_review_required": (status.HTTP_409_CONFLICT, "Payment requires reconciliation review."),
    "gateway_mismatch": (status.HTTP_409_CONFLICT, "Gateway identity mismatch."),
    "gateway_conflict": (status.HTTP_409_CONFLICT, "Gateway state conflict."),
    "recovery_unavailable": (status.HTTP_409_CONFLICT, "Payment recovery is not available for current state."),
    "recovery_mismatch": (status.HTTP_409_CONFLICT, "Provider order does not match local payment."),
    "payment_ineligible": (status.HTTP_409_CONFLICT, "Payment is not eligible for this operation."),
    "cod_policy_not_approved": (status.HTTP_409_CONFLICT, "COD authorization policy is not yet approved."),
    "legacy_order_not_supported": (status.HTTP_400_BAD_REQUEST, "Use legacy payment endpoints."),
    "payment_conflict": (status.HTTP_409_CONFLICT, "Payment conflict."),
}

_OPENAPI_ERRORS = {
    code: OpenApiResponse(MarketplacePaymentErrorSerializer, description=desc)
    for code, desc in {
        400: "Invalid input, identifier, or signature.",
        401: "Authentication required.",
        403: "Insufficient role or permission.",
        404: "Feature disabled or payment not found.",
        409: "Conflict, expired, partially cancelled, reconciliation required, or COD policy blocked.",
        429: "Rate limit exceeded.",
        503: "Gateway or payment service unavailable.",
    }.items()
}

_ORDER_ID = OpenApiParameter("order_id", OpenApiTypes.UUID, OpenApiParameter.PATH, required=True)
_PAYMENT_ID = OpenApiParameter("payment_id", OpenApiTypes.UUID, OpenApiParameter.PATH, required=True)


def _fail(http_status: int, code: str, detail: str) -> Response:
    return Response({"error_code": code, "detail": detail}, status=http_status)


# Parse Pagination
def _parse_pagination(params) -> tuple[int, int]:
    try:
        page = int(params.get("page", "1"))
        page_size = int(params.get("page_size", "20"))
    except (TypeError, ValueError) as exc:
        raise PaymentError("invalid_identifier") from exc
    if page < 1 or not (1 <= page_size <= 50):
        raise PaymentError("invalid_identifier")
    return page, page_size


# Parse Date
def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise PaymentError("invalid_identifier") from exc


# Customer Eligibility State
def _customer_eligibility_state(payment: Payment, *, now) -> str:
    order = payment.order
    if payment.reconciliation_required or payment.gateway_order_state == GatewayOrderState.UNKNOWN:
        return "reconciliation_required"
    if payment.status in (PaymentStatus.CAPTURED, PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED):
        return "payment_completed"
    if order.status == OrderStatus.CANCELLED:
        return "blocked_cancelled"
    if order.status == OrderStatus.EXPIRED or (
        payment.method == PaymentMethod.ONLINE and payment.expires_at and payment.expires_at <= now
    ):
        return "blocked_expired"
    if payment.status == PaymentStatus.AUTHORIZED or payment.gateway_order_state == GatewayOrderState.CREATING:
        return "payment_verification_pending"
    if payment.method == PaymentMethod.COD:
        return "cod_authorization_pending"
    if payment.gateway_order_state == GatewayOrderState.CREATED:
        return "gateway_order_available"
    return "eligible_to_initialize"


# Serialize Customer Payment
def _serialize_customer_payment(payment: Payment) -> dict:
    now = timezone.now()
    attempts = list(payment.attempts.order_by("attempt_number", "id"))
    eligibility = _customer_eligibility_state(payment, now=now)
    # Never expose a payable gateway handle when payment is expired, cancelled, or awaiting reconciliation.
    expose_gateway_order = eligibility not in (
        "reconciliation_required",
        "blocked_expired",
        "blocked_cancelled",
    )
    return {
        "id": payment.pk,
        "order_id": payment.order_id,
        "order_number": payment.order.order_number,
        "method": payment.method,
        "status": payment.status,
        "currency": payment.currency,
        "amount": payment.amount,
        "captured_amount": payment.captured_amount,
        "refunded_amount": payment.refunded_amount,
        "expires_at": payment.expires_at,
        "gateway": payment.gateway,
        "gateway_mode": payment.gateway_mode,
        "gateway_order_state": payment.gateway_order_state,
        "gateway_order_id": payment.gateway_order_id if expose_gateway_order else None,
        "reconciliation_required": payment.reconciliation_required,
        "payment_eligibility_status": eligibility,
        "is_payment_ready": False,
        "is_customer_purchasable": False,
        "attempts": attempts,
    }


# Serialize Admin Payment Summary
def _serialize_admin_payment_summary(payment: Payment) -> dict:
    return {
        "id": payment.pk,
        "order_id": payment.order_id,
        "order_number": payment.order.order_number,
        "method": payment.method,
        "status": payment.status,
        "currency": payment.currency,
        "amount": payment.amount,
        "captured_amount": payment.captured_amount,
        "refunded_amount": payment.refunded_amount,
        "gateway": payment.gateway,
        "gateway_mode": payment.gateway_mode,
        "gateway_order_state": payment.gateway_order_state,
        "gateway_order_id": payment.gateway_order_id,
        "reconciliation_required": payment.reconciliation_required,
        "created_at": payment.created_at,
        "expires_at": payment.expires_at,
    }


# Serialize Admin Payment Detail
def _serialize_admin_payment_detail(payment: Payment) -> dict:
    return {
        **_serialize_admin_payment_summary(payment),
        "reconciliation_reason": payment.reconciliation_reason,
        "last_reconciled_at": payment.last_reconciled_at,
        "order_status": payment.order.status,
        "order_payment_status": payment.order.payment_status,
        "attempts": list(payment.attempts.order_by("attempt_number", "id")),
    }


# Marketplace Payment Base Endpoint
class _MarketplacePaymentBaseView(APIView):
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
        if isinstance(exc, PaymentError):
            http_status, detail = _ERR_MAP.get(exc.code, (status.HTTP_409_CONFLICT, "Payment operation unavailable."))
            return _fail(http_status, exc.code, detail)
        if isinstance(exc, GatewayError):
            http_status = status.HTTP_403_FORBIDDEN if exc.code in ("online_disabled", "refund_disabled") else status.HTTP_503_SERVICE_UNAVAILABLE
            return _fail(http_status, exc.code if http_status == 403 else "gateway_unavailable", "Payment gateway unavailable.")
        if isinstance(exc, DatabaseError):
            return _fail(status.HTTP_503_SERVICE_UNAVAILABLE, "payment_unavailable", "Payment service temporarily unavailable.")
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
# 1. Customer Marketplace Payment APIs (/api/v1/payments/marketplace/...)
# ---------------------------------------------------------------------------


# Customer Mkt Payment Endpoint
class _CustomerMktPaymentView(_MarketplacePaymentBaseView):
    permission_classes = [IsAuthenticated, IsActiveCustomer]


# Customer Marketplace Payment Initiate Endpoint
class CustomerMarketplacePaymentInitiateView(_CustomerMktPaymentView):
    http_method_names = ["post", "options"]
    throttle_scope = "mkt_payments_initiate"

    @extend_schema(
        operation_id="marketplace_payments_initiate",
        tags=["Marketplace Payments (Customer)"],
        summary="Initialize or idempotently reuse marketplace parent-order payment",
        description=(
            "Reuses existing gateway_order_id when CREATED; never retries UNKNOWN states. "
            "Runs external gateway HTTP strictly outside DB transactions. "
            "For COD, initializes UNPAID Payment record without confirming or consuming stock."
        ),
        request=MarketplacePaymentInitiateInputSerializer,
        responses={200: MarketplacePaymentInitResponseSerializer, 201: MarketplacePaymentInitResponseSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request):
        disabled = marketplace_payments_disabled_response()
        if disabled is not None:
            return disabled
        ser = MarketplacePaymentInitiateInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        oid = ser.validated_data["order_id"]
        order = Order.objects.filter(pk=oid, customer=request.user, order_scope=OrderScope.MARKETPLACE).first()
        if order is None:
            return _fail(status.HTTP_404_NOT_FOUND, "payment_unavailable", "Payment not found.")

        if order.payment_method == PaymentMethod.COD:
            pay, created = mp.initialize_marketplace_payment(order_id=order.pk, actor=request.user, require_gates=True)
            payload = {
                "payment_id": pay.pk,
                "order_id": order.pk,
                "method": pay.method,
                "status": pay.status,
                "gateway": None,
                "gateway_mode": None,
                "gateway_order_state": pay.gateway_order_state,
                "gateway_order_id": None,
                "public_key_id": None,
                "amount_minor": pay.amount_minor,
                "currency": pay.currency,
                "expires_at": pay.expires_at,
                "reused": not created,
            }
            return Response(
                MarketplacePaymentInitResponseSerializer(payload).data,
                status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
            )

        result = mp.initiate_marketplace_online_payment(order_id=order.pk, actor=request.user, require_gates=True)
        pub_key = None
        try:
            pub_key = get_gateway().public_key_id()
        except GatewayError:
            pub_key = None
        payload = {
            "payment_id": result["payment_id"],
            "order_id": result["order_id"],
            "method": PaymentMethod.ONLINE,
            "status": result["status"],
            "gateway": result["gateway"],
            "gateway_mode": result["gateway_mode"],
            "gateway_order_state": GatewayOrderState.CREATED,
            "gateway_order_id": result["gateway_order_id"],
            "public_key_id": pub_key,
            "amount_minor": result["amount_minor"],
            "currency": result["currency"],
            "expires_at": result["expires_at"],
            "reused": result["reused"],
        }
        return Response(
            MarketplacePaymentInitResponseSerializer(payload).data,
            status=status.HTTP_200_OK if result["reused"] else status.HTTP_201_CREATED,
        )


# Customer Marketplace Payment Detail Endpoint
class CustomerMarketplacePaymentDetailView(_CustomerMktPaymentView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_payments_read"

    @extend_schema(
        operation_id="marketplace_payments_retrieve",
        tags=["Marketplace Payments (Customer)"],
        summary="Retrieve customer-owned marketplace payment state (read-only)",
        parameters=[_ORDER_ID],
        responses={200: MarketplacePaymentDetailSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, order_id: UUID):
        disabled = marketplace_payments_disabled_response()
        if disabled is not None:
            return disabled
        pay = (
            Payment.objects.select_related("order")
            .prefetch_related("attempts")
            .filter(order_id=order_id, order__customer=request.user, order__order_scope=OrderScope.MARKETPLACE)
            .first()
        )
        if pay is None:
            return _fail(status.HTTP_404_NOT_FOUND, "payment_unavailable", "Payment not found.")
        return Response(MarketplacePaymentDetailSerializer(_serialize_customer_payment(pay)).data)


# Customer Marketplace Payment Verify Endpoint
class CustomerMarketplacePaymentVerifyView(_CustomerMktPaymentView):
    http_method_names = ["post", "options"]
    throttle_scope = "mkt_payments_verify"

    @extend_schema(
        operation_id="marketplace_payments_verify",
        tags=["Marketplace Payments (Customer)"],
        summary="Verify marketplace online payment callback (authoritative gateway fetch)",
        description="Never trusts client-supplied payment success. Never logs or returns raw signatures.",
        parameters=[_ORDER_ID],
        request=MarketplacePaymentVerifyInputSerializer,
        responses={200: MarketplacePaymentVerifyResponseSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request, order_id: UUID):
        disabled = marketplace_payments_disabled_response()
        if disabled is not None:
            return disabled
        ser = MarketplacePaymentVerifyInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        attempt = mp.verify_marketplace_payment(
            order_id=order_id,
            actor=request.user,
            reported_order_id=d["razorpay_order_id"],
            payment_id=d["razorpay_payment_id"],
            signature=d["razorpay_signature"],
            require_gates=True,
        )
        pay = Payment.objects.select_related("order").get(pk=attempt.payment_id)
        payload = {
            "payment_id": pay.pk,
            "order_id": pay.order_id,
            "order_status": pay.order.status,
            "order_payment_status": pay.order.payment_status,
            "payment_status": pay.status,
            "attempt_id": attempt.pk,
            "attempt_status": attempt.status,
            "is_settlement": attempt.is_settlement,
            "reconciliation_required": attempt.reconciliation_required or pay.reconciliation_required,
        }
        return Response(MarketplacePaymentVerifyResponseSerializer(payload).data)


# Customer Marketplace COD Authorize Endpoint
class CustomerMarketplaceCODAuthorizeView(_CustomerMktPaymentView):
    http_method_names = ["post", "options"]
    throttle_scope = "mkt_payments_verify"

    @extend_schema(
        operation_id="marketplace_payments_cod_authorize",
        tags=["Marketplace Payments (Customer)"],
        summary="COD authorization boundary (fails closed pending approved COD policy)",
        parameters=[_ORDER_ID],
        request=EmptyMarketplacePaymentActionSerializer,
        responses={200: MarketplacePaymentDetailSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request, order_id: UUID):
        disabled = marketplace_payments_disabled_response()
        if disabled is not None:
            return disabled
        ser = EmptyMarketplacePaymentActionSerializer(data=request.data or {})
        ser.is_valid(raise_exception=True)
        mp.authorize_marketplace_cod(order_id=order_id, actor=request.user)


# ---------------------------------------------------------------------------
# 2. Admin Marketplace Payment APIs (/api/v1/admin/payments/marketplace/...)
#    Independent of customer-facing feature gates for financial reconciliation.
# ---------------------------------------------------------------------------


# Admin Mkt Payment Endpoint
class _AdminMktPaymentView(_MarketplacePaymentBaseView):
    permission_classes = [IsAuthenticated, HasMarketplacePaymentAdminPermission]


_ORDERING_MAP = {
    "created_at": "created_at",
    "-created_at": "-created_at",
    "amount": "amount",
    "-amount": "-amount",
}


# Admin Marketplace Payment List Endpoint
class AdminMarketplacePaymentListView(_AdminMktPaymentView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_payments_admin"
    required_permission = mp.PERM_MKT_PAYMENT_VIEW
    allowed_query_params = frozenset({
        "page", "page_size", "status", "method", "gateway",
        "gateway_order_state", "reconciliation_required",
        "order_number", "date_from", "date_to", "ordering",
    })

    @extend_schema(
        operation_id="admin_marketplace_payments_list",
        tags=["Marketplace Payments (Admin)"],
        summary="List marketplace payments (requires payments.marketplace.view; gate-independent)",
        responses={200: AdminMarketplacePaymentListSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request):
        page, page_size = _parse_pagination(request.query_params)
        qs = Payment.objects.select_related("order").filter(order__order_scope=OrderScope.MARKETPLACE)
        if raw := request.query_params.get("status"):
            if raw not in PaymentStatus.values:
                return _fail(400, "invalid_identifier", "Invalid status filter.")
            qs = qs.filter(status=raw)
        if raw := request.query_params.get("method"):
            if raw not in PaymentMethod.values:
                return _fail(400, "invalid_identifier", "Invalid method filter.")
            qs = qs.filter(method=raw)
        if raw := request.query_params.get("gateway"):
            qs = qs.filter(gateway=raw.strip().lower())
        if raw := request.query_params.get("gateway_order_state"):
            if raw not in GatewayOrderState.values:
                return _fail(400, "invalid_identifier", "Invalid gateway_order_state filter.")
            qs = qs.filter(gateway_order_state=raw)
        if raw := request.query_params.get("reconciliation_required"):
            if raw not in ("true", "false"):
                return _fail(400, "invalid_identifier", "reconciliation_required must be true or false.")
            qs = qs.filter(reconciliation_required=(raw == "true"))
        if raw := request.query_params.get("order_number"):
            qs = qs.filter(order__order_number__icontains=raw.strip())
        if d_from := _parse_date(request.query_params.get("date_from")):
            qs = qs.filter(created_at__date__gte=d_from)
        if d_to := _parse_date(request.query_params.get("date_to")):
            qs = qs.filter(created_at__date__lte=d_to)
        order_by = _ORDERING_MAP.get(request.query_params.get("ordering", "-created_at"))
        if order_by is None:
            return _fail(400, "invalid_identifier", "Invalid ordering value.")
        qs = qs.order_by(order_by, "pk")
        total = qs.count()
        rows = list(qs[(page - 1) * page_size : page * page_size])
        payload = {
            "count": total, "page": page, "page_size": page_size,
            "results": [_serialize_admin_payment_summary(p) for p in rows],
        }
        return Response(AdminMarketplacePaymentListSerializer(payload).data)


# Admin Marketplace Payment Detail Endpoint
class AdminMarketplacePaymentDetailView(_AdminMktPaymentView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_payments_admin"
    required_permission = mp.PERM_MKT_PAYMENT_VIEW

    @extend_schema(
        operation_id="admin_marketplace_payments_retrieve",
        tags=["Marketplace Payments (Admin)"],
        summary="Retrieve marketplace payment detail (requires payments.marketplace.view)",
        parameters=[_PAYMENT_ID],
        responses={200: AdminMarketplacePaymentDetailSerializer, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, payment_id: UUID):
        pay = (
            Payment.objects.select_related("order")
            .prefetch_related("attempts")
            .filter(pk=payment_id, order__order_scope=OrderScope.MARKETPLACE)
            .first()
        )
        if pay is None:
            return _fail(status.HTTP_404_NOT_FOUND, "payment_unavailable", "Payment not found.")
        return Response(AdminMarketplacePaymentDetailSerializer(_serialize_admin_payment_detail(pay)).data)


# Admin Marketplace Payment Attempts Endpoint
class AdminMarketplacePaymentAttemptsView(_AdminMktPaymentView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "mkt_payments_admin"
    required_permission = mp.PERM_MKT_PAYMENT_VIEW

    @extend_schema(
        operation_id="admin_marketplace_payments_attempts_list",
        tags=["Marketplace Payments (Admin)"],
        summary="List attempts for a marketplace payment (requires payments.marketplace.view)",
        parameters=[_PAYMENT_ID],
        responses={200: AdminMarketplaceAttemptSerializer(many=True), **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, payment_id: UUID):
        pay = Payment.objects.filter(pk=payment_id, order__order_scope=OrderScope.MARKETPLACE).first()
        if pay is None:
            return _fail(status.HTTP_404_NOT_FOUND, "payment_unavailable", "Payment not found.")
        attempts = list(PaymentAttempt.objects.filter(payment=pay).order_by("attempt_number", "id"))
        return Response(AdminMarketplaceAttemptSerializer(attempts, many=True).data)


# Admin Marketplace Payment Reconcile Endpoint
class AdminMarketplacePaymentReconcileView(_AdminMktPaymentView):
    http_method_names = ["post", "options"]
    throttle_scope = "mkt_payments_reconcile"
    required_permission = mp.PERM_MKT_PAYMENT_RECONCILE

    @extend_schema(
        operation_id="admin_marketplace_payments_reconcile",
        tags=["Marketplace Payments (Admin)"],
        summary="Reconcile marketplace payment or recover UNKNOWN gateway order (gate-independent)",
        description="Requires payments.marketplace.reconcile (no superuser bypass). Provide exactly one of gateway_order_id or payment_id.",
        parameters=[_PAYMENT_ID],
        request=MarketplacePaymentReconcileInputSerializer,
        responses={200: AdminMarketplacePaymentDetailSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request, payment_id: UUID):
        ser = MarketplacePaymentReconcileInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        pay = Payment.objects.filter(pk=payment_id, order__order_scope=OrderScope.MARKETPLACE).first()
        if pay is None:
            return _fail(status.HTTP_404_NOT_FOUND, "payment_unavailable", "Payment not found.")
        mp.reconcile_marketplace_payment(
            order_id=pay.order_id,
            actor=request.user,
            payment_id=d.get("payment_id"),
            gateway_order_id=d.get("gateway_order_id"),
        )
        fresh = Payment.objects.select_related("order").prefetch_related("attempts").get(pk=pay.pk)
        return Response(AdminMarketplacePaymentDetailSerializer(_serialize_admin_payment_detail(fresh)).data)
