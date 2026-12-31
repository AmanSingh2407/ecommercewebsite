"""PostgreSQL concurrency, locking, and database constraint tests for Cart and Wishlist.

Executed automatically only when the active Django test database backend is
``postgresql``. Safely skipped under SQLite unit test runs.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import threading
import unittest
import uuid

from django.db import IntegrityError, connection, connections
from django.test import TransactionTestCase

from accounts.models import User
from cart import services
from cart.models import Cart, CartItem, Wishlist, WishlistItem
from catalog.models import Brand, Category, Product, ProductPrice, ProductVariant, TaxRate
from inventory.models import Inventory
from store.models import StoreConfig


def _close_thread_db_connections():
    connections.close_all()


@unittest.skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL concurrency tests require a PostgreSQL database backend.",
)
# Cart Wishlist Postgres Test Case
class CartWishlistPostgresTestCase(TransactionTestCase):
    """Real multi-threaded row-locking and DDL constraint verification on PostgreSQL."""

    def setUp(self):
        self.store_config = StoreConfig.objects.create(
            currency="INR",
            timezone="Asia/Kolkata",
            tax_configuration={"prices_include_tax": False, "default_rate": "0.00"},
        )
        self.tax_18 = TaxRate.objects.create(
            name="PG GST 18%",
            code=f"pg_gst_{uuid.uuid4().hex[:6]}",
            rate_percentage=Decimal("18.00"),
            is_active=True,
        )
        self.category = Category.objects.create(
            name="PG Cart Category",
            slug=f"pg-cart-cat-{uuid.uuid4().hex[:6]}",
            is_active=True,
        )
        self.brand = Brand.objects.create(
            name="PG Cart Brand",
            slug=f"pg-cart-brand-{uuid.uuid4().hex[:6]}",
            is_active=True,
        )
        self.product = Product.objects.create(
            name="PG Mechanical Keyboard",
            sku=f"PG-KB-{uuid.uuid4().hex[:6].upper()}",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku=f"PG-KB-RED-{uuid.uuid4().hex[:4].upper()}",
            attributes={"switch": "Red"},
            is_active=True,
        )
        self.price = ProductPrice.objects.create(
            product=self.product,
            variant=self.variant,
            currency="INR",
            mrp=Decimal("5000.00"),
            selling_price=Decimal("4000.00"),
            tax_rate=self.tax_18,
            is_tax_inclusive=False,
            is_active=True,
        )
        self.inventory = Inventory.objects.create(
            product=self.product,
            variant=self.variant,
            quantity=50,
            reserved_quantity=0,
            track_inventory=True,
            is_active=True,
        )
        self.other_product = Product.objects.create(
            name="PG Other Product",
            sku=f"PG-OTH-{uuid.uuid4().hex[:6].upper()}",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        self.other_variant = ProductVariant.objects.create(
            product=self.other_product,
            sku=f"PG-OTH-V1-{uuid.uuid4().hex[:4].upper()}",
            attributes={"edition": "Standard"},
            is_active=True,
        )
        self.customer = User.objects.create_user(
            email=f"pg_cart_{uuid.uuid4().hex[:6]}@example.com",
            password="StrongPassword123!",
            first_name="PG",
            last_name="Customer",
            is_active=True,
            email_verified=True,
            status=User.AccountStatus.ACTIVE,
        )

    def tearDown(self):
        connections.close_all()
        super().tearDown()

    def test_postgres_check_unique_and_composite_fk_constraints(self):
        cart = Cart.objects.create(user=self.customer)
        wishlist = Wishlist.objects.create(user=self.customer)

        # Positive quantity check constraint enforced at raw SQL level
        with self.assertRaises(IntegrityError):
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO cart_cartitem (id, created_at, updated_at, cart_id, product_id, variant_id, quantity)
                    VALUES (%s, NOW(), NOW(), %s, %s, %s, 0)
                    """,
                    [str(uuid.uuid4()), str(cart.pk), str(self.product.pk), str(self.variant.pk)],
                )

        # Composite FK cart_item_prod_var_fk blocks mismatched (product_id, variant_id)
        with self.assertRaises(IntegrityError):
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO cart_cartitem (id, created_at, updated_at, cart_id, product_id, variant_id, quantity)
                    VALUES (%s, NOW(), NOW(), %s, %s, %s, 1)
                    """,
                    [str(uuid.uuid4()), str(cart.pk), str(self.product.pk), str(self.other_variant.pk)],
                )

        # Composite FK wishlist_item_prod_var_fk blocks mismatched (product_id, variant_id)
        with self.assertRaises(IntegrityError):
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO cart_wishlistitem (id, created_at, updated_at, wishlist_id, product_id, variant_id)
                    VALUES (%s, NOW(), NOW(), %s, %s, %s)
                    """,
                    [str(uuid.uuid4()), str(wishlist.pk), str(self.product.pk), str(self.other_variant.pk)],
                )

        def assert_db_duplicate(instance):
            # Exercise PostgreSQL uniqueness without save() rejecting the row in full_clean().
            with self.assertRaises(IntegrityError) as caught:
                type(instance).objects.bulk_create([instance])
            self.assertEqual(caught.exception.__cause__.sqlstate, "23505")

        # Partial unique constraints prevent duplicate variant lines in Cart and Wishlist
        CartItem.objects.create(cart=cart, product=self.product, variant=self.variant, quantity=1)
        assert_db_duplicate(CartItem(cart=cart, product=self.product, variant=self.variant, quantity=1))

        WishlistItem.objects.create(wishlist=wishlist, product=self.product, variant=self.variant)
        assert_db_duplicate(WishlistItem(wishlist=wishlist, product=self.product, variant=self.variant))

        # Partial unique constraints prevent duplicate simple product lines (variant IS NULL)
        simple_prod = Product.objects.create(
            name="PG Simple Product",
            sku=f"PG-SMP-{uuid.uuid4().hex[:6].upper()}",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        CartItem.objects.create(cart=cart, product=simple_prod, variant=None, quantity=1)
        assert_db_duplicate(CartItem(cart=cart, product=simple_prod, variant=None, quantity=2))

        WishlistItem.objects.create(wishlist=wishlist, product=simple_prod, variant=None)
        assert_db_duplicate(WishlistItem(wishlist=wishlist, product=simple_prod, variant=None))

        # OneToOne user uniqueness on Cart and Wishlist
        assert_db_duplicate(Cart(user=self.customer))
        assert_db_duplicate(Wishlist(user=self.customer))

    def test_postgres_concurrent_add_to_cart_first_creation_and_atomic_merge(self):
        workers = 6
        barrier = threading.Barrier(workers)

        def worker():
            _close_thread_db_connections()
            try:
                barrier.wait(timeout=10)
                return services.add_to_cart(
                    user=self.customer,
                    product=self.product.pk,
                    variant=self.variant.pk,
                    quantity=2,
                )
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(worker) for _ in range(workers)]
            results = [f.result() for f in futures]

        self.assertEqual(len(results), workers)
        self.assertEqual(Cart.objects.filter(user=self.customer).count(), 1)
        line = CartItem.objects.get(cart__user=self.customer, variant=self.variant)
        self.assertEqual(line.quantity, workers * 2)

    def test_postgres_concurrent_add_to_wishlist_idempotent(self):
        workers = 6
        barrier = threading.Barrier(workers)

        def worker():
            _close_thread_db_connections()
            try:
                barrier.wait(timeout=10)
                return services.add_to_wishlist(
                    user=self.customer,
                    product=self.product.pk,
                    variant=self.variant.pk,
                )
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(worker) for _ in range(workers)]
            results = [f.result() for f in futures]

        created_count = sum(1 for r in results if r["created"])
        self.assertEqual(created_count, 1)
        self.assertEqual(Wishlist.objects.filter(user=self.customer).count(), 1)
        self.assertEqual(WishlistItem.objects.filter(wishlist__user=self.customer).count(), 1)

    def test_postgres_concurrent_move_wishlist_item_to_cart_executes_once(self):
        w_res = services.add_to_wishlist(
            user=self.customer,
            product=self.product.pk,
            variant=self.variant.pk,
        )
        w_item_id = w_res["item"]["id"]

        workers = 4
        barrier = threading.Barrier(workers)

        def worker():
            _close_thread_db_connections()
            try:
                barrier.wait(timeout=10)
                services.move_wishlist_item_to_cart(
                    user=self.customer,
                    item_id=w_item_id,
                    quantity=3,
                )
                return "moved"
            except services.WishlistItemNotFoundError:
                return "not_found"
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(worker) for _ in range(workers)]
            outcomes = [f.result() for f in futures]

        self.assertEqual(outcomes.count("moved"), 1)
        self.assertEqual(outcomes.count("not_found"), workers - 1)
        self.assertFalse(WishlistItem.objects.filter(pk=w_item_id).exists())
        self.assertEqual(
            CartItem.objects.get(cart__user=self.customer, variant=self.variant).quantity,
            3,
        )

    def test_postgres_concurrent_add_to_cart_respects_stock_ceiling(self):
        self.inventory.quantity = 5
        self.inventory.save(update_fields=["quantity", "updated_at"])

        workers = 4
        barrier = threading.Barrier(workers)

        def worker():
            _close_thread_db_connections()
            try:
                barrier.wait(timeout=10)
                services.add_to_cart(
                    user=self.customer,
                    product=self.product.pk,
                    variant=self.variant.pk,
                    quantity=2,
                )
                return "ok"
            except services.InsufficientCartStockError:
                return "insufficient_stock"
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=workers) as executor:
            outcomes = [f.result() for f in [executor.submit(worker) for _ in range(workers)]]

        self.assertEqual(outcomes.count("ok"), 2)
        self.assertEqual(outcomes.count("insufficient_stock"), 2)
        line = CartItem.objects.get(cart__user=self.customer, variant=self.variant)
        self.assertEqual(line.quantity, 4)

    def test_postgres_concurrent_mixed_cart_and_wishlist_mutations_no_deadlock(self):
        cart_summary = services.add_to_cart(
            user=self.customer,
            product=self.product.pk,
            variant=self.variant.pk,
            quantity=1,
        )
        cart_item_id = cart_summary["items"][0]["id"]
        w_res = services.add_to_wishlist(
            user=self.customer,
            product=self.product.pk,
            variant=self.variant.pk,
        )
        w_item_id = w_res["item"]["id"]

        barrier = threading.Barrier(4)

        def run_move():
            _close_thread_db_connections()
            try:
                barrier.wait(timeout=10)
                services.move_wishlist_item_to_cart(
                    user=self.customer,
                    item_id=w_item_id,
                    quantity=2,
                )
                return "moved"
            finally:
                _close_thread_db_connections()

        def run_add():
            _close_thread_db_connections()
            try:
                barrier.wait(timeout=10)
                services.add_to_cart(
                    user=self.customer,
                    product=self.product.pk,
                    variant=self.variant.pk,
                    quantity=1,
                )
                return "added"
            finally:
                _close_thread_db_connections()

        def run_validate():
            _close_thread_db_connections()
            try:
                barrier.wait(timeout=10)
                services.validate_cart_for_checkout(user=self.customer)
                return "validated"
            finally:
                _close_thread_db_connections()

        def run_wishlist_add():
            _close_thread_db_connections()
            try:
                barrier.wait(timeout=10)
                services.add_to_wishlist(
                    user=self.customer,
                    product=self.other_product.pk,
                    variant=self.other_variant.pk,
                )
                return "wished"
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [
                executor.submit(run_move),
                executor.submit(run_add),
                executor.submit(run_validate),
                executor.submit(run_wishlist_add),
            ]
            results = [f.result() for f in futures]

        self.assertEqual(set(results), {"moved", "added", "validated", "wished"})
        self.assertFalse(WishlistItem.objects.filter(pk=w_item_id).exists())
        line = CartItem.objects.get(pk=cart_item_id)
        self.assertEqual(line.quantity, 4)

    def test_guest_merge_only_once(self):
        token = services.add_to_cart(user=None, product=self.product, variant=self.variant)["_issued_token"]
        barrier = threading.Barrier(2)

        def merge():
            try:
                barrier.wait(timeout=10)
                services.merge_guest_cart(user=self.customer, guest_token=token)
                return True
            except services.CartItemNotFoundError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual([f.result(timeout=20) for f in [pool.submit(merge) for _ in range(2)]],
                                  [True, False])
        self.assertEqual(services.get_cart_summary(user=self.customer)["total_quantity"], 1)
