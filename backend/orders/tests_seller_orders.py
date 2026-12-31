"""SPA-1 seller boundary checks without persistent database fixtures."""
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from django.urls import resolve
from rest_framework.test import APIClient

from accounts.models import User
from orders.marketplace_serializers import SellerOrderFilters
from orders.marketplace_views import _serialize_vendor_suborder_summary
from orders.models import Order, VendorSubOrder


@override_settings(
    MARKETPLACE_PUBLIC_CATALOG_ENABLED=True, MARKETPLACE_CART_ENABLED=True,
    MARKETPLACE_CHECKOUT_ENABLED=True, MARKETPLACE_ORDERS_ENABLED=True,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
# Seller Orders Tests
class SellerOrdersTests(SimpleTestCase):
    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(User(pk=5))
        self.base = "/api/v1/vendor/orders/"
        self.detail = self.base + str(uuid4()) + "/"
        self.owner = SimpleNamespace(role="OWNER", vendor_id=uuid4())

    def test_routes(self):
        for resource, actions in (
            ("orders", ["items", "history", "cancel", "transition"]),
            ("shipments", ["tracking", "assign-tracking", "ready", "cancel", "transition"]),
        ):
            base = f"/api/v1/vendor/{resource}/"
            detail = base + str(uuid4()) + "/"
            for path in [base, detail, *(detail + action + "/" for action in actions)]:
                self.assertTrue(resolve(path).url_name)

    @patch("orders.marketplace_permissions.get_current_vendor_membership")
    def test_access_and_protected_fields(self, membership):
        membership.return_value = SimpleNamespace(role="STAFF")
        self.assertEqual(self.api.get(self.base).status_code, 403)
        membership.return_value = self.owner
        with override_settings(MARKETPLACE_CHECKOUT_ENABLED=False):
            response = self.api.get(self.base)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(self.api.get(self.base, {"vendor_id": "1"}).status_code, 400)
        response = self.api.post(self.detail + "cancel/", {"reason": "test", "vendor_id": "1"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_filters(self):
        for query in ({"page_size": 51}, {"page": 0}, {"ordering": "order__grand_total"},
                      {"warehouse_id": "x"}, {"date_from": "2026-02-30"}, {"status": "x"},
                      {"payment_status": "x"}, {"date_from": "2026-02-03", "date_to": "2026-02-01"}):
            self.assertFalse(SellerOrderFilters(data=query).is_valid(), query)
        self.assertTrue(SellerOrderFilters(data={"payment_status": "PARTIALLY_REFUNDED",
                                                  "status": "CANCELLED", "ordering": "-grand_total"}).is_valid())

    def test_actions_and_amount_scope(self):
        parent = Order(payment_status="PENDING", grand_total=900)
        sub = VendorSubOrder(order=parent, status="PENDING", grand_total=100)
        sub.vendor_state, sub.blocked, sub.recipient = "ACTIVE", False, "Example"
        sub.line_count, sub.units, sub.allocated, sub.captured = 1, 2, 0, False
        result = _serialize_vendor_suborder_summary(sub)
        self.assertEqual(result["grand_total"], 100)
        self.assertEqual(result["allowed_actions"], ["cancel"])
        self.assertNotIn("order_id", result)
        for sub.vendor_state, sub.blocked, parent.payment_status in (
            ("SUSPENDED", False, "PENDING"), ("ACTIVE", True, "PENDING"),
            ("ACTIVE", False, "PARTIALLY_REFUNDED"),
        ):
            self.assertEqual(_serialize_vendor_suborder_summary(sub)["allowed_actions"], [])
        parent.payment_method, parent.payment_status, sub.captured = "ONLINE", "PAID", True
        parent.status = sub.status = "CONFIRMED"
        with override_settings(MARKETPLACE_PAYMENTS_ENABLED=True, MARKETPLACE_SHIPPING_ENABLED=True,
                               MARKETPLACE_FULFILLMENT_ENABLED=True):
            self.assertEqual(_serialize_vendor_suborder_summary(sub)["allowed_actions"], ["create_shipment"])
            sub.allocated = 2
            self.assertEqual(_serialize_vendor_suborder_summary(sub)["allowed_actions"], [])
