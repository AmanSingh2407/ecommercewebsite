"""DRF permissions for Vendor Offer, Pricing, and Administrative Moderation APIs."""

from __future__ import annotations

from rest_framework import permissions

from accounts.authentication import account_can_authenticate
from authorization.services import has_permission
from vendors.models import MembershipRole
from vendors.services import get_current_vendor_membership


# Is Active Vendor Owner For Offers
class IsActiveVendorOwnerForOffers(permissions.BasePermission):
    """Require an active authenticated account holding an active OWNER membership."""

    message = "Only an active vendor owner can manage vendor offers and pricing."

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


# Offer Admin Permission
class OfferAdminPermission(permissions.BasePermission):
    """Require explicit per-view administrative offer permission (no superuser bypass)."""

    message = "Explicit administrative offer permission is required."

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
