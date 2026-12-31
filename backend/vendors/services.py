"""Vendor registration, membership, agreement, and profile services (MV-1F.1).

Rules enforced:
- No hardcoded commission percentages; commission_rate must be supplied by
  trusted server/admin configuration (never bound from untrusted vendor input).
- Business history events (REGISTERED, MEMBER_GRANTED, MEMBER_REVOKED,
  AGREEMENT_ACCEPTED) commit inside the **same atomic transaction** as the
  mutating operation and serialize via ``compute_vendor_audit_lock_key()``.
- No bypass of ``SensitiveSchemaOnly``, ``ProtectedQuerySet``, ``_InsertOnly``,
  or ``VendorStatusHistory.clean()`` (``receipt_ref`` remains disabled).
- No KYC, bank, document, warehouse, or API logic implemented here.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import re
import struct
from uuid import UUID, uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, connections, transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.text import slugify

from accounts.authentication import account_can_authenticate
from vendors.audit import compute_vendor_audit_lock_key
from vendors.models import (
    EventOrigin,
    MembershipRole,
    SellerAgreement,
    SellerAgreementAcceptance,
    Vendor,
    VendorEvent,
    VendorMembership,
    VendorStatus,
    VendorStatusHistory,
)

EDITABLE_PROFILE_FIELDS = frozenset({"store_name", "slug"})
MAX_STORE_NAME_LENGTH = 150
MAX_SLUG_LENGTH = 160
_SLUG_RE = re.compile(r"\A[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_REASON_CODE_RE = re.compile(r"\A[A-Z][A-Z0-9_]{0,63}\Z")
_MIN_COMMISSION = Decimal("0.00")
_MAX_COMMISSION = Decimal("100.00")
_CENT = Decimal("0.01")


# Vendor Service Error
class VendorServiceError(Exception):
    """Base domain error for vendor onboarding services."""

    def __init__(self, message: str, *, code: str = "VENDOR_SERVICE_ERROR") -> None:
        super().__init__(message)
        self.code = code


# Vendor Permission Error
class VendorPermissionError(VendorServiceError):
    """Raised when an actor is unauthenticated or unauthorized for the vendor operation."""


# Vendor Conflict Error
class VendorConflictError(VendorServiceError):
    """Raised on duplicate registration, slug collision, active affiliation, or duplicate acceptance."""


# Vendor Validation Error
class VendorValidationError(VendorServiceError):
    """Raised when input values fail vendor business validation."""


# Vendor Not Found Error
class VendorNotFoundError(VendorServiceError):
    """Raised when a target vendor, agreement, or membership does not exist."""


# Vendor Registration Result
@dataclass(frozen=True, slots=True)
class VendorRegistrationResult:
    """Result returned by ``register_vendor()``."""

    vendor: Vendor
    owner_membership: VendorMembership
    history_event: VendorStatusHistory
    was_duplicate: bool = False


# Vendor Profile DTO
@dataclass(frozen=True, slots=True)
class VendorProfileDTO:
    """Read-only vendor profile projection (excludes sensitive KYC/bank data)."""

    id: UUID
    store_name: str | None
    slug: str | None
    status: str
    commission_rate: Decimal | None
    created_at: object
    updated_at: object


# Profile From Vendor
def _profile_from_vendor(vendor: Vendor) -> VendorProfileDTO:
    return VendorProfileDTO(
        id=vendor.pk,
        store_name=vendor.store_name,
        slug=vendor.slug,
        status=vendor.status,
        commission_rate=vendor.commission_rate,
        created_at=vendor.created_at,
        updated_at=vendor.updated_at,
    )


# Compute Vendor User Lock Key
def compute_vendor_user_lock_key(user_pk: object) -> int:
    """Derive a deterministic signed 64-bit advisory lock key per user.

    Serializes concurrent registration/staff-add operations for a user without
    requiring ``UPDATE`` privilege on ``accounts_user``.
    """
    digest = hashlib.blake2b(b"mv-vendor-user-reg:v1:" + str(user_pk).encode("utf-8"), digest_size=8).digest()
    return struct.unpack(">q", digest)[0]


# Require Eligible User
def _require_eligible_user(user, *, using: str = "default", for_update: bool = False):
    if user is None or not getattr(user, "is_authenticated", False) or getattr(user, "pk", None) is None:
        raise VendorPermissionError("An authenticated user is required.", code="UNAUTHENTICATED")
    conn = connections[using]
    if for_update and conn.vendor == "postgresql":
        with conn.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [compute_vendor_user_lock_key(user.pk)])
    user_model = get_user_model()
    qs = user_model.objects.using(using).only("id", "is_active", "status", "is_superuser")
    try:
        db_user = qs.get(pk=user.pk)
    except (ObjectDoesNotExist, ValueError, TypeError) as exc:
        raise VendorPermissionError("Account is unavailable.", code="ACCOUNT_UNAVAILABLE") from exc
    if not account_can_authenticate(db_user):
        raise VendorPermissionError("Account is not eligible for vendor operations.", code="ACCOUNT_INELIGIBLE")
    return db_user


# Normalize Store Name
def _normalize_store_name(store_name: object) -> str:
    if not isinstance(store_name, str):
        raise VendorValidationError("Store name must be a string.", code="INVALID_STORE_NAME")
    cleaned = store_name.strip()
    if not cleaned:
        raise VendorValidationError("Store name must not be blank.", code="BLANK_STORE_NAME")
    if len(cleaned) > MAX_STORE_NAME_LENGTH:
        raise VendorValidationError("Store name exceeds maximum length.", code="STORE_NAME_TOO_LONG")
    return cleaned


# Normalize Store Slug
def _normalize_store_slug(slug: object | None, store_name: str) -> str:
    source = store_name if slug is None else slug
    if not isinstance(source, str):
        raise VendorValidationError("Store slug must be a string.", code="INVALID_SLUG")
    normalized = slugify(source.strip())
    if not normalized or not _SLUG_RE.match(normalized):
        raise VendorValidationError("Store slug must not be blank or invalid.", code="INVALID_SLUG")
    if len(normalized) > MAX_SLUG_LENGTH:
        raise VendorValidationError("Store slug exceeds maximum length.", code="SLUG_TOO_LONG")
    return normalized


# Validate Commission Rate
def _validate_commission_rate(value: object) -> Decimal:
    """Validate commission rate strictly without any hardcoded default."""
    if value is None or isinstance(value, bool) or isinstance(value, float):
        raise VendorValidationError(
            "Commission rate must be explicitly provided as a Decimal value.",
            code="INVALID_COMMISSION",
        )
    try:
        rate = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise VendorValidationError("Commission rate is not a valid decimal.", code="INVALID_COMMISSION") from exc
    if not rate.is_finite():
        raise VendorValidationError("Commission rate must be finite.", code="INVALID_COMMISSION")
    if rate != rate.quantize(_CENT):
        raise VendorValidationError(
            "Commission rate may have at most two decimal places.",
            code="INVALID_COMMISSION_PRECISION",
        )
    if rate < _MIN_COMMISSION or rate > _MAX_COMMISSION:
        raise VendorValidationError(
            "Commission rate must be between 0.00 and 100.00.",
            code="COMMISSION_OUT_OF_RANGE",
        )
    return rate.quantize(_CENT)


# Resolve Trusted Commission Rate
def resolve_trusted_commission_rate() -> Decimal:
    """Resolve commission rate strictly from trusted server configuration.

    Fails closed (``COMMISSION_POLICY_UNAVAILABLE``) when unset or invalid.
    Never hardcodes or fabricates a default commission percentage.
    """
    from django.conf import settings as django_settings

    raw = getattr(django_settings, "VENDOR_DEFAULT_COMMISSION_RATE", "")
    if raw is None or not str(raw).strip():
        raise VendorServiceError(
            "Vendor commission policy is not configured.",
            code="COMMISSION_POLICY_UNAVAILABLE",
        )
    try:
        return _validate_commission_rate(raw)
    except VendorValidationError as exc:
        raise VendorServiceError(
            "Vendor commission policy configuration is invalid.",
            code="COMMISSION_POLICY_UNAVAILABLE",
        ) from exc


def _validate_reason_code(reason_code: str) -> str:
    if not isinstance(reason_code, str) or not _REASON_CODE_RE.match(reason_code.strip()):
        raise VendorValidationError("Reason code must be a controlled uppercase code.", code="INVALID_REASON")
    return reason_code.strip()


# Acquire Vendor History Lock
def _acquire_vendor_history_lock(vendor_id: UUID, *, using: str = "default") -> None:
    conn = connections[using]
    if conn.vendor == "postgresql":
        lock_key = compute_vendor_audit_lock_key(vendor_id)
        with conn.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock_key])


# Append Business History
def _append_business_history(
    *,
    vendor_id: UUID,
    actor_id,
    event: str,
    origin: str = EventOrigin.HUMAN,
    before: str | None = None,
    after: str | None = None,
    subject_id: UUID | None = None,
    reason: str | None = None,
    operation_id: UUID | None = None,
    using: str = "default",
) -> VendorStatusHistory:
    """Append a business history event inside the caller's active transaction."""
    conn = connections[using]
    if not conn.in_atomic_block:
        raise RuntimeError("Business history writes must run inside transaction.atomic().")

    _acquire_vendor_history_lock(vendor_id, using=using)
    op_id = operation_id or uuid4()

    existing = (
        VendorStatusHistory.objects.using(using)
        .filter(vendor_id=vendor_id, operation_id=op_id, event=event)
        .first()
    )
    if existing is not None:
        return existing

    max_seq = (
        VendorStatusHistory.objects.using(using)
        .filter(vendor_id=vendor_id)
        .aggregate(max_seq=Max("sequence"))["max_seq"]
    )
    history = VendorStatusHistory(
        vendor_id=vendor_id,
        kyc_id=None,
        actor_id=actor_id,
        origin=origin,
        event=event,
        before=before,
        after=after,
        subject_id=subject_id,
        reason=reason,
        receipt_ref=None,
        operation_id=op_id,
        sequence=(max_seq or 0) + 1,
    )
    history.save(using=using)
    return history


# Require Active Owner
def _require_active_owner(*, actor, vendor_id: UUID, using: str = "default"):
    db_user = _require_eligible_user(actor, using=using)
    membership = (
        VendorMembership.objects.using(using)
        .filter(user_id=db_user.pk, vendor_id=vendor_id, revoked_at__isnull=True)
        .only("id", "vendor_id", "user_id", "role", "revoked_at")
        .first()
    )
    if membership is None or membership.role != MembershipRole.OWNER:
        raise VendorPermissionError(
            "Only the active vendor owner may perform this action.",
            code="OWNER_REQUIRED",
        )
    return db_user, membership


# ---------------------------------------------------------------------------
# 1. Vendor Registration
# ---------------------------------------------------------------------------


# Register Vendor
def register_vendor(
    *,
    user,
    store_name: str,
    commission_rate: Decimal,
    slug: str | None = None,
    operation_id: UUID | None = None,
    using: str = "default",
) -> VendorRegistrationResult:
    """Register a new PENDING vendor, assign OWNER membership, and log REGISTERED.

    ``commission_rate`` MUST be supplied from trusted business/admin config
    (never untrusted vendor input) and has no hardcoded default.
    """
    cleaned_name = _normalize_store_name(store_name)
    cleaned_slug = _normalize_store_slug(slug, cleaned_name)
    validated_rate = _validate_commission_rate(commission_rate)
    op_id = operation_id or uuid4()

    try:
        with transaction.atomic(using=using):
            # Lock the user row to serialize concurrent registrations by the same user.
            db_user = _require_eligible_user(user, using=using, for_update=True)

            active_membership = (
                VendorMembership.objects.using(using)
                .filter(user_id=db_user.pk, revoked_at__isnull=True)
                .first()
            )
            if active_membership is not None:
                if operation_id is not None:
                    prior_event = (
                        VendorStatusHistory.objects.using(using)
                        .filter(
                            vendor_id=active_membership.vendor_id,
                            actor_id=db_user.pk,
                            operation_id=op_id,
                            event=VendorEvent.REGISTERED,
                        )
                        .first()
                    )
                    if prior_event is not None:
                        vendor = Vendor.objects.using(using).get(pk=active_membership.vendor_id)
                        return VendorRegistrationResult(
                            vendor=vendor,
                            owner_membership=active_membership,
                            history_event=prior_event,
                            was_duplicate=True,
                        )
                raise VendorConflictError(
                    "User already has an active vendor affiliation.",
                    code="ACTIVE_AFFILIATION_EXISTS",
                )

            if Vendor.objects.using(using).filter(slug=cleaned_slug).exists():
                raise VendorConflictError("Store slug is already in use.", code="DUPLICATE_SLUG")

            vendor = Vendor(
                store_name=cleaned_name,
                slug=cleaned_slug,
                commission_rate=validated_rate,
                status=VendorStatus.PENDING,
            )
            vendor.save(using=using)

            owner_membership = VendorMembership(
                vendor=vendor,
                user=db_user,
                role=MembershipRole.OWNER,
            )
            owner_membership.save(using=using)

            history_event = _append_business_history(
                vendor_id=vendor.pk,
                actor_id=db_user.pk,
                event=VendorEvent.REGISTERED,
                origin=EventOrigin.HUMAN,
                after=VendorStatus.PENDING,
                operation_id=op_id,
                using=using,
            )

            return VendorRegistrationResult(
                vendor=vendor,
                owner_membership=owner_membership,
                history_event=history_event,
                was_duplicate=False,
            )
    except (VendorServiceError,):
        raise
    except IntegrityError as exc:
        msg = str(exc).lower()
        if "slug" in msg:
            raise VendorConflictError("Store slug is already in use.", code="DUPLICATE_SLUG") from exc
        if "vendor_one_affiliation" in msg or "vendor_one_current_owner" in msg:
            raise VendorConflictError(
                "User already has an active vendor affiliation.",
                code="ACTIVE_AFFILIATION_EXISTS",
            ) from exc
        raise VendorConflictError("Vendor registration conflicted with existing data.", code="REGISTRATION_CONFLICT") from exc
    except ValidationError as exc:
        raise VendorValidationError("Vendor registration data failed validation.", code="VALIDATION_ERROR") from exc


# ---------------------------------------------------------------------------
# 2. Vendor Membership Management
# ---------------------------------------------------------------------------


# Get Current Vendor Membership
def get_current_vendor_membership(
    *,
    user,
    vendor_id: UUID | None = None,
    using: str = "default",
) -> VendorMembership | None:
    """Return the user's active (non-revoked) membership, optionally scoped to ``vendor_id``."""
    db_user = _require_eligible_user(user, using=using)
    qs = VendorMembership.objects.using(using).filter(user_id=db_user.pk, revoked_at__isnull=True).only(
        "id", "vendor_id", "user_id", "role", "revoked_at"
    )
    if vendor_id is not None:
        qs = qs.filter(vendor_id=vendor_id)
    return qs.first()


# Get Vendor Members
def get_vendor_members(
    *,
    actor,
    vendor_id: UUID,
    include_revoked: bool = False,
    using: str = "default",
) -> list[VendorMembership]:
    """List memberships for ``vendor_id`` (restricted to active OWNER of that vendor)."""
    _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    qs = VendorMembership.objects.using(using).filter(vendor_id=vendor_id)
    if not include_revoked:
        qs = qs.filter(revoked_at__isnull=True)
    return list(qs.order_by("created_at", "id"))


# Add Vendor Staff
def add_vendor_staff(
    *,
    actor,
    vendor_id: UUID,
    staff_user,
    operation_id: UUID | None = None,
    using: str = "default",
) -> VendorMembership:
    """Add an eligible user as STAFF on ``vendor_id`` (owner-only; cannot grant OWNER)."""
    try:
        with transaction.atomic(using=using):
            db_actor, _ = _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
            vendor = Vendor.objects.using(using).filter(pk=vendor_id).only("id", "status").first()
            if vendor is None:
                raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
            if vendor.status == VendorStatus.CLOSED:
                raise VendorConflictError("Cannot add staff to a closed vendor.", code="VENDOR_CLOSED")

            target = _require_eligible_user(staff_user, using=using, for_update=True)
            if target.pk == db_actor.pk:
                raise VendorConflictError("Owner cannot be added as staff.", code="SELF_ADD_DENIED")

            if VendorMembership.objects.using(using).filter(user_id=target.pk, revoked_at__isnull=True).exists():
                raise VendorConflictError(
                    "Target user already has an active vendor affiliation.",
                    code="ACTIVE_AFFILIATION_EXISTS",
                )

            membership = VendorMembership(
                vendor_id=vendor_id,
                user=target,
                role=MembershipRole.STAFF,
            )
            membership.save(using=using)

            _append_business_history(
                vendor_id=vendor_id,
                actor_id=db_actor.pk,
                event=VendorEvent.MEMBER_GRANTED,
                origin=EventOrigin.HUMAN,
                after=MembershipRole.STAFF,
                subject_id=membership.pk,
                operation_id=operation_id,
                using=using,
            )
            return membership
    except VendorServiceError:
        raise
    except IntegrityError as exc:
        raise VendorConflictError(
            "Target user already has an active vendor affiliation.",
            code="ACTIVE_AFFILIATION_EXISTS",
        ) from exc
    except ValidationError as exc:
        raise VendorValidationError("Staff membership failed validation.", code="VALIDATION_ERROR") from exc


# Revoke Vendor Staff
def revoke_vendor_staff(
    *,
    actor,
    vendor_id: UUID,
    membership_id: UUID,
    reason_code: str = "OWNER_REVOKED_STAFF",
    operation_id: UUID | None = None,
    using: str = "default",
) -> VendorMembership:
    """Revoke an active STAFF membership on ``vendor_id`` (protects OWNER / last owner)."""
    reason = _validate_reason_code(reason_code)
    try:
        with transaction.atomic(using=using):
            db_actor, _ = _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
            membership = (
                VendorMembership.objects.using(using)
                .filter(pk=membership_id, vendor_id=vendor_id)
                .first()
            )
            if membership is None:
                raise VendorNotFoundError("Membership not found for this vendor.", code="MEMBERSHIP_NOT_FOUND")
            if membership.role == MembershipRole.OWNER:
                raise VendorPermissionError(
                    "Cannot revoke vendor owner membership.",
                    code="LAST_OWNER_PROTECTED",
                )
            if membership.revoked_at is not None:
                raise VendorConflictError("Membership is already revoked.", code="ALREADY_REVOKED")

            membership.revoked_at = timezone.now()
            membership.save(using=using)

            _append_business_history(
                vendor_id=vendor_id,
                actor_id=db_actor.pk,
                event=VendorEvent.MEMBER_REVOKED,
                origin=EventOrigin.HUMAN,
                before=MembershipRole.STAFF,
                after="REVOKED",
                subject_id=membership.pk,
                reason=reason,
                operation_id=operation_id,
                using=using,
            )
            return membership
    except VendorServiceError:
        raise
    except ValidationError as exc:
        raise VendorValidationError("Staff revocation failed validation.", code="VALIDATION_ERROR") from exc


# ---------------------------------------------------------------------------
# 3. Seller Agreement Management
# ---------------------------------------------------------------------------


# Effective Agreements
def _effective_agreements(*, as_of, using):
    reference = as_of or timezone.now()
    return (
        SellerAgreement.objects.using(using)
        .filter(effective_at__lte=reference)
        .order_by("-effective_at")
    )


# Get Current Seller Agreement
def get_current_seller_agreement(*, as_of=None, using: str = "default") -> SellerAgreement | None:
    """Return the latest effective agreement as of the specified time."""
    return _effective_agreements(as_of=as_of, using=using).first()


# Has Accepted Current Agreement
def has_accepted_current_agreement(*, vendor_id: UUID, as_of=None, using: str = "default") -> bool:
    """Return True if the vendor's active OWNER has accepted the current agreement."""
    current = _effective_agreements(as_of=as_of, using=using).only("id").first()
    if current is None:
        return False
    return SellerAgreementAcceptance.objects.using(using).filter(
        agreement_id=current.pk,
        membership__vendor_id=vendor_id,
        membership__role=MembershipRole.OWNER,
        membership__revoked_at__isnull=True,
    ).exists()


# Accept Seller Agreement
def accept_seller_agreement(
    *,
    actor,
    vendor_id: UUID,
    agreement_id: UUID | None = None,
    agreement_version: str | None = None,
    as_of=None,
    operation_id: UUID | None = None,
    using: str = "default",
) -> SellerAgreementAcceptance:
    """Record immutable acceptance of the current effective SellerAgreement (owner-only)."""
    reference = as_of or timezone.now()
    try:
        with transaction.atomic(using=using):
            db_actor, owner_membership = _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)

            current = get_current_seller_agreement(as_of=reference, using=using)
            if current is None:
                raise VendorNotFoundError("No effective seller agreement is available.", code="NO_ACTIVE_AGREEMENT")

            if agreement_id is not None:
                try:
                    ag_uuid = agreement_id if isinstance(agreement_id, UUID) else UUID(str(agreement_id).strip())
                except (ValueError, AttributeError) as exc:
                    raise VendorValidationError("Invalid agreement identifier.", code="INVALID_AGREEMENT_ID") from exc
                if current.pk != ag_uuid:
                    if not SellerAgreement.objects.using(using).filter(pk=ag_uuid).exists():
                        raise VendorNotFoundError("Seller agreement not found.", code="AGREEMENT_NOT_FOUND")
                    raise VendorValidationError(
                        "Only the currently effective seller agreement may be accepted.",
                        code="AGREEMENT_NOT_CURRENT",
                    )
            if agreement_version is not None and current.version != agreement_version.strip():
                if not SellerAgreement.objects.using(using).filter(version=agreement_version.strip()).exists():
                    raise VendorNotFoundError("Seller agreement version not found.", code="AGREEMENT_NOT_FOUND")
                raise VendorValidationError(
                    "Only the currently effective seller agreement may be accepted.",
                    code="AGREEMENT_NOT_CURRENT",
                )

            if SellerAgreementAcceptance.objects.using(using).filter(
                membership_id=owner_membership.pk, agreement_id=current.pk
            ).exists():
                raise VendorConflictError(
                    "This seller agreement has already been accepted.",
                    code="DUPLICATE_ACCEPTANCE",
                )

            acceptance = SellerAgreementAcceptance(agreement=current, membership=owner_membership)
            acceptance.save(using=using)

            _append_business_history(
                vendor_id=vendor_id,
                actor_id=db_actor.pk,
                event=VendorEvent.AGREEMENT_ACCEPTED,
                origin=EventOrigin.HUMAN,
                subject_id=owner_membership.pk,
                operation_id=operation_id,
                using=using,
            )
            return acceptance
    except VendorServiceError:
        raise
    except IntegrityError as exc:
        raise VendorConflictError(
            "This seller agreement has already been accepted.",
            code="DUPLICATE_ACCEPTANCE",
        ) from exc
    except ValidationError as exc:
        raise VendorValidationError("Agreement acceptance failed validation.", code="VALIDATION_ERROR") from exc


# ---------------------------------------------------------------------------
# 4. Vendor Profile
# ---------------------------------------------------------------------------


# Get Vendor Profile
def get_vendor_profile(*, actor, vendor_id: UUID, using: str = "default") -> VendorProfileDTO:
    """Return non-sensitive vendor profile for an active member of ``vendor_id``."""
    membership = get_current_vendor_membership(user=actor, vendor_id=vendor_id, using=using)
    if membership is None:
        raise VendorPermissionError(
            "No active membership exists for the target vendor.",
            code="CROSS_VENDOR_OR_REVOKED",
        )
    vendor = Vendor.objects.using(using).filter(pk=vendor_id).first()
    if vendor is None:
        raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
    return _profile_from_vendor(vendor)


# Update Vendor Profile
def update_vendor_profile(
    *,
    actor,
    vendor_id: UUID,
    updates: Mapping[str, object],
    using: str = "default",
) -> VendorProfileDTO:
    """Update only approved vendor profile fields (``store_name``, ``slug``).

    Explicitly rejects any attempt to modify ``commission_rate``, ownership,
    approval status, KYC, bank, or administrative fields.
    """
    if not isinstance(updates, Mapping) or not updates:
        raise VendorValidationError("At least one editable profile field is required.", code="EMPTY_UPDATE")

    disallowed = set(updates.keys()) - EDITABLE_PROFILE_FIELDS
    if disallowed:
        raise VendorPermissionError(
            "Requested fields cannot be modified through vendor profile update.",
            code="FORBIDDEN_PROFILE_FIELD",
        )

    try:
        with transaction.atomic(using=using):
            _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
            vendor = Vendor.objects.using(using).filter(pk=vendor_id).first()
            if vendor is None:
                raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
            if vendor.status == VendorStatus.CLOSED:
                raise VendorConflictError("Closed vendor profiles cannot be modified.", code="VENDOR_CLOSED")

            update_fields: list[str] = []
            if "store_name" in updates:
                vendor.store_name = _normalize_store_name(updates["store_name"])
                update_fields.append("store_name")
            if "slug" in updates:
                new_slug = _normalize_store_slug(updates["slug"], vendor.store_name or "")
                if Vendor.objects.using(using).filter(slug=new_slug).exclude(pk=vendor.pk).exists():
                    raise VendorConflictError("Store slug is already in use.", code="DUPLICATE_SLUG")
                vendor.slug = new_slug
                update_fields.append("slug")

            vendor.save(using=using, update_fields=update_fields)
            return _profile_from_vendor(vendor)
    except VendorServiceError:
        raise
    except IntegrityError as exc:
        raise VendorConflictError("Store slug is already in use.", code="DUPLICATE_SLUG") from exc
    except ValidationError as exc:
        raise VendorValidationError("Vendor profile update failed validation.", code="VALIDATION_ERROR") from exc
