"""Focused PostgreSQL tests for SPA-9 Seller Profile Picture Management."""

from __future__ import annotations

from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4

from django.db import connection
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from vendors.models import VendorStatus
from vendors.services import add_vendor_staff, register_vendor, revoke_vendor_staff


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL")
@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
    PRIVATE_STORAGE_BACKEND="",
    AV_SCANNER_ENABLED=False,
    AV_SCANNER_BACKEND="disabled",
)
# Seller Profile Picture Tests
class SellerProfilePictureTests(TestCase):
    vendor_url = "/api/v1/vendor/profile-picture/"
    account_url = "/api/v1/accounts/profile/"
    store_profile_url = "/api/v1/vendor/store-profile/"

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            email="pp_owner@example.invalid",
            password=uuid4().hex,
            first_name="Owner",
            last_name="One",
            status="active",
        )
        cls.staff = User.objects.create_user(
            email="pp_staff@example.invalid",
            password=uuid4().hex,
            first_name="Staff",
            last_name="Member",
            status="active",
        )
        cls.revoked_staff = User.objects.create_user(
            email="pp_revoked@example.invalid",
            password=uuid4().hex,
            first_name="Former",
            last_name="Staff",
            status="active",
        )
        cls.customer = User.objects.create_user(
            email="pp_customer@example.invalid",
            password=uuid4().hex,
            first_name="Plain",
            last_name="Customer",
            status="active",
        )
        cls.vendor = register_vendor(
            user=cls.owner,
            store_name="Avatar Test Store",
            slug="avatar-test-store",
            commission_rate=Decimal("10.00"),
        ).vendor
        add_vendor_staff(actor=cls.owner, vendor_id=cls.vendor.pk, staff_user=cls.staff)
        revoked_m = add_vendor_staff(actor=cls.owner, vendor_id=cls.vendor.pk, staff_user=cls.revoked_staff)
        revoke_vendor_staff(
            actor=cls.owner,
            vendor_id=cls.vendor.pk,
            membership_id=revoked_m.pk,
            reason_code="LEFT_TEAM",
        )
        with connection.cursor() as cur:
            cur.execute("UPDATE vendors_vendor SET status='ACTIVE' WHERE id=%s", [cls.vendor.pk])

    def _client(self, user):
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(user)))
        return api

    def test_auth_membership_and_staff_access(self):
        self.assertEqual(APIClient().get(self.vendor_url).status_code, 401)
        self.assertEqual(self._client(self.customer).get(self.vendor_url).status_code, 403)
        self.assertEqual(self._client(self.revoked_staff).get(self.vendor_url).status_code, 403)

        # Both active OWNER and active STAFF can read their own personal profile picture status
        for user in (self.owner, self.staff):
            r = self._client(user).get(self.vendor_url)
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual(r["Cache-Control"], "private, no-store")
            data = r.json()
            self.assertEqual(data["scope"], "ACCOUNT")
            self.assertIsNone(data["profile_picture_url"])
            self.assertFalse(data["has_profile_picture"])
            self.assertEqual(data["default_avatar_mode"], "initials")
            self.assertFalse(data["upload_enabled"])
            self.assertFalse(data["remove_enabled"])
            self.assertEqual(data["allowed_actions"], [])
            self.assertEqual(data["unavailable_reason"], "secure_media_storage_unconfigured")
            self.assertIn("private_storage_unconfigured", data["infrastructure_blockers"])
            self.assertIn("malware_scanner_disabled", data["infrastructure_blockers"])
            self.assertIn("approved_public_image_storage_missing", data["infrastructure_blockers"])
            self.assertIn("image_sanitization_pipeline_missing", data["infrastructure_blockers"])
            self.assertEqual(data["allowed_content_types"], [])
            self.assertIsNone(data["max_bytes"])

        # Suspended vendor does not block personal account profile picture metadata
        with connection.cursor() as cur:
            cur.execute("UPDATE vendors_vendor SET status=%s WHERE id=%s", [VendorStatus.SUSPENDED, self.vendor.pk])
        self.assertEqual(self._client(self.owner).get(self.vendor_url).status_code, 200)

    def test_query_param_rejection_and_no_upload_routes(self):
        api = self._client(self.owner)
        for params in (
            {"user_id": str(self.customer.pk)},
            {"vendor_id": str(self.vendor.pk)},
            {"profile_picture_url": "https://evil.example/a.png"},
        ):
            r = api.get(self.vendor_url, params)
            self.assertEqual(r.status_code, 400, f"{params} -> {r.status_code}")

        # Upload/replacement/removal routes are intentionally not exposed
        self.assertEqual(api.post(self.vendor_url, {}, format="json").status_code, 405)
        self.assertEqual(api.patch(self.vendor_url, {}, format="json").status_code, 405)
        self.assertEqual(api.put(self.vendor_url, {}, format="json").status_code, 405)
        self.assertEqual(api.delete(self.vendor_url).status_code, 405)

    def test_account_profile_integration_and_store_separation(self):
        cust_api = self._client(self.customer)
        r = cust_api.get(self.account_url)
        self.assertEqual(r.status_code, 200, r.content)
        data = r.json()
        self.assertEqual(data["email"], self.customer.email)
        self.assertIn("profile_picture", data)
        self.assertEqual(data["profile_picture"]["scope"], "ACCOUNT")
        self.assertFalse(data["profile_picture"]["upload_enabled"])
        self.assertFalse(data["profile_picture"]["remove_enabled"])

        # Existing PATCH behavior preserved; read-only/unapproved fields cannot mutate avatar metadata
        r_patch = cust_api.patch(
            self.account_url,
            {
                "first_name": "UpdatedName",
                "profile_picture_url": "https://evil.example/avatar.png",
                "profile_picture": {"upload_enabled": True, "profile_picture_url": "https://evil.example/x.png"},
            },
            format="json",
        )
        self.assertEqual(r_patch.status_code, 200, r_patch.content)
        patched = r_patch.json()
        self.assertEqual(patched["first_name"], "UpdatedName")
        self.assertIsNone(patched["profile_picture"]["profile_picture_url"])
        self.assertFalse(patched["profile_picture"]["upload_enabled"])

        # Storefront branding media status remains completely separate
        store = self._client(self.owner).get(self.store_profile_url)
        self.assertEqual(store.status_code, 200)
        self.assertFalse(store.json()["media"]["logo_upload_enabled"])
        self.assertFalse(store.json()["media"]["banner_upload_enabled"])
