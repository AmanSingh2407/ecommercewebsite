"""Thin DRF views for Seller Store Profile, Store Media & Public Storefront APIs (SPA-6 + SPA-12F)."""

from __future__ import annotations

from django.conf import settings
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import permissions, status
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from media_assets.http import (
    media_error_response as _media_error_response,
    streaming_image_response as _streaming_image_response,
)
from media_assets.profile_store_media import MediaPipelineError
from vendors.permissions import IsActiveVendorOwner
from vendors.services import VendorServiceError
from vendors.store_profile_serializers import (
    PublicVendorStoreProfileSerializer,
    StoreMediaSlotSerializer,
    StoreMediaUploadSerializer,
    StoreProfileErrorSerializer,
    VendorStoreProfileSerializer,
    VendorStoreProfileUpdateSerializer,
)
from vendors.store_profile_services import (
    get_public_vendor_store_profile,
    get_vendor_store_media_status,
    get_vendor_store_profile,
    remove_vendor_store_media,
    stream_public_store_media,
    stream_vendor_store_media,
    update_vendor_store_profile,
    upload_vendor_store_media,
)
from vendors.views import _error_response


# Vendor Store Profile Endpoint
class VendorStoreProfileView(APIView):
    """Seller-owned storefront profile view (OWNER-only; STAFF denied with 403)."""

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
        operation_id="vendor_store_profile_retrieve",
        tags=["Seller Store Profile"],
        summary="Get authenticated vendor store profile",
        description=(
            "Returns the seller-safe storefront profile, KYC verification boolean, "
            "media slot metadata & runtime capabilities, and server-derived allowed_actions. "
            "Active vendor OWNER only (STAFF denied)."
        ),
        responses={
            200: VendorStoreProfileSerializer,
            401: OpenApiResponse(StoreProfileErrorSerializer, description="Authentication required"),
            403: OpenApiResponse(StoreProfileErrorSerializer, description="Active vendor OWNER required"),
            404: OpenApiResponse(StoreProfileErrorSerializer, description="Vendor not found"),
        },
    )
    # GET Handler
    def get(self, request):
        membership = request._vendor_membership
        try:
            payload = get_vendor_store_profile(actor=request.user, vendor_id=membership.vendor_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorStoreProfileSerializer(payload).data)

    @extend_schema(
        operation_id="vendor_store_profile_partial_update",
        tags=["Seller Store Profile"],
        summary="Update editable vendor store profile fields",
        description=(
            "OWNER-only. Accepts only store_name, store_description, public_email, "
            "public_phone, website_url (HTTPS only), public_address, and social_links "
            "(approved HTTPS domains: facebook, instagram, linkedin, youtube, x). "
            "Protected fields (slug, commission_rate, status, vendor_id, legal/KYC/bank/"
            "RBAC/media fields) are rejected with 400. Suspended vendors receive 403; "
            "closed vendors receive 409. Logs STORE_PROFILE_UPDATED in VendorStatusHistory."
        ),
        request=VendorStoreProfileUpdateSerializer,
        responses={
            200: VendorStoreProfileSerializer,
            400: OpenApiResponse(StoreProfileErrorSerializer, description="Validation error or protected field"),
            401: OpenApiResponse(StoreProfileErrorSerializer, description="Authentication required"),
            403: OpenApiResponse(StoreProfileErrorSerializer, description="OWNER required or suspended vendor"),
            409: OpenApiResponse(StoreProfileErrorSerializer, description="Closed vendor or conflict"),
        },
        examples=[
            OpenApiExample(
                "UpdateStoreProfile",
                value={
                    "store_name": "MindManthan Crafts",
                    "store_description": "Handmade home goods.",
                    "public_email": "hello@example.invalid",
                    "public_phone": "+91 9876543210",
                    "website_url": "https://example.com",
                    "public_address": {"city": "Bengaluru", "state": "Karnataka", "postal_code": "560001", "country": "IN"},
                    "social_links": {"instagram": "https://instagram.com/example"},
                },
                request_only=True,
            ),
        ],
    )
    # PATCH Handler
    def patch(self, request):
        membership = request._vendor_membership
        serializer = VendorStoreProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            payload = update_vendor_store_profile(
                actor=request.user,
                vendor_id=membership.vendor_id,
                updates=serializer.validated_data,
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorStoreProfileSerializer(payload).data)


# Base Vendor Store Media Endpoint
class _BaseVendorStoreMediaView(APIView):
    slot = ""
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsActiveVendorOwner]
    parser_classes = [MultiPartParser]
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "store_media_read" if self.request.method == "GET" else "store_media_write"
        return super().get_throttles()

    def finalize_response(self, request, response, *args, **kwargs):
        resp = super().finalize_response(request, response, *args, **kwargs)
        resp["Cache-Control"] = "private, no-store"
        resp["X-Content-Type-Options"] = "nosniff"
        return resp

    def _get_slot(self, request):
        if request.query_params:
            return Response(
                {"code": "INVALID_QUERY", "detail": "Query parameters are not supported."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        membership = request._vendor_membership
        try:
            payload = get_vendor_store_media_status(
                actor=request.user, vendor_id=membership.vendor_id, slot=self.slot
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(StoreMediaSlotSerializer(payload).data)

    def _post_slot(self, request):
        membership = request._vendor_membership
        serializer = StoreMediaUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        uploaded = serializer.validated_data["file"]
        try:
            payload = upload_vendor_store_media(
                actor=request.user,
                vendor_id=membership.vendor_id,
                slot=self.slot,
                stream=uploaded.file if hasattr(uploaded, "file") else uploaded,
                declared_content_type=getattr(uploaded, "content_type", None),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        except MediaPipelineError as exc:
            return _media_error_response(exc)
        return Response(StoreMediaSlotSerializer(payload).data, status=status.HTTP_200_OK)

    def _delete_slot(self, request):
        membership = request._vendor_membership
        try:
            payload = remove_vendor_store_media(
                actor=request.user, vendor_id=membership.vendor_id, slot=self.slot
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        except MediaPipelineError as exc:
            return _media_error_response(exc)
        return Response(StoreMediaSlotSerializer(payload).data, status=status.HTTP_200_OK)


# Vendor Store Logo Endpoint
class VendorStoreLogoView(_BaseVendorStoreMediaView):
    """OWNER-only vendor store logo metadata, upload/replace, and removal (SPA-12F)."""

    slot = "logo"

    @extend_schema(
        operation_id="vendor_store_logo_retrieve",
        tags=["Seller Store Profile"],
        summary="Get vendor store logo metadata and capabilities",
        responses={200: StoreMediaSlotSerializer, 400: StoreProfileErrorSerializer, 401: StoreProfileErrorSerializer, 403: StoreProfileErrorSerializer},
    )
    # GET Handler
    def get(self, request):
        return self._get_slot(request)

    @extend_schema(
        operation_id="vendor_store_logo_upload",
        tags=["Seller Store Profile"],
        summary="Upload or replace vendor store logo",
        request={"multipart/form-data": StoreMediaUploadSerializer},
        responses={
            200: StoreMediaSlotSerializer,
            400: StoreProfileErrorSerializer,
            401: StoreProfileErrorSerializer,
            403: StoreProfileErrorSerializer,
            409: StoreProfileErrorSerializer,
            413: StoreProfileErrorSerializer,
            415: StoreProfileErrorSerializer,
            422: StoreProfileErrorSerializer,
            503: StoreProfileErrorSerializer,
        },
    )
    # POST Handler
    def post(self, request):
        return self._post_slot(request)

    @extend_schema(
        operation_id="vendor_store_logo_delete",
        tags=["Seller Store Profile"],
        summary="Remove active vendor store logo association",
        responses={200: StoreMediaSlotSerializer, 401: StoreProfileErrorSerializer, 403: StoreProfileErrorSerializer, 409: StoreProfileErrorSerializer},
    )
    # Delete Enforcement
    def delete(self, request):
        return self._delete_slot(request)


# Vendor Store Banner Endpoint
class VendorStoreBannerView(_BaseVendorStoreMediaView):
    """OWNER-only vendor store banner metadata, upload/replace, and removal (SPA-12F)."""

    slot = "banner"

    @extend_schema(
        operation_id="vendor_store_banner_retrieve",
        tags=["Seller Store Profile"],
        summary="Get vendor store banner metadata and capabilities",
        responses={200: StoreMediaSlotSerializer, 400: StoreProfileErrorSerializer, 401: StoreProfileErrorSerializer, 403: StoreProfileErrorSerializer},
    )
    # GET Handler
    def get(self, request):
        return self._get_slot(request)

    @extend_schema(
        operation_id="vendor_store_banner_upload",
        tags=["Seller Store Profile"],
        summary="Upload or replace vendor store banner",
        request={"multipart/form-data": StoreMediaUploadSerializer},
        responses={
            200: StoreMediaSlotSerializer,
            400: StoreProfileErrorSerializer,
            401: StoreProfileErrorSerializer,
            403: StoreProfileErrorSerializer,
            409: StoreProfileErrorSerializer,
            413: StoreProfileErrorSerializer,
            415: StoreProfileErrorSerializer,
            422: StoreProfileErrorSerializer,
            503: StoreProfileErrorSerializer,
        },
    )
    # POST Handler
    def post(self, request):
        return self._post_slot(request)

    @extend_schema(
        operation_id="vendor_store_banner_delete",
        tags=["Seller Store Profile"],
        summary="Remove active vendor store banner association",
        responses={200: StoreMediaSlotSerializer, 401: StoreProfileErrorSerializer, 403: StoreProfileErrorSerializer, 409: StoreProfileErrorSerializer},
    )
    # Delete Enforcement
    def delete(self, request):
        return self._delete_slot(request)


# Base Vendor Store Media Content Endpoint
class _BaseVendorStoreMediaContentView(APIView):
    slot = ""
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsActiveVendorOwner]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "store_media_read"

    def _stream(self, request):
        membership = request._vendor_membership
        try:
            stream_res = stream_vendor_store_media(
                actor=request.user, vendor_id=membership.vendor_id, slot=self.slot
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        except MediaPipelineError as exc:
            return _media_error_response(exc)
        return _streaming_image_response(stream_res)


# Vendor Store Logo Content Endpoint
class VendorStoreLogoContentView(_BaseVendorStoreMediaContentView):
    slot = "logo"

    @extend_schema(
        operation_id="vendor_store_logo_content",
        tags=["Seller Store Profile"],
        summary="Stream authenticated vendor's store logo",
        responses={200: OpenApiResponse(description="Sanitized image stream"), 401: StoreProfileErrorSerializer, 403: StoreProfileErrorSerializer, 404: StoreProfileErrorSerializer, 503: StoreProfileErrorSerializer},
    )
    # GET Handler
    def get(self, request):
        return self._stream(request)


# Vendor Store Banner Content Endpoint
class VendorStoreBannerContentView(_BaseVendorStoreMediaContentView):
    slot = "banner"

    @extend_schema(
        operation_id="vendor_store_banner_content",
        tags=["Seller Store Profile"],
        summary="Stream authenticated vendor's store banner",
        responses={200: OpenApiResponse(description="Sanitized image stream"), 401: StoreProfileErrorSerializer, 403: StoreProfileErrorSerializer, 404: StoreProfileErrorSerializer, 503: StoreProfileErrorSerializer},
    )
    # GET Handler
    def get(self, request):
        return self._stream(request)


# Public Vendor Store Profile Endpoint
class PublicVendorStoreProfileView(APIView):
    """Public storefront projection for ACTIVE vendors (feature-gated)."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "marketplace_read"

    @extend_schema(
        operation_id="marketplace_public_store_profile",
        tags=["Marketplace Storefront"],
        summary="Get public vendor store profile",
        description=(
            "Returns strictly approved public storefront fields and eligible logo/banner "
            "metadata for ACTIVE vendors. Requires MARKETPLACE_PUBLIC_CATALOG_ENABLED=true "
            "(returns 404 when disabled). Never exposes private account avatars or documents."
        ),
        responses={
            200: PublicVendorStoreProfileSerializer,
            404: OpenApiResponse(StoreProfileErrorSerializer, description="Disabled or store not found"),
        },
    )
    # GET Handler
    def get(self, request, slug: str):
        if not getattr(settings, "MARKETPLACE_PUBLIC_CATALOG_ENABLED", False):
            return Response(
                {"code": "MARKETPLACE_DISABLED", "detail": "Public marketplace storefront is not enabled."},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            payload = get_public_vendor_store_profile(slug=slug)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(PublicVendorStoreProfileSerializer(payload).data)


# Base Public Store Media Content Endpoint
class _BasePublicStoreMediaContentView(APIView):
    slot = ""
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "marketplace_read"

    def _stream(self, request, slug: str):
        if not getattr(settings, "MARKETPLACE_PUBLIC_CATALOG_ENABLED", False):
            return Response(
                {"code": "MARKETPLACE_DISABLED", "detail": "Public marketplace storefront is not enabled."},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            stream_res = stream_public_store_media(slug=slug, slot=self.slot)
        except VendorServiceError as exc:
            return _error_response(exc)
        except MediaPipelineError as exc:
            return _media_error_response(exc)
        return _streaming_image_response(stream_res)


# Public Store Logo Content Endpoint
class PublicStoreLogoContentView(_BasePublicStoreMediaContentView):
    slot = "logo"

    @extend_schema(
        operation_id="marketplace_public_store_logo",
        tags=["Marketplace Storefront"],
        summary="Stream active vendor's eligible storefront logo",
        responses={200: OpenApiResponse(description="Sanitized storefront logo image"), 404: StoreProfileErrorSerializer, 503: StoreProfileErrorSerializer},
    )
    # GET Handler
    def get(self, request, slug: str):
        return self._stream(request, slug)


# Public Store Banner Content Endpoint
class PublicStoreBannerContentView(_BasePublicStoreMediaContentView):
    slot = "banner"

    @extend_schema(
        operation_id="marketplace_public_store_banner",
        tags=["Marketplace Storefront"],
        summary="Stream active vendor's eligible storefront banner",
        responses={200: OpenApiResponse(description="Sanitized storefront banner image"), 404: StoreProfileErrorSerializer, 503: StoreProfileErrorSerializer},
    )
    # GET Handler
    def get(self, request, slug: str):
        return self._stream(request, slug)
