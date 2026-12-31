"""Database-backed vendor RBAC authorizer reusing existing auth/authorization services.

Never trusts client-supplied roles, permissions, authentication flags, or vendor
affiliation lists inside ``SensitiveAccessRequest``. All identity, membership,
and RBAC permission checks are resolved fresh from the database.
"""

from __future__ import annotations

from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist
from django.db import DatabaseError

from accounts.authentication import account_can_authenticate
from authorization.services import has_permission
from core.security import (
    AccessPurpose,
    SensitiveAccessAuthorizer,
    SensitiveAccessDecision,
    SensitiveAccessRequest,
)
from vendors.models import MembershipRole, VendorMembership

# Explicit allowlist of sensitive reveal/disposal permissions recognized by this authorizer.
SENSITIVE_PERMISSION_CODES = frozenset(
    {
        "vendors.reveal_kyc",
        "vendors.reveal_bank",
        "vendors.dispose_evidence",
        "warehouses.reveal_contact",
        "warehouses.reveal_address",
    }
)


# Parse UUID
def _parse_uuid(value: str | UUID | None) -> UUID | None:
    if value is None:
        return None
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value).strip())
    except (ValueError, AttributeError):
        return None


# Build Trusted Access Request
def build_trusted_access_request(
    *,
    user,
    vendor_id: str | UUID,
    target_model: str,
    record_id: str | UUID,
    field_names: frozenset[str],
    purpose: AccessPurpose,
    reason_code: str,
    required_permission: str,
    allow_vendor_self_view: bool = False,
    kyc_id: str | UUID | None = None,
    subject_id: str | UUID | None = None,
) -> SensitiveAccessRequest:
    """Build a ``SensitiveAccessRequest`` strictly from a server-authenticated user.

    Client-supplied permissions and vendor affiliations are intentionally left
    empty because ``VendorRBACAuthorizer`` resolves them from the database.
    """
    is_auth = bool(user is not None and getattr(user, "is_authenticated", False) and getattr(user, "pk", None) is not None)
    return SensitiveAccessRequest(
        actor_id=user.pk if is_auth else None,
        actor_is_authenticated=is_auth,
        vendor_id=vendor_id,
        target_model=target_model,
        record_id=record_id,
        field_names=field_names,
        purpose=purpose,
        reason_code=reason_code,
        required_permission=required_permission,
        permissions=frozenset(),
        actor_vendor_ids=frozenset(),
        allow_vendor_self_view=allow_vendor_self_view,
        origin="HUMAN",
        kyc_id=kyc_id,
        subject_id=subject_id,
    )


# Vendor RBAC Authorizer
class VendorRBACAuthorizer(SensitiveAccessAuthorizer):
    """Server-side authorizer backed by ``accounts``, ``authorization``, and ``VendorMembership``.

    Policy:
    - Always reloads the user record from the database and enforces
      ``account_can_authenticate(user)``.
    - Validates ``request.required_permission`` against ``SENSITIVE_PERMISSION_CODES``.
    - For ``AccessPurpose.VENDOR_SELF_VIEW``:
      * Requires ``allow_vendor_self_view=True``.
      * Requires an active (non-revoked) ``VendorMembership`` for the exact
        target ``vendor_id`` (cross-vendor and revoked memberships are denied).
      * ``OWNER`` is authorized for their own vendor.
      * ``STAFF`` is denied unless they also hold the required server-side RBAC
        permission via ``authorization.services.has_permission``.
    - For privileged platform/admin purposes:
      * Denies ``is_staff=True`` accounts that lack the explicit RBAC permission.
      * Reuses ``authorization.services.has_permission`` (which honors active,
        non-expired ``UserRoleAssignment`` -> active ``Role`` -> active ``Permission``;
        superuser wildcard is controlled by ``allow_superuser``).
    - Fails closed on any missing record or database error.
    """

    def __init__(
        self,
        *,
        using: str = "default",
        allow_superuser: bool = False,
        allowed_permissions: frozenset[str] = SENSITIVE_PERMISSION_CODES,
    ) -> None:
        self._using = using
        self._allow_superuser = bool(allow_superuser)
        self._allowed_permissions = frozenset(p.strip().lower() for p in allowed_permissions)

    def _deny(self, reason_code: str, message: str) -> SensitiveAccessDecision:
        return SensitiveAccessDecision(allowed=False, reason_code=reason_code, denied_reason=message)

    def _load_active_user(self, actor_id: str | None):
        if actor_id is None:
            return None
        user_model = get_user_model()
        try:
            user = user_model.objects.using(self._using).get(pk=actor_id)
        except (ObjectDoesNotExist, ValueError, TypeError):
            return None
        if not account_can_authenticate(user):
            return None
        return user

    def _has_server_permission(self, user, permission_code: str) -> bool:
        if user.is_superuser:
            return self._allow_superuser
        # Superuser wildcard is DISABLED by default (allow_superuser=False) so
        # superuser bypasses are never silently enabled.
        return has_permission(user, permission_code)

    def authorize(self, request: SensitiveAccessRequest) -> SensitiveAccessDecision:
        if not request.actor_is_authenticated or request.origin != "HUMAN" or not request.actor_id:
            return self._deny("UNAUTHENTICATED", "An authenticated human user is required.")

        perm_code = request.required_permission.strip().lower()
        if perm_code not in self._allowed_permissions:
            return self._deny("UNKNOWN_PERMISSION", "Requested permission code is not permitted.")

        vendor_uuid = _parse_uuid(request.vendor_id)
        if vendor_uuid is None:
            return self._deny("INVALID_VENDOR", "Target vendor identifier is invalid.")

        try:
            db_user = self._load_active_user(request.actor_id)
            if db_user is None:
                return self._deny("ACCOUNT_UNAVAILABLE", "Account is unavailable or unauthorized.")

            if request.purpose == AccessPurpose.VENDOR_SELF_VIEW:
                if not request.allow_vendor_self_view:
                    return self._deny("SELF_VIEW_DISABLED", "Vendor self-view is not permitted for this operation.")
                membership = (
                    VendorMembership.objects.using(self._using)
                    .filter(user_id=db_user.pk, vendor_id=vendor_uuid, revoked_at__isnull=True)
                    .only("role", "vendor_id", "revoked_at")
                    .first()
                )
                if membership is None:
                    return self._deny(
                        "CROSS_VENDOR_OR_REVOKED",
                        "No active membership exists for the target vendor.",
                    )
                if membership.role == MembershipRole.OWNER:
                    return SensitiveAccessDecision(allowed=True, reason_code="VENDOR_OWNER_AUTHORIZED")
                if membership.role == MembershipRole.STAFF:
                    # Staff must hold an explicit non-superuser RBAC permission.
                    if not db_user.is_superuser and self._has_server_permission(db_user, perm_code):
                        return SensitiveAccessDecision(allowed=True, reason_code="VENDOR_STAFF_AUTHORIZED")
                    return self._deny(
                        "STAFF_PERMISSION_DENIED",
                        "Vendor staff lacks the required permission for sensitive data access.",
                    )
                return self._deny("INVALID_MEMBERSHIP_ROLE", "Membership role is not authorized.")

            # Privileged platform/admin purpose (KYC_REVIEW, BANK_VERIFICATION, etc.)
            if self._has_server_permission(db_user, perm_code):
                return SensitiveAccessDecision(allowed=True, reason_code="ADMIN_PERMISSION_GRANTED")

            return self._deny(
                "ADMIN_PERMISSION_DENIED",
                "Actor lacks the required administrative permission.",
            )
        except DatabaseError:
            return self._deny(
                "AUTHORIZATION_BACKEND_UNAVAILABLE",
                "Authorization service could not verify permissions.",
            )
