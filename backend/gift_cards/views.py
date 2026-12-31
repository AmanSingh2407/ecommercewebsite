"""Customer-facing Gift Card REST APIs (FE-1F Phase 2).

All endpoints require:
1. Authenticated active customer Bearer JWT (``AccountJWTAuthentication`` + ``IsActiveCustomer``).
2. ``GIFT_CARDS_ENABLED=True`` feature gate (defaults ``False`` -> ``404 gift_cards_disabled``).

Financial execution remains strictly fail-closed:
- ``POST /purchase/`` requires ``GIFT_CARD_LIVE_PURCHASE_ENABLED=True`` (otherwise ``409 gift_card_purchase_disabled``).
- ``POST /redeem/`` requires ``GIFT_CARD_LIVE_REDEMPTION_ENABLED=True`` (otherwise ``409 gift_card_redemption_disabled``)
  AND always requires a valid ``checkout_session_id`` (standalone fund deduction is prohibited).
"""

from __future__ import annotations

from uuid import UUID

from django.conf import settings
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from cart.permissions import IsActiveCustomer
from core.security.exceptions import KeyConfigurationError
from gift_cards import services as gc
from gift_cards.codes import verify_gift_card_pin
from gift_cards.models import GiftCard, GiftCardPurchase, GiftCardStatus, GiftCardTransaction
from gift_cards.serializers import (
    GiftCardBalanceCheckInputSerializer,
    GiftCardBalanceResponseSerializer,
    GiftCardCustomerSerializer,
    GiftCardErrorSerializer,
    GiftCardListQuerySerializer,
    GiftCardPageSerializer,
    GiftCardPaginationQuerySerializer,
    GiftCardPurchaseCreateInputSerializer,
    GiftCardPurchasePageSerializer,
    GiftCardPurchaseSerializer,
    GiftCardRedeemInputSerializer,
    GiftCardTransactionPageSerializer,
)

_ERR_STATUS = {
    "gift_cards_disabled": status.HTTP_404_NOT_FOUND,
    "gift_card_purchase_disabled": status.HTTP_409_CONFLICT,
    "gift_card_redemption_disabled": status.HTTP_409_CONFLICT,
    "checkout_session_required": status.HTTP_409_CONFLICT,
    "card_not_found": status.HTTP_404_NOT_FOUND,
    "purchase_not_found": status.HTTP_404_NOT_FOUND,
    "gift_card_unavailable": status.HTTP_404_NOT_FOUND,
    "gift_card_lookup_unavailable": status.HTTP_503_SERVICE_UNAVAILABLE,
    "invalid_code": status.HTTP_400_BAD_REQUEST,
    "invalid_currency": status.HTTP_400_BAD_REQUEST,
    "invalid_amount": status.HTTP_400_BAD_REQUEST,
    "invalid_request": status.HTTP_400_BAD_REQUEST,
    "idempotency_conflict": status.HTTP_409_CONFLICT,
    "insufficient_balance": status.HTTP_409_CONFLICT,
    "currency_mismatch": status.HTTP_409_CONFLICT,
    "card_not_active": status.HTTP_409_CONFLICT,
    "card_expired": status.HTTP_409_CONFLICT,
    "ownership_denied": status.HTTP_404_NOT_FOUND,
}

_OPENAPI_ERRORS = {
    400: OpenApiResponse(GiftCardErrorSerializer, description="Invalid request parameters or payload."),
    401: OpenApiResponse(GiftCardErrorSerializer, description="Bearer JWT required."),
    403: OpenApiResponse(GiftCardErrorSerializer, description="Active customer account required."),
    404: OpenApiResponse(GiftCardErrorSerializer, description="Feature disabled or gift card/purchase not found."),
    409: OpenApiResponse(GiftCardErrorSerializer, description="Policy gate disabled, conflict, or invalid card state."),
    429: OpenApiResponse(GiftCardErrorSerializer, description="Rate limit exceeded."),
    503: OpenApiResponse(GiftCardErrorSerializer, description="Lookup key provider not configured."),
}

_IDEM_HEADER = OpenApiParameter(
    "Idempotency-Key",
    OpenApiTypes.STR,
    OpenApiParameter.HEADER,
    required=True,
    description="Unique client-supplied idempotency key (1-128 chars).",
)


def _fail(http_status: int, code: str, detail: str) -> Response:
    return Response({"error_code": code, "detail": detail}, status=http_status)


# Gift Cards Disabled Response
def _gift_cards_disabled_response() -> Response | None:
    if not getattr(settings, "GIFT_CARDS_ENABLED", False):
        return _fail(
            status.HTTP_404_NOT_FOUND,
            "gift_cards_disabled",
            "Gift cards are not enabled.",
        )
    return None


# Parse Query
def _parse_query(request, serializer_cls):
    query = request.query_params
    if any(len(values) != 1 for _, values in query.lists()):
        raise ValidationError({"query": ["Repeated query parameters are not allowed."]})
    ser = serializer_cls(data=query.dict())
    ser.is_valid(raise_exception=True)
    return ser.validated_data


# Serialize Card
def _serialize_card(card: GiftCard) -> dict:
    return {
        "id": card.pk,
        "serial_number": card.serial_number,
        "masked_code": card.masked_code,
        "currency": card.currency,
        "initial_amount_minor": card.initial_amount_minor,
        "available_balance_minor": card.available_balance_minor,
        "reserved_balance_minor": card.reserved_balance_minor,
        "status": card.status,
        "claimed_at": card.claimed_at,
        "activated_at": card.activated_at,
        "expires_at": card.expires_at,
        "created_at": card.created_at,
    }


# Serialize Purchase
def _serialize_purchase(purchase: GiftCardPurchase) -> dict:
    return {
        "id": purchase.pk,
        "purchase_number": purchase.purchase_number,
        "currency": purchase.currency,
        "amount_minor": purchase.amount_minor,
        "delivery_mode": purchase.delivery_mode,
        "recipient_email": purchase.recipient_email,
        "status": purchase.status,
        "payment_required": purchase.status == GiftCardPurchase.Status.PENDING_PAYMENT,
        "live_purchase_enabled": bool(getattr(settings, "GIFT_CARD_LIVE_PURCHASE_ENABLED", False)),
        "expires_at": purchase.expires_at,
        "activated_at": purchase.activated_at,
        "created_at": purchase.created_at,
    }


# Serialize Tx
def _serialize_tx(tx: GiftCardTransaction) -> dict:
    return {
        "id": tx.pk,
        "sequence": tx.sequence,
        "tx_type": tx.tx_type,
        "currency": tx.currency,
        "amount_minor": tx.amount_minor,
        "available_delta_minor": tx.available_delta_minor,
        "reserved_delta_minor": tx.reserved_delta_minor,
        "available_after_minor": tx.available_after_minor,
        "reserved_after_minor": tx.reserved_after_minor,
        "reason": tx.reason,
        "recorded_at": tx.recorded_at,
    }


# Base Gift Card Endpoint
class _BaseGiftCardView(APIView):
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated, IsActiveCustomer]
    parser_classes = [JSONParser]
    throttle_classes = [ScopedRateThrottle]

    def finalize_response(self, request, response, *args, **kwargs):
        resp = super().finalize_response(request, response, *args, **kwargs)
        resp["Cache-Control"] = "private, no-store"
        return resp

    def handle_exception(self, exc):
        if isinstance(exc, gc.GiftCardError):
            http_status = _ERR_STATUS.get(exc.code, status.HTTP_400_BAD_REQUEST)
            return _fail(http_status, exc.code, exc.message)
        if isinstance(exc, KeyConfigurationError):
            return _fail(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "gift_card_lookup_unavailable",
                "Gift card security lookup keys are not configured.",
            )
        return super().handle_exception(exc)


# Customer Gift Card List Endpoint
class CustomerGiftCardListView(_BaseGiftCardView):
    throttle_scope = "gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="gift_cards_list",
        tags=["Gift Cards (Customer)"],
        parameters=[GiftCardListQuerySerializer],
        responses={200: GiftCardPageSerializer, **_OPENAPI_ERRORS},
        description=(
            "List gift cards claimed by the authenticated customer. Always masks codes "
            "and omits internal cryptographic fields. Feature-gated by `GIFT_CARDS_ENABLED`."
        ),
    )
    # GET Handler
    def get(self, request):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        filters = _parse_query(request, GiftCardListQuerySerializer)
        qs = GiftCard.objects.filter(claimed_by_id=request.user.pk)
        if status_filter := filters.get("status"):
            qs = qs.filter(status=status_filter)
        if currency_filter := filters.get("currency"):
            qs = qs.filter(currency=currency_filter.upper())
        qs = qs.order_by("-created_at", "-id")
        page = filters["page"]
        page_size = filters["page_size"]
        total = qs.count()
        offset = (page - 1) * page_size
        rows = list(qs[offset : offset + page_size])
        return Response(
            GiftCardPageSerializer({
                "count": total,
                "page": page,
                "page_size": page_size,
                "results": [_serialize_card(c) for c in rows],
            }).data
        )


# Customer Gift Card Detail Endpoint
class CustomerGiftCardDetailView(_BaseGiftCardView):
    throttle_scope = "gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="gift_cards_retrieve",
        tags=["Gift Cards (Customer)"],
        responses={200: GiftCardCustomerSerializer, **_OPENAPI_ERRORS},
        description=(
            "Retrieve details for a single gift card owned by the authenticated customer. "
            "Cross-customer or unclaimed card IDs return masked `404 card_not_found`."
        ),
    )
    # GET Handler
    def get(self, request, card_id: UUID):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        card = GiftCard.objects.filter(pk=card_id, claimed_by_id=request.user.pk).first()
        if card is None:
            return _fail(status.HTTP_404_NOT_FOUND, "card_not_found", "Gift card not found.")
        return Response(GiftCardCustomerSerializer(_serialize_card(card)).data)


# Customer Gift Card Transactions Endpoint
class CustomerGiftCardTransactionsView(_BaseGiftCardView):
    throttle_scope = "gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="gift_cards_transactions_list",
        tags=["Gift Cards (Customer)"],
        parameters=[GiftCardPaginationQuerySerializer],
        responses={200: GiftCardTransactionPageSerializer, **_OPENAPI_ERRORS},
        description=(
            "Paginated immutable transaction history for a gift card owned by the "
            "authenticated customer."
        ),
    )
    # GET Handler
    def get(self, request, card_id: UUID):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        filters = _parse_query(request, GiftCardPaginationQuerySerializer)
        if not GiftCard.objects.filter(pk=card_id, claimed_by_id=request.user.pk).exists():
            return _fail(status.HTTP_404_NOT_FOUND, "card_not_found", "Gift card not found.")
        qs = GiftCardTransaction.objects.filter(gift_card_id=card_id).order_by("-sequence")
        page = filters["page"]
        page_size = filters["page_size"]
        total = qs.count()
        offset = (page - 1) * page_size
        rows = list(qs[offset : offset + page_size])
        return Response(
            GiftCardTransactionPageSerializer({
                "count": total,
                "page": page,
                "page_size": page_size,
                "results": [_serialize_tx(t) for t in rows],
            }).data
        )


# Customer Gift Card Purchase Create Endpoint
class CustomerGiftCardPurchaseCreateView(_BaseGiftCardView):
    throttle_scope = "gift_cards_write"
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="gift_cards_purchase_create",
        tags=["Gift Cards (Customer)"],
        parameters=[_IDEM_HEADER],
        request=GiftCardPurchaseCreateInputSerializer,
        responses={201: GiftCardPurchaseSerializer, 200: GiftCardPurchaseSerializer, **_OPENAPI_ERRORS},
        description=(
            "Initiate a non-vendor gift card purchase order in `PENDING_PAYMENT` state. "
            "Requires `Idempotency-Key` header. Never activates a card directly. "
            "Fails closed with `409 gift_card_purchase_disabled` while "
            "`GIFT_CARD_LIVE_PURCHASE_ENABLED=False` (pending GC-P01–GC-P05)."
        ),
    )
    # POST Handler
    def post(self, request):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        idem_key = (request.headers.get("Idempotency-Key") or "").strip()
        if not idem_key or len(idem_key) > 128:
            return _fail(
                status.HTTP_400_BAD_REQUEST,
                "invalid_request",
                "A valid Idempotency-Key header (1-128 chars) is required.",
            )
        ser = GiftCardPurchaseCreateInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        purchase, reused = gc.create_gift_card_purchase(
            purchaser=request.user,
            currency=d["currency"],
            amount_minor=d["amount_minor"],
            idempotency_key=idem_key,
            delivery_mode=d.get("delivery_mode", "SELF"),
            recipient_email=d.get("recipient_email", ""),
            require_live_gate=True,
        )
        http_code = status.HTTP_200_OK if reused else status.HTTP_201_CREATED
        return Response(GiftCardPurchaseSerializer(_serialize_purchase(purchase)).data, status=http_code)


# Customer Gift Card Purchase List Endpoint
class CustomerGiftCardPurchaseListView(_BaseGiftCardView):
    throttle_scope = "gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="gift_cards_purchases_list",
        tags=["Gift Cards (Customer)"],
        parameters=[GiftCardPaginationQuerySerializer],
        responses={200: GiftCardPurchasePageSerializer, **_OPENAPI_ERRORS},
        description="List gift card purchase orders initiated by the authenticated customer.",
    )
    # GET Handler
    def get(self, request):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        filters = _parse_query(request, GiftCardPaginationQuerySerializer)
        qs = GiftCardPurchase.objects.filter(purchaser_id=request.user.pk).order_by("-created_at", "-id")
        page = filters["page"]
        page_size = filters["page_size"]
        total = qs.count()
        offset = (page - 1) * page_size
        rows = list(qs[offset : offset + page_size])
        return Response(
            GiftCardPurchasePageSerializer({
                "count": total,
                "page": page,
                "page_size": page_size,
                "results": [_serialize_purchase(p) for p in rows],
            }).data
        )


# Customer Gift Card Purchase Detail Endpoint
class CustomerGiftCardPurchaseDetailView(_BaseGiftCardView):
    throttle_scope = "gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="gift_cards_purchases_retrieve",
        tags=["Gift Cards (Customer)"],
        responses={200: GiftCardPurchaseSerializer, **_OPENAPI_ERRORS},
        description="Retrieve status of a single gift card purchase owned by the authenticated customer.",
    )
    # GET Handler
    def get(self, request, purchase_id: UUID):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        purchase = GiftCardPurchase.objects.filter(pk=purchase_id, purchaser_id=request.user.pk).first()
        if purchase is None:
            return _fail(status.HTTP_404_NOT_FOUND, "purchase_not_found", "Gift card purchase not found.")
        return Response(GiftCardPurchaseSerializer(_serialize_purchase(purchase)).data)


# Customer Gift Card Balance Check Endpoint
class CustomerGiftCardBalanceCheckView(_BaseGiftCardView):
    throttle_scope = "gift_cards_lookup"
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="gift_cards_balance_check",
        tags=["Gift Cards (Customer)"],
        request=GiftCardBalanceCheckInputSerializer,
        responses={200: GiftCardBalanceResponseSerializer, **_OPENAPI_ERRORS},
        description=(
            "Strictly rate-limited (`5/minute`) balance check using rotation-safe HMAC "
            "blind-index lookup and optional PIN verification. Nonexistent, wrong-PIN, "
            "and other customers' claimed cards all return masked `404 gift_card_unavailable`. "
            "Never reveals internal suspension notes or cryptographic hashes."
        ),
    )
    # POST Handler
    def post(self, request):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        ser = GiftCardBalanceCheckInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data

        try:
            card = gc.lookup_gift_card_by_code(d["code"])
        except gc.GiftCardError:
            return _fail(status.HTTP_404_NOT_FOUND, "gift_card_unavailable", "Gift card unavailable.")

        if card is None:
            return _fail(status.HTTP_404_NOT_FOUND, "gift_card_unavailable", "Gift card unavailable.")

        if card.claimed_by_id is not None and card.claimed_by_id != request.user.pk:
            return _fail(status.HTTP_404_NOT_FOUND, "gift_card_unavailable", "Gift card unavailable.")

        if not verify_gift_card_pin(d.get("pin", ""), card.pin_hash):
            return _fail(status.HTTP_404_NOT_FOUND, "gift_card_unavailable", "Gift card unavailable.")

        now = timezone.now()
        effective_status = card.status
        if effective_status == GiftCardStatus.ACTIVE and card.expires_at is not None and card.expires_at <= now:
            effective_status = GiftCardStatus.EXPIRED
        is_usable = (
            effective_status == GiftCardStatus.ACTIVE
            and card.available_balance_minor > 0
        )
        return Response(
            GiftCardBalanceResponseSerializer({
                "serial_number": card.serial_number,
                "masked_code": card.masked_code,
                "currency": card.currency,
                "available_balance_minor": card.available_balance_minor,
                "reserved_balance_minor": card.reserved_balance_minor,
                "status": effective_status,
                "is_usable": is_usable,
                "expires_at": card.expires_at,
                "live_redemption_enabled": bool(getattr(settings, "GIFT_CARD_LIVE_REDEMPTION_ENABLED", False)),
            }).data
        )


# Customer Gift Card Redeem Endpoint
class CustomerGiftCardRedeemView(_BaseGiftCardView):
    throttle_scope = "gift_cards_write"
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="gift_cards_redeem",
        tags=["Gift Cards (Customer)"],
        request=GiftCardRedeemInputSerializer,
        responses={409: _OPENAPI_ERRORS[409], **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        description=(
            "Controlled gift card redemption endpoint. Always fails closed with "
            "`409 gift_card_redemption_disabled` while `GIFT_CARD_LIVE_REDEMPTION_ENABLED=False` "
            "(pending GC-P01–GC-P04 regulatory, GST, and refund policy sign-off). "
            "Standalone balance deduction without a valid `checkout_session_id` is prohibited."
        ),
    )
    # POST Handler
    def post(self, request):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        ser = GiftCardRedeemInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if not getattr(settings, "GIFT_CARD_LIVE_REDEMPTION_ENABLED", False):
            return _fail(
                status.HTTP_409_CONFLICT,
                "gift_card_redemption_disabled",
                "Gift card redemption is disabled pending policy approval (GC-P01–GC-P04).",
            )
        if not ser.validated_data.get("checkout_session_id"):
            return _fail(
                status.HTTP_409_CONFLICT,
                "checkout_session_required",
                "Standalone gift card redemption without a checkout session is not permitted.",
            )
        return _fail(
            status.HTTP_409_CONFLICT,
            "gift_card_redemption_disabled",
            "Checkout split-tender redemption integration is scheduled for Phase 4.",
        )
