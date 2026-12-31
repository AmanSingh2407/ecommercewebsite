"""Granular vendor administration over the existing domain services."""

from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.viewsets import ViewSetMixin

from vendors import activation_services as life
from vendors import admin_serializers as schemas
from vendors import admin_services as service
from vendors import document_services as docs
from vendors import kyc_services as kyc
from vendors import serializers as common
from vendors.admin_permissions import VERIFY_DOCUMENT, VIEW_HISTORY, VIEW_MEMBERS, VendorAdminPermission
from vendors.bank_services import PERM_VERIFY_BANK
from vendors.security import PERM_REVEAL_BANK, PERM_REVEAL_KYC
from vendors.views import VendorAPIView, _MemberPagination
from warehouses import services as sites
from warehouses.serializers import WarehouseDetailSerializer, WarehouseListSerializer
from warehouses.views import WarehouseAPIView

VIEW = life.PERM_VIEW_VENDOR
REVIEW = kyc.PERM_REVIEW_KYC
DOCUMENT = (REVIEW, VERIFY_DOCUMENT)
SITE = sites.PERM_APPROVE_WAREHOUSE
EMPTY = common.KYCActionSerializer
REASON = schemas.DecisionReasonSerializer
_ID = "00000000-0000-4000-8000-000000000001"
_DATE = "2026-01-01T00:00:00Z"
_VENDOR = dict(id=_ID, store_name="Sample Store", slug="sample-store", status="PENDING",
               commission_rate="10.00", created_at=_DATE, updated_at=_DATE)
_KYC = dict(id=_ID, revision=1, state="REVIEWING", identity_check="PENDING", submitted_at=_DATE,
            valid_until=None, reviewer_id=7)
_DOC = dict(id=_ID, kyc_id=_ID, kind="PAN_PROOF", media_type="application/pdf", byte_size=2048,
            state="CLEAN", reviewed_at=None, reviewed_by_id=None)
_BANK = dict(state="PENDING", checked_at=None)
_SITE = dict(id=_ID, label="North", city="Delhi", region="Delhi", country="IN", postal_code="110001",
             pickup=True, returns=True, default_pickup=False, default_return=False, state="ACTIVE")
_ELIG = dict(vendor_id=_ID, status="PENDING", checks={"ACTIVE_OWNER": True}, missing_requirements=[])
_ERROR = {"type": "object", "properties": {"code": {"type": "string"}, "detail": {"type": "string"}}}


# Operation
def operation(summary, permissions, output, result, *, body=None, example=None, query=None, sensitive=False):
    """Keep permission requirements and OpenAPI declarations together."""
    codes = (permissions,) if isinstance(permissions, str) else permissions
    if query:
        output = inline_serializer(name="AdminPage" + output.__name__.removesuffix("Serializer"), fields={
            "count": serializers.IntegerField(), "next": serializers.URLField(allow_null=True),
            "previous": serializers.URLField(allow_null=True), "results": output(many=True),
        })
        result = {"count": 1, "next": None, "previous": None, "results": [result]}
    examples = [OpenApiExample("Result", value=result, response_only=True,
                               status_codes=["200" if output else "503"])]
    if body:
        examples.append(OpenApiExample("Request", value=example or {}, request_only=True))
    request = {"application/json": {"type": "object", "additionalProperties": False}} if body is EMPTY else body
    errors = {
        400: "Invalid fields, reason, eligibility or verification prerequisites.",
        401: "Bearer JWT required.", 403: "Missing grants, conflicted membership or superuser bypass.",
        404: "No matching vendor, scoped record or page.", 409: "Invalid transition or duplicate.",
        415: "JSON required.", 429: "Vendor throttle exceeded.",
        503: "Required evidence, audit, provider or sensitive writes unavailable.",
    }
    responses = {code: OpenApiResponse(response=_ERROR, description=text) for code, text in errors.items()}
    if output:
        responses[200] = output

    def decorate(handler):
        handler.required_codes = codes
        handler.sensitive = sensitive
        return extend_schema(
            operation_id="admin_vendors_" + handler.__name__, tags=["Vendor administration"],
            summary=summary, description=f"Bearer JWT and all of {', '.join(codes)} required. {summary}",
            request=request, responses=responses, examples=examples, parameters=[query] if query else [],
        )(handler)
    return decorate


# Admin Vendor View Set
class AdminVendorViewSet(ViewSetMixin, VendorAPIView):
    permission_classes = [VendorAdminPermission]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if "vendor_id" in kwargs:
            service.require_vendor(kwargs["vendor_id"])

    def handle_exception(self, exc):
        if isinstance(exc, sites.WarehouseServiceError):
            return WarehouseAPIView.handle_exception(self, exc)
        return super().handle_exception(exc)

    def page(self, rows, serializer) -> Response:
        paginator = _MemberPagination()
        page = paginator.paginate_queryset(rows, self.request)
        return paginator.get_paginated_response(serializer(page, many=True).data)

    def filters(self, schema=schemas.PageQuerySerializer) -> dict:
        query = self.request.query_params
        if any(len(query.getlist(key)) != 1 for key in query):
            raise ValidationError("Repeated query parameters.")
        params = schema(data=query.dict())
        params.is_valid(raise_exception=True)
        return {key: value for key, value in params.validated_data.items() if key not in ("page", "page_size")}

    @operation("Search store name or slug. Filter by status, latest KYC state and inclusive registration dates.",
               VIEW, schemas.AdminVendorSerializer, dict(_VENDOR, kyc_status="SUBMITTED"),
               query=schemas.VendorQuerySerializer)
    def directory(self, request):
        return self.page(service.directory(**self.filters(schemas.VendorQuerySerializer)), schemas.AdminVendorSerializer)

    @operation("Read vendor profile", VIEW, common.VendorProfileSerializer, _VENDOR)
    def profile(self, request, vendor_id):
        return Response(common.VendorProfileSerializer(life._load_vendor_row(vendor_id, using="default")).data)

    @operation("Evaluate current activation checks", VIEW, common.VendorEligibilitySerializer,
               dict(_ELIG, eligible=True, return_warehouse_policy_enforced=False))
    def eligibility(self, request, vendor_id):
        row = life.get_vendor_eligibility(actor=request.user, vendor_id=vendor_id)
        return Response(common.VendorEligibilitySerializer(row).data)

    @operation("Read onboarding progress", VIEW, common.VendorOnboardingProgressSerializer,
               dict(_ELIG, completed_steps=10, total_steps=10, percent_complete=100))
    def progress(self, request, vendor_id):
        row = life.get_vendor_onboarding_progress(actor=request.user, vendor_id=vendor_id)
        return Response(common.VendorOnboardingProgressSerializer(row).data)

    @operation("List memberships including revoked members", VIEW_MEMBERS, common.VendorMembershipSerializer,
               dict(id=_ID, vendor_id=_ID, user_id=4, role="OWNER", is_active=True, revoked_at=None, created_at=_DATE),
               query=schemas.PageQuerySerializer)
    def members(self, request, vendor_id):
        self.filters()
        return self.page(service.members(vendor_id), common.VendorMembershipSerializer)

    @operation("List immutable events newest first", VIEW_HISTORY, schemas.HistorySerializer,
               dict(sequence=1, event="REGISTERED", actor_id=4, before=None, after="PENDING", reason=None,
                    subject_id=None, kyc_id=None, created_at=_DATE), query=schemas.PageQuerySerializer)
    def history(self, request, vendor_id):
        self.filters()
        return self.page(service.history(vendor_id), schemas.HistorySerializer)

    @operation("Read latest KYC with audited masks", (REVIEW, PERM_REVEAL_KYC), common.KYCCurrentSerializer,
               dict(id=_ID, revision=1, state="SUBMITTED", identity_check="PENDING", submitted_at=_DATE,
                    tax_path="EXEMPT", masked=dict(legal_name_masked="S*****", pan_masked="******123X",
                                                  tax_id_masked=None)), sensitive=True)
    def current_kyc(self, request, vendor_id):
        row = service.masked_kyc(actor=request.user, vendor_id=vendor_id)
        return Response(common.KYCCurrentSerializer(row).data)

    @operation("List KYC revisions newest first", REVIEW, schemas.ReviewStatusSerializer, _KYC,
               query=schemas.PageQuerySerializer, sensitive=True)
    def kyc_history(self, request, vendor_id):
        self.filters()
        return self.page(service.revisions(vendor_id), schemas.ReviewStatusSerializer)

    def decide_kyc(self, action, ids, body=EMPTY):
        row = service.review_kyc(action, actor=self.request.user, **ids, **self.fields(body))
        return Response(schemas.ReviewStatusSerializer(row).data)

    @operation("SUBMITTED to REVIEWING", REVIEW, schemas.ReviewStatusSerializer, _KYC, body=EMPTY)
    def start_review(self, request, **ids):
        return self.decide_kyc(kyc.start_kyc_review, ids)

    @operation("REVIEWING to APPROVED after identity, document and bank checks. No activation.",
               REVIEW, schemas.ReviewStatusSerializer, dict(_KYC, state="APPROVED", identity_check="PASS"),
               body=schemas.KYCApprovalSerializer, example={"valid_until": "2035-01-01T00:00:00Z"})
    def approve_kyc(self, request, **ids):
        return self.decide_kyc(kyc.approve_kyc, ids, schemas.KYCApprovalSerializer)

    @operation("REVIEWING to REJECTED", REVIEW, schemas.ReviewStatusSerializer, dict(_KYC, state="REJECTED"),
               body=REASON, example={"reason_code": "IDENTITY_MISMATCH"})
    def reject_kyc(self, request, **ids):
        return self.decide_kyc(kyc.reject_kyc, ids, REASON)

    @operation("REVIEWING to CHANGES_REQUESTED", REVIEW, schemas.ReviewStatusSerializer,
               dict(_KYC, state="CHANGES_REQUESTED"), body=REASON, example={"reason_code": "REPLACE_PROOF"})
    def request_changes(self, request, **ids):
        return self.decide_kyc(kyc.request_kyc_changes, ids, REASON)

    @operation("List document metadata across vendor revisions", DOCUMENT, schemas.AdminDocumentSerializer,
               _DOC, query=schemas.PageQuerySerializer, sensitive=True)
    def documents(self, request, vendor_id):
        self.filters()
        return self.page(service.documents(vendor_id), schemas.AdminDocumentSerializer)

    @operation("Read independently audited document metadata only", DOCUMENT, schemas.AdminDocumentSerializer,
               _DOC, sensitive=True)
    def document(self, request, **ids):
        row = service.document(actor=request.user, **ids)
        return Response(schemas.AdminDocumentSerializer(row).data)

    @operation("CLEAN to VERIFIED on open KYC", DOCUMENT, schemas.AdminDocumentSerializer,
               dict(_DOC, state="VERIFIED", reviewed_at=_DATE, reviewed_by_id=7), body=EMPTY)
    def verify_document(self, request, **ids):
        self.fields(EMPTY)
        row = service.review_document(docs.verify_vendor_document, actor=request.user, **ids)
        return Response(schemas.AdminDocumentSerializer(row).data)

    @operation("CLEAN or QUARANTINED to REJECTED on open KYC", DOCUMENT, schemas.AdminDocumentSerializer,
               dict(_DOC, state="REJECTED", reviewed_at=_DATE, reviewed_by_id=7),
               body=schemas.DocumentRejectionSerializer, example={"rejection_reason": "Unreadable image"})
    def reject_document(self, request, **ids):
        row = service.review_document(docs.reject_vendor_document, actor=request.user, **ids,
                                      **self.fields(schemas.DocumentRejectionSerializer))
        return Response(schemas.AdminDocumentSerializer(row).data)

    @operation("Read audited bank masks on the latest revision", (PERM_VERIFY_BANK, PERM_REVEAL_BANK),
               common.MaskedBankAccountSerializer, dict(_BANK, masked=dict(
                   holder_masked="S*****", account_number_masked="********7890", ifsc_masked="*******1234")),
               sensitive=True)
    def bank(self, request, vendor_id):
        row = service.masked_bank(actor=request.user, vendor_id=vendor_id)
        return Response(common.MaskedBankAccountSerializer(row).data)

    @operation("Read the latest revision's bank decision", PERM_VERIFY_BANK, common.BankStatusSerializer,
               _BANK, sensitive=True)
    def bank_status(self, request, vendor_id):
        return Response(common.BankStatusSerializer(service.bank_status(vendor_id)).data)

    @operation("Bank rejection unavailable without trusted evidence. No state change.", PERM_VERIFY_BANK, None,
               dict(code="EXTERNAL_VERIFICATION_DISABLED", detail="Trusted bank verification evidence unavailable."),
               body=REASON, example={"reason_code": "BENEFICIARY_MISMATCH"})
    def reject_bank(self, request, vendor_id):
        return service.reject_bank(actor=request.user, vendor_id=vendor_id, **self.fields(REASON))

    @operation("List warehouse metadata", SITE, WarehouseListSerializer, _SITE,
               query=schemas.PageQuerySerializer, sensitive=True)
    def warehouses(self, request, vendor_id):
        self.filters()
        rows = sites.warehouse_metadata(actor=request.user, vendor_id=vendor_id)
        return self.page(rows, WarehouseListSerializer)

    @operation("Read audited warehouse masks", (SITE, sites.PERM_REVEAL_CONTACT, sites.PERM_REVEAL_ADDRESS),
               WarehouseDetailSerializer, dict(_SITE, contact=dict(contact_name_masked="S*****",
               contact_phone_masked="+********0001"), address=dict(address_line1_masked="R***", address_line2_masked=None)),
               sensitive=True)
    def warehouse(self, request, **ids):
        return Response(WarehouseDetailSerializer(service.masked_site(actor=request.user, **ids)).data)

    def decide_site(self, action, ids, body=EMPTY):
        row = service.review_site(action, actor=self.request.user, **ids, **self.fields(body))
        return Response(WarehouseListSerializer(row).data)

    @operation("PENDING or INACTIVE to ACTIVE. Active labels must be unique.", SITE, WarehouseListSerializer,
               _SITE, body=EMPTY)
    def activate_site(self, request, **ids):
        return self.decide_site(sites.activate_warehouse, ids)

    @operation("PENDING to REJECTED", SITE, WarehouseListSerializer, dict(_SITE, state="REJECTED"),
               body=REASON, example={"reason_code": "ADDRESS_INVALID"})
    def reject_site(self, request, **ids):
        return self.decide_site(sites.reject_warehouse, ids, REASON)

    @operation("ACTIVE to INACTIVE and clear both defaults", SITE, WarehouseListSerializer,
               dict(_SITE, state="INACTIVE"), body=EMPTY)
    def deactivate_site(self, request, **ids):
        return self.decide_site(sites.deactivate_warehouse, ids)

    def lifecycle(self, action, vendor_id, body):
        row = service.change_status(action, actor=self.request.user, vendor_id=vendor_id, **self.fields(body))
        return Response(common.VendorProfileSerializer(row).data)

    @operation("Eligible PENDING to ACTIVE", life.PERM_ACTIVATE_VENDOR, common.VendorProfileSerializer,
               dict(_VENDOR, status="ACTIVE"), body=EMPTY)
    def activate(self, request, vendor_id):
        return self.lifecycle(life.approve_vendor_activation, vendor_id, EMPTY)

    @operation("PENDING, ACTIVE or HOLD to SUSPENDED", life.PERM_SUSPEND_VENDOR, common.VendorProfileSerializer,
               dict(_VENDOR, status="SUSPENDED"), body=REASON, example={"reason_code": "POLICY_REVIEW"})
    def suspend(self, request, vendor_id):
        return self.lifecycle(life.suspend_vendor, vendor_id, REASON)

    @operation("Eligible SUSPENDED or HOLD to ACTIVE", life.PERM_ACTIVATE_VENDOR, common.VendorProfileSerializer,
               dict(_VENDOR, status="ACTIVE"), body=REASON, example={"reason_code": "REVIEW_COMPLETE"})
    def reactivate(self, request, vendor_id):
        return self.lifecycle(life.reactivate_vendor, vendor_id, REASON)

