from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import Permission, Role, RolePermission, UserRoleAssignment
from .services import (
    assign_role_to_user, get_user_permissions, get_user_roles,
    remove_role_from_user, replace_role_permissions,
)


User = get_user_model()


# Delegation Tests
class DelegationTests(APITestCase):
    staff_url = "/api/v1/accounts/staff/"

    def setUp(self):
        self.actor = User.objects.create(email="actor@example.org", is_staff=True)
        self.target = User.objects.create(email="target@example.org", is_staff=True)
        self.root = User.objects.create(email="root@example.org", is_staff=True, is_superuser=True)
        self.role = Role.objects.create(name="Operator", code="operator")
        self.access = Role.objects.create(name="Delegate", code="delegate")
        self.assignment = UserRoleAssignment.objects.create(user=self.actor, role=self.access)
        self.client.force_authenticate(self.actor)

    def grant(self, role, code):
        permission, _ = Permission.objects.get_or_create(
            code=code, defaults={"name": code, "module": code.split(".")[0], "action": "view"}
        )
        RolePermission.objects.create(role=role, permission=permission)
        return permission

    def test_staff_flag_alone_is_insufficient(self):
        url = f"{self.staff_url}{self.target.pk}/"
        self.assertEqual(self.client.get(self.staff_url).status_code, 403)
        self.assertEqual(self.client.post(self.staff_url, {}).status_code, 403)
        self.assertEqual(self.client.patch(url, {}).status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.grant(self.access, "accounts.staff.view")
        self.assertEqual(self.client.get(self.staff_url).status_code, 200)
        self.assertEqual(self.client.delete(url).status_code, 403)

    def test_create_rolls_back_without_assignment_permission(self):
        self.grant(self.access, "accounts.staff.create")
        payload = {"email": "new@example.org", "first_name": "New",
                   "password": "Example-Test-Only-785!", "role_codes": [self.role.code]}
        self.assertEqual(self.client.post(self.staff_url, payload, format="json").status_code, 403)
        self.assertFalse(User.objects.filter(email=payload["email"]).exists())
        self.grant(self.access, "authorization.user_role.assign")
        self.assertEqual(self.client.post(self.staff_url, payload, format="json").status_code, 201)

    def test_profile_update_cannot_deactivate_or_promote(self):
        self.grant(self.access, "accounts.staff.update")
        url = f"{self.staff_url}{self.target.pk}/"
        for payload in ({"is_active": False}, {"is_superuser": True}, {"status": "blocked"}):
            self.assertEqual(self.client.patch(url, payload, format="json").status_code, 400)
        for account in (self.root, self.actor):
            result = self.client.patch(f"{self.staff_url}{account.pk}/", {"first_name": "X"})
            self.assertEqual(result.status_code, 403)

    def test_direct_assignment_and_self_promotion_denied(self):
        self.grant(self.access, "authorization.user_role.assign")
        self.grant(self.role, "orders.order.update")
        for target in (self.actor, self.target, self.root):
            with self.assertRaises(PermissionDenied):
                assign_role_to_user(target, self.role, self.actor)
        with self.assertRaises(PermissionDenied):
            assign_role_to_user(self.target, self.role)

    def test_temporary_grant_cannot_become_permanent(self):
        self.grant(self.access, "authorization.user_role.assign")
        self.assignment.expires_at = timezone.now() + timedelta(hours=1)
        self.assignment.save()
        with self.assertRaises(PermissionDenied):
            assign_role_to_user(self.target, self.role, self.actor)
        assign_role_to_user(self.target, self.role, self.actor, timezone.now() + timedelta(minutes=5))

    def test_expiry_and_request_cache_isolate_users(self):
        code = "accounts.staff.view"
        self.grant(self.access, code)
        self.assignment.expires_at = timezone.now() - timedelta(seconds=1)
        self.assignment.save()
        UserRoleAssignment.objects.create(user=self.target, role=self.access)
        request = SimpleNamespace()
        self.assertEqual(get_user_permissions(self.target, request), {code})
        self.assertFalse(get_user_roles(self.actor).exists())
        self.assertEqual(get_user_permissions(self.actor, request), set())

    def test_invalid_replacement_preserves_original(self):
        old = self.grant(self.role, "orders.order.view")
        inactive = self.grant(self.access, "orders.order.update")
        inactive.is_active = False
        inactive.save()
        for codes in ([inactive.code], ["unknown"], [old.code, old.code]):
            with self.assertRaises(ValidationError):
                replace_role_permissions(self.root, self.role.pk, codes)
            self.assertEqual(self.role.role_permissions.get().permission_id, old.pk)

    def test_insert_failure_rolls_back_deletion(self):
        old = self.grant(self.role, "orders.order.view")
        new = self.grant(self.access, "accounts.staff.view")
        with patch.object(RolePermission.objects, "bulk_create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                replace_role_permissions(self.root, self.role.pk, [new.code])
        self.assertEqual(self.role.role_permissions.get().permission_id, old.pk)

    def test_cannot_modify_own_role_or_delegate_missing_permission(self):
        self.grant(self.access, "authorization.role.manage_permissions")
        self.grant(self.role, "orders.order.update")
        with self.assertRaises(PermissionDenied):
            replace_role_permissions(self.actor, self.access.pk, [])
        with self.assertRaises(PermissionDenied):
            replace_role_permissions(self.actor, self.role.pk, ["orders.order.update"])

    def test_system_role_and_last_effective_owner_protected(self):
        owner = Role.objects.create(code="store_owner", name="Owner", is_system_role=True)
        self.grant(self.access, "authorization.user_role.assign")
        with self.assertRaises(PermissionDenied):
            assign_role_to_user(self.target, owner, self.actor)
        with self.assertRaises(PermissionDenied):
            replace_role_permissions(self.root, owner.pk, [])
        assign_role_to_user(self.target, owner, self.root)
        UserRoleAssignment.objects.create(user=self.actor, role=owner, expires_at=timezone.now())
        with self.assertRaises(ValidationError):
            remove_role_from_user(self.target, owner, self.root)
        self.client.force_authenticate(self.root)
        self.assertEqual(self.client.delete(f"{self.staff_url}{self.target.pk}/").status_code, 400)

    def test_staff_patch_requires_explicit_role_removal_permission(self):
        self.grant(self.access, "accounts.staff.update")
        assignment = UserRoleAssignment.objects.create(user=self.target, role=self.role)
        url = f"{self.staff_url}{self.target.pk}/"
        response = self.client.patch(url, {"role_codes": [], "first_name": "Changed"}, format="json")
        self.assertEqual(response.status_code, 403)
        assignment.refresh_from_db()
        self.target.refresh_from_db()
        self.assertTrue(assignment.is_active)
        self.assertNotEqual(self.target.first_name, "Changed")
