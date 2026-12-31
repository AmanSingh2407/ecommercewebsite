"""Feature gates and DRF permissions for Marketplace Promotions & Coupon APIs (MV-1F.14B).

- Customer and vendor endpoints require ALL 8 marketplace feature gates
  (default False -> 404 ``marketplace_promotions_disabled``).
- Administrative endpoints remain independent of customer-facing rollout gates
  so authorized internal oversight stays operable.
- Admin permissions strictly deny superuser bypass, legacy ``promotions.coupon.*``
  escalation, and conflicted active vendor memberships.
- Vendor endpoints strictly require active ``OWNER`` membership.
"""

from __future__ import annotations

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from authorization.services import has_permission
from vendors.models import MembershipRole, VendorMembership
from vendors.services import get_current_vendor_membership


# Marketplace Promotions Disabled Response
def marketplace_promotions_disabled_response() -> Response | None:
    if not (
        getattr(settings, "MARKETPLACE_PUBLIC_CATALOG_ENABLED", False)
        and getattr(settings, "MARKETPLACE_CART_ENABLED", False)
        and getattr(settings, "MARKETPLACE_CHECKOUT_ENABLED", False)
        and getattr(settings, "MARKETPLACE_ORDERS_ENABLED", False)
        and getattr(settings, "MARKETPLACE_PAYMENTS_ENABLED", False)
        and getattr(settings, "MARKETPLACE_SHIPPING_ENABLED", False)
        and getattr(settings, "MARKETPLACE_FULFILLMENT_ENABLED", False)
        and getattr(settings, "MARKETPLACE_PROMOTIONS_ENABLED", False)
    ):
        return Response(
            {
                "error_code": "marketplace_promotions_disabled",
                "detail": "Marketplace promotions are not enabled.",
            },
            status=status.HTTP_404_NOT_FOUND,
        )
    return None


# Is Active Vendor Coupon Owner
class IsActiveVendorCouponOwner(BasePermission):
    message = "Active vendor owner membership required."

    # Permission Check
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        membership = get_current_vendor_membership(user=user)
        return membership is not None and membership.role == MembershipRole.OWNER


# Has Marketplace Promotion Admin Permission
class HasMarketplacePromotionAdminPermission(BasePermission):
    message = "Missing required marketplace promotion administrative permission."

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
