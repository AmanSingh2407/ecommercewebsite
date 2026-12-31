"""Vendor KYC draft, submission, and admin review services (MV-1F.2).

SECURITY GATE:
- ``VendorKYC`` inherits ``SensitiveSchemaOnly``. This module NEVER calls
  ``save()``, ``save_base()``, or ``delete()`` on ``VendorKYC`` directly and
  NEVER bypasses ``SensitiveSchemaOnly``.
- Default repository is ``LockedKYCRepository``, which runs ALL authorization,
  normalization, encryption, blind-index duplicate detection, state-transition,
  and self-approval checks, then raises ``SensitiveWritesDisabledError`` before
  any database write.
- Production fails closed without an approved KMS/storage/AV/write gate.
- Approving KYC NEVER automatically sets ``Vendor.status = ACTIVE``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from django.db import connections
from django.utils import timezone

from authorization.services import has_permission
from core.security import (
    AccessPurpose,
    BlindIndexService,
    EvidenceAuditRecorder,
    KeyManagementProvider,
    SensitiveAccessAuthorizer,
    SensitiveAccessDeniedError,
    SensitiveAccessRequest,
)
from vendors.audit import compute_vendor_audit_lock_key
from vendors.models import (
    DocumentKind,
    DocumentState,
    IdentityCheck,
    KYCState,
    MembershipRole,
    OPEN_STATES,
    TaxPath,
    VendorEvent,
    VendorKYC,
    VendorMembership,
    VendorStatusHistory,
)
from vendors.rbac import VendorRBACAuthorizer, build_trusted_access_request
from vendors.security import (
    MODEL_VENDOR_KYC,
    MaskedVendorKYC,
    PERM_REVEAL_KYC,
    compute_pan_match_candidates,
    encrypt_legal_name,
    encrypt_pan_bundle,
    encrypt_tax_identifier,
    get_masked_kyc_summary,
)
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorServiceError,
    VendorValidationError,
    _require_active_owner,
    _require_eligible_user,
    _validate_reason_code,
)

SENSITIVE_WRITES_ENABLED = False
PERM_REVIEW_KYC = "vendors.review_kyc"

ALLOWED_KYC_TRANSITIONS: dict[str, frozenset[str]] = {
    KYCState.DRAFT: frozenset({KYCState.SUBMITTED, KYCState.WITHDRAWN}),
    KYCState.SUBMITTED: frozenset({KYCState.REVIEWING, KYCState.WITHDRAWN}),
    KYCState.REVIEWING: frozenset({KYCState.APPROVED, KYCState.REJECTED, KYCState.CHANGES_REQUESTED}),
    KYCState.CHANGES_REQUESTED: frozenset(),
    KYCState.REJECTED: frozenset(),
    KYCState.APPROVED: frozenset(),
    KYCState.WITHDRAWN: frozenset(),
}

REQUIRED_DOCUMENT_KINDS = frozenset(
    {
        DocumentKind.BUSINESS_PROOF,
        DocumentKind.PAN_PROOF,
        DocumentKind.CANCELLED_CHEQUE,
    }
)


# Sensitive Writes Disabled Error
class SensitiveWritesDisabledError(VendorServiceError):
    """Raised while ``SensitiveSchemaOnly`` prevents direct evidence persistence."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message or "Sensitive seller writes remain disabled pending SensitiveSchemaOnly unlock approval.",
            code="SENSITIVE_WRITES_DISABLED",
        )


# KYC Record Endpoint
@dataclass(frozen=True, slots=True)
class KYCRecordView:
    """Immutable projection of a KYC revision for service/repository boundaries."""

    id: UUID
    vendor_id: UUID
    revision: int
    state: str
    legal_name_cipher: bytes | None = None
    trade_name: str | None = None
    constitution: str | None = None
    pan_cipher: bytes | None = None
    pan_match: bytes | None = None
    tax_path: str | None = None
    tax_id_cipher: bytes | None = None
    identity_check: str = IdentityCheck.PENDING
    submitted_at: datetime | None = None
    reviewer_id: object | None = None
    valid_until: datetime | None = None
    document_states: Mapping[str, str] = field(default_factory=dict)
    bank_state: str | None = None


# KYC Status DTO
@dataclass(frozen=True, slots=True)
class KYCStatusDTO:
    """Non-sensitive KYC status projection."""

    kyc_id: UUID
    vendor_id: UUID
    revision: int
    state: str
    identity_check: str
    submitted_at: datetime | None
    valid_until: datetime | None


# Masked KYC Summary DTO
@dataclass(frozen=True, slots=True)
class MaskedKYCSummaryDTO:
    """Safe masked KYC response (no plaintext PAN/GSTIN/legal name)."""

    kyc_id: UUID
    vendor_id: UUID
    revision: int
    state: str
    trade_name: str | None
    constitution: str | None
    tax_path: str | None
    identity_check: str
    masked: MaskedVendorKYC | None
    submitted_at: datetime | None


# KYC Repository
class KYCRepository(ABC):
    """Persistence seam keeping ``SensitiveSchemaOnly`` enforced by default."""

    @abstractmethod
    def get_open_revision(self, vendor_id: UUID) -> KYCRecordView | None: ...

    @abstractmethod
    def get_revision(self, vendor_id: UUID, kyc_id: UUID) -> KYCRecordView | None: ...

    @abstractmethod
    def get_latest_revision_number(self, vendor_id: UUID) -> int: ...

    @abstractmethod
    def has_other_vendor_pan_match(self, *, vendor_id: UUID, candidates: list[bytes]) -> bool: ...

    @abstractmethod
    def create_draft(self, record: KYCRecordView, *, actor_id: object, operation_id: UUID, duplicate_candidates: list[bytes] | None = None) -> KYCRecordView: ...

    @abstractmethod
    def update_draft(self, record: KYCRecordView, *, duplicate_candidates: list[bytes] | None = None) -> KYCRecordView: ...

    @abstractmethod
    def transition_state(
        self,
        *,
        record: KYCRecordView,
        new_state: str,
        event: str,
        actor_id: object,
        reason_code: str | None,
        submitted_at: datetime | None = None,
        reviewer_id: object | None = None,
        valid_until: datetime | None = None,
        operation_id: UUID,
    ) -> KYCRecordView: ...


# Locked KYC Repository
class LockedKYCRepository(KYCRepository):
    """Default repository: allows read-only status/history; blocks all sensitive writes."""

    def __init__(self, *, using: str = "default") -> None:
        self._using = using

    def _to_view(self, obj: VendorKYC) -> KYCRecordView:
        return KYCRecordView(
            id=obj.pk,
            vendor_id=obj.vendor_id,
            revision=obj.revision,
            state=obj.state,
            legal_name_cipher=bytes(obj.legal_name) if obj.legal_name is not None else None,
            trade_name=obj.trade_name,
            constitution=obj.constitution,
            pan_cipher=bytes(obj.pan_cipher) if obj.pan_cipher is not None else None,
            pan_match=bytes(obj.pan_match) if obj.pan_match is not None else None,
            tax_path=obj.tax_path,
            tax_id_cipher=bytes(obj.tax_id_cipher) if obj.tax_id_cipher is not None else None,
            identity_check=obj.identity_check,
            submitted_at=obj.submitted_at,
            reviewer_id=obj.reviewer_id,
            valid_until=obj.valid_until,
        )

    def get_open_revision(self, vendor_id: UUID) -> KYCRecordView | None:
        obj = VendorKYC.objects.using(self._using).filter(vendor_id=vendor_id, state__in=OPEN_STATES).first()
        return self._to_view(obj) if obj else None

    def get_revision(self, vendor_id: UUID, kyc_id: UUID) -> KYCRecordView | None:
        obj = VendorKYC.objects.using(self._using).filter(pk=kyc_id, vendor_id=vendor_id).first()
        return self._to_view(obj) if obj else None

    def get_latest_revision_number(self, vendor_id: UUID) -> int:
        obj = VendorKYC.objects.using(self._using).filter(vendor_id=vendor_id).order_by("-revision").only("revision").first()
        return obj.revision if obj else 0

    def has_other_vendor_pan_match(self, *, vendor_id: UUID, candidates: list[bytes]) -> bool:
        if not candidates:
            return False
        return (
            VendorKYC.objects.using(self._using)
            .filter(pan_match__in=candidates)
            .exclude(vendor_id=vendor_id)
            .exists()
        )

    def create_draft(self, record: KYCRecordView, *, actor_id: object, operation_id: UUID, duplicate_candidates: list[bytes] | None = None) -> KYCRecordView:
        raise SensitiveWritesDisabledError()

    def update_draft(self, record: KYCRecordView, *, duplicate_candidates: list[bytes] | None = None) -> KYCRecordView:
        raise SensitiveWritesDisabledError()

    def transition_state(self, **kwargs) -> KYCRecordView:
        raise SensitiveWritesDisabledError()


# Require Admin Reviewer
def _require_admin_reviewer(*, actor, vendor_id: UUID, perm_code: str = PERM_REVIEW_KYC, allow_superuser: bool = False, using: str = "default"):
    db_actor = _require_eligible_user(actor, using=using)
    # Prevent self-review / self-approval: any member of the target vendor is blocked.
    if VendorMembership.objects.using(using).filter(user_id=db_actor.pk, vendor_id=vendor_id).exists():
        raise VendorPermissionError(
            "Vendor members cannot review or approve their own vendor's KYC.",
            code="SELF_APPROVAL_DENIED",
        )
    if db_actor.is_superuser:
        if not allow_superuser:
            raise VendorPermissionError("Superuser bypass is disabled for KYC review.", code="ADMIN_PERMISSION_DENIED")
        return db_actor
    if not has_permission(db_actor, perm_code):
        raise VendorPermissionError("Actor lacks required KYC review permission.", code="ADMIN_PERMISSION_DENIED")
    return db_actor


# Normalize Optional Text
def _normalize_optional_text(value: str | None, *, label: str, max_length: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise VendorValidationError(f"{label} must be a string.", code="INVALID_FIELD")
    cleaned = value.strip()
    if not cleaned:
        raise VendorValidationError(f"{label} must not be blank.", code="BLANK_FIELD")
    if len(cleaned) > max_length:
        raise VendorValidationError(f"{label} exceeds maximum length.", code="FIELD_TOO_LONG")
    return cleaned


# Validate Transition
def _validate_transition(current_state: str, target_state: str) -> None:
    allowed = ALLOWED_KYC_TRANSITIONS.get(current_state, frozenset())
    if target_state not in allowed:
        raise VendorConflictError(
            f"Invalid KYC state transition from {current_state} to {target_state}.",
            code="INVALID_KYC_TRANSITION",
        )


# Acquire Lock
def _acquire_lock(vendor_id: UUID, *, using: str = "default") -> None:
    conn = connections[using]
    if conn.vendor == "postgresql" and conn.in_atomic_block:
        with conn.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [compute_vendor_audit_lock_key(vendor_id)])


# Encrypt KYC Payload
def _encrypt_kyc_payload(
    *,
    vendor_id: UUID,
    kyc_id: UUID,
    legal_name: str | None,
    pan: str | None,
    tax_path: str | None,
    tax_identifier: str | None,
    kms: KeyManagementProvider,
    blind_index: BlindIndexService,
    repository: KYCRepository,
) -> tuple[bytes | None, bytes | None, bytes | None, str | None, bytes | None]:
    legal_cipher = None
    pan_cipher = None
    pan_match = None
    pan_candidates: list[bytes] = []
    norm_tax_path = None
    tax_cipher = None

    if legal_name is not None:
        legal_cipher = encrypt_legal_name(legal_name, vendor_id=vendor_id, kyc_id=kyc_id, kms=kms)
    if pan is not None:
        # Platform-wide duplicate check returning opaque conflict only (zero vendor leak).
        pan_candidates = compute_pan_match_candidates(pan, blind_index=blind_index)
        if repository.has_other_vendor_pan_match(vendor_id=vendor_id, candidates=pan_candidates):
            raise VendorConflictError("Identity conflict detected.", code="DUPLICATE_IDENTITY")
        pair = encrypt_pan_bundle(pan, vendor_id=vendor_id, kyc_id=kyc_id, kms=kms, blind_index=blind_index)
        pan_cipher = pair.cipher
        pan_match = pair.match_index
    if tax_path is not None:
        norm_tax_path = tax_path.strip().upper()
        if norm_tax_path not in set(TaxPath.values):
            raise VendorValidationError("Unsupported tax_path value.", code="INVALID_TAX_PATH")
        tax_cipher = encrypt_tax_identifier(
            norm_tax_path, tax_identifier, vendor_id=vendor_id, kyc_id=kyc_id, kms=kms
        )
    elif tax_identifier is not None:
        raise VendorValidationError("tax_path is required when providing a tax identifier.", code="INVALID_TAX_PATH")

    return legal_cipher, pan_cipher, pan_match, norm_tax_path, tax_cipher, pan_candidates


# ---------------------------------------------------------------------------
# Vendor-facing KYC Services
# ---------------------------------------------------------------------------


# Create KYC Draft
def create_kyc_draft(
    *,
    actor,
    vendor_id: UUID,
    kms: KeyManagementProvider,
    blind_index: BlindIndexService,
    legal_name: str | None = None,
    trade_name: str | None = None,
    constitution: str | None = None,
    pan: str | None = None,
    tax_path: str | None = None,
    tax_identifier: str | None = None,
    operation_id: UUID | None = None,
    repository: KYCRepository | None = None,
    using: str = "default",
) -> KYCRecordView:
    """Create a new DRAFT KYC revision (owner-only; single open revision enforced)."""
    db_actor, _ = _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedKYCRepository(using=using)
    _acquire_lock(vendor_id, using=using)

    if repo.get_open_revision(vendor_id) is not None:
        raise VendorConflictError("An open KYC revision already exists for this vendor.", code="OPEN_REVISION_EXISTS")

    kyc_id = uuid4()
    next_rev = repo.get_latest_revision_number(vendor_id) + 1
    clean_trade = _normalize_optional_text(trade_name, label="Trade name", max_length=150)
    clean_const = _normalize_optional_text(constitution, label="Constitution", max_length=40)
    legal_c, pan_c, pan_m, norm_tax, tax_c, pan_candidates = _encrypt_kyc_payload(
        vendor_id=vendor_id, kyc_id=kyc_id, legal_name=legal_name, pan=pan,
        tax_path=tax_path, tax_identifier=tax_identifier,
        kms=kms, blind_index=blind_index, repository=repo,
    )
    record = KYCRecordView(
        id=kyc_id, vendor_id=vendor_id, revision=next_rev, state=KYCState.DRAFT,
        legal_name_cipher=legal_c, trade_name=clean_trade, constitution=clean_const,
        pan_cipher=pan_c, pan_match=pan_m, tax_path=norm_tax, tax_id_cipher=tax_c,
        identity_check=IdentityCheck.PENDING,
    )
    return repo.create_draft(record, actor_id=db_actor.pk, operation_id=operation_id or uuid4(), duplicate_candidates=pan_candidates)


# Update KYC Draft
def update_kyc_draft(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    kms: KeyManagementProvider,
    blind_index: BlindIndexService,
    legal_name: str | None = None,
    trade_name: str | None = None,
    constitution: str | None = None,
    pan: str | None = None,
    tax_path: str | None = None,
    tax_identifier: str | None = None,
    repository: KYCRepository | None = None,
    using: str = "default",
) -> KYCRecordView:
    """Update a DRAFT KYC revision (frozen after submission)."""
    _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedKYCRepository(using=using)
    existing = repo.get_revision(vendor_id, kyc_id)
    if existing is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    if existing.state != KYCState.DRAFT:
        raise VendorConflictError("Submitted or decided KYC revisions are frozen.", code="KYC_FROZEN")

    legal_c, pan_c, pan_m, norm_tax, tax_c, pan_candidates = _encrypt_kyc_payload(
        vendor_id=vendor_id, kyc_id=existing.id, legal_name=legal_name, pan=pan,
        tax_path=tax_path, tax_identifier=tax_identifier,
        kms=kms, blind_index=blind_index, repository=repo,
    )
    updated = KYCRecordView(
        id=existing.id,
        vendor_id=existing.vendor_id,
        revision=existing.revision,
        state=existing.state,
        legal_name_cipher=legal_c if legal_name is not None else existing.legal_name_cipher,
        trade_name=_normalize_optional_text(trade_name, label="Trade name", max_length=150) if trade_name is not None else existing.trade_name,
        constitution=_normalize_optional_text(constitution, label="Constitution", max_length=40) if constitution is not None else existing.constitution,
        pan_cipher=pan_c if pan is not None else existing.pan_cipher,
        pan_match=pan_m if pan is not None else existing.pan_match,
        tax_path=norm_tax if tax_path is not None else existing.tax_path,
        tax_id_cipher=tax_c if tax_path is not None else existing.tax_id_cipher,
        identity_check=existing.identity_check,
        submitted_at=existing.submitted_at,
        reviewer_id=existing.reviewer_id,
        valid_until=existing.valid_until,
        document_states=existing.document_states,
        bank_state=existing.bank_state,
    )
    return repo.update_draft(updated, duplicate_candidates=pan_candidates)


# Get Vendor KYC
def get_vendor_kyc(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    kms: KeyManagementProvider,
    authorizer: SensitiveAccessAuthorizer | None = None,
    audit_recorder: EvidenceAuditRecorder | None = None,
    repository: KYCRepository | None = None,
    for_review: bool = False,
    using: str = "default",
) -> MaskedKYCSummaryDTO:
    """Return masked KYC data after server-side authorization and fail-closed audit."""
    if for_review:
        _require_admin_reviewer(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedKYCRepository(using=using)
    record = repo.get_revision(vendor_id, kyc_id)
    if record is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")

    masked = None
    if record.legal_name_cipher is not None and record.pan_cipher is not None and record.tax_path is not None:
        fields = {"legal_name", "pan_cipher"}
        if record.tax_id_cipher is not None:
            fields.add("tax_id_cipher")
        req = build_trusted_access_request(
            user=actor,
            vendor_id=vendor_id,
            target_model=MODEL_VENDOR_KYC,
            record_id=kyc_id,
            field_names=frozenset(fields),
            purpose=AccessPurpose.KYC_REVIEW if for_review else AccessPurpose.VENDOR_SELF_VIEW,
            reason_code="KYC_MASKED_VIEW",
            required_permission=PERM_REVEAL_KYC,
            allow_vendor_self_view=not for_review,
            kyc_id=kyc_id,
        )
        auth = authorizer or VendorRBACAuthorizer(using=using)
        try:
            masked = get_masked_kyc_summary(
                legal_name_cipher=record.legal_name_cipher,
                pan_cipher=record.pan_cipher,
                tax_path=record.tax_path,
                tax_id_cipher=record.tax_id_cipher,
                vendor_id=vendor_id,
                kyc_id=kyc_id,
                request=req,
                kms=kms,
                authorizer=auth,
                audit_recorder=audit_recorder,
            )
        except SensitiveAccessDeniedError as exc:
            raise VendorPermissionError(str(exc), code="ACCESS_DENIED") from exc
    elif not for_review:
        _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)

    return MaskedKYCSummaryDTO(
        kyc_id=record.id,
        vendor_id=record.vendor_id,
        revision=record.revision,
        state=record.state,
        trade_name=record.trade_name,
        constitution=record.constitution,
        tax_path=record.tax_path,
        identity_check=record.identity_check,
        masked=masked,
        submitted_at=record.submitted_at,
    )


# Vendor KYC Validation & Submission
def submit_kyc(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    operation_id: UUID | None = None,
    repository: KYCRepository | None = None,
    using: str = "default",
) -> KYCRecordView:
    """Transition a complete DRAFT KYC revision to SUBMITTED (owner-only)."""
    db_actor, _ = _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedKYCRepository(using=using)
    record = repo.get_revision(vendor_id, kyc_id)
    if record is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    _validate_transition(record.state, KYCState.SUBMITTED)

    if not record.legal_name_cipher or not record.constitution or not record.pan_cipher or not record.pan_match or not record.tax_path:
        raise VendorValidationError("All required KYC fields must be populated before submission.", code="INCOMPLETE_KYC")
    if record.tax_path in (TaxPath.GSTIN, TaxPath.ENROLMENT) and not record.tax_id_cipher:
        raise VendorValidationError("Tax identifier is required for selected tax path.", code="INCOMPLETE_KYC")

    return repo.transition_state(
        record=record,
        new_state=KYCState.SUBMITTED,
        event=VendorEvent.SUBMITTED,
        actor_id=db_actor.pk,
        reason_code=None,
        submitted_at=timezone.now(),
        operation_id=operation_id or uuid4(),
    )


# Withdraw KYC
def withdraw_kyc(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    reason_code: str = "OWNER_WITHDREW",
    operation_id: UUID | None = None,
    repository: KYCRepository | None = None,
    using: str = "default",
) -> KYCRecordView:
    """Withdraw a DRAFT or SUBMITTED KYC revision (owner-only)."""
    db_actor, _ = _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    reason = _validate_reason_code(reason_code)
    repo = repository or LockedKYCRepository(using=using)
    record = repo.get_revision(vendor_id, kyc_id)
    if record is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    _validate_transition(record.state, KYCState.WITHDRAWN)
    return repo.transition_state(
        record=record,
        new_state=KYCState.WITHDRAWN,
        event=VendorEvent.WITHDRAWN,
        actor_id=db_actor.pk,
        reason_code=reason,
        operation_id=operation_id or uuid4(),
    )


# Resubmit KYC
def resubmit_kyc(
    *,
    actor,
    vendor_id: UUID,
    kms: KeyManagementProvider,
    blind_index: BlindIndexService,
    legal_name: str,
    constitution: str,
    pan: str,
    tax_path: str,
    tax_identifier: str | None = None,
    trade_name: str | None = None,
    operation_id: UUID | None = None,
    repository: KYCRepository | None = None,
    using: str = "default",
) -> KYCRecordView:
    """Create a fresh DRAFT revision after a previous revision was closed (never mutates old revision)."""
    return create_kyc_draft(
        actor=actor,
        vendor_id=vendor_id,
        kms=kms,
        blind_index=blind_index,
        legal_name=legal_name,
        trade_name=trade_name,
        constitution=constitution,
        pan=pan,
        tax_path=tax_path,
        tax_identifier=tax_identifier,
        operation_id=operation_id,
        repository=repository,
        using=using,
    )


# Get KYC Status
def get_kyc_status(*, actor, vendor_id: UUID, kyc_id: UUID | None = None, repository: KYCRepository | None = None, using: str = "default") -> KYCStatusDTO:
    """Return non-sensitive KYC status (active vendor member or authorized reviewer)."""
    db_actor = _require_eligible_user(actor, using=using)
    is_member = VendorMembership.objects.using(using).filter(user_id=db_actor.pk, vendor_id=vendor_id, revoked_at__isnull=True).exists()
    if not is_member and not has_permission(db_actor, PERM_REVIEW_KYC):
        raise VendorPermissionError("Not authorized to view KYC status.", code="ACCESS_DENIED")
    repo = repository or LockedKYCRepository(using=using)
    record = repo.get_revision(vendor_id, kyc_id) if kyc_id else repo.get_open_revision(vendor_id)
    if record is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    return KYCStatusDTO(
        kyc_id=record.id,
        vendor_id=record.vendor_id,
        revision=record.revision,
        state=record.state,
        identity_check=record.identity_check,
        submitted_at=record.submitted_at,
        valid_until=record.valid_until,
    )


# Get KYC History
def get_kyc_history(*, actor, vendor_id: UUID, kyc_id: UUID, using: str = "default") -> list[VendorStatusHistory]:
    """Return immutable status history for ``kyc_id`` scoped strictly to ``vendor_id``."""
    db_actor = _require_eligible_user(actor, using=using)
    is_member = VendorMembership.objects.using(using).filter(user_id=db_actor.pk, vendor_id=vendor_id, revoked_at__isnull=True).exists()
    if not is_member and not has_permission(db_actor, PERM_REVIEW_KYC):
        raise VendorPermissionError("Not authorized to view KYC history.", code="ACCESS_DENIED")
    return list(
        VendorStatusHistory.objects.using(using)
        .filter(vendor_id=vendor_id, kyc_id=kyc_id)
        .order_by("sequence")
    )


# ---------------------------------------------------------------------------
# Admin KYC Review Services (blocks self-approval; never auto-activates Vendor)
# ---------------------------------------------------------------------------


# Start KYC Review
def start_kyc_review(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    repository: KYCRepository | None = None,
    using: str = "default",
) -> KYCRecordView:
    db_actor = _require_admin_reviewer(actor=actor, vendor_id=vendor_id, allow_superuser=allow_superuser, using=using)
    repo = repository or LockedKYCRepository(using=using)
    record = repo.get_revision(vendor_id, kyc_id)
    if record is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    _validate_transition(record.state, KYCState.REVIEWING)
    return repo.transition_state(
        record=record,
        new_state=KYCState.REVIEWING,
        event=VendorEvent.REVIEW_STARTED,
        actor_id=db_actor.pk,
        reason_code=None,
        reviewer_id=db_actor.pk,
        operation_id=operation_id or uuid4(),
    )


# Approve KYC
def approve_kyc(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    valid_until: datetime | None = None,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    repository: KYCRepository | None = None,
    using: str = "default",
) -> KYCRecordView:
    """Approve a REVIEWING KYC revision. Does NOT automatically activate the Vendor."""
    db_actor = _require_admin_reviewer(actor=actor, vendor_id=vendor_id, allow_superuser=allow_superuser, using=using)
    repo = repository or LockedKYCRepository(using=using)
    record = repo.get_revision(vendor_id, kyc_id)
    if record is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    _validate_transition(record.state, KYCState.APPROVED)

    if record.identity_check != IdentityCheck.PASS:
        raise VendorValidationError("KYC identity check must pass before approval.", code="IDENTITY_CHECK_REQUIRED")
    for kind in REQUIRED_DOCUMENT_KINDS:
        if record.document_states.get(kind) != DocumentState.VERIFIED:
            raise VendorValidationError("All required documents must be verified before approval.", code="DOCUMENTS_NOT_VERIFIED")
    if record.bank_state != "VERIFIED":
        raise VendorValidationError("Bank account must be verified before approval.", code="BANK_NOT_VERIFIED")
    if valid_until is not None and record.submitted_at is not None and valid_until <= record.submitted_at:
        raise VendorValidationError("valid_until must be after submitted_at.", code="INVALID_VALIDITY_PERIOD")

    return repo.transition_state(
        record=record,
        new_state=KYCState.APPROVED,
        event=VendorEvent.APPROVED,
        actor_id=db_actor.pk,
        reason_code=None,
        reviewer_id=db_actor.pk,
        valid_until=valid_until,
        operation_id=operation_id or uuid4(),
    )


# Reject KYC
def reject_kyc(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    reason_code: str,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    repository: KYCRepository | None = None,
    using: str = "default",
) -> KYCRecordView:
    db_actor = _require_admin_reviewer(actor=actor, vendor_id=vendor_id, allow_superuser=allow_superuser, using=using)
    reason = _validate_reason_code(reason_code)
    repo = repository or LockedKYCRepository(using=using)
    record = repo.get_revision(vendor_id, kyc_id)
    if record is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    _validate_transition(record.state, KYCState.REJECTED)
    return repo.transition_state(
        record=record,
        new_state=KYCState.REJECTED,
        event=VendorEvent.REJECTED,
        actor_id=db_actor.pk,
        reason_code=reason,
        reviewer_id=db_actor.pk,
        operation_id=operation_id or uuid4(),
    )


# Request KYC Changes
def request_kyc_changes(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    reason_code: str,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    repository: KYCRepository | None = None,
    using: str = "default",
) -> KYCRecordView:
    db_actor = _require_admin_reviewer(actor=actor, vendor_id=vendor_id, allow_superuser=allow_superuser, using=using)
    reason = _validate_reason_code(reason_code)
    repo = repository or LockedKYCRepository(using=using)
    record = repo.get_revision(vendor_id, kyc_id)
    if record is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    _validate_transition(record.state, KYCState.CHANGES_REQUESTED)
    return repo.transition_state(
        record=record,
        new_state=KYCState.CHANGES_REQUESTED,
        event=VendorEvent.CHANGES_REQUESTED,
        actor_id=db_actor.pk,
        reason_code=reason,
        reviewer_id=db_actor.pk,
        operation_id=operation_id or uuid4(),
    )
