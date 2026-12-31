"""Admin Gift Card Management & Read-Only Reconciliation DRF views (FE-1F Phase 3)."""

from __future__ import annotations

from uuid import UUID

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from gift_cards import admin_services as admin_gc
from gift_cards import services as gc
from gift_cards.admin_serializers import (
    AdminGiftCardDetailSerializer,
    AdminGiftCardListQuerySerializer,
    AdminGiftCardPageSerializer,
    AdminGiftCardPurchaseDetailSerializer,
    AdminGiftCardPurchaseListQuerySerializer,
    AdminGiftCardPurchasePageSerializer,
    AdminGiftCardReasonInputSerializer,
    AdminGiftCardReconciliationQuerySerializer,
    AdminGiftCardReconciliationResponseSerializer,
    AdminGiftCardStatsQuerySerializer,
    AdminGiftCardStatsSerializer,
    AdminGiftCardTransactionPageSerializer,
)
from gift_cards.serializers import GiftCardErrorSerializer, GiftCardPaginationQuerySerializer
from gift_cards.views import _gift_cards_disabled_response

_ERR_STATUS = {
    "auth_required": status.HTTP_401_UNAUTHORIZED,
    "access_denied": status.HTTP_403_FORBIDDEN,
    "card_not_found": status.HTTP_404_NOT_FOUND,
    "purchase_not_found": status.HTTP_404_NOT_FOUND,
    "invalid_request": status.HTTP_400_BAD_REQUEST,
    "invalid_status_transition": status.HTTP_409_CONFLICT,
    "card_expired": status.HTTP_409_CONFLICT,
}

_OPENAPI_ERRORS = {
    400: OpenApiResponse(GiftCardErrorSerializer, description="Invalid request parameters or payload."),
    401: OpenApiResponse(GiftCardErrorSerializer, description="Bearer JWT required."),
    403: OpenApiResponse(GiftCardErrorSerializer, description="Missing permission, vendor affiliation, or superuser bypass."),
    404: OpenApiResponse(GiftCardErrorSerializer, description="Feature disabled or gift card/purchase not found."),
    409: OpenApiResponse(GiftCardErrorSerializer, description="Invalid status transition or expired card."),
    429: OpenApiResponse(GiftCardErrorSerializer, description="Rate limit exceeded."),
}


def _fail(http_status: int, code: str, detail: str) -> Response:
    return Response({"error_code": code, "detail": detail}, status=http_status)


# Parse Query
def _parse_query(request, serializer_cls):
    query = request.query_params
    if any(len(values) != 1 for _, values in query.lists()):
        raise ValidationError({"query": ["Repeated query parameters are not allowed."]})
    ser = serializer_cls(data=query.dict())
    ser.is_valid(raise_exception=True)
    return ser.validated_data


# Base Admin Gift Card Endpoint
class _BaseAdminGiftCardView(APIView):
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]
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
        return super().handle_exception(exc)


# Admin Gift Card List Endpoint
class AdminGiftCardListView(_BaseAdminGiftCardView):
    throttle_scope = "admin_gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="admin_gift_cards_list",
        tags=["Admin Gift Cards"],
        parameters=[AdminGiftCardListQuerySerializer],
        responses={200: AdminGiftCardPageSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        description="Paginated admin gift card listing. Requires `GIFT_CARDS_ENABLED` and unaffiliated RBAC `gift_cards.card.view`. Always masks codes and omits PIN hashes/blind indexes.",
    )
    # GET Handler
    def get(self, request):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        filters = _parse_query(request, AdminGiftCardListQuerySerializer)
        payload = admin_gc.list_admin_gift_cards(request.user, filters)
        return Response(AdminGiftCardPageSerializer(payload).data)


# Admin Gift Card Stats Endpoint
class AdminGiftCardStatsView(_BaseAdminGiftCardView):
    throttle_scope = "admin_gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="admin_gift_cards_stats",
        tags=["Admin Gift Cards"],
        parameters=[AdminGiftCardStatsQuerySerializer],
        responses={200: AdminGiftCardStatsSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        description="Gift card counts by status and currency-separated balance summaries. Requires `gift_cards.reconciliation.view`.",
    )
    # GET Handler
    def get(self, request):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        filters = _parse_query(request, AdminGiftCardStatsQuerySerializer)
        payload = admin_gc.get_admin_gift_card_stats(request.user, filters)
        return Response(AdminGiftCardStatsSerializer(payload).data)


# Admin Gift Card Reconciliation Endpoint
class AdminGiftCardReconciliationView(_BaseAdminGiftCardView):
    throttle_scope = "admin_gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="admin_gift_cards_reconciliation",
        tags=["Admin Gift Cards"],
        parameters=[AdminGiftCardReconciliationQuerySerializer],
        responses={200: AdminGiftCardReconciliationResponseSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        description="Read-only ledger reconciliation verifying stored balances and sequence continuity against `GiftCardTransaction`. Requires `gift_cards.reconciliation.view`.",
    )
    # GET Handler
    def get(self, request):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        filters = _parse_query(request, AdminGiftCardReconciliationQuerySerializer)
        payload = admin_gc.get_admin_gift_card_reconciliation(request.user, filters)
        return Response(AdminGiftCardReconciliationResponseSerializer(payload).data)


# Admin Gift Card Purchase List Endpoint
class AdminGiftCardPurchaseListView(_BaseAdminGiftCardView):
    throttle_scope = "admin_gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="admin_gift_cards_purchases_list",
        tags=["Admin Gift Cards"],
        parameters=[AdminGiftCardPurchaseListQuerySerializer],
        responses={200: AdminGiftCardPurchasePageSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        description="Paginated admin list of gift card purchase orders. Requires `gift_cards.card.view`.",
    )
    # GET Handler
    def get(self, request):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        filters = _parse_query(request, AdminGiftCardPurchaseListQuerySerializer)
        payload = admin_gc.list_admin_gift_card_purchases(request.user, filters)
        return Response(AdminGiftCardPurchasePageSerializer(payload).data)


# Admin Gift Card Purchase Detail Endpoint
class AdminGiftCardPurchaseDetailView(_BaseAdminGiftCardView):
    throttle_scope = "admin_gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="admin_gift_cards_purchases_retrieve",
        tags=["Admin Gift Cards"],
        responses={200: AdminGiftCardPurchaseDetailSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        description="Retrieve a single gift card purchase order and masked card summary. Requires `gift_cards.card.view`.",
    )
    # GET Handler
    def get(self, request, purchase_id: UUID):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        payload = admin_gc.get_admin_gift_card_purchase_detail(request.user, purchase_id)
        return Response(AdminGiftCardPurchaseDetailSerializer(payload).data)


# Admin Gift Card Detail Endpoint
class AdminGiftCardDetailView(_BaseAdminGiftCardView):
    throttle_scope = "admin_gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="admin_gift_cards_retrieve",
        tags=["Admin Gift Cards"],
        responses={200: AdminGiftCardDetailSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        description="Retrieve masked gift card detail and admin audit history. Requires `gift_cards.card.view`.",
    )
    # GET Handler
    def get(self, request, card_id: UUID):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        payload = admin_gc.get_admin_gift_card_detail(request.user, card_id)
        return Response(AdminGiftCardDetailSerializer(payload).data)


# Admin Gift Card Transactions Endpoint
class AdminGiftCardTransactionsView(_BaseAdminGiftCardView):
    throttle_scope = "admin_gift_cards_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="admin_gift_cards_transactions_list",
        tags=["Admin Gift Cards"],
        parameters=[GiftCardPaginationQuerySerializer],
        responses={200: AdminGiftCardTransactionPageSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        description="Paginated immutable ledger entries for a gift card. Requires `gift_cards.card.view`.",
    )
    # GET Handler
    def get(self, request, card_id: UUID):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        filters = _parse_query(request, GiftCardPaginationQuerySerializer)
        payload = admin_gc.list_admin_gift_card_transactions(request.user, card_id, filters)
        return Response(AdminGiftCardTransactionPageSerializer(payload).data)


# Admin Gift Card Suspend Endpoint
class AdminGiftCardSuspendView(_BaseAdminGiftCardView):
    throttle_scope = "admin_gift_cards_write"
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="admin_gift_cards_suspend",
        tags=["Admin Gift Cards"],
        request=AdminGiftCardReasonInputSerializer,
        responses={200: AdminGiftCardDetailSerializer, **_OPENAPI_ERRORS},
        description="Suspend a gift card with mandatory reason (5-500 chars) and immutable audit log. Requires `gift_cards.card.manage`.",
    )
    # POST Handler
    def post(self, request, card_id: UUID):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        ser = AdminGiftCardReasonInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        payload = admin_gc.admin_suspend_gift_card(request.user, card_id, ser.validated_data["reason"])
        return Response(AdminGiftCardDetailSerializer(payload).data)


# Admin Gift Card Reactivate Endpoint
class AdminGiftCardReactivateView(_BaseAdminGiftCardView):
    throttle_scope = "admin_gift_cards_write"
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="admin_gift_cards_reactivate",
        tags=["Admin Gift Cards"],
        request=AdminGiftCardReasonInputSerializer,
        responses={200: AdminGiftCardDetailSerializer, **_OPENAPI_ERRORS},
        description="Reactivate a suspended non-expired gift card with mandatory reason and immutable audit log. Requires `gift_cards.card.manage`.",
    )
    # POST Handler
    def post(self, request, card_id: UUID):
        if (disabled := _gift_cards_disabled_response()) is not None:
            return disabled
        ser = AdminGiftCardReasonInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        payload = admin_gc.admin_reactivate_gift_card(request.user, card_id, ser.validated_data["reason"])
        return Response(AdminGiftCardDetailSerializer(payload).data)
