"""Focused PostgreSQL tests for SPA-6 Seller Store Profile & Public Storefront."""

from __future__ import annotations

from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4

from django.db import connection
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from vendors.models import Vendor, VendorEvent, VendorStatus, VendorStatusHistory
from vendors.services import add_vendor_staff, register_vendor


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity constraints")
@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
)
# Store Profile Tests
class StoreProfileTests(TestCase):
    url = "/api/v1/vendor/store-profile/"

    @classmethod
    def setUpTestData(cls):
        cls.owner1 = User.objects.create_user(email="sp_o1@example.invalid", password=uuid4().hex, status="active")
        cls.owner2 = User.objects.create_user(email="sp_o2@example.invalid", password=uuid4().hex, status="active")
        cls.staff1 = User.objects.create_user(email="sp_s1@example.invalid", password=uuid4().hex, status="active")
        cls.v1 = register_vendor(user=cls.owner1, store_name="Craft One", slug="craft-one", commission_rate=Decimal("10.00")).vendor
        cls.v2 = register_vendor(user=cls.owner2, store_name="Craft Two", slug="craft-two", commission_rate=Decimal("10.00")).vendor
        add_vendor_staff(actor=cls.owner1, vendor_id=cls.v1.pk, staff_user=cls.staff1)
        with connection.cursor() as cur:
            cur.execute("UPDATE vendors_vendor SET status='ACTIVE' WHERE id IN (%s, %s)", [cls.v1.pk, cls.v2.pk])

    def _client(self, user):
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(user)))
        return api

    def test_owner_retrieve_update_audit_and_staff_denial(self):
        # Unauthenticated rejected
        self.assertEqual(APIClient().get(self.url).status_code, 401)
        # STAFF denied
        self.assertEqual(self._client(self.staff1).get(self.url).status_code, 403)
        self.assertEqual(self._client(self.staff1).patch(self.url, {"store_description": "x"}, format="json").status_code, 403)

        api1 = self._client(self.owner1)
        get_r = api1.get(self.url)
        self.assertEqual(get_r.status_code, 200)
        self.assertEqual(get_r["Cache-Control"], "private, no-store")
        self.assertEqual(get_r.json()["allowed_actions"], ["update_profile"])
        self.assertFalse(get_r.json()["media"]["logo_upload_enabled"])
        self.assertNotIn("commission_rate", get_r.json())

        payload = {
            "store_name": "Craft One Studio",
            "store_description": "Handmade goods",
            "public_email": "Hello@Example.invalid",
            "public_phone": "+91 9876543210",
            "website_url": "https://example.com",
            "public_address": {"city": "Bengaluru", "state": "Karnataka", "postal_code": "560001", "country": "IN"},
            "social_links": {"instagram": "https://instagram.com/example"},
        }
        pat = api1.patch(self.url, payload, format="json")
        self.assertEqual(pat.status_code, 200, pat.content)
        data = pat.json()
        self.assertEqual(data["public_email"], "hello@example.invalid")
        self.assertEqual(data["store_name"], "Craft One Studio")
        self.assertTrue(
            VendorStatusHistory.objects.filter(
                vendor_id=self.v1.pk, event=VendorEvent.STORE_PROFILE_UPDATED, actor_id=self.owner1.pk,
            ).exists()
        )
        # Cross-vendor isolation: owner2 only ever sees Craft Two
        v2_data = self._client(self.owner2).get(self.url).json()
        self.assertEqual(v2_data["slug"], "craft-two")

    def test_protected_fields_and_invalid_inputs_rejected(self):
        api1 = self._client(self.owner1)
        for bad in (
            {"slug": "hacked"},
            {"commission_rate": "0.00"},
            {"status": "ACTIVE"},
            {"vendor_id": str(self.v2.pk)},
            {"pan": "ABCDE1234F"},
            {"gstin": "29ABCDE1234F1Z5"},
            {"logo": "http://evil"},
            {"website_url": "http://insecure.example.com"},
            {"website_url": "javascript:alert(1)"},
            {"public_email": "not-an-email"},
            {"public_phone": "abc"},
            {"store_description": "<script>alert(1)</script>"},
            {"social_links": {"instagram": "https://evil.example.com/fake"}},
            {"social_links": {"tiktok": "https://tiktok.com/@x"}},
            {"public_address": {"country": "ZZ"}},
        ):
            r = api1.patch(self.url, bad, format="json")
            self.assertEqual(r.status_code, 400, f"{bad} -> {r.status_code} {r.content}")

    def test_suspended_vendor_and_public_storefront_gates(self):
        pub_url = "/api/v1/catalog/marketplace/stores/craft-one/"
        # Public route disabled by default
        self.assertEqual(APIClient().get(pub_url).status_code, 404)
        with override_settings(MARKETPLACE_PUBLIC_CATALOG_ENABLED=True):
            pub = APIClient().get(pub_url)
            self.assertEqual(pub.status_code, 200)
            pjson = pub.json()
            self.assertEqual(pjson["slug"], "craft-one")
            for hidden in ("id", "vendor_id", "commission_rate", "status", "kyc_state"):
                self.assertNotIn(hidden, pjson)

        with connection.cursor() as cur:
            cur.execute("UPDATE vendors_vendor SET status=%s WHERE id=%s", [VendorStatus.SUSPENDED, self.v1.pk])
        api1 = self._client(self.owner1)
        self.assertEqual(api1.get(self.url).json()["allowed_actions"], [])
        self.assertEqual(api1.patch(self.url, {"store_description": "nope"}, format="json").status_code, 403)
        with override_settings(MARKETPLACE_PUBLIC_CATALOG_ENABLED=True):
            self.assertEqual(APIClient().get(pub_url).status_code, 404)
