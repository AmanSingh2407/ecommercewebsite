"""Action-level access to shipping configuration through the project RBAC service."""

from rest_framework.permissions import BasePermission

from authorization.services import has_permission


# Has Shipping Permission
class HasShippingPermission(BasePermission):
    message = "You do not have permission for this shipping operation."
    actions = {
        "metadata": "view", "list": "view", "retrieve": "view",
        "create": "create", "update": "update", "partial_update": "update",
        "activate": "activate", "deactivate": "deactivate",
    }

    # Permission Check
    def has_permission(self, request, view):
        user = request.user
        if (not user.is_authenticated or not user.is_active
                or user.status != user.AccountStatus.ACTIVE or user.is_account_locked):
            return False
        action = self.actions.get(view.action)
        return bool(action and has_permission(user, f"{view.permission_prefix}.{action}", request))
