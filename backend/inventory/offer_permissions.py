"""DRF permissions for Vendor & Admin Offer Inventory APIs (MV-1F.8B)."""

from __future__ import annotations

from rest_framework import permissions

from accounts.authentication import account_can_authenticate
from authorization.services import has_permission
from vendors.models import MembershipRole
from vendors.services import get_current_vendor_membership


# Is Active Vendor Owner For Inventory
class IsActiveVendorOwnerForInventory(permissions.BasePermission):
    """Allow only an active authenticated vendor OWNER (STAFF denied)."""

    message = "Only an active vendor owner can access vendor offer inventory."

    # Permission Check
    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not (user and user.is_authenticated and account_can_authenticate(user)):
            return False
        membership = get_current_vendor_membership(user=user)
        if membership is None or membership.role != MembershipRole.OWNER:
            return False
        request._vendor_membership = membership
        return True


# Offer Inventory Admin Permission
class OfferInventoryAdminPermission(permissions.BasePermission):
    """Require explicit per-view administrative inventory permission (no superuser bypass)."""

    message = "Explicit administrative offer inventory permission is required."

    # Permission Check
    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not (user and user.is_authenticated and account_can_authenticate(user)):
            return False
        if getattr(user, "is_superuser", False):
            return False
        required = getattr(view, "required_permissions", ())
        if not required:
            return False
        return all(has_permission(user, code) for code in required)
