"""Warehouse management business logic (MV-1F.3).

SECURITY & SCHEMA NOTES:
- ``Warehouse`` inherits ``SensitiveSchemaOnly``. All writes flow through
  ``WarehouseRepository`` (default ``LockedWarehouseRepository`` raises
  ``WarehouseWritesDisabledError``) so ``SensitiveSchemaOnly`` is never bypassed.
- ``Warehouse.courier_location_ref`` holds at most ONE optional provider
  reference. Multi-provider Shiprocket + Delhivery support requires a future
  ``WarehouseCourierMapping(warehouse, provider_code, location_ref)`` table.
- ``Warehouse`` has no ``rejection_reason`` column today; rejection reasons are
  carried via controlled reason codes on ``VendorStatusHistory`` ``SITE_CHANGED``
  audit events (documented schema gap).
- Deactivating a default warehouse atomically clears its default flag(s) and
  does NOT invent an automatic fallback warehouse.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import importlib.resources
import re
import struct
from uuid import UUID, uuid4

from django.db import connections, transaction
from django.db.models import Q, QuerySet

from authorization.services import has_permission
from core.security import (
    AccessPurpose,
    EvidenceAuditRecorder,
    KeyManagementProvider,
    SensitiveAccessAuthorizer,
    SensitiveAccessDeniedError,
)
from vendors.models import Vendor, VendorMembership, VendorStatus
from vendors.rbac import VendorRBACAuthorizer, build_trusted_access_request
from vendors.services import _require_active_owner, _require_eligible_user, _validate_reason_code
from warehouses.models import Warehouse, WarehouseState
from warehouses.security import (
    ADDRESS_FIELDS,
    CONTACT_FIELDS,
    MODEL_WAREHOUSE,
    MaskedWarehouseAddress,
    MaskedWarehouseContact,
    PERM_REVEAL_ADDRESS,
    PERM_REVEAL_CONTACT,
    encrypt_address_line1,
    encrypt_address_line2,
    encrypt_contact_name,
    encrypt_contact_phone,
    encrypt_warehouse_sensitive_fields,
    mask_warehouse_address,
    mask_warehouse_contact,
    reveal_warehouse_address,
    reveal_warehouse_contact,
)

PERM_APPROVE_WAREHOUSE = "warehouses.approve"
DUPLICATE_WAREHOUSE_MESSAGE = "Duplicate warehouse name."

_COURIER_REF_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_.:-]{0,149}\Z")
_IN_POSTAL_RE = re.compile(r"\A[1-9][0-9]{5}\Z")
_GENERIC_POSTAL_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9 -]{1,15}\Z")
_WAREHOUSE_LOCK_PREFIX = b"mv-warehouse-ops:v1:"

ALLOWED_WAREHOUSE_TRANSITIONS: dict[str, frozenset[str]] = {
    WarehouseState.PENDING: frozenset({WarehouseState.ACTIVE, WarehouseState.REJECTED}),
    WarehouseState.ACTIVE: frozenset({WarehouseState.INACTIVE}),
    WarehouseState.INACTIVE: frozenset({WarehouseState.ACTIVE}),
    WarehouseState.REJECTED: frozenset(),
}


# Warehouse Service Error
class WarehouseServiceError(Exception):
    def __init__(self, message: str, *, code: str = "WAREHOUSE_SERVICE_ERROR") -> None:
        super().__init__(message)
        self.code = code


# Warehouse Permission Error
class WarehousePermissionError(WarehouseServiceError):
    pass


# Warehouse Conflict Error
class WarehouseConflictError(WarehouseServiceError):
    pass


# Warehouse Validation Error
class WarehouseValidationError(WarehouseServiceError):
    pass


# Warehouse Not Found Error
class WarehouseNotFoundError(WarehouseServiceError):
    pass


# Warehouse Writes Disabled Error
class WarehouseWritesDisabledError(WarehouseServiceError):
    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message or "Sensitive warehouse writes remain disabled pending SensitiveSchemaOnly unlock approval.",
            code="SENSITIVE_WRITES_DISABLED",
        )


# Get Iso3166 Alpha2 Codes
@lru_cache(maxsize=1)
def get_iso3166_alpha2_codes() -> frozenset[str]:
    """Load official 249 ISO 3166-1 alpha-2 codes from already-locked ``tzdata``."""
    raw = importlib.resources.files("tzdata.zoneinfo").joinpath("iso3166.tab").read_text(encoding="utf-8")
    codes = frozenset(
        line.split("\t", 1)[0].strip()
        for line in raw.splitlines()
        if line and not line.startswith("#")
    )
    if len(codes) < 200:
        raise RuntimeError("ISO 3166-1 alpha-2 code dataset from tzdata appears incomplete.")
    return codes


# Compute Warehouse Lock Key
def compute_warehouse_lock_key(vendor_id: UUID) -> int:
    """Deterministic signed 64-bit PostgreSQL advisory lock key per vendor."""
    digest = hashlib.blake2b(_WAREHOUSE_LOCK_PREFIX + vendor_id.bytes, digest_size=8).digest()
    return struct.unpack(">q", digest)[0]


# Normalize Label
def normalize_label(label: object) -> str:
    if not isinstance(label, str):
        raise WarehouseValidationError("Warehouse label must be a string.", code="INVALID_LABEL")
    cleaned = label.strip()
    if not cleaned:
        raise WarehouseValidationError("Blank values are not allowed.", code="BLANK_LABEL")
    if len(cleaned) > 80:
        raise WarehouseValidationError("Warehouse label exceeds 80 characters.", code="LABEL_TOO_LONG")
    return cleaned


# Validate Country Code
def validate_country_code(country: object) -> str:
    if not isinstance(country, str):
        raise WarehouseValidationError("Country code must be a string.", code="INVALID_COUNTRY")
    if len(country) != 2 or not (country.isascii() and country.isalpha() and country.isupper()):
        raise WarehouseValidationError(
            "Use a two-letter uppercase ASCII country code.",
            code="INVALID_COUNTRY_FORMAT",
        )
    if country not in get_iso3166_alpha2_codes():
        raise WarehouseValidationError(
            "Country code is not a valid ISO 3166-1 alpha-2 code.",
            code="UNKNOWN_COUNTRY_CODE",
        )
    return country


# Validate Postal Code
def validate_postal_code(postal_code: object, country: str) -> str:
    if not isinstance(postal_code, str):
        raise WarehouseValidationError("Postal code must be a string.", code="INVALID_POSTAL_CODE")
    cleaned = postal_code.strip()
    if not cleaned or len(cleaned) > 16:
        raise WarehouseValidationError("Postal code is invalid.", code="INVALID_POSTAL_CODE")
    if country == "IN":
        if not _IN_POSTAL_RE.match(cleaned):
            raise WarehouseValidationError("Indian postal code must be a valid 6-digit PIN code.", code="INVALID_POSTAL_CODE")
        return cleaned
    if not _GENERIC_POSTAL_RE.match(cleaned):
        raise WarehouseValidationError("Postal code format is invalid.", code="INVALID_POSTAL_CODE")
    return cleaned


# Normalize Courier Location Ref
def normalize_courier_location_ref(value: object | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise WarehouseValidationError("Courier location reference must be a string.", code="INVALID_COURIER_REF")
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _COURIER_REF_RE.match(cleaned):
        raise WarehouseValidationError(
            "Courier location reference must be an opaque identifier (no URLs or paths).",
            code="INVALID_COURIER_REF",
        )
    return cleaned


# Require Nonblank
def _require_nonblank(value: object, label: str, max_len: int) -> str:
    if not isinstance(value, str):
        raise WarehouseValidationError(f"{label} must be a string.", code="INVALID_FIELD")
    cleaned = value.strip()
    if not cleaned:
        raise WarehouseValidationError(f"{label} must not be blank.", code="BLANK_FIELD")
    if len(cleaned) > max_len:
        raise WarehouseValidationError(f"{label} exceeds maximum length.", code="FIELD_TOO_LONG")
    return cleaned


# Warehouse Record Endpoint
@dataclass(frozen=True, slots=True)
class WarehouseRecordView:
    id: UUID
    vendor_id: UUID
    label: str
    contact_name_cipher: bytes
    contact_phone_cipher: bytes
    address_line1_cipher: bytes
    address_line2_cipher: bytes | None
    city: str
    region: str
    postal_code: str
    country: str
    courier_location_ref: str | None
    pickup: bool
    returns: bool
    default_pickup: bool
    default_return: bool
    state: str


# Masked Warehouse DTO
@dataclass(frozen=True, slots=True)
class MaskedWarehouseDTO:
    id: UUID
    vendor_id: UUID
    label: str
    city: str
    region: str
    postal_code: str
    country: str
    courier_location_ref: str | None
    pickup: bool
    returns: bool
    default_pickup: bool
    default_return: bool
    state: str
    contact: MaskedWarehouseContact | None = None
    address: MaskedWarehouseAddress | None = None


# Warehouse Repository
class WarehouseRepository(ABC):
    @abstractmethod
    def get_warehouse(self, vendor_id: UUID, warehouse_id: UUID) -> WarehouseRecordView | None: ...

    @abstractmethod
    def list_for_vendor(self, vendor_id: UUID) -> list[WarehouseRecordView]: ...

    @abstractmethod
    def has_active_label_conflict(self, *, vendor_id: UUID, label: str, exclude_id: UUID | None = None) -> bool: ...

    @abstractmethod
    def get_default_pickup(self, vendor_id: UUID) -> WarehouseRecordView | None: ...

    @abstractmethod
    def get_default_return(self, vendor_id: UUID) -> WarehouseRecordView | None: ...

    # Vendor Warehouse Creation & Validation
    @abstractmethod
    def create_warehouse(self, record: WarehouseRecordView, *, actor_id: object, operation_id: UUID) -> WarehouseRecordView: ...

    @abstractmethod
    def update_warehouse(self, record: WarehouseRecordView) -> WarehouseRecordView: ...

    @abstractmethod
    def transition_state(
        self,
        *,
        record: WarehouseRecordView,
        new_state: str,
        actor_id: object,
        reason_code: str | None,
        clear_defaults: bool = False,
        operation_id: UUID,
    ) -> WarehouseRecordView: ...

    @abstractmethod
    def assign_default_pickup(self, *, vendor_id: UUID, warehouse_id: UUID) -> WarehouseRecordView: ...

    @abstractmethod
    def assign_default_return(self, *, vendor_id: UUID, warehouse_id: UUID) -> WarehouseRecordView: ...


# Locked Warehouse Repository
class LockedWarehouseRepository(WarehouseRepository):
    """Default repository: read-only metadata allowed; writes remain locked."""

    def __init__(self, *, using: str = "default") -> None:
        self._using = using

    def _to_view(self, obj: Warehouse) -> WarehouseRecordView:
        return WarehouseRecordView(
            id=obj.pk,
            vendor_id=obj.vendor_id,
            label=obj.label,
            contact_name_cipher=bytes(obj.contact_name),
            contact_phone_cipher=bytes(obj.contact_phone),
            address_line1_cipher=bytes(obj.address_line1),
            address_line2_cipher=bytes(obj.address_line2) if obj.address_line2 is not None else None,
            city=obj.city,
            region=obj.region,
            postal_code=obj.postal_code,
            country=obj.country,
            courier_location_ref=obj.courier_location_ref,
            pickup=obj.pickup,
            returns=obj.returns,
            default_pickup=obj.default_pickup,
            default_return=obj.default_return,
            state=obj.state,
        )

    def get_warehouse(self, vendor_id: UUID, warehouse_id: UUID) -> WarehouseRecordView | None:
        row = Warehouse.objects.using(self._using).filter(pk=warehouse_id, vendor_id=vendor_id).first()
        return self._to_view(row) if row else None

    def list_for_vendor(self, vendor_id: UUID) -> list[WarehouseRecordView]:
        rows = Warehouse.objects.using(self._using).filter(vendor_id=vendor_id).order_by("created_at", "id")
        return [self._to_view(r) for r in rows]

    def has_active_label_conflict(self, *, vendor_id: UUID, label: str, exclude_id: UUID | None = None) -> bool:
        from django.db.models import F
        from django.db.models.functions import Lower, Trim

        qs = (
            Warehouse.objects.using(self._using)
            .annotate(_norm=Lower(Trim(F("label"))))
            .filter(vendor_id=vendor_id, state=WarehouseState.ACTIVE, _norm=label.strip().lower())
        )
        if exclude_id is not None:
            qs = qs.exclude(pk=exclude_id)
        return qs.exists()

    def get_default_pickup(self, vendor_id: UUID) -> WarehouseRecordView | None:
        row = Warehouse.objects.using(self._using).filter(vendor_id=vendor_id, default_pickup=True).first()
        return self._to_view(row) if row else None

    def get_default_return(self, vendor_id: UUID) -> WarehouseRecordView | None:
        row = Warehouse.objects.using(self._using).filter(vendor_id=vendor_id, default_return=True).first()
        return self._to_view(row) if row else None

    def create_warehouse(self, record, *, actor_id, operation_id):
        raise WarehouseWritesDisabledError()

    def update_warehouse(self, record):
        raise WarehouseWritesDisabledError()

    def transition_state(self, **kwargs):
        raise WarehouseWritesDisabledError()

    def assign_default_pickup(self, *, vendor_id, warehouse_id):
        raise WarehouseWritesDisabledError()

    def assign_default_return(self, *, vendor_id, warehouse_id):
        raise WarehouseWritesDisabledError()


# Acquire Lock
def _acquire_lock(vendor_id: UUID, *, using: str = "default") -> None:
    conn = connections[using]
    if conn.vendor == "postgresql" and conn.in_atomic_block:
        with conn.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [compute_warehouse_lock_key(vendor_id)])


# Require Admin Approver
def _require_admin_approver(*, actor, vendor_id: UUID, allow_superuser: bool = False, using: str = "default"):
    db_actor = _require_eligible_user(actor, using=using)
    if VendorMembership.objects.using(using).filter(user_id=db_actor.pk, vendor_id=vendor_id).exists():
        raise WarehousePermissionError(
            "Vendor members cannot approve or reject their own warehouses.",
            code="SELF_APPROVAL_DENIED",
        )
    if db_actor.is_superuser:
        if not allow_superuser:
            raise WarehousePermissionError("Superuser bypass is disabled for warehouse approval.", code="ADMIN_PERMISSION_DENIED")
        return db_actor
    if not has_permission(db_actor, PERM_APPROVE_WAREHOUSE):
        raise WarehousePermissionError("Actor lacks required warehouse approval permission.", code="ADMIN_PERMISSION_DENIED")
    return db_actor


# Require Member Or Admin
def _require_member_or_admin(*, actor, vendor_id: UUID, using: str = "default"):
    db_actor = _require_eligible_user(actor, using=using)
    is_member = VendorMembership.objects.using(using).filter(
        user_id=db_actor.pk, vendor_id=vendor_id, revoked_at__isnull=True
    ).exists()
    if not is_member and not has_permission(db_actor, PERM_APPROVE_WAREHOUSE):
        raise WarehousePermissionError("Not authorized to access this vendor's warehouses.", code="ACCESS_DENIED")
    return db_actor


# To DTO
def _to_dto(
    record: WarehouseRecordView,
    *,
    contact: MaskedWarehouseContact | None = None,
    address: MaskedWarehouseAddress | None = None,
) -> MaskedWarehouseDTO:
    return MaskedWarehouseDTO(
        id=record.id,
        vendor_id=record.vendor_id,
        label=record.label,
        city=record.city,
        region=record.region,
        postal_code=record.postal_code,
        country=record.country,
        courier_location_ref=record.courier_location_ref,
        pickup=record.pickup,
        returns=record.returns,
        default_pickup=record.default_pickup,
        default_return=record.default_return,
        state=record.state,
        contact=contact,
        address=address,
    )


def _check_active_label(repo: WarehouseRepository, vendor_id: UUID, label: str, *, exclude_id: UUID | None = None) -> None:
    if repo.has_active_label_conflict(vendor_id=vendor_id, label=label, exclude_id=exclude_id):
        raise WarehouseConflictError(DUPLICATE_WAREHOUSE_MESSAGE, code="DUPLICATE_WAREHOUSE_NAME")


# ---------------------------------------------------------------------------
# Public Warehouse Services
# ---------------------------------------------------------------------------


# Create Warehouse
def create_warehouse(
    *,
    actor,
    vendor_id: UUID,
    label: str,
    contact_name: str,
    contact_phone: str,
    address_line1: str,
    city: str,
    region: str,
    postal_code: str,
    country: str,
    kms: KeyManagementProvider,
    address_line2: str | None = None,
    courier_location_ref: str | None = None,
    pickup: bool = False,
    returns: bool = False,
    operation_id: UUID | None = None,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> WarehouseRecordView:
    """Create a new PENDING warehouse for an active vendor owner."""
    db_actor, _ = _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    vendor = Vendor.objects.using(using).filter(pk=vendor_id).only("id", "status").first()
    if vendor is None:
        raise WarehouseNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
    if vendor.status == VendorStatus.CLOSED:
        raise WarehouseConflictError("Cannot add warehouses to a closed vendor.", code="VENDOR_CLOSED")

    clean_label = normalize_label(label)
    clean_country = validate_country_code(country)
    clean_postal = validate_postal_code(postal_code, clean_country)
    clean_city = _require_nonblank(city, "City", 100)
    clean_region = _require_nonblank(region, "Region", 100)
    clean_courier = normalize_courier_location_ref(courier_location_ref)
    if not pickup and not returns:
        raise WarehouseValidationError("A warehouse needs at least one purpose.", code="MISSING_PURPOSE")

    warehouse_id = uuid4()
    enc = encrypt_warehouse_sensitive_fields(
        contact_name=contact_name,
        contact_phone=contact_phone,
        address_line1=address_line1,
        address_line2=address_line2,
        vendor_id=vendor_id,
        warehouse_id=warehouse_id,
        kms=kms,
    )
    record = WarehouseRecordView(
        id=warehouse_id,
        vendor_id=vendor_id,
        label=clean_label,
        contact_name_cipher=enc.contact_name,
        contact_phone_cipher=enc.contact_phone,
        address_line1_cipher=enc.address_line1,
        address_line2_cipher=enc.address_line2,
        city=clean_city,
        region=clean_region,
        postal_code=clean_postal,
        country=clean_country,
        courier_location_ref=clean_courier,
        pickup=bool(pickup),
        returns=bool(returns),
        default_pickup=False,
        default_return=False,
        state=WarehouseState.PENDING,
    )
    repo = repository or LockedWarehouseRepository(using=using)
    _acquire_lock(vendor_id, using=using)
    return repo.create_warehouse(record, actor_id=db_actor.pk, operation_id=operation_id or uuid4())


# Update Warehouse
def update_warehouse(
    *,
    actor,
    vendor_id: UUID,
    warehouse_id: UUID,
    kms: KeyManagementProvider,
    label: str | None = None,
    contact_name: str | None = None,
    contact_phone: str | None = None,
    address_line1: str | None = None,
    address_line2: str | None = None,
    city: str | None = None,
    region: str | None = None,
    postal_code: str | None = None,
    country: str | None = None,
    courier_location_ref: str | None = None,
    update_courier_ref: bool = False,
    pickup: bool | None = None,
    returns: bool | None = None,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> WarehouseRecordView:
    """Update a warehouse (verified/reviewed addresses are immutable; use replace_warehouse)."""
    _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedWarehouseRepository(using=using)
    _acquire_lock(vendor_id, using=using)

    existing = repo.get_warehouse(vendor_id, warehouse_id)
    if existing is None:
        raise WarehouseNotFoundError("Warehouse not found.", code="WAREHOUSE_NOT_FOUND")

    address_change = any(v is not None for v in (address_line1, address_line2, city, region, postal_code, country))
    if existing.state != WarehouseState.PENDING and address_change:
        raise WarehouseConflictError(
            "Replace verified sites rather than changing their address.",
            code="ADDRESS_IMMUTABLE",
        )

    new_label = normalize_label(label) if label is not None else existing.label
    if existing.state == WarehouseState.ACTIVE and label is not None:
        _check_active_label(repo, vendor_id, new_label, exclude_id=existing.id)

    new_country = validate_country_code(country) if country is not None else existing.country
    new_postal = validate_postal_code(postal_code if postal_code is not None else existing.postal_code, new_country)
    new_city = _require_nonblank(city, "City", 100) if city is not None else existing.city
    new_region = _require_nonblank(region, "Region", 100) if region is not None else existing.region
    new_pickup = existing.pickup if pickup is None else bool(pickup)
    new_returns = existing.returns if returns is None else bool(returns)
    if not new_pickup and not new_returns:
        raise WarehouseValidationError("A warehouse needs at least one purpose.", code="MISSING_PURPOSE")
    if existing.default_pickup and not new_pickup:
        raise WarehouseConflictError("Clear default pickup before disabling pickup.", code="DEFAULT_CONFLICT")
    if existing.default_return and not new_returns:
        raise WarehouseConflictError("Clear default return before disabling returns.", code="DEFAULT_CONFLICT")

    new_courier = normalize_courier_location_ref(courier_location_ref) if update_courier_ref else existing.courier_location_ref
    new_c_name = encrypt_contact_name(contact_name, vendor_id=vendor_id, warehouse_id=existing.id, kms=kms) if contact_name is not None else existing.contact_name_cipher
    new_c_phone = encrypt_contact_phone(contact_phone, vendor_id=vendor_id, warehouse_id=existing.id, kms=kms) if contact_phone is not None else existing.contact_phone_cipher
    new_a1 = encrypt_address_line1(address_line1, vendor_id=vendor_id, warehouse_id=existing.id, kms=kms) if address_line1 is not None else existing.address_line1_cipher
    new_a2 = encrypt_address_line2(address_line2, vendor_id=vendor_id, warehouse_id=existing.id, kms=kms) if address_line2 is not None else existing.address_line2_cipher

    updated = WarehouseRecordView(
        id=existing.id,
        vendor_id=existing.vendor_id,
        label=new_label,
        contact_name_cipher=new_c_name,
        contact_phone_cipher=new_c_phone,
        address_line1_cipher=new_a1,
        address_line2_cipher=new_a2,
        city=new_city,
        region=new_region,
        postal_code=new_postal,
        country=new_country,
        courier_location_ref=new_courier,
        pickup=new_pickup,
        returns=new_returns,
        default_pickup=existing.default_pickup,
        default_return=existing.default_return,
        state=existing.state,
    )
    return repo.update_warehouse(updated)


# Get Warehouse
def get_warehouse(
    *,
    actor,
    vendor_id: UUID,
    warehouse_id: UUID,
    kms: KeyManagementProvider | None = None,
    include_masked_details: bool = False,
    for_review: bool = False,
    authorizer: SensitiveAccessAuthorizer | None = None,
    audit_recorder: EvidenceAuditRecorder | None = None,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> MaskedWarehouseDTO:
    """Return safe warehouse metadata (optionally with masked contact & address)."""
    if for_review:
        _require_admin_approver(actor=actor, vendor_id=vendor_id, using=using)
    else:
        _require_member_or_admin(actor=actor, vendor_id=vendor_id, using=using)
    purpose = AccessPurpose.COMPLIANCE_AUDIT if for_review else AccessPurpose.VENDOR_SELF_VIEW
    repo = repository or LockedWarehouseRepository(using=using)
    record = repo.get_warehouse(vendor_id, warehouse_id)
    if record is None:
        raise WarehouseNotFoundError("Warehouse not found.", code="WAREHOUSE_NOT_FOUND")

    masked_contact = None
    masked_address = None
    if include_masked_details:
        if kms is None:
            raise WarehouseValidationError("KMS provider is required for masked contact/address reads.", code="KMS_REQUIRED")
        auth = authorizer or VendorRBACAuthorizer(using=using)
        c_req = build_trusted_access_request(
            user=actor, vendor_id=vendor_id, target_model=MODEL_WAREHOUSE, record_id=record.id,
            field_names=CONTACT_FIELDS, purpose=purpose,
            reason_code="WAREHOUSE_MASKED_VIEW", required_permission=PERM_REVEAL_CONTACT,
            allow_vendor_self_view=not for_review,
        )
        a_fields = {"address_line1", "address_line2"} if record.address_line2_cipher is not None else frozenset({"address_line1"})
        a_req = build_trusted_access_request(
            user=actor, vendor_id=vendor_id, target_model=MODEL_WAREHOUSE, record_id=record.id,
            field_names=a_fields, purpose=purpose,
            reason_code="WAREHOUSE_MASKED_VIEW", required_permission=PERM_REVEAL_ADDRESS,
            allow_vendor_self_view=not for_review,
        )
        try:
            plain_c = reveal_warehouse_contact(
                contact_name_cipher=record.contact_name_cipher,
                contact_phone_cipher=record.contact_phone_cipher,
                vendor_id=vendor_id, warehouse_id=record.id, request=c_req,
                kms=kms, authorizer=auth, audit_recorder=audit_recorder,
            )
            plain_a = reveal_warehouse_address(
                address_line1_cipher=record.address_line1_cipher,
                address_line2_cipher=record.address_line2_cipher,
                vendor_id=vendor_id, warehouse_id=record.id, request=a_req,
                kms=kms, authorizer=auth, audit_recorder=audit_recorder,
            )
        except SensitiveAccessDeniedError as exc:
            raise WarehousePermissionError(str(exc), code="ACCESS_DENIED") from exc
        masked_contact = mask_warehouse_contact(contact_name=plain_c.contact_name, contact_phone=plain_c.contact_phone)
        masked_address = mask_warehouse_address(address_line1=plain_a.address_line1, address_line2=plain_a.address_line2)

    return _to_dto(record, contact=masked_contact, address=masked_address)


# List Vendor Warehouses
def list_vendor_warehouses(
    *,
    actor,
    vendor_id: UUID,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> list[MaskedWarehouseDTO]:
    _require_member_or_admin(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedWarehouseRepository(using=using)
    return [_to_dto(r) for r in repo.list_for_vendor(vendor_id)]


# Admin Warehouse Activation Workflow
def activate_warehouse(
    *,
    actor,
    vendor_id: UUID,
    warehouse_id: UUID,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> WarehouseRecordView:
    """Admin-only transition PENDING/INACTIVE -> ACTIVE enforcing unique active label."""
    db_actor = _require_admin_approver(actor=actor, vendor_id=vendor_id, allow_superuser=allow_superuser, using=using)
    vendor = Vendor.objects.using(using).filter(pk=vendor_id).only("id", "status").first()
    if vendor is None or vendor.status == VendorStatus.CLOSED:
        raise WarehouseConflictError("Vendor is not eligible for warehouse activation.", code="VENDOR_INELIGIBLE")

    repo = repository or LockedWarehouseRepository(using=using)
    _acquire_lock(vendor_id, using=using)
    record = repo.get_warehouse(vendor_id, warehouse_id)
    if record is None:
        raise WarehouseNotFoundError("Warehouse not found.", code="WAREHOUSE_NOT_FOUND")
    if WarehouseState.ACTIVE not in ALLOWED_WAREHOUSE_TRANSITIONS.get(record.state, frozenset()):
        raise WarehouseConflictError("Invalid warehouse state transition.", code="INVALID_WAREHOUSE_TRANSITION")
    _check_active_label(repo, vendor_id, record.label, exclude_id=record.id)
    return repo.transition_state(
        record=record, new_state=WarehouseState.ACTIVE, actor_id=db_actor.pk,
        reason_code=None, operation_id=operation_id or uuid4(),
    )


# Deactivate Warehouse
def deactivate_warehouse(
    *,
    actor,
    vendor_id: UUID,
    warehouse_id: UUID,
    reason_code: str = "SITE_DEACTIVATED",
    operation_id: UUID | None = None,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> WarehouseRecordView:
    """Deactivate an ACTIVE warehouse and clear its default flags atomically."""
    db_actor = _require_eligible_user(actor, using=using)
    is_owner = VendorMembership.objects.using(using).filter(
        user_id=db_actor.pk, vendor_id=vendor_id, role="OWNER", revoked_at__isnull=True
    ).exists()
    if not is_owner and not has_permission(db_actor, PERM_APPROVE_WAREHOUSE):
        raise WarehousePermissionError("Not authorized to deactivate this warehouse.", code="ACCESS_DENIED")
    reason = _validate_reason_code(reason_code)
    repo = repository or LockedWarehouseRepository(using=using)
    _acquire_lock(vendor_id, using=using)
    record = repo.get_warehouse(vendor_id, warehouse_id)
    if record is None:
        raise WarehouseNotFoundError("Warehouse not found.", code="WAREHOUSE_NOT_FOUND")
    if record.state != WarehouseState.ACTIVE:
        raise WarehouseConflictError("Only ACTIVE warehouses can be deactivated.", code="INVALID_WAREHOUSE_TRANSITION")
    return repo.transition_state(
        record=record, new_state=WarehouseState.INACTIVE, actor_id=db_actor.pk,
        reason_code=reason, clear_defaults=True, operation_id=operation_id or uuid4(),
    )


# Reject Warehouse
def reject_warehouse(
    *,
    actor,
    vendor_id: UUID,
    warehouse_id: UUID,
    reason_code: str,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> WarehouseRecordView:
    """Admin-only rejection of a PENDING warehouse (reason recorded in history)."""
    db_actor = _require_admin_approver(actor=actor, vendor_id=vendor_id, allow_superuser=allow_superuser, using=using)
    reason = _validate_reason_code(reason_code)
    repo = repository or LockedWarehouseRepository(using=using)
    _acquire_lock(vendor_id, using=using)
    record = repo.get_warehouse(vendor_id, warehouse_id)
    if record is None:
        raise WarehouseNotFoundError("Warehouse not found.", code="WAREHOUSE_NOT_FOUND")
    if record.state != WarehouseState.PENDING:
        raise WarehouseConflictError("Only PENDING warehouses can be rejected.", code="INVALID_WAREHOUSE_TRANSITION")
    return repo.transition_state(
        record=record, new_state=WarehouseState.REJECTED, actor_id=db_actor.pk,
        reason_code=reason, operation_id=operation_id or uuid4(),
    )


# Replace Warehouse
def replace_warehouse(
    *,
    actor,
    vendor_id: UUID,
    old_warehouse_id: UUID,
    label: str,
    contact_name: str,
    contact_phone: str,
    address_line1: str,
    city: str,
    region: str,
    postal_code: str,
    country: str,
    kms: KeyManagementProvider,
    address_line2: str | None = None,
    courier_location_ref: str | None = None,
    pickup: bool = False,
    returns: bool = False,
    deactivate_old: bool = False,
    operation_id: UUID | None = None,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> WarehouseRecordView:
    """Create a replacement PENDING warehouse instead of mutating a verified address."""
    _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedWarehouseRepository(using=using)
    with transaction.atomic(using=using):
        _acquire_lock(vendor_id, using=using)
        old = repo.get_warehouse(vendor_id, old_warehouse_id)
        if old is None:
            raise WarehouseNotFoundError("Warehouse to replace was not found.", code="WAREHOUSE_NOT_FOUND")
        new_record = create_warehouse(
            actor=actor, vendor_id=vendor_id, label=label,
            contact_name=contact_name, contact_phone=contact_phone,
            address_line1=address_line1, address_line2=address_line2,
            city=city, region=region, postal_code=postal_code, country=country,
            kms=kms, courier_location_ref=courier_location_ref,
            pickup=pickup, returns=returns, operation_id=operation_id,
            repository=repo, using=using,
        )
        if deactivate_old and old.state == WarehouseState.ACTIVE:
            deactivate_warehouse(
                actor=actor, vendor_id=vendor_id, warehouse_id=old.id,
                reason_code="SITE_REPLACED", repository=repo, using=using,
            )
        return new_record


# Set Default Pickup Warehouse
def set_default_pickup_warehouse(
    *,
    actor,
    vendor_id: UUID,
    warehouse_id: UUID,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> WarehouseRecordView:
    _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedWarehouseRepository(using=using)
    _acquire_lock(vendor_id, using=using)
    record = repo.get_warehouse(vendor_id, warehouse_id)
    if record is None:
        raise WarehouseNotFoundError("Warehouse not found.", code="WAREHOUSE_NOT_FOUND")
    if record.state != WarehouseState.ACTIVE or not record.pickup:
        raise WarehouseConflictError("Default pickup requires an active pickup site.", code="INVALID_DEFAULT_SITE")
    return repo.assign_default_pickup(vendor_id=vendor_id, warehouse_id=warehouse_id)


# Set Default Return Warehouse
def set_default_return_warehouse(
    *,
    actor,
    vendor_id: UUID,
    warehouse_id: UUID,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> WarehouseRecordView:
    _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedWarehouseRepository(using=using)
    _acquire_lock(vendor_id, using=using)
    record = repo.get_warehouse(vendor_id, warehouse_id)
    if record is None:
        raise WarehouseNotFoundError("Warehouse not found.", code="WAREHOUSE_NOT_FOUND")
    if record.state != WarehouseState.ACTIVE or not record.returns:
        raise WarehouseConflictError("Default returns require an active return site.", code="INVALID_DEFAULT_SITE")
    return repo.assign_default_return(vendor_id=vendor_id, warehouse_id=warehouse_id)


# Get Default Pickup Warehouse
def get_default_pickup_warehouse(
    *,
    actor,
    vendor_id: UUID,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> MaskedWarehouseDTO | None:
    _require_member_or_admin(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedWarehouseRepository(using=using)
    record = repo.get_default_pickup(vendor_id)
    return _to_dto(record) if record else None


# Get Default Return Warehouse
def get_default_return_warehouse(
    *,
    actor,
    vendor_id: UUID,
    repository: WarehouseRepository | None = None,
    using: str = "default",
) -> MaskedWarehouseDTO | None:
    _require_member_or_admin(actor=actor, vendor_id=vendor_id, using=using)
    repo = repository or LockedWarehouseRepository(using=using)
    record = repo.get_default_return(vendor_id)
    return _to_dto(record) if record else None


WAREHOUSE_ORDERING = ("created_at", "updated_at", "label", "city", "region", "state")


# Warehouse Metadata
def warehouse_metadata(
    *, actor, vendor_id: UUID, state: str | None = None, pickup: bool | None = None,
    returns: bool | None = None, search: str = "", ordering: str = "created_at",
    using: str = "default",
) -> QuerySet:
    """Paginate in SQL without selecting or searching encrypted columns."""
    _require_member_or_admin(actor=actor, vendor_id=vendor_id, using=using)
    if ordering.removeprefix("-") not in WAREHOUSE_ORDERING:
        raise WarehouseValidationError("Unsupported ordering.", code="INVALID_ORDERING")
    filters = {"state": state, "pickup": pickup, "returns": returns}
    rows = Warehouse.objects.using(using).filter(
        vendor_id=vendor_id, **{key: value for key, value in filters.items() if value is not None}
    )
    if search:
        rows = rows.filter(Q(label__icontains=search) | Q(city__icontains=search) | Q(region__icontains=search))
    return rows.order_by(ordering, "id").values(
        "id", "label", "city", "region", "postal_code", "country", "state",
        "pickup", "returns", "default_pickup", "default_return",
    )
