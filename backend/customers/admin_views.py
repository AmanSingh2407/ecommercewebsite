"""Global Admin Customer Management REST APIs (FE-1B)."""

from __future__ import annotations

from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from customers import admin_services as service
from customers.admin_serializers import (
    AdminCustomerBlockInputSerializer,
    AdminCustomerBlockResponseSerializer,
    AdminCustomerDetailSerializer,
    AdminCustomerErrorSerializer,
    AdminCustomerListQuerySerializer,
    AdminCustomerPageSerializer,
    AdminCustomerStatsQuerySerializer,
    AdminCustomerStatsSerializer,
    AdminCustomerUnblockInputSerializer,
)

_ERR_STATUS = {
    "auth_required": status.HTTP_401_UNAUTHORIZED,
    "access_denied": status.HTTP_403_FORBIDDEN,
    "customer_not_found": status.HTTP_404_NOT_FOUND,
    "invalid_request": status.HTTP_400_BAD_REQUEST,
    "already_blocked": status.HTTP_409_CONFLICT,
    "suspended_cannot_unblock": status.HTTP_409_CONFLICT,
    "invalid_status_transition": status.HTTP_409_CONFLICT,
    "account_inactive": status.HTTP_409_CONFLICT,
}

_OPENAPI_ERRORS = {
    400: OpenApiResponse(AdminCustomerErrorSerializer, description="Invalid request parameters or payload."),
    401: OpenApiResponse(AdminCustomerErrorSerializer, description="Bearer JWT required or account unavailable."),
    403: OpenApiResponse(AdminCustomerErrorSerializer, description="Missing permission, vendor affiliation, or superuser bypass."),
    404: OpenApiResponse(AdminCustomerErrorSerializer, description="Customer not found in customer management scope."),
    409: OpenApiResponse(AdminCustomerErrorSerializer, description="Invalid customer account status transition."),
    429: OpenApiResponse(AdminCustomerErrorSerializer, description="Rate limit exceeded."),
}


def _fail(http_status: int, code: str, detail: str) -> Response:
    return Response({"error_code": code, "detail": detail}, status=http_status)


# Parse Query Params
def _parse_query_params(request, serializer_cls):
    query = request.query_params
    if any(len(values) != 1 for _, values in query.lists()):
        raise ValidationError({"query": ["Repeated query parameters are not allowed."]})
    ser = serializer_cls(data=query.dict())
    ser.is_valid(raise_exception=True)
    return ser.validated_data


# Base Admin Customer Endpoint
class _BaseAdminCustomerView(APIView):
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    parser_classes = [JSONParser]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def handle_exception(self, exc):
        if isinstance(exc, service.AdminCustomerError):
            http_status = _ERR_STATUS.get(exc.code, status.HTTP_400_BAD_REQUEST)
            return _fail(http_status, exc.code, exc.message)
        return super().handle_exception(exc)


# Admin Customer List Endpoint
class AdminCustomerListView(_BaseAdminCustomerView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "admin_customers_read"

    @extend_schema(
        operation_id="admin_customers_list",
        tags=["Admin Customers"],
        summary="List global customers",
        description=(
            "Requires Bearer JWT and unaffiliated non-superuser admin RBAC permission "
            "`customers.customer.view`. Excludes staff, superusers, active vendor members, "
            "and accounts holding active non-customer roles. Supports pagination (page_size 1-50), "
            "search (name, email, phone), status and registration date filters, and ordering."
        ),
        parameters=[AdminCustomerListQuerySerializer],
        responses={200: AdminCustomerPageSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
    )
    # GET Handler
    def get(self, request):
        filters = _parse_query_params(request, AdminCustomerListQuerySerializer)
        payload = service.list_customers(request.user, filters)
        return Response(AdminCustomerPageSerializer(payload).data)


# Admin Customer Stats Endpoint
class AdminCustomerStatsView(_BaseAdminCustomerView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "admin_customers_read"

    @extend_schema(
        operation_id="admin_customers_stats",
        tags=["Admin Customers"],
        summary="Get global customer statistics",
        description=(
            "Requires Bearer JWT and unaffiliated non-superuser admin RBAC permission "
            "`customers.customer.view`. Returns customer counts by account status and "
            "new registrations within the requested inclusive date range (defaults to the "
            "last 30 days)."
        ),
        parameters=[AdminCustomerStatsQuerySerializer],
        responses={200: AdminCustomerStatsSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
    )
    # GET Handler
    def get(self, request):
        filters = _parse_query_params(request, AdminCustomerStatsQuerySerializer)
        payload = service.get_customer_stats(request.user, filters)
        return Response(AdminCustomerStatsSerializer(payload).data)


# Admin Customer Detail Endpoint
class AdminCustomerDetailView(_BaseAdminCustomerView):
    http_method_names = ["get", "head", "options"]
    throttle_scope = "admin_customers_read"

    @extend_schema(
        operation_id="admin_customers_retrieve",
        tags=["Admin Customers"],
        summary="Get customer details and financial summary",
        description=(
            "Requires Bearer JWT and unaffiliated non-superuser admin RBAC permission "
            "`customers.customer.view`. Returns customer profile, account status, order "
            "summary, currency-separated verified payment aggregates, and recent orders. "
            "Never exposes passwords, OTPs, tokens, or sensitive credentials."
        ),
        responses={200: AdminCustomerDetailSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
    )
    # GET Handler
    def get(self, request, customer_id: int):
        payload = service.get_customer_detail(request.user, customer_id)
        return Response(AdminCustomerDetailSerializer(payload).data)


# Admin Customer Block Endpoint
class AdminCustomerBlockView(_BaseAdminCustomerView):
    http_method_names = ["post", "options"]
    throttle_scope = "admin_customers_write"

    @extend_schema(
        operation_id="admin_customers_block",
        tags=["Admin Customers"],
        summary="Block a customer account",
        description=(
            "Requires Bearer JWT and unaffiliated non-superuser admin RBAC permission "
            "`customers.customer.manage`. Requires a reason (5-500 chars). Sets account "
            "status to `blocked`, revokes all outstanding refresh tokens, immediately "
            "rejects existing access tokens via `AccountJWTAuthentication`, records an "
            "admin audit entry, and preserves all orders and financial records."
        ),
        request=AdminCustomerBlockInputSerializer,
        responses={200: AdminCustomerBlockResponseSerializer, **_OPENAPI_ERRORS},
        examples=[
            OpenApiExample(
                "Block request",
                value={"reason": "Repeated fraudulent chargeback disputes confirmed."},
                request_only=True,
            ),
        ],
    )
    # POST Handler
    def post(self, request, customer_id: int):
        ser = AdminCustomerBlockInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        payload = service.block_customer(
            request.user,
            customer_id,
            ser.validated_data["reason"],
        )
        return Response(AdminCustomerBlockResponseSerializer(payload).data)


# Admin Customer Unblock Endpoint
class AdminCustomerUnblockView(_BaseAdminCustomerView):
    http_method_names = ["post", "options"]
    throttle_scope = "admin_customers_write"

    @extend_schema(
        operation_id="admin_customers_unblock",
        tags=["Admin Customers"],
        summary="Unblock a blocked customer account",
        description=(
            "Requires Bearer JWT and unaffiliated non-superuser admin RBAC permission "
            "`customers.customer.manage`. Transitions `blocked` -> `active` only. "
            "Suspended accounts are explicitly rejected with HTTP 409 and are never "
            "unblocked implicitly."
        ),
        request=AdminCustomerUnblockInputSerializer,
        responses={200: AdminCustomerDetailSerializer, **_OPENAPI_ERRORS},
        examples=[
            OpenApiExample(
                "Unblock request",
                value={"reason": "Verified customer identity and resolved dispute."},
                request_only=True,
            ),
        ],
    )
    # POST Handler
    def post(self, request, customer_id: int):
        ser = AdminCustomerUnblockInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        payload = service.unblock_customer(
            request.user,
            customer_id,
            ser.validated_data.get("reason", ""),
        )
        return Response(AdminCustomerDetailSerializer(payload).data)
