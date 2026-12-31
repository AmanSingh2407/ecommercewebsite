"""Thin DRF API views for vendor onboarding, agreements and owner evidence.

Vendor identity is always resolved server-side from the authenticated user's
active ``VendorMembership`` — never from client input.
"""

from __future__ import annotations

from uuid import UUID

from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from rest_framework.exceptions import ParseError, ValidationError
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.renderers import JSONRenderer

from accounts.authentication import AccountJWTAuthentication
from core.security.exceptions import FileValidationError, SecurityError
from vendors import owner_services, serializers as schema
from vendors.kyc_services import SensitiveWritesDisabledError
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import permissions, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from vendors.activation_services import get_vendor_eligibility, get_vendor_onboarding_progress
from vendors.permissions import (
    IsActiveVendorMember,
    IsActiveVendorOwner,
    IsEligibleAuthenticatedUser,
)
from vendors.serializers import (
    SellerAgreementAcceptanceResponseSerializer,
    SellerAgreementAcceptanceSerializer,
    SellerAgreementSerializer,
    SellerAgreementStatusSerializer,
    VendorEligibilitySerializer,
    VendorMembershipSerializer,
    VendorOnboardingProgressSerializer,
    VendorProfileSerializer,
    VendorProfileUpdateSerializer,
    VendorRegistrationResponseSerializer,
    VendorRegistrationSerializer,
    VendorStaffCreateSerializer,
    VendorStaffRevokeSerializer,
)
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorServiceError,
    VendorValidationError,
    _profile_from_vendor,
    accept_seller_agreement,
    add_vendor_staff,
    get_current_seller_agreement,
    get_vendor_members,
    get_vendor_profile,
    has_accepted_current_agreement,
    register_vendor,
    resolve_trusted_commission_rate,
    revoke_vendor_staff,
    update_vendor_profile,
)


# Error Response
def _error_response(exc: VendorServiceError, *, non_enumerating_target: bool = False) -> Response:
    if non_enumerating_target and exc.code in {"ACCOUNT_UNAVAILABLE", "ACCOUNT_INELIGIBLE"}:
        return Response(
            {"code": "INVALID_TARGET_ACCOUNT", "detail": "Target account is not eligible for vendor membership."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if exc.code in {"COMMISSION_POLICY_UNAVAILABLE", "EXTERNAL_VERIFICATION_DISABLED"}:
        return Response({"code": exc.code, "detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if isinstance(exc, VendorPermissionError):
        return Response({"code": exc.code, "detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
    if isinstance(exc, VendorNotFoundError):
        return Response({"code": exc.code, "detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
    if isinstance(exc, VendorConflictError):
        return Response({"code": exc.code, "detail": str(exc)}, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, VendorValidationError):
        return Response({"code": exc.code, "detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    return Response({"code": exc.code, "detail": "Request could not be completed."}, status=status.HTTP_400_BAD_REQUEST)


# Extract Idempotency Key
def _extract_idempotency_key(request, serializer_data) -> UUID | None:
    header_val = request.headers.get("Idempotency-Key")
    if header_val:
        try:
            return UUID(header_val.strip())
        except ValueError as exc:
            raise VendorValidationError("Idempotency-Key header must be a valid UUID.", code="INVALID_IDEMPOTENCY_KEY") from exc
    return serializer_data.get("idempotency_key")


# Member Pagination
class _MemberPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


# Vendors Index Endpoint
@extend_schema(exclude=True)
class VendorsIndexView(APIView):
    """Health check and index endpoint for Vendor & Seller Marketplace."""

    permission_classes = [permissions.AllowAny]

    # GET Handler
    def get(self, request):
        return Response({
            "module": "vendors",
            "name": "Vendor & Seller Marketplace",
            "status": "ready",
        })


# Vendor Register Endpoint
class VendorRegisterView(APIView):
    permission_classes = [IsEligibleAuthenticatedUser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendors_register"

    @extend_schema(
        tags=["Vendors - Onboarding"],
        summary="Register a new vendor (idempotent)",
        description=(
            "Creates a PENDING vendor, assigns the authenticated user as OWNER, and logs "
            "REGISTERED history. Commission rate is resolved solely from trusted server "
            "configuration and fails closed (503) if unset. Client-supplied commission_rate "
            "or unknown fields are rejected (400)."
        ),
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=str,
                location=OpenApiParameter.HEADER,
                required=False,
                description="Optional UUID for idempotent registration replay.",
            )
        ],
        request=VendorRegistrationSerializer,
        responses={
            201: VendorRegistrationResponseSerializer,
            200: VendorRegistrationResponseSerializer,
            400: OpenApiResponse(description="Validation error or forbidden field"),
            401: OpenApiResponse(description="Authentication required"),
            409: OpenApiResponse(description="Duplicate affiliation or store slug"),
            503: OpenApiResponse(description="Commission policy not configured"),
        },
        examples=[
            OpenApiExample(
                "RegisterRequest",
                value={"store_name": "MindManthan Crafts", "slug": "mindmanthan-crafts"},
                request_only=True,
            ),
            OpenApiExample(
                "RegisterResponse",
                value={
                    "vendor": {
                        "id": "00000000-0000-0000-0000-000000000001",
                        "store_name": "MindManthan Crafts",
                        "slug": "mindmanthan-crafts",
                        "status": "PENDING",
                        "commission_rate": "10.00",
                        "created_at": "2026-12-27T00:00:00Z",
                        "updated_at": "2026-12-27T00:00:00Z",
                    },
                    "membership": {
                        "id": "00000000-0000-0000-0000-000000000002",
                        "vendor_id": "00000000-0000-0000-0000-000000000001",
                        "user_id": 1,
                        "role": "OWNER",
                        "is_active": True,
                        "revoked_at": None,
                        "created_at": "2026-12-27T00:00:00Z",
                    },
                    "was_duplicate": False,
                },
                response_only=True,
            ),
        ],
    )
    # POST Handler
    def post(self, request):
        serializer = VendorRegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            op_id = _extract_idempotency_key(request, serializer.validated_data)
            commission_rate = resolve_trusted_commission_rate()
            result = register_vendor(
                user=request.user,
                store_name=serializer.validated_data["store_name"],
                slug=serializer.validated_data.get("slug"),
                commission_rate=commission_rate,
                operation_id=op_id,
            )
        except VendorServiceError as exc:
            return _error_response(exc)

        payload = {
            "vendor": VendorProfileSerializer(_profile_from_vendor(result.vendor)).data,
            "membership": VendorMembershipSerializer(result.owner_membership).data,
            "was_duplicate": result.was_duplicate,
        }
        return Response(
            payload,
            status=status.HTTP_200_OK if result.was_duplicate else status.HTTP_201_CREATED,
        )


# Vendor Profile Endpoint
class VendorProfileView(APIView):
    throttle_classes = [ScopedRateThrottle]

    # Endpoint Permissions
    def get_permissions(self):
        if self.request.method == "PATCH":
            return [IsActiveVendorOwner()]
        return [IsActiveVendorMember()]

    def get_throttles(self):
        self.throttle_scope = "vendors_write" if self.request.method == "PATCH" else "vendors_read"
        return super().get_throttles()

    @extend_schema(
        tags=["Vendors - Profile"],
        summary="Get authenticated vendor profile",
        responses={
            200: VendorProfileSerializer,
            401: OpenApiResponse(description="Authentication required"),
            403: OpenApiResponse(description="Active vendor membership required"),
        },
    )
    # GET Handler
    def get(self, request):
        membership = request._vendor_membership
        try:
            profile = get_vendor_profile(actor=request.user, vendor_id=membership.vendor_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorProfileSerializer(profile).data)

    @extend_schema(
        tags=["Vendors - Profile"],
        summary="Update editable vendor profile fields (owner-only)",
        description="Only 'store_name' and 'slug' may be updated. Protected fields such as commission_rate or status are rejected (400).",
        request=VendorProfileUpdateSerializer,
        responses={
            200: VendorProfileSerializer,
            400: OpenApiResponse(description="Validation error or protected field"),
            401: OpenApiResponse(description="Authentication required"),
            403: OpenApiResponse(description="Owner permission required"),
            409: OpenApiResponse(description="Duplicate slug or closed vendor"),
        },
        examples=[
            OpenApiExample(
                "ProfileUpdate",
                value={"store_name": "MindManthan Crafts Studio"},
                request_only=True,
            )
        ],
    )
    # PATCH Handler
    def patch(self, request):
        membership = request._vendor_membership
        serializer = VendorProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            profile = update_vendor_profile(
                actor=request.user,
                vendor_id=membership.vendor_id,
                updates=serializer.validated_data,
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorProfileSerializer(profile).data)


# Vendor Onboarding Progress Endpoint
class VendorOnboardingProgressView(APIView):
    permission_classes = [IsActiveVendorMember]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendors_read"

    @extend_schema(
        tags=["Vendors - Onboarding"],
        summary="Get onboarding progress checklist",
        responses={200: VendorOnboardingProgressSerializer, 403: OpenApiResponse(description="Membership required")},
    )
    # GET Handler
    def get(self, request):
        membership = request._vendor_membership
        try:
            progress = get_vendor_onboarding_progress(actor=request.user, vendor_id=membership.vendor_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorOnboardingProgressSerializer(progress).data)


# Vendor Eligibility Endpoint
class VendorEligibilityView(APIView):
    permission_classes = [IsActiveVendorMember]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendors_read"

    @extend_schema(
        tags=["Vendors - Onboarding"],
        summary="Get vendor activation eligibility",
        responses={200: VendorEligibilitySerializer, 403: OpenApiResponse(description="Membership required")},
    )
    # GET Handler
    def get(self, request):
        membership = request._vendor_membership
        try:
            elig = get_vendor_eligibility(actor=request.user, vendor_id=membership.vendor_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorEligibilitySerializer(elig).data)


# Vendor Member List Create Endpoint
class VendorMemberListCreateView(APIView):
    permission_classes = [IsActiveVendorOwner]
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "vendors_write" if self.request.method == "POST" else "vendors_read"
        return super().get_throttles()

    @extend_schema(
        tags=["Vendors - Membership"],
        summary="List vendor members (owner-only, paginated)",
        responses={200: VendorMembershipSerializer(many=True), 403: OpenApiResponse(description="Owner required")},
    )
    # GET Handler
    def get(self, request):
        membership = request._vendor_membership
        try:
            members = get_vendor_members(actor=request.user, vendor_id=membership.vendor_id)
        except VendorServiceError as exc:
            return _error_response(exc)
        paginator = _MemberPagination()
        page = paginator.paginate_queryset(members, request, view=self)
        return paginator.get_paginated_response(VendorMembershipSerializer(page, many=True).data)

    @extend_schema(
        tags=["Vendors - Membership"],
        summary="Add a STAFF member to the vendor (owner-only)",
        description="Always assigns STAFF role. Cannot assign OWNER or expose account existence details.",
        request=VendorStaffCreateSerializer,
        responses={
            201: VendorMembershipSerializer,
            400: OpenApiResponse(description="Invalid or ineligible account"),
            403: OpenApiResponse(description="Owner required"),
            409: OpenApiResponse(description="Active affiliation conflict"),
        },
        examples=[OpenApiExample("AddStaff", value={"user_id": 42}, request_only=True)],
    )
    # POST Handler
    def post(self, request):
        membership = request._vendor_membership
        serializer = VendorStaffCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        target = (
            get_user_model()
            .objects.only("id", "is_active", "status")
            .filter(pk=serializer.validated_data["user_id"])
            .order_by()
            .first()
        )
        if target is None:
            return Response(
                {"code": "INVALID_TARGET_ACCOUNT", "detail": "Target account is not eligible for vendor membership."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            staff_membership = add_vendor_staff(
                actor=request.user,
                vendor_id=membership.vendor_id,
                staff_user=target,
            )
        except VendorServiceError as exc:
            return _error_response(exc, non_enumerating_target=True)
        return Response(VendorMembershipSerializer(staff_membership).data, status=status.HTTP_201_CREATED)


# Vendor Member Revoke Endpoint
class VendorMemberRevokeView(APIView):
    permission_classes = [IsActiveVendorOwner]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendors_write"

    @extend_schema(
        tags=["Vendors - Membership"],
        summary="Revoke a STAFF membership (owner-only; last owner protected)",
        request=VendorStaffRevokeSerializer,
        responses={
            200: VendorMembershipSerializer,
            403: OpenApiResponse(description="Owner required or cannot revoke owner"),
            404: OpenApiResponse(description="Membership not found for this vendor"),
            409: OpenApiResponse(description="Already revoked"),
        },
        examples=[OpenApiExample("RevokeStaff", value={"reason_code": "OWNER_REVOKED_STAFF"}, request_only=True)],
    )
    # POST Handler
    def post(self, request, membership_id: UUID):
        membership = request._vendor_membership
        serializer = VendorStaffRevokeSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            revoked = revoke_vendor_staff(
                actor=request.user,
                vendor_id=membership.vendor_id,
                membership_id=membership_id,
                reason_code=serializer.validated_data.get("reason_code", "OWNER_REVOKED_STAFF"),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(VendorMembershipSerializer(revoked).data)


# Current Seller Agreement Endpoint
class CurrentSellerAgreementView(APIView):
    permission_classes = [IsEligibleAuthenticatedUser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendors_read"

    @extend_schema(
        tags=["Vendors - Agreements"],
        summary="Get currently effective seller agreement",
        responses={
            200: SellerAgreementSerializer,
            404: OpenApiResponse(description="No effective agreement configured"),
        },
    )
    # GET Handler
    def get(self, request):
        agreement = get_current_seller_agreement()
        if agreement is None:
            return Response(
                {"code": "NO_ACTIVE_AGREEMENT", "detail": "No effective seller agreement is available."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(SellerAgreementSerializer(agreement).data)


# Accept Seller Agreement Endpoint
class AcceptSellerAgreementView(APIView):
    permission_classes = [IsActiveVendorOwner]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendors_write"

    @extend_schema(
        tags=["Vendors - Agreements"],
        summary="Accept the current seller agreement (owner-only)",
        request=SellerAgreementAcceptanceSerializer,
        responses={
            201: SellerAgreementAcceptanceResponseSerializer,
            400: OpenApiResponse(description="Agreement not current or validation error"),
            403: OpenApiResponse(description="Owner required"),
            404: OpenApiResponse(description="Agreement not found"),
            409: OpenApiResponse(description="Duplicate acceptance"),
        },
        examples=[OpenApiExample("AcceptAgreement", value={"agreement_version": "v1.0"}, request_only=True)],
    )
    # POST Handler
    def post(self, request):
        membership = request._vendor_membership
        serializer = SellerAgreementAcceptanceSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        try:
            acceptance = accept_seller_agreement(
                actor=request.user,
                vendor_id=membership.vendor_id,
                agreement_id=serializer.validated_data.get("agreement_id"),
                agreement_version=serializer.validated_data.get("agreement_version"),
            )
        except VendorServiceError as exc:
            return _error_response(exc)
        return Response(
            SellerAgreementAcceptanceResponseSerializer(acceptance).data,
            status=status.HTTP_201_CREATED,
        )


# Seller Agreement Status Endpoint
class SellerAgreementStatusView(APIView):
    permission_classes = [IsActiveVendorMember]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "vendors_read"

    @extend_schema(
        tags=["Vendors - Agreements"],
        summary="Check whether the vendor has accepted the current seller agreement",
        responses={200: SellerAgreementStatusSerializer, 403: OpenApiResponse(description="Membership required")},
    )
    # GET Handler
    def get(self, request):
        membership = request._vendor_membership
        current = get_current_seller_agreement()
        accepted = has_accepted_current_agreement(vendor_id=membership.vendor_id)
        data = {
            "accepted": accepted,
            "current_agreement_id": current.pk if current else None,
            "current_version": current.version if current else None,
        }
        return Response(SellerAgreementStatusSerializer(data).data)


_DRAFT = {"legal_name": "Example Crafts", "constitution": "Company",
          "pan": "ABCDE1234F", "tax_path": "EXEMPT"}
_STATUS = {"id": "00000000-0000-4000-8000-000000000001", "revision": 1,
           "state": "DRAFT", "identity_check": "PENDING", "submitted_at": None}
_DOCUMENT = {"id": "00000000-0000-4000-8000-000000000002", "kind": "PAN_PROOF",
             "media_type": "application/pdf", "byte_size": 256, "state": "CLEAN", "reviewed_at": None}


# KYC Schema
def _kyc_schema(summary, body=None, example=None, *, output=schema.KYCStatusSerializer,
                result=_STATUS, success=200, many=False, multipart=False):
    description = "Bearer JWT. Eligible active vendor owner only. " + summary
    examples = [OpenApiExample(
        "Provider unavailable" if success == 503 else "Success",
        value=result, response_only=True, status_codes=[str(success)],
    )]
    if body:
        media = "multipart/form-data" if multipart else "application/json"
        examples.append(OpenApiExample("Request", value=example, request_only=True, media_type=media))
        if body in (schema.KYCActionSerializer, schema.BankVerificationRequestSerializer):
            body = {media: {"type": "object", "additionalProperties": False, "example": {}}}
        elif body in (schema.KYCDraftSerializer, schema.KYCResubmitSerializer):
            description += (
                " GSTIN and ENROLMENT require tax_identifier in the same request."
                " EXEMPT forbids it. Submit requires legal_name, constitution, pan and tax_path."
            )
        if body in (schema.BankAccountCreateSerializer, schema.BankAccountUpdateSerializer):
            description += (
                " DRAFT only. PENDING is local and does not queue verification."
                " Use a string of 6-34 digits. Supply IFSC, number and confirmation together."
                " PATCH accepts a holder-only change while PENDING."
            )
        if multipart:
            description += (
                " Upload a PDF, PNG or JPEG up to 10 MiB with matching MIME, signature and extension."
                " A clean scan is required."
            )
            body = {media: body}
    error = {"type": "object", "required": ["detail"], "properties": {
        "code": {"type": "string"}, "detail": {"type": "string"},
    }}
    return extend_schema(
        tags=["Vendor KYC"], summary=summary, description=description, request=body,
        examples=examples,
        responses={
            **({success: output(many=many)} if success != 503 else {}),
            400: OpenApiResponse(response=error, description="Invalid identity, tax path, bank details, document or request fields."),
            401: OpenApiResponse(response=error, description="Missing or invalid JWT."),
            403: OpenApiResponse(response=error, description="Eligible active owner required."),
            404: OpenApiResponse(response=error, description="No matching revision, document or bank account."),
            409: OpenApiResponse(response=error, description="Duplicate identity or invalid workflow transition."),
            415: OpenApiResponse(response=error, description="Unsupported content type."),
            429: OpenApiResponse(response=error, description="Vendor throttle exceeded."),
            503: OpenApiResponse(response=error, description=(
                "No approved bank provider. Nothing is queued or changed." if success == 503
                else "Writes disabled or required service unavailable."
            )),
        },
    )


# Vendor API
@method_decorator(sensitive_post_parameters(), name="dispatch")
class VendorAPIView(APIView):
    """Shared authenticated vendor API defaults. Subclasses may allow member reads."""

    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsActiveVendorOwner]
    parser_classes = [JSONParser]
    renderer_classes = [JSONRenderer]
    throttle_classes = [ScopedRateThrottle]

    def get_throttles(self):
        self.throttle_scope = "vendors_read" if self.request.method in permissions.SAFE_METHODS else "vendors_write"
        return super().get_throttles()

    def handle_exception(self, exc):
        if isinstance(exc, (ValidationError, ParseError, FileValidationError)):
            return Response({"code": "INVALID_INPUT", "detail": "Invalid request fields or file."}, status=400)
        if isinstance(exc, (SensitiveWritesDisabledError, SecurityError, DatabaseError, OSError)):
            return Response({"code": "SERVICE_UNAVAILABLE", "detail": "Vendor service unavailable."}, status=503)
        if isinstance(exc, VendorServiceError):
            return _error_response(exc)
        return super().handle_exception(exc)

    def owner(self) -> dict:
        return dict(actor=self.request.user, vendor_id=self.request._vendor_membership.vendor_id)

    @sensitive_variables()
    def fields(self, serializer) -> dict:
        data = serializer(data=self.request.data)
        data.is_valid(raise_exception=True)
        return data.validated_data


# Owner Endpoint
class _OwnerView(VendorAPIView):
    def change(self, action: str, serializer=schema.KYCActionSerializer, code: int = 200) -> Response:
        row = owner_services.change_revision(**self.owner(), action=action, fields=self.fields(serializer))
        return Response(schema.KYCStatusSerializer(row).data, status=code)


# KYC Draft Endpoint
class KYCDraftView(_OwnerView):
    # POST Handler
    @_kyc_schema("Create the first DRAFT", schema.KYCDraftSerializer, _DRAFT, success=201)
    def post(self, request):
        return self.change("create", schema.KYCDraftSerializer, 201)

    # PATCH Handler
    @_kyc_schema("Edit a DRAFT only", schema.KYCDraftSerializer, {"constitution": "Company"})
    def patch(self, request):
        return self.change("update", schema.KYCDraftSerializer)


# KYC Current Endpoint
class KYCCurrentView(_OwnerView):
    @_kyc_schema("Read the latest masked revision", output=schema.KYCCurrentSerializer,
                 result={**_STATUS, "tax_path": "EXEMPT", "masked": None})
    # GET Handler
    def get(self, request):
        return Response(schema.KYCCurrentSerializer(owner_services.current(**self.owner())).data)


# KYC Submit Endpoint
class KYCSubmitView(_OwnerView):
    @_kyc_schema("Submit a complete DRAFT", schema.KYCActionSerializer, {},
                 result={**_STATUS, "state": "SUBMITTED", "submitted_at": "2026-01-01T00:00:00Z"})
    # POST Handler
    def post(self, request):
        return self.change("submit")


# KYC Withdraw Endpoint
class KYCWithdrawView(_OwnerView):
    @_kyc_schema("Withdraw a DRAFT or SUBMITTED revision", schema.KYCActionSerializer, {},
                 result={**_STATUS, "state": "WITHDRAWN"})
    # POST Handler
    def post(self, request):
        return self.change("withdraw")


# KYC Resubmit Endpoint
class KYCResubmitView(_OwnerView):
    @_kyc_schema("Start a new DRAFT after WITHDRAWN, REJECTED or CHANGES_REQUESTED",
                 schema.KYCResubmitSerializer, _DRAFT, success=201, result={**_STATUS, "revision": 2})
    # POST Handler
    def post(self, request):
        return self.change("resubmit", schema.KYCResubmitSerializer, 201)


# KYC Status Endpoint
class KYCStatusView(_OwnerView):
    # GET Handler
    @_kyc_schema("Read latest KYC status")
    def get(self, request):
        return Response(schema.KYCStatusSerializer(owner_services.status(**self.owner())).data)


# KYC History Endpoint
class KYCHistoryView(_OwnerView):
    # GET Handler
    @_kyc_schema("List revision statuses newest first", many=True)
    def get(self, request):
        return Response(schema.KYCStatusSerializer(owner_services.history(**self.owner()), many=True).data)


# KYC Documents Endpoint
class KYCDocumentsView(_OwnerView):
    parser_classes = [MultiPartParser]

    @_kyc_schema("List latest revision documents", output=schema.DocumentMetadataSerializer,
                 result=_DOCUMENT, many=True)
    # GET Handler
    def get(self, request):
        rows = owner_services.document_metadata(**self.owner())
        return Response(schema.DocumentMetadataSerializer(rows, many=True).data)

    @_kyc_schema("Upload evidence to a DRAFT", schema.DocumentUploadSerializer,
                 {"kind": "PAN_PROOF", "file": "@proof.pdf"}, multipart=True,
                 output=schema.DocumentMetadataSerializer, result=_DOCUMENT, success=201)
    # POST Handler
    def post(self, request):
        row = owner_services.store_document(**self.owner(), **self.fields(schema.DocumentUploadSerializer))
        return Response(schema.DocumentMetadataSerializer(row).data, status=201)


# KYC Document Endpoint
class KYCDocumentView(_OwnerView):
    @_kyc_schema("Read latest revision document metadata", output=schema.DocumentMetadataSerializer,
                 result=_DOCUMENT)
    # GET Handler
    def get(self, request, document_id: UUID):
        row = owner_services.document_metadata(**self.owner(), document_id=document_id)
        return Response(schema.DocumentMetadataSerializer(row).data)


# KYC Replace Endpoint
class KYCReplaceView(_OwnerView):
    parser_classes = [MultiPartParser]

    @_kyc_schema("Replace REJECTED evidence on a DRAFT", schema.DocumentReplacementSerializer,
                 {"file": "@replacement.pdf"}, multipart=True,
                 output=schema.DocumentMetadataSerializer, result=_DOCUMENT, success=201)
    # POST Handler
    def post(self, request, document_id: UUID):
        row = owner_services.store_document(
            **self.owner(), document_id=document_id, **self.fields(schema.DocumentReplacementSerializer)
        )
        return Response(schema.DocumentMetadataSerializer(row).data, status=201)


_BANK_REQUEST = {
    "holder_name": "Example Store", "ifsc": "TEST0001234",
    "account_number": "001234567890", "account_number_confirmation": "001234567890",
}
_BANK_STATUS = {"state": "PENDING", "checked_at": None}
_BANK_UNAVAILABLE = {
    "code": "EXTERNAL_VERIFICATION_DISABLED",
    "detail": "External bank verification providers are disabled; cannot initiate live verification.",
}


# Bank Account Endpoint
class BankAccountView(_OwnerView):
    @_kyc_schema("Add the draft beneficiary", schema.BankAccountCreateSerializer, _BANK_REQUEST,
                 output=schema.BankStatusSerializer, result=_BANK_STATUS, success=201)
    # POST Handler
    def post(self, request) -> Response:
        row = owner_services.save_bank_account(
            **self.owner(), fields=self.fields(schema.BankAccountCreateSerializer), update=False,
        )
        return Response(schema.BankStatusSerializer(row).data, status=201)

    @_kyc_schema("Read the masked beneficiary with independent auditing",
                 output=schema.MaskedBankAccountSerializer, result={**_BANK_STATUS, "masked": {
                     "holder_masked": "E****** S****", "account_number_masked": "********7890",
                     "ifsc_masked": "*******1234",
                 }})
    # GET Handler
    def get(self, request) -> Response:
        account = owner_services.masked_bank_account(**self.owner())
        return Response(schema.MaskedBankAccountSerializer(account).data)

    @_kyc_schema("Edit the pending draft beneficiary", schema.BankAccountUpdateSerializer,
                 {"holder_name": "Example Crafts"}, output=schema.BankStatusSerializer, result=_BANK_STATUS)
    # PATCH Handler
    def patch(self, request) -> Response:
        row = owner_services.save_bank_account(
            **self.owner(), fields=self.fields(schema.BankAccountUpdateSerializer), update=True,
        )
        return Response(schema.BankStatusSerializer(row).data)


# Bank Status Endpoint
class BankStatusView(_OwnerView):
    # GET Handler
    @_kyc_schema("Read the local verification decision", output=schema.BankStatusSerializer, result=_BANK_STATUS)
    def get(self, request) -> Response:
        return Response(schema.BankStatusSerializer(owner_services.bank_status(**self.owner())).data)


# Bank Verification Endpoint
class BankVerificationView(_OwnerView):
    @_kyc_schema("Request bank verification (provider unavailable)", schema.BankVerificationRequestSerializer,
                 {}, result=_BANK_UNAVAILABLE, success=503)
    # POST Handler
    def post(self, request) -> Response:
        self.fields(schema.BankVerificationRequestSerializer)
        return owner_services.request_bank_verification(**self.owner())
