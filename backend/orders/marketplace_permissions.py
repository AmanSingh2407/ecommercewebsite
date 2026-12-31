"""Feature gates and DRF permission classes for Marketplace Order APIs (MV-1F.11C).

Enforces:
- All 4 marketplace feature gates must be True (default False -> 404).
- Vendor endpoints require active OWNER membership (STAFF denied; cross-vendor masked 404).
- Admin endpoints require unaffiliated active admin with explicit granular permission
  (no superuser bypass, no conflicted active vendor membership).
"""

from __future__ import annotations

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from authorization.services import has_permission
from vendors.models import MembershipRole, VendorMembership
from vendors.services import get_current_vendor_membership


# Marketplace Orders Disabled Response
def marketplace_orders_disabled_response() -> Response | None:
    if not (
        getattr(settings, "MARKETPLACE_PUBLIC_CATALOG_ENABLED", False)
        and getattr(settings, "MARKETPLACE_CART_ENABLED", False)
        and getattr(settings, "MARKETPLACE_CHECKOUT_ENABLED", False)
        and getattr(settings, "MARKETPLACE_ORDERS_ENABLED", False)
    ):
        return Response(
            {"error_code": "marketplace_orders_disabled", "detail": "Marketplace orders are not enabled."},
            status=status.HTTP_404_NOT_FOUND,
        )
    return None


# Is Active Vendor Order Owner
class IsActiveVendorOrderOwner(BasePermission):
    message = "Active vendor owner membership required."

    # Permission Check
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        membership = get_current_vendor_membership(user=user)
        return membership is not None and membership.role == MembershipRole.OWNER


# Has Marketplace Order Admin Permission
class HasMarketplaceOrderAdminPermission(BasePermission):
    message = "Missing required marketplace order administrative permission."

    # Permission Check
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        perm = getattr(view, "required_permission", None)
        if not user or not user.is_authenticated or not perm:
            return False
        if getattr(user, "is_superuser", False):
            return False
        if VendorMembership.objects.filter(user_id=user.pk, revoked_at__isnull=True).exists():
            return False
        return has_permission(user, perm)
