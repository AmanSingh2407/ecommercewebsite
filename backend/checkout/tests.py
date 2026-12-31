"""Deferred Checkout integration tests using the Orders pricing and shipping fixtures."""
from datetime import timedelta
from decimal import Decimal
from secrets import token_urlsafe
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from cart import services as cart
from inventory.models import StockReservation
from orders import services as orders
from orders.models import Order
from orders.tests import Fixtures
from payments.models import Payment

from .services import preview_checkout


@override_settings(CHECKOUT_QUOTE_SIGNING_KEY=token_urlsafe(32), CHECKOUT_QUOTE_TTL_SECONDS=300,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
# Checkout Tests
class CheckoutTests(Fixtures, APITestCase):
    url = "/api/v1/checkout/"
    preview_url = url + "preview/"

    def setUp(self):
        super().setUp()
        cache.clear()
        self.client.force_authenticate(self.customer)
        self.payload = {"shipping_address_id": self.address.pk, "shipping_method_id": str(self.method.pk),
                        "payment_method": "COD"}

    def preview(self, **changes):
        return self.client.post(self.preview_url, {**self.payload, **changes}, format="json")

    def test_jwt_required_and_locked_customer_denied(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.preview().status_code, 401)
        token = RefreshToken.for_user(self.customer)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
        self.assertEqual(self.preview().status_code, 200)
        from django.utils import timezone
        self.customer.locked_until = timezone.now() + timezone.timedelta(minutes=5)
        self.customer.save()
        self.assertEqual(self.preview().status_code, 403)

    def test_init_and_preview_do_not_mutate_or_lock(self):
        with CaptureQueriesContext(connection) as queries:
            initial = self.client.get(self.url)
            response = self.preview()
        self.assertEqual(initial.status_code, 200)
        self.assertTrue(initial.data["checkout_eligible"])
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["quotation_expires_at"])
        self.assertTrue(response.data["quotation_token"])
        self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(Payment.objects.exists())
        for query in queries:
            self.assertNotRegex(query["sql"].upper(), r"\b(UPDATE|DELETE|INSERT|MERGE|FOR SHARE)\b")
        self.assertFalse(Order.objects.exists())
        self.assertFalse(StockReservation.objects.exists())
        self.assertEqual(cart.get_cart_summary(user=self.customer)["total_quantity"], 2)

    def test_cart_and_addresses_are_private(self):
        foreign = self.make_address(self.actor)
        initial = self.client.get(self.url).data
        self.assertEqual([row["id"] for row in initial["addresses"]], [self.address.pk])
        for key in ("shipping_address_id", "billing_address_id"):
            for pk in (foreign.pk, 999999):
                self.assertEqual(self.preview(**{key: pk}).status_code, 404)
        self.client.force_authenticate(self.actor)
        self.assertEqual(self.client.get(self.url).data["cart"]["items"], [])
        self.assertEqual(self.preview(shipping_address_id=foreign.pk).status_code, 409)

    def test_empty_cart(self):
        cart.clear_cart(user=self.customer)
        self.assertEqual(self.client.get(self.url).data["reason"], "empty_cart")
        self.assertEqual(self.preview().status_code, 409)

    def test_unavailable_product(self):
        self.simple_product.is_active = False
        self.simple_product.save()
        self.assertEqual(self.preview().status_code, 409)

    def test_variant_and_catalog_visibility(self):
        cart.add_to_cart(user=self.customer, product=self.variant_product, variant=self.variant_m)
        self.assertIn(str(self.variant_m.pk), [i["variant_id"] for i in self.preview().data["items"]])
        self.variant_m.is_active = False
        self.variant_m.save()
        self.assertEqual(self.preview().status_code, 409)

    def test_stock_lost_after_preview(self):
        self.assertEqual(self.preview().status_code, 200)
        self.simple_inventory.quantity = self.simple_inventory.reserved_quantity
        self.simple_inventory.save()
        self.assertEqual(self.preview().status_code, 409)
        with self.assertRaises(orders.OrderError):
            self.place()

    def test_inactive_price(self):
        self.simple_price.is_active = False
        self.simple_price.save()
        self.assertEqual(self.preview().status_code, 409)

    def test_invalid_method_or_missing_rate(self):
        self.assertEqual(self.preview(shipping_method_id=str(uuid4())).status_code, 400)
        self.rate.is_active = False
        self.rate.save()
        self.assertEqual(self.preview().data["error_code"], "shipping_rate_unavailable")
        self.method.is_active = False
        self.method.save()
        self.assertEqual(self.preview().data["error_code"], "shipping_method_unavailable")

    def test_destination_not_served(self):
        self.address.country = "Canada"
        self.address.save()
        self.assertEqual(self.preview().status_code, 400)

    def test_cod_restricted_by_method(self):
        self.method.supports_cod = False
        self.method.save()
        self.assertEqual(self.preview().data["error_code"], "cod_unavailable")

    def test_no_payment_capability(self):
        self.store_config.delivery_configuration = {"cod_enabled": False}
        self.store_config.save()
        self.assertFalse(self.client.get(self.url).data["checkout_eligible"])
        self.assertEqual(self.preview().data["error_code"], "cod_unavailable")
        self.assertEqual(self.preview(payment_method="ONLINE").status_code, 400)

    def test_reject_financial_and_ownership_fields(self):
        for key in ("tax_cod_fee", "customer_id", "cart_id", "subtotal", "currency", "discount_total",
                    "grand_total", "shipping_charge", "payment_status", "guest_token"):
            self.assertEqual(self.preview(**{key: 0}).status_code, 400)
        self.assertFalse(Order.objects.exists())

    def test_inclusive_delivery_and_exclusive_merchandise_match_order(self):
        result = preview_checkout(user=self.customer, **self.payload)
        totals = result["financials"]
        self.assertEqual(totals["grand_total"], Decimal("2537.00"))
        self.assertEqual(totals["discount_total"], Decimal("640.00"))
        order = self.place()
        for field, value in totals.items():
            self.assertEqual(getattr(order, field), value)

    def test_exclusive_delivery_and_inclusive_merchandise(self):
        self.method.is_tax_inclusive = False
        self.method.save()
        self.simple_price.is_tax_inclusive = True
        self.simple_price.save()
        result = self.preview().data["financials"]
        self.assertEqual(result["shipping_tax"], "21.24")
        self.assertEqual(result["cod_tax"], "10.62")
        self.assertEqual(result["grand_total"], "2208.86")
        self.assertEqual(self.place().grand_total, Decimal(result["grand_total"]))

    def test_shipping_methods_quote_preview_and_order_share_cod_tax(self):
        payload = {"address_id": self.address.pk, "is_cod": True}
        methods = self.client.post("/api/v1/shipping/available-methods/", payload, format="json")
        payload["shipping_method_id"] = str(self.method.pk)
        quote = self.client.post("/api/v1/shipping/quote/", payload, format="json")
        self.assertEqual(methods.data["methods"][0]["cod_tax_amount"], "9.00")
        self.assertEqual(quote.data["cod_tax_amount"], "9.00")
        self.assertEqual(self.preview().data["financials"]["cod_tax"], "9.00")
        self.assertEqual(self.place().cod_tax, Decimal("9.00"))

    def test_untaxed_cod_and_free_delivery(self):
        self.store_config.delivery_configuration = {"tax_cod_fee": False}
        self.store_config.save()
        self.rate.free_shipping_threshold = Decimal("1000")
        self.rate.save()
        totals = self.preview().data["financials"]
        self.assertEqual(totals["shipping_discount"], "118.00")
        self.assertEqual(totals["cod_tax"], "0.00")
        self.assertEqual(totals["grand_total"], "2419.00")

    def test_invalid_tax_policy_fails_closed(self):
        from store.models import StoreConfig
        StoreConfig.objects.filter(pk=self.store_config.pk).update(delivery_configuration={"tax_cod_fee": "false"})
        self.assertEqual(self.preview().status_code, 503)
        with self.assertRaises(orders.OrderError):
            self.place()

    def test_changed_prices_and_shipping_recalculated_at_placement(self):
        self.assertEqual(self.preview().data["financials"]["grand_total"], "2537.00")
        self.simple_price.selling_price = Decimal("900")
        self.simple_price.save()
        self.rate.base_charge = Decimal("100")
        self.rate.save()
        self.assertEqual(self.place().grand_total, Decimal("2283.00"))

    def test_guest_requires_explicit_merge(self):
        cart.clear_cart(user=self.customer)
        guest = cart.add_to_cart(user=None, product=self.simple_product)
        token = guest["_issued_token"]
        self.client.credentials(HTTP_X_CART_TOKEN=token)
        self.assertEqual(self.preview().status_code, 409)
        cart.merge_guest_cart(user=self.customer, guest_token=token)
        self.assertEqual(self.preview().data["items"][0]["quantity"], 1)

    def submit(self, **changes):
        payload = {**self.payload, "idempotency_key": "confirmed", **changes}
        return self.client.post("/api/v1/orders/", payload, format="json")

    def token(self, **changes):
        response = self.preview(**changes)
        self.assertEqual(response.status_code, 200)
        return response.data["quotation_token"]

    def assert_unplaced(self, quantity=2):
        self.assertFalse(Order.objects.exists())
        self.assertFalse(StockReservation.objects.exists())
        self.assertFalse(Payment.objects.exists())
        # The payable quantity excludes unavailable lines even when they remain in the cart.
        items = cart.get_cart_summary(user=self.customer)["items"]
        self.assertEqual(sum(line["quantity"] for line in items), quantity)

    def assert_reconfirmation(self, token, quantity=2, **changes):
        response = self.submit(quotation_token=token, **changes)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data, {
            "code": "checkout_reconfirmation_required",
            "detail": "Checkout details have changed or the quotation has expired. Please review your checkout again.",
            "requires_reconfirmation": True,
        })
        self.assert_unplaced(quantity)

    def test_confirmed_cod_and_replay_after_expiry(self):
        start = timezone.now()
        with patch("checkout.quotations.current_time", return_value=start):
            token = self.token()
            created = self.submit(quotation_token=token)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["financials"]["grand_total"], "2537.00")
        with patch("checkout.quotations.current_time", return_value=start + timedelta(seconds=301)):
            replay = self.submit(quotation_token=token)
            conflict = self.submit(quotation_token=token, customer_note="Different")
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.data["id"], created.data["id"])
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.data["error_code"], "idempotency_conflict")
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(StockReservation.objects.count(), 1)

    def test_expiry_boundary_and_fresh_confirmation(self):
        start = timezone.now()
        with patch("checkout.quotations.current_time", return_value=start):
            old = self.token()
        with patch("checkout.quotations.current_time", return_value=start + timedelta(seconds=300)):
            self.assert_reconfirmation(old)
            refreshed = self.token()
            self.assertNotEqual(old, refreshed)
            self.assertEqual(self.submit(quotation_token=refreshed).status_code, 201)
            self.assertEqual(self.submit(quotation_token=old).status_code, 200)

    def test_expiration_while_waiting_for_locks(self):
        start = timezone.now()
        with patch("checkout.quotations.current_time", return_value=start):
            token = self.token()
        with patch("checkout.quotations.current_time", side_effect=[start, start + timedelta(seconds=301)]):
            self.assert_reconfirmation(token)

    def test_refreshed_token_does_not_change_intent(self):
        start = timezone.now()
        with patch("checkout.quotations.current_time", return_value=start):
            original = self.token()
        with patch("checkout.quotations.current_time", return_value=start + timedelta(seconds=2)):
            refreshed = self.token()
            self.assertNotEqual(original, refreshed)
            self.assertEqual(self.submit(quotation_token=original).status_code, 201)
            self.assertEqual(self.submit(quotation_token=refreshed).status_code, 200)
            self.assertEqual(self.submit(quotation_token="broken").status_code, 400)
        self.assertEqual(Order.objects.count(), 1)

    def test_invalid_and_foreign_tokens(self):
        token = self.token()
        tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
        for value in ("broken", tampered, token.replace("v1:", "v2:"), None, ""):
            self.assertEqual(self.submit(quotation_token=value).status_code, 400)
        self.client.force_authenticate(self.actor)
        foreign = self.submit(quotation_token=token)
        self.assertEqual(foreign.status_code, 400)
        self.assertEqual(foreign.data["error_code"], "invalid_quotation")
        self.assert_unplaced()

    def test_missing_signer_and_legacy_cod(self):
        token = self.token()
        with self.settings(CHECKOUT_QUOTE_SIGNING_KEY=""):
            self.assertEqual(self.preview().status_code, 503)
            self.assertEqual(self.submit(quotation_token=token).status_code, 503)
            self.assert_unplaced()
            self.assertEqual(self.submit().status_code, 201)

    def test_signer_fails_closed_for_invalid_config(self):
        for key in ("short", "x" * 64):
            with self.settings(CHECKOUT_QUOTE_SIGNING_KEY=key):
                self.assertEqual(self.preview().status_code, 503)
        with self.settings(CHECKOUT_QUOTE_TTL_SECONDS=0):
            self.assertEqual(self.preview().status_code, 503)
        self.assert_unplaced()

    def test_signed_order_revalidates_shipping_and_visibility(self):
        token = self.token()
        self.method.supports_cod = False
        self.method.save()
        self.assertEqual(self.submit(quotation_token=token).data["error_code"], "cod_unavailable")
        self.method.supports_cod = True
        self.method.save()
        self.simple_product.is_active = False
        self.simple_product.save()
        self.assertEqual(self.submit(quotation_token=token).status_code, 400)
        self.assert_unplaced()

    def test_changed_quantity(self):
        token = self.token()
        cart.add_to_cart(user=self.customer, product=self.simple_product, quantity=1)
        self.assert_reconfirmation(token, quantity=3)

    def test_changed_simple_price(self):
        token = self.token()
        self.simple_price.selling_price = Decimal("900")
        self.simple_price.save()
        self.assert_reconfirmation(token)
        self.assertEqual(self.submit(quotation_token=self.token()).status_code, 201)

    def test_changed_variant_price(self):
        cart.add_to_cart(user=self.customer, product=self.variant_product, variant=self.variant_m)
        token = self.token()
        self.variant_m_price.selling_price = Decimal("550")
        self.variant_m_price.save()
        self.assert_reconfirmation(token, quantity=3)

    def test_changed_tax_rate(self):
        token = self.token()
        self.simple_price.tax_rate = self.tax_12
        self.simple_price.save()
        self.assert_reconfirmation(token)

    def test_changed_tax_inclusivity(self):
        token = self.token()
        self.simple_price.is_tax_inclusive = True
        self.simple_price.save()
        self.assert_reconfirmation(token)

    def test_changed_shipping_and_cod_fees(self):
        for field in ("base_charge", "cod_fee"):
            token = self.token()
            setattr(self.rate, field, Decimal("99"))
            self.rate.save()
            self.assert_reconfirmation(token)

    def test_address_changes_even_at_same_total(self):
        billing = self.make_address(self.customer)
        for row in (billing, self.address):
            token = self.token(billing_address_id=billing.pk)
            row.address_line_1 = "Another building"
            row.save()
            self.assert_reconfirmation(token, billing_address_id=billing.pk)

    def test_signed_order_still_requires_stock_and_cod(self):
        token = self.token()
        self.assertEqual(self.submit(quotation_token=token, payment_method="ONLINE").status_code, 400)
        self.simple_inventory.quantity = self.simple_inventory.reserved_quantity
        self.simple_inventory.save()
        self.assertEqual(self.submit(quotation_token=token).status_code, 400)
        self.assert_unplaced()

    def test_confirmed_order_rolls_back_after_cart_clear(self):
        token = self.token()
        clear = cart.clear_cart

        def fail(**kwargs):
            clear(**kwargs)
            raise RuntimeError("injected failure")

        with patch.object(cart, "clear_cart", side_effect=fail), self.assertRaises(RuntimeError):
            self.place(quotation_token=token)
        self.assert_unplaced()
