"""Vendor sensitive-field security integration built on ``core.security``.

All encryption, blind-index matching, masking, authorization, and audit
primitives are delegated to ``core.security`` with zero cryptographic
duplication. These helpers operate on values/envelopes only and DO NOT remove
or bypass ``SensitiveSchemaOnly`` model write guards.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from uuid import UUID, uuid4

from core.security import (
    BlindIndexService,
    DefaultDenyAuthorizer,
    EncryptionContext,
    EncryptionError,
    EvidenceAuditEvent,
    EvidenceAuditRecorder,
    KeyManagementProvider,
    SensitiveAccessAuthorizer,
    SensitiveAccessDeniedError,
    SensitiveAccessRequest,
    authorize_and_audit,
    decrypt_text,
    encrypt_text,
    mask_account_number,
    mask_gstin,
    mask_identity,
    mask_ifsc,
    mask_pan,
    normalize_bank_account,
    normalize_pan,
)

VENDOR_APP = "vendors"
MODEL_VENDOR_KYC = "vendorkyc"
MODEL_VENDOR_BANK_ACCOUNT = "vendorbankaccount"

KYC_ENCRYPTED_FIELDS = frozenset({"legal_name", "pan_cipher", "tax_id_cipher"})
BANK_ENCRYPTED_FIELDS = frozenset({"holder_cipher", "number_cipher", "routing_cipher"})

PERM_REVEAL_KYC = "vendors.reveal_kyc"
PERM_REVEAL_BANK = "vendors.reveal_bank"
PERM_DISPOSE_EVIDENCE = "vendors.dispose_evidence"

_GSTIN_RE = re.compile(r"\A[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]\Z")
_ENROLMENT_RE = re.compile(r"\A[A-Z0-9]{6,32}\Z")
_TAX_PATHS = frozenset({"GSTIN", "ENROLMENT", "EXEMPT"})


# Protected Field Pair
@dataclass(frozen=True, slots=True)
class ProtectedFieldPair:
    """Ciphertext envelope paired with its keyed HMAC blind index."""

    cipher: bytes
    match_index: bytes


# Protected Bank Account Bundle
@dataclass(frozen=True, slots=True)
class ProtectedBankAccountBundle:
    """Encrypted bank account number + blind index + encrypted IFSC/routing code."""

    number_cipher: bytes
    number_match: bytes
    routing_cipher: bytes


# Masked Vendor KYC
@dataclass(frozen=True, slots=True)
class MaskedVendorKYC:
    """Safe masked representation of sensitive ``VendorKYC`` fields."""

    legal_name_masked: str
    pan_masked: str
    tax_path: str
    tax_id_masked: str | None


# Masked Vendor Bank Account
@dataclass(frozen=True, slots=True)
class MaskedVendorBankAccount:
    """Safe masked representation of sensitive ``VendorBankAccount`` fields."""

    holder_masked: str
    account_number_masked: str
    ifsc_masked: str


# Normalize ID
def _normalize_id(value: str | int | UUID) -> str:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if not isinstance(value, str) or not value.strip():
        raise SensitiveAccessDeniedError("A valid identifier is required.")
    cleaned = value.strip()
    try:
        return str(UUID(cleaned))
    except ValueError:
        return cleaned


# Require Nonblank Text
def _require_nonblank_text(value: str, *, label: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise EncryptionError(f"{label} must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise EncryptionError(f"{label} must not be blank.")
    if len(cleaned) > max_length:
        raise EncryptionError(f"{label} exceeds maximum allowed length.")
    return cleaned


# Normalize Legal Name
def normalize_legal_name(value: str) -> str:
    """Normalize a vendor legal business name without leaking it in errors."""
    return _require_nonblank_text(value, label="Legal name", max_length=200)


# Normalize Holder Name
def normalize_holder_name(value: str) -> str:
    """Normalize a bank account holder name without leaking it in errors."""
    return _require_nonblank_text(value, label="Account holder name", max_length=150)


# Normalize GSTIN
def normalize_gstin(value: str) -> str:
    """Normalize and validate a 15-character Indian GSTIN."""
    if not isinstance(value, str):
        raise EncryptionError("GSTIN must be a string.")
    cleaned = value.strip().upper()
    if not _GSTIN_RE.match(cleaned):
        raise EncryptionError("GSTIN format is invalid.")
    return cleaned


# Normalize Enrolment ID
def normalize_enrolment_id(value: str) -> str:
    """Normalize and validate a GST enrolment identifier."""
    if not isinstance(value, str):
        raise EncryptionError("Enrolment identifier must be a string.")
    cleaned = value.strip().upper()
    if not _ENROLMENT_RE.match(cleaned):
        raise EncryptionError("Enrolment identifier format is invalid.")
    return cleaned


# Build KYC Context
def build_kyc_context(
    *,
    vendor_id: str | UUID,
    kyc_id: str | UUID,
    field: str,
) -> EncryptionContext:
    """Build the canonical AAD context for a ``VendorKYC`` encrypted column."""
    if field not in KYC_ENCRYPTED_FIELDS:
        raise EncryptionError("Unsupported VendorKYC encrypted field.")
    return EncryptionContext(
        app=VENDOR_APP,
        model=MODEL_VENDOR_KYC,
        vendor_id=vendor_id,
        record_id=kyc_id,
        field=field,
    )


# Build Bank Context
def build_bank_context(
    *,
    vendor_id: str | UUID,
    bank_account_id: str | UUID,
    field: str,
) -> EncryptionContext:
    """Build the canonical AAD context for a ``VendorBankAccount`` encrypted column."""
    if field not in BANK_ENCRYPTED_FIELDS:
        raise EncryptionError("Unsupported VendorBankAccount encrypted field.")
    return EncryptionContext(
        app=VENDOR_APP,
        model=MODEL_VENDOR_BANK_ACCOUNT,
        vendor_id=vendor_id,
        record_id=bank_account_id,
        field=field,
    )


# ---------------------------------------------------------------------------
# Encryption & blind-index helpers (pure; no DB writes)
# ---------------------------------------------------------------------------


# Encrypt Legal Name
def encrypt_legal_name(
    legal_name: str,
    *,
    vendor_id: str | UUID,
    kyc_id: str | UUID,
    kms: KeyManagementProvider,
) -> bytes:
    """Encrypt ``VendorKYC.legal_name`` bound to its exact vendor and KYC revision."""
    normalized = normalize_legal_name(legal_name)
    ctx = build_kyc_context(vendor_id=vendor_id, kyc_id=kyc_id, field="legal_name")
    return encrypt_text(normalized, context=ctx, kms=kms)


# Encrypt PAN Bundle
def encrypt_pan_bundle(
    pan: str,
    *,
    vendor_id: str | UUID,
    kyc_id: str | UUID,
    kms: KeyManagementProvider,
    blind_index: BlindIndexService,
) -> ProtectedFieldPair:
    """Encrypt ``VendorKYC.pan_cipher`` and compute its keyed ``pan_match`` index."""
    normalized = normalize_pan(pan)
    ctx = build_kyc_context(vendor_id=vendor_id, kyc_id=kyc_id, field="pan_cipher")
    cipher = encrypt_text(normalized, context=ctx, kms=kms)
    match_idx = blind_index.compute_pan_index(normalized, vendor_id=_normalize_id(vendor_id))
    return ProtectedFieldPair(cipher=cipher, match_index=match_idx)


# Encrypt Tax Identifier
def encrypt_tax_identifier(
    tax_path: str,
    tax_identifier: str | None,
    *,
    vendor_id: str | UUID,
    kyc_id: str | UUID,
    kms: KeyManagementProvider,
) -> bytes | None:
    """Encrypt GSTIN or enrolment identifier according to ``VendorKYC.tax_path``."""
    if not isinstance(tax_path, str):
        raise EncryptionError("tax_path must be a string.")
    path = tax_path.strip().upper()
    if path not in _TAX_PATHS:
        raise EncryptionError("Unsupported tax_path value.")

    if path == "EXEMPT":
        if tax_identifier is not None and str(tax_identifier).strip():
            raise EncryptionError("EXEMPT tax path must not carry a tax identifier.")
        return None

    if tax_identifier is None:
        raise EncryptionError("Tax identifier is required for GSTIN or ENROLMENT tax path.")

    normalized = (
        normalize_gstin(tax_identifier)
        if path == "GSTIN"
        else normalize_enrolment_id(tax_identifier)
    )
    ctx = build_kyc_context(vendor_id=vendor_id, kyc_id=kyc_id, field="tax_id_cipher")
    return encrypt_text(normalized, context=ctx, kms=kms)


# Encrypt Bank Holder
def encrypt_bank_holder(
    holder_name: str,
    *,
    vendor_id: str | UUID,
    bank_account_id: str | UUID,
    kms: KeyManagementProvider,
) -> bytes:
    """Encrypt ``VendorBankAccount.holder_cipher``."""
    normalized = normalize_holder_name(holder_name)
    ctx = build_bank_context(
        vendor_id=vendor_id,
        bank_account_id=bank_account_id,
        field="holder_cipher",
    )
    return encrypt_text(normalized, context=ctx, kms=kms)


# Encrypt Ifsc
def encrypt_ifsc(
    routing_code: str,
    *,
    vendor_id: str | UUID,
    bank_account_id: str | UUID,
    kms: KeyManagementProvider,
) -> bytes:
    """Encrypt ``VendorBankAccount.routing_cipher`` (validated IFSC/routing code)."""
    if not isinstance(routing_code, str) or not routing_code.strip():
        raise EncryptionError("Routing code must be a non-empty string.")
    # Reuse core normalization via a dummy digit string for format validation only.
    normalized_routing, _ = normalize_bank_account(routing_code, "000000")
    ctx = build_bank_context(
        vendor_id=vendor_id,
        bank_account_id=bank_account_id,
        field="routing_cipher",
    )
    return encrypt_text(normalized_routing, context=ctx, kms=kms)


# Encrypt Bank Account Bundle
def encrypt_bank_account_bundle(
    routing_code: str,
    account_number: str,
    *,
    vendor_id: str | UUID,
    bank_account_id: str | UUID,
    kms: KeyManagementProvider,
    blind_index: BlindIndexService,
) -> ProtectedBankAccountBundle:
    """Encrypt bank account number + IFSC and compute keyed ``number_match`` index.

    Preserves leading zeros strictly as ASCII digit strings.
    """
    normalized_routing, normalized_account = normalize_bank_account(routing_code, account_number)
    num_ctx = build_bank_context(
        vendor_id=vendor_id,
        bank_account_id=bank_account_id,
        field="number_cipher",
    )
    rtg_ctx = build_bank_context(
        vendor_id=vendor_id,
        bank_account_id=bank_account_id,
        field="routing_cipher",
    )
    number_cipher = encrypt_text(normalized_account, context=num_ctx, kms=kms)
    routing_cipher = encrypt_text(normalized_routing, context=rtg_ctx, kms=kms)
    number_match = blind_index.compute_bank_index(
        normalized_routing,
        normalized_account,
        vendor_id=_normalize_id(vendor_id),
    )
    return ProtectedBankAccountBundle(
        number_cipher=number_cipher,
        number_match=number_match,
        routing_cipher=routing_cipher,
    )


# Compute PAN Match Candidates
def compute_pan_match_candidates(
    pan: str,
    *,
    blind_index: BlindIndexService,
    vendor_id: str | UUID | None = None,
) -> list[bytes]:
    """Return active + retired HMAC blind-index candidates for PAN duplicate matching."""
    vid = _normalize_id(vendor_id) if vendor_id is not None else None
    return blind_index.compute_pan_candidates(pan, vendor_id=vid)


# Compute Bank Match Candidates
def compute_bank_match_candidates(
    routing_code: str,
    account_number: str,
    *,
    blind_index: BlindIndexService,
    vendor_id: str | UUID | None = None,
) -> list[bytes]:
    """Return active + retired HMAC blind-index candidates for bank duplicate matching."""
    vid = _normalize_id(vendor_id) if vendor_id is not None else None
    return blind_index.compute_bank_candidates(routing_code, account_number, vendor_id=vid)


# ---------------------------------------------------------------------------
# Masking helpers
# ---------------------------------------------------------------------------


# Mask Enrolment ID
def mask_enrolment_id(value: str | None) -> str:
    """Mask an enrolment identifier keeping only the trailing 3 characters."""
    if value is None:
        return ""
    cleaned = str(value).strip().upper()
    if not cleaned:
        return ""
    if len(cleaned) <= 5:
        return "*" * max(len(cleaned), 4)
    return ("*" * (len(cleaned) - 3)) + cleaned[-3:]


# Mask Tax Identifier
def mask_tax_identifier(tax_path: str, value: str | None) -> str | None:
    """Mask GSTIN (hiding embedded PAN) or enrolment identifier; return ``None`` if exempt."""
    path = (tax_path or "").strip().upper()
    if path == "EXEMPT":
        return None
    if path == "GSTIN":
        return mask_gstin(value)
    if path == "ENROLMENT":
        return mask_enrolment_id(value)
    return "****" if value else None


# Mask KYC Fields
def mask_kyc_fields(
    *,
    legal_name: str | None,
    pan: str | None,
    tax_path: str,
    tax_identifier: str | None,
) -> MaskedVendorKYC:
    """Produce a safe masked view of ``VendorKYC`` fields."""
    return MaskedVendorKYC(
        legal_name_masked=mask_identity(legal_name),
        pan_masked=mask_pan(pan),
        tax_path=tax_path.strip().upper(),
        tax_id_masked=mask_tax_identifier(tax_path, tax_identifier),
    )


# Mask Bank Account Fields
def mask_bank_account_fields(
    *,
    holder_name: str | None,
    account_number: str | None,
    routing_code: str | None,
) -> MaskedVendorBankAccount:
    """Produce a safe masked view of ``VendorBankAccount`` fields."""
    return MaskedVendorBankAccount(
        holder_masked=mask_identity(holder_name),
        account_number_masked=mask_account_number(account_number),
        ifsc_masked=mask_ifsc(routing_code),
    )


# ---------------------------------------------------------------------------
# Controlled decryption & audit integration (fail closed)
# ---------------------------------------------------------------------------


# Assert Request Binding
def _assert_request_binding(
    *,
    request: SensitiveAccessRequest,
    expected_model: str,
    expected_vendor_id: str | UUID,
    expected_record_id: str | UUID,
    expected_permission: str,
    expected_fields: frozenset[str],
) -> None:
    if request.target_model != expected_model:
        raise SensitiveAccessDeniedError("Access request model does not match target record.")
    if request.vendor_id != _normalize_id(expected_vendor_id):
        raise SensitiveAccessDeniedError("Cross-vendor sensitive data access is denied.")
    if request.record_id != _normalize_id(expected_record_id):
        raise SensitiveAccessDeniedError("Access request record does not match target record.")
    if request.required_permission != expected_permission:
        raise SensitiveAccessDeniedError("Access request permission does not match target resource.")
    if not expected_fields.issubset(request.field_names):
        raise SensitiveAccessDeniedError("Access request does not cover the requested fields.")


# Decrypt KYC Field
def decrypt_kyc_field(
    *,
    ciphertext: bytes,
    vendor_id: str | UUID,
    kyc_id: str | UUID,
    field: str,
    request: SensitiveAccessRequest,
    kms: KeyManagementProvider,
    authorizer: SensitiveAccessAuthorizer | None = None,
    audit_recorder: EvidenceAuditRecorder | None = None,
) -> str:
    """Authorize, audit (fail closed), and decrypt one ``VendorKYC`` field."""
    active_authorizer = authorizer or DefaultDenyAuthorizer()
    _assert_request_binding(
        request=request,
        expected_model=MODEL_VENDOR_KYC,
        expected_vendor_id=vendor_id,
        expected_record_id=kyc_id,
        expected_permission=PERM_REVEAL_KYC,
        expected_fields=frozenset({field}),
    )
    ctx = build_kyc_context(vendor_id=vendor_id, kyc_id=kyc_id, field=field)
    authorize_and_audit(
        request=request,
        authorizer=active_authorizer,
        audit_recorder=audit_recorder,
        audit_event_type="EVIDENCE_ACCESSED",
    )
    return decrypt_text(ciphertext, context=ctx, kms=kms)


# Decrypt Bank Field
def decrypt_bank_field(
    *,
    ciphertext: bytes,
    vendor_id: str | UUID,
    bank_account_id: str | UUID,
    field: str,
    request: SensitiveAccessRequest,
    kms: KeyManagementProvider,
    authorizer: SensitiveAccessAuthorizer | None = None,
    audit_recorder: EvidenceAuditRecorder | None = None,
) -> str:
    """Authorize, audit (fail closed), and decrypt one ``VendorBankAccount`` field."""
    active_authorizer = authorizer or DefaultDenyAuthorizer()
    _assert_request_binding(
        request=request,
        expected_model=MODEL_VENDOR_BANK_ACCOUNT,
        expected_vendor_id=vendor_id,
        expected_record_id=bank_account_id,
        expected_permission=PERM_REVEAL_BANK,
        expected_fields=frozenset({field}),
    )
    ctx = build_bank_context(vendor_id=vendor_id, bank_account_id=bank_account_id, field=field)
    authorize_and_audit(
        request=request,
        authorizer=active_authorizer,
        audit_recorder=audit_recorder,
        audit_event_type="EVIDENCE_ACCESSED",
    )
    return decrypt_text(ciphertext, context=ctx, kms=kms)


# Get Masked KYC Summary
def get_masked_kyc_summary(
    *,
    legal_name_cipher: bytes,
    pan_cipher: bytes,
    tax_path: str,
    tax_id_cipher: bytes | None,
    vendor_id: str | UUID,
    kyc_id: str | UUID,
    request: SensitiveAccessRequest,
    kms: KeyManagementProvider,
    authorizer: SensitiveAccessAuthorizer | None = None,
    audit_recorder: EvidenceAuditRecorder | None = None,
) -> MaskedVendorKYC:
    """Authorize, audit once, decrypt internally, and return masked KYC data only."""
    active_authorizer = authorizer or DefaultDenyAuthorizer()
    fields = {"legal_name", "pan_cipher"}
    if tax_id_cipher is not None:
        fields.add("tax_id_cipher")
    _assert_request_binding(
        request=request,
        expected_model=MODEL_VENDOR_KYC,
        expected_vendor_id=vendor_id,
        expected_record_id=kyc_id,
        expected_permission=PERM_REVEAL_KYC,
        expected_fields=frozenset(fields),
    )
    authorize_and_audit(
        request=request,
        authorizer=active_authorizer,
        audit_recorder=audit_recorder,
        audit_event_type="EVIDENCE_ACCESSED",
    )
    legal_name = decrypt_text(
        legal_name_cipher,
        context=build_kyc_context(vendor_id=vendor_id, kyc_id=kyc_id, field="legal_name"),
        kms=kms,
    )
    pan = decrypt_text(
        pan_cipher,
        context=build_kyc_context(vendor_id=vendor_id, kyc_id=kyc_id, field="pan_cipher"),
        kms=kms,
    )
    tax_id = (
        decrypt_text(
            tax_id_cipher,
            context=build_kyc_context(vendor_id=vendor_id, kyc_id=kyc_id, field="tax_id_cipher"),
            kms=kms,
        )
        if tax_id_cipher is not None
        else None
    )
    return mask_kyc_fields(
        legal_name=legal_name,
        pan=pan,
        tax_path=tax_path,
        tax_identifier=tax_id,
    )


# Get Masked Bank Summary
def get_masked_bank_summary(
    *,
    holder_cipher: bytes,
    number_cipher: bytes,
    routing_cipher: bytes,
    vendor_id: str | UUID,
    bank_account_id: str | UUID,
    request: SensitiveAccessRequest,
    kms: KeyManagementProvider,
    authorizer: SensitiveAccessAuthorizer | None = None,
    audit_recorder: EvidenceAuditRecorder | None = None,
) -> MaskedVendorBankAccount:
    """Authorize, audit once, decrypt internally, and return masked bank data only."""
    active_authorizer = authorizer or DefaultDenyAuthorizer()
    _assert_request_binding(
        request=request,
        expected_model=MODEL_VENDOR_BANK_ACCOUNT,
        expected_vendor_id=vendor_id,
        expected_record_id=bank_account_id,
        expected_permission=PERM_REVEAL_BANK,
        expected_fields=BANK_ENCRYPTED_FIELDS,
    )
    authorize_and_audit(
        request=request,
        authorizer=active_authorizer,
        audit_recorder=audit_recorder,
        audit_event_type="EVIDENCE_ACCESSED",
    )
    holder = decrypt_text(
        holder_cipher,
        context=build_bank_context(vendor_id=vendor_id, bank_account_id=bank_account_id, field="holder_cipher"),
        kms=kms,
    )
    number = decrypt_text(
        number_cipher,
        context=build_bank_context(vendor_id=vendor_id, bank_account_id=bank_account_id, field="number_cipher"),
        kms=kms,
    )
    routing = decrypt_text(
        routing_cipher,
        context=build_bank_context(vendor_id=vendor_id, bank_account_id=bank_account_id, field="routing_cipher"),
        kms=kms,
    )
    return mask_bank_account_fields(
        holder_name=holder,
        account_number=number,
        routing_code=routing,
    )


# Build Evidence Accessed Event
def build_evidence_accessed_event(
    *,
    vendor_id: str | UUID,
    kyc_id: str | UUID,
    document_id: str | UUID,
    actor_id: str | UUID,
    reason_code: str,
    operation_id: UUID | None = None,
    field_names: frozenset[str] = frozenset({"object_ref"}),
    receipt_ref: str | None = None,
) -> EvidenceAuditEvent:
    """Build a metadata-only ``EVIDENCE_ACCESSED`` event aligned with ``VendorStatusHistory``."""
    return EvidenceAuditEvent(
        event="EVIDENCE_ACCESSED",
        vendor_id=_normalize_id(vendor_id),
        kyc_id=_normalize_id(kyc_id),
        subject_id=_normalize_id(document_id),
        actor_id=_normalize_id(actor_id),
        origin="HUMAN",
        reason_code=reason_code,
        operation_id=operation_id or uuid4(),
        field_names=field_names,
        receipt_ref=receipt_ref,
    )


# Build Evidence Disposed Event
def build_evidence_disposed_event(
    *,
    vendor_id: str | UUID,
    kyc_id: str | UUID,
    document_id: str | UUID,
    actor_id: str | UUID | None,
    origin: str,
    reason_code: str,
    operation_id: UUID | None = None,
    receipt_ref: str | None = None,
) -> EvidenceAuditEvent:
    """Build a metadata-only ``EVIDENCE_DISPOSED`` event aligned with ``VendorStatusHistory``."""
    return EvidenceAuditEvent(
        event="EVIDENCE_DISPOSED",
        vendor_id=_normalize_id(vendor_id),
        kyc_id=_normalize_id(kyc_id),
        subject_id=_normalize_id(document_id),
        actor_id=_normalize_id(actor_id) if actor_id is not None else None,
        origin=origin,
        reason_code=reason_code,
        operation_id=operation_id or uuid4(),
        field_names=frozenset({"object_ref"}),
        receipt_ref=receipt_ref,
    )
