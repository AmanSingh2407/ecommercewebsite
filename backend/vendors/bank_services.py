"""Vendor bank account encryption, duplicate matching, and review services (MV-1F.2).

Guarantees:
- Preserves leading zeros in bank account numbers strictly as digit strings.
- Encrypts holder, account number, and IFSC via ``vendors.security`` and checks
  platform-wide blind-index duplicates without disclosing other vendors.
- Preserves ``SensitiveSchemaOnly`` via ``BankAccountRepository`` (default
  ``LockedBankAccountRepository`` raises ``SensitiveWritesDisabledError``).
- Never falsely marks a bank account as externally verified: ``approve_bank_account``
  fails closed while ``external_verification_enabled`` is ``False`` and keeps
  ``receipt_ref`` / ``evidence_ref`` restrictions active.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, replace
from datetime import datetime
from typing import NoReturn
from uuid import UUID, uuid4

from django.utils import timezone

from core.security import (
    AccessPurpose,
    BlindIndexService,
    EvidenceAuditRecorder,
    KeyManagementProvider,
    SensitiveAccessAuthorizer,
    SensitiveAccessDeniedError,
)
from vendors.kyc_services import SensitiveWritesDisabledError, _require_admin_reviewer
from vendors.models import OPEN_STATES, BankState, KYCState, VendorBankAccount
from vendors.rbac import VendorRBACAuthorizer, build_trusted_access_request
from vendors.security import (
    BANK_ENCRYPTED_FIELDS,
    MODEL_VENDOR_BANK_ACCOUNT,
    MaskedVendorBankAccount,
    PERM_REVEAL_BANK,
    compute_bank_match_candidates,
    encrypt_bank_account_bundle,
    encrypt_bank_holder,
    get_masked_bank_summary,
)
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorServiceError,
    VendorValidationError,
    _require_active_owner,
)

PERM_VERIFY_BANK = "vendors.verify_bank"


# Bank Account Record Endpoint
@dataclass(frozen=True, slots=True)
class BankAccountRecordView:
    id: UUID
    kyc_id: UUID
    vendor_id: UUID
    holder_cipher: bytes
    number_cipher: bytes
    number_match: bytes
    routing_cipher: bytes
    state: str = BankState.PENDING
    checked_at: datetime | None = None
    evidence_ref: str | None = None


# Masked Bank Account DTO
@dataclass(frozen=True, slots=True)
class MaskedBankAccountDTO:
    id: UUID
    kyc_id: UUID
    vendor_id: UUID
    state: str
    masked: MaskedVendorBankAccount
    checked_at: datetime | None


# Bank Account Repository
class BankAccountRepository(ABC):
    @abstractmethod
    def get_kyc_state(self, vendor_id: UUID, kyc_id: UUID) -> str | None: ...

    @abstractmethod
    def get_for_kyc(self, vendor_id: UUID, kyc_id: UUID) -> BankAccountRecordView | None: ...

    @abstractmethod
    def has_other_vendor_bank_match(self, *, vendor_id: UUID, candidates: list[bytes]) -> bool: ...

    @abstractmethod
    def create_account(self, record: BankAccountRecordView, *, duplicate_candidates: list[bytes] | None = None) -> BankAccountRecordView: ...

    @abstractmethod
    def update_account(self, record: BankAccountRecordView, *, duplicate_candidates: list[bytes] | None = None) -> BankAccountRecordView: ...

    @abstractmethod
    def set_decision(
        self,
        *,
        record: BankAccountRecordView,
        new_state: str,
        checked_at: datetime,
        evidence_ref: str,
        actor_id: object,
        operation_id: UUID,
    ) -> BankAccountRecordView: ...


# Locked Bank Account Repository
class LockedBankAccountRepository(BankAccountRepository):
    """Default repository: read-only allowed; writes remain locked."""

    def __init__(self, *, using: str = "default") -> None:
        self._using = using

    def _to_view(self, obj: VendorBankAccount, vendor_id: UUID) -> BankAccountRecordView:
        return BankAccountRecordView(
            id=obj.pk,
            kyc_id=obj.kyc_id,
            vendor_id=vendor_id,
            holder_cipher=bytes(obj.holder_cipher),
            number_cipher=bytes(obj.number_cipher),
            number_match=bytes(obj.number_match),
            routing_cipher=bytes(obj.routing_cipher),
            state=obj.state,
            checked_at=obj.checked_at,
            evidence_ref=obj.evidence_ref,
        )

    def get_kyc_state(self, vendor_id: UUID, kyc_id: UUID) -> str | None:
        from vendors.models import VendorKYC

        return (
            VendorKYC.objects.using(self._using)
            .filter(pk=kyc_id, vendor_id=vendor_id)
            .values_list("state", flat=True)
            .first()
        )

    def get_for_kyc(self, vendor_id: UUID, kyc_id: UUID) -> BankAccountRecordView | None:
        row = VendorBankAccount.objects.using(self._using).filter(kyc_id=kyc_id, kyc__vendor_id=vendor_id).first()
        return self._to_view(row, vendor_id) if row else None

    def has_other_vendor_bank_match(self, *, vendor_id: UUID, candidates: list[bytes]) -> bool:
        if not candidates:
            return False
        return (
            VendorBankAccount.objects.using(self._using)
            .filter(number_match__in=candidates)
            .exclude(kyc__vendor_id=vendor_id)
            .exists()
        )

    def create_account(self, record: BankAccountRecordView, *, duplicate_candidates: list[bytes] | None = None) -> BankAccountRecordView:
        raise SensitiveWritesDisabledError()

    def update_account(self, record: BankAccountRecordView, *, duplicate_candidates: list[bytes] | None = None) -> BankAccountRecordView:
        raise SensitiveWritesDisabledError()

    def set_decision(self, **kwargs) -> BankAccountRecordView:
        raise SensitiveWritesDisabledError()


# Add Bank Account
def add_bank_account(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    holder_name: str,
    routing_code: str,
    account_number: str,
    kms: KeyManagementProvider,
    blind_index: BlindIndexService,
    repository: BankAccountRepository | None = None,
    using: str = "default",
) -> BankAccountRecordView:
    """Encrypt and attach a PENDING beneficiary bank account to a DRAFT KYC revision."""
    _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedBankAccountRepository(using=using)
    kyc_state = repo.get_kyc_state(vendor_id, kyc_id)
    if kyc_state is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    if kyc_state != KYCState.DRAFT:
        raise VendorConflictError("Bank account can only be added to a DRAFT KYC revision.", code="KYC_FROZEN")
    if repo.get_for_kyc(vendor_id, kyc_id) is not None:
        raise VendorConflictError("Bank account already exists for this KYC revision.", code="BANK_ALREADY_EXISTS")

    candidates = compute_bank_match_candidates(routing_code, account_number, blind_index=blind_index)
    if repo.has_other_vendor_bank_match(vendor_id=vendor_id, candidates=candidates):
        raise VendorConflictError("Bank account conflict detected.", code="DUPLICATE_BANK_ACCOUNT")

    bank_id = uuid4()
    holder_c = encrypt_bank_holder(holder_name, vendor_id=vendor_id, bank_account_id=bank_id, kms=kms)
    bundle = encrypt_bank_account_bundle(
        routing_code, account_number, vendor_id=vendor_id, bank_account_id=bank_id,
        kms=kms, blind_index=blind_index,
    )
    record = BankAccountRecordView(
        id=bank_id,
        kyc_id=kyc_id,
        vendor_id=vendor_id,
        holder_cipher=holder_c,
        number_cipher=bundle.number_cipher,
        number_match=bundle.number_match,
        routing_cipher=bundle.routing_cipher,
        state=BankState.PENDING,
    )
    return repo.create_account(record, duplicate_candidates=candidates)


# Update Bank Account
def update_bank_account(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    holder_name: str | None = None,
    routing_code: str | None = None,
    account_number: str | None = None,
    kms: KeyManagementProvider,
    blind_index: BlindIndexService,
    repository: BankAccountRepository | None = None,
    using: str = "default",
) -> BankAccountRecordView:
    """Update a PENDING beneficiary bank account while KYC revision is DRAFT."""
    _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedBankAccountRepository(using=using)
    kyc_state = repo.get_kyc_state(vendor_id, kyc_id)
    if kyc_state != KYCState.DRAFT:
        raise VendorConflictError("Bank account is frozen after KYC submission.", code="KYC_FROZEN")
    existing = repo.get_for_kyc(vendor_id, kyc_id)
    if existing is None:
        raise VendorNotFoundError("Bank account not found.", code="BANK_NOT_FOUND")
    if existing.state != BankState.PENDING:
        raise VendorConflictError("Decided bank account cannot be modified.", code="BANK_FROZEN")

    if (routing_code is None) != (account_number is None) or (account_number is None and holder_name is None):
        raise VendorValidationError("Supply a holder or a complete bank identity.", code="INVALID_BANK_UPDATE")

    # Keep untouched ciphertext bound to the same account. No read/decrypt cycle.
    updated = existing
    candidates = []
    if holder_name is not None:
        holder = encrypt_bank_holder(holder_name, vendor_id=vendor_id, bank_account_id=existing.id, kms=kms)
        updated = replace(updated, holder_cipher=holder)
    if account_number is not None:
        candidates = compute_bank_match_candidates(routing_code, account_number, blind_index=blind_index)
        if repo.has_other_vendor_bank_match(vendor_id=vendor_id, candidates=candidates):
            raise VendorConflictError("Bank account conflict detected.", code="DUPLICATE_BANK_ACCOUNT")
        bundle = encrypt_bank_account_bundle(
            routing_code, account_number, vendor_id=vendor_id, bank_account_id=existing.id,
            kms=kms, blind_index=blind_index,
        )
        updated = replace(
            updated, number_cipher=bundle.number_cipher, number_match=bundle.number_match,
            routing_cipher=bundle.routing_cipher,
        )
    return repo.update_account(updated, duplicate_candidates=candidates)


# Get Masked Bank Account
def get_masked_bank_account(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    kms: KeyManagementProvider,
    authorizer: SensitiveAccessAuthorizer | None = None,
    audit_recorder: EvidenceAuditRecorder | None = None,
    repository: BankAccountRepository | None = None,
    using: str = "default",
) -> MaskedBankAccountDTO:
    """Return masked bank details after authorization and fail-closed audit logging."""
    repo = repository or LockedBankAccountRepository(using=using)
    record = repo.get_for_kyc(vendor_id, kyc_id)
    if record is None:
        raise VendorNotFoundError("Bank account not found.", code="BANK_NOT_FOUND")
    req = build_trusted_access_request(
        user=actor,
        vendor_id=vendor_id,
        target_model=MODEL_VENDOR_BANK_ACCOUNT,
        record_id=record.id,
        field_names=BANK_ENCRYPTED_FIELDS,
        purpose=AccessPurpose.VENDOR_SELF_VIEW,
        reason_code="BANK_MASKED_VIEW",
        required_permission=PERM_REVEAL_BANK,
        allow_vendor_self_view=True,
        kyc_id=kyc_id,
    )
    auth = authorizer or VendorRBACAuthorizer(using=using)
    try:
        masked = get_masked_bank_summary(
            holder_cipher=record.holder_cipher,
            number_cipher=record.number_cipher,
            routing_cipher=record.routing_cipher,
            vendor_id=vendor_id,
            bank_account_id=record.id,
            request=req,
            kms=kms,
            authorizer=auth,
            audit_recorder=audit_recorder,
        )
    except SensitiveAccessDeniedError as exc:
        raise VendorPermissionError(str(exc), code="ACCESS_DENIED") from exc
    return MaskedBankAccountDTO(
        id=record.id,
        kyc_id=record.kyc_id,
        vendor_id=record.vendor_id,
        state=record.state,
        masked=masked,
        checked_at=record.checked_at,
    )


# Submit Bank Account Verification
def submit_bank_account_verification(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    external_verification_enabled: bool = False,
    repository: BankAccountRepository | None = None,
    using: str = "default",
) -> NoReturn:
    """Validate eligibility and fail closed until an approved provider exists."""
    _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedBankAccountRepository(using=using)
    account = repo.get_for_kyc(vendor_id, kyc_id)
    if account is None:
        raise VendorNotFoundError("Bank account not found.", code="BANK_NOT_FOUND")
    if account.state != BankState.PENDING:
        raise VendorConflictError("Bank decision is final.", code="BANK_FROZEN")
    if repo.get_kyc_state(vendor_id, kyc_id) not in OPEN_STATES:
        raise VendorConflictError("KYC revision is closed.", code="KYC_FROZEN")
    if not external_verification_enabled:
        raise VendorServiceError(
            "External bank verification providers are disabled; cannot initiate live verification.",
            code="EXTERNAL_VERIFICATION_DISABLED",
        )
    raise VendorServiceError("No approved bank verification provider.", code="EXTERNAL_VERIFICATION_DISABLED")


# Approve Bank Account
def approve_bank_account(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    evidence_ref: str | None = None,
    external_verification_enabled: bool = False,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    repository: BankAccountRepository | None = None,
    using: str = "default",
) -> BankAccountRecordView:
    """Approve bank verification (fails closed without real provider receipt & admin perm)."""
    db_actor = _require_admin_reviewer(
        actor=actor, vendor_id=vendor_id, perm_code=PERM_VERIFY_BANK,
        allow_superuser=allow_superuser, using=using,
    )
    if not external_verification_enabled or not evidence_ref or not str(evidence_ref).strip():
        raise VendorServiceError(
            "Cannot mark bank account VERIFIED without an approved external verification receipt.",
            code="EXTERNAL_VERIFICATION_DISABLED",
        )
    repo = repository or LockedBankAccountRepository(using=using)
    existing = repo.get_for_kyc(vendor_id, kyc_id)
    if existing is None:
        raise VendorNotFoundError("Bank account not found.", code="BANK_NOT_FOUND")
    if existing.state != BankState.PENDING:
        raise VendorConflictError("Bank account decision is already finalized.", code="BANK_DECIDED")
    return repo.set_decision(
        record=existing,
        new_state=BankState.VERIFIED,
        checked_at=timezone.now(),
        evidence_ref=str(evidence_ref).strip(),
        actor_id=db_actor.pk,
        operation_id=operation_id or uuid4(),
    )


# Reject Bank Account
def reject_bank_account(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    evidence_ref: str,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    repository: BankAccountRepository | None = None,
    using: str = "default",
) -> BankAccountRecordView:
    """Reject a PENDING bank account with an opaque verification receipt reference."""
    db_actor = _require_admin_reviewer(
        actor=actor, vendor_id=vendor_id, perm_code=PERM_VERIFY_BANK,
        allow_superuser=allow_superuser, using=using,
    )
    if not evidence_ref or not str(evidence_ref).strip():
        raise VendorServiceError("An opaque verification evidence reference is required.", code="EVIDENCE_REF_REQUIRED")
    repo = repository or LockedBankAccountRepository(using=using)
    existing = repo.get_for_kyc(vendor_id, kyc_id)
    if existing is None:
        raise VendorNotFoundError("Bank account not found.", code="BANK_NOT_FOUND")
    if existing.state != BankState.PENDING:
        raise VendorConflictError("Bank account decision is already finalized.", code="BANK_DECIDED")
    return repo.set_decision(
        record=existing,
        new_state=BankState.FAILED,
        checked_at=timezone.now(),
        evidence_ref=str(evidence_ref).strip(),
        actor_id=db_actor.pk,
        operation_id=operation_id or uuid4(),
    )
