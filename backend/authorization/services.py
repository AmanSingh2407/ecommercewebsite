from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Role, Permission, RolePermission, UserRoleAssignment


STORE_OWNER_ROLE_CODE = "store_owner"


def get_user_roles(user):
    """
    Retrieves all currently effective Role instances for the given user.
    Filters out inactive assignments, expired assignments, and inactive roles.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return Role.objects.none()

    now = timezone.now()
    return Role.objects.filter(
        is_active=True,
        user_assignments__user=user,
        user_assignments__is_active=True,
    ).filter(
        models_q_expiry(now)
    ).distinct()


def models_q_expiry(now, prefix=""):
    p = f"{prefix}__" if prefix else ""
    return Q(**{f"{p}user_assignments__expires_at__isnull": True}) | Q(**{f"{p}user_assignments__expires_at__gt": now})


def get_user_permissions(user, request=None) -> set[str]:
    """
    Aggregates all effective permission codes for a user across all assigned active roles.
    Superusers automatically receive wildcard access ('*').
    Caches the result on the HTTP request instance if provided.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return set()

    # Request-level cache to eliminate duplicate database hits in the same request
    if request is not None and hasattr(request, "_cached_effective_permissions"):
        return request._cached_effective_permissions

    if getattr(user, "is_superuser", False):
        perms = {"*"}
        if request is not None:
            request._cached_effective_permissions = perms
        return perms

    now = timezone.now()

    # Query distinct active permission codes through active assignments and roles
    perms = set(
        Permission.objects.filter(
            is_active=True,
            permission_roles__role__is_active=True,
            permission_roles__role__user_assignments__user=user,
            permission_roles__role__user_assignments__is_active=True,
        ).filter(
            models_q_expiry(now, prefix="permission_roles__role")
        ).values_list("code", flat=True).distinct()
    )

    if request is not None:
        request._cached_effective_permissions = perms

    return perms


def has_permission(user, permission_code: str, request=None) -> bool:
    """
    Evaluates whether a user holds a specific permission code.
    Returns True if user is a superuser or possesses the permission.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return False

    effective_perms = get_user_permissions(user, request=request)
    return "*" in effective_perms or permission_code.strip().lower() in effective_perms


def has_role(user, role_code: str) -> bool:
    """
    Checks if a user is actively assigned a specific role code.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return False

    now = timezone.now()
    return UserRoleAssignment.objects.filter(
        user=user,
        role__code=role_code.strip().lower(),
        role__is_active=True,
        is_active=True,
    ).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    ).exists()


@transaction.atomic
def assign_role_to_user(user, role: Role, assigned_by=None, expires_at=None):
    """
    Assigns a role to a user.
    Security rules:
    - Only another Store Owner or superuser can assign the 'store_owner' role.
    - Prevents duplicate active assignments.
    """
    if not role.is_active:
        raise ValidationError(f"Cannot assign inactive role '{role.name}'.")

    # Protection: Assigning Store Owner requires Store Owner or Superuser privileges
    if role.code == STORE_OWNER_ROLE_CODE:
        if assigned_by and not (assigned_by.is_superuser or has_role(assigned_by, STORE_OWNER_ROLE_CODE)):
            raise PermissionDenied("Only an existing Store Owner or platform administrator can assign the Store Owner role.")

    assignment = UserRoleAssignment.objects.filter(user=user, role=role).first()

    if assignment:
        assignment.is_active = True
        assignment.assigned_by = assigned_by
        assignment.expires_at = expires_at
        assignment.save(update_fields=["is_active", "assigned_by", "expires_at", "updated_at"])
    else:
        assignment = UserRoleAssignment.objects.create(
            user=user,
            role=role,
            assigned_by=assigned_by,
            expires_at=expires_at,
            is_active=True,
        )

    return assignment


@transaction.atomic
def remove_role_from_user(user, role: Role, removed_by=None):
    """
    Revokes/deactivates a role from a user.
    Security rules:
    - Protects the Store Owner role: cannot remove the last active Store Owner in the installation.
    - Only a Store Owner or Superuser can revoke the Store Owner role.
    """
    if role.code == STORE_OWNER_ROLE_CODE:
        if removed_by and not (removed_by.is_superuser or has_role(removed_by, STORE_OWNER_ROLE_CODE)):
            raise PermissionDenied("Only a Store Owner or platform administrator can revoke the Store Owner role.")

        # Ensure we don't leave the installation without any active Store Owner
        active_owners_count = UserRoleAssignment.objects.filter(
            role__code=STORE_OWNER_ROLE_CODE,
            is_active=True,
            user__is_active=True,
        ).count()

        if active_owners_count <= 1:
            raise ValidationError("Cannot remove the last active Store Owner of this installation.")

    assignment = UserRoleAssignment.objects.filter(user=user, role=role, is_active=True).first()
    if assignment:
        assignment.is_active = False
        assignment.save(update_fields=["is_active", "updated_at"])
        return True

    return False
