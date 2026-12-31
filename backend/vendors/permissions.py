"""DRF permission classes for Vendor onboarding, profile, membership, and agreements.

All vendor identities are resolved strictly from the authenticated user's
active ``VendorMembership`` in PostgreSQL — never from client-supplied input.
"""

from __future__ import annotations

from rest_framework import permissions

from accounts.authentication import account_can_authenticate
from vendors.models import MembershipRole, VendorMembership


# Is Eligible Authenticated User
class IsEligibleAuthenticatedUser(permissions.BasePermission):
    """Require an authenticated, active account matching ``AccountJWTAuthentication``."""

    message = "Authentication with an active account is required."

    # Permission Check
    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        return bool(user and user.is_authenticated and account_can_authenticate(user))


# Base Vendor Membership Permission
class _BaseVendorMembershipPermission(IsEligibleAuthenticatedUser):
    required_roles: frozenset[str] = frozenset()
    message = "Active vendor membership is required."

    # Permission Check
    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        membership = (
            VendorMembership.objects.filter(user_id=request.user.pk, revoked_at__isnull=True)
            .only("id", "vendor_id", "user_id", "role", "revoked_at")
            .first()
        )
        if membership is None:
            return False
        if self.required_roles and membership.role not in self.required_roles:
            return False
        # Attach resolved server-side membership onto request for downstream views.
        request._vendor_membership = membership
        return True


# Is Active Vendor Member
class IsActiveVendorMember(_BaseVendorMembershipPermission):
    """Allow any active (non-revoked) member (OWNER or STAFF) of their own vendor."""

    required_roles = frozenset({MembershipRole.OWNER, MembershipRole.STAFF})
    message = "Active vendor membership is required."


# Is Active Vendor Owner
class IsActiveVendorOwner(_BaseVendorMembershipPermission):
    """Allow only the active (non-revoked) OWNER of their own vendor."""

    required_roles = frozenset({MembershipRole.OWNER})
    message = "Only the active vendor owner can perform this action."
