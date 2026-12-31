from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import Address
from cart import services as cart
from cart.tests import CartWishlistTestMixin
from inventory.models import StockReservation, StockMovement
from shipping.models import ShippingMethod, ShippingRate, ShippingZone, ShippingZoneRule

from . import services as orders
from .models import Order, OrderStatus as S


# Fixtures
class Fixtures(CartWishlistTestMixin):
    def setUp(self):
        super().setUp()
        self.actor = self.other_customer
        self.actor.is_superuser = True
        self.actor.save()
        self.address = self.make_address(self.customer)
        zone = ShippingZone.objects.create(name="Domestic", code="domestic")
        ShippingZoneRule.objects.create(zone=zone, country="India",
                                        match_type=ShippingZoneRule.MatchType.COUNTRY_STATE)
        self.method = ShippingMethod.objects.create(code="ground", name="Ground",
                        is_taxable=True, is_tax_inclusive=True, tax_rate=self.tax_18)
        self.rate = ShippingRate.objects.create(
            zone=zone, shipping_method=self.method, currency="INR",
            rate_type=ShippingRate.RateType.ORDER_VALUE_SLAB, base_charge=Decimal("118"),
            cod_fee=Decimal("59"), min_order_value=Decimal("0"), max_order_value=Decimal("100000"),
        )
        self.store_config.delivery_configuration = {"tax_cod_fee": True}
        self.store_config.save()
        self.params = dict(user=self.customer, shipping_address_id=self.address.pk,
                           shipping_method_id=self.method.pk, payment_method="COD", idempotency_key="one")
        cart.add_to_cart(user=self.customer, product=self.simple_product, quantity=2)

    def make_address(self, user):
        return Address.objects.create(user=user, full_name="A Shopper", phone="9876543210",
                                      address_line_1="1 Main Rd", city="Panaji", state="Goa",
                                      postal_code="403001", country="India")

    def place(self, **changes):
        return orders.place_order(**{**self.params, **changes})[0]

    def historical_order(self, **changes):
        """Simulate pre-foundation orders without enabling online placement in production."""
        with (patch.object(orders.payments, "require_online_quotation"),
              patch.object(orders.payments, "_initialize_payment", return_value=None)):
            return self.place(**changes)


# Order Tests
class OrderTests(Fixtures, TestCase):
    def test_placement_snapshots_replay(self):
        billing = self.make_address(self.customer)
        order = self.place(billing_address_id=billing.pk)
        self.assertEqual(order.addresses.count(), 2)
        self.assertEqual(order.grand_total, Decimal("2537"))
        self.assertEqual((order.shipping_charge, order.shipping_tax, order.cod_fee, order.cod_tax),
                         (100, 18, 50, 9))
        self.assertEqual(order.items.get().hsn_sac_code, "8517")
        self.assertEqual(order.items.get().stock_reservation.expires_at, order.payment_expires_at)
        self.assertEqual(order.status_history.get().new_status, S.PENDING)
        self.assertFalse(cart.get_cart_summary(user=self.customer)["items"])
        self.assertEqual(orders.place_order(**self.params, billing_address_id=billing.pk), (order, False))
        with self.assertRaises(orders.IdempotencyConflict):
            self.place()
        self.address.city = "Changed"
        self.address.save()
        self.assertEqual(order.addresses.get(address_type="SHIPPING").city, "Panaji")

    def test_cod_lifecycle(self):
        order = self.place()
        with self.assertRaises(orders.OrderError):
            orders.confirm_order(order=order, actor=self.customer)
        with self.assertRaises(orders.InvalidTransition):
            orders.pack_order(order=order, actor=self.actor)
        for action in [orders.confirm_order, orders.process_order, orders.pack_order,
                       orders.ship_order, orders.deliver_order]:
            current = action(order=order, actor=self.actor)
            with self.assertRaises(orders.InvalidTransition):
                action(order=order, actor=self.actor)
        self.assertEqual(current.status, S.DELIVERED)
        self.assertEqual(current.payment_status, "UNPAID")
        self.assertEqual(current.status_history.count(), 6)
        self.simple_inventory.refresh_from_db()
        self.assertEqual(self.simple_inventory.quantity, 8)
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_cancel_confirmed_restock_once(self):
        order = self.place()
        orders.confirm_order(order=order, actor=self.actor)
        orders.cancel_order(order=order, actor=self.actor, reason="Cancelled")
        with self.assertRaises(orders.InvalidTransition):
            orders.cancel_order(order=order, actor=self.actor, reason="Duplicate")
        self.simple_inventory.refresh_from_db()
        self.assertEqual(self.simple_inventory.quantity, 10)
        self.assertEqual(StockMovement.objects.filter(reference_type="order_cancel").count(), 1)

    def test_online_and_expiration(self):
        order = self.historical_order(payment_method="ONLINE")
        self.assertEqual(order.payment_status, "PENDING")
        with self.assertRaises(orders.InvalidTransition):
            orders.confirm_order(order=order, actor=self.actor)
        with self.assertRaises(orders.InvalidTransition):
            orders.expire_order(order=order)
        with patch.object(timezone, "now", return_value=order.payment_expires_at + timedelta(seconds=1)):
            self.assertEqual(orders.expire_order(order=order).status, S.EXPIRED)
        self.assertEqual(StockReservation.objects.get().status, StockReservation.Status.EXPIRED)

    def test_other_address_and_cancel(self):
        with self.assertRaises(orders.OrderError):
            self.place(billing_address_id=self.make_address(self.actor).pk)
        order = self.place()
        self.actor.is_superuser = False
        self.actor.save()
        with self.assertRaises(orders.OrderError):
            orders.cancel_order(order=order, actor=self.actor, reason="Wrong owner")
        orders.cancel_order(order=order, actor=self.customer, reason="Changed mind")
        self.assertEqual(StockReservation.objects.get().status, StockReservation.Status.RELEASED)

    def test_rollback_after_clear(self):
        clear = cart.clear_cart

        def fail(**kwargs):
            clear(**kwargs)
            raise RuntimeError("injected")

        with patch.object(cart, "clear_cart", side_effect=fail), self.assertRaises(RuntimeError):
            self.place()
        self.assertFalse(Order.objects.exists())
        self.assertFalse(StockReservation.objects.exists())
        self.assertEqual(cart.validate_cart_for_checkout(user=self.customer)["total_quantity"], 2)

    def test_untracked_and_exclusive(self):
        self.simple_inventory.track_inventory = False
        self.simple_inventory.reserved_quantity = 0
        self.simple_inventory.quantity = 0
        self.simple_inventory.save()
        self.method.is_tax_inclusive = False
        self.method.save()
        order = self.place()
        self.assertEqual(order.shipping_tax, Decimal("21.24"))
        self.assertFalse(order.items.get().stock_reservation_id)
        orders.confirm_order(order=order, actor=self.actor)
        self.assertFalse(StockMovement.objects.exists())

    def test_variant_and_unavailable(self):
        cart.add_to_cart(user=self.customer, product=self.variant_product, variant=self.variant_m)
        self.simple_price.is_active = False
        self.simple_price.save()
        with self.assertRaises(orders.OrderError):
            self.place()
        self.simple_price.is_active = True
        self.simple_price.save()
        order = self.place()
        self.assertEqual(order.items.get(variant=self.variant_m).variant_attributes, self.variant_m.attributes)
        self.assertEqual(StockReservation.objects.count(), 2)


    def test_guest_merge_placement_with_distinct_surviving_carts(self):
        token = cart.add_to_cart(user=None, product=self.simple_product)["_issued_token"]
        other = cart.add_to_cart(user=None, product=self.simple_product)["_issued_token"]
        cart.add_to_cart(user=self.actor, product=self.simple_product)
        cart.merge_guest_cart(user=self.customer, guest_token=token)
        order = self.place()
        self.assertEqual(order.items.get().quantity, 3)
        self.assertEqual(cart.get_cart_summary(user=None, guest_token=other)["total_quantity"], 1)
        self.assertEqual(cart.get_cart_summary(user=self.actor)["total_quantity"], 1)
        self.assertEqual(cart.get_cart_summary(user=self.customer)["total_quantity"], 0)

    def test_failed_history_rolls_back_consumption(self):
        order = self.place()
        with patch.object(orders.OrderStatusHistory.objects, "create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                orders.confirm_order(order=order, actor=self.actor)
        order.refresh_from_db()
        self.assertEqual(order.status, S.PENDING)
        self.assertEqual(order.status_history.count(), 1)
        self.assertEqual(order.items.get().stock_reservation.status, StockReservation.Status.ACTIVE)
        self.assertFalse(StockMovement.objects.exists())

    def test_conflicting_payment_states_and_cod_policy(self):
        self.method.supports_cod = False
        self.method.save()
        with self.assertRaises(orders.OrderError):
            self.place()
        order = self.historical_order(payment_method="ONLINE")
        with self.assertRaises(orders.InvalidTransition):
            orders.expire_order(order=order)
        self.assertEqual(order.cod_fee, 0)
        self.assertEqual(order.cod_tax, 0)
        self.assertEqual(orders.cancel_order(order=order, actor=self.customer, reason="Stop").status,
                         S.CANCELLED)

    def test_reject_unauthorized_and_invalid_inputs(self):
        with self.assertRaises(orders.OrderError):
            self.place(user=None)
        with self.assertRaises(orders.OrderError):
            self.place(idempotency_key=" ")
        with self.assertRaises(orders.OrderError):
            self.place(shipping_address_id=self.make_address(self.actor).pk)
        with self.assertRaises(TypeError):
            self.place(grand_total=1)
        self.customer.is_active = False
        self.customer.save()
        with self.assertRaises(orders.OrderError):
            self.place()
        self.assertFalse(Order.objects.exists())

    def test_expired_inventory_worker_before_order(self):
        order = self.historical_order(payment_method="ONLINE")
        with patch.object(timezone, "now", return_value=order.payment_expires_at + timedelta(seconds=1)):
            orders.stock.expire_due_reservations()
            self.assertEqual(orders.expire_due_orders(), 1)
            self.assertEqual(orders.expire_due_orders(), 0)
            order.refresh_from_db()
            self.assertEqual(order.status, S.EXPIRED)
            with self.assertRaises(orders.InvalidTransition):
                orders.expire_order(order=order)

    def test_reject_bad_quote_before_reservation(self):
        real = orders.calculate_shipping_quote

        def wrong(**kwargs):
            return {**real(**kwargs), "total_shipping_cost": Decimal("0.01")}

        with patch.object(orders, "calculate_shipping_quote", side_effect=wrong):
            with self.assertRaises(orders.OrderError):
                self.place()
        self.assertFalse(Order.objects.exists())
        self.assertFalse(StockReservation.objects.exists())


# Race Tests
@skipUnless(connection.vendor == "postgresql", "PostgreSQL locks")
class RaceTests(Fixtures, TransactionTestCase):
    def race(self, left, right):
        barrier = Barrier(2)

        def run(call):
            try:
                barrier.wait(timeout=10)
                return call()
            except orders.OrderError:
                return None
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            return [f.result(timeout=30) for f in (pool.submit(run, left), pool.submit(run, right))]

    def test_replay_and_double_confirmation(self):
        first, second = self.race(self.place, self.place)
        self.assertIsNotNone(first)
        self.assertEqual(first, second)
        self.assertEqual(Order.objects.count(), 1)
        confirm = lambda: orders.confirm_order(order=first, actor=self.actor)
        self.assertEqual(self.race(confirm, confirm).count(None), 1)
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_last_units(self):
        self.simple_inventory.quantity = 4
        self.simple_inventory.save()
        address = self.make_address(self.actor)
        cart.add_to_cart(user=self.actor, product=self.simple_product, quantity=2)
        results = self.race(self.place, lambda: self.place(user=self.actor, shipping_address_id=address.pk))
        self.assertEqual(results.count(None), 1)
        self.assertEqual(StockReservation.objects.count(), 1)
