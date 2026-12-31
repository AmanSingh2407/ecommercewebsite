from rest_framework import permissions
from .services import has_permission, has_role, STORE_OWNER_ROLE_CODE


# Has Dynamic Permission
class HasDynamicPermission(permissions.BasePermission):
    """
    Evaluates whether the requesting user has the required dynamic permission code.
    Can be configured in two ways:
    1. Parametrized class factory:
       `permission_classes = [HasDynamicPermission.with_perm('catalog.product.create')]`
    2. View attribute:
       Define `required_permission = 'catalog.product.create'` on the APIView / ViewSet.
    """

    required_permission = None

    def __init__(self, required_permission=None):
        if required_permission:
            self.required_permission = required_permission

    @classmethod
    def with_perm(cls, perm_code: str):
        class ParametrizedPermission(cls):
            required_permission = perm_code
        return ParametrizedPermission

    # Permission Check
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated or not request.user.is_active:
            return False

        perm_code = self.required_permission or getattr(view, "required_permission", None)
        if not perm_code:
            # Deny by default if no permission code is declared
            return False

        return has_permission(request.user, perm_code, request=request)


# Has Any Role
class HasAnyRole(permissions.BasePermission):
    """
    Grants access if the requesting user has at least one of the specified roles.
    Can be parametrized via:
    `permission_classes = [HasAnyRole.with_roles('store_owner', 'store_admin')]`
    or view attribute `required_roles = ['store_owner', 'store_admin']`.
    """

    required_roles = ()

    @classmethod
    def with_roles(cls, *roles):
        class ParametrizedRole(cls):
            required_roles = tuple(r.strip().lower() for r in roles)
        return ParametrizedRole

    # Permission Check
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated or not request.user.is_active:
            return False

        if getattr(request.user, "is_superuser", False):
            return True

        roles = self.required_roles or getattr(view, "required_roles", ())
        if not roles:
            return False

        return any(has_role(request.user, r) for r in roles)


# Is Store Owner
class IsStoreOwner(permissions.BasePermission):
    """
    Grants access only to users with the active 'store_owner' role or Django superusers.
    """
    message = "Only a Store Owner can perform this action."

    # Permission Check
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated or not request.user.is_active:
            return False

        return request.user.is_superuser or has_role(request.user, STORE_OWNER_ROLE_CODE)


# Superuser Admin Writes
class SuperuserAdminWrites:
    """Keep Django admin from bypassing the API delegation boundary."""

    def has_add_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
