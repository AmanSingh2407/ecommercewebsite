import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


# RBAC Role Definitions
class Role(models.Model):
    """
    Dynamic Role Model.
    Represents a functional or business role in the white-label e-commerce system.
    Supports system roles (built-in, protected) and custom user-defined roles.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Unique identifier for the role."
    )

    name = models.CharField(
        max_length=100,
        help_text="Human-readable name of the role (e.g. Store Owner, Catalog Manager)."
    )

    code = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
        help_text="Unique machine-readable identifier (e.g. store_owner, catalog_manager)."
    )

    description = models.TextField(
        blank=True,
        help_text="Detailed description of role responsibilities."
    )

    is_system_role = models.BooleanField(
        default=False,
        db_index=True,
        help_text="System-defined roles are protected and cannot be deleted."
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Inactive roles cannot be used for authorization."
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Role"
        verbose_name_plural = "Roles"
        ordering = ["name"]
        indexes = [
            models.Index(fields=["code", "is_active"], name="role_code_active_idx"),
        ]

    def __str__(self):
        return f"{self.name} ({self.code})"

    # Model Validation
    def clean(self):
        super().clean()
        if self.code:
            self.code = self.code.strip().lower()

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        if self.is_system_role:
            raise ValidationError(f"System role '{self.name}' ({self.code}) cannot be deleted.")
        super().delete(*args, **kwargs)


# RBAC Permission Catalog
class Permission(models.Model):
    """
    Granular Permission Model.
    Defines discrete capabilities across modules and actions.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Unique identifier for the permission."
    )

    name = models.CharField(
        max_length=150,
        help_text="Human-readable permission title (e.g. Create Products)."
    )

    code = models.CharField(
        max_length=100,
        unique=True,
        db_index=True,
        help_text="Unique permission code formatted as '<module>.<action>' or '<module>.<resource>.<action>'."
    )

    description = models.TextField(
        blank=True,
        help_text="Explanation of what this permission grants."
    )

    module = models.CharField(
        max_length=50,
        db_index=True,
        help_text="Functional module (e.g. catalog, orders, store, inventory, authorization)."
    )

    action = models.CharField(
        max_length=50,
        db_index=True,
        help_text="Operation type (e.g. view, create, update, delete, manage, export)."
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Inactive permissions are bypassed and will not authorize access."
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Permission"
        verbose_name_plural = "Permissions"
        ordering = ["module", "action", "code"]
        indexes = [
            models.Index(fields=["code", "is_active"], name="perm_code_active_idx"),
            models.Index(fields=["module", "action"], name="perm_module_action_idx"),
        ]

    def __str__(self):
        return f"{self.name} [{self.code}]"

    # Model Validation
    def clean(self):
        super().clean()
        if self.code:
            self.code = self.code.strip().lower()
        if self.module:
            self.module = self.module.strip().lower()
        if self.action:
            self.action = self.action.strip().lower()


# Role-to-Permission Mappings
class RolePermission(models.Model):
    """
    Mapping between Roles and Permissions.
    Assigns specific permissions to a role.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    role = models.ForeignKey(
        Role,
        on_delete=models.CASCADE,
        related_name="role_permissions",
        help_text="Role receiving the permission."
    )

    permission = models.ForeignKey(
        Permission,
        on_delete=models.CASCADE,
        related_name="permission_roles",
        help_text="Permission granted to the role."
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Role Permission"
        verbose_name_plural = "Role Permissions"
        constraints = [
            models.UniqueConstraint(
                fields=["role", "permission"],
                name="unique_role_permission"
            )
        ]

    def __str__(self):
        return f"{self.role.code} -> {self.permission.code}"


# User-to-Role Assignments
class UserRoleAssignment(models.Model):
    """
    User-to-Role Assignment.
    Supports multiple active roles per user, optional expiry dates,
    and audit tracking of who assigned the role.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="role_assignments",
        help_text="User receiving the role."
    )

    role = models.ForeignKey(
        Role,
        on_delete=models.CASCADE,
        related_name="user_assignments",
        help_text="Role assigned to the user."
    )

    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Whether this role assignment is currently active."
    )

    assigned_at = models.DateTimeField(auto_now_add=True)

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="granted_role_assignments",
        help_text="Administrator who granted this role."
    )

    expires_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Optional expiration timestamp for time-limited roles."
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "User Role Assignment"
        verbose_name_plural = "User Role Assignments"
        ordering = ["-assigned_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "role"],
                condition=Q(is_active=True),
                name="unique_active_user_role_assignment"
            )
        ]
        indexes = [
            models.Index(fields=["user", "is_active"], name="user_role_user_active_idx"),
        ]

    def __str__(self):
        return f"{self.user} -> {self.role.code} (Active: {self.is_active})"

    @property
    def is_expired(self) -> bool:
        """Determines if the assignment has expired."""
        if self.expires_at and self.expires_at <= timezone.now():
            return True
        return False

    @property
    def is_effective(self) -> bool:
        """Returns True if assignment is active, not expired, and role is active."""
        return (
            self.is_active
            and not self.is_expired
            and self.role.is_active
        )
