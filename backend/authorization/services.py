from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Role, Permission, RolePermission, UserRoleAssignment


STORE_OWNER_ROLE_CODE = "store_owner"


# Get User Roles
def get_user_roles(user):
    """
    Retrieves all currently effective Role instances for the given user.
    Filters out inactive assignments, expired assignments, and inactive roles.
    """
    if not user or not user.is_authenticated or not user.is_active or user.status != user.AccountStatus.ACTIVE:
        return Role.objects.none()

    now = timezone.now()
    return Role.objects.filter(
        models_q_expiry(now),
        is_active=True,
        user_assignments__user=user,
        user_assignments__is_active=True,
    ).distinct()


# Models Q Expiry
def models_q_expiry(now, prefix=""):
    p = f"{prefix}__" if prefix else ""
    return Q(**{f"{p}user_assignments__expires_at__isnull": True}) | Q(**{f"{p}user_assignments__expires_at__gt": now})


# Effective User Permission Resolution
def get_user_permissions(user, request=None) -> set[str]:
    """
    Aggregates all effective permission codes for a user across all assigned active roles.
    Superusers automatically receive wildcard access ('*').
    Caches the result on the HTTP request instance if provided.
    """
    if not user or not user.is_authenticated or not user.is_active or user.status != user.AccountStatus.ACTIVE:
        return set()

    # Request-level cache to eliminate duplicate database hits in the same request
    if request is not None and getattr(request, "_permission_user_id", None) == user.pk and user.pk is not None:
        return set(request._cached_effective_permissions)

    if getattr(user, "is_superuser", False):
        perms = {"*"}
        if request is not None:
            request._cached_effective_permissions = frozenset(perms)
            request._permission_user_id = user.pk
        return perms

    now = timezone.now()

    # Query distinct active permission codes through active assignments and roles
    perms = set(
        Permission.objects.filter(
            models_q_expiry(now, prefix="permission_roles__role"),
            is_active=True,
            permission_roles__role__is_active=True,
            permission_roles__role__user_assignments__user=user,
            permission_roles__role__user_assignments__is_active=True,
        ).values_list("code", flat=True).distinct()
    )

    if request is not None:
        request._cached_effective_permissions = frozenset(perms)
        request._permission_user_id = user.pk
    return perms


# Dynamic RBAC Permission Check
def has_permission(user, permission_code: str, request=None) -> bool:
    """
    Evaluates whether a user holds a specific permission code.
    Returns True if user is a superuser or possesses the permission.
    """
    if not user or not user.is_authenticated or not user.is_active or user.status != user.AccountStatus.ACTIVE:
        return False

    effective_perms = get_user_permissions(user, request=request)
    return user.is_superuser or permission_code.strip().lower() in effective_perms


# Has Role
def has_role(user, role_code: str) -> bool:
    """
    Checks if a user is actively assigned a specific role code.
    """
    if not user or not user.is_authenticated or not user.is_active or user.status != user.AccountStatus.ACTIVE:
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


# Lock Access
def lock_access(actor, action, target=None):
    """Within atomic(), serialize administrative writes in role then user PK order."""
    if not actor or not actor.pk:
        raise PermissionDenied("An authorized actor is required.")
    roles = {r.pk: r for r in Role.objects.select_for_update().order_by("pk")}
    ids = {actor.pk}
    if target is not None:
        ids.add(target.pk)
    users = {u.pk: u for u in get_user_model().objects.select_for_update().filter(
        pk__in=ids
    ).order_by("pk")}
    actor = users.get(actor.pk)
    if not actor or not has_permission(actor, action):
        raise PermissionDenied("Insufficient privileges.")
    if target is not None:
        target = users.get(target.pk)
        if not target:
            raise ValidationError("Account no longer exists.")
        if not actor.is_superuser:
            if (actor.pk == target.pk or target.is_superuser or target.groups.exists()
                    or target.user_permissions.exists()):
                raise PermissionDenied("Protected account.")
            for role in Role.objects.filter(user_assignments__user=target, user_assignments__is_active=True):
                check_scope(actor, role)
    return actor, target, roles


# Check Scope
def check_scope(actor, role, codes=(), *, grant=None, until=None):
    """Only durable authority can grant permanent access or edit role definitions."""
    if not role:
        raise ValidationError("Unknown role.")
    if actor.is_superuser:
        return
    if role.is_system_role or role.code == STORE_OWNER_ROLE_CODE:
        raise PermissionDenied("Protected system role.")
    required = set(codes) | set(role.role_permissions.values_list("permission__code", flat=True))
    if any(code.startswith(("authorization.", "accounts.staff.")) for code in required):
        raise PermissionDenied("Administrative privileges require a superuser.")
    if grant:
        required.add(grant)
    expiry = Q(expires_at__isnull=True)
    if until:
        expiry |= Q(expires_at__gte=until)
    assignments = actor.role_assignments.filter(expiry, is_active=True, role__is_active=True)
    available = Permission.objects.filter(
        is_active=True, permission_roles__role_id__in=assignments.values("role_id")
    ).values_list("code", flat=True)
    if not required.issubset(available):
        raise PermissionDenied("Role exceeds your delegation scope.")


# Locked Custom Role
def locked_custom_role(actor, role_id, action):
    actor, _, roles = lock_access(actor, action)
    role = roles.get(role_id)
    if not role:
        raise ValidationError("Unknown role.")
    if role.is_system_role or role.code == STORE_OWNER_ROLE_CODE:
        raise PermissionDenied("System role definitions are protected.")
    if not actor.is_superuser and role.user_assignments.filter(is_active=True).exists():
        raise PermissionDenied("Only superusers can modify assigned roles.")
    check_scope(actor, role)
    return actor, role


# Replace Role Permissions
@transaction.atomic
def replace_role_permissions(actor, role_id, codes):
    action = "authorization.role.manage_permissions"
    actor, role = locked_custom_role(actor, role_id, action)
    normalized = {code.strip().lower() for code in codes}
    permissions = list(Permission.objects.select_for_update().filter(
        code__in=normalized, is_active=True
    ).order_by("pk"))
    if len(permissions) != len(codes) or "*" in normalized:
        raise ValidationError("Unknown, duplicate or inactive permission.")
    check_scope(actor, role, normalized, grant=action)
    RolePermission.objects.filter(role=role).delete()
    RolePermission.objects.bulk_create([
        RolePermission(role=role, permission=permission) for permission in permissions
    ])
    return role


# Protect Last Owner
def protect_last_owner(user):
    if has_role(user, STORE_OWNER_ROLE_CODE) and not UserRoleAssignment.objects.filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()),
        role__code=STORE_OWNER_ROLE_CODE, role__is_active=True, is_active=True,
        user__is_active=True, user__status=user.AccountStatus.ACTIVE,
    ).exclude(user=user).exists():
        raise ValidationError("Cannot remove the last active Store Owner.")


# Assign Role To User
@transaction.atomic
def assign_role_to_user(user, role: Role, assigned_by=None, expires_at=None):
    if not role.is_active:
        raise ValidationError("Cannot assign inactive role.")
    action = "authorization.user_role.assign"
    actor, user, roles = lock_access(assigned_by, action, user)
    role = roles.get(role.pk)
    if not role or not role.is_active or not user.is_active or user.status != user.AccountStatus.ACTIVE:
        raise ValidationError("An active account and role are required.")
    if expires_at and (expires_at <= timezone.now() or role.code == STORE_OWNER_ROLE_CODE):
        raise ValidationError("Invalid assignment expiry.")
    check_scope(actor, role, grant=action, until=expires_at)
    assignment, _ = UserRoleAssignment.objects.update_or_create(
        user=user, role=role, is_active=True,
        defaults={"assigned_by": actor, "expires_at": expires_at},
    )
    return assignment


# Remove Role From User
@transaction.atomic
def remove_role_from_user(user, role: Role, removed_by=None):
    actor, user, roles = lock_access(removed_by, "authorization.user_role.remove", user)
    role = roles.get(role.pk)
    check_scope(actor, role)
    if role.code == STORE_OWNER_ROLE_CODE:
        protect_last_owner(user)
    return bool(UserRoleAssignment.objects.filter(user=user, role=role, is_active=True).update(
        is_active=False, updated_at=timezone.now()
    ))
