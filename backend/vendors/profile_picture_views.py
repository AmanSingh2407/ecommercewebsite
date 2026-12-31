"""Read-only Seller Panel view for personal account profile picture metadata (SPA-9).

Personal profile pictures are account-scoped (``accounts.User``), not vendor
storefront branding. Therefore any active vendor member (``OWNER`` or ``STAFF``)
may read their own personal profile picture status.

Upload (``POST``) and removal (``DELETE``) endpoints are intentionally NOT
registered because approved secure public-image storage, active malware scanning
(``AV_SCANNER_ENABLED=False``), and EXIF-stripping image re-encoding are not
configured in this build.
"""

from __future__ import annotations

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from accounts.profile_picture_services import get_profile_picture_status
from accounts.serializers import (
    ProfilePictureErrorSerializer,
    ProfilePictureStatusSerializer,
)
from vendors.permissions import IsActiveVendorMember


# Vendor Profile Picture Endpoint
class VendorProfilePictureView(APIView):
    """Read-only seller personal profile picture capability view (OWNER & STAFF)."""

    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsActiveVendorMember]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendors_read"

    def finalize_response(self, request, response, *args, **kwargs):
        resp = super().finalize_response(request, response, *args, **kwargs)
        resp["Cache-Control"] = "private, no-store"
        return resp

    @extend_schema(
        operation_id="vendor_profile_picture_retrieve",
        tags=["Seller Profile Picture"],
        summary="Get personal profile picture metadata and upload availability",
        description=(
            "Returns account-scoped profile picture metadata and capability flags for "
            "the authenticated active vendor member (OWNER or STAFF). Personal avatars "
            "are distinct from vendor storefront logos/banners. Upload and removal "
            "endpoints (POST/DELETE) are intentionally not exposed because secure media "
            "storage, active malware scanning (AV_SCANNER_ENABLED=False), and image "
            "sanitization are currently unconfigured. Rejects all query parameters."
        ),
        responses={
            200: ProfilePictureStatusSerializer,
            400: OpenApiResponse(ProfilePictureErrorSerializer, description="Unsupported query parameter"),
            401: OpenApiResponse(ProfilePictureErrorSerializer, description="Authentication required"),
            403: OpenApiResponse(ProfilePictureErrorSerializer, description="Active vendor membership required"),
        },
    )
    # GET Handler
    def get(self, request):
        if request.query_params:
            return Response(
                {"code": "INVALID_QUERY", "detail": "Query parameters are not supported."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        payload = get_profile_picture_status(user=request.user)
        return Response(ProfilePictureStatusSerializer(payload).data)
