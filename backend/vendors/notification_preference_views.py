"""Thin DRF view for Seller Notification Preferences (SPA-7)."""

from __future__ import annotations

from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from vendors.notification_preference_serializers import (
    NotificationPreferenceErrorSerializer,
    NotificationPreferencesUpdateSerializer,
    VendorNotificationPreferencesResponseSerializer,
)
from vendors.notification_preference_services import (
    get_vendor_notification_preferences,
    update_vendor_notification_preferences,
)
from vendors.permissions import IsActiveVendorOwner
from vendors.services import VendorServiceError
from vendors.views import _error_response


# Vendor Notification Preferences Endpoint
class VendorNotificationPreferencesView(APIView):
    """OWNER-only seller notification preferences API (STAFF denied with 403)."""

    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsActiveVendorOwner]
    parser_classes = [JSONParser]
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "vendors_write" if self.request.method == "PATCH" else "vendors_read"
        return super().get_throttles()

    def finalize_response(self, request, response, *args, **kwargs):
        resp = super().finalize_response(request, response, *args, **kwargs)
        resp["Cache-Control"] = "private, no-store"
        return resp

    @extend_schema(
        operation_id="vendor_notification_preferences_retrieve",
        tags=["Seller Notification Preferences"],
        summary="Get effective seller notification preferences",
        description=(
            "Returns supported categories, dynamic channel availability, effective "
            "preferences (explicit saved vs defaults without writing rows on GET), "
            "mandatory/locked metadata, and allowed_actions. Active vendor OWNER only "
            "(STAFF denied). Preferences are stored for future dispatch integration; "
            "no live delivery consumer enforces them yet."
        ),
        responses={
            200: VendorNotificationPreferencesResponseSerializer,
            401: OpenApiResponse(NotificationPreferenceErrorSerializer, description="Authentication required"),
            403: OpenApiResponse(NotificationPreferenceErrorSerializer, description="Active vendor OWNER required"),
            404: OpenApiResponse(NotificationPreferenceErrorSerializer, description="Vendor not found"),
        },
    )
    # GET Handler
    def get(self, request):
        membership = request._vendor_membership
        try:
            payload = get_vendor_notification_preferences(actor=request.user, vendor_id=membership.vendor_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorNotificationPreferencesResponseSerializer(payload).data)

    @extend_schema(
        operation_id="vendor_notification_preferences_update",
        tags=["Seller Notification Preferences"],
        summary="Atomically update seller notification preferences",
        description=(
            "OWNER-only, all-or-nothing bulk update (1..50 entries). Rejects unknown "
            "categories/channels, duplicates, non-boolean enabled values, planned financial "
            "categories, unconfigured channels (IN_APP/PUSH/WHATSAPP), mandatory alerts "
            "(SECURITY_ALERT/VENDOR_ACCOUNT_UPDATE/KYC_UPDATE), and unexpected fields. "
            "Suspended vendors receive 403; closed vendors receive 409. Idempotent repeats "
            "skip redundant audit events."
        ),
        request=NotificationPreferencesUpdateSerializer,
        responses={
            200: VendorNotificationPreferencesResponseSerializer,
            400: OpenApiResponse(NotificationPreferenceErrorSerializer, description="Validation or locked preference error"),
            401: OpenApiResponse(NotificationPreferenceErrorSerializer, description="Authentication required"),
            403: OpenApiResponse(NotificationPreferenceErrorSerializer, description="OWNER required or suspended vendor"),
            409: OpenApiResponse(NotificationPreferenceErrorSerializer, description="Closed vendor or conflict"),
        },
        examples=[
            OpenApiExample(
                "BulkUpdatePreferences",
                value={
                    "preferences": [
                        {"category": "NEW_ORDER", "channel": "EMAIL", "enabled": True},
                        {"category": "MARKETING_ANNOUNCEMENT", "channel": "EMAIL", "enabled": False},
                    ]
                },
                request_only=True,
            ),
        ],
    )
    # PATCH Handler
    def patch(self, request):
        membership = request._vendor_membership
        serializer = NotificationPreferencesUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            payload = update_vendor_notification_preferences(
                actor=request.user,
                vendor_id=membership.vendor_id,
                preferences=serializer.validated_data["preferences"],
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorNotificationPreferencesResponseSerializer(payload).data)
