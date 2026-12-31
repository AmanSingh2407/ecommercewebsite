"""Permission classes for Customer Cart and Wishlist endpoints.

Accounts Classification Alignment:
- Standard customer accounts in ``accounts.models.User`` have ``is_active=True`` and
  ``status == User.AccountStatus.ACTIVE`` (``"active"``), with ``is_staff=False`` and
  ``is_superuser=False``.
- Staff and store administrators are flagged via ``is_staff=True`` / ``is_superuser=True``
  and dynamic RBAC roles in ``authorization`` (``HasDynamicPermission``, ``IsStoreOwner``).
- Customer self-service endpoints in ``accounts`` (e.g., Profile, Addresses) do not require
  RBAC permissions and do not block active staff accounts from acting as shoppers; likewise,
  ``cart.services.validate_active_customer`` enforces authentication, ``is_active``,
  ``status == "active"``, and absence of temporary account lockouts (``locked_until`` /
  ``is_account_locked``). Email verification is enforced by ``accounts`` at login/token
  issuance.

Ownership Model:
- Cart and Wishlist are strict one-to-one resources scoped exclusively to ``request.user``.
- Line-item mutations resolve records scoped to the authenticated user's Cart or Wishlist in
  ``cart.services`` and raise 404 (``CartItemNotFoundError`` / ``WishlistItemNotFoundError``)
  for nonexistent or cross-customer item IDs to prevent resource enumeration.
"""

from __future__ import annotations

from django.utils import timezone
from rest_framework import permissions


# Is User Locked
def _is_user_locked(user) -> bool:
    """Check whether a user account is currently temporarily locked."""
    if getattr(user, "is_account_locked", False):
        return True
    locked_until = getattr(user, "locked_until", None)
    return bool(locked_until is not None and locked_until > timezone.now())


# Is Active Customer
class IsActiveCustomer(permissions.BasePermission):
    """Allow access only to authenticated, unlocked users with active account status.

    Mirrors ``cart.services.validate_active_customer`` so unauthenticated, inactive,
    suspended, blocked, deleted, or temporarily locked accounts are rejected cleanly at
    the DRF permission boundary before entering service transactions.
    """

    message = "An active, unlocked authenticated account is required for cart and wishlist operations."

    # Permission Check
    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if user is None or not getattr(user, "is_authenticated", False):
            return False

        if not getattr(user, "is_active", False):
            return False

        account_status = getattr(user, "status", None)
        if account_status is not None and account_status != "active":
            return False

        if _is_user_locked(user):
            return False

        return True
