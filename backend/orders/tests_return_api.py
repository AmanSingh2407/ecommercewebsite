"""Focused HTTP boundaries without a live database, object store or carrier."""
from base64 import b64decode
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.urls import resolve
from rest_framework.test import APIClient

from accounts.models import User
from authorization.management.commands.seed_rbac import MODULE_PERMISSIONS
from core.security.malware import DisabledMalwareScanner
from . import return_access as access
from .return_urls import urlpatterns

CUSTOMER = "/api/v1/orders/marketplace/returns/"
VENDOR = "/api/v1/vendor/returns/"
ADMIN = "/api/v1/admin/returns/"


# Return API Tests
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class ReturnAPITests(SimpleTestCase):
    def setUp(self):
        self.api = APIClient()
        self.user = User(pk=100, email="buyer@example.invalid")
        self.pk = uuid4()
        self.body = {"suborder_id": str(uuid4()), "reason_id": str(uuid4()),
                     "items": [{"order_item_id": str(uuid4()), "quantity": 1}]}

    @override_settings(MARKETPLACE_RETURNS_ENABLED=False)
    def test_authentication_and_feature_gate(self):
        for prefix in (CUSTOMER, VENDOR, ADMIN):
            self.assertEqual(self.api.get(prefix).status_code, 401)
        self.api.force_authenticate(self.user)
        for prefix in (CUSTOMER, VENDOR):
            response = self.api.get(prefix)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.data["error_code"], "marketplace_returns_disabled")
            self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_routes_and_permissions(self):
        codes = [f"{m}.{k}" for m, k, _, _ in MODULE_PERMISSIONS if m == "orders" and k.startswith("return.")]
        self.assertCountEqual(codes, [access.VIEW, access.REVIEW, access.APPROVE, access.REJECT,
                                      access.PICKUP, access.INSPECT, access.EVIDENCE, access.FINANCIAL])
        for route in urlpatterns:
            path = "/api/v1/" + str(route.pattern)
            for key in ("return_id", "shipment_id", "evidence_id"):
                path = path.replace(f"<uuid:{key}>", str(self.pk))
            self.assertEqual(resolve(path).url_name, route.name)
            self.assertFalse(hasattr(route.callback.view_class, "delete"))
        self.assertEqual(resolve("/api/v1/orders/").url_name, "list")

    @override_settings(MARKETPLACE_RETURNS_ENABLED=True)
    def test_reject_protected_fields_duplicate_lines_and_bad_keys(self):
        self.api.force_authenticate(self.user)
        line = self.body["items"][0]
        with patch.object(access, "customer", return_value=self.user):
            for extra in ({"customer_id": 5}, {"refund_amount": 1}, {"items": [line, line]},
                          {"items": [dict(line, approved_quantity=1)]}, {"items": [dict(line, quantity=True)]}):
                response = self.api.post(CUSTOMER, dict(self.body, **extra), format="json", HTTP_IDEMPOTENCY_KEY="x")
                self.assertEqual(response.status_code, 400)
            for key in ("", "x"*129, "one,two"):
                response = self.api.post(CUSTOMER, self.body, format="json", HTTP_IDEMPOTENCY_KEY=key)
                self.assertEqual(response.data["error_code"], "invalid_idempotency_key")
            self.assertEqual(self.api.get(CUSTOMER+"?page_size=51").status_code, 400)
            self.assertEqual(self.api.get(CUSTOMER+"?vendor_id=1").status_code, 400)

    def test_admin_conflicts_and_granular_permission(self):
        self.api.force_authenticate(self.user)
        with patch.object(access.orders, "_require_customer", return_value=self.user):
            self.user.is_superuser = True
            self.assertEqual(self.api.get(ADMIN).status_code, 403)
            self.user.is_superuser = False
            with patch.object(access.orders.VendorMembership.objects, "filter") as memberships:
                memberships.return_value.exists.return_value = True
                self.assertEqual(self.api.get(ADMIN).status_code, 403)
                memberships.return_value.exists.return_value = False
                with patch.object(access.orders, "has_permission", return_value=False) as permission:
                    self.assertEqual(self.api.post(f"{ADMIN}{self.pk}/approve/", {}, format="json").status_code, 403)
                    permission.assert_called_once_with(self.user, access.APPROVE)

    @override_settings(MARKETPLACE_RETURNS_ENABLED=True)
    def test_scanner_unavailable(self):
        self.api.force_authenticate(self.user)
        image = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        data = {"item_id": str(uuid4()), "category": "PRODUCT",
                "file": SimpleUploadedFile("test.png", image, content_type="image/png")}
        with patch.object(access, "customer", return_value=self.user), \
             patch("orders.return_evidence_services._target"), \
             patch("orders.return_evidence_services.transaction.get_autocommit", return_value=True), \
             patch("orders.return_evidence_services.get_malware_scanner", return_value=DisabledMalwareScanner()), \
             patch("orders.return_evidence_services.get_private_storage_backend") as storage:
            response = self.api.post(f"{CUSTOMER}{self.pk}/evidence/", data, format="multipart")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.data["error_code"], "evidence_scanner_unavailable")
            storage.assert_not_called()
