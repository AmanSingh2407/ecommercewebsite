"""Comprehensive unit, service, permission, admin, and API tests for Cart and Wishlist."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import time
import uuid
from unittest.mock import patch

from django.contrib.admin.sites import AdminSite
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import User
from cart import services
from cart.admin import CartAdmin, CartItemAdmin, WishlistAdmin, WishlistItemAdmin
from cart.models import Cart, CartItem, Wishlist, WishlistItem
from catalog.models import (
    Brand,
    Category,
    Product,
    ProductImage,
    ProductPrice,
    ProductVariant,
    TaxRate,
)
from inventory.models import Inventory, StockReservation
from store.models import StoreConfig


def _dummy_image(name: str = "thumb.png") -> SimpleUploadedFile:
    # Minimal 1x1 PNG bytes
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00"
        b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    return SimpleUploadedFile(name, png_bytes, content_type="image/png")


# Cart Wishlist Test Mixin
class CartWishlistTestMixin:
    """Shared catalog, inventory, pricing, and customer fixtures."""

    def setUp(self):
        super().setUp()
        self.store_config = StoreConfig.objects.create(
            currency="INR",
            timezone="Asia/Kolkata",
            tax_configuration={
                "prices_include_tax": False,
                "default_rate": "0.00",
                "allowed_currencies": ["INR", "USD"],
            },
        )
        self.tax_18 = TaxRate.objects.create(
            name="GST 18%",
            code="gst_18",
            rate_percentage=Decimal("18.00"),
            hsn_sac_code="8517",
            is_active=True,
        )
        self.tax_12 = TaxRate.objects.create(
            name="GST 12%",
            code="gst_12",
            rate_percentage=Decimal("12.00"),
            hsn_sac_code="6205",
            is_active=True,
        )
        self.parent_cat = Category.objects.create(
            name="Lifestyle",
            slug=f"lifestyle-{uuid.uuid4().hex[:6]}",
            is_active=True,
        )
        self.category = Category.objects.create(
            name="Apparel & Gadgets",
            slug=f"apparel-gadgets-{uuid.uuid4().hex[:6]}",
            parent=self.parent_cat,
            is_active=True,
        )
        self.brand = Brand.objects.create(
            name="MindManthan Brand",
            slug=f"mm-brand-{uuid.uuid4().hex[:6]}",
            is_active=True,
        )

        # Simple product (no variants), tax-exclusive 18%
        self.simple_product = Product.objects.create(
            name="Wireless Mouse",
            sku=f"MOUSE-{uuid.uuid4().hex[:6].upper()}",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        self.simple_price = ProductPrice.objects.create(
            product=self.simple_product,
            variant=None,
            currency="INR",
            mrp=Decimal("1500.00"),
            selling_price=Decimal("1000.00"),
            tax_rate=self.tax_18,
            is_tax_inclusive=False,
            is_active=True,
        )
        self.simple_inventory = Inventory.objects.create(
            product=self.simple_product,
            variant=None,
            quantity=10,
            reserved_quantity=2,  # available = 8
            low_stock_threshold=2,
            track_inventory=True,
            is_active=True,
        )

        # Variant product with 2 variants (one inclusive 12%, one out of stock)
        self.variant_product = Product.objects.create(
            name="Classic T-Shirt",
            sku=f"TSHIRT-{uuid.uuid4().hex[:6].upper()}",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        self.variant_m = ProductVariant.objects.create(
            product=self.variant_product,
            sku=f"TSHIRT-M-{uuid.uuid4().hex[:4].upper()}",
            attributes={"size": "M", "color": "Black"},
            is_active=True,
        )
        self.variant_l = ProductVariant.objects.create(
            product=self.variant_product,
            sku=f"TSHIRT-L-{uuid.uuid4().hex[:4].upper()}",
            attributes={"size": "L", "color": "White"},
            is_active=True,
        )
        self.variant_m_price = ProductPrice.objects.create(
            product=self.variant_product,
            variant=self.variant_m,
            currency="INR",
            mrp=Decimal("999.00"),
            selling_price=Decimal("560.00"),
            tax_rate=self.tax_12,
            is_tax_inclusive=True,
            is_active=True,
        )
        self.variant_l_price = ProductPrice.objects.create(
            product=self.variant_product,
            variant=self.variant_l,
            currency="INR",
            mrp=Decimal("1299.00"),
            selling_price=Decimal("896.00"),
            tax_rate=self.tax_12,
            is_tax_inclusive=True,
            is_active=True,
        )
        self.variant_m_inventory = Inventory.objects.create(
            product=self.variant_product,
            variant=self.variant_m,
            quantity=5,
            reserved_quantity=0,
            track_inventory=True,
            is_active=True,
        )
        self.variant_l_inventory = Inventory.objects.create(
            product=self.variant_product,
            variant=self.variant_l,
            quantity=0,
            reserved_quantity=0,
            track_inventory=True,
            is_active=True,
        )

        # Second product for cross-product ownership checks
        self.other_product = Product.objects.create(
            name="Other Jacket",
            sku=f"JACKET-{uuid.uuid4().hex[:6].upper()}",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        self.other_variant = ProductVariant.objects.create(
            product=self.other_product,
            sku=f"JACKET-S-{uuid.uuid4().hex[:4].upper()}",
            attributes={"size": "S"},
            is_active=True,
        )

        self.customer = User.objects.create_user(
            email="customer1@example.com",
            password="StrongPassword123!",
            first_name="Alice",
            last_name="Shopper",
            is_active=True,
            email_verified=True,
            status=User.AccountStatus.ACTIVE,
        )
        self.other_customer = User.objects.create_user(
            email="customer2@example.com",
            password="StrongPassword123!",
            first_name="Bob",
            last_name="Buyer",
            is_active=True,
            email_verified=True,
            status=User.AccountStatus.ACTIVE,
        )


# Cart Models And Admin Test Case
class CartModelsAndAdminTestCase(CartWishlistTestMixin, TestCase):
    """Verify Cart/Wishlist model validation, constraints, and read-only admin."""

    def test_cart_item_rejects_mismatched_variant_and_invalid_quantity(self):
        cart = Cart.objects.create(user=self.customer)

        bad_item = CartItem(
            cart=cart,
            product=self.simple_product,
            variant=self.other_variant,
            quantity=1,
        )
        with self.assertRaises(DjangoValidationError) as ctx:
            bad_item.full_clean()
        self.assertIn("variant", ctx.exception.message_dict)

        bad_qty = CartItem(cart=cart, product=self.simple_product, quantity=0)
        with self.assertRaises(DjangoValidationError) as ctx:
            bad_qty.full_clean()
        self.assertIn("quantity", ctx.exception.message_dict)

        bool_qty = CartItem(cart=cart, product=self.simple_product, quantity=True)
        with self.assertRaises(DjangoValidationError) as ctx:
            bool_qty.clean()
        self.assertIn("quantity", ctx.exception.message_dict)

    def test_wishlist_item_rejects_mismatched_variant(self):
        wishlist = Wishlist.objects.create(user=self.customer)
        bad_item = WishlistItem(
            wishlist=wishlist,
            product=self.variant_product,
            variant=self.other_variant,
        )
        with self.assertRaises(DjangoValidationError) as ctx:
            bad_item.full_clean()
        self.assertIn("variant", ctx.exception.message_dict)

    def test_admin_is_strictly_read_only(self):
        site = AdminSite()
        rf = RequestFactory()
        staff = User.objects.create_user(
            email="staff@example.com",
            password="StrongPassword123!",
            is_staff=True,
            is_superuser=True,
            is_active=True,
            email_verified=True,
        )
        request = rf.get("/admin/")
        request.user = staff

        for admin_cls, model in (
            (CartAdmin, Cart),
            (CartItemAdmin, CartItem),
            (WishlistAdmin, Wishlist),
            (WishlistItemAdmin, WishlistItem),
        ):
            ma = admin_cls(model, site)
            self.assertFalse(ma.has_add_permission(request))
            self.assertFalse(ma.has_change_permission(request))
            self.assertFalse(ma.has_delete_permission(request))
            self.assertNotIn("delete_selected", ma.get_actions(request))


# Cart Wishlist Services Test Case
class CartWishlistServicesTestCase(CartWishlistTestMixin, TestCase):
    """Service-layer stabilization, timestamps, pricing, visibility, and rollback tests."""

    def test_updated_at_refreshes_on_all_cart_and_wishlist_mutations(self):
        summary = services.add_to_cart(
            user=self.customer,
            product=self.simple_product.pk,
            quantity=1,
        )
        cart = Cart.objects.get(user=self.customer)
        t1 = cart.updated_at
        item_id = summary["items"][0]["id"]

        time.sleep(0.02)
        services.add_to_cart(
            user=self.customer,
            product=self.simple_product.pk,
            quantity=1,
        )
        cart.refresh_from_db()
        self.assertGreater(cart.updated_at, t1)
        t2 = cart.updated_at

        time.sleep(0.02)
        services.update_cart_item_quantity(
            user=self.customer,
            item_id=item_id,
            quantity=3,
        )
        cart.refresh_from_db()
        self.assertGreater(cart.updated_at, t2)
        t3 = cart.updated_at

        time.sleep(0.02)
        services.remove_cart_item(user=self.customer, item_id=item_id)
        cart.refresh_from_db()
        self.assertGreater(cart.updated_at, t3)

        services.add_to_cart(user=self.customer, product=self.simple_product.pk, quantity=1)
        cart.refresh_from_db()
        t4 = cart.updated_at
        time.sleep(0.02)
        services.clear_cart(user=self.customer)
        cart.refresh_from_db()
        self.assertGreater(cart.updated_at, t4)

        w_res = services.add_to_wishlist(user=self.customer, product=self.simple_product.pk)
        wishlist = Wishlist.objects.get(user=self.customer)
        wt1 = wishlist.updated_at
        w_item_id = w_res["item"]["id"]

        # Idempotent duplicate add must NOT needlessly mutate updated_at
        time.sleep(0.02)
        w_dup = services.add_to_wishlist(user=self.customer, product=self.simple_product.pk)
        self.assertFalse(w_dup["created"])
        wishlist.refresh_from_db()
        self.assertEqual(wishlist.updated_at, wt1)

        time.sleep(0.02)
        services.remove_wishlist_item(user=self.customer, item_id=w_item_id)
        wishlist.refresh_from_db()
        self.assertGreater(wishlist.updated_at, wt1)

    def test_validate_cart_for_checkout_empty_and_structured_unavailable_error(self):
        with self.assertRaises(services.CartValidationError) as empty_ctx:
            services.validate_cart_for_checkout(user=self.customer)
        self.assertIn("empty cart", str(empty_ctx.exception).lower())
        self.assertEqual(empty_ctx.exception.error_code, "empty_cart")
        self.assertIn("items", empty_ctx.exception.message_dict)

        services.add_to_cart(
            user=self.customer,
            product=self.simple_product.pk,
            quantity=2,
        )
        # Drop stock below cart quantity after addition
        self.simple_inventory.quantity = 3  # reserved=2 -> available=1
        self.simple_inventory.save()

        with self.assertRaises(services.CartValidationError) as ctx:
            services.validate_cart_for_checkout(user=self.customer)

        exc = ctx.exception
        self.assertEqual(exc.error_code, "cart_unavailable_items")
        self.assertEqual(
            exc.message_dict,
            {
                "items": [
                    "Cart contains unavailable or out-of-stock items. Resolve them before checkout."
                ]
            },
        )
        self.assertIn("unavailable_items", exc.details)
        self.assertEqual(len(exc.details["unavailable_items"]), 1)
        self.assertEqual(
            exc.details["unavailable_items"][0]["product_id"],
            str(self.simple_product.pk),
        )

        # Inactive product in cart also produces structured checkout validation error
        self.simple_inventory.quantity = 10
        self.simple_inventory.save()
        self.simple_product.is_active = False
        self.simple_product.save(update_fields=["is_active"])
        with self.assertRaises(services.CartValidationError) as inact_ctx:
            services.validate_cart_for_checkout(user=self.customer)
        self.assertEqual(inact_ctx.exception.error_code, "cart_unavailable_items")
        self.assertIn("inactive", inact_ctx.exception.details["unavailable_items"][0]["reason"].lower())

    def test_all_variants_inactive_blocks_product_level_fallback(self):
        # Even if a stale product-level price/inventory existed, all-inactive variants must fail.
        ProductPrice.objects.create(
            product=self.variant_product,
            variant=None,
            currency="INR",
            mrp=Decimal("1000.00"),
            selling_price=Decimal("800.00"),
            tax_rate=self.tax_12,
            is_active=True,
        )
        Inventory.objects.create(
            product=self.variant_product,
            variant=None,
            quantity=10,
            track_inventory=True,
            is_active=True,
        )
        self.variant_m.is_active = False
        self.variant_m.save()
        self.variant_l.is_active = False
        self.variant_l.save()

        with self.assertRaises(services.ProductUnavailableError):
            services.add_to_cart(
                user=self.customer,
                product=self.variant_product.pk,
                variant=None,
                quantity=1,
            )

        # Also verify wishlist flags all-variants-inactive cleanly
        w = services.add_to_wishlist(
            user=self.customer,
            product=self.variant_product.pk,
            variant=None,
        )
        entry = w["item"]
        self.assertFalse(entry["requires_variant_selection"])
        self.assertIsNone(entry["pricing"])
        self.assertFalse(entry["availability"]["is_available"])
        self.assertEqual(entry["availability"]["stock_status"], Inventory.StockStatus.INACTIVE)

    def test_move_wishlist_item_to_cart_atomic_rollback_on_failures(self):
        # Product-level wishlist item for variant product
        w_prod = services.add_to_wishlist(
            user=self.customer,
            product=self.variant_product.pk,
        )
        w_prod_id = w_prod["item"]["id"]

        # 1. Missing variant override rolls back without deleting wishlist item
        with self.assertRaises(services.CartValidationError):
            services.move_wishlist_item_to_cart(
                user=self.customer,
                item_id=w_prod_id,
                variant=None,
                quantity=1,
            )
        self.assertTrue(WishlistItem.objects.filter(pk=w_prod_id).exists())
        self.assertFalse(CartItem.objects.filter(cart__user=self.customer).exists())

        # 2. Out-of-stock variant (variant_l has 0 stock) rolls back cleanly
        with self.assertRaises(services.InsufficientCartStockError):
            services.move_wishlist_item_to_cart(
                user=self.customer,
                item_id=w_prod_id,
                variant=self.variant_l.pk,
                quantity=1,
            )
        self.assertTrue(WishlistItem.objects.filter(pk=w_prod_id).exists())
        self.assertFalse(CartItem.objects.filter(cart__user=self.customer).exists())

        # 3. Variant-specific wishlist item rejects conflicting variant override
        w_var = services.add_to_wishlist(
            user=self.customer,
            product=self.variant_product.pk,
            variant=self.variant_m.pk,
        )
        w_var_id = w_var["item"]["id"]
        with self.assertRaises(services.CartValidationError):
            services.move_wishlist_item_to_cart(
                user=self.customer,
                item_id=w_var_id,
                variant=self.variant_l.pk,
                quantity=1,
            )
        self.assertTrue(WishlistItem.objects.filter(pk=w_var_id).exists())

        # 4. Pre-populate cart with 4 units of variant_m (stock=5); moving qty=2 exceeds stock -> rollback
        services.add_to_cart(
            user=self.customer,
            product=self.variant_product.pk,
            variant=self.variant_m.pk,
            quantity=4,
        )
        with self.assertRaises(services.InsufficientCartStockError):
            services.move_wishlist_item_to_cart(
                user=self.customer,
                item_id=w_var_id,
                quantity=2,
            )
        self.assertTrue(WishlistItem.objects.filter(pk=w_var_id).exists())
        self.assertEqual(
            CartItem.objects.get(cart__user=self.customer, variant=self.variant_m).quantity,
            4,
        )

        # 5. Moving qty=1 succeeds atomically and updates Wishlist.updated_at
        wishlist = Wishlist.objects.get(user=self.customer)
        wt_before = wishlist.updated_at
        time.sleep(0.02)
        res = services.move_wishlist_item_to_cart(
            user=self.customer,
            item_id=w_var_id,
            quantity=1,
        )
        self.assertEqual(res["moved_item_id"], w_var_id)
        self.assertFalse(WishlistItem.objects.filter(pk=w_var_id).exists())
        self.assertEqual(
            CartItem.objects.get(cart__user=self.customer, variant=self.variant_m).quantity,
            5,
        )
        wishlist.refresh_from_db()
        self.assertGreater(wishlist.updated_at, wt_before)

    def test_deterministic_thumbnail_selection_prefers_variant_primary_and_display_order(self):
        # Product non-primary + primary images
        ProductImage.objects.create(
            product=self.variant_product,
            variant=None,
            image=_dummy_image("prod_secondary.png"),
            is_primary=False,
            display_order=1,
        )
        ProductImage.objects.create(
            product=self.variant_product,
            variant=None,
            image=_dummy_image("prod_primary.png"),
            is_primary=True,
            display_order=5,
        )
        # Variant non-primary images ordered by display_order
        ProductImage.objects.create(
            product=self.variant_product,
            variant=self.variant_m,
            image=_dummy_image("var_later.png"),
            is_primary=False,
            display_order=10,
        )
        ProductImage.objects.create(
            product=self.variant_product,
            variant=self.variant_m,
            image=_dummy_image("var_first.png"),
            is_primary=False,
            display_order=1,
        )

        summary = services.add_to_cart(
            user=self.customer,
            product=self.variant_product.pk,
            variant=self.variant_m.pk,
            quantity=1,
        )
        self.assertIn("var_first", summary["items"][0]["thumbnail"])

    def test_update_cart_item_quantity_does_not_issue_extra_variant_ownership_query(self):
        summary = services.add_to_cart(
            user=self.customer,
            product=self.variant_product.pk,
            variant=self.variant_m.pk,
            quantity=1,
        )
        item_id = summary["items"][0]["id"]
        with self.assertNumQueries(20) as ctx:
            services.update_cart_item_quantity(
                user=self.customer,
                item_id=item_id,
                quantity=2,
            )
        # Verify save() and _build_cart_summary_dict() do not issue redundant
        # standalone ProductVariant or Product SELECT queries.
        standalone_variant_selects = [
            q["sql"]
            for q in ctx.captured_queries
            if 'FROM "catalog_productvariant"' in q["sql"]
            and 'FROM "cart_cartitem"' not in q["sql"]
            and 'FROM "inventory_inventory"' not in q["sql"]
        ]
        self.assertEqual(len(standalone_variant_selects), 0)

    def test_cart_and_wishlist_summaries_scale_in_constant_queries(self):
        # Set up additional stocked products/variants
        ProductPrice.objects.create(
            product=self.other_product,
            variant=self.other_variant,
            currency="INR",
            mrp=Decimal("2500.00"),
            selling_price=Decimal("2000.00"),
            tax_rate=self.tax_18,
            is_tax_inclusive=False,
            is_active=True,
        )
        Inventory.objects.create(
            product=self.other_product,
            variant=self.other_variant,
            quantity=10,
            track_inventory=True,
            is_active=True,
        )
        self.variant_l_inventory.quantity = 10
        self.variant_l_inventory.save()

        # 1 item (variant-only) in cart -> 0 ProductVariant queries
        services.add_to_cart(
            user=self.customer,
            product=self.variant_product.pk,
            variant=self.variant_m.pk,
            quantity=1,
        )
        with self.assertNumQueries(8) as single_ctx:
            services.get_cart_summary(user=self.customer)
        self.assertFalse(
            any(
                'FROM "catalog_productvariant"' in q["sql"]
                and 'FROM "cart_cartitem"' not in q["sql"]
                for q in single_ctx.captured_queries
            )
        )

        # Add more variant lines + simple product -> query count remains O(1)
        services.add_to_cart(
            user=self.customer,
            product=self.variant_product.pk,
            variant=self.variant_l.pk,
            quantity=1,
        )
        services.add_to_cart(
            user=self.customer,
            product=self.other_product.pk,
            variant=self.other_variant.pk,
            quantity=1,
        )
        with self.assertNumQueries(8):
            multi = services.get_cart_summary(user=self.customer)
        self.assertEqual(multi["total_items"], 3)

        # Wishlist with 1 variant-specific item -> 0 ProductVariant queries
        services.add_to_wishlist(
            user=self.customer,
            product=self.variant_product.pk,
            variant=self.variant_m.pk,
        )
        with self.assertNumQueries(8) as w_single_ctx:
            services.get_wishlist(user=self.customer)
        self.assertFalse(
            any(
                'FROM "catalog_productvariant"' in q["sql"]
                and 'FROM "cart_wishlistitem"' not in q["sql"]
                for q in w_single_ctx.captured_queries
            )
        )

        # Add another variant-specific wishlist item -> exact same query count
        services.add_to_wishlist(
            user=self.customer,
            product=self.other_product.pk,
            variant=self.other_variant.pk,
        )
        with self.assertNumQueries(8):
            w_multi = services.get_wishlist(user=self.customer)
        self.assertEqual(w_multi["total_items"], 2)

    def test_move_wishlist_item_to_cart_rollback_no_orphan_cart_and_delete_failure(self):
        # Customer has NO Cart row yet; failed move-to-cart must not leave an empty Cart row.
        w_res = services.add_to_wishlist(
            user=self.customer,
            product=self.variant_product.pk,
            variant=None,
        )
        w_id = w_res["item"]["id"]
        self.assertFalse(Cart.objects.filter(user=self.customer).exists())

        with self.assertRaises(services.CartValidationError):
            services.move_wishlist_item_to_cart(user=self.customer, item_id=w_id, variant=None, quantity=1)
        self.assertFalse(Cart.objects.filter(user=self.customer).exists())
        self.assertTrue(WishlistItem.objects.filter(pk=w_id).exists())

        # Simple product move-to-cart: simulate DB failure during wishlist_item.delete()
        w_simple = services.add_to_wishlist(
            user=self.customer,
            product=self.simple_product.pk,
        )
        w_simple_id = w_simple["item"]["id"]

        with patch.object(WishlistItem, "delete", side_effect=RuntimeError("simulated delete failure")):
            with self.assertRaises(RuntimeError):
                services.move_wishlist_item_to_cart(
                    user=self.customer,
                    item_id=w_simple_id,
                    quantity=2,
                )

        # Both Cart creation/CartItem upsert AND WishlistItem removal rolled back cleanly
        self.assertFalse(Cart.objects.filter(user=self.customer).exists())
        self.assertFalse(CartItem.objects.filter(cart__user=self.customer).exists())
        self.assertTrue(WishlistItem.objects.filter(pk=w_simple_id).exists())

        # Subsequent valid move succeeds and merges on repeated move of same product
        services.add_to_cart(user=self.customer, product=self.simple_product.pk, quantity=1)
        cart = Cart.objects.get(user=self.customer)
        wishlist = Wishlist.objects.get(user=self.customer)
        ct_before = cart.updated_at
        wt_before = wishlist.updated_at
        time.sleep(0.02)

        moved = services.move_wishlist_item_to_cart(
            user=self.customer,
            item_id=w_simple_id,
            quantity=2,
        )
        self.assertEqual(moved["cart"]["total_quantity"], 3)
        self.assertFalse(WishlistItem.objects.filter(pk=w_simple_id).exists())
        cart.refresh_from_db()
        wishlist.refresh_from_db()
        self.assertGreater(cart.updated_at, ct_before)
        self.assertGreater(wishlist.updated_at, wt_before)

    def test_pricing_store_config_fallback_live_recalculation_and_rounding_invariant(self):
        # ProductPrice inheriting StoreConfig tax defaults (inclusive=True, default_rate=5.00%)
        self.store_config.tax_configuration = {
            "prices_include_tax": True,
            "default_rate": "5.00",
            "allowed_currencies": ["INR", "USD"],
        }
        self.store_config.save()

        fallback_product = Product.objects.create(
            name="Notebook",
            sku=f"NB-{uuid.uuid4().hex[:6].upper()}",
            category=self.category,
            brand=self.brand,
            is_active=True,
        )
        fallback_price = ProductPrice.objects.create(
            product=fallback_product,
            variant=None,
            currency="INR",
            mrp=Decimal("250.00"),
            selling_price=Decimal("105.00"),
            tax_rate=None,
            is_tax_inclusive=None,
            is_active=True,
        )
        Inventory.objects.create(
            product=fallback_product,
            variant=None,
            quantity=20,
            track_inventory=True,
            is_active=True,
        )

        # Tricky tax-inclusive 12% item (560.00 -> base=500.00, tax=60.00) + StoreConfig fallback (105.00 -> base=100.00, tax=5.00)
        services.add_to_cart(user=self.customer, product=fallback_product.pk, quantity=3)
        summary = services.add_to_cart(
            user=self.customer,
            product=self.variant_product.pk,
            variant=self.variant_m.pk,
            quantity=2,
        )
        self.assertEqual(summary["subtotal"] + summary["tax_total"], summary["final_total"])
        self.assertEqual(summary["final_total"], Decimal("1435.00"))
        self.assertEqual(summary["subtotal"], Decimal("1300.00"))
        self.assertEqual(summary["tax_total"], Decimal("135.00"))

        # Update ProductPrice live in Catalog -> Cart GET reflects new price immediately
        fallback_price.selling_price = Decimal("210.00")
        fallback_price.save()
        live = services.get_cart_summary(user=self.customer)
        self.assertEqual(live["subtotal"] + live["tax_total"], live["final_total"])
        self.assertEqual(live["final_total"], Decimal("1750.00"))

    def test_stock_reservations_affect_cart_availability_and_expired_holds_are_ignored(self):
        # simple_inventory: quantity=10, reserved_quantity=2 (effective available=8)
        # Add an active unexpired reservation of 3 (note: reserved_quantity reflects active holds)
        self.simple_inventory.reserved_quantity = 5  # 2 existing + 3 new active -> available=5
        self.simple_inventory.save()
        StockReservation.objects.create(
            inventory=self.simple_inventory,
            quantity=3,
            status=StockReservation.Status.ACTIVE,
            reference_type="CHECKOUT",
            reference_id="chk-active-1",
            expires_at=timezone.now() + timedelta(minutes=10),
        )
        with self.assertRaises(services.InsufficientCartStockError):
            services.add_to_cart(user=self.customer, product=self.simple_product.pk, quantity=6)

        # Add an expired ACTIVE reservation of 2 (included in reserved_quantity=5, so effective_reserved=3, available=7)
        expired_res = StockReservation.objects.create(
            inventory=self.simple_inventory,
            quantity=2,
            status=StockReservation.Status.ACTIVE,
            reference_type="CHECKOUT",
            reference_id="chk-expired-1",
            expires_at=timezone.now() + timedelta(minutes=5),
        )
        StockReservation.objects.filter(pk=expired_res.pk).update(
            expires_at=timezone.now() - timedelta(minutes=5)
        )
        summary = services.add_to_cart(user=self.customer, product=self.simple_product.pk, quantity=7)
        self.assertEqual(summary["total_quantity"], 7)
        self.assertTrue(summary["items"][0]["is_available"])


# Cart Wishlist API Test Case
class CartWishlistAPITestCase(CartWishlistTestMixin, APITestCase):
    """End-to-end API tests for Cart and Wishlist endpoints."""

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.cart_url = reverse("cart:cart-detail")
        self.cart_items_url = reverse("cart:cart-item-add")
        self.cart_clear_url = reverse("cart:cart-clear")
        self.wishlist_url = reverse("wishlist:wishlist-detail")
        self.wishlist_items_url = reverse("wishlist:wishlist-item-add")

    def _cart_item_url(self, item_id):
        return reverse("cart:cart-item-detail", kwargs={"item_id": item_id})

    def _wishlist_item_url(self, item_id):
        return reverse("wishlist:wishlist-item-detail", kwargs={"item_id": item_id})

    def _move_to_cart_url(self, item_id):
        return reverse("wishlist:wishlist-item-move-to-cart", kwargs={"item_id": item_id})

    # 1. Authentication, Account Lifecycle Status & Lockout Policies

    def test_unauthenticated_requests_return_401_with_structured_payload(self):
        for method, url in (
            ("post", "/api/v1/cart/merge/"),
            ("get", self.wishlist_url),
            ("post", self.wishlist_items_url),
        ):
            res = getattr(self.client, method)(url)
            self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
            self.assertIn("error_code", res.data)
            self.assertIn("detail", res.data)

    def test_inactive_suspended_blocked_deleted_and_locked_users_get_403(self):
        # Inactive flag
        self.customer.is_active = False
        self.customer.save(update_fields=["is_active"])
        self.client.force_authenticate(user=self.customer)
        res = self.client.get(self.cart_url)
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("error_code", res.data)

        # Non-active lifecycle statuses
        self.customer.is_active = True
        for bad_status in (
            User.AccountStatus.INACTIVE,
            User.AccountStatus.SUSPENDED,
            User.AccountStatus.BLOCKED,
            User.AccountStatus.DELETED,
        ):
            self.customer.status = bad_status
            self.customer.save(update_fields=["is_active", "status"])
            self.client.force_authenticate(user=self.customer)
            self.assertEqual(self.client.get(self.cart_url).status_code, 403)
            self.assertEqual(self.client.get(self.wishlist_url).status_code, 403)
            with self.assertRaises(services.InvalidCartUserError):
                services.get_cart_summary(user=self.customer)

        # Temporarily locked account (future locked_until)
        self.customer.status = User.AccountStatus.ACTIVE
        self.customer.locked_until = timezone.now() + timedelta(minutes=15)
        self.customer.save(update_fields=["status", "locked_until"])
        self.client.force_authenticate(user=self.customer)
        res_locked = self.client.post(
            self.cart_items_url,
            {"product": str(self.simple_product.pk), "quantity": 1},
            format="json",
        )
        self.assertEqual(res_locked.status_code, status.HTTP_403_FORBIDDEN)
        with self.assertRaises(services.InvalidCartUserError) as lock_exc:
            services.add_to_cart(user=self.customer, product=self.simple_product.pk, quantity=1)
        self.assertEqual(lock_exc.exception.error_code, "account_locked")

        # Expired lockout is permitted again
        self.customer.locked_until = timezone.now() - timedelta(minutes=1)
        self.customer.save(update_fields=["locked_until"])
        self.client.force_authenticate(user=self.customer)
        self.assertEqual(self.client.get(self.cart_url).status_code, 200)

    # 2. Cart Lifecycle, Duplicate Merging, Pricing & Tax Totals

    def test_cart_add_merge_update_remove_clear_and_pricing_tax_math(self):
        self.client.force_authenticate(user=self.customer)

        # Empty cart GET returns 200 without creating a Cart DB row
        empty_res = self.client.get(self.cart_url)
        self.assertEqual(empty_res.status_code, 200)
        self.assertIsNone(empty_res.data["id"])
        self.assertEqual(empty_res.data["total_items"], 0)
        self.assertEqual(empty_res.data["final_total"], "0.00")
        self.assertFalse(Cart.objects.filter(user=self.customer).exists())

        # Add simple product (tax-exclusive: selling=1000.00 + 18% = 1180.00, mrp=1500.00) qty=2
        res1 = self.client.post(
            self.cart_items_url,
            {"product": str(self.simple_product.pk), "quantity": 2},
            format="json",
        )
        self.assertEqual(res1.status_code, 200)
        self.assertEqual(res1.data["total_items"], 1)
        self.assertEqual(res1.data["total_quantity"], 2)
        self.assertEqual(res1.data["subtotal"], "2000.00")
        self.assertEqual(res1.data["tax_total"], "360.00")
        self.assertEqual(res1.data["final_total"], "2360.00")
        self.assertEqual(res1.data["mrp_total"], "3000.00")
        self.assertEqual(res1.data["savings_total"], "640.00")

        # Duplicate add merges into single line (qty=2 + 1 = 3)
        res2 = self.client.post(
            self.cart_items_url,
            {"product": str(self.simple_product.pk), "quantity": 1},
            format="json",
        )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.data["total_items"], 1)
        self.assertEqual(res2.data["total_quantity"], 3)
        self.assertEqual(res2.data["final_total"], "3540.00")

        # Add variant_m (tax-inclusive: selling=560.00, 12% => base=500.00, tax=60.00, mrp=999.00) qty=2
        res3 = self.client.post(
            self.cart_items_url,
            {
                "product": str(self.variant_product.pk),
                "variant": str(self.variant_m.pk),
                "quantity": 2,
            },
            format="json",
        )
        self.assertEqual(res3.status_code, 200)
        self.assertEqual(res3.data["total_items"], 2)
        self.assertEqual(res3.data["total_quantity"], 5)
        # Line1: sub=3000, tax=540, final=3540, mrp=4500
        # Line2: sub=1000, tax=120, final=1120, mrp=1998
        self.assertEqual(res3.data["subtotal"], "4000.00")
        self.assertEqual(res3.data["tax_total"], "660.00")
        self.assertEqual(res3.data["final_total"], "4660.00")
        self.assertEqual(res3.data["mrp_total"], "6498.00")
        self.assertEqual(res3.data["savings_total"], "1838.00")
        self.assertEqual(
            Decimal(res3.data["subtotal"]) + Decimal(res3.data["tax_total"]),
            Decimal(res3.data["final_total"]),
        )

        # Update simple item quantity to 4
        simple_line_id = res3.data["items"][0]["id"]
        upd_res = self.client.patch(
            self._cart_item_url(simple_line_id),
            {"quantity": 4},
            format="json",
        )
        self.assertEqual(upd_res.status_code, 200)
        self.assertEqual(upd_res.data["total_quantity"], 6)
        self.assertEqual(upd_res.data["final_total"], "5840.00")

        # Delete simple item -> 204
        del_res = self.client.delete(self._cart_item_url(simple_line_id))
        self.assertEqual(del_res.status_code, 204)
        after_del = self.client.get(self.cart_url)
        self.assertEqual(after_del.data["total_items"], 1)

        # Clear cart -> 204
        clr_res = self.client.post(self.cart_clear_url)
        self.assertEqual(clr_res.status_code, 204)
        after_clr = self.client.get(self.cart_url)
        self.assertEqual(after_clr.data["total_items"], 0)
        self.assertEqual(after_clr.data["final_total"], "0.00")

    # 3. Invalid Quantities, Unknown Fields & Stock Constraints

    @override_settings(MAX_CART_ITEM_QUANTITY=5)
    def test_invalid_quantities_and_unknown_fields_rejected(self):
        self.client.force_authenticate(user=self.customer)

        # Unknown / tampered fields rejected
        tampered = self.client.post(
            self.cart_items_url,
            {
                "product": str(self.simple_product.pk),
                "quantity": 1,
                "unit_price": "1.00",
                "user": str(self.other_customer.pk),
            },
            format="json",
        )
        self.assertEqual(tampered.status_code, 400)
        self.assertEqual(tampered.data["error_code"], "validation_error")
        self.assertIn("unit_price", tampered.data["errors"])
        self.assertIn("user", tampered.data["errors"])

        # Bad quantities: 0, -2, bool, float, alpha, > MAX_CART_ITEM_QUANTITY
        for bad_qty in (0, -2, True, False, 1.5, "abc", 6):
            res = self.client.post(
                self.cart_items_url,
                {"product": str(self.simple_product.pk), "quantity": bad_qty},
                format="json",
            )
            self.assertEqual(res.status_code, 400, msg=f"Expected 400 for quantity={bad_qty!r}")

        # Merging beyond MAX_CART_ITEM_QUANTITY rejected
        self.client.post(
            self.cart_items_url,
            {"product": str(self.simple_product.pk), "quantity": 3},
            format="json",
        )
        overflow = self.client.post(
            self.cart_items_url,
            {"product": str(self.simple_product.pk), "quantity": 3},
            format="json",
        )
        self.assertEqual(overflow.status_code, 400)
        self.assertEqual(overflow.data["error_code"], "cart_validation_error")

    def test_insufficient_stock_and_untracked_inventory_behavior(self):
        self.client.force_authenticate(user=self.customer)

        # simple_inventory available = 8; requesting 9 -> 409 Conflict
        res = self.client.post(
            self.cart_items_url,
            {"product": str(self.simple_product.pk), "quantity": 9},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(res.data["error_code"], "insufficient_stock")

        # Add 5, then attempt merge +4 (=9 > 8) -> 409 Conflict
        ok_res = self.client.post(
            self.cart_items_url,
            {"product": str(self.simple_product.pk), "quantity": 5},
            format="json",
        )
        self.assertEqual(ok_res.status_code, 200)
        merge_fail = self.client.post(
            self.cart_items_url,
            {"product": str(self.simple_product.pk), "quantity": 4},
            format="json",
        )
        self.assertEqual(merge_fail.status_code, status.HTTP_409_CONFLICT)

        # Update to 9 -> 409 Conflict
        line_id = ok_res.data["items"][0]["id"]
        upd_fail = self.client.patch(
            self._cart_item_url(line_id),
            {"quantity": 9},
            format="json",
        )
        self.assertEqual(upd_fail.status_code, status.HTTP_409_CONFLICT)

        # Drop stock below existing line (quantity=4, reserved=2 -> avail=2 < cart qty=5)
        self.simple_inventory.quantity = 4
        self.simple_inventory.save()
        live_cart = self.client.get(self.cart_url)
        self.assertEqual(live_cart.status_code, 200)
        self.assertTrue(live_cart.data["has_unavailable_items"])
        self.assertFalse(live_cart.data["items"][0]["is_available"])
        self.assertEqual(live_cart.data["final_total"], "0.00")
        self.assertEqual(live_cart.data["total_quantity"], 0)

        # Untracked inventory (on variant_m with zero reservations) permits quantity > stock
        self.variant_m_inventory.track_inventory = False
        self.variant_m_inventory.quantity = 0
        self.variant_m_inventory.save()
        untracked_res = self.client.post(
            self.cart_items_url,
            {
                "product": str(self.variant_product.pk),
                "variant": str(self.variant_m.pk),
                "quantity": 10,
            },
            format="json",
        )
        self.assertEqual(untracked_res.status_code, 200)
        variant_line = next(
            i for i in untracked_res.data["items"] if i["variant"] and i["variant"]["id"] == str(self.variant_m.pk)
        )
        self.assertEqual(variant_line["stock"]["stock_status"], "UNTRACKED")

    # 4. Inactive Catalog Entities, Variant Ownership & Missing Pricing

    def test_inactive_catalog_entities_variant_mismatch_and_missing_price(self):
        self.client.force_authenticate(user=self.customer)

        # Variant required for variant_product
        missing_var = self.client.post(
            self.cart_items_url,
            {"product": str(self.variant_product.pk), "quantity": 1},
            format="json",
        )
        self.assertEqual(missing_var.status_code, 400)

        # Cross-product variant rejected
        wrong_var = self.client.post(
            self.cart_items_url,
            {
                "product": str(self.variant_product.pk),
                "variant": str(self.other_variant.pk),
                "quantity": 1,
            },
            format="json",
        )
        self.assertEqual(wrong_var.status_code, 400)

        # Inactive product rejected
        self.simple_product.is_active = False
        self.simple_product.save(update_fields=["is_active"])
        self.assertEqual(
            self.client.post(
                self.cart_items_url,
                {"product": str(self.simple_product.pk), "quantity": 1},
                format="json",
            ).status_code,
            400,
        )
        self.simple_product.is_active = True
        self.simple_product.save(update_fields=["is_active"])

        # Inactive parent category rejected (ancestor visibility chain)
        self.parent_cat.is_active = False
        self.parent_cat.save(update_fields=["is_active"])
        self.assertEqual(
            self.client.post(
                self.cart_items_url,
                {"product": str(self.simple_product.pk), "quantity": 1},
                format="json",
            ).status_code,
            400,
        )
        self.parent_cat.is_active = True
        self.parent_cat.save(update_fields=["is_active"])

        # Inactive brand rejected
        self.brand.is_active = False
        self.brand.save(update_fields=["is_active"])
        self.assertEqual(
            self.client.post(
                self.cart_items_url,
                {"product": str(self.simple_product.pk), "quantity": 1},
                format="json",
            ).status_code,
            400,
        )
        self.brand.is_active = True
        self.brand.save(update_fields=["is_active"])

        # Inactive variant rejected
        self.variant_m.is_active = False
        self.variant_m.save(update_fields=["is_active"])
        self.assertEqual(
            self.client.post(
                self.cart_items_url,
                {
                    "product": str(self.variant_product.pk),
                    "variant": str(self.variant_m.pk),
                    "quantity": 1,
                },
                format="json",
            ).status_code,
            400,
        )
        self.variant_m.is_active = True
        self.variant_m.save(update_fields=["is_active"])

        # Inactive pricing rejected on add; existing cart item flagged unavailable on GET
        self.client.post(
            self.cart_items_url,
            {"product": str(self.simple_product.pk), "quantity": 1},
            format="json",
        )
        self.simple_price.is_active = False
        self.simple_price.save(update_fields=["is_active"])
        res_get = self.client.get(self.cart_url)
        self.assertTrue(res_get.data["has_unavailable_items"])
        self.assertFalse(res_get.data["items"][0]["is_available"])

    # 5. Wishlist API Operations & Move-to-Cart

    def test_wishlist_operations_and_move_to_cart_api(self):
        self.client.force_authenticate(user=self.customer)

        # Empty wishlist GET
        empty_w = self.client.get(self.wishlist_url)
        self.assertEqual(empty_w.status_code, 200)
        self.assertIsNone(empty_w.data["id"])
        self.assertEqual(empty_w.data["total_items"], 0)

        # Add out-of-stock variant (variant_l) to wishlist -> allowed (201)
        add_oos = self.client.post(
            self.wishlist_items_url,
            {"product": str(self.variant_product.pk), "variant": str(self.variant_l.pk)},
            format="json",
        )
        self.assertEqual(add_oos.status_code, status.HTTP_201_CREATED)
        self.assertTrue(add_oos.data["created"])
        self.assertEqual(add_oos.data["item"]["availability"]["stock_status"], "OUT_OF_STOCK")
        oos_item_id = add_oos.data["item"]["id"]

        # Duplicate add is idempotent -> 200 OK
        dup_oos = self.client.post(
            self.wishlist_items_url,
            {"product": str(self.variant_product.pk), "variant": str(self.variant_l.pk)},
            format="json",
        )
        self.assertEqual(dup_oos.status_code, status.HTTP_200_OK)
        self.assertFalse(dup_oos.data["created"])
        self.assertEqual(dup_oos.data["wishlist"]["total_items"], 1)

        # Move OOS wishlist item to cart -> 409 Conflict, item remains in wishlist
        move_oos = self.client.post(self._move_to_cart_url(oos_item_id), {"quantity": 1}, format="json")
        self.assertEqual(move_oos.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(self.client.get(self.wishlist_url).data["total_items"], 1)

        # Add product-level wishlist item for variant_product -> VARIANT_REQUIRED + price_range
        add_prod = self.client.post(
            self.wishlist_items_url,
            {"product": str(self.variant_product.pk)},
            format="json",
        )
        self.assertEqual(add_prod.status_code, 201)
        prod_w_item = add_prod.data["item"]
        self.assertTrue(prod_w_item["requires_variant_selection"])
        self.assertEqual(prod_w_item["availability"]["stock_status"], "VARIANT_REQUIRED")
        self.assertEqual(prod_w_item["price_range"]["min_price"], "560.00")
        self.assertEqual(prod_w_item["price_range"]["max_price"], "896.00")

        # Move product-level item providing variant_m -> 200 OK, moved atomically
        move_ok = self.client.post(
            self._move_to_cart_url(prod_w_item["id"]),
            {"variant": str(self.variant_m.pk), "quantity": 2},
            format="json",
        )
        self.assertEqual(move_ok.status_code, 200)
        self.assertEqual(move_ok.data["moved_item_id"], prod_w_item["id"])
        self.assertEqual(move_ok.data["cart"]["total_items"], 1)
        self.assertEqual(move_ok.data["cart"]["total_quantity"], 2)
        self.assertEqual(move_ok.data["wishlist"]["total_items"], 1)

        # Delete remaining wishlist item -> 204
        del_w = self.client.delete(self._wishlist_item_url(oos_item_id))
        self.assertEqual(del_w.status_code, 204)
        self.assertEqual(self.client.get(self.wishlist_url).data["total_items"], 0)

    # 6. Cross-User Isolation (IDOR Protection)

    def test_cross_user_access_returns_404_and_never_mutates_other_users_data(self):
        c1_cart = services.add_to_cart(
            user=self.customer,
            product=self.simple_product.pk,
            quantity=2,
        )
        c1_cart_item_id = c1_cart["items"][0]["id"]

        c1_wish = services.add_to_wishlist(
            user=self.customer,
            product=self.simple_product.pk,
        )
        c1_wish_item_id = c1_wish["item"]["id"]

        # Authenticate as customer2
        self.client.force_authenticate(user=self.other_customer)

        # Customer2 cannot see customer1's items
        self.assertEqual(self.client.get(self.cart_url).data["total_items"], 0)
        self.assertEqual(self.client.get(self.wishlist_url).data["total_items"], 0)

        # Customer2 attempting PATCH/DELETE/move on customer1's IDs gets uniform 404
        self.assertEqual(
            self.client.patch(
                self._cart_item_url(c1_cart_item_id),
                {"quantity": 1},
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.delete(self._cart_item_url(c1_cart_item_id)).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.delete(self._wishlist_item_url(c1_wish_item_id)).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.post(
                self._move_to_cart_url(c1_wish_item_id),
                {"quantity": 1},
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Customer1's cart and wishlist remain untouched
        self.assertEqual(CartItem.objects.get(pk=c1_cart_item_id).quantity, 2)
        self.assertTrue(WishlistItem.objects.filter(pk=c1_wish_item_id).exists())

        # Customer2 calling service layer directly also gets 404 NotFound without leaking data
        with self.assertRaises(services.CartItemNotFoundError):
            services.update_cart_item_quantity(
                user=self.other_customer,
                item_id=c1_cart_item_id,
                quantity=1,
            )
        with self.assertRaises(services.WishlistItemNotFoundError):
            services.move_wishlist_item_to_cart(
                user=self.other_customer,
                item_id=c1_wish_item_id,
                quantity=1,
            )

    # 7. Real JWT Authentication, All-Endpoint Lockout Matrix & Edge Cases

    def test_real_jwt_authentication_locked_account_and_staff_shopper_access(self):
        cart_res = services.add_to_cart(user=self.customer, product=self.simple_product.pk, quantity=1)
        cart_item_id = cart_res["items"][0]["id"]
        wish_res = services.add_to_wishlist(user=self.customer, product=self.simple_product.pk)
        wish_item_id = wish_res["item"]["id"]

        # Malformed JWT -> 401
        self.client.credentials(HTTP_AUTHORIZATION="Bearer invalid.jwt.token")
        self.assertEqual(self.client.get(self.cart_url).status_code, status.HTTP_401_UNAUTHORIZED)

        # Valid JWT for active customer -> 200
        token = str(RefreshToken.for_user(self.customer).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(self.client.get(self.cart_url).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(self.wishlist_url).status_code, status.HTTP_200_OK)

        # Lock customer account -> ALL Cart & Wishlist endpoints return 403
        self.customer.locked_until = timezone.now() + timedelta(minutes=15)
        self.customer.save(update_fields=["locked_until"])
        locked_requests = [
            ("get", self.cart_url, None),
            ("post", self.cart_items_url, {"product": str(self.simple_product.pk), "quantity": 1}),
            ("patch", self._cart_item_url(cart_item_id), {"quantity": 2}),
            ("delete", self._cart_item_url(cart_item_id), None),
            ("post", self.cart_clear_url, None),
            ("get", self.wishlist_url, None),
            ("post", self.wishlist_items_url, {"product": str(self.simple_product.pk)}),
            ("delete", self._wishlist_item_url(wish_item_id), None),
            ("post", self._move_to_cart_url(wish_item_id), {"quantity": 1}),
        ]
        for method, url, body in locked_requests:
            resp = (
                getattr(self.client, method)(url, body, format="json")
                if body is not None
                else getattr(self.client, method)(url)
            )
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN, msg=f"{method.upper()} {url}")

        # is_active=False with valid JWT -> 401 from SimpleJWT
        self.customer.locked_until = None
        self.customer.is_active = False
        self.customer.save(update_fields=["locked_until", "is_active"])
        inactive_resp = self.client.get(self.cart_url)
        self.assertEqual(inactive_resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(inactive_resp.data["error_code"], "authentication_failed")

        # Active staff user acting as shopper is allowed
        staff = User.objects.create_user(
            email="staffshopper@example.com",
            password="StrongPassword123!",
            is_staff=True,
            is_active=True,
            email_verified=True,
            status=User.AccountStatus.ACTIVE,
        )
        staff_token = str(RefreshToken.for_user(staff).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {staff_token}")
        self.assertEqual(self.client.get(self.cart_url).status_code, status.HTTP_200_OK)

    def test_distinct_variants_not_merged_missing_ids_404_and_wishlist_deactivation(self):
        self.client.force_authenticate(user=self.customer)
        self.variant_l_inventory.quantity = 5
        self.variant_l_inventory.save()

        # Two distinct variants create two distinct CartItems
        self.client.post(
            self.cart_items_url,
            {"product": str(self.variant_product.pk), "variant": str(self.variant_m.pk), "quantity": 1},
            format="json",
        )
        res_two = self.client.post(
            self.cart_items_url,
            {"product": str(self.variant_product.pk), "variant": str(self.variant_l.pk), "quantity": 2},
            format="json",
        )
        self.assertEqual(res_two.status_code, 200)
        self.assertEqual(res_two.data["total_items"], 2)
        self.assertEqual(res_two.data["total_quantity"], 3)

        # Clearing cart twice (already empty second time) returns 204 safely
        self.assertEqual(self.client.post(self.cart_clear_url).status_code, 204)
        self.assertEqual(self.client.post(self.cart_clear_url).status_code, 204)

        # Nonexistent UUIDs return 404 with structured error_code
        missing_uuid = uuid.uuid4()
        self.assertEqual(
            self.client.patch(self._cart_item_url(missing_uuid), {"quantity": 1}, format="json").status_code,
            404,
        )
        self.assertEqual(self.client.delete(self._cart_item_url(missing_uuid)).status_code, 404)
        self.assertEqual(self.client.delete(self._wishlist_item_url(missing_uuid)).status_code, 404)
        self.assertEqual(
            self.client.post(self._move_to_cart_url(missing_uuid), {}, format="json").status_code,
            404,
        )

        # Invalid quantities rejected on PATCH and move-to-cart
        added = self.client.post(
            self.cart_items_url,
            {"product": str(self.simple_product.pk), "quantity": 1},
            format="json",
        )
        cart_line_id = added.data["items"][0]["id"]
        for bad_qty in (0, -1, True, 1.5, None):
            self.assertEqual(
                self.client.patch(
                    self._cart_item_url(cart_line_id),
                    {"quantity": bad_qty},
                    format="json",
                ).status_code,
                400,
            )

        # Inactive product cannot be added to wishlist; deactivating after add flags unavailable
        self.simple_product.is_active = False
        self.simple_product.save(update_fields=["is_active"])
        self.assertEqual(
            self.client.post(
                self.wishlist_items_url,
                {"product": str(self.simple_product.pk)},
                format="json",
            ).status_code,
            400,
        )
        self.simple_product.is_active = True
        self.simple_product.save(update_fields=["is_active"])

        w_added = self.client.post(
            self.wishlist_items_url,
            {"product": str(self.simple_product.pk)},
            format="json",
        )
        self.assertEqual(w_added.status_code, 201)
        w_id = w_added.data["item"]["id"]

        self.simple_product.is_active = False
        self.simple_product.save(update_fields=["is_active"])
        w_get = self.client.get(self.wishlist_url)
        self.assertFalse(w_get.data["items"][0]["availability"]["is_available"])
        self.assertEqual(w_get.data["items"][0]["availability"]["stock_status"], "INACTIVE")
        self.assertEqual(
            self.client.post(self._move_to_cart_url(w_id), {}, format="json").status_code,
            400,
        )
