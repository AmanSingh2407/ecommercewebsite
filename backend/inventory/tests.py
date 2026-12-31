"""Comprehensive unit, service, API, RBAC, and Django Admin tests for inventory."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch
import uuid

from django.contrib import admin as django_admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status as drf_status
from rest_framework.test import APIClient

from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from catalog.models import Brand, Category, Product, ProductVariant
from inventory import services
from inventory.models import Inventory, StockMovement, StockReservation


User = get_user_model()


def _make_catalog_fixture(prefix: str = "inv"):
    """Create standard active category, brand, product, and variant fixtures."""
    category = Category.objects.create(
        name=f"{prefix.title()} Category",
        slug=f"{prefix}-cat-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    brand = Brand.objects.create(
        name=f"{prefix.title()} Brand",
        slug=f"{prefix}-brand-{uuid.uuid4().hex[:6]}",
        is_active=True,
    )
    simple_product = Product.objects.create(
        name=f"{prefix.title()} Simple Shirt",
        sku=f"{prefix.upper()}-SIMPLE-{uuid.uuid4().hex[:6]}",
        category=category,
        brand=brand,
        is_active=True,
    )
    variant_product = Product.objects.create(
        name=f"{prefix.title()} Sneaker",
        sku=f"{prefix.upper()}-VAR-{uuid.uuid4().hex[:6]}",
        category=category,
        brand=brand,
        is_active=True,
    )
    variant_a = ProductVariant.objects.create(
        product=variant_product,
        sku=f"{prefix.upper()}-SNK-42-{uuid.uuid4().hex[:4]}",
        attributes={"size": "42"},
        is_active=True,
    )
    variant_b = ProductVariant.objects.create(
        product=variant_product,
        sku=f"{prefix.upper()}-SNK-43-{uuid.uuid4().hex[:4]}",
        attributes={"size": "43"},
        is_active=True,
    )
    return category, brand, simple_product, variant_product, variant_a, variant_b


# Inventory Models Test Case
class InventoryModelsTestCase(TestCase):
    """Tests for Inventory, StockMovement, and StockReservation model rules and invariants."""

    def setUp(self):
        self.user = User.objects.create_user(
            email="inv_model_user@mindmanthan.com",
            password="StrongPassword123!",
            first_name="Model",
            is_active=True,
            is_staff=True,
        )
        (
            self.category,
            self.brand,
            self.simple_product,
            self.variant_product,
            self.variant_a,
            self.variant_b,
        ) = _make_catalog_fixture("model")

    def test_inventory_calculated_properties_and_statuses(self):
        inv = Inventory.objects.create(
            product=self.simple_product,
            variant=None,
            quantity=10,
            reserved_quantity=3,
            low_stock_threshold=8,
            track_inventory=True,
            is_active=True,
        )
        self.assertEqual(inv.available_quantity, 7)
        self.assertTrue(inv.is_in_stock)
        self.assertFalse(inv.is_out_of_stock)
        self.assertTrue(inv.is_low_stock)
        self.assertEqual(inv.stock_status, Inventory.StockStatus.LOW_STOCK)
        self.assertTrue(inv.can_fulfill(7))
        self.assertFalse(inv.can_fulfill(8))

        inv.low_stock_threshold = 5
        inv.save()
        self.assertFalse(inv.is_low_stock)
        self.assertEqual(inv.stock_status, Inventory.StockStatus.IN_STOCK)

        inv.reserved_quantity = 10
        inv.save()
        self.assertEqual(inv.available_quantity, 0)
        self.assertFalse(inv.is_in_stock)
        self.assertTrue(inv.is_out_of_stock)
        self.assertEqual(inv.stock_status, Inventory.StockStatus.OUT_OF_STOCK)

        inv.reserved_quantity = 0
        inv.track_inventory = False
        inv.save()
        self.assertEqual(inv.stock_status, Inventory.StockStatus.UNTRACKED)
        self.assertTrue(inv.is_in_stock)
        self.assertTrue(inv.can_fulfill(999))

        inv.is_active = False
        inv.save()
        self.assertEqual(inv.stock_status, Inventory.StockStatus.INACTIVE)
        self.assertFalse(inv.is_in_stock)
        self.assertFalse(inv.can_fulfill(1))

    def test_duplicate_product_and_variant_inventory_blocked(self):
        Inventory.objects.create(product=self.simple_product, variant=None, quantity=5)
        dup_product = Inventory(product=self.simple_product, variant=None, quantity=5)
        with self.assertRaises(ValidationError):
            dup_product.full_clean()
        with self.assertRaises(ValidationError):
            dup_product.save()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Inventory.objects.bulk_create([dup_product])

        Inventory.objects.create(
            product=self.variant_product, variant=self.variant_a, quantity=5
        )
        dup_variant = Inventory(
            product=self.variant_product, variant=self.variant_a, quantity=8
        )
        with self.assertRaises(ValidationError):
            dup_variant.full_clean()
        with self.assertRaises(ValidationError):
            dup_variant.save()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Inventory.objects.bulk_create([dup_variant])

    def test_variant_must_belong_to_product_and_counters_validated(self):
        mismatched = Inventory(
            product=self.simple_product,
            variant=self.variant_a,
            quantity=5,
        )
        with self.assertRaises(ValidationError):
            mismatched.full_clean()

        neg_qty = Inventory(product=self.simple_product, quantity=-1)
        with self.assertRaises(ValidationError):
            neg_qty.full_clean()

        reserved_gt_qty = Inventory(
            product=self.simple_product,
            quantity=3,
            reserved_quantity=4,
        )
        with self.assertRaises(ValidationError):
            reserved_gt_qty.full_clean()

        neg_threshold = Inventory(
            product=self.simple_product,
            quantity=5,
            low_stock_threshold=-2,
        )
        with self.assertRaises(ValidationError):
            neg_threshold.full_clean()

    def test_cannot_disable_tracking_or_deactivate_with_active_reservations(self):
        inv = Inventory.objects.create(
            product=self.simple_product,
            quantity=10,
            reserved_quantity=2,
            track_inventory=True,
            is_active=True,
        )
        inv.track_inventory = False
        with self.assertRaises(ValidationError):
            inv.full_clean()

        inv.track_inventory = True
        inv.is_active = False
        with self.assertRaises(ValidationError):
            inv.full_clean()

    def test_stock_movement_immutability_and_consistency(self):
        inv = Inventory.objects.create(product=self.simple_product, quantity=10)
        mov = StockMovement.objects.create(
            inventory=inv,
            movement_type=StockMovement.MovementType.INITIAL_STOCK,
            quantity=10,
            previous_quantity=0,
            new_quantity=10,
            reason="Initial load",
            changed_by=self.user,
        )

        # Updating a persisted StockMovement is forbidden
        mov.reason = "Tampered"
        with self.assertRaises(ValidationError):
            mov.save()

        # Deleting a persisted StockMovement is forbidden
        with self.assertRaises(ValidationError):
            mov.delete()

        # Queryset bulk/update/delete blocked
        with self.assertRaises(ValidationError):
            StockMovement.objects.filter(pk=mov.pk).update(reason="Tampered")
        with self.assertRaises(ValidationError):
            StockMovement.objects.filter(pk=mov.pk).delete()

        # Invalid directional balance fails validation
        bad_math = StockMovement(
            inventory=inv,
            movement_type=StockMovement.MovementType.STOCK_IN,
            quantity=5,
            previous_quantity=10,
            new_quantity=12,
        )
        with self.assertRaises(ValidationError):
            bad_math.full_clean()

        # Missing reason on DAMAGE or ADJUSTMENT fails
        bad_damage = StockMovement(
            inventory=inv,
            movement_type=StockMovement.MovementType.DAMAGE,
            quantity=2,
            previous_quantity=10,
            new_quantity=8,
            reason="   ",
        )
        with self.assertRaises(ValidationError):
            bad_damage.full_clean()

    def test_stock_reservation_validation_and_immutability(self):
        inv = Inventory.objects.create(product=self.simple_product, quantity=10)
        past_res = StockReservation(
            inventory=inv,
            quantity=2,
            reference_type="CHECKOUT",
            reference_id="CHK-PAST",
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        with self.assertRaises(ValidationError):
            past_res.full_clean()

        res = StockReservation.objects.create(
            inventory=inv,
            quantity=2,
            reference_type="CHECKOUT",
            reference_id="CHK-001",
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        res.quantity = 5
        with self.assertRaises(ValidationError):
            res.full_clean()

        with self.assertRaises(ValidationError):
            res.delete()


# Inventory Services Test Case
class InventoryServicesTestCase(TestCase):
    """Tests for Workflows A-G, rollback atomicity, expiry, and tracking/inactive policies."""

    def setUp(self):
        self.user = User.objects.create_user(
            email="inv_service_user@mindmanthan.com",
            password="StrongPassword123!",
            first_name="Service",
            is_active=True,
            is_staff=True,
        )
        (
            self.category,
            self.brand,
            self.simple_product,
            self.variant_product,
            self.variant_a,
            self.variant_b,
        ) = _make_catalog_fixture("svc")

    def test_workflow_a_initialization_and_no_variant_fallback(self):
        inv_simple = services.create_inventory(
            product=self.simple_product,
            initial_quantity=25,
            low_stock_threshold=5,
            changed_by=self.user,
        )
        self.assertEqual(inv_simple.quantity, 25)
        self.assertEqual(inv_simple.movements.count(), 1)
        init_mov = inv_simple.movements.first()
        self.assertEqual(init_mov.movement_type, StockMovement.MovementType.INITIAL_STOCK)
        self.assertEqual(init_mov.previous_quantity, 0)
        self.assertEqual(init_mov.new_quantity, 25)

        inv_zero = services.create_inventory(
            product=self.variant_product,
            variant=self.variant_a,
            initial_quantity=0,
        )
        self.assertEqual(inv_zero.movements.count(), 0)

        with self.assertRaises(services.DuplicateInventoryError):
            services.create_inventory(product=self.simple_product, initial_quantity=5)

        # Parent-level record exists on variant_product, yet variant_b has NO record:
        # resolve_inventory & get_stock_availability MUST NOT fall back to parent!
        services.create_inventory(product=self.variant_product, initial_quantity=50)
        with self.assertRaises(services.InventoryNotFoundError):
            services.resolve_inventory(product=self.variant_product, variant=self.variant_b)
        with self.assertRaises(services.InventoryNotFoundError):
            services.get_stock_availability(
                product=self.variant_product, variant=self.variant_b
            )

    def test_workflow_b_stock_in_out_damage_return_and_adjustment(self):
        inv = services.create_inventory(
            product=self.simple_product,
            initial_quantity=20,
            low_stock_threshold=5,
            changed_by=self.user,
        )

        inv, mov_in = services.add_stock(
            inventory=inv,
            quantity=10,
            reason="Supplier restock",
            reference_type="PO",
            reference_id="PO-1001",
            changed_by=self.user,
        )
        self.assertEqual(inv.quantity, 30)
        self.assertEqual(mov_in.movement_type, StockMovement.MovementType.STOCK_IN)

        inv, mov_out = services.remove_stock(
            inventory=inv,
            quantity=5,
            reason="Offline dispatch",
            changed_by=self.user,
        )
        self.assertEqual(inv.quantity, 25)
        self.assertEqual(mov_out.movement_type, StockMovement.MovementType.STOCK_OUT)

        with self.assertRaises(services.InvalidInventoryInputError):
            services.record_damaged_stock(inventory=inv, quantity=2, reason="  ")

        inv, mov_dmg = services.record_damaged_stock(
            inventory=inv,
            quantity=3,
            reason="Water damage in warehouse",
            changed_by=self.user,
        )
        self.assertEqual(inv.quantity, 22)
        self.assertEqual(mov_dmg.movement_type, StockMovement.MovementType.DAMAGE)

        inv, mov_ret = services.restock_returned_items(
            inventory=inv,
            quantity=2,
            reference_id="RET-55",
            changed_by=self.user,
        )
        self.assertEqual(inv.quantity, 24)
        self.assertEqual(mov_ret.movement_type, StockMovement.MovementType.RETURN)

        with self.assertRaises(services.InvalidInventoryInputError):
            services.adjust_stock(inventory=inv, new_quantity=24, reason="No change")

        inv, mov_adj = services.adjust_stock(
            inventory=inv,
            new_quantity=18,
            reason="Cycle count shrinkage",
            changed_by=self.user,
        )
        self.assertEqual(inv.quantity, 18)
        self.assertEqual(mov_adj.movement_type, StockMovement.MovementType.ADJUSTMENT)
        self.assertEqual(mov_adj.quantity, 6)
        self.assertEqual(mov_adj.previous_quantity, 24)
        self.assertEqual(mov_adj.new_quantity, 18)

        with self.assertRaises(services.InsufficientStockError):
            services.remove_stock(inventory=inv, quantity=19)

    def test_workflow_c_and_d_reservation_consume_and_release(self):
        inv = services.create_inventory(
            product=self.simple_product,
            initial_quantity=10,
            low_stock_threshold=3,
        )

        # Reserve 4 units -> NO StockMovement created
        res1 = services.reserve_stock(
            product=self.simple_product,
            quantity=4,
            reference_type="CHECKOUT",
            reference_id="CHK-101",
            idempotency_key="idem-chk-101",
        )
        inv.refresh_from_db()
        self.assertEqual(inv.quantity, 10)
        self.assertEqual(inv.reserved_quantity, 4)
        self.assertEqual(inv.available_quantity, 6)
        self.assertEqual(inv.movements.count(), 1)  # Only INITIAL_STOCK

        # Idempotent replay returns exact same reservation without doubling reserve
        res1_replay = services.reserve_stock(
            product=self.simple_product,
            quantity=4,
            reference_type="CHECKOUT",
            reference_id="CHK-101",
            idempotency_key="idem-chk-101",
        )
        self.assertEqual(res1_replay.pk, res1.pk)
        inv.refresh_from_db()
        self.assertEqual(inv.reserved_quantity, 4)

        # Mismatched idempotency key parameters rejected
        with self.assertRaises(services.InvalidInventoryInputError):
            services.reserve_stock(
                product=self.simple_product,
                quantity=3,
                reference_type="CHECKOUT",
                reference_id="CHK-101",
                idempotency_key="idem-chk-101",
            )

        # Overselling prevention: cannot reserve 7 when only 6 available
        with self.assertRaises(services.InsufficientStockError):
            services.reserve_stock(
                product=self.simple_product,
                quantity=7,
                reference_type="CHECKOUT",
                reference_id="CHK-102",
            )

        # Cannot adjust physical stock below active reserved_quantity (4)
        with self.assertRaises(services.InsufficientStockError):
            services.adjust_stock(
                inventory=inv,
                new_quantity=3,
                reason="Invalid reduction below reserved holds",
            )

        # Consume res1 -> deducts quantity (10->6) & reserved (4->0) & adds ORDER_FULFILLMENT
        res1, inv, fulfill_mov = services.consume_reservation(
            reservation=res1,
            reference_type="ORDER",
            reference_id="ORD-9001",
            changed_by=self.user,
        )
        self.assertEqual(res1.status, StockReservation.Status.CONSUMED)
        self.assertEqual(inv.quantity, 6)
        self.assertEqual(inv.reserved_quantity, 0)
        self.assertEqual(inv.available_quantity, 6)
        self.assertEqual(
            fulfill_mov.movement_type, StockMovement.MovementType.ORDER_FULFILLMENT
        )
        self.assertEqual(fulfill_mov.quantity, 4)

        # Consumed reservation cannot be released; re-consuming is idempotent
        with self.assertRaises(services.InvalidReservationStateError):
            services.release_reservation(reservation=res1)
        res1_again, inv_again, _ = services.consume_reservation(reservation=res1)
        self.assertEqual(res1_again.status, StockReservation.Status.CONSUMED)
        self.assertEqual(inv_again.quantity, 6)

        # Reserve and release flow
        res2 = services.reserve_stock(
            inventory=inv,
            quantity=5,
            reference_type="CHECKOUT",
            reference_id="CHK-103",
        )
        inv.refresh_from_db()
        self.assertEqual(inv.available_quantity, 1)

        res2 = services.release_reservation(reservation=res2)
        inv.refresh_from_db()
        self.assertEqual(res2.status, StockReservation.Status.RELEASED)
        self.assertEqual(inv.quantity, 6)
        self.assertEqual(inv.reserved_quantity, 0)
        self.assertEqual(inv.available_quantity, 6)

        # Released reservation cannot be consumed
        with self.assertRaises(services.InvalidReservationStateError):
            services.consume_reservation(reservation=res2)

    def test_workflow_e_expiry_lazy_batch_and_management_command(self):
        inv = services.create_inventory(
            product=self.simple_product,
            initial_quantity=5,
        )
        now = timezone.now()
        past_res = StockReservation.objects.create(
            inventory=inv,
            quantity=5,
            reference_type="CHECKOUT",
            reference_id="CHK-EXPIRED",
            status=StockReservation.Status.ACTIVE,
            expires_at=now + timedelta(seconds=10),
        )
        inv.reserved_quantity = 5
        inv.save(update_fields=["reserved_quantity"])

        future_now = now + timedelta(minutes=5)

        # Read-only availability check shows 5 available without mutating DB
        avail = services.get_stock_availability(
            product=self.simple_product,
            requested_quantity=5,
            now=future_now,
        )
        self.assertTrue(avail["can_fulfill"])
        self.assertEqual(avail["available_quantity"], 5)
        past_res.refresh_from_db()
        self.assertEqual(past_res.status, StockReservation.Status.ACTIVE)

        # Consuming past expiry fails cleanly without releasing via wrong path
        with self.assertRaises(services.InvalidReservationStateError):
            services.consume_reservation(reservation=past_res, now=future_now)
        past_res.refresh_from_db()
        self.assertEqual(past_res.status, StockReservation.Status.ACTIVE)

        # Lazy expiry during reserve_stock frees expired hold cleanly
        new_res = services.reserve_stock(
            inventory=inv,
            quantity=3,
            reference_type="CHECKOUT",
            reference_id="CHK-NEW",
            now=future_now,
        )
        past_res.refresh_from_db()
        inv.refresh_from_db()
        self.assertEqual(past_res.status, StockReservation.Status.EXPIRED)
        self.assertEqual(new_res.status, StockReservation.Status.ACTIVE)
        self.assertEqual(inv.reserved_quantity, 3)
        self.assertEqual(inv.available_quantity, 2)

        # Management command batch expiry on due reservations
        StockReservation.objects.filter(pk=new_res.pk).update(
            expires_at=timezone.now() - timedelta(minutes=2)
        )
        call_command("expire_stock_reservations")
        new_res.refresh_from_db()
        inv.refresh_from_db()
        self.assertEqual(new_res.status, StockReservation.Status.EXPIRED)
        self.assertEqual(inv.reserved_quantity, 0)
        self.assertEqual(inv.available_quantity, 5)

    def test_workflow_f_and_g_untracked_and_inactive_catalog_hierarchy(self):
        inv = services.create_inventory(
            product=self.simple_product,
            initial_quantity=0,
            track_inventory=False,
            is_active=True,
        )
        avail = services.get_stock_availability(
            product=self.simple_product, requested_quantity=50
        )
        self.assertEqual(avail["stock_status"], Inventory.StockStatus.UNTRACKED)
        self.assertTrue(avail["is_available"])
        self.assertTrue(avail["can_fulfill"])

        # Reservations blocked when tracking is disabled
        with self.assertRaises(services.InvalidInventoryInputError):
            services.reserve_stock(
                inventory=inv,
                quantity=2,
                reference_type="CHECKOUT",
                reference_id="CHK-UNTRACKED",
            )

        # Inactive Brand / Category / Product makes item INACTIVE even when untracked
        self.brand.is_active = False
        self.brand.save()
        avail_inactive_brand = services.get_stock_availability(
            product=self.simple_product
        )
        self.assertEqual(avail_inactive_brand["stock_status"], Inventory.StockStatus.INACTIVE)
        self.assertFalse(avail_inactive_brand["is_available"])
        self.assertFalse(avail_inactive_brand["can_fulfill"])

        self.brand.is_active = True
        self.brand.save()
        self.category.is_active = False
        self.category.save()
        avail_inactive_cat = services.get_stock_availability(
            product=self.simple_product
        )
        self.assertEqual(avail_inactive_cat["stock_status"], Inventory.StockStatus.INACTIVE)
        self.assertFalse(avail_inactive_cat["is_available"])

        # Re-enable catalog and test inactive inventory record
        self.category.is_active = True
        self.category.save()
        services.update_inventory_configuration(inventory=inv, is_active=False)
        avail_inactive_inv = services.get_stock_availability(
            product=self.simple_product
        )
        self.assertEqual(avail_inactive_inv["stock_status"], Inventory.StockStatus.INACTIVE)
        self.assertFalse(avail_inactive_inv["is_available"])

    def test_atomic_rollback_when_stock_movement_creation_fails(self):
        inv = services.create_inventory(
            product=self.simple_product,
            initial_quantity=10,
        )
        with patch(
            "inventory.services._record_stock_movement",
            side_effect=RuntimeError("Simulated audit write crash"),
        ):
            with self.assertRaises(RuntimeError):
                services.add_stock(inventory=inv, quantity=5, reason="Should roll back")

        inv.refresh_from_db()
        self.assertEqual(inv.quantity, 10)
        self.assertEqual(inv.movements.count(), 1)

    def test_idempotency_replays_across_terminal_states_and_cross_inventory(self):
        other_product = Product.objects.create(
            name="Other Jacket",
            sku=f"OTHER-JKT-{uuid.uuid4().hex[:6]}",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        inv_a = services.create_inventory(product=self.simple_product, initial_quantity=10)
        inv_b = services.create_inventory(product=other_product, initial_quantity=10)

        res_a = services.reserve_stock(
            inventory=inv_a,
            quantity=2,
            reference_type="CHECKOUT",
            reference_id="CHK-IDEM-TERM",
            idempotency_key="shared-key-1",
        )
        # Cross-inventory replay rejected cleanly
        with self.assertRaises(services.InvalidInventoryInputError):
            services.reserve_stock(
                inventory=inv_b,
                quantity=2,
                reference_type="CHECKOUT",
                reference_id="CHK-IDEM-TERM",
                idempotency_key="shared-key-1",
            )
        inv_b.refresh_from_db()
        self.assertEqual(inv_b.reserved_quantity, 0)

        # Due ACTIVE hold cannot be replayed as valid hold
        now = timezone.now()
        StockReservation.objects.filter(pk=res_a.pk).update(
            expires_at=now - timedelta(seconds=5)
        )
        with self.assertRaises(services.InvalidReservationStateError):
            services.reserve_stock(
                inventory=inv_a,
                quantity=2,
                reference_type="CHECKOUT",
                reference_id="CHK-IDEM-TERM",
                idempotency_key="shared-key-1",
                now=now,
            )

        # EXPIRED replay rejected
        services.expire_reservation(reservation=res_a, now=now)
        with self.assertRaises(services.InvalidReservationStateError):
            services.reserve_stock(
                inventory=inv_a,
                quantity=2,
                reference_type="CHECKOUT",
                reference_id="CHK-IDEM-TERM",
                idempotency_key="shared-key-1",
            )

        # RELEASED replay rejected
        res_rel = services.reserve_stock(
            inventory=inv_a,
            quantity=1,
            reference_type="CHECKOUT",
            reference_id="CHK-IDEM-REL",
            idempotency_key="key-released",
        )
        services.release_reservation(reservation=res_rel)
        with self.assertRaises(services.InvalidReservationStateError):
            services.reserve_stock(
                inventory=inv_a,
                quantity=1,
                reference_type="CHECKOUT",
                reference_id="CHK-IDEM-REL",
                idempotency_key="key-released",
            )

        # CONSUMED replay rejected
        res_con = services.reserve_stock(
            inventory=inv_a,
            quantity=1,
            reference_type="CHECKOUT",
            reference_id="CHK-IDEM-CON",
            idempotency_key="key-consumed",
        )
        services.consume_reservation(reservation=res_con)
        with self.assertRaises(services.InvalidReservationStateError):
            services.reserve_stock(
                inventory=inv_a,
                quantity=1,
                reference_type="CHECKOUT",
                reference_id="CHK-IDEM-CON",
                idempotency_key="key-consumed",
            )

    def test_consume_retry_returns_exact_movement_even_without_reference_id(self):
        inv = services.create_inventory(product=self.simple_product, initial_quantity=5)
        res = services.reserve_stock(
            inventory=inv,
            quantity=2,
            reference_type="CHECKOUT",
            reference_id="CHK-CONS-TAG",
        )
        _, inv_1, mov_1 = services.consume_reservation(
            reservation=res,
            reference_type="ORDER",
            reference_id="ORD-CUSTOM-999",
        )
        _, inv_2, mov_2 = services.consume_reservation(reservation=res)
        self.assertIsNotNone(mov_1)
        self.assertIsNotNone(mov_2)
        self.assertEqual(mov_1.pk, mov_2.pk)
        self.assertEqual(inv_1.quantity, 3)
        self.assertEqual(inv_2.quantity, 3)

    def test_reserved_quantity_underflow_raises_consistency_error(self):
        inv = services.create_inventory(product=self.simple_product, initial_quantity=10)
        res = services.reserve_stock(
            inventory=inv,
            quantity=3,
            reference_type="CHECKOUT",
            reference_id="CHK-UNDERFLOW",
        )
        # Corrupt reserved_quantity below reservation magnitude directly in DB
        Inventory.objects.filter(pk=inv.pk).update(reserved_quantity=1)

        with self.assertRaises(services.InvalidReservationStateError):
            services.release_reservation(reservation=res)

        StockReservation.objects.filter(pk=res.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )
        with self.assertRaises(services.InvalidReservationStateError):
            services.expire_reservation(reservation=res)

    def test_product_and_variant_stock_isolation(self):
        inv_parent = services.create_inventory(product=self.variant_product, initial_quantity=20)
        inv_var_a = services.create_inventory(
            product=self.variant_product, variant=self.variant_a, initial_quantity=6
        )
        inv_var_b = services.create_inventory(
            product=self.variant_product, variant=self.variant_b, initial_quantity=8
        )

        res_a = services.reserve_stock(
            product=self.variant_product,
            variant=self.variant_a,
            quantity=4,
            reference_type="CHECKOUT",
            reference_id="CHK-ISO-A",
        )
        services.consume_reservation(reservation=res_a)

        inv_parent.refresh_from_db()
        inv_var_a.refresh_from_db()
        inv_var_b.refresh_from_db()
        self.assertEqual(inv_parent.quantity, 20)
        self.assertEqual(inv_var_a.quantity, 2)
        self.assertEqual(inv_var_b.quantity, 8)


# Inventory API Test Case
class InventoryAPITestCase(TestCase):
    """Tests for REST API endpoints, RBAC enforcement, public availability, search/filter/pagination."""

    def setUp(self):
        self.client = APIClient()
        self.plain_user = User.objects.create_user(
            email="plain_shopper@mindmanthan.com",
            password="StrongPassword123!",
            first_name="Plain",
            is_active=True,
        )
        self.viewer_user = User.objects.create_user(
            email="inv_viewer@mindmanthan.com",
            password="StrongPassword123!",
            first_name="Viewer",
            is_active=True,
        )
        self.granular_stock_in_user = User.objects.create_user(
            email="inv_stockin@mindmanthan.com",
            password="StrongPassword123!",
            first_name="Receiver",
            is_active=True,
        )
        self.manager_user = User.objects.create_user(
            email="inv_manager@mindmanthan.com",
            password="StrongPassword123!",
            first_name="Manager",
            is_active=True,
        )

        # Baseline seed_rbac codes + granular codes
        p_view = Permission.objects.create(
            name="View Stock",
            code="inventory.stock.view",
            module="inventory",
            action="stock.view",
            is_active=True,
        )
        p_update = Permission.objects.create(
            name="Update Stock",
            code="inventory.stock.update",
            module="inventory",
            action="stock.update",
            is_active=True,
        )
        p_granular_in = Permission.objects.create(
            name="Stock In",
            code="inventory.stock_in",
            module="inventory",
            action="stock_in",
            is_active=True,
        )

        role_viewer = Role.objects.create(name="Inv Viewer", code="inv_viewer", is_active=True)
        role_receiver = Role.objects.create(
            name="Inv Receiver", code="inv_receiver", is_active=True
        )
        role_manager = Role.objects.create(
            name="Inv Manager", code="inv_manager", is_active=True
        )

        RolePermission.objects.create(role=role_viewer, permission=p_view)
        RolePermission.objects.create(role=role_receiver, permission=p_view)
        RolePermission.objects.create(role=role_receiver, permission=p_granular_in)
        RolePermission.objects.create(role=role_manager, permission=p_view)
        RolePermission.objects.create(role=role_manager, permission=p_update)

        UserRoleAssignment.objects.create(
            user=self.viewer_user, role=role_viewer, is_active=True
        )
        UserRoleAssignment.objects.create(
            user=self.granular_stock_in_user, role=role_receiver, is_active=True
        )
        UserRoleAssignment.objects.create(
            user=self.manager_user, role=role_manager, is_active=True
        )

        (
            self.category,
            self.brand,
            self.simple_product,
            self.variant_product,
            self.variant_a,
            self.variant_b,
        ) = _make_catalog_fixture("api")

        self.inv_simple = services.create_inventory(
            product=self.simple_product,
            initial_quantity=12,
            low_stock_threshold=5,
        )
        self.inv_variant_a = services.create_inventory(
            product=self.variant_product,
            variant=self.variant_a,
            initial_quantity=3,
            low_stock_threshold=5,
        )
        self.inv_variant_out = services.create_inventory(
            product=self.variant_product,
            variant=self.variant_b,
            initial_quantity=0,
            low_stock_threshold=2,
        )

    def test_rbac_enforcement_across_staff_endpoints(self):
        list_url = reverse("inventory:inventory-list")
        stock_in_url = reverse(
            "inventory:inventory-stock-in", kwargs={"pk": self.inv_simple.pk}
        )
        stock_out_url = reverse(
            "inventory:inventory-stock-out", kwargs={"pk": self.inv_simple.pk}
        )

        # Unauthenticated -> 401
        resp_anon = self.client.get(list_url)
        self.assertEqual(resp_anon.status_code, drf_status.HTTP_401_UNAUTHORIZED)

        # User without inventory role -> 403
        self.client.force_authenticate(user=self.plain_user)
        resp_plain = self.client.get(list_url)
        self.assertEqual(resp_plain.status_code, drf_status.HTTP_403_FORBIDDEN)

        # Viewer can read, cannot mutate -> 403 on stock-in
        self.client.force_authenticate(user=self.viewer_user)
        self.assertEqual(self.client.get(list_url).status_code, drf_status.HTTP_200_OK)
        self.assertEqual(
            self.client.post(stock_in_url, {"quantity": 5}, format="json").status_code,
            drf_status.HTTP_403_FORBIDDEN,
        )

        # Granular stock-in role can stock-in, cannot stock-out -> 403 on stock-out
        self.client.force_authenticate(user=self.granular_stock_in_user)
        resp_in = self.client.post(
            stock_in_url,
            {"quantity": 4, "reason": "Inbound pallet"},
            format="json",
        )
        self.assertEqual(resp_in.status_code, drf_status.HTTP_200_OK)
        self.assertEqual(resp_in.data["inventory"]["quantity"], 16)
        self.assertEqual(
            self.client.post(stock_out_url, {"quantity": 1}, format="json").status_code,
            drf_status.HTTP_403_FORBIDDEN,
        )

    def test_public_availability_endpoint(self):
        url = reverse("inventory:public-availability")
        resp = self.client.get(
            url, {"product_id": str(self.simple_product.pk), "quantity": 5}
        )
        self.assertEqual(resp.status_code, drf_status.HTTP_200_OK)
        self.assertTrue(resp.data["is_available"])
        self.assertTrue(resp.data["can_fulfill"])
        self.assertEqual(resp.data["available_quantity"], 12)
        self.assertNotIn("reserved_quantity", resp.data)
        self.assertNotIn("quantity", resp.data)

        # Variant endpoint without parent fallback
        variant_b_2 = ProductVariant.objects.create(
            product=self.variant_product,
            sku="API-VAR-MISSING-INV",
            attributes={"size": "44"},
            is_active=True,
        )
        resp_missing = self.client.get(
            url,
            {
                "product_id": str(self.variant_product.pk),
                "variant_id": str(variant_b_2.pk),
            },
        )
        self.assertEqual(resp_missing.status_code, drf_status.HTTP_404_NOT_FOUND)

        # Inactive variant returns INACTIVE with available_quantity masked to 0
        self.variant_a.is_active = False
        self.variant_a.save()
        resp_inactive = self.client.get(
            url,
            {
                "product_id": str(self.variant_product.pk),
                "variant_id": str(self.variant_a.pk),
            },
        )
        self.assertEqual(resp_inactive.status_code, drf_status.HTTP_200_OK)
        self.assertEqual(resp_inactive.data["stock_status"], Inventory.StockStatus.INACTIVE)
        self.assertFalse(resp_inactive.data["is_available"])
        self.assertEqual(resp_inactive.data["available_quantity"], 0)

    def test_inventory_create_patch_guard_delete_block_and_actions(self):
        self.client.force_authenticate(user=self.manager_user)
        list_url = reverse("inventory:inventory-list")

        new_prod = Product.objects.create(
            name="Fresh Desk",
            sku="API-DESK-100",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        resp_create = self.client.post(
            list_url,
            {
                "product": str(new_prod.pk),
                "initial_quantity": 15,
                "low_stock_threshold": 4,
            },
            format="json",
        )
        self.assertEqual(resp_create.status_code, drf_status.HTTP_201_CREATED)
        inv_id = resp_create.data["id"]

        detail_url = reverse("inventory:inventory-detail", kwargs={"pk": inv_id})

        # Direct counter tamper via PATCH rejected with 400
        resp_tamper = self.client.patch(detail_url, {"quantity": 999}, format="json")
        self.assertEqual(resp_tamper.status_code, drf_status.HTTP_400_BAD_REQUEST)

        # Safe configuration update works
        resp_patch = self.client.patch(
            detail_url, {"low_stock_threshold": 6}, format="json"
        )
        self.assertEqual(resp_patch.status_code, drf_status.HTTP_200_OK)
        self.assertEqual(resp_patch.data["low_stock_threshold"], 6)

        # DELETE intentionally blocked: 401 anon, 403 unauthorized/viewer, 405 authorized manager
        self.client.force_authenticate(user=None)
        self.assertEqual(
            self.client.delete(detail_url).status_code, drf_status.HTTP_401_UNAUTHORIZED
        )
        self.client.force_authenticate(user=self.plain_user)
        self.assertEqual(
            self.client.delete(detail_url).status_code, drf_status.HTTP_403_FORBIDDEN
        )
        self.client.force_authenticate(user=self.viewer_user)
        self.assertEqual(
            self.client.delete(detail_url).status_code, drf_status.HTTP_403_FORBIDDEN
        )
        self.client.force_authenticate(user=self.manager_user)
        resp_delete = self.client.delete(detail_url)
        self.assertEqual(resp_delete.status_code, drf_status.HTTP_405_METHOD_NOT_ALLOWED)

        # Adjust stock & inspect movements/reservations
        adjust_url = reverse("inventory:inventory-adjust-stock", kwargs={"pk": inv_id})
        resp_adj = self.client.post(
            adjust_url,
            {"new_quantity": 10, "reason": "Manual audit count"},
            format="json",
        )
        self.assertEqual(resp_adj.status_code, drf_status.HTTP_200_OK)
        self.assertEqual(resp_adj.data["inventory"]["quantity"], 10)
        self.assertEqual(
            resp_adj.data["movement"]["movement_type"], StockMovement.MovementType.ADJUSTMENT
        )

        # Deactivate fails with 409 if active reservation exists, succeeds once released
        res = services.reserve_stock(
            inventory=inv_id,
            quantity=2,
            reference_type="CHECKOUT",
            reference_id="CHK-DEACT",
        )
        deact_url = reverse("inventory:inventory-deactivate", kwargs={"pk": inv_id})
        self.assertEqual(
            self.client.post(deact_url).status_code, drf_status.HTTP_409_CONFLICT
        )

        res_url = reverse("inventory:inventory-reservations", kwargs={"pk": inv_id})
        resp_res = self.client.get(res_url, {"status": "ACTIVE"})
        self.assertEqual(resp_res.status_code, drf_status.HTTP_200_OK)
        self.assertEqual(resp_res.data["count"], 1)

        services.release_reservation(reservation=res)
        resp_deact_ok = self.client.post(deact_url)
        self.assertEqual(resp_deact_ok.status_code, drf_status.HTTP_200_OK)
        self.assertFalse(resp_deact_ok.data["is_active"])

        mov_url = reverse("inventory:inventory-movements", kwargs={"pk": inv_id})
        resp_mov = self.client.get(mov_url)
        self.assertEqual(resp_mov.status_code, drf_status.HTTP_200_OK)
        self.assertEqual(resp_mov.data["count"], 2)  # INITIAL_STOCK + ADJUSTMENT

    def test_search_filtering_ordering_low_and_out_of_stock_endpoints(self):
        self.client.force_authenticate(user=self.viewer_user)
        list_url = reverse("inventory:inventory-list")

        resp_search = self.client.get(list_url, {"search": "Simple Shirt"})
        self.assertEqual(resp_search.status_code, drf_status.HTTP_200_OK)
        self.assertEqual(resp_search.data["count"], 1)

        resp_status = self.client.get(list_url, {"stock_status": "LOW_STOCK"})
        self.assertEqual(resp_status.status_code, drf_status.HTTP_200_OK)
        self.assertEqual(resp_status.data["count"], 1)

        resp_bad_status = self.client.get(list_url, {"stock_status": "BOGUS"})
        self.assertEqual(resp_bad_status.status_code, drf_status.HTTP_400_BAD_REQUEST)

        resp_ordered = self.client.get(
            list_url, {"ordering": "available_quantity", "page_size": 2}
        )
        self.assertEqual(resp_ordered.status_code, drf_status.HTTP_200_OK)
        self.assertEqual(len(resp_ordered.data["results"]), 2)
        self.assertEqual(resp_ordered.data["results"][0]["available_quantity"], 0)

        low_url = reverse("inventory:inventory-low-stock")
        out_url = reverse("inventory:inventory-out-of-stock")
        self.assertEqual(self.client.get(low_url).data["count"], 1)
        self.assertEqual(self.client.get(out_url).data["count"], 1)

    def test_expired_reservation_availability_consistent_across_staff_and_public_apis(self):
        self.client.force_authenticate(user=self.manager_user)
        variant_c = ProductVariant.objects.create(
            product=self.variant_product,
            sku="API-SNK-45-ISO",
            attributes={"size": "45"},
            is_active=True,
        )
        inv = services.create_inventory(
            product=self.variant_product,
            variant=variant_c,
            initial_quantity=5,
            low_stock_threshold=2,
        )
        now = timezone.now()
        due = StockReservation.objects.create(
            inventory=inv,
            quantity=5,
            reference_type="CHECKOUT",
            reference_id="CHK-VIEW-SYNC",
            status=StockReservation.Status.ACTIVE,
            expires_at=now + timedelta(seconds=10),
        )
        StockReservation.objects.filter(pk=due.pk).update(
            expires_at=now - timedelta(minutes=1)
        )
        Inventory.objects.filter(pk=inv.pk).update(reserved_quantity=5)

        pub_resp = self.client.get(
            reverse("inventory:public-availability"),
            {"product_id": str(self.variant_product.pk), "variant_id": str(variant_c.pk)},
        )
        staff_detail = self.client.get(
            reverse("inventory:inventory-detail", kwargs={"pk": inv.pk})
        )
        out_resp = self.client.get(reverse("inventory:inventory-out-of-stock"))

        self.assertEqual(pub_resp.data["available_quantity"], 5)
        self.assertEqual(staff_detail.data["available_quantity"], 5)
        self.assertEqual(staff_detail.data["reserved_quantity"], 0)
        self.assertEqual(staff_detail.data["stock_status"], Inventory.StockStatus.IN_STOCK)
        out_ids = [item["id"] for item in out_resp.data["results"]]
        self.assertNotIn(str(inv.pk), out_ids)


# Inventory Admin Test Case
class InventoryAdminTestCase(TestCase):
    """Tests ensuring Django Admin routes mutations through services and blocks unsafe edits/deletes."""

    def setUp(self):
        self.superuser = User.objects.create_superuser(
            email="inv_superadmin@mindmanthan.com",
            password="StrongPassword123!",
            first_name="Super",
        )
        self.client.force_login(self.superuser)
        (
            self.category,
            self.brand,
            self.simple_product,
            self.variant_product,
            self.variant_a,
            _,
        ) = _make_catalog_fixture("adm")

    def test_admin_add_routes_through_service_and_records_initial_movement(self):
        add_url = reverse("admin:inventory_inventory_add")
        resp = self.client.post(
            add_url,
            {
                "product": str(self.simple_product.pk),
                "variant": "",
                "quantity": 14,
                "low_stock_threshold": 3,
                "track_inventory": "on",
                "is_active": "on",
            },
        )
        self.assertEqual(resp.status_code, 302)
        inv = Inventory.objects.get(product=self.simple_product, variant__isnull=True)
        self.assertEqual(inv.quantity, 14)
        self.assertEqual(inv.movements.count(), 1)
        self.assertEqual(
            inv.movements.first().movement_type, StockMovement.MovementType.INITIAL_STOCK
        )

    def test_admin_permissions_and_reservation_expiry_action(self):
        inv = services.create_inventory(product=self.simple_product, initial_quantity=5)
        now = timezone.now()
        due_res = StockReservation.objects.create(
            inventory=inv,
            quantity=2,
            reference_type="CHECKOUT",
            reference_id="CHK-ADM-DUE",
            status=StockReservation.Status.ACTIVE,
            expires_at=now + timedelta(seconds=5),
        )
        StockReservation.objects.filter(pk=due_res.pk).update(
            expires_at=now - timedelta(minutes=1)
        )
        inv.reserved_quantity = 2
        inv.save(update_fields=["reserved_quantity"])

        # StockMovement and StockReservation deny add/change/delete in admin
        mov_admin = django_admin.site._registry[StockMovement]
        res_admin = django_admin.site._registry[StockReservation]
        inv_admin = django_admin.site._registry[Inventory]
        request = self.client.get(reverse("admin:index")).wsgi_request

        self.assertFalse(mov_admin.has_add_permission(request))
        self.assertFalse(mov_admin.has_change_permission(request))
        self.assertFalse(mov_admin.has_delete_permission(request))
        self.assertFalse(res_admin.has_add_permission(request))
        self.assertFalse(res_admin.has_change_permission(request))
        self.assertFalse(res_admin.has_delete_permission(request))
        self.assertFalse(inv_admin.has_delete_permission(request, inv))

        # Admin action safely expires due reservation
        changelist_url = reverse("admin:inventory_stockreservation_changelist")
        resp = self.client.post(
            changelist_url,
            {
                "action": "expire_selected_due_reservations",
                "_selected_action": [str(due_res.pk)],
            },
        )
        self.assertEqual(resp.status_code, 302)
        due_res.refresh_from_db()
        inv.refresh_from_db()
        self.assertEqual(due_res.status, StockReservation.Status.EXPIRED)
        self.assertEqual(inv.reserved_quantity, 0)

    def test_admin_concurrent_inventory_error_redirects_cleanly_without_500(self):
        inv = services.create_inventory(product=self.simple_product, initial_quantity=5)
        change_url = reverse("admin:inventory_inventory_change", args=[inv.pk])
        with patch(
            "inventory.services.update_inventory_configuration",
            side_effect=services.InvalidReservationStateError(
                "Concurrent active reservation arrived."
            ),
        ):
            resp = self.client.post(
                change_url,
                {
                    "low_stock_threshold": 2,
                    "track_inventory": "on",
                    "is_active": "",
                },
            )
        self.assertEqual(resp.status_code, 302)
