"""Targeted PostgreSQL API & security tests for FE-1F Phase 3 Admin Gift Card APIs."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4

from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from core.security.blind_index import IndexPurpose, LookupKeyRing
from gift_cards.admin_services import PERM_GC_MANAGE, PERM_GC_RECONCILE, PERM_GC_VIEW
from gift_cards.codes import generate_gift_card_pin
from gift_cards.models import GiftCardStatus
from gift_cards.services import (
    create_gift_card_purchase,
    issue_gift_card_internal,
    reserve_gift_card_balance,
)
from vendors.models import MembershipRole, Vendor, VendorMembership

ADMIN_URL = "/api/v1/admin/gift-cards/"
_TEST_RING = LookupKeyRing.from_env_spec(
    IndexPurpose.GIFT_CARD_CODE,
    "1:CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=",
    current_version=1,
)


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


# Admin Gift Card Feature Gate Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity constraints")
class AdminGiftCardFeatureGateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        role = _make_role_with_perms("gc_gate_admin", [PERM_GC_VIEW, PERM_GC_MANAGE, PERM_GC_RECONCILE])
        cls.admin = User.objects.create_user(email="gc_adm_gate@admin.test", password=uuid4().hex, status="active")
        UserRoleAssignment.objects.create(user=cls.admin, role=role, is_active=True)

    def test_all_admin_endpoints_return_404_when_disabled(self):
        c = _auth_client(self.admin)
        uid = uuid4()
        self.assertEqual(c.get(ADMIN_URL).status_code, 404)
        self.assertEqual(c.get(f"{ADMIN_URL}stats/").status_code, 404)
        self.assertEqual(c.get(f"{ADMIN_URL}reconciliation/").status_code, 404)
        self.assertEqual(c.get(f"{ADMIN_URL}purchases/").status_code, 404)
        self.assertEqual(c.get(f"{ADMIN_URL}purchases/{uid}/").status_code, 404)
        self.assertEqual(c.get(f"{ADMIN_URL}{uid}/").status_code, 404)
        self.assertEqual(c.get(f"{ADMIN_URL}{uid}/transactions/").status_code, 404)
        self.assertEqual(c.post(f"{ADMIN_URL}{uid}/suspend/", {"reason": "Fraud review"}, format="json").status_code, 404)
        self.assertEqual(c.post(f"{ADMIN_URL}{uid}/reactivate/", {"reason": "Cleared review"}, format="json").status_code, 404)


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity constraints")
@override_settings(
    GIFT_CARDS_ENABLED=True,
    GIFT_CARD_LIVE_PURCHASE_ENABLED=False,
    GIFT_CARD_LIVE_REDEMPTION_ENABLED=False,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
)
# Admin Gift Card API Tests
class AdminGiftCardAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        view_role = _make_role_with_perms("gc_viewer", [PERM_GC_VIEW])
        full_role = _make_role_with_perms("gc_full", [PERM_GC_VIEW, PERM_GC_MANAGE, PERM_GC_RECONCILE])

        cls.viewer = User.objects.create_user(email="gc_view@admin.test", password=uuid4().hex, status="active")
        UserRoleAssignment.objects.create(user=cls.viewer, role=view_role, is_active=True)

        cls.admin = User.objects.create_user(email="gc_full@admin.test", password=uuid4().hex, status="active")
        UserRoleAssignment.objects.create(user=cls.admin, role=full_role, is_active=True)

        cls.superuser = User.objects.create_superuser(email="gc_root@admin.test", password=uuid4().hex)
        cls.customer = User.objects.create_user(email="gc_end@cust.test", password=uuid4().hex, status="active")
        cls.vendor_admin = User.objects.create_user(email="gc_vend@vendor.test", password=uuid4().hex, status="active")
        UserRoleAssignment.objects.create(user=cls.vendor_admin, role=full_role, is_active=True)
        vendor = Vendor.objects.create(store_name="GC Test Vendor", slug="gc-test-vendor", commission_rate=Decimal("10.00"))
        VendorMembership.objects.create(vendor=vendor, user=cls.vendor_admin, role=MembershipRole.OWNER)

        cls.card_inr, cls.code_inr = issue_gift_card_internal(
            currency="INR",
            amount_minor=100000,
            source_id=f"adm-inr-{uuid4().hex}",
            claimed_by=cls.customer,
            pin=generate_gift_card_pin(),
            key_ring=_TEST_RING,
        )
        reserve_gift_card_balance(
            card_id=cls.card_inr.pk,
            customer=cls.customer,
            amount_minor=25000,
            idempotency_key="adm-hold-1",
            require_live_gate=False,
        )
        cls.card_inr.refresh_from_db()

        cls.card_usd, _ = issue_gift_card_internal(
            currency="USD",
            amount_minor=5000,
            source_id=f"adm-usd-{uuid4().hex}",
            original_purchaser=cls.customer,
            expires_at=timezone.now() + timedelta(days=30),
            key_ring=_TEST_RING,
        )
        cls.purchase, _ = create_gift_card_purchase(
            purchaser=cls.customer,
            currency="INR",
            amount_minor=50000,
            idempotency_key="adm-pur-1",
            require_live_gate=False,
        )

    def test_rbac_denies_anon_customer_superuser_vendor_and_unpermitted_admin(self):
        self.assertEqual(APIClient().get(ADMIN_URL).status_code, 401)
        self.assertEqual(_auth_client(self.customer).get(ADMIN_URL).status_code, 403)
        self.assertEqual(_auth_client(self.superuser).get(ADMIN_URL).status_code, 403)
        self.assertEqual(_auth_client(self.vendor_admin).get(ADMIN_URL).status_code, 403)

        viewer = _auth_client(self.viewer)
        self.assertEqual(viewer.get(ADMIN_URL).status_code, 200)
        self.assertEqual(viewer.get(f"{ADMIN_URL}stats/").status_code, 403)
        self.assertEqual(viewer.get(f"{ADMIN_URL}reconciliation/").status_code, 403)
        self.assertEqual(
            viewer.post(f"{ADMIN_URL}{self.card_inr.pk}/suspend/", {"reason": "No manage perm"}, format="json").status_code,
            403,
        )

    def test_list_filters_purchases_and_sensitive_data_protection(self):
        c = _auth_client(self.admin)
        resp = c.get(f"{ADMIN_URL}?currency=INR&page_size=10")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Cache-Control"], "private, no-store")
        self.assertEqual(resp.data["count"], 1)
        row = resp.data["results"][0]
        self.assertEqual(row["id"], str(self.card_inr.pk))
        self.assertTrue(row["masked_code"].startswith("XXXX-XXXX-XXXX-"))
        self.assertTrue(row["has_pin"])
        for forbidden in ("code_blind_index", "code_key_version", "pin_hash", "code"):
            self.assertNotIn(forbidden, row)

        # Search by customer email and last4
        by_email = c.get(f"{ADMIN_URL}?search=gc_end@cust.test")
        self.assertEqual(by_email.data["count"], 2)
        by_cust = c.get(f"{ADMIN_URL}?customer_id={self.customer.pk}&currency=USD")
        self.assertEqual(by_cust.data["count"], 1)

        # Reject unknown / repeated params
        self.assertEqual(c.get(f"{ADMIN_URL}?unknown=1").status_code, 400)
        self.assertEqual(c.get(f"{ADMIN_URL}?currency=INR&currency=USD").status_code, 400)

        # Purchases list & detail
        plist = c.get(f"{ADMIN_URL}purchases/?status=PENDING_PAYMENT")
        self.assertEqual(plist.status_code, 200)
        self.assertEqual(plist.data["count"], 1)
        pdet = c.get(f"{ADMIN_URL}purchases/{self.purchase.pk}/")
        self.assertEqual(pdet.status_code, 200)
        self.assertIsNone(pdet.data["gift_card"])

        # Transactions include audit metadata for admins
        txs = c.get(f"{ADMIN_URL}{self.card_inr.pk}/transactions/")
        self.assertEqual(txs.status_code, 200)
        self.assertEqual(txs.data["count"], 2)
        self.assertIn("source_domain", txs.data["results"][0])

    def test_stats_and_financial_reconciliation_accuracy(self):
        c = _auth_client(self.admin)
        stats = c.get(f"{ADMIN_URL}stats/")
        self.assertEqual(stats.status_code, 200)
        self.assertEqual(stats.data["total_cards"], 2)
        self.assertEqual(stats.data["active_cards"], 2)
        self.assertEqual(stats.data["total_purchases"], 1)
        self.assertEqual(stats.data["pending_payment_purchases"], 1)

        by_curr = {r["currency"]: r for r in stats.data["balances_by_currency"]}
        self.assertEqual(set(by_curr.keys()), {"INR", "USD"})
        self.assertEqual(by_curr["INR"]["available_total_minor"], 75000)
        self.assertEqual(by_curr["INR"]["reserved_total_minor"], 25000)
        self.assertEqual(by_curr["USD"]["available_total_minor"], 5000)

        recon = c.get(f"{ADMIN_URL}reconciliation/")
        self.assertEqual(recon.status_code, 200)
        self.assertTrue(recon.data["all_balanced"])
        self.assertEqual(recon.data["checked_count"], 2)
        self.assertEqual(recon.data["balanced_count"], 2)
        self.assertEqual(recon.data["mismatch_count"], 0)

        mismatches = c.get(f"{ADMIN_URL}reconciliation/?mismatches_only=true")
        self.assertEqual(mismatches.data["count"], 0)

    def test_suspend_reactivate_transitions_and_audit_history(self):
        c = _auth_client(self.admin)

        # Short/missing reason rejected
        self.assertEqual(
            c.post(f"{ADMIN_URL}{self.card_usd.pk}/suspend/", {"reason": "no"}, format="json").status_code,
            400,
        )
        # Suspend succeeds and logs audit entry
        s_resp = c.post(
            f"{ADMIN_URL}{self.card_usd.pk}/suspend/",
            {"reason": "Suspicious purchase pattern investigation."},
            format="json",
        )
        self.assertEqual(s_resp.status_code, 200)
        self.assertEqual(s_resp.data["status"], GiftCardStatus.SUSPENDED)
        self.assertEqual(s_resp.data["audit_history"][0]["action"], "suspend")
        self.assertEqual(s_resp.data["audit_history"][0]["actor_id"], self.admin.pk)

        # Double suspend rejected with 409
        self.assertEqual(
            c.post(f"{ADMIN_URL}{self.card_usd.pk}/suspend/", {"reason": "Duplicate suspend attempt"}, format="json").status_code,
            409,
        )

        # Reactivate succeeds and preserves full audit trail
        r_resp = c.post(
            f"{ADMIN_URL}{self.card_usd.pk}/reactivate/",
            {"reason": "Investigation cleared by risk team."},
            format="json",
        )
        self.assertEqual(r_resp.status_code, 200)
        self.assertEqual(r_resp.data["status"], GiftCardStatus.ACTIVE)
        self.assertEqual([a["action"] for a in r_resp.data["audit_history"]], ["reactivate", "suspend"])

        # Reactivating already-active card rejected with 409
        self.assertEqual(
            c.post(f"{ADMIN_URL}{self.card_usd.pk}/reactivate/", {"reason": "Invalid reactivate"}, format="json").status_code,
            409,
        )
