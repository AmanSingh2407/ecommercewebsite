"""Focused PostgreSQL tests for SPA-7 Seller Notification Preferences."""

from __future__ import annotations

from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4

from django.db import connection
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from vendors.models import VendorEvent, VendorNotificationPreference, VendorStatus, VendorStatusHistory
from vendors.notification_preference_services import evaluate_notification_preference
from vendors.services import add_vendor_staff, register_vendor


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity constraints")
@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
)
# Notification Preference Tests
class NotificationPreferenceTests(TestCase):
    url = "/api/v1/vendor/notification-preferences/"

    @classmethod
    def setUpTestData(cls):
        cls.owner1 = User.objects.create_user(email="np_o1@example.invalid", password=uuid4().hex, status="active")
        cls.owner2 = User.objects.create_user(email="np_o2@example.invalid", password=uuid4().hex, status="active")
        cls.staff1 = User.objects.create_user(email="np_s1@example.invalid", password=uuid4().hex, status="active")
        cls.v1 = register_vendor(user=cls.owner1, store_name="Notif One", slug="notif-one", commission_rate=Decimal("10.00")).vendor
        cls.v2 = register_vendor(user=cls.owner2, store_name="Notif Two", slug="notif-two", commission_rate=Decimal("10.00")).vendor
        add_vendor_staff(actor=cls.owner1, vendor_id=cls.v1.pk, staff_user=cls.staff1)
        with connection.cursor() as cur:
            cur.execute("UPDATE vendors_vendor SET status='ACTIVE' WHERE id IN (%s, %s)", [cls.v1.pk, cls.v2.pk])

    def _client(self, user):
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(user)))
        return api

    def test_get_defaults_no_writes_and_staff_denial(self):
        self.assertEqual(APIClient().get(self.url).status_code, 401)
        self.assertEqual(self._client(self.staff1).get(self.url).status_code, 403)
        self.assertEqual(
            self._client(self.staff1).patch(self.url, {"preferences": [{"category": "NEW_ORDER", "channel": "EMAIL", "enabled": False}]}, format="json").status_code,
            403,
        )

        r = self._client(self.owner1).get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Cache-Control"], "private, no-store")
        # GET must never create preference rows
        self.assertEqual(VendorNotificationPreference.objects.count(), 0)
        data = r.json()
        self.assertFalse(data["delivery_dispatch_integrated"])
        prefs = {(p["category"], p["channel"]): p for p in data["preferences"]}
        # Promotional opt-out by default; security mandatory & locked
        self.assertFalse(prefs[("MARKETING_ANNOUNCEMENT", "EMAIL")]["enabled"])
        self.assertTrue(prefs[("SECURITY_ALERT", "EMAIL")]["mandatory"])
        self.assertFalse(prefs[("SECURITY_ALERT", "EMAIL")]["editable"])
        self.assertEqual(data["allowed_actions"], ["update_preferences"])

    def test_atomic_bulk_update_idempotency_audit_and_isolation(self):
        api1 = self._client(self.owner1)
        payload = {
            "preferences": [
                {"category": "NEW_ORDER", "channel": "EMAIL", "enabled": False},
                {"category": "MARKETING_ANNOUNCEMENT", "channel": "EMAIL", "enabled": True},
            ]
        }
        r1 = api1.patch(self.url, payload, format="json")
        self.assertEqual(r1.status_code, 200, r1.content)
        self.assertEqual(VendorNotificationPreference.objects.filter(vendor=self.v1).count(), 2)
        self.assertEqual(
            VendorStatusHistory.objects.filter(vendor=self.v1, event=VendorEvent.NOTIFICATION_PREFERENCES_UPDATED).count(),
            1,
        )
        # Identical repeat does NOT create duplicate rows or redundant audit event
        r2 = api1.patch(self.url, payload, format="json")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(VendorNotificationPreference.objects.filter(vendor=self.v1).count(), 2)
        self.assertEqual(
            VendorStatusHistory.objects.filter(vendor=self.v1, event=VendorEvent.NOTIFICATION_PREFERENCES_UPDATED).count(),
            1,
        )
        # Cross-vendor isolation: owner2 unaffected
        self.assertEqual(VendorNotificationPreference.objects.filter(vendor=self.v2).count(), 0)
        # Evaluator respects saved opt-out & NEVER suppresses mandatory security alert
        self.assertFalse(evaluate_notification_preference(vendor_id=self.v1.pk, category="NEW_ORDER", channel="EMAIL"))
        self.assertTrue(evaluate_notification_preference(vendor_id=self.v1.pk, category="SECURITY_ALERT", channel="EMAIL"))

        # Atomic rollback on mixed valid + invalid entry
        bad_bulk = {
            "preferences": [
                {"category": "CUSTOMER_REVIEW", "channel": "EMAIL", "enabled": False},
                {"category": "SECURITY_ALERT", "channel": "EMAIL", "enabled": False},
            ]
        }
        self.assertEqual(api1.patch(self.url, bad_bulk, format="json").status_code, 400)
        self.assertFalse(
            VendorNotificationPreference.objects.filter(vendor=self.v1, category="CUSTOMER_REVIEW").exists()
        )

    def test_validation_rejections_and_suspended_vendor(self):
        api1 = self._client(self.owner1)
        for bad in (
            {"preferences": []},
            {"preferences": [{"category": "UNKNOWN", "channel": "EMAIL", "enabled": True}]},
            {"preferences": [{"category": "NEW_ORDER", "channel": "PIGEON", "enabled": True}]},
            {"preferences": [{"category": "NEW_ORDER", "channel": "PUSH", "enabled": True}]},
            {"preferences": [{"category": "NEW_ORDER", "channel": "WHATSAPP", "enabled": True}]},
            {"preferences": [{"category": "NEW_ORDER", "channel": "IN_APP", "enabled": True}]},
            {"preferences": [{"category": "SETTLEMENT_UPDATE", "channel": "EMAIL", "enabled": True}]},
            {"preferences": [{"category": "SECURITY_ALERT", "channel": "EMAIL", "enabled": False}]},
            {"preferences": [{"category": "KYC_UPDATE", "channel": "EMAIL", "enabled": False}]},
            {"preferences": [{"category": "NEW_ORDER", "channel": "EMAIL", "enabled": "yes"}]},
            {"preferences": [{"category": "NEW_ORDER", "channel": "EMAIL", "enabled": 1}]},
            {"preferences": [
                {"category": "NEW_ORDER", "channel": "EMAIL", "enabled": True},
                {"category": "NEW_ORDER", "channel": "EMAIL", "enabled": False},
            ]},
            {"vendor_id": str(self.v2.pk), "preferences": [{"category": "NEW_ORDER", "channel": "EMAIL", "enabled": True}]},
        ):
            r = api1.patch(self.url, bad, format="json")
            self.assertEqual(r.status_code, 400, f"{bad} -> {r.status_code} {r.content}")

        with connection.cursor() as cur:
            cur.execute("UPDATE vendors_vendor SET status=%s WHERE id=%s", [VendorStatus.SUSPENDED, self.v1.pk])
        self.assertEqual(api1.get(self.url).json()["allowed_actions"], [])
        self.assertEqual(
            api1.patch(self.url, {"preferences": [{"category": "NEW_ORDER", "channel": "EMAIL", "enabled": True}]}, format="json").status_code,
            403,
        )
