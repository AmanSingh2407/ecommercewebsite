"""Focused MV-1F.6A DRF API tests on PostgreSQL 16.16 (zero external calls)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.db import connection, connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User
from vendors.models import MembershipRole, SellerAgreement, Vendor, VendorMembership
from vendors.services import register_vendor


# Vendor Onboarding API Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity migrations")
@override_settings(VENDOR_DEFAULT_COMMISSION_RATE="10.00")
class VendorOnboardingAPITests(TransactionTestCase):
    def setUp(self):
        self.owner_a = User.objects.create_user(email="api_oa@example.invalid", password="StrongPassword!123", status="active")
        self.owner_b = User.objects.create_user(email="api_ob@example.invalid", password="StrongPassword!123", status="active")
        self.staff_1 = User.objects.create_user(email="api_s1@example.invalid", password="StrongPassword!123", status="active")
        self.inactive = User.objects.create_user(email="api_in@example.invalid", password="StrongPassword!123", status="inactive")

        self.client_anon = APIClient()
        self.client_a = APIClient()
        self.client_a.force_authenticate(user=self.owner_a)
        self.client_b = APIClient()
        self.client_b.force_authenticate(user=self.owner_b)
        self.client_s1 = APIClient()
        self.client_s1.force_authenticate(user=self.staff_1)
        self.client_inactive = APIClient()
        self.client_inactive.force_authenticate(user=self.inactive)

    def test_registration_auth_commission_policy_idempotency_and_conflicts(self):
        # Unauthenticated rejected.
        self.assertEqual(
            self.client_anon.post("/api/v1/vendors/register/", {"store_name": "Anon Store"}, format="json").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        # Inactive user rejected.
        self.assertEqual(
            self.client_inactive.post("/api/v1/vendors/register/", {"store_name": "Inactive Store"}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        # Client-supplied commission_rate rejected (400).
        resp_inj = self.client_a.post(
            "/api/v1/vendors/register/",
            {"store_name": "Evil Store", "commission_rate": "0.01"},
            format="json",
        )
        self.assertEqual(resp_inj.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("unexpected_fields", resp_inj.data)

        # Missing commission policy fails closed (503).
        with override_settings(VENDOR_DEFAULT_COMMISSION_RATE=""):
            resp_503 = self.client_a.post(
                "/api/v1/vendors/register/",
                {"store_name": "No Policy Store"},
                format="json",
            )
            self.assertEqual(resp_503.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

        # Successful idempotent registration (201 then 200 on replay).
        idem = str(uuid4())
        r1 = self.client_a.post(
            "/api/v1/vendors/register/",
            {"store_name": "  MindManthan Crafts  ", "slug": "  MindManthan-Crafts  "},
            format="json",
            HTTP_IDEMPOTENCY_KEY=idem,
        )
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r1.data["vendor"]["status"], "PENDING")
        self.assertEqual(r1.data["vendor"]["commission_rate"], "10.00")
        self.assertEqual(r1.data["vendor"]["slug"], "mindmanthan-crafts")
        self.assertEqual(r1.data["membership"]["role"], MembershipRole.OWNER)
        self.assertFalse(r1.data["was_duplicate"])

        r2 = self.client_a.post(
            "/api/v1/vendors/register/",
            {"store_name": "MindManthan Crafts", "slug": "mindmanthan-crafts"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=idem,
        )
        self.assertEqual(r2.status_code, status.HTTP_200_OK)
        self.assertTrue(r2.data["was_duplicate"])
        self.assertEqual(r2.data["vendor"]["id"], r1.data["vendor"]["id"])

        # Duplicate registration with new key -> 409.
        r_dup = self.client_a.post("/api/v1/vendors/register/", {"store_name": "Second"}, format="json")
        self.assertEqual(r_dup.status_code, status.HTTP_409_CONFLICT)

        # Duplicate slug by another user -> 409.
        r_slug = self.client_b.post(
            "/api/v1/vendors/register/",
            {"store_name": "Copy", "slug": "mindmanthan-crafts"},
            format="json",
        )
        self.assertEqual(r_slug.status_code, status.HTTP_409_CONFLICT)

    def test_profile_membership_cross_vendor_and_pii_exclusion(self):
        ra = self.client_a.post("/api/v1/vendors/register/", {"store_name": "Vendor A", "slug": "api-va"}, format="json")
        rb = self.client_b.post("/api/v1/vendors/register/", {"store_name": "Vendor B", "slug": "api-vb"}, format="json")
        self.assertEqual(ra.status_code, status.HTTP_201_CREATED)
        self.assertEqual(rb.status_code, status.HTTP_201_CREATED)
        owner_a_mem_id = ra.data["membership"]["id"]

        # Profile GET/PATCH & protected field rejection.
        g = self.client_a.get("/api/v1/vendors/me/")
        self.assertEqual(g.status_code, status.HTTP_200_OK)
        self.assertEqual(g.data["store_name"], "Vendor A")

        p_bad = self.client_a.patch("/api/v1/vendors/me/", {"commission_rate": "0.00"}, format="json")
        self.assertEqual(p_bad.status_code, status.HTTP_400_BAD_REQUEST)
        p_ok = self.client_a.patch("/api/v1/vendors/me/", {"store_name": "Vendor A Renamed"}, format="json")
        self.assertEqual(p_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(p_ok.data["store_name"], "Vendor A Renamed")

        # Add staff (owner-only; rejects client-supplied role; excludes PII!).
        s_bad_role = self.client_a.post("/api/v1/vendors/members/", {"user_id": self.staff_1.pk, "role": "OWNER"}, format="json")
        self.assertEqual(s_bad_role.status_code, status.HTTP_400_BAD_REQUEST)

        # Non-existent target user returns generic 400 (no enumeration).
        s_missing = self.client_a.post("/api/v1/vendors/members/", {"user_id": 999999}, format="json")
        self.assertEqual(s_missing.status_code, status.HTTP_400_BAD_REQUEST)

        s_ok = self.client_a.post("/api/v1/vendors/members/", {"user_id": self.staff_1.pk}, format="json")
        self.assertEqual(s_ok.status_code, status.HTTP_201_CREATED)
        self.assertEqual(s_ok.data["role"], MembershipRole.STAFF)
        self.assertNotIn("email", s_ok.data)
        self.assertNotIn("phone", s_ok.data)
        staff_mem_id = s_ok.data["id"]

        # Staff can GET /me/ and /eligibility/ and /onboarding-progress/, CANNOT PATCH /me/ or list/add members.
        self.assertEqual(self.client_s1.get("/api/v1/vendors/me/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client_s1.get("/api/v1/vendors/eligibility/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client_s1.get("/api/v1/vendors/onboarding-progress/").status_code, status.HTTP_200_OK)
        self.assertEqual(self.client_s1.patch("/api/v1/vendors/me/", {"store_name": "Nope"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client_s1.get("/api/v1/vendors/members/").status_code, status.HTTP_403_FORBIDDEN)

        # Paginated member list (owner-only).
        mlist = self.client_a.get("/api/v1/vendors/members/")
        self.assertEqual(mlist.status_code, status.HTTP_200_OK)
        self.assertEqual(mlist.data["count"], 2)

        # Last-owner protection & cross-vendor revoke denial.
        self.assertEqual(
            self.client_a.post(f"/api/v1/vendors/members/{owner_a_mem_id}/revoke/", {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client_b.post(f"/api/v1/vendors/members/{staff_mem_id}/revoke/", {}, format="json").status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Owner revokes staff -> staff immediately loses access.
        rv = self.client_a.post(f"/api/v1/vendors/members/{staff_mem_id}/revoke/", {"reason_code": "STAFF_EXIT"}, format="json")
        self.assertEqual(rv.status_code, status.HTTP_200_OK)
        self.assertFalse(rv.data["is_active"])
        self.assertEqual(self.client_s1.get("/api/v1/vendors/me/").status_code, status.HTTP_403_FORBIDDEN)

    def test_agreements_and_concurrent_registration(self):
        # No active agreement -> 404.
        self.assertEqual(self.client_a.get("/api/v1/vendors/agreements/current/").status_code, status.HTTP_404_NOT_FOUND)

        # Register owner_a via API, seed active agreement (use past effective_at via raw insert for test clock).
        ra = self.client_a.post("/api/v1/vendors/register/", {"store_name": "Ag Store", "slug": "ag-store-api"}, format="json")
        self.assertEqual(ra.status_code, status.HTTP_201_CREATED)
        ag_id = uuid4()
        past = timezone.now() - timedelta(minutes=1)
        with connection.cursor() as c:
            c.execute(
                "INSERT INTO public.vendors_selleragreement (id, created_at, updated_at, version, object_ref, digest, effective_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                [ag_id, past, past, "v1.0-api", f"agr_{uuid4().hex}", "d" * 64, past],
            )

        # Current agreement excludes internal object_ref!
        cur = self.client_a.get("/api/v1/vendors/agreements/current/")
        self.assertEqual(cur.status_code, status.HTTP_200_OK)
        self.assertEqual(cur.data["version"], "v1.0-api")
        self.assertNotIn("object_ref", cur.data)

        st_before = self.client_a.get("/api/v1/vendors/agreements/status/")
        self.assertFalse(st_before.data["accepted"])

        acc = self.client_a.post("/api/v1/vendors/agreements/accept/", {"agreement_version": "v1.0-api"}, format="json")
        self.assertEqual(acc.status_code, status.HTTP_201_CREATED)
        self.assertEqual(acc.data["agreement_version"], "v1.0-api")

        dup = self.client_a.post("/api/v1/vendors/agreements/accept/", {"agreement_version": "v1.0-api"}, format="json")
        self.assertEqual(dup.status_code, status.HTTP_409_CONFLICT)

        st_after = self.client_a.get("/api/v1/vendors/agreements/status/")
        self.assertTrue(st_after.data["accepted"])

        # Concurrent registration race for owner_b -> 1x 201, 3x 409.
        bar = Barrier(4)
        def race_reg(idx):
            try:
                cli = APIClient()
                cli.force_authenticate(user=self.owner_b)
                bar.wait(timeout=10)
                return cli.post("/api/v1/vendors/register/", {"store_name": f"Race {idx}", "slug": f"race-api-{idx}"}, format="json").status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=4) as pool:
            codes = list(pool.map(race_reg, range(4)))
        self.assertEqual(codes.count(status.HTTP_201_CREATED), 1, codes)
        self.assertEqual(codes.count(status.HTTP_409_CONFLICT), 3, codes)
