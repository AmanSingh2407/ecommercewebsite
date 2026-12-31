"""Warehouse sensitive-field security integration built on ``core.security``.

Delegates all cryptographic, masking, authorization, and audit primitives to
``core.security`` without duplicating crypto logic or bypassing
``SensitiveSchemaOnly`` guards on ``warehouses.models.Warehouse``.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from core.security import (
    DefaultDenyAuthorizer,
    EncryptionContext,
    EncryptionError,
    EvidenceAuditRecorder,
    KeyManagementProvider,
    SensitiveAccessAuthorizer,
    SensitiveAccessDeniedError,
    SensitiveAccessRequest,
    authorize_and_audit,
    decrypt_text,
    encrypt_text,
    mask_identity,
    mask_phone,
)

WAREHOUSE_APP = "warehouses"
MODEL_WAREHOUSE = "warehouse"

WAREHOUSE_ENCRYPTED_FIELDS = frozenset(
    {"contact_name", "contact_phone", "address_line1", "address_line2"}
)
CONTACT_FIELDS = frozenset({"contact_name", "contact_phone"})
ADDRESS_FIELDS = frozenset({"address_line1", "address_line2"})

PERM_REVEAL_CONTACT = "warehouses.reveal_contact"
PERM_REVEAL_ADDRESS = "warehouses.reveal_address"


# Encrypted Warehouse Fields
@dataclass(frozen=True, slots=True)
class EncryptedWarehouseFields:
    """Encrypted binary envelopes matching ``warehouses.models.Warehouse`` columns."""

    contact_name: bytes
    contact_phone: bytes
    address_line1: bytes
    address_line2: bytes | None


# Masked Warehouse Contact
@dataclass(frozen=True, slots=True)
class MaskedWarehouseContact:
    """Safe masked representation of warehouse contact information."""

    contact_name_masked: str
    contact_phone_masked: str


# Masked Warehouse Address
@dataclass(frozen=True, slots=True)
class MaskedWarehouseAddress:
    """Safe masked representation of warehouse street address lines."""

    address_line1_masked: str
    address_line2_masked: str | None


# Decrypted Warehouse Contact
@dataclass(frozen=True, slots=True)
class DecryptedWarehouseContact:
    """Authorized plaintext warehouse contact information (never log or cache)."""

    contact_name: str
    contact_phone: str

    def __repr__(self) -> str:
        return "DecryptedWarehouseContact(<redacted>)"


# Decrypted Warehouse Address
@dataclass(frozen=True, slots=True)
class DecryptedWarehouseAddress:
    """Authorized plaintext warehouse address lines (never log or cache)."""

    address_line1: str
    address_line2: str | None

    def __repr__(self) -> str:
        return "DecryptedWarehouseAddress(<redacted>)"


# Normalize ID
def _normalize_id(value: str | UUID) -> str:
    if isinstance(value, UUID):
        return str(value)
    if not isinstance(value, str) or not value.strip():
        raise SensitiveAccessDeniedError("A valid identifier is required.")
    cleaned = value.strip()
    try:
        return str(UUID(cleaned))
    except ValueError:
        return cleaned


# Require Nonblank
def _require_nonblank(value: str, *, label: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise EncryptionError(f"{label} must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise EncryptionError(f"{label} must not be blank.")
    if len(cleaned) > max_length:
        raise EncryptionError(f"{label} exceeds maximum allowed length.")
    return cleaned


# Build Warehouse Context
def build_warehouse_context(
    *,
    vendor_id: str | UUID,
    warehouse_id: str | UUID,
    field: str,
) -> EncryptionContext:
    """Build the canonical AAD context for a ``Warehouse`` encrypted column."""
    if field not in WAREHOUSE_ENCRYPTED_FIELDS:
        raise EncryptionError("Unsupported Warehouse encrypted field.")
    return EncryptionContext(
        app=WAREHOUSE_APP,
        model=MODEL_WAREHOUSE,
        vendor_id=vendor_id,
        record_id=warehouse_id,
        field=field,
    )


# ---------------------------------------------------------------------------
# Encryption helpers (pure; no DB writes)
# ---------------------------------------------------------------------------


# Encrypt Contact Name
def encrypt_contact_name(
    contact_name: str,
    *,
    vendor_id: str | UUID,
    warehouse_id: str | UUID,
    kms: KeyManagementProvider,
) -> bytes:
    """Encrypt ``Warehouse.contact_name``."""
    cleaned = _require_nonblank(contact_name, label="Contact name", max_length=150)
    ctx = build_warehouse_context(vendor_id=vendor_id, warehouse_id=warehouse_id, field="contact_name")
    return encrypt_text(cleaned, context=ctx, kms=kms)


# Normalize Contact Phone
def normalize_contact_phone(contact_phone: str) -> str:
    cleaned = _require_nonblank(contact_phone, label="Contact phone", max_length=32)
    digits = "".join(ch for ch in cleaned if ch.isdigit())
    if len(digits) < 6 or len(digits) > 15:
        raise EncryptionError("Contact phone format is invalid.")
    return cleaned


# Encrypt Contact Phone
def encrypt_contact_phone(
    contact_phone: str,
    *,
    vendor_id: str | UUID,
    warehouse_id: str | UUID,
    kms: KeyManagementProvider,
) -> bytes:
    """Encrypt ``Warehouse.contact_phone``."""
    cleaned = normalize_contact_phone(contact_phone)
    ctx = build_warehouse_context(vendor_id=vendor_id, warehouse_id=warehouse_id, field="contact_phone")
    return encrypt_text(cleaned, context=ctx, kms=kms)


# Encrypt Address Line1
def encrypt_address_line1(
    address_line1: str,
    *,
    vendor_id: str | UUID,
    warehouse_id: str | UUID,
    kms: KeyManagementProvider,
) -> bytes:
    """Encrypt ``Warehouse.address_line1``."""
    cleaned = _require_nonblank(address_line1, label="Address line 1", max_length=255)
    ctx = build_warehouse_context(vendor_id=vendor_id, warehouse_id=warehouse_id, field="address_line1")
    return encrypt_text(cleaned, context=ctx, kms=kms)


# Encrypt Address Line2
def encrypt_address_line2(
    address_line2: str | None,
    *,
    vendor_id: str | UUID,
    warehouse_id: str | UUID,
    kms: KeyManagementProvider,
) -> bytes | None:
    """Encrypt optional ``Warehouse.address_line2`` (blank/None yields ``None``)."""
    if address_line2 is None:
        return None
    if not isinstance(address_line2, str):
        raise EncryptionError("Address line 2 must be a string or None.")
    cleaned = address_line2.strip()
    if not cleaned:
        return None
    if len(cleaned) > 255:
        raise EncryptionError("Address line 2 exceeds maximum allowed length.")
    ctx = build_warehouse_context(vendor_id=vendor_id, warehouse_id=warehouse_id, field="address_line2")
    return encrypt_text(cleaned, context=ctx, kms=kms)


# Encrypt Warehouse Sensitive Fields
def encrypt_warehouse_sensitive_fields(
    *,
    contact_name: str,
    contact_phone: str,
    address_line1: str,
    address_line2: str | None = None,
    vendor_id: str | UUID,
    warehouse_id: str | UUID,
    kms: KeyManagementProvider,
) -> EncryptedWarehouseFields:
    """Encrypt all sensitive columns for a ``Warehouse`` record."""
    return EncryptedWarehouseFields(
        contact_name=encrypt_contact_name(
            contact_name, vendor_id=vendor_id, warehouse_id=warehouse_id, kms=kms
        ),
        contact_phone=encrypt_contact_phone(
            contact_phone, vendor_id=vendor_id, warehouse_id=warehouse_id, kms=kms
        ),
        address_line1=encrypt_address_line1(
            address_line1, vendor_id=vendor_id, warehouse_id=warehouse_id, kms=kms
        ),
        address_line2=encrypt_address_line2(
            address_line2, vendor_id=vendor_id, warehouse_id=warehouse_id, kms=kms
        ),
    )


# ---------------------------------------------------------------------------
# Masking helpers
# ---------------------------------------------------------------------------


# Mask Address Line
def mask_address_line(value: str | None) -> str:
    """Mask street address tokens so building/unit identifiers are not exposed."""
    if value is None:
        return ""
    cleaned = str(value).strip()
    if not cleaned:
        return ""
    return mask_identity(cleaned)


# Mask Warehouse Contact
def mask_warehouse_contact(
    *,
    contact_name: str | None,
    contact_phone: str | None,
) -> MaskedWarehouseContact:
    """Return masked warehouse contact name and phone number."""
    return MaskedWarehouseContact(
        contact_name_masked=mask_identity(contact_name),
        contact_phone_masked=mask_phone(contact_phone),
    )


# Mask Warehouse Address
def mask_warehouse_address(
    *,
    address_line1: str | None,
    address_line2: str | None = None,
) -> MaskedWarehouseAddress:
    """Return masked warehouse street address lines."""
    return MaskedWarehouseAddress(
        address_line1_masked=mask_address_line(address_line1),
        address_line2_masked=mask_address_line(address_line2) if address_line2 else None,
    )


# ---------------------------------------------------------------------------
# Authorized decryption interfaces (fail closed)
# ---------------------------------------------------------------------------


# Assert Request Binding
def _assert_request_binding(
    *,
    request: SensitiveAccessRequest,
    expected_vendor_id: str | UUID,
    expected_warehouse_id: str | UUID,
    expected_permission: str,
    expected_fields: frozenset[str],
) -> None:
    if request.target_model != MODEL_WAREHOUSE:
        raise SensitiveAccessDeniedError("Access request model does not match Warehouse.")
    if request.vendor_id != _normalize_id(expected_vendor_id):
        raise SensitiveAccessDeniedError("Cross-vendor warehouse data access is denied.")
    if request.record_id != _normalize_id(expected_warehouse_id):
        raise SensitiveAccessDeniedError("Access request record does not match target warehouse.")
    if request.required_permission != expected_permission:
        raise SensitiveAccessDeniedError("Access request permission does not match target resource.")
    if not expected_fields.issubset(request.field_names):
        raise SensitiveAccessDeniedError("Access request does not cover the requested fields.")


# Decrypt Warehouse Field
def decrypt_warehouse_field(
    *,
    ciphertext: bytes,
    vendor_id: str | UUID,
    warehouse_id: str | UUID,
    field: str,
    request: SensitiveAccessRequest,
    kms: KeyManagementProvider,
    authorizer: SensitiveAccessAuthorizer | None = None,
    audit_recorder: EvidenceAuditRecorder | None = None,
) -> str:
    """Authorize, audit (fail closed), and decrypt one ``Warehouse`` field."""
    if field not in WAREHOUSE_ENCRYPTED_FIELDS:
        raise EncryptionError("Unsupported Warehouse encrypted field.")
    expected_perm = PERM_REVEAL_CONTACT if field in CONTACT_FIELDS else PERM_REVEAL_ADDRESS
    active_authorizer = authorizer or DefaultDenyAuthorizer()
    _assert_request_binding(
        request=request,
        expected_vendor_id=vendor_id,
        expected_warehouse_id=warehouse_id,
        expected_permission=expected_perm,
        expected_fields=frozenset({field}),
    )
    ctx = build_warehouse_context(vendor_id=vendor_id, warehouse_id=warehouse_id, field=field)
    authorize_and_audit(
        request=request,
        authorizer=active_authorizer,
        audit_recorder=audit_recorder,
        audit_event_type="EVIDENCE_ACCESSED",
    )
    return decrypt_text(ciphertext, context=ctx, kms=kms)


# Reveal Warehouse Contact
def reveal_warehouse_contact(
    *,
    contact_name_cipher: bytes,
    contact_phone_cipher: bytes,
    vendor_id: str | UUID,
    warehouse_id: str | UUID,
    request: SensitiveAccessRequest,
    kms: KeyManagementProvider,
    authorizer: SensitiveAccessAuthorizer | None = None,
    audit_recorder: EvidenceAuditRecorder | None = None,
) -> DecryptedWarehouseContact:
    """Authorize, audit, and decrypt warehouse contact details."""
    active_authorizer = authorizer or DefaultDenyAuthorizer()
    _assert_request_binding(
        request=request,
        expected_vendor_id=vendor_id,
        expected_warehouse_id=warehouse_id,
        expected_permission=PERM_REVEAL_CONTACT,
        expected_fields=CONTACT_FIELDS,
    )
    authorize_and_audit(
        request=request,
        authorizer=active_authorizer,
        audit_recorder=audit_recorder,
        audit_event_type="EVIDENCE_ACCESSED",
    )
    return DecryptedWarehouseContact(
        contact_name=decrypt_text(
            contact_name_cipher,
            context=build_warehouse_context(vendor_id=vendor_id, warehouse_id=warehouse_id, field="contact_name"),
            kms=kms,
        ),
        contact_phone=decrypt_text(
            contact_phone_cipher,
            context=build_warehouse_context(vendor_id=vendor_id, warehouse_id=warehouse_id, field="contact_phone"),
            kms=kms,
        ),
    )


# Reveal Warehouse Address
def reveal_warehouse_address(
    *,
    address_line1_cipher: bytes,
    address_line2_cipher: bytes | None,
    vendor_id: str | UUID,
    warehouse_id: str | UUID,
    request: SensitiveAccessRequest,
    kms: KeyManagementProvider,
    authorizer: SensitiveAccessAuthorizer | None = None,
    audit_recorder: EvidenceAuditRecorder | None = None,
) -> DecryptedWarehouseAddress:
    """Authorize, audit, and decrypt warehouse street address lines."""
    active_authorizer = authorizer or DefaultDenyAuthorizer()
    needed = {"address_line1"}
    if address_line2_cipher is not None:
        needed.add("address_line2")
    _assert_request_binding(
        request=request,
        expected_vendor_id=vendor_id,
        expected_warehouse_id=warehouse_id,
        expected_permission=PERM_REVEAL_ADDRESS,
        expected_fields=frozenset(needed),
    )
    authorize_and_audit(
        request=request,
        authorizer=active_authorizer,
        audit_recorder=audit_recorder,
        audit_event_type="EVIDENCE_ACCESSED",
    )
    line1 = decrypt_text(
        address_line1_cipher,
        context=build_warehouse_context(vendor_id=vendor_id, warehouse_id=warehouse_id, field="address_line1"),
        kms=kms,
    )
    line2 = (
        decrypt_text(
            address_line2_cipher,
            context=build_warehouse_context(vendor_id=vendor_id, warehouse_id=warehouse_id, field="address_line2"),
            kms=kms,
        )
        if address_line2_cipher is not None
        else None
    )
    return DecryptedWarehouseAddress(address_line1=line1, address_line2=line2)


# Get Masked Warehouse Contact
def get_masked_warehouse_contact(
    *,
    contact_name_cipher: bytes,
    contact_phone_cipher: bytes,
    vendor_id: str | UUID,
    warehouse_id: str | UUID,
    request: SensitiveAccessRequest,
    kms: KeyManagementProvider,
    authorizer: SensitiveAccessAuthorizer | None = None,
    audit_recorder: EvidenceAuditRecorder | None = None,
) -> MaskedWarehouseContact:
    """Authorize, audit, decrypt internally, and return masked contact data only."""
    contact = reveal_warehouse_contact(
        contact_name_cipher=contact_name_cipher,
        contact_phone_cipher=contact_phone_cipher,
        vendor_id=vendor_id,
        warehouse_id=warehouse_id,
        request=request,
        kms=kms,
        authorizer=authorizer,
        audit_recorder=audit_recorder,
    )
    return mask_warehouse_contact(
        contact_name=contact.contact_name,
        contact_phone=contact.contact_phone,
    )
