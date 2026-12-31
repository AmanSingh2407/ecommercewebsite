"""RBAC permission enforcement for the inventory module.

Maps viewset actions to granular ``inventory.*`` permission codes while also
recognizing the baseline ``inventory.stock.view`` and ``inventory.stock.update``
permissions provisioned by ``authorization.management.commands.seed_rbac``.
"""

from __future__ import annotations

from rest_framework.permissions import BasePermission

from authorization.services import get_user_permissions


ACTION_PERMISSION_MAP: dict[str, tuple[str, ...]] = {
    "list": ("inventory.view", "inventory.manage", "inventory.stock.view"),
    "retrieve": ("inventory.view", "inventory.manage", "inventory.stock.view"),
    "low_stock": ("inventory.view", "inventory.manage", "inventory.stock.view"),
    "out_of_stock": ("inventory.view", "inventory.manage", "inventory.stock.view"),
    "create": ("inventory.create", "inventory.manage", "inventory.stock.update"),
    "update": ("inventory.update", "inventory.manage", "inventory.stock.update"),
    "partial_update": ("inventory.update", "inventory.manage", "inventory.stock.update"),
    "deactivate": ("inventory.update", "inventory.manage", "inventory.stock.update"),
    "stock_in": ("inventory.stock_in", "inventory.manage", "inventory.stock.update"),
    "stock_out": ("inventory.stock_out", "inventory.manage", "inventory.stock.update"),
    "adjust_stock": ("inventory.adjust", "inventory.manage", "inventory.stock.update"),
    "movements": ("inventory.history.view", "inventory.manage", "inventory.stock.view"),
    "reservations": (
        "inventory.reservation.view",
        "inventory.manage",
        "inventory.stock.view",
    ),
}

DEFAULT_REQUIRED_PERMISSIONS: tuple[str, ...] = ("inventory.manage",)


# Has Inventory Permission
class HasInventoryPermission(BasePermission):
    """Enforce action-level RBAC permissions using existing authorization services."""

    message = "You do not have permission to perform this inventory operation."

    # Permission Check
    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False

        user_perms = get_user_permissions(user, request=request)
        if "*" in user_perms:
            return True

        action = getattr(view, "action", None)
        if action is None and request.method == "DELETE":
            required_codes = ("inventory.delete", "inventory.manage", "inventory.stock.update")
        else:
            required_codes = ACTION_PERMISSION_MAP.get(action, DEFAULT_REQUIRED_PERMISSIONS)
        return any(code in user_perms for code in required_codes)
