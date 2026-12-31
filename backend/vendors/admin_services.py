"""Vendor-scoped administrative queries and serialized review decisions."""

from uuid import UUID

from django.db import transaction
from django.db.models import OuterRef, Q, QuerySet, Subquery

from core.security import AccessPurpose
from core.security.kms import get_kms_provider
from vendors import activation_services as lifecycle
from vendors import document_services, kyc_services, security
from vendors.bank_services import MaskedBankAccountDTO, PERM_VERIFY_BANK
from vendors.models import (
    BankState, OPEN_STATES, Vendor, VendorBankAccount, VendorDocument, VendorKYC,
    VendorMembership, VendorStatusHistory,
)
from vendors.owner_services import _audit_recorder
from vendors.pg_repositories import (
    PostgreSQLDocumentRepository, PostgreSQLKYCRepository, require_sensitive_writes_enabled,
)
from vendors.rbac import VendorRBACAuthorizer, build_trusted_access_request
from vendors.services import VendorConflictError, VendorNotFoundError, VendorServiceError
from warehouses import services as sites
from warehouses.pg_repositories import PostgreSQLWarehouseRepository


# Directory
def directory(*, ordering="-created_at", search="", registered_from=None, registered_to=None,
              status=None, kyc_status=None) -> QuerySet:
    """One correlated latest-state projection, including vendors without KYC."""
    latest = VendorKYC.objects.filter(vendor_id=OuterRef("pk")).order_by("-revision")
    rows = Vendor.objects.annotate(kyc_status=Subquery(latest.values("state")[:1]))
    if search:
        rows = rows.filter(Q(store_name__icontains=search) | Q(slug__icontains=search))
    if status:
        rows = rows.filter(status=status)
    if kyc_status:
        rows = rows.filter(kyc_status=kyc_status)
    if registered_from:
        rows = rows.filter(created_at__date__gte=registered_from)
    if registered_to:
        rows = rows.filter(created_at__date__lte=registered_to)
    return rows.order_by(ordering, "id")


# Require Vendor
def require_vendor(vendor_id: UUID) -> None:
    if not Vendor.objects.filter(pk=vendor_id).exists():
        raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")


# Members
def members(vendor_id: UUID) -> QuerySet:
    return VendorMembership.objects.filter(vendor_id=vendor_id).order_by("created_at", "id")


# History
def history(vendor_id: UUID) -> QuerySet:
    return VendorStatusHistory.objects.filter(vendor_id=vendor_id).order_by("-sequence").values(
        "sequence", "event", "before", "after", "actor_id", "kyc_id", "subject_id", "reason", "created_at",
    )


# Revisions
def revisions(vendor_id: UUID) -> QuerySet:
    return VendorKYC.objects.filter(vendor_id=vendor_id).order_by("-revision").values(
        "id", "revision", "state", "identity_check", "reviewer_id", "submitted_at", "valid_until",
    )


# Latest
def _latest(vendor_id: UUID) -> dict:
    row = revisions(vendor_id).first()
    if row is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    return row


# Masked KYC
def masked_kyc(*, actor, vendor_id: UUID):
    return kyc_services.get_vendor_kyc(
        actor=actor, vendor_id=vendor_id, kyc_id=_latest(vendor_id)["id"], for_review=True,
        kms=get_kms_provider(), audit_recorder=_audit_recorder(),
        repository=PostgreSQLKYCRepository(load_related_states=False, include_match=False),
    )


# Review KYC
@transaction.atomic
def review_kyc(action, *, actor, vendor_id: UUID, kyc_id: UUID, **fields):
    require_sensitive_writes_enabled()
    lifecycle._acquire_vendor_lock(vendor_id, using="default")
    return action(actor=actor, vendor_id=vendor_id, kyc_id=kyc_id,
                  repository=PostgreSQLKYCRepository(include_match=False), **fields)


# Documents
def documents(vendor_id: UUID) -> QuerySet:
    return VendorDocument.objects.filter(kyc__vendor_id=vendor_id).order_by("-created_at", "id").values(
        "id", "kyc_id", "kind", "state", "media_type", "byte_size", "reviewed_by_id", "reviewed_at",
    )


# Document
def document(*, actor, vendor_id: UUID, document_id: UUID) -> dict:
    row = documents(vendor_id).filter(pk=document_id).first()
    if row is None:
        raise VendorNotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
    _audit_recorder().record(security.build_evidence_accessed_event(
        actor_id=actor.pk, vendor_id=vendor_id, kyc_id=row["kyc_id"], document_id=document_id,
        reason_code="DOCUMENT_METADATA_VIEW", field_names=frozenset({"kind", "state", "media_type", "byte_size"}),
    ))
    return row


# Review Document
@transaction.atomic
def review_document(action, *, actor, vendor_id: UUID, document_id: UUID, **fields):
    require_sensitive_writes_enabled()
    lifecycle._acquire_vendor_lock(vendor_id, using="default")
    row = documents(vendor_id).filter(pk=document_id).first()
    if row is None:
        raise VendorNotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
    repo = PostgreSQLDocumentRepository(metadata_only=True)
    if repo.get_kyc_state(vendor_id, row["kyc_id"]) not in OPEN_STATES:
        raise VendorConflictError("KYC revision is frozen.", code="KYC_FROZEN")
    return action(actor=actor, vendor_id=vendor_id, kyc_id=row["kyc_id"], document_id=document_id,
                  repository=repo, **fields)


# Bank
def _bank(vendor_id: UUID, *, sensitive=False) -> dict:
    revision = _latest(vendor_id)
    fields = ["state", "checked_at"]
    if sensitive:
        fields.extend(["id", "kyc_id", "holder_cipher", "number_cipher", "routing_cipher"])
    row = VendorBankAccount.objects.filter(
        kyc_id=revision["id"], kyc__vendor_id=vendor_id,
    ).values(*fields).first()
    if row is None:
        raise VendorNotFoundError("Bank account not found.", code="BANK_NOT_FOUND")
    return row


# Bank Status
def bank_status(vendor_id: UUID) -> dict:
    return _bank(vendor_id)


# Masked Bank
def masked_bank(*, actor, vendor_id: UUID) -> MaskedBankAccountDTO:
    kyc_services._require_admin_reviewer(actor=actor, vendor_id=vendor_id, perm_code=PERM_VERIFY_BANK)
    row = _bank(vendor_id, sensitive=True)
    request = build_trusted_access_request(
        user=actor, vendor_id=vendor_id, target_model=security.MODEL_VENDOR_BANK_ACCOUNT,
        record_id=row["id"], field_names=security.BANK_ENCRYPTED_FIELDS,
        purpose=AccessPurpose.BANK_VERIFICATION, reason_code="BANK_REVIEW_VIEW",
        required_permission=security.PERM_REVEAL_BANK, kyc_id=row["kyc_id"],
    )
    masked = security.get_masked_bank_summary(
        holder_cipher=bytes(row["holder_cipher"]), number_cipher=bytes(row["number_cipher"]),
        routing_cipher=bytes(row["routing_cipher"]), vendor_id=vendor_id, bank_account_id=row["id"],
        request=request, kms=get_kms_provider(), authorizer=VendorRBACAuthorizer(),
        audit_recorder=_audit_recorder(),
    )
    return MaskedBankAccountDTO(id=row["id"], kyc_id=row["kyc_id"], vendor_id=vendor_id,
                                state=row["state"], checked_at=row["checked_at"], masked=masked)


# Reject Bank
def reject_bank(*, actor, vendor_id: UUID, reason_code: str) -> None:
    """A reason cannot replace the mandatory trusted verification evidence."""
    kyc_services._require_admin_reviewer(actor=actor, vendor_id=vendor_id, perm_code=PERM_VERIFY_BANK)
    if bank_status(vendor_id)["state"] != BankState.PENDING or _latest(vendor_id)["state"] not in OPEN_STATES:
        raise VendorConflictError("Bank decision is frozen.", code="BANK_FROZEN")
    raise VendorServiceError("Trusted bank verification evidence unavailable.", code="EXTERNAL_VERIFICATION_DISABLED")


# Masked Site
def masked_site(*, actor, vendor_id: UUID, warehouse_id: UUID):
    return sites.get_warehouse(
        actor=actor, vendor_id=vendor_id, warehouse_id=warehouse_id, for_review=True,
        include_masked_details=True, kms=get_kms_provider(), audit_recorder=_audit_recorder(),
        repository=PostgreSQLWarehouseRepository(manage_courier=False),
    )


# Review Site
@transaction.atomic
def review_site(action, *, actor, vendor_id: UUID, warehouse_id: UUID, **fields):
    require_sensitive_writes_enabled()
    sites._acquire_lock(vendor_id)
    return action(actor=actor, vendor_id=vendor_id, warehouse_id=warehouse_id,
                  repository=PostgreSQLWarehouseRepository(manage_courier=False), **fields)


# Change Status
@transaction.atomic
def change_status(action, *, actor, vendor_id: UUID, **fields) -> Vendor:
    """Match site writers' lock order before the lifecycle eligibility check."""
    require_sensitive_writes_enabled()
    sites._acquire_lock(vendor_id)
    return action(actor=actor, vendor_id=vendor_id, **fields)

