from datetime import timedelta
from unittest.mock import patch

from django.db import connection, transaction, IntegrityError
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from cart import services
from cart.models import Cart
from cart.tests import CartWishlistTestMixin


# Guest Tests
class GuestTests(CartWishlistTestMixin, APITestCase):
    def guest(self, quantity=1):
        response = self.client.post("/api/v1/cart/items/", {
            "product": str(self.simple_product.pk), "quantity": quantity,
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        return response["X-Cart-Token"]

    def test_guest_merge_checkout_and_clear(self):
        self.assertEqual(self.client.get("/api/v1/cart/").status_code, 200)
        self.assertFalse(Cart.objects.exists())
        token = self.guest(5)
        self.assertEqual(self.client.get("/api/v1/cart/wishlist/").status_code, 401)
        services.add_to_cart(user=self.customer, product=self.simple_product, quantity=5)
        services.add_to_cart(user=self.other_customer, product=self.simple_product)
        self.client.force_authenticate(self.customer)
        headers = {"HTTP_X_CART_TOKEN": token}
        self.assertEqual(self.client.get("/api/v1/cart/", **headers).data["total_quantity"], 5)
        response = self.client.post("/api/v1/cart/merge/", **headers)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["items"][0]["added"], 3)
        self.assertEqual(self.client.post("/api/v1/cart/merge/", **headers).status_code, 404)
        self.assertEqual(services.validate_cart_for_checkout(user=self.customer)["total_quantity"], 8)
        self.assertEqual(self.client.delete("/api/v1/cart/clear/").status_code, 204)
        self.assertEqual(services.get_cart_summary(user=self.other_customer)["total_quantity"], 1)
        self.assertEqual(Cart.objects.get(status="merged").items.count(), 1)

    @override_settings(CART_MAX_UNIQUE_ITEMS=1)
    def test_isolation_capacity_expiry_and_rollback(self):
        token = self.guest()
        other = self.guest()
        item = services.get_cart_summary(user=None, guest_token=token)["items"][0]
        with self.assertRaises(services.CartItemNotFoundError):
            services.remove_cart_item(user=None, guest_token=other, item_id=item["id"])
        with self.assertRaises(services.CartValidationError):
            services.add_to_cart(user=None, guest_token=token, product=self.variant_product,
                                 variant=self.variant_m)
        with patch("cart.services._build_cart_summary_dict", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                services.merge_guest_cart(user=self.customer, guest_token=token)
        self.assertFalse(Cart.objects.filter(user=self.customer).exists())
        Cart.objects.filter(user=None).update(expires_at=timezone.now()-timedelta(seconds=1))
        with self.assertRaises(services.CartItemNotFoundError):
            services.merge_guest_cart(user=self.customer, guest_token=token)
        self.assertEqual(services.expire_guest_carts(), 2)

    def test_historical_cart_ignored(self):
        services.add_to_cart(user=self.customer, product=self.simple_product)
        old = Cart.objects.get(user=self.customer)
        old.status = "converted"
        old.save()
        with self.assertRaises(services.CartValidationError):
            services.validate_cart_for_checkout(user=self.customer)
        services.clear_cart(user=self.customer)
        self.assertEqual(old.items.count(), 1)

    def test_guest_writes_and_invalid_auth(self):
        token = self.guest()
        headers = {"HTTP_X_CART_TOKEN": token}
        response = self.client.get("/api/v1/cart/", **headers)
        self.assertNotIn(token, str(response.data))
        pk = response.data["items"][0]["id"]
        url = f"/api/v1/cart/items/{pk}/"
        self.assertEqual(self.client.patch(url, {"quantity": 3}, format="json", **headers)
                         .data["total_quantity"], 3)
        self.assertEqual(self.client.delete(url, HTTP_AUTHORIZATION="Bearer invalid", **headers).status_code, 401)
        self.assertEqual(self.client.delete(url, **headers).status_code, 204)
        self.assertEqual(self.client.get("/api/v1/cart/", HTTP_X_CART_TOKEN="invalid").status_code, 404)

    def test_owner_constraints(self):
        Cart.objects.create(user=self.customer)
        for fields in [{}, {"user": self.customer}, {"user": self.other_customer,
                       "guest_token_digest": "a"*64, "expires_at": timezone.now()}]:
            with self.assertRaises(IntegrityError), transaction.atomic():
                Cart.objects.create(**fields)


# Guest Migration Tests
class GuestMigrationTests(CartWishlistTestMixin, TransactionTestCase):
    def test_existing_customer_cart_survives(self):
        old = [("cart", "0001_initial")]
        new = [("cart", "0002_guest_cart")]
        try:
            state = MigrationExecutor(connection).migrate(old)
            owner = state.apps.get_model("cart", "Cart").objects.create(user_id=self.customer.pk)
            line = state.apps.get_model("cart", "CartItem").objects.create(
                cart_id=owner.pk, product_id=self.simple_product.pk, quantity=3)
        finally:
            MigrationExecutor(connection).migrate(new)
        current = Cart.objects.get(pk=owner.pk, user=self.customer, status="active")
        self.assertEqual(current.items.get(pk=line.pk).quantity, 3)
        self.assertEqual(current.updated_at, owner.updated_at)
