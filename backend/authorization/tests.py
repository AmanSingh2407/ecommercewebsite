import unittest
from unittest.mock import MagicMock, patch
from datetime import timedelta
import django
django.setup()

from django.core.exceptions import ValidationError, PermissionDenied
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from authorization.models import Role, Permission, RolePermission, UserRoleAssignment
from authorization.permissions import HasDynamicPermission, HasAnyRole, IsStoreOwner
from authorization.services import (
    has_permission,
    has_role,
    get_user_roles,
    get_user_permissions,
    assign_role_to_user,
    remove_role_from_user,
    STORE_OWNER_ROLE_CODE,
)


from django.contrib.auth.models import AnonymousUser
from django.contrib.auth import get_user_model

User = get_user_model()


class RoleModelUnitTestCase(SimpleTestCase):
    """
    Tests for Role model validation and system role deletion protection.
    """

    def test_role_instantiation(self):
        role = Role(name="Catalog Manager", code="catalog_manager", is_system_role=True)
        self.assertEqual(str(role), "Catalog Manager (catalog_manager)")
        self.assertTrue(role.is_system_role)
        self.assertTrue(role.is_active)

    def test_system_role_deletion_protection(self):
        role = Role(name="Store Owner", code="store_owner", is_system_role=True)
        with self.assertRaises(ValidationError) as ctx:
            role.delete()
        self.assertIn("cannot be deleted", str(ctx.exception))

    def test_code_lowercase_sanitization(self):
        role = Role(name="Test Role", code="  TEST_ROLE  ")
        role.clean()
        self.assertEqual(role.code, "test_role")


class PermissionModelUnitTestCase(SimpleTestCase):
    """
    Tests for Permission model formatting and representation.
    """

    def test_permission_instantiation(self):
        perm = Permission(
            name="Create Product",
            code="catalog.product.create",
            module="catalog",
            action="create",
        )
        self.assertEqual(str(perm), "Create Product [catalog.product.create]")
        self.assertEqual(perm.module, "catalog")
        self.assertEqual(perm.action, "create")

    def test_permission_clean_sanitization(self):
        perm = Permission(
            name="Test Perm",
            code="  CATALOG.PRODUCT.VIEW  ",
            module="  CATALOG  ",
            action="  VIEW  ",
        )
        perm.clean()
        self.assertEqual(perm.code, "catalog.product.view")
        self.assertEqual(perm.module, "catalog")
        self.assertEqual(perm.action, "view")


class UserRoleAssignmentUnitTestCase(SimpleTestCase):
    """
    Tests for UserRoleAssignment expiration and effectiveness properties.
    """

    def setUp(self):
        self.mock_user = User(id=1, email="staff@example.com")
        self.mock_role = Role(name="Product Manager", code="product_manager", is_active=True)

    def test_assignment_not_expired(self):
        future = timezone.now() + timedelta(days=1)
        assignment = UserRoleAssignment(
            user=self.mock_user,
            role=self.mock_role,
            is_active=True,
            expires_at=future,
        )
        self.assertFalse(assignment.is_expired)
        self.assertTrue(assignment.is_effective)

    def test_assignment_expired(self):
        past = timezone.now() - timedelta(days=1)
        assignment = UserRoleAssignment(
            user=self.mock_user,
            role=self.mock_role,
            is_active=True,
            expires_at=past,
        )
        self.assertTrue(assignment.is_expired)
        self.assertFalse(assignment.is_effective)

    def test_assignment_with_inactive_role(self):
        self.mock_role.is_active = False
        assignment = UserRoleAssignment(
            user=self.mock_user,
            role=self.mock_role,
            is_active=True,
            expires_at=None,
        )
        self.assertFalse(assignment.is_effective)


class RBACSecurityServicesTestCase(SimpleTestCase):
    """
    Tests for authorization services, Store Owner protections, and permission checks.
    """

    def setUp(self):
        self.user = User(id=2, email="user@example.com", is_active=True, is_superuser=False)

    def test_superuser_has_all_permissions(self):
        self.user.is_superuser = True
        self.assertTrue(has_permission(self.user, "any.arbitrary.permission"))

    def test_unauthenticated_user_denied(self):
        anon = AnonymousUser()
        self.assertFalse(has_permission(anon, "catalog.product.view"))

    def test_inactive_user_denied(self):
        self.user.is_active = False
        self.assertFalse(has_permission(self.user, "catalog.product.view"))

    @patch.object(django.db.connection, "ensure_connection", MagicMock())
    @patch.object(django.db.connection, "get_autocommit", MagicMock(return_value=True))
    @patch.object(django.db.connection, "set_autocommit", MagicMock())
    def test_assign_inactive_role_rejected(self):
        inactive_role = Role(name="Deprecated Role", code="deprecated", is_active=False)
        with self.assertRaises(ValidationError) as ctx:
            assign_role_to_user(self.user, inactive_role)
        self.assertIn("Cannot assign inactive role", str(ctx.exception))

    @patch.object(django.db.connection, "ensure_connection", MagicMock())
    @patch.object(django.db.connection, "get_autocommit", MagicMock(return_value=True))
    @patch.object(django.db.connection, "set_autocommit", MagicMock())
    def test_assign_store_owner_requires_privileged_assigner(self):
        owner_role = Role(name="Store Owner", code=STORE_OWNER_ROLE_CODE, is_active=True)
        ordinary_staff = User(id=3, email="staff@example.com", is_active=True, is_superuser=False)

        with patch("authorization.services.has_role", return_value=False):
            with self.assertRaises(PermissionDenied) as ctx:
                assign_role_to_user(self.user, owner_role, assigned_by=ordinary_staff)
            self.assertIn("Only an existing Store Owner or platform administrator", str(ctx.exception))

    @patch.object(django.db.connection, "ensure_connection", MagicMock())
    @patch.object(django.db.connection, "get_autocommit", MagicMock(return_value=True))
    @patch.object(django.db.connection, "set_autocommit", MagicMock())
    def test_remove_last_store_owner_rejected(self):
        owner_role = Role(name="Store Owner", code=STORE_OWNER_ROLE_CODE, is_active=True)
        caller = User(id=4, email="super@example.com", is_active=True, is_superuser=True)

        with patch("authorization.services.UserRoleAssignment.objects.filter") as mock_filter:
            # Simulate only 1 active store owner exists
            mock_filter.return_value.count.return_value = 1
            with self.assertRaises(ValidationError) as ctx:
                remove_role_from_user(self.user, owner_role, removed_by=caller)
            self.assertIn("Cannot remove the last active Store Owner", str(ctx.exception))


class DRFPermissionClassesTestCase(SimpleTestCase):
    """
    Tests for HasDynamicPermission, HasAnyRole, and IsStoreOwner DRF permission classes.
    """

    def setUp(self):
        self.request = MagicMock()
        self.view = MagicMock()
        self.user = MagicMock()
        self.request.user = self.user

    def test_has_dynamic_permission_denies_anonymous(self):
        self.user.is_authenticated = False
        perm_class = HasDynamicPermission.with_perm("catalog.product.view")()
        self.assertFalse(perm_class.has_permission(self.request, self.view))

    def test_has_dynamic_permission_allows_authorized_user(self):
        self.user.is_authenticated = True
        self.user.is_active = True
        self.user.is_superuser = False

        perm_class = HasDynamicPermission.with_perm("catalog.product.create")()
        with patch("authorization.permissions.has_permission", return_value=True):
            self.assertTrue(perm_class.has_permission(self.request, self.view))

    def test_has_any_role_allows_matching_role(self):
        self.user.is_authenticated = True
        self.user.is_active = True
        self.user.is_superuser = False

        perm_class = HasAnyRole.with_roles("store_owner", "store_admin")()
        with patch("authorization.permissions.has_role", side_effect=lambda u, r: r == "store_admin"):
            self.assertTrue(perm_class.has_permission(self.request, self.view))

    def test_is_store_owner_perm(self):
        self.user.is_authenticated = True
        self.user.is_active = True
        self.user.is_superuser = False

        perm_class = IsStoreOwner()
        with patch("authorization.permissions.has_role", return_value=True):
            self.assertTrue(perm_class.has_permission(self.request, self.view))

        with patch("authorization.permissions.has_role", return_value=False):
            self.assertFalse(perm_class.has_permission(self.request, self.view))


class RoleAssignmentExpiryDBTestCase(TestCase):
    """
    Database-backed integration tests for role and permission expiry logic:
    - Active role assignment with no expiry
    - Active role assignment with future expiry
    - Expired role assignment
    - Inactive assignment
    - Inactive role
    - Non-existent role
    - get_user_roles() filtering correctness
    - get_user_permissions() filtering correctness
    """

    def setUp(self):
        self.user = User.objects.create_user(
            email="staff_test@example.com",
            password="TestPassword123!",
            is_active=True,
        )
        self.role = Role.objects.create(
            name="Product Manager",
            code="product_manager",
            is_active=True,
        )
        self.perm = Permission.objects.create(
            name="Create Products",
            code="catalog.product.create",
            module="catalog",
            action="create",
            is_active=True,
        )
        RolePermission.objects.create(role=self.role, permission=self.perm)

    def test_has_role_active_no_expiry(self):
        """Active role assignment with no expiry timestamp returns True."""
        UserRoleAssignment.objects.create(
            user=self.user,
            role=self.role,
            is_active=True,
            expires_at=None,
        )
        self.assertTrue(has_role(self.user, "product_manager"))
        self.assertIn(self.role, get_user_roles(self.user))
        self.assertIn("catalog.product.create", get_user_permissions(self.user))

    def test_has_role_active_future_expiry(self):
        """Active role assignment with future expiry timestamp returns True."""
        future = timezone.now() + timedelta(days=7)
        UserRoleAssignment.objects.create(
            user=self.user,
            role=self.role,
            is_active=True,
            expires_at=future,
        )
        self.assertTrue(has_role(self.user, "product_manager"))
        self.assertIn(self.role, get_user_roles(self.user))
        self.assertIn("catalog.product.create", get_user_permissions(self.user))

    def test_has_role_expired_returns_false(self):
        """Expired role assignment returns False."""
        past = timezone.now() - timedelta(days=1)
        UserRoleAssignment.objects.create(
            user=self.user,
            role=self.role,
            is_active=True,
            expires_at=past,
        )
        self.assertFalse(has_role(self.user, "product_manager"))
        self.assertNotIn(self.role, get_user_roles(self.user))
        self.assertNotIn("catalog.product.create", get_user_permissions(self.user))

    def test_has_role_inactive_assignment_returns_false(self):
        """Inactive role assignment returns False even if not expired."""
        UserRoleAssignment.objects.create(
            user=self.user,
            role=self.role,
            is_active=False,
            expires_at=None,
        )
        self.assertFalse(has_role(self.user, "product_manager"))
        self.assertNotIn(self.role, get_user_roles(self.user))
        self.assertNotIn("catalog.product.create", get_user_permissions(self.user))

    def test_has_role_inactive_role_returns_false(self):
        """Active assignment for an inactive role returns False."""
        self.role.is_active = False
        self.role.save(update_fields=["is_active"])

        UserRoleAssignment.objects.create(
            user=self.user,
            role=self.role,
            is_active=True,
            expires_at=None,
        )
        self.assertFalse(has_role(self.user, "product_manager"))
        self.assertNotIn(self.role, get_user_roles(self.user))
        self.assertNotIn("catalog.product.create", get_user_permissions(self.user))

    def test_has_role_non_existent_role_returns_false(self):
        """Checking a non-existent role code returns False."""
        self.assertFalse(has_role(self.user, "non_existent_role"))

    def test_has_role_case_insensitive_and_trimmed(self):
        """Role code lookup handles whitespace and mixed case cleanly."""
        UserRoleAssignment.objects.create(
            user=self.user,
            role=self.role,
            is_active=True,
            expires_at=None,
        )
        self.assertTrue(has_role(self.user, "  PRODUCT_MANAGER  "))
