"""Vendor private document upload, replacement, and review services (MV-1F.2).

Guarantees:
- Reuses ``core.security`` validation, malware scanning (fails closed on
  ``UNSCANNED`` / ``INFECTED`` / ``ERROR``), private storage quarantine, and
  opaque object references (never permanent public URLs).
- Preserves ``SensitiveSchemaOnly`` on ``VendorDocument`` via ``DocumentRepository``
  (default ``LockedDocumentRepository`` raises ``SensitiveWritesDisabledError``).
- Enforces mandatory non-PII ``rejection_reason``, ``reviewed_by``, and
  ``reviewed_at`` matching PostgreSQL migration ``0004_document_review_trigger``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
import re
from uuid import UUID, uuid4

from django.utils import timezone

from authorization.services import has_permission
from core.security import (
    DisabledMalwareScanner,
    FileValidationPolicy,
    MalwareScanError,
    MalwareScanner,
    PrivateStorageBackend,
    ScanStatus,
    StorageZone,
    validate_upload_bytes,
)
from vendors.kyc_services import (
    PERM_REVIEW_KYC,
    SensitiveWritesDisabledError,
    _require_admin_reviewer,
)
from vendors.models import DocumentKind, DocumentState, KYCState, VendorDocument, VendorMembership
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorValidationError,
    _require_active_owner,
    _require_eligible_user,
)

# Reject accidental PAN or long account-number strings inside rejection_reason.
_PAN_LEAK_RE = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]")
_LONG_DIGIT_RE = re.compile(r"\d{8,}")


# Document Record Endpoint
@dataclass(frozen=True, slots=True)
class DocumentRecordView:
    id: UUID
    kyc_id: UUID
    vendor_id: UUID
    kind: str
    object_ref: str
    digest: str
    media_type: str
    byte_size: int
    state: str
    rejection_reason: str | None = None
    reviewed_by_id: object | None = None
    reviewed_at: datetime | None = None


# Masked Document DTO
@dataclass(frozen=True, slots=True)
class MaskedDocumentDTO:
    """Safe document metadata projection (never exposes storage paths or public URLs)."""

    id: UUID
    kyc_id: UUID
    kind: str
    media_type: str
    byte_size: int
    state: str
    rejection_reason: str | None
    reviewed_at: datetime | None


# Document Repository
class DocumentRepository(ABC):
    @abstractmethod
    def get_kyc_state(self, vendor_id: UUID, kyc_id: UUID) -> str | None: ...

    @abstractmethod
    def list_documents(self, vendor_id: UUID, kyc_id: UUID) -> list[DocumentRecordView]: ...

    @abstractmethod
    def get_document(self, vendor_id: UUID, kyc_id: UUID, document_id: UUID) -> DocumentRecordView | None: ...

    @abstractmethod
    def create_document(self, record: DocumentRecordView, *, actor_id: object, operation_id: UUID) -> DocumentRecordView: ...

    @abstractmethod
    def update_review(
        self,
        *,
        record: DocumentRecordView,
        new_state: str,
        rejection_reason: str | None,
        reviewed_by_id: object,
        reviewed_at: datetime,
        operation_id: UUID,
    ) -> DocumentRecordView: ...

    @abstractmethod
    def delete_rejected_draft_document(self, record: DocumentRecordView) -> None: ...


# Locked Document Repository
class LockedDocumentRepository(DocumentRepository):
    """Default repository: read-only metadata allowed; writes remain locked."""

    def __init__(self, *, using: str = "default") -> None:
        self._using = using

    def _to_view(self, obj: VendorDocument, vendor_id: UUID) -> DocumentRecordView:
        return DocumentRecordView(
            id=obj.pk,
            kyc_id=obj.kyc_id,
            vendor_id=vendor_id,
            kind=obj.kind,
            object_ref=obj.object_ref,
            digest=obj.digest,
            media_type=obj.media_type,
            byte_size=obj.byte_size,
            state=obj.state,
            rejection_reason=obj.rejection_reason,
            reviewed_by_id=obj.reviewed_by_id,
            reviewed_at=obj.reviewed_at,
        )

    def get_kyc_state(self, vendor_id: UUID, kyc_id: UUID) -> str | None:
        from vendors.models import VendorKYC

        return (
            VendorKYC.objects.using(self._using)
            .filter(pk=kyc_id, vendor_id=vendor_id)
            .values_list("state", flat=True)
            .first()
        )

    def list_documents(self, vendor_id: UUID, kyc_id: UUID) -> list[DocumentRecordView]:
        rows = VendorDocument.objects.using(self._using).filter(kyc_id=kyc_id, kyc__vendor_id=vendor_id).order_by("created_at", "id")
        return [self._to_view(r, vendor_id) for r in rows]

    def get_document(self, vendor_id: UUID, kyc_id: UUID, document_id: UUID) -> DocumentRecordView | None:
        row = VendorDocument.objects.using(self._using).filter(pk=document_id, kyc_id=kyc_id, kyc__vendor_id=vendor_id).first()
        return self._to_view(row, vendor_id) if row else None

    def create_document(self, record: DocumentRecordView, *, actor_id: object, operation_id: UUID) -> DocumentRecordView:
        raise SensitiveWritesDisabledError()

    def update_review(self, **kwargs) -> DocumentRecordView:
        raise SensitiveWritesDisabledError()

    def delete_rejected_draft_document(self, record: DocumentRecordView) -> None:
        raise SensitiveWritesDisabledError()


# Validate Rejection Reason
def _validate_rejection_reason(reason: str) -> str:
    if not isinstance(reason, str):
        raise VendorValidationError("Rejection reason must be a string.", code="INVALID_REJECTION_REASON")
    cleaned = reason.strip()
    if not cleaned:
        raise VendorValidationError("Rejection reason must not be blank.", code="BLANK_REJECTION_REASON")
    if len(cleaned) > 255:
        raise VendorValidationError("Rejection reason exceeds 255 characters.", code="REJECTION_REASON_TOO_LONG")
    if _PAN_LEAK_RE.search(cleaned.upper()) or _LONG_DIGIT_RE.search(cleaned):
        raise VendorValidationError(
            "Rejection reason must not contain PAN or account numbers.",
            code="SENSITIVE_REJECTION_REASON",
        )
    return cleaned


# To DTO
def _to_dto(record: DocumentRecordView) -> MaskedDocumentDTO:
    return MaskedDocumentDTO(
        id=record.id,
        kyc_id=record.kyc_id,
        kind=record.kind,
        media_type=record.media_type,
        byte_size=record.byte_size,
        state=record.state,
        rejection_reason=record.rejection_reason,
        reviewed_at=record.reviewed_at,
    )


# Discard Upload
def discard_upload(storage: PrivateStorageBackend, object_ref: str) -> None:
    """Attempt both zones even if a promotion only partially completed."""
    try:
        storage.delete(object_ref, zone=StorageZone.QUARANTINE)
    finally:
        storage.delete(object_ref, zone=StorageZone.CLEAN)


# Upload Vendor Document
def upload_vendor_document(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    kind: str,
    data: bytes,
    filename: str | None,
    declared_content_type: str | None,
    storage: PrivateStorageBackend,
    scanner: MalwareScanner | None = None,
    policy: FileValidationPolicy | None = None,
    operation_id: UUID | None = None,
    repository: DocumentRepository | None = None,
    using: str = "default",
) -> DocumentRecordView:
    """Validate, quarantine, scan, and record a vendor KYC document.

    Files are ALWAYS quarantined first. Only an explicit ``ScanStatus.CLEAN``
    verdict promotes the object to ``CLEAN``; ``UNSCANNED``/``INFECTED``/``ERROR``
    are strictly blocked from being marked clean.
    """
    db_actor, _ = _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    if kind not in DocumentKind.values:
        raise VendorValidationError("Unsupported document kind.", code="INVALID_DOCUMENT_KIND")

    repo = repository or LockedDocumentRepository(using=using)
    kyc_state = repo.get_kyc_state(vendor_id, kyc_id)
    if kyc_state is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    if kyc_state != KYCState.DRAFT:
        raise VendorConflictError("Documents can only be uploaded to a DRAFT KYC revision.", code="KYC_FROZEN")

    validated = validate_upload_bytes(
        data,
        filename=filename,
        declared_content_type=declared_content_type,
        policy=policy,
    )
    stored = storage.put_quarantine(data, validated=validated)

    try:
        active_scanner = scanner or DisabledMalwareScanner()
        scan_result = active_scanner.scan_bytes(
            data,
            media_type=validated.media_type,
            sha256_digest=validated.sha256_digest,
        )
        if scan_result.status == ScanStatus.INFECTED:
            raise VendorValidationError("Uploaded document failed malware inspection.", code="INFECTED_DOCUMENT")
        if scan_result.status == ScanStatus.ERROR:
            raise MalwareScanError("Malware scanning failed; document rejected.")

        final_state = DocumentState.QUARANTINED
        if scan_result.status == ScanStatus.CLEAN:
            storage.promote_to_clean(
                stored.object_ref,
                expected_digest=validated.sha256_digest,
                scan_result=scan_result,
                media_type=validated.media_type,
            )
            final_state = DocumentState.CLEAN

        record = DocumentRecordView(
            id=uuid4(),
            kyc_id=kyc_id,
            vendor_id=vendor_id,
            kind=kind,
            object_ref=stored.object_ref,
            digest=validated.sha256_digest,
            media_type=validated.media_type,
            byte_size=validated.byte_size,
            state=final_state,
        )
        return repo.create_document(record, actor_id=db_actor.pk, operation_id=operation_id or uuid4())
    except Exception:
        discard_upload(storage, stored.object_ref)
        raise


# Get Vendor Documents
def get_vendor_documents(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    repository: DocumentRepository | None = None,
    using: str = "default",
) -> list[MaskedDocumentDTO]:
    """List safe document metadata for active vendor member or authorized reviewer."""
    db_actor = _require_eligible_user(actor, using=using)
    is_member = VendorMembership.objects.using(using).filter(user_id=db_actor.pk, vendor_id=vendor_id, revoked_at__isnull=True).exists()
    if not is_member and not has_permission(db_actor, PERM_REVIEW_KYC):
        raise VendorPermissionError("Not authorized to view vendor documents.", code="ACCESS_DENIED")
    repo = repository or LockedDocumentRepository(using=using)
    return [_to_dto(r) for r in repo.list_documents(vendor_id, kyc_id)]


# Replace Vendor Document
def replace_vendor_document(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    document_id: UUID,
    data: bytes,
    filename: str | None,
    declared_content_type: str | None,
    storage: PrivateStorageBackend,
    scanner: MalwareScanner | None = None,
    policy: FileValidationPolicy | None = None,
    operation_id: UUID | None = None,
    repository: DocumentRepository | None = None,
    using: str = "default",
) -> DocumentRecordView:
    """Replace a REJECTED document inside a DRAFT KYC revision (matches PG trigger)."""
    _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedDocumentRepository(using=using)
    existing = repo.get_document(vendor_id, kyc_id, document_id)
    if existing is None:
        raise VendorNotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
    if existing.state != DocumentState.REJECTED:
        raise VendorConflictError("Only rejected draft documents can be replaced.", code="DOCUMENT_NOT_REPLACEABLE")
    repo.delete_rejected_draft_document(existing)
    return upload_vendor_document(
        actor=actor,
        vendor_id=vendor_id,
        kyc_id=kyc_id,
        kind=existing.kind,
        data=data,
        filename=filename,
        declared_content_type=declared_content_type,
        storage=storage,
        scanner=scanner,
        policy=policy,
        operation_id=operation_id,
        repository=repo,
        using=using,
    )


# Verify Vendor Document
def verify_vendor_document(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    document_id: UUID,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    repository: DocumentRepository | None = None,
    using: str = "default",
) -> DocumentRecordView:
    """Verify a CLEAN document (admin-only; blocks self-approval and unscanned docs)."""
    db_actor = _require_admin_reviewer(actor=actor, vendor_id=vendor_id, allow_superuser=allow_superuser, using=using)
    repo = repository or LockedDocumentRepository(using=using)
    existing = repo.get_document(vendor_id, kyc_id, document_id)
    if existing is None:
        raise VendorNotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
    if existing.state != DocumentState.CLEAN:
        raise VendorConflictError("Only CLEAN documents can be verified.", code="INVALID_DOCUMENT_TRANSITION")
    return repo.update_review(
        record=existing,
        new_state=DocumentState.VERIFIED,
        rejection_reason=None,
        reviewed_by_id=db_actor.pk,
        reviewed_at=timezone.now(),
        operation_id=operation_id or uuid4(),
    )


# Reject Vendor Document
def reject_vendor_document(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    document_id: UUID,
    rejection_reason: str,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    repository: DocumentRepository | None = None,
    using: str = "default",
) -> DocumentRecordView:
    """Reject a QUARANTINED or CLEAN document with mandatory non-PII reason."""
    db_actor = _require_admin_reviewer(actor=actor, vendor_id=vendor_id, allow_superuser=allow_superuser, using=using)
    clean_reason = _validate_rejection_reason(rejection_reason)
    repo = repository or LockedDocumentRepository(using=using)
    existing = repo.get_document(vendor_id, kyc_id, document_id)
    if existing is None:
        raise VendorNotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
    if existing.state not in (DocumentState.QUARANTINED, DocumentState.CLEAN):
        raise VendorConflictError("Document review decision is already frozen.", code="DOCUMENT_FROZEN")
    return repo.update_review(
        record=existing,
        new_state=DocumentState.REJECTED,
        rejection_reason=clean_reason,
        reviewed_by_id=db_actor.pk,
        reviewed_at=timezone.now(),
        operation_id=operation_id or uuid4(),
    )
