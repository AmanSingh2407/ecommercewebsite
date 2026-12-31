"""PostgreSQL concurrency, locking, and database constraint tests for inventory.

Executed automatically only when the active Django test database backend is
``postgresql``. Safely skipped under SQLite unit test runs.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import threading
import unittest
import uuid

from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone

from catalog.models import Brand, Category, Product, ProductVariant
from inventory import services
from inventory.models import Inventory, StockMovement, StockReservation


def _close_thread_db_connections():
    connections.close_all()


@unittest.skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL concurrency tests require a PostgreSQL database backend.",
)
# PostgreSQL Inventory Locking & Reservation Tests
class InventoryPostgresConcurrencyTestCase(TransactionTestCase):
    """Real multi-threaded row-locking and DDL constraint verification on PostgreSQL."""

    def setUp(self):
        self.category = Category.objects.create(
            name="PG Electronics",
            slug=f"pg-elec-{uuid.uuid4().hex[:6]}",
            is_active=True,
        )
        self.brand = Brand.objects.create(
            name="PG Brand",
            slug=f"pg-brand-{uuid.uuid4().hex[:6]}",
            is_active=True,
        )
        self.product = Product.objects.create(
            name="PG Flagship Phone",
            sku=f"PG-PHONE-{uuid.uuid4().hex[:6]}",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku=f"PG-PHONE-256-{uuid.uuid4().hex[:4]}",
            attributes={"storage": "256GB"},
            is_active=True,
        )

    def tearDown(self):
        connections.close_all()
        super().tearDown()

    def _get_bounded_db_semaphore(self, target_requests: int) -> threading.BoundedSemaphore:
        """Respect PostgreSQL max_connections when launching high application request counts."""
        with connection.cursor() as cursor:
            cursor.execute("SHOW max_connections;")
            max_connections = int(cursor.fetchone()[0])
        safe_slots = max(2, min(target_requests, max_connections - 25, 40))
        return threading.BoundedSemaphore(safe_slots)

    def test_postgres_nullable_join_locking_for_unbranded_product_and_null_variant(self):
        unbranded = Product.objects.create(
            name="Unbranded PG Product",
            sku=f"PG-NOBRAND-{uuid.uuid4().hex[:6]}",
            category=self.category,
            brand=None,
            is_active=True,
        )
        inv = services.create_inventory(
            product=unbranded,
            variant=None,
            initial_quantity=5,
        )
        res = services.reserve_stock(
            product=unbranded,
            variant=None,
            quantity=2,
            reference_type="CHECKOUT",
            reference_id="CHK-PG-NOBRAND",
        )
        res, inv, mov = services.consume_reservation(reservation=res)
        self.assertEqual(inv.quantity, 3)
        self.assertEqual(mov.movement_type, StockMovement.MovementType.ORDER_FULFILLMENT)

    def test_concurrent_two_requests_last_unit_prevents_overselling(self):
        inv = services.create_inventory(product=self.product, initial_quantity=1)
        workers = 2
        barrier = threading.Barrier(workers)

        def _worker(idx: int):
            _close_thread_db_connections()
            barrier.wait()
            try:
                res = services.reserve_stock(
                    inventory=inv.pk,
                    quantity=1,
                    reference_type="CHECKOUT",
                    reference_id=f"CHK-TWO-{idx}",
                )
                return ("ok", res.pk)
            except services.InsufficientStockError:
                return ("insufficient", None)
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_worker, range(workers)))

        self.assertEqual(len([r for r in results if r[0] == "ok"]), 1)
        self.assertEqual(len([r for r in results if r[0] == "insufficient"]), 1)
        inv.refresh_from_db()
        self.assertEqual(inv.quantity, 1)
        self.assertEqual(inv.reserved_quantity, 1)

    def test_concurrent_last_unit_reservation_prevents_overselling(self):
        inv = services.create_inventory(product=self.product, initial_quantity=1)
        workers = 10
        barrier = threading.Barrier(workers)

        def _worker(idx: int):
            _close_thread_db_connections()
            barrier.wait()
            try:
                res = services.reserve_stock(
                    inventory=inv.pk,
                    quantity=1,
                    reference_type="CHECKOUT",
                    reference_id=f"CHK-LAST-{idx}",
                )
                return ("ok", res.pk)
            except services.InsufficientStockError:
                return ("insufficient", None)
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_worker, range(workers)))

        successes = [r for r in results if r[0] == "ok"]
        failures = [r for r in results if r[0] == "insufficient"]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), workers - 1)

        inv.refresh_from_db()
        self.assertEqual(inv.quantity, 1)
        self.assertEqual(inv.reserved_quantity, 1)
        self.assertEqual(inv.available_quantity, 0)

    def test_concurrent_100_application_requests_single_unit_respecting_pg_connections(self):
        """Launch 100 simultaneous application request threads gated safely below PG max_connections."""
        inv = services.create_inventory(product=self.product, initial_quantity=1)
        total_requests = 100
        request_barrier = threading.Barrier(total_requests)
        db_gate = self._get_bounded_db_semaphore(total_requests)

        def _worker(idx: int):
            _close_thread_db_connections()
            request_barrier.wait()
            with db_gate:
                try:
                    res = services.reserve_stock(
                        inventory=inv.pk,
                        quantity=1,
                        reference_type="CHECKOUT",
                        reference_id=f"CHK-100-{idx}",
                    )
                    return ("ok", res.pk)
                except services.InsufficientStockError:
                    return ("insufficient", None)
                finally:
                    _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=total_requests) as pool:
            results = list(pool.map(_worker, range(total_requests)))

        self.assertEqual(len([r for r in results if r[0] == "ok"]), 1)
        self.assertEqual(len([r for r in results if r[0] == "insufficient"]), 99)
        inv.refresh_from_db()
        self.assertEqual(inv.quantity, 1)
        self.assertEqual(inv.reserved_quantity, 1)
        self.assertEqual(inv.available_quantity, 0)

    def test_concurrent_cross_inventory_idempotency_conflict(self):
        other_product = Product.objects.create(
            name="PG Other Product",
            sku=f"PG-OTHER-{uuid.uuid4().hex[:6]}",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        inv_a = services.create_inventory(product=self.product, initial_quantity=10)
        inv_b = services.create_inventory(product=other_product, initial_quantity=10)

        for iteration in range(5):
            barrier = threading.Barrier(2)
            shared_key = f"pg-cross-inv-shared-key-{iteration}"

            def _reserve(inv_id, ref_id):
                _close_thread_db_connections()
                barrier.wait()
                try:
                    services.reserve_stock(
                        inventory=inv_id,
                        quantity=1,
                        reference_type="CHECKOUT",
                        reference_id=ref_id,
                        idempotency_key=shared_key,
                    )
                    return ("ok", inv_id)
                except services.InvalidInventoryInputError:
                    return ("conflict", inv_id)
                finally:
                    _close_thread_db_connections()

            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(_reserve, inv_a.pk, f"CHK-X-A-{iteration}")
                f2 = pool.submit(_reserve, inv_b.pk, f"CHK-X-B-{iteration}")
                outcomes = [f1.result(), f2.result()]

            wins = [o for o in outcomes if o[0] == "ok"]
            conflicts = [o for o in outcomes if o[0] == "conflict"]
            self.assertEqual(len(wins), 1)
            self.assertEqual(len(conflicts), 1)

            inv_a.refresh_from_db()
            inv_b.refresh_from_db()
            self.assertEqual(inv_a.reserved_quantity + inv_b.reserved_quantity, iteration + 1)

    def test_concurrent_expiry_vs_release_single_decrement(self):
        inv = services.create_inventory(product=self.product, initial_quantity=5)
        now = timezone.now()
        due = StockReservation.objects.create(
            inventory=inv,
            quantity=2,
            reference_type="CHECKOUT",
            reference_id="CHK-PG-EXPREL",
            status=StockReservation.Status.ACTIVE,
            expires_at=now + timedelta(seconds=10),
        )
        StockReservation.objects.filter(pk=due.pk).update(
            expires_at=now - timedelta(seconds=5)
        )
        Inventory.objects.filter(pk=inv.pk).update(reserved_quantity=2)
        barrier = threading.Barrier(2)
        eval_time = timezone.now()

        def _expire():
            _close_thread_db_connections()
            barrier.wait()
            try:
                services.expire_reservation(reservation=due.pk, now=eval_time)
                return "expired"
            except services.InvalidReservationStateError:
                return "state_error"
            finally:
                _close_thread_db_connections()

        def _release():
            _close_thread_db_connections()
            barrier.wait()
            try:
                services.release_reservation(reservation=due.pk)
                return "released"
            except services.InvalidReservationStateError:
                return "state_error"
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_exp = pool.submit(_expire)
            f_rel = pool.submit(_release)
            outcomes = {f_exp.result(), f_rel.result()}

        self.assertEqual(len(outcomes - {"state_error"}), 1)
        inv.refresh_from_db()
        self.assertEqual(inv.reserved_quantity, 0)
        self.assertEqual(inv.quantity, 5)

    def test_concurrent_limited_stock_multi_reservations(self):
        inv = services.create_inventory(product=self.product, initial_quantity=5)
        workers = 5
        barrier = threading.Barrier(workers)

        def _worker(idx: int):
            _close_thread_db_connections()
            barrier.wait()
            try:
                services.reserve_stock(
                    inventory=inv.pk,
                    quantity=2,
                    reference_type="CHECKOUT",
                    reference_id=f"CHK-LIM-{idx}",
                )
                return "ok"
            except services.InsufficientStockError:
                return "insufficient"
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_worker, range(workers)))

        self.assertEqual(results.count("ok"), 2)
        self.assertEqual(results.count("insufficient"), 3)

        inv.refresh_from_db()
        self.assertEqual(inv.reserved_quantity, 4)
        self.assertEqual(inv.available_quantity, 1)

    def test_concurrent_consume_and_release_single_terminal_outcome(self):
        inv = services.create_inventory(product=self.product, initial_quantity=10)
        res = services.reserve_stock(
            inventory=inv.pk,
            quantity=3,
            reference_type="CHECKOUT",
            reference_id="CHK-RACE-CR",
        )
        barrier = threading.Barrier(2)

        def _consume():
            _close_thread_db_connections()
            barrier.wait()
            try:
                services.consume_reservation(reservation=res.pk)
                return "consumed"
            except services.InvalidReservationStateError:
                return "state_error"
            finally:
                _close_thread_db_connections()

        def _release():
            _close_thread_db_connections()
            barrier.wait()
            try:
                services.release_reservation(reservation=res.pk)
                return "released"
            except services.InvalidReservationStateError:
                return "state_error"
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_c = pool.submit(_consume)
            fut_r = pool.submit(_release)
            outcomes = {fut_c.result(), fut_r.result()}

        self.assertEqual(outcomes - {"state_error"}, {"consumed"} if "consumed" in outcomes else {"released"})

        res.refresh_from_db()
        inv.refresh_from_db()
        self.assertEqual(inv.reserved_quantity, 0)
        if res.status == StockReservation.Status.CONSUMED:
            self.assertEqual(inv.quantity, 7)
            self.assertEqual(
                inv.movements.filter(
                    movement_type=StockMovement.MovementType.ORDER_FULFILLMENT
                ).count(),
                1,
            )
        else:
            self.assertEqual(res.status, StockReservation.Status.RELEASED)
            self.assertEqual(inv.quantity, 10)

    def test_concurrent_duplicate_inventory_creation_blocked_at_db_level(self):
        workers = 4
        barrier = threading.Barrier(workers)

        def _create(_idx: int):
            _close_thread_db_connections()
            barrier.wait()
            try:
                inv = services.create_inventory(
                    product=self.product.pk,
                    variant=None,
                    initial_quantity=5,
                )
                return ("created", inv.pk)
            except services.DuplicateInventoryError:
                return ("duplicate", None)
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_create, range(workers)))

        self.assertEqual(len([r for r in results if r[0] == "created"]), 1)
        self.assertEqual(len([r for r in results if r[0] == "duplicate"]), workers - 1)
        self.assertEqual(
            Inventory.objects.filter(product=self.product, variant__isnull=True).count(),
            1,
        )

    def test_concurrent_idempotency_key_reserve_deduplicates_cleanly(self):
        inv = services.create_inventory(
            product=self.product,
            variant=self.variant,
            initial_quantity=10,
        )
        workers = 6
        barrier = threading.Barrier(workers)

        def _reserve(_idx: int):
            _close_thread_db_connections()
            barrier.wait()
            try:
                res = services.reserve_stock(
                    inventory=inv.pk,
                    quantity=2,
                    reference_type="CHECKOUT",
                    reference_id="CHK-IDEM-PG",
                    idempotency_key="pg-idem-key-001",
                )
                return res.pk
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            res_ids = list(pool.map(_reserve, range(workers)))

        self.assertEqual(len(set(res_ids)), 1)
        inv.refresh_from_db()
        self.assertEqual(inv.reserved_quantity, 2)

    def test_concurrent_stock_out_vs_reservation_never_overcommits(self):
        inv = services.create_inventory(product=self.product, initial_quantity=5)
        barrier = threading.Barrier(2)

        def _reserve():
            _close_thread_db_connections()
            barrier.wait()
            try:
                services.reserve_stock(
                    inventory=inv.pk,
                    quantity=4,
                    reference_type="CHECKOUT",
                    reference_id="CHK-RACE-SO",
                )
                return "reserved"
            except services.InsufficientStockError:
                return "insufficient"
            finally:
                _close_thread_db_connections()

        def _stock_out():
            _close_thread_db_connections()
            barrier.wait()
            try:
                services.remove_stock(
                    inventory=inv.pk,
                    quantity=4,
                    reason="Concurrent warehouse dispatch",
                )
                return "removed"
            except services.InsufficientStockError:
                return "insufficient"
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_reserve)
            f2 = pool.submit(_stock_out)
            r1, r2 = f1.result(), f2.result()

        self.assertEqual(len([x for x in (r1, r2) if x != "insufficient"]), 1)
        inv.refresh_from_db()
        self.assertLessEqual(inv.reserved_quantity, inv.quantity)

    def test_concurrent_expiry_vs_consume_is_consistent(self):
        inv = services.create_inventory(product=self.product, initial_quantity=5)
        now = timezone.now()
        due = StockReservation.objects.create(
            inventory=inv,
            quantity=2,
            reference_type="CHECKOUT",
            reference_id="CHK-PG-EXP",
            status=StockReservation.Status.ACTIVE,
            expires_at=now + timedelta(seconds=10),
        )
        StockReservation.objects.filter(pk=due.pk).update(
            expires_at=now - timedelta(seconds=5)
        )
        inv.reserved_quantity = 2
        inv.save(update_fields=["reserved_quantity"])

        barrier = threading.Barrier(2)
        eval_time = timezone.now()

        def _expire():
            _close_thread_db_connections()
            barrier.wait()
            try:
                services.expire_reservation(reservation=due.pk, now=eval_time)
                return "expired"
            except services.InvalidReservationStateError:
                return "state_error"
            finally:
                _close_thread_db_connections()

        def _consume():
            _close_thread_db_connections()
            barrier.wait()
            try:
                services.consume_reservation(reservation=due.pk, now=eval_time)
                return "consumed"
            except services.InvalidReservationStateError:
                return "state_error"
            finally:
                _close_thread_db_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_exp = pool.submit(_expire)
            f_con = pool.submit(_consume)
            exp_res, con_res = f_exp.result(), f_con.result()

        self.assertEqual(exp_res, "expired")
        self.assertEqual(con_res, "state_error")
        inv.refresh_from_db()
        self.assertEqual(inv.reserved_quantity, 0)
        self.assertEqual(inv.quantity, 5)
