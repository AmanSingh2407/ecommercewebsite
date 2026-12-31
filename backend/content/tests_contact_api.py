"""Targeted PostgreSQL API and security tests for FE-1D Contact Us & Admin Inquiries."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from content.contact_services import PERM_CONTACT_MANAGE, PERM_CONTACT_VIEW
from content.models import (
    ContactMessage,
    ContactMessageStatus,
    ContactMessageStatusHistory,
    ContactNotificationStatus,
)
from vendors.models import MembershipRole, Vendor, VendorMembership

PUBLIC_URL = "/api/v1/contact/"
ADMIN_URL = "/api/v1/admin/contact-messages/"


def _make_role_with_perms(code: str, perm_codes: list[str]) -> Role:
    role, _ = Role.objects.get_or_create(
        code=code,
        defaults={"name": code.replace("_", " ").title(), "is_system_role": False, "is_active": True},
    )
    for perm_code in perm_codes:
        module, action = perm_code.split(".", 1)
        perm, _ = Permission.objects.get_or_create(
            code=perm_code,
            defaults={"name": perm_code, "module": module, "action": action, "is_active": True},
        )
        RolePermission.objects.get_or_create(role=role, permission=perm)
    return role


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


# Contact Us And Admin Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity constraints")
class ContactUsAndAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.view_role = _make_role_with_perms("contact_viewer", [PERM_CONTACT_VIEW])
        cls.manage_role = _make_role_with_perms(
            "contact_manager", [PERM_CONTACT_VIEW, PERM_CONTACT_MANAGE]
        )

        cls.admin_viewer = User.objects.create_user(
            email="cnt_viewer@admin.test", password=uuid4().hex, status="active", first_name="View"
        )
        UserRoleAssignment.objects.create(user=cls.admin_viewer, role=cls.view_role, is_active=True)

        cls.admin_manager = User.objects.create_user(
            email="cnt_manager@admin.test", password=uuid4().hex, status="active", first_name="Manage"
        )
        UserRoleAssignment.objects.create(user=cls.admin_manager, role=cls.manage_role, is_active=True)

        cls.superuser = User.objects.create_superuser(
            email="cnt_super@admin.test", password=uuid4().hex, first_name="Root"
        )
        cls.customer = User.objects.create_user(
            email="cnt_cust@example.test", password=uuid4().hex, status="active", first_name="Asha"
        )
        cls.vendor_admin = User.objects.create_user(
            email="cnt_vadmin@vendor.test", password=uuid4().hex, status="active", first_name="Vendor"
        )
        UserRoleAssignment.objects.create(user=cls.vendor_admin, role=cls.manage_role, is_active=True)
        vendor = Vendor.objects.create(
            store_name="Contact Test Store",
            slug="contact-test-store",
            commission_rate=Decimal("10.00"),
        )
        VendorMembership.objects.create(vendor=vendor, user=cls.vendor_admin, role=MembershipRole.OWNER)

    def setUp(self):
        cache.clear()

    def _valid_payload(self, **overrides):
        base = {
            "full_name": "Rohan Mehta",
            "email": "Rohan@Example.com",
            "phone": "+91 98765-43210",
            "subject": "Bulk order inquiry",
            "message": "Hello, I would like to inquire about wholesale availability.",
        }
        base.update(overrides)
        return base

    def test_public_submit_anon_and_auth_and_no_public_read(self):
        anon = APIClient()
        # No public read API
        self.assertEqual(anon.get(PUBLIC_URL).status_code, 405)

        r1 = anon.post(PUBLIC_URL, self._valid_payload(), format="json")
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r1["Cache-Control"], "private, no-store")
        self.assertTrue(r1.data["reference_code"].startswith("CNT-"))
        self.assertEqual(r1.data["status"], ContactMessageStatus.NEW)
        self.assertFalse(r1.data["notification_queued"])
        self.assertNotIn("email", r1.data)
        self.assertTrue(r1.data["message"].startswith("Your inquiry"))
        self.assertNotIn("id", r1.data)

        stored1 = ContactMessage.objects.get(reference_code=r1.data["reference_code"])
        self.assertEqual(stored1.email, "rohan@example.com")
        self.assertIsNone(stored1.submitted_by_id)
        self.assertEqual(stored1.notification_status, ContactNotificationStatus.DISABLED)

        # Authenticated submission attributes submitted_by
        cust_client = _auth_client(self.customer)
        r2 = cust_client.post(
            PUBLIC_URL,
            self._valid_payload(subject="Order support follow-up"),
            format="json",
        )
        self.assertEqual(r2.status_code, 201)
        stored2 = ContactMessage.objects.get(reference_code=r2.data["reference_code"])
        self.assertEqual(stored2.submitted_by_id, self.customer.pk)

    @override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
    def test_validation_injection_xss_honeypot_duplicate_and_throttling(self):
        client = APIClient()

        # Email header injection (CRLF)
        self.assertEqual(
            client.post(
                PUBLIC_URL,
                self._valid_payload(subject="Hello\r\nBcc: attacker@evil.test"),
                format="json",
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                PUBLIC_URL,
                self._valid_payload(email="a@b.com\nBcc: x@y.com"),
                format="json",
            ).status_code,
            400,
        )
        # HTML / script markup rejected
        xss_resp = client.post(
            PUBLIC_URL,
            self._valid_payload(message="Click <script>alert(1)</script> right now!"),
            format="json",
        )
        self.assertEqual(xss_resp.status_code, 400)
        self.assertEqual(xss_resp.data["error_code"], "unsafe_content")

        # Honeypot spam rejection
        spam_resp = client.post(
            PUBLIC_URL,
            self._valid_payload(website="http://spam.invalid"),
            format="json",
        )
        self.assertEqual(spam_resp.status_code, 400)
        self.assertEqual(spam_resp.data["error_code"], "spam_detected")

        # Invalid phone & unexpected field
        self.assertEqual(
            client.post(PUBLIC_URL, self._valid_payload(phone="call-me-now"), format="json").status_code,
            400,
        )
        self.assertEqual(
            client.post(PUBLIC_URL, self._valid_payload(status="CLOSED"), format="json").status_code,
            400,
        )

        # Duplicate submission protection within 10 minutes
        payload = self._valid_payload(subject="Unique duplicate test")
        first = client.post(PUBLIC_URL, payload, format="json")
        self.assertEqual(first.status_code, 201)
        dup = client.post(PUBLIC_URL, payload, format="json")
        self.assertEqual(dup.status_code, 409)
        self.assertEqual(dup.data["error_code"], "duplicate_submission")

    @override_settings(
        CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "cnt-throttle"}},
    )
    def test_public_submission_throttling_returns_429(self):
        cache.clear()
        client = APIClient()
        for idx in range(5):
            resp = client.post(
                PUBLIC_URL,
                self._valid_payload(subject=f"Burst inquiry {idx}"),
                format="json",
            )
            self.assertEqual(resp.status_code, 201, f"Request {idx + 1} should pass throttle")
        blocked = client.post(
            PUBLIC_URL,
            self._valid_payload(subject="Burst inquiry over limit"),
            format="json",
        )
        self.assertEqual(blocked.status_code, 429)

    def test_admin_rbac_list_stats_detail_transitions_and_audit_immutability(self):
        # Seed 2 inquiries
        pub = APIClient()
        r1 = pub.post(PUBLIC_URL, self._valid_payload(subject="First inquiry"), format="json")
        r2 = pub.post(
            PUBLIC_URL,
            self._valid_payload(email="meera@example.com", full_name="Meera Iyer", subject="Partnership query"),
            format="json",
        )
        msg1 = ContactMessage.objects.get(reference_code=r1.data["reference_code"])
        msg2 = ContactMessage.objects.get(reference_code=r2.data["reference_code"])
        ContactMessage.objects.filter(pk=msg2.pk).update(created_at=timezone.now() - timedelta(days=45))

        # RBAC checks
        self.assertEqual(pub.get(ADMIN_URL).status_code, 401)
        self.assertEqual(_auth_client(self.customer).get(ADMIN_URL).status_code, 403)
        self.assertEqual(_auth_client(self.superuser).get(ADMIN_URL).status_code, 403)
        self.assertEqual(_auth_client(self.vendor_admin).get(ADMIN_URL).status_code, 403)

        viewer = _auth_client(self.admin_viewer)
        self.assertEqual(viewer.get(ADMIN_URL).status_code, 200)
        self.assertEqual(
            viewer.patch(f"{ADMIN_URL}{msg1.pk}/status/", {"status": "IN_PROGRESS"}, format="json").status_code,
            403,
        )

        # List, search, filter, stats
        listed = viewer.get(f"{ADMIN_URL}?search=Partnership")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.data["count"], 1)
        self.assertEqual(listed.data["results"][0]["reference_code"], msg2.reference_code)

        self.assertEqual(viewer.get(f"{ADMIN_URL}?unknown=1").status_code, 400)
        self.assertEqual(viewer.get(f"{ADMIN_URL}?status=NEW&status=CLOSED").status_code, 400)

        stats = viewer.get(f"{ADMIN_URL}stats/")
        self.assertEqual(stats.status_code, 200)
        self.assertEqual(stats.data["total_messages"], 2)
        self.assertEqual(stats.data["new_messages"], 2)
        self.assertEqual(stats.data["period_submissions"]["count"], 1)

        # Status transitions & immutable audit history
        mgr = _auth_client(self.admin_manager)
        p1 = mgr.patch(
            f"{ADMIN_URL}{msg1.pk}/status/",
            {"status": "IN_PROGRESS", "note": "Assigned to onboarding team."},
            format="json",
        )
        self.assertEqual(p1.status_code, 200)
        self.assertEqual(p1.data["status"], "IN_PROGRESS")
        self.assertEqual(p1.data["last_handled_by_id"], self.admin_manager.pk)

        p2 = mgr.patch(
            f"{ADMIN_URL}{msg1.pk}/status/",
            {"status": "RESOLVED", "note": "Sent wholesale brochure."},
            format="json",
        )
        self.assertEqual(p2.status_code, 200)
        self.assertIsNotNone(p2.data["resolved_at"])

        p3 = mgr.patch(
            f"{ADMIN_URL}{msg1.pk}/status/",
            {"status": "CLOSED", "note": "No further action needed."},
            format="json",
        )
        self.assertEqual(p3.status_code, 200)
        self.assertIsNotNone(p3.data["closed_at"])
        self.assertEqual(len(p3.data["status_history"]), 4)  # initial NEW + 3 transitions

        # CLOSED is terminal
        bad = mgr.patch(
            f"{ADMIN_URL}{msg1.pk}/status/",
            {"status": "IN_PROGRESS", "note": "Reopen attempt."},
            format="json",
        )
        self.assertEqual(bad.status_code, 409)
        self.assertEqual(bad.data["error_code"], "invalid_status_transition")

        # Audit history rows are immutable at model level
        hist = ContactMessageStatusHistory.objects.filter(contact_message=msg1).first()
        hist.note = "Tampered"
        with self.assertRaises(ValidationError):
            hist.save()
        with self.assertRaises(ValidationError):
            hist.delete()
