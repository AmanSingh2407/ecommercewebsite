"""Public Contact Us & Admin Inquiry Management DRF views (FE-1D)."""

from __future__ import annotations

from uuid import UUID

from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from content import contact_services as service
from content.contact_serializers import (
    AdminContactDetailSerializer,
    AdminContactListQuerySerializer,
    AdminContactPageSerializer,
    AdminContactStatsQuerySerializer,
    AdminContactStatsSerializer,
    AdminContactStatusUpdateInputSerializer,
    ContactErrorSerializer,
    ContactSubmissionInputSerializer,
    ContactSubmissionResponseSerializer,
)

_ERR_STATUS = {
    "auth_required": status.HTTP_401_UNAUTHORIZED,
    "access_denied": status.HTTP_403_FORBIDDEN,
    "not_found": status.HTTP_404_NOT_FOUND,
    "invalid_input": status.HTTP_400_BAD_REQUEST,
    "unsafe_content": status.HTTP_400_BAD_REQUEST,
    "spam_detected": status.HTTP_400_BAD_REQUEST,
    "duplicate_submission": status.HTTP_409_CONFLICT,
    "invalid_status_transition": status.HTTP_409_CONFLICT,
    "service_unavailable": status.HTTP_503_SERVICE_UNAVAILABLE,
}

_OPENAPI_ERRORS = {
    400: OpenApiResponse(ContactErrorSerializer, description="Validation, markup, or spam check failed."),
    401: OpenApiResponse(ContactErrorSerializer, description="Bearer JWT required."),
    403: OpenApiResponse(ContactErrorSerializer, description="Missing permission, vendor affiliation, or superuser bypass."),
    404: OpenApiResponse(ContactErrorSerializer, description="Contact inquiry not found."),
    409: OpenApiResponse(ContactErrorSerializer, description="Duplicate submission or invalid status transition."),
    429: OpenApiResponse(ContactErrorSerializer, description="Rate limit exceeded."),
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


# Optional Account JWT Authentication
class _OptionalAccountJWTAuthentication(AccountJWTAuthentication):
    """Allow anonymous submissions while attributing valid authenticated JWT users."""

    # Authenticate Request
    def authenticate(self, request):
        if not request.META.get("HTTP_AUTHORIZATION"):
            return None
        return super().authenticate(request)


# Optional Account JWT Authentication Scheme
class _OptionalAccountJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "content.contact_views._OptionalAccountJWTAuthentication"
    name = "optionalJwtAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
        }


# Base Contact Endpoint
class _BaseContactView(APIView):
    parser_classes = [JSONParser]
    throttle_classes = [ScopedRateThrottle]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def handle_exception(self, exc):
        if isinstance(exc, service.ContactError):
            http_status = _ERR_STATUS.get(exc.code, status.HTTP_400_BAD_REQUEST)
            return _fail(http_status, exc.code, exc.message)
        return super().handle_exception(exc)


# Public Contact Submit Endpoint
class PublicContactSubmitView(_BaseContactView):
    authentication_classes = [_OptionalAccountJWTAuthentication]
    permission_classes = [permissions.AllowAny]
    throttle_scope = "contact_submit"
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="public_contact_submit",
        tags=["Contact Us"],
        request=ContactSubmissionInputSerializer,
        responses={
            201: ContactSubmissionResponseSerializer,
            400: _OPENAPI_ERRORS[400],
            409: _OPENAPI_ERRORS[409],
            429: _OPENAPI_ERRORS[429],
        },
        description=(
            "Submit a Contact Us inquiry (authenticated or unauthenticated). "
            "Protected by rate throttling, honeypot check, 10-minute duplicate detection, "
            "header-injection validation, and HTML markup rejection. "
            "Returns a safe confirmation with a unique reference code; external email "
            "delivery remains disabled until provider approval."
        ),
    )
    # POST Handler
    def post(self, request):
        ser = ContactSubmissionInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        payload = service.submit_contact_message(
            full_name=d["full_name"],
            email=d["email"],
            phone=d.get("phone", ""),
            subject=d["subject"],
            message=d["message"],
            honeypot=d.get("website", ""),
            user=request.user,
        )
        return Response(
            ContactSubmissionResponseSerializer(payload).data,
            status=status.HTTP_201_CREATED,
        )


# Base Admin Contact Endpoint
class _BaseAdminContactView(_BaseContactView):
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated]


# Admin Contact List Endpoint
class AdminContactListView(_BaseAdminContactView):
    throttle_scope = "admin_contact_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="admin_contact_messages_list",
        tags=["Admin Contact Inquiries"],
        parameters=[AdminContactListQuerySerializer],
        responses={200: AdminContactPageSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        description=(
            "List Contact Us inquiries with pagination, search, status/date filters, and ordering. "
            "Requires Bearer JWT and unaffiliated non-superuser admin RBAC permission `content.contact.view`."
        ),
    )
    # GET Handler
    def get(self, request):
        filters = _parse_query(request, AdminContactListQuerySerializer)
        payload = service.list_contact_messages(request.user, filters)
        return Response(AdminContactPageSerializer(payload).data)


# Admin Contact Stats Endpoint
class AdminContactStatsView(_BaseAdminContactView):
    throttle_scope = "admin_contact_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="admin_contact_messages_stats",
        tags=["Admin Contact Inquiries"],
        parameters=[AdminContactStatsQuerySerializer],
        responses={200: AdminContactStatsSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        description=(
            "Get Contact Us inquiry counts by status and submissions in the requested inclusive "
            "date range (defaults to last 30 days). Requires `content.contact.view`."
        ),
    )
    # GET Handler
    def get(self, request):
        filters = _parse_query(request, AdminContactStatsQuerySerializer)
        payload = service.get_contact_stats(request.user, filters)
        return Response(AdminContactStatsSerializer(payload).data)


# Admin Contact Detail Endpoint
class AdminContactDetailView(_BaseAdminContactView):
    throttle_scope = "admin_contact_read"
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="admin_contact_messages_retrieve",
        tags=["Admin Contact Inquiries"],
        responses={200: AdminContactDetailSerializer, **{k: v for k, v in _OPENAPI_ERRORS.items() if k != 409}},
        description="Retrieve full details and immutable status history for a Contact Us inquiry. Requires `content.contact.view`.",
    )
    # GET Handler
    def get(self, request, message_id: UUID):
        payload = service.get_contact_message_detail(request.user, message_id)
        return Response(AdminContactDetailSerializer(payload).data)


# Admin Contact Status Update Endpoint
class AdminContactStatusUpdateView(_BaseAdminContactView):
    throttle_scope = "admin_contact_write"
    http_method_names = ["patch", "options"]

    @extend_schema(
        operation_id="admin_contact_messages_update_status",
        tags=["Admin Contact Inquiries"],
        request=AdminContactStatusUpdateInputSerializer,
        responses={200: AdminContactDetailSerializer, **_OPENAPI_ERRORS},
        description=(
            "Update Contact Us inquiry status (`NEW` -> `IN_PROGRESS`/`RESOLVED`/`CLOSED`, "
            "`IN_PROGRESS` -> `RESOLVED`/`CLOSED`, `RESOLVED` -> `IN_PROGRESS`/`CLOSED`; "
            "`CLOSED` is terminal) and append an immutable audit history record. "
            "Requires `content.contact.manage`."
        ),
    )
    # PATCH Handler
    def patch(self, request, message_id: UUID):
        ser = AdminContactStatusUpdateInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        payload = service.update_contact_message_status(
            request.user,
            message_id,
            target_status=ser.validated_data["status"],
            note=ser.validated_data.get("note", ""),
        )
        return Response(AdminContactDetailSerializer(payload).data)
