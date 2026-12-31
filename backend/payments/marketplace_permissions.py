"""Feature gates and DRF permissions for Marketplace Payment APIs (MV-1F.12C).

- Customer endpoints require ALL 5 marketplace feature gates (default False -> 404).
- Admin read/reconciliation endpoints stay independent of customer-facing feature
  gates so authorized internal financial reconciliation always remains operable.
- Admin permissions deny superuser bypass and conflicted active vendor memberships.
"""

from __future__ import annotations

from django.conf import settings
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from authorization.services import has_permission
from vendors.models import VendorMembership


# Marketplace Payments Disabled Response
def marketplace_payments_disabled_response() -> Response | None:
    if not (
        getattr(settings, "MARKETPLACE_PUBLIC_CATALOG_ENABLED", False)
        and getattr(settings, "MARKETPLACE_CART_ENABLED", False)
        and getattr(settings, "MARKETPLACE_CHECKOUT_ENABLED", False)
        and getattr(settings, "MARKETPLACE_ORDERS_ENABLED", False)
        and getattr(settings, "MARKETPLACE_PAYMENTS_ENABLED", False)
    ):
        return Response(
            {"error_code": "marketplace_payments_disabled", "detail": "Marketplace payments are not enabled."},
            status=status.HTTP_404_NOT_FOUND,
        )
    return None


# Has Marketplace Payment Admin Permission
class HasMarketplacePaymentAdminPermission(BasePermission):
    message = "Missing required marketplace payment administrative permission."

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
