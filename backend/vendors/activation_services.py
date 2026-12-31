"""Vendor activation, eligibility, lifecycle, and selling-gate services (MV-1F.5).

Design guarantees:
- Uses ONLY existing ``VendorStatus`` values (``PENDING``, ``ACTIVE``, ``HOLD``,
  ``SUSPENDED``, ``CLOSED``) and existing ``VendorEvent`` choices
  (``ACTIVATED``, ``HELD``, ``SUSPENDED``, ``REACTIVATED``, ``CLOSED``).
- Never modifies ``Vendor.clean()`` globally; controlled activation/reactivation
  transitions require explicit ``VENDOR_SENSITIVE_WRITES_ENABLED = True``
  (default ``False``) plus full eligibility re-evaluation under advisory lock.
- Blocks self-approval and defaults ``allow_superuser=False``.
- Never exposes sensitive KYC ciphers, PAN, GSTIN, bank numbers, or documents.
- Centralizes ``can_vendor_sell()`` for future Catalog/Inventory/Cart/Checkout/Orders
  reuse without modifying those modules yet.

Documented policy notes (not silently assumed):
- ``require_return_warehouse`` defaults to ``False`` (explicit parameter) because
  existing marketplace docs mandate an active pickup warehouse; return warehouse
  enforcement can be toggled to ``True`` once company policy confirms whether
  return-enabled sites are mandatory for every category/vendor.
- No ``ACTIVATION_REQUESTED`` or ``ACTIVATION_REJECTED`` value exists in
  ``VendorEvent`` yet, so ``request_vendor_activation()`` and
  ``reject_vendor_activation()`` return structured decisions without inventing
  unsupported database enum values.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connections, transaction
from django.utils import timezone

from accounts.authentication import account_can_authenticate
from authorization.services import has_permission
from vendors.audit import compute_vendor_audit_lock_key
from vendors.kyc_services import REQUIRED_DOCUMENT_KINDS, SensitiveWritesDisabledError
from vendors.models import (
    BankState,
    DocumentState,
    IdentityCheck,
    KYCState,
    MembershipRole,
    Vendor,
    VendorEvent,
    VendorMembership,
    VendorStatus,
)
from vendors.pg_repositories import _append_history_sql, require_sensitive_writes_enabled
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorValidationError,
    _require_active_owner,
    _require_eligible_user,
    _validate_reason_code,
    has_accepted_current_agreement,
)
from warehouses.models import WarehouseState

PERM_VIEW_VENDOR = "vendors.view"
PERM_ACTIVATE_VENDOR = "vendors.activate"
PERM_SUSPEND_VENDOR = "vendors.suspend"
PERM_CLOSE_VENDOR = "vendors.close"

# Safe, non-PII requirement codes.
REQ_VENDOR_NOT_CLOSED = "VENDOR_NOT_CLOSED"
REQ_VENDOR_NOT_SUSPENDED = "VENDOR_NOT_SUSPENDED"
REQ_ACTIVE_OWNER = "ACTIVE_OWNER_REQUIRED"
REQ_OWNER_ELIGIBLE = "OWNER_ACCOUNT_ELIGIBLE"
REQ_STORE_IDENTITY = "STORE_NAME_AND_SLUG_REQUIRED"
REQ_COMMISSION_CONFIGURED = "COMMISSION_RATE_REQUIRED"
REQ_SELLER_AGREEMENT = "CURRENT_AGREEMENT_REQUIRED"
REQ_KYC_APPROVED = "APPROVED_KYC_REQUIRED"
REQ_KYC_NOT_EXPIRED = "KYC_NOT_EXPIRED"
REQ_DOCUMENTS_VERIFIED = "REQUIRED_DOCUMENTS_VERIFIED"
REQ_BANK_VERIFIED = "VERIFIED_BANK_REQUIRED"
REQ_PICKUP_WAREHOUSE = "ACTIVE_PICKUP_WAREHOUSE_REQUIRED"
REQ_RETURN_WAREHOUSE = "ACTIVE_RETURN_WAREHOUSE_REQUIRED"

# Onboarding progress checks (core checklist shown to owners).
_PROGRESS_KEYS = (
    REQ_ACTIVE_OWNER,
    REQ_STORE_IDENTITY,
    REQ_COMMISSION_CONFIGURED,
    REQ_SELLER_AGREEMENT,
    REQ_KYC_APPROVED,
    REQ_DOCUMENTS_VERIFIED,
    REQ_BANK_VERIFIED,
    REQ_PICKUP_WAREHOUSE,
)


# Vendor Eligibility Result
@dataclass(frozen=True, slots=True)
class VendorEligibilityResult:
    """Structured eligibility check result with safe requirement codes only."""

    vendor_id: UUID
    status: str
    eligible: bool
    checks: dict[str, bool]
    missing_requirements: tuple[str, ...]
    return_warehouse_policy_enforced: bool


# Onboarding Progress DTO
@dataclass(frozen=True, slots=True)
class OnboardingProgressDTO:
    vendor_id: UUID
    status: str
    completed_steps: int
    total_steps: int
    percent_complete: int
    checks: dict[str, bool]
    missing_requirements: tuple[str, ...]


# Activation Request Result
@dataclass(frozen=True, slots=True)
class ActivationRequestResult:
    """Structured result of an owner activation request (no invented DB state)."""

    vendor_id: UUID
    status: str
    eligible: bool
    operation_id: UUID
    missing_requirements: tuple[str, ...]


# Activation Decision Result
@dataclass(frozen=True, slots=True)
class ActivationDecisionResult:
    vendor_id: UUID
    decision: str
    status: str
    reason_code: str | None
    operation_id: UUID


# Selling Eligibility Result
@dataclass(frozen=True, slots=True)
class SellingEligibilityResult:
    """Centralized selling gate distinguishing new sales from fulfillment/refunds."""

    vendor_id: UUID
    status: str
    can_sell: bool
    can_fulfill_existing_orders: bool
    can_process_returns_refunds: bool
    blocking_reasons: tuple[str, ...]


# Acquire Vendor Lock
def _acquire_vendor_lock(vendor_id: UUID, *, using: str) -> None:
    conn = connections[using]
    if conn.vendor == "postgresql" and conn.in_atomic_block:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", [compute_vendor_audit_lock_key(vendor_id)])


# Require Admin Perm
def _require_admin_perm(
    *,
    actor,
    vendor_id: UUID,
    perm_code: str,
    allow_self: bool = False,
    allow_superuser: bool = False,
    using: str = "default",
):
    db_actor = _require_eligible_user(actor, using=using)
    if not allow_self and VendorMembership.objects.using(using).filter(user_id=db_actor.pk, vendor_id=vendor_id).exists():
        raise VendorPermissionError(
            "Vendor members cannot approve, reactivate, or decide their own vendor lifecycle.",
            code="SELF_APPROVAL_DENIED",
        )
    if db_actor.is_superuser:
        if not allow_superuser:
            raise VendorPermissionError("Superuser bypass is disabled.", code="ADMIN_PERMISSION_DENIED")
        return db_actor
    if not has_permission(db_actor, perm_code):
        raise VendorPermissionError("Actor lacks required administrative permission.", code="ADMIN_PERMISSION_DENIED")
    return db_actor


# Require Member Or Admin
def _require_member_or_admin(*, actor, vendor_id: UUID, using: str = "default"):
    db_actor = _require_eligible_user(actor, using=using)
    is_member = VendorMembership.objects.using(using).filter(
        user_id=db_actor.pk, vendor_id=vendor_id, revoked_at__isnull=True
    ).exists()
    if not is_member and not any(has_permission(db_actor, code) for code in (
        PERM_ACTIVATE_VENDOR, PERM_SUSPEND_VENDOR, PERM_VIEW_VENDOR,
    )):
        raise VendorPermissionError("Not authorized to view this vendor's onboarding state.", code="ACCESS_DENIED")
    return db_actor


# Load Vendor Row
def _load_vendor_row(vendor_id: UUID, *, using: str) -> Vendor:
    vendor = Vendor.objects.using(using).filter(pk=vendor_id).first()
    if vendor is None:
        raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
    return vendor


# Evaluate Eligibility
def _evaluate_eligibility(
    vendor: Vendor,
    *,
    as_of: datetime | None = None,
    require_return_warehouse: bool = False,
    using: str = "default",
) -> VendorEligibilityResult:
    """Evaluate all approved onboarding checks using minimal read-only queries."""
    now = as_of or timezone.now()
    checks: dict[str, bool] = {}

    # Lifecycle restrictions
    checks[REQ_VENDOR_NOT_CLOSED] = vendor.status != VendorStatus.CLOSED
    checks[REQ_VENDOR_NOT_SUSPENDED] = vendor.status != VendorStatus.SUSPENDED

    # Ownership & account eligibility
    owner_membership = (
        VendorMembership.objects.using(using)
        .filter(vendor_id=vendor.pk, role=MembershipRole.OWNER, revoked_at__isnull=True)
        .only("id", "user_id")
        .first()
    )
    checks[REQ_ACTIVE_OWNER] = owner_membership is not None
    owner_eligible = False
    if owner_membership is not None:
        owner_user = (
            get_user_model()
            .objects.using(using)
            .only("id", "is_active", "status")
            .filter(pk=owner_membership.user_id)
            .first()
        )
        owner_eligible = account_can_authenticate(owner_user)
    checks[REQ_OWNER_ELIGIBLE] = owner_eligible

    # Store identity & trusted commission config (no hardcoded default!)
    checks[REQ_STORE_IDENTITY] = bool(
        vendor.store_name and vendor.store_name.strip() and vendor.slug and vendor.slug.strip()
    )
    checks[REQ_COMMISSION_CONFIGURED] = (
        vendor.commission_rate is not None
        and Decimal("0.00") <= vendor.commission_rate <= Decimal("100.00")
    )

    # Current effective seller agreement accepted by active OWNER
    checks[REQ_SELLER_AGREEMENT] = has_accepted_current_agreement(
        vendor_id=vendor.pk, as_of=now, using=using
    )

    # Latest approved KYC, expiration, verified documents, verified bank (minimal non-cipher columns!)
    approved_kyc_id = None
    kyc_valid_until = None
    with connections[using].cursor() as cur:
        cur.execute(
            """
            SELECT id, valid_until
            FROM public.vendors_vendorkyc
            WHERE vendor_id = %s AND state = %s AND identity_check = 'PASS'
            ORDER BY revision DESC
            LIMIT 1
            """,
            [vendor.pk, KYCState.APPROVED],
        )
        krow = cur.fetchone()
        if krow is not None:
            approved_kyc_id, kyc_valid_until = krow

    checks[REQ_KYC_APPROVED] = approved_kyc_id is not None
    checks[REQ_KYC_NOT_EXPIRED] = (
        approved_kyc_id is not None
        and (kyc_valid_until is None or kyc_valid_until > now)
    )

    docs_ok = False
    bank_ok = False
    if approved_kyc_id is not None:
        with connections[using].cursor() as cur:
            cur.execute(
                "SELECT kind FROM public.vendors_vendordocument WHERE kyc_id = %s AND state = %s",
                [approved_kyc_id, DocumentState.VERIFIED],
            )
            verified_kinds = {r[0] for r in cur.fetchall()}
            docs_ok = REQUIRED_DOCUMENT_KINDS.issubset(verified_kinds)

            cur.execute(
                "SELECT 1 FROM public.vendors_vendorbankaccount WHERE kyc_id = %s AND state = %s LIMIT 1",
                [approved_kyc_id, BankState.VERIFIED],
            )
            bank_ok = cur.fetchone() is not None

    checks[REQ_DOCUMENTS_VERIFIED] = docs_ok
    checks[REQ_BANK_VERIFIED] = bank_ok

    # Warehouses (non-cipher columns only)
    with connections[using].cursor() as cur:
        cur.execute(
            "SELECT 1 FROM public.warehouses_warehouse WHERE vendor_id = %s AND state = %s AND pickup = true LIMIT 1",
            [vendor.pk, WarehouseState.ACTIVE],
        )
        checks[REQ_PICKUP_WAREHOUSE] = cur.fetchone() is not None

        cur.execute(
            "SELECT 1 FROM public.warehouses_warehouse WHERE vendor_id = %s AND state = %s AND returns = true LIMIT 1",
            [vendor.pk, WarehouseState.ACTIVE],
        )
        has_return_wh = cur.fetchone() is not None

    if require_return_warehouse:
        checks[REQ_RETURN_WAREHOUSE] = has_return_wh

    missing = tuple(code for code, passed in checks.items() if not passed)
    return VendorEligibilityResult(
        vendor_id=vendor.pk,
        status=vendor.status,
        eligible=len(missing) == 0,
        checks=checks,
        missing_requirements=missing,
        return_warehouse_policy_enforced=require_return_warehouse,
    )


# Update Vendor Status SQL
def _update_vendor_status_sql(
    *,
    vendor_id: UUID,
    expected_status: str,
    new_status: str,
    actor_id: object,
    event: str,
    reason_code: str | None,
    operation_id: UUID,
    using: str,
) -> Vendor:
    """Atomically transition ``vendors_vendor.status`` + append paired history event."""
    require_sensitive_writes_enabled()
    try:
        with connections[using].cursor() as cur:
            cur.execute(
                """
                UPDATE public.vendors_vendor
                SET status = %s, updated_at = NOW()
                WHERE id = %s AND status = %s
                """,
                [new_status, vendor_id, expected_status],
            )
            if cur.rowcount != 1:
                raise VendorConflictError("Vendor status changed concurrently.", code="VENDOR_STATUS_CONFLICT")
        _append_history_sql(
            using=using,
            vendor_id=vendor_id,
            kyc_id=None,
            actor_id=actor_id,
            event=event,
            before=expected_status,
            after=new_status,
            reason=reason_code,
            operation_id=operation_id,
        )
    except IntegrityError as exc:
        raise VendorConflictError("Vendor status transition rejected by database constraints.", code="INVALID_VENDOR_TRANSITION") from exc
    return _load_vendor_row(vendor_id, using=using)


# ---------------------------------------------------------------------------
# Eligibility & Progress Read Services
# ---------------------------------------------------------------------------


# Get Vendor Eligibility
def get_vendor_eligibility(
    *,
    actor,
    vendor_id: UUID,
    as_of: datetime | None = None,
    require_return_warehouse: bool = False,
    using: str = "default",
) -> VendorEligibilityResult:
    _require_member_or_admin(actor=actor, vendor_id=vendor_id, using=using)
    vendor = _load_vendor_row(vendor_id, using=using)
    return _evaluate_eligibility(
        vendor, as_of=as_of, require_return_warehouse=require_return_warehouse, using=using
    )


# Get Missing Onboarding Requirements
def get_missing_onboarding_requirements(
    *,
    actor,
    vendor_id: UUID,
    as_of: datetime | None = None,
    require_return_warehouse: bool = False,
    using: str = "default",
) -> tuple[str, ...]:
    return get_vendor_eligibility(
        actor=actor,
        vendor_id=vendor_id,
        as_of=as_of,
        require_return_warehouse=require_return_warehouse,
        using=using,
    ).missing_requirements


# Get Vendor Onboarding Progress
def get_vendor_onboarding_progress(
    *,
    actor,
    vendor_id: UUID,
    as_of: datetime | None = None,
    require_return_warehouse: bool = False,
    using: str = "default",
) -> OnboardingProgressDTO:
    elig = get_vendor_eligibility(
        actor=actor,
        vendor_id=vendor_id,
        as_of=as_of,
        require_return_warehouse=require_return_warehouse,
        using=using,
    )
    keys = _PROGRESS_KEYS + ((REQ_RETURN_WAREHOUSE,) if require_return_warehouse else ())
    completed = sum(1 for k in keys if elig.checks.get(k, False))
    total = len(keys)
    pct = int((completed * 100) / total) if total else 0
    return OnboardingProgressDTO(
        vendor_id=elig.vendor_id,
        status=elig.status,
        completed_steps=completed,
        total_steps=total,
        percent_complete=pct,
        checks=elig.checks,
        missing_requirements=elig.missing_requirements,
    )


# ---------------------------------------------------------------------------
# Activation & Lifecycle Management
# ---------------------------------------------------------------------------


# Request Vendor Activation
def request_vendor_activation(
    *,
    actor,
    vendor_id: UUID,
    as_of: datetime | None = None,
    require_return_warehouse: bool = False,
    operation_id: UUID | None = None,
    using: str = "default",
) -> ActivationRequestResult:
    """Owner-only readiness check before admin activation (no unsupported DB state written)."""
    _require_active_owner(actor=actor, vendor_id=vendor_id, using=using)
    vendor = _load_vendor_row(vendor_id, using=using)
    if vendor.status == VendorStatus.ACTIVE:
        raise VendorConflictError("Vendor is already active.", code="ALREADY_ACTIVE")
    if vendor.status == VendorStatus.CLOSED:
        raise VendorConflictError("Closed vendor cannot request activation.", code="VENDOR_CLOSED")
    if vendor.status == VendorStatus.SUSPENDED:
        raise VendorConflictError("Suspended vendor requires reactivation review.", code="VENDOR_SUSPENDED")

    elig = _evaluate_eligibility(
        vendor, as_of=as_of, require_return_warehouse=require_return_warehouse, using=using
    )
    return ActivationRequestResult(
        vendor_id=vendor.pk,
        status=vendor.status,
        eligible=elig.eligible,
        operation_id=operation_id or uuid4(),
        missing_requirements=elig.missing_requirements,
    )


# Approve Vendor Activation
def approve_vendor_activation(
    *,
    actor,
    vendor_id: UUID,
    as_of: datetime | None = None,
    require_return_warehouse: bool = False,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    using: str = "default",
) -> Vendor:
    """Admin-only PENDING -> ACTIVE after full eligibility re-evaluation under lock."""
    db_actor = _require_admin_perm(
        actor=actor, vendor_id=vendor_id, perm_code=PERM_ACTIVATE_VENDOR,
        allow_superuser=allow_superuser, using=using,
    )
    op_id = operation_id or uuid4()
    with transaction.atomic(using=using):
        _acquire_vendor_lock(vendor_id, using=using)
        vendor = _load_vendor_row(vendor_id, using=using)
        if vendor.status == VendorStatus.ACTIVE:
            raise VendorConflictError("Vendor is already active.", code="ALREADY_ACTIVE")
        if vendor.status == VendorStatus.CLOSED:
            raise VendorConflictError("Closed vendor cannot be activated.", code="VENDOR_CLOSED")
        if vendor.status != VendorStatus.PENDING:
            raise VendorConflictError(
                f"Cannot approve initial activation from status {vendor.status}.",
                code="INVALID_VENDOR_TRANSITION",
            )
        elig = _evaluate_eligibility(
            vendor, as_of=as_of, require_return_warehouse=require_return_warehouse, using=using
        )
        if not elig.eligible:
            raise VendorValidationError(
                f"Vendor is not eligible for activation: {', '.join(elig.missing_requirements)}.",
                code="INELIGIBLE_FOR_ACTIVATION",
            )
        return _update_vendor_status_sql(
            vendor_id=vendor.pk,
            expected_status=VendorStatus.PENDING,
            new_status=VendorStatus.ACTIVE,
            actor_id=db_actor.pk,
            event=VendorEvent.ACTIVATED,
            reason_code=None,
            operation_id=op_id,
            using=using,
        )


# Reject Vendor Activation
def reject_vendor_activation(
    *,
    actor,
    vendor_id: UUID,
    reason_code: str,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    using: str = "default",
) -> ActivationDecisionResult:
    """Admin-only activation rejection keeping Vendor PENDING (no invented status/event)."""
    _require_admin_perm(
        actor=actor, vendor_id=vendor_id, perm_code=PERM_ACTIVATE_VENDOR,
        allow_superuser=allow_superuser, using=using,
    )
    reason = _validate_reason_code(reason_code)
    vendor = _load_vendor_row(vendor_id, using=using)
    if vendor.status != VendorStatus.PENDING:
        raise VendorConflictError("Only PENDING vendors can have initial activation rejected.", code="INVALID_VENDOR_TRANSITION")
    return ActivationDecisionResult(
        vendor_id=vendor.pk,
        decision="REJECTED",
        status=vendor.status,
        reason_code=reason,
        operation_id=operation_id or uuid4(),
    )


# Suspend Vendor
def suspend_vendor(
    *,
    actor,
    vendor_id: UUID,
    reason_code: str,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    using: str = "default",
) -> Vendor:
    """Admin-only suspension (blocks new sales; existing fulfillment/returns remain allowed)."""
    db_actor = _require_admin_perm(
        actor=actor, vendor_id=vendor_id, perm_code=PERM_SUSPEND_VENDOR,
        allow_superuser=allow_superuser, using=using,
    )
    reason = _validate_reason_code(reason_code)
    with transaction.atomic(using=using):
        _acquire_vendor_lock(vendor_id, using=using)
        vendor = _load_vendor_row(vendor_id, using=using)
        if vendor.status == VendorStatus.CLOSED:
            raise VendorConflictError("Closed vendor cannot be suspended.", code="VENDOR_CLOSED")
        if vendor.status == VendorStatus.SUSPENDED:
            raise VendorConflictError("Vendor is already suspended.", code="ALREADY_SUSPENDED")
        return _update_vendor_status_sql(
            vendor_id=vendor.pk,
            expected_status=vendor.status,
            new_status=VendorStatus.SUSPENDED,
            actor_id=db_actor.pk,
            event=VendorEvent.SUSPENDED,
            reason_code=reason,
            operation_id=operation_id or uuid4(),
            using=using,
        )


# Reactivate Vendor
def reactivate_vendor(
    *,
    actor,
    vendor_id: UUID,
    reason_code: str,
    as_of: datetime | None = None,
    require_return_warehouse: bool = False,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    using: str = "default",
) -> Vendor:
    """Admin-only SUSPENDED/HOLD -> ACTIVE with full eligibility re-verification."""
    db_actor = _require_admin_perm(
        actor=actor, vendor_id=vendor_id, perm_code=PERM_ACTIVATE_VENDOR,
        allow_superuser=allow_superuser, using=using,
    )
    reason = _validate_reason_code(reason_code)
    with transaction.atomic(using=using):
        _acquire_vendor_lock(vendor_id, using=using)
        vendor = _load_vendor_row(vendor_id, using=using)
        if vendor.status not in (VendorStatus.SUSPENDED, VendorStatus.HOLD):
            raise VendorConflictError(
                f"Cannot reactivate vendor from status {vendor.status}.",
                code="INVALID_VENDOR_TRANSITION",
            )
        # Check eligibility excluding REQ_VENDOR_NOT_SUSPENDED since we are lifting it!
        elig = _evaluate_eligibility(
            vendor, as_of=as_of, require_return_warehouse=require_return_warehouse, using=using
        )
        blocking = tuple(r for r in elig.missing_requirements if r != REQ_VENDOR_NOT_SUSPENDED)
        if blocking:
            raise VendorValidationError(
                f"Vendor is not eligible for reactivation: {', '.join(blocking)}.",
                code="INELIGIBLE_FOR_REACTIVATION",
            )
        return _update_vendor_status_sql(
            vendor_id=vendor.pk,
            expected_status=vendor.status,
            new_status=VendorStatus.ACTIVE,
            actor_id=db_actor.pk,
            event=VendorEvent.REACTIVATED,
            reason_code=reason,
            operation_id=operation_id or uuid4(),
            using=using,
        )


# Close Vendor
def close_vendor(
    *,
    actor,
    vendor_id: UUID,
    reason_code: str,
    allow_superuser: bool = False,
    operation_id: UUID | None = None,
    using: str = "default",
) -> Vendor:
    """Irreversibly transition non-CLOSED vendor to CLOSED (admin or active OWNER)."""
    db_actor = _require_eligible_user(actor, using=using)
    is_owner = VendorMembership.objects.using(using).filter(
        user_id=db_actor.pk, vendor_id=vendor_id, role=MembershipRole.OWNER, revoked_at__isnull=True
    ).exists()
    if not is_owner:
        _require_admin_perm(
            actor=db_actor, vendor_id=vendor_id, perm_code=PERM_CLOSE_VENDOR,
            allow_self=True, allow_superuser=allow_superuser, using=using,
        )
    reason = _validate_reason_code(reason_code)
    with transaction.atomic(using=using):
        _acquire_vendor_lock(vendor_id, using=using)
        vendor = _load_vendor_row(vendor_id, using=using)
        if vendor.status == VendorStatus.CLOSED:
            raise VendorConflictError("Vendor is already closed.", code="ALREADY_CLOSED")
        return _update_vendor_status_sql(
            vendor_id=vendor.pk,
            expected_status=vendor.status,
            new_status=VendorStatus.CLOSED,
            actor_id=db_actor.pk,
            event=VendorEvent.CLOSED,
            reason_code=reason,
            operation_id=operation_id or uuid4(),
            using=using,
        )


# ---------------------------------------------------------------------------
# Centralized Selling Eligibility Gate (for future Catalog/Inventory/Cart/Checkout/Orders)
# ---------------------------------------------------------------------------


# Centralized Vendor Selling Eligibility Gate
def can_vendor_sell(
    vendor_id: UUID,
    *,
    as_of: datetime | None = None,
    require_return_warehouse: bool = False,
    using: str = "default",
) -> SellingEligibilityResult:
    """Determine new-sales eligibility separately from fulfillment/returns/refunds.

    Suspended / HOLD vendors are blocked from NEW sales without silently
    blocking fulfillment, returns, or refunds for existing customer orders.
    """
    vendor = _load_vendor_row(vendor_id, using=using)
    if vendor.status == VendorStatus.PENDING:
        return SellingEligibilityResult(
            vendor_id=vendor.pk,
            status=vendor.status,
            can_sell=False,
            can_fulfill_existing_orders=False,
            can_process_returns_refunds=False,
            blocking_reasons=("VENDOR_NOT_ACTIVE",),
        )
    if vendor.status in (VendorStatus.HOLD, VendorStatus.SUSPENDED):
        return SellingEligibilityResult(
            vendor_id=vendor.pk,
            status=vendor.status,
            can_sell=False,
            can_fulfill_existing_orders=True,
            can_process_returns_refunds=True,
            blocking_reasons=(f"VENDOR_{vendor.status}",),
        )
    if vendor.status == VendorStatus.CLOSED:
        return SellingEligibilityResult(
            vendor_id=vendor.pk,
            status=vendor.status,
            can_sell=False,
            can_fulfill_existing_orders=False,
            can_process_returns_refunds=True,
            blocking_reasons=("VENDOR_CLOSED",),
        )

    # ACTIVE vendor: verify ongoing compliance requirements.
    elig = _evaluate_eligibility(
        vendor, as_of=as_of, require_return_warehouse=require_return_warehouse, using=using
    )
    return SellingEligibilityResult(
        vendor_id=vendor.pk,
        status=vendor.status,
        can_sell=elig.eligible,
        can_fulfill_existing_orders=True,
        can_process_returns_refunds=True,
        blocking_reasons=elig.missing_requirements,
    )
