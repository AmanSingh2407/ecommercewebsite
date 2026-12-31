from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core.cache.backends.locmem import LocMemCache
from django.db import OperationalError
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework.throttling import SimpleRateThrottle, ScopedRateThrottle
from rest_framework_simplejwt.tokens import AccessToken

from cart import services as cart
from inventory.models import StockReservation
from . import services
from .models import Order
from .tests import Fixtures


# Customer Orders API
class CustomerOrdersAPI(Fixtures, APITestCase):
    root = "/api/v1/orders/"

    def setUp(self):
        super().setUp()
        # Each test uses its own local rate-limit store, never a shared application cache.
        throttles = patch.object(SimpleRateThrottle, "cache", LocMemCache(str(uuid4()), {}))
        throttles.start()
        self.addCleanup(throttles.stop)
        self.login_as(self.customer)
        self.payload = {k: str(v) if k == "shipping_method_id" else v
                        for k, v in self.params.items() if k != "user"}

    def login_as(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")

    def submit(self, **changes):
        return self.client.post(self.root, {**self.payload, **changes}, format="json")

    def url(self, order):
        return f"{self.root}{order.pk}/"

    def test_all_routes_require_jwt_and_active_account(self):
        url = f"{self.root}{uuid4()}/"
        self.client.credentials()
        for response in (self.client.get(self.root), self.submit(), self.client.get(url),
                         self.client.post(url + "cancel/"), self.client.get(url + "history/")):
            self.assertEqual(response.status_code, 401)
            self.assertIn("error_code", response.data)
        self.customer.locked_until = timezone.now() + timedelta(hours=1)
        self.customer.save()
        self.login_as(self.customer)
        self.assertEqual(self.submit().status_code, 403)
        self.assertFalse(Order.objects.exists())

    def test_cod_replay_and_conflict(self):
        response = self.submit()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["status"], "PENDING")
        self.assertEqual(response.data["payment_status"], "UNPAID")
        self.assertEqual(response.data["financials"]["grand_total"], "2537.00")
        self.assertEqual(response.data["financials"]["shipping_tax"], "18.00")
        self.assertEqual(response.data["financials"]["cod_tax"], "9.00")
        self.assertEqual(response.data["shipping_address"], response.data["billing_address"])
        self.assertEqual(response.data["shipping_address"]["city"], "Panaji")
        self.assertIn("no-store", response["Cache-Control"])
        replay = self.submit()
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.data["id"], response.data["id"])
        self.assertEqual(self.submit(customer_note="Changed").status_code, 409)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(StockReservation.objects.count(), 1)

    def test_write_throttle_is_separate_from_reads(self):
        with patch.dict(ScopedRateThrottle.THROTTLE_RATES, orders_write="2/minute"):
            self.assertEqual(self.submit().status_code, 201)
            self.assertEqual(self.submit().status_code, 200)
            limited = self.submit()
            self.assertEqual(limited.status_code, 429)
            self.assertEqual(limited.data["error_code"], "throttled")
            self.assertIn("Retry-After", limited)
            self.assertEqual(self.client.get(self.root).status_code, 200)

    @patch.dict(ScopedRateThrottle.THROTTLE_RATES, orders_write="40/minute")
    def test_online_and_unsafe_fields_rejected(self):
        self.assertEqual(self.submit(payment_method="ONLINE").status_code, 400)
        for field in ("customer_id", "customer", "status", "payment_status", "items", "discount_total",
                      "shipping_charge", "tax_total", "price", "grand_total", "cod_fee", "currency"):
            with self.subTest(field=field):
                self.assertEqual(self.submit(**{field: 0}).status_code, 400)
        for key in (" ", "x"*129, 12, None):
            self.assertEqual(self.submit(idempotency_key=key).status_code, 400)
        self.assertFalse(Order.objects.exists())

    def test_addresses_and_shipping(self):
        foreign = self.make_address(self.actor)
        for field in ("shipping_address_id", "billing_address_id"):
            self.assertEqual(self.submit(**{field: foreign.pk}).status_code, 400)
        self.assertEqual(self.submit(shipping_method_id=str(uuid4())).status_code, 400)
        billing = self.make_address(self.customer)
        billing.city = "Mumbai"
        billing.save()
        response = self.submit(billing_address_id=billing.pk)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["billing_address"]["city"], "Mumbai")

    def test_insufficient_stock_and_empty_cart(self):
        self.simple_inventory.quantity = 2
        self.simple_inventory.save()
        self.assertEqual(self.submit().status_code, 400)
        cart.clear_cart(user=self.customer)
        self.assertEqual(self.submit().status_code, 400)
        self.assertFalse(Order.objects.exists())
        self.assertFalse(StockReservation.objects.exists())

    def test_foreign_order_hidden_even_from_staff_shopper(self):
        order = self.place()
        self.login_as(self.actor)
        self.assertEqual(self.client.get(self.root).data["count"], 0)
        url = self.url(order)
        for response in (self.client.get(url), self.client.get(url + "history/"),
                         self.client.post(url + "cancel/", {"reason": "No"}, format="json")):
            self.assertEqual(response.status_code, 404)
        order.refresh_from_db()
        self.assertEqual(order.status, "PENDING")

    def test_list_filters_search_pagination_and_ordering(self):
        first = self.place()
        services.cancel_order(order=first, actor=self.customer, reason="Duplicate")
        cart.add_to_cart(user=self.customer, product=self.simple_product, quantity=1)
        second = self.place(idempotency_key="two")
        today = timezone.localdate(first.placed_at)
        for query, count in [
            ({"status": "CANCELLED"}, 1), ({"payment_status": "PAID"}, 0),
            ({"search": first.order_number.lower()}, 1),
            ({"date_from": today, "date_to": today}, 2),
            ({"date_to": today - timedelta(days=1)}, 0),
        ]:
            response = self.client.get(self.root, query)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data["count"], count)
        page = self.client.get(self.root, {"page_size": 1, "page": 2, "ordering": "-grand_total"})
        self.assertEqual(page.data["results"][0]["id"], str(second.id))
        self.assertNotIn("items", page.data["results"][0])
        for query in ({"ordering": "customer__email"}, {"page_size": 101}, {"status": "UNKNOWN"},
                      {"date_from": today, "date_to": today - timedelta(days=1)}):
            self.assertEqual(self.client.get(self.root, query).status_code, 400)

    def test_detail_reads_snapshots_only(self):
        cart.add_to_cart(user=self.customer, product=self.variant_product, variant=self.variant_m)
        order = self.place()
        self.simple_product.name = "New product"
        self.simple_product.save()
        self.address.city = "New city"
        self.address.save()
        self.simple_price.selling_price = 900
        self.simple_price.save()
        with self.assertNumQueries(4):  # JWT user, order, items, addresses
            response = self.client.get(self.url(order))
        self.assertEqual(response.status_code, 200)
        lines = {i["product_sku"]: i for i in response.data["items"]}
        self.assertEqual(lines[self.simple_product.sku]["product_name"], "Wireless Mouse")
        self.assertEqual(lines[self.simple_product.sku]["unit_selling_price"], "1000.00")
        self.assertEqual(lines[self.variant_product.sku]["variant_attributes"], self.variant_m.attributes)
        self.assertEqual(response.data["shipping_address"]["city"], "Panaji")
        for field in ("request_fingerprint", "idempotency_key", "shipping_snapshot",
                      "stock_reservation", "customer_email", "customer_note", "cancellation_reason"):
            self.assertNotIn(field, str(response.data))

    def test_cancellation_once_and_safe_timeline(self):
        order = self.place()
        url = self.url(order)
        cancel = url + "cancel/"
        for payload in ({}, {"reason": " "}, {"reason": "Stop", "status": "PAID"}):
            self.assertEqual(self.client.post(cancel, payload, format="json").status_code, 400)
        body = {"reason": "Private cancellation reason"}
        result = self.client.post(cancel, body, format="json")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.data["status"], "CANCELLED")
        self.assertEqual(self.client.post(cancel, body, format="json").status_code, 409)
        self.simple_inventory.refresh_from_db()
        self.assertEqual(self.simple_inventory.reserved_quantity, 2)
        self.assertEqual(StockReservation.objects.get().status, StockReservation.Status.RELEASED)
        history = self.client.get(url + "history/")
        self.assertEqual([e["new_status"] for e in history.data], ["PENDING", "CANCELLED"])
        for event in history.data:
            self.assertEqual(set(event), {"previous_status", "new_status", "created_at"})

    def test_customer_route_never_escalates_to_staff_cancellation(self):
        order = self.place()
        services.confirm_order(order=order, actor=self.actor)
        self.customer.is_superuser = True
        self.customer.save()
        result = self.client.post(self.url(order) + "cancel/", {"reason": "No"}, format="json")
        self.assertEqual(result.status_code, 409)
        self.assertEqual(StockReservation.objects.get().status, StockReservation.Status.CONSUMED)

    def test_database_errors_are_redacted(self):
        with patch.object(services, "place_order", side_effect=OperationalError("private diagnostics")):
            response = self.submit()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private diagnostics", str(response.data))
