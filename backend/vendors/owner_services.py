"""Owner API orchestration for the gated PostgreSQL repositories."""

from typing import NoReturn
from uuid import UUID

from django.conf import settings
from django.db import connections, transaction

from config.db_routers import AUDIT_DB_ALIAS
from core.security import BlindIndexService, FileValidationPolicy
from core.security.blind_index import IndexPurpose, LookupKeyRing
from core.security.exceptions import KeyConfigurationError, MalwareScanError
from core.security.kms import get_kms_provider
from core.security.malware import get_malware_scanner
from core.security.private_storage import get_private_storage_backend
from vendors import bank_services as bank
from vendors import document_services as documents
from vendors import kyc_services as kyc
from vendors.audit import VendorStatusHistoryAuditRecorder
from vendors.models import KYCState, VendorBankAccount, VendorKYC
from vendors.pg_repositories import (
    PostgreSQLBankAccountRepository,
    PostgreSQLDocumentRepository,
    PostgreSQLKYCRepository,
    require_sensitive_writes_enabled,
)
from vendors.services import VendorConflictError, VendorNotFoundError, _require_active_owner


# Indexes
def _indexes() -> BlindIndexService:
    return BlindIndexService(
        pan_keys=LookupKeyRing.from_env_spec(
            IndexPurpose.PAN, settings.VENDOR_LOOKUP_PAN_KEYS,
            current_version=settings.VENDOR_LOOKUP_PAN_ACTIVE_VERSION,
        ),
        bank_keys=LookupKeyRing.from_env_spec(
            IndexPurpose.BANK_ACCOUNT, settings.VENDOR_LOOKUP_BANK_KEYS,
            current_version=settings.VENDOR_LOOKUP_BANK_ACTIVE_VERSION,
        ),
    )


# History
def history(*, actor, vendor_id: UUID):
    """Project only non-sensitive revision metadata, newest first."""
    _require_active_owner(actor=actor, vendor_id=vendor_id)
    return VendorKYC.objects.filter(vendor_id=vendor_id).order_by("-revision").values(
        "id", "revision", "state", "identity_check", "submitted_at"
    )


# Status
def status(**owner) -> dict:
    row = history(**owner).first()
    if row is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    return row


def _audit_recorder() -> VendorStatusHistoryAuditRecorder:
    if AUDIT_DB_ALIAS not in connections:
        raise KeyConfigurationError("Independent evidence auditing is required.")
    return VendorStatusHistoryAuditRecorder(using=AUDIT_DB_ALIAS)


# Current
def current(**owner) -> kyc.MaskedKYCSummaryDTO:
    row = status(**owner)
    return kyc.get_vendor_kyc(
        **owner, kyc_id=row["id"], kms=get_kms_provider(),
        repository=PostgreSQLKYCRepository(load_related_states=False),
        audit_recorder=_audit_recorder(),
    )


# Change Revision
@transaction.atomic
def change_revision(*, actor, vendor_id: UUID, action: str, fields: dict) -> kyc.KYCRecordView:
    """Serialize selection and mutation so a stale draft cannot overwrite submission."""
    require_sensitive_writes_enabled()
    kyc._acquire_lock(vendor_id)
    owner = dict(actor=actor, vendor_id=vendor_id)
    latest = history(**owner).first()
    repo = PostgreSQLKYCRepository(load_related_states=False)
    if action == "create" and latest:
        raise VendorConflictError("Use resubmit for a new revision.", code="REVISION_EXISTS")
    if action != "create" and not latest:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    if action == "resubmit" and latest["state"] not in (
        KYCState.WITHDRAWN, KYCState.REJECTED, KYCState.CHANGES_REQUESTED,
    ):
        raise VendorConflictError("Revision cannot be resubmitted.", code="INVALID_KYC_TRANSITION")
    if action in ("submit", "withdraw"):
        transition = kyc.submit_kyc if action == "submit" else kyc.withdraw_kyc
        return transition(**owner, kyc_id=latest["id"], repository=repo)
    if action == "update":
        owner["kyc_id"] = latest["id"]
    write = {"create": kyc.create_kyc_draft, "update": kyc.update_kyc_draft,
             "resubmit": kyc.resubmit_kyc}[action]
    return write(**owner, **fields, repository=repo, kms=get_kms_provider(), blind_index=_indexes())


# Document Metadata
def document_metadata(*, document_id: UUID | None = None, **owner):
    revision = status(**owner)
    repo = PostgreSQLDocumentRepository()
    if document_id is None:
        return documents.get_vendor_documents(**owner, kyc_id=revision["id"], repository=repo)
    record = repo.get_document(owner["vendor_id"], revision["id"], document_id)
    if record is None:
        raise VendorNotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
    return documents._to_dto(record)


# Store Document
def store_document(*, actor, vendor_id: UUID, file, document_id: UUID | None = None,
                   kind: str | None = None) -> documents.DocumentRecordView:
    """Commit replacement atomically and remove the new object on commit failure."""
    require_sensitive_writes_enabled()
    storage = get_private_storage_backend()
    scanner = get_malware_scanner()
    owner = dict(actor=actor, vendor_id=vendor_id)
    record = None
    try:
        with transaction.atomic(durable=True):
            kyc._acquire_lock(vendor_id)
            revision = status(**owner)
            kwargs = dict(
                **owner, kyc_id=revision["id"], storage=storage, scanner=scanner,
                repository=PostgreSQLDocumentRepository(), filename=file.name,
                declared_content_type=file.content_type,
                data=file.read(FileValidationPolicy().max_bytes + 1),
            )
            if document_id is None:
                record = documents.upload_vendor_document(**kwargs, kind=kind)
            else:
                record = documents.replace_vendor_document(**kwargs, document_id=document_id)
            if record.state != documents.DocumentState.CLEAN:
                raise MalwareScanError("A clean scan is required.")
        return record
    except Exception:
        if record is not None:
            documents.discard_upload(storage, record.object_ref)
        raise


# Bank Revision
def _bank_revision(*, actor, vendor_id: UUID) -> UUID:
    """Resolve the latest owned revision without reading KYC evidence."""
    _require_active_owner(actor=actor, vendor_id=vendor_id)
    revision = (VendorKYC.objects.filter(vendor_id=vendor_id).order_by("-revision")
                .values_list("id", flat=True).first())
    if revision is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    return revision


# Save Bank Account
@transaction.atomic
def save_bank_account(*, fields: dict, update: bool, **owner) -> bank.BankAccountRecordView:
    """Serialize edits with revision submission and other owner writes."""
    require_sensitive_writes_enabled()
    kyc._acquire_lock(owner["vendor_id"])
    revision = _bank_revision(**owner)
    write = bank.update_bank_account if update else bank.add_bank_account
    return write(
        **owner, **fields, kyc_id=revision, kms=get_kms_provider(), blind_index=_indexes(),
        repository=PostgreSQLBankAccountRepository(include_evidence=False),
    )


# Masked Bank Account
def masked_bank_account(**owner) -> bank.MaskedBankAccountDTO:
    return bank.get_masked_bank_account(
        **owner, kyc_id=_bank_revision(**owner), kms=get_kms_provider(),
        audit_recorder=_audit_recorder(), repository=PostgreSQLBankAccountRepository(include_evidence=False),
    )


# Bank Status
def bank_status(**owner) -> dict:
    """Status never loads or decrypts the beneficiary details."""
    row = VendorBankAccount.objects.filter(
        kyc_id=_bank_revision(**owner), kyc__vendor_id=owner["vendor_id"],
    ).values("state", "checked_at").first()
    if row is None:
        raise VendorNotFoundError("Bank account not found.", code="BANK_NOT_FOUND")
    return row


# Request Bank Verification
def request_bank_verification(**owner) -> NoReturn:
    bank.submit_bank_account_verification(
        **owner, kyc_id=_bank_revision(**owner),
        repository=PostgreSQLBankAccountRepository(include_evidence=False),
    )
