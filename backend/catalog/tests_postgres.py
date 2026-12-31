"""PostgreSQL-specific constraint and SQL price query tests for Catalog pricing.

Runs only when Django's active database backend is PostgreSQL.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import threading
import unittest
import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.db.models import Q
from django.test import TransactionTestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from catalog.models import (
    AttributeDefinition,
    AttributeOption,
    Brand,
    Category,
    Product,
    ProductImage,
    ProductPrice,
    ProductVariant,
    TaxRate,
)
from catalog.pricing import serialize_product_price, upsert_product_price
from store.models import StoreConfig

User = get_user_model()


@unittest.skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL constraint tests require PostgreSQL database backend.",
)
# Catalog Pricing Postgres Constraints Test Case
class CatalogPricingPostgresConstraintsTestCase(TransactionTestCase):
    """Verifies PostgreSQL partial unique indexes and CHECK constraints for Catalog pricing."""

    def setUp(self):
        self.category = Category.objects.create(
            name="PG Catalog Pricing",
            slug=f"pg-cat-{uuid.uuid4().hex[:6]}",
            is_active=True,
        )
        self.product = Product.objects.create(
            name="PG Phone",
            sku=f"PG-CAT-{uuid.uuid4().hex[:6]}",
            category=self.category,
            is_active=True,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku=f"PG-CAT-V1-{uuid.uuid4().hex[:4]}",
            attributes={"color": "black"},
            is_active=True,
        )
        self.tax = TaxRate.objects.create(
            name="GST 18%",
            code=f"pg_gst_{uuid.uuid4().hex[:6]}",
            rate_percentage=Decimal("18.00"),
            is_active=True,
        )

    def test_postgres_partial_unique_constraints_on_nullable_variant(self):
        ProductPrice.objects.create(
            product=self.product,
            variant=None,
            currency="INR",
            mrp=Decimal("1000.00"),
            selling_price=Decimal("800.00"),
            tax_rate=self.tax,
            is_tax_inclusive=True,
        )
        with self.assertRaises(IntegrityError):
            ProductPrice.objects.bulk_create(
                [
                    ProductPrice(
                        product=self.product,
                        variant=None,
                        currency="INR",
                        mrp=Decimal("1200.00"),
                        selling_price=Decimal("900.00"),
                    )
                ]
            )

        ProductPrice.objects.create(
            product=self.product,
            variant=self.variant,
            currency="INR",
            mrp=Decimal("1100.00"),
            selling_price=Decimal("850.00"),
            tax_rate=self.tax,
            is_tax_inclusive=True,
        )
        with self.assertRaises(IntegrityError):
            ProductPrice.objects.bulk_create(
                [
                    ProductPrice(
                        product=self.product,
                        variant=self.variant,
                        currency="INR",
                        mrp=Decimal("1150.00"),
                        selling_price=Decimal("880.00"),
                    )
                ]
            )

    def test_postgres_check_constraints_enforced_at_sql_layer(self):
        with self.assertRaises(IntegrityError):
            TaxRate.objects.bulk_create(
                [
                    TaxRate(
                        name="Invalid Over 100",
                        code=f"pg_bad_{uuid.uuid4().hex[:4]}",
                        rate_percentage=Decimal("120.00"),
                    )
                ]
            )

        with self.assertRaises(IntegrityError):
            ProductPrice.objects.bulk_create(
                [
                    ProductPrice(
                        product=self.product,
                        variant=None,
                        currency="USD",
                        mrp=Decimal("100.00"),
                        selling_price=Decimal("150.00"),
                    )
                ]
            )

    def test_postgres_composite_fk_blocks_mismatched_product_variant(self):
        other_product = Product.objects.create(
            name="PG Other Phone",
            sku=f"PG-CAT-OTHER-{uuid.uuid4().hex[:6]}",
            category=self.category,
            is_active=True,
        )
        # Valid product-level and valid variant-level pricing succeed via bulk_create
        valid_prod_price = ProductPrice.objects.create(
            product=other_product,
            variant=None,
            currency="INR",
            mrp=Decimal("1000.00"),
            selling_price=Decimal("800.00"),
        )
        valid_var_price = ProductPrice.objects.create(
            product=self.product,
            variant=self.variant,
            currency="INR",
            mrp=Decimal("1200.00"),
            selling_price=Decimal("900.00"),
        )
        self.assertEqual(valid_var_price.variant_id, self.variant.pk)

        # Mismatched (other_product, self.variant) rejected at PostgreSQL composite FK layer
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProductPrice.objects.bulk_create(
                    [
                        ProductPrice(
                            product=other_product,
                            variant=self.variant,
                            currency="USD",
                            mrp=Decimal("500.00"),
                            selling_price=Decimal("400.00"),
                        )
                    ]
                )

        # Raw SQL UPDATE attempting to mis-pair product_id and variant_id is also rejected
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute(
                        "UPDATE catalog_productprice SET variant_id = %s WHERE id = %s",
                        [str(self.variant.pk), str(valid_prod_price.pk)],
                    )

    def test_postgres_currency_regex_check_constraint(self):
        for bad_currency in ("inr", "IN", "123", ""):
            with self.subTest(bad_currency=bad_currency):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        ProductPrice.objects.bulk_create(
                            [
                                ProductPrice(
                                    product=self.product,
                                    variant=None,
                                    currency=bad_currency,
                                    mrp=Decimal("500.00"),
                                    selling_price=Decimal("400.00"),
                                )
                            ]
                        )

    def test_postgres_optimized_indexes_and_composite_constraints_present(self):
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT indexname FROM pg_indexes
                WHERE schemaname = 'public' AND tablename = 'catalog_taxrate'
                """
            )
            tax_indexes = {r[0] for r in cur.fetchall()}
            cur.execute(
                """
                SELECT indexname FROM pg_indexes
                WHERE schemaname = 'public' AND tablename = 'catalog_productprice'
                """
            )
            price_indexes = {r[0] for r in cur.fetchall()}
            cur.execute(
                """
                SELECT conname, contype
                FROM pg_constraint con
                JOIN pg_class rel ON rel.oid = con.conrelid
                WHERE rel.relname IN ('catalog_productprice', 'catalog_productvariant')
                """
            )
            cons = {r[0]: r[1] for r in cur.fetchall()}

        self.assertIn("cat_tax_active_rate_idx", tax_indexes)
        self.assertFalse(any("is_active" in idx and idx != "cat_tax_active_rate_idx" for idx in tax_indexes))

        self.assertIn("cat_price_pvc_act_idx", price_indexes)
        self.assertIn("cat_price_curr_act_idx", price_indexes)
        self.assertIn("cat_price_uniq_prod_curr", price_indexes)
        self.assertIn("cat_price_uniq_var_curr", price_indexes)
        self.assertFalse(any(idx.startswith("catalog_productprice_product_id_") for idx in price_indexes))
        self.assertFalse(any(idx.startswith("catalog_productprice_currency_") for idx in price_indexes))
        self.assertFalse(any(idx.startswith("catalog_productprice_is_active_") for idx in price_indexes))

        self.assertEqual(cons.get("cat_var_uniq_prod_id"), "u")
        self.assertEqual(cons.get("cat_price_prod_variant_fk"), "f")
        self.assertEqual(cons.get("cat_price_currency_iso3_upper"), "c")

    def test_postgres_concurrent_tax_rate_and_product_price_mrp_invariant(self):
        tax = TaxRate.objects.create(
            name="Concurrent GST",
            code=f"pg_conc_gst_{uuid.uuid4().hex[:6]}",
            rate_percentage=Decimal("5.00"),
            is_active=True,
        )
        price = upsert_product_price(
            product=self.product,
            variant=self.variant,
            mrp=Decimal("1000.00"),
            selling_price=Decimal("950.00"),
            currency="INR",
            tax_rate=tax,
            is_tax_inclusive=False,
        )
        barrier = threading.Barrier(2)

        def _raise_tax():
            connections.close_all()
            barrier.wait()
            try:
                t = TaxRate.objects.get(pk=tax.pk)
                t.rate_percentage = Decimal("18.00")
                t.save()
                return "tax_ok"
            except Exception as exc:
                return f"tax_err:{type(exc).__name__}"
            finally:
                connections.close_all()

        def _update_price_to_exclusive_border():
            connections.close_all()
            barrier.wait()
            try:
                upsert_product_price(
                    product=self.product,
                    variant=self.variant,
                    mrp=Decimal("1000.00"),
                    selling_price=Decimal("950.00"),
                    currency="INR",
                    tax_rate=tax,
                    is_tax_inclusive=False,
                )
                return "price_ok"
            except Exception as exc:
                return f"price_err:{type(exc).__name__}"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_raise_tax)
            f2 = pool.submit(_update_price_to_exclusive_border)
            r1, r2 = f1.result(), f2.result()

        # Tax hike (5% -> 18%) MUST be rejected because active price (950 excl) would become 1121 > 1000 MRP
        self.assertTrue(r1.startswith("tax_err:"), f"Expected tax hike rejection, got {r1}, {r2}")
        price.refresh_from_db()
        price.tax_rate.refresh_from_db()
        serialized = serialize_product_price(price, include_inactive=False)
        self.assertIsNotNone(serialized)
        self.assertLessEqual(serialized["final_price"], price.mrp)

    def test_direct_sql_over_mrp_record_is_not_purchasable(self):
        price = ProductPrice.objects.create(
            product=self.product,
            variant=self.variant,
            currency="INR",
            mrp=Decimal("1000.00"),
            selling_price=Decimal("950.00"),
            tax_rate=self.tax,
            is_tax_inclusive=True,
            is_active=True,
        )
        # Simulate out-of-band SQL bypass setting exclusive tax causing final=1121 > mrp=1000
        with connection.cursor() as cur:
            cur.execute(
                "UPDATE catalog_productprice SET is_tax_inclusive = false WHERE id = %s",
                [str(price.pk)],
            )
        price.refresh_from_db()
        self.assertIsNone(serialize_product_price(price, include_inactive=False))

    def test_postgres_concurrent_initial_store_config_creation_and_product_price_insert(self):
        StoreConfig.objects.all().delete()
        self.assertEqual(StoreConfig.objects.count(), 0)

        barrier = threading.Barrier(2)

        def _create_initial_store_config():
            connections.close_all()
            barrier.wait()
            try:
                StoreConfig.objects.create(
                    currency="INR",
                    timezone="Asia/Kolkata",
                    tax_configuration={
                        "prices_include_tax": False,
                        "default_rate": "18.00",
                    },
                )
                return "store_ok"
            except Exception as exc:
                return f"store_err:{type(exc).__name__}"
            finally:
                connections.close_all()

        def _insert_default_price():
            connections.close_all()
            barrier.wait()
            try:
                upsert_product_price(
                    product=self.product,
                    variant=self.variant,
                    mrp=Decimal("1000.00"),
                    selling_price=Decimal("950.00"),
                    currency="INR",
                    tax_rate=None,
                    is_tax_inclusive=None,
                )
                return "price_ok"
            except Exception as exc:
                return f"price_err:{type(exc).__name__}"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_create_initial_store_config)
            f2 = pool.submit(_insert_default_price)
            r1, r2 = f1.result(), f2.result()

        # Cannot have BOTH initial StoreConfig (18% excl) and 950/1000 default price succeed
        self.assertFalse(
            r1 == "store_ok" and r2 == "price_ok",
            f"Over-MRP combination should not commit concurrently: {r1}, {r2}",
        )
        self.assertTrue(
            r1.endswith("ValidationError") or r2.endswith("ValidationError"),
            f"Expected ValidationError in at least one thread, got {r1}, {r2}",
        )
        for p in ProductPrice.objects.filter(product=self.product, is_active=True):
            serialized = serialize_product_price(p, include_inactive=False)
            self.assertIsNotNone(serialized)
            self.assertLessEqual(serialized["final_price"], p.mrp)

    def test_postgres_concurrent_store_config_update_and_product_price_insert(self):
        StoreConfig.objects.all().delete()
        cfg = StoreConfig.objects.create(
            currency="INR",
            timezone="Asia/Kolkata",
            tax_configuration={"prices_include_tax": True, "default_rate": "0.00"},
        )
        barrier = threading.Barrier(2)

        def _update_store_config():
            connections.close_all()
            barrier.wait()
            try:
                sc = StoreConfig.objects.get(pk=cfg.pk)
                sc.tax_configuration = {
                    "prices_include_tax": False,
                    "default_rate": "18.00",
                }
                sc.save()
                return "store_ok"
            except Exception as exc:
                return f"store_err:{type(exc).__name__}"
            finally:
                connections.close_all()

        def _insert_default_price():
            connections.close_all()
            barrier.wait()
            try:
                upsert_product_price(
                    product=self.product,
                    variant=self.variant,
                    mrp=Decimal("1000.00"),
                    selling_price=Decimal("950.00"),
                    currency="INR",
                    tax_rate=None,
                    is_tax_inclusive=None,
                )
                return "price_ok"
            except Exception as exc:
                return f"price_err:{type(exc).__name__}"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_update_store_config)
            f2 = pool.submit(_insert_default_price)
            r1, r2 = f1.result(), f2.result()

        self.assertFalse(
            r1 == "store_ok" and r2 == "price_ok",
            f"Over-MRP combination should not commit concurrently: {r1}, {r2}",
        )
        self.assertTrue(
            r1.endswith("ValidationError") or r2.endswith("ValidationError"),
            f"Expected ValidationError in at least one thread, got {r1}, {r2}",
        )
        for p in ProductPrice.objects.filter(product=self.product, is_active=True):
            serialized = serialize_product_price(p, include_inactive=False)
            self.assertIsNotNone(serialized)
            self.assertLessEqual(serialized["final_price"], p.mrp)

    def test_postgres_concurrent_tax_rate_update_vs_direct_product_price_save(self):
        tax = TaxRate.objects.create(
            name="Concurrent Direct Save Tax",
            code=f"tax-direct-{uuid.uuid4().hex[:6]}",
            rate_percentage=Decimal("5.00"),
            is_active=True,
        )
        simple_product = Product.objects.create(
            name="PG Simple Product",
            slug=f"pg-simple-{uuid.uuid4().hex[:6]}",
            sku=f"PG-SIMPLE-{uuid.uuid4().hex[:6]}",
            category=self.category,
            is_active=True,
        )
        # Hold separate in-memory TaxRate reference to ensure ProductPrice.save() refreshes under lock
        stale_tax_ref = TaxRate.objects.get(pk=tax.pk)
        barrier = threading.Barrier(2)

        def _raise_tax():
            connections.close_all()
            barrier.wait()
            try:
                t = TaxRate.objects.get(pk=tax.pk)
                t.rate_percentage = Decimal("18.00")
                t.save()
                return "tax_ok"
            except Exception as exc:
                return f"tax_err:{type(exc).__name__}"
            finally:
                connections.close_all()

        def _direct_price_save():
            connections.close_all()
            barrier.wait()
            try:
                ProductPrice.objects.create(
                    product=simple_product,
                    variant=None,
                    currency="INR",
                    mrp=Decimal("1000.00"),
                    selling_price=Decimal("950.00"),
                    tax_rate=stale_tax_ref,
                    is_tax_inclusive=False,
                    is_active=True,
                )
                return "price_ok"
            except Exception as exc:
                return f"price_err:{type(exc).__name__}"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_raise_tax)
            f2 = pool.submit(_direct_price_save)
            r1, r2 = f1.result(), f2.result()

        self.assertFalse(
            r1 == "tax_ok" and r2 == "price_ok",
            f"Stale TaxRate in direct ProductPrice.save() should not allow over-MRP price: {r1}, {r2}",
        )
        self.assertTrue(
            r1.endswith("ValidationError") or r2.endswith("ValidationError"),
            f"Expected ValidationError in at least one thread, got {r1}, {r2}",
        )
        for p in ProductPrice.objects.filter(product=simple_product, is_active=True):
            serialized = serialize_product_price(p, include_inactive=False)
            self.assertIsNotNone(serialized)
            self.assertLessEqual(serialized["final_price"], p.mrp)

    def test_postgres_direct_sql_over_mrp_public_pricing_endpoints_return_404_and_rollback(self):
        simple_product = Product.objects.create(
            name="PG SQL Corrupt Simple",
            slug=f"pg-sql-simple-{uuid.uuid4().hex[:6]}",
            sku=f"PG-SQL-SIMP-{uuid.uuid4().hex[:6]}",
            category=self.category,
            is_active=True,
        )
        simple_price = ProductPrice.objects.create(
            product=simple_product,
            variant=None,
            currency="INR",
            mrp=Decimal("1000.00"),
            selling_price=Decimal("950.00"),
            tax_rate=self.tax,
            is_tax_inclusive=True,
            is_active=True,
        )
        variant_price = ProductPrice.objects.create(
            product=self.product,
            variant=self.variant,
            currency="INR",
            mrp=Decimal("1000.00"),
            selling_price=Decimal("950.00"),
            tax_rate=self.tax,
            is_tax_inclusive=True,
            is_active=True,
        )

        # Simulate out-of-band SQL bypass setting exclusive tax causing final=1121 > mrp=1000
        with connection.cursor() as cur:
            cur.execute(
                "UPDATE catalog_productprice SET is_tax_inclusive = false WHERE id IN (%s, %s)",
                [str(simple_price.pk), str(variant_price.pk)],
            )

        public_client = APIClient()
        prod_pricing_url = reverse("product-pricing", kwargs={"pk": simple_product.pk})
        var_pricing_url = reverse(
            "product-variant-pricing",
            kwargs={"pk": self.product.pk, "variant_id": self.variant.pk},
        )
        self.assertEqual(public_client.get(prod_pricing_url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(public_client.get(var_pricing_url).status_code, status.HTTP_404_NOT_FOUND)

        prod_detail_res = public_client.get(reverse("product-detail", kwargs={"pk": simple_product.pk}))
        self.assertEqual(prod_detail_res.status_code, status.HTTP_200_OK)
        self.assertIsNone(prod_detail_res.data["pricing"])
        self.assertFalse(prod_detail_res.data["is_purchasable"])

        var_detail_res = public_client.get(
            reverse("variant-detail", kwargs={"pk": self.variant.pk})
        )
        self.assertEqual(var_detail_res.status_code, status.HTTP_200_OK)
        self.assertIsNone(var_detail_res.data["pricing"])
        self.assertFalse(var_detail_res.data["is_purchasable"])

        # Authorized staff can still inspect corrupted/inactive pricing with ?include_inactive=true
        superuser = User.objects.create_superuser(
            email=f"pg-admin-{uuid.uuid4().hex[:6]}@example.com",
            password="SuperPassword123!",
        )
        staff_client = APIClient()
        staff_client.force_authenticate(user=superuser)
        staff_prod = staff_client.get(f"{prod_pricing_url}?include_inactive=true")
        staff_var = staff_client.get(f"{var_pricing_url}?include_inactive=true")
        self.assertEqual(staff_prod.status_code, status.HTTP_200_OK)
        self.assertEqual(staff_var.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(staff_prod.data["final_price"]), Decimal("1121.00"))
        self.assertEqual(Decimal(staff_var.data["final_price"]), Decimal("1121.00"))

        # Verify invalid StoreConfig change rolls back cleanly and preserves prior config
        ProductPrice.objects.filter(pk__in=[simple_price.pk, variant_price.pk]).delete()
        rollback_price = ProductPrice.objects.create(
            product=simple_product,
            variant=None,
            currency="INR",
            mrp=Decimal("1000.00"),
            selling_price=Decimal("950.00"),
            tax_rate=None,
            is_tax_inclusive=None,
            is_active=True,
        )
        StoreConfig.objects.all().delete()
        cfg = StoreConfig.objects.create(
            currency="INR",
            timezone="Asia/Kolkata",
            tax_configuration={"prices_include_tax": True, "default_rate": "0.00"},
        )
        with self.assertRaises(ValidationError):
            cfg.tax_configuration = {"prices_include_tax": False, "default_rate": "18.00"}
            cfg.save()
        cfg.refresh_from_db()
        rollback_price.refresh_from_db()
        self.assertEqual(cfg.tax_configuration.get("default_rate"), "0.00")
        self.assertTrue(cfg.tax_configuration.get("prices_include_tax"))
        self.assertTrue(rollback_price.is_active)


@unittest.skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL hardening tests require PostgreSQL database backend.",
)
# Catalog Hardening Postgres Test Case
class CatalogHardeningPostgresTestCase(TransactionTestCase):
    """PostgreSQL constraints, composite FKs, scoped primary images, indexes, and search eligibility."""

    def setUp(self):
        self.category = Category.objects.create(
            name="PG Apparel",
            slug=f"pg-apparel-{uuid.uuid4().hex[:6]}",
            is_active=True,
        )
        self.brand = Brand.objects.create(
            name="PG ThreadWorks",
            slug=f"pg-brand-{uuid.uuid4().hex[:6]}",
            is_active=True,
        )
        self.product_a = Product.objects.create(
            name="Cotton T-Shirt",
            slug=f"cotton-tee-{uuid.uuid4().hex[:6]}",
            sku=f"TEE-A-{uuid.uuid4().hex[:6]}",
            description="Organic combed cotton crew neck tee",
            short_description="Soft cotton tee",
            category=self.category,
            brand=self.brand,
            attributes={"color": "navy", "tags": ["cotton", "summer"], "weight": 0.25},
            is_active=True,
        )
        self.product_b = Product.objects.create(
            name="Denim Jacket",
            slug=f"denim-jacket-{uuid.uuid4().hex[:6]}",
            sku=f"JKT-B-{uuid.uuid4().hex[:6]}",
            description="Classic indigo denim outerwear",
            short_description="Denim outerwear",
            category=self.category,
            brand=self.brand,
            attributes={"color": "indigo", "tags": ["denim"], "weight": 0.9},
            is_active=True,
        )
        self.variant_a1 = ProductVariant.objects.create(
            product=self.product_a,
            sku=f"TEE-RED-{uuid.uuid4().hex[:4]}",
            attributes={"color": "red", "size": "m"},
            is_active=True,
        )
        self.variant_a2 = ProductVariant.objects.create(
            product=self.product_a,
            sku=f"TEE-BLU-{uuid.uuid4().hex[:4]}",
            attributes={"color": "blue", "size": "l"},
            is_active=True,
        )
        self.variant_b1 = ProductVariant.objects.create(
            product=self.product_b,
            sku=f"JKT-IND-{uuid.uuid4().hex[:4]}",
            attributes={"color": "indigo", "size": "l"},
            is_active=True,
        )

    def test_postgres_product_image_composite_fk_and_bulk_rejection(self):
        # Nullable product-level image and same-product variant image succeed
        prod_img = ProductImage.objects.create(
            product=self.product_a,
            variant=None,
            image="products/images/tee-main.png",
            is_primary=True,
        )
        var_img = ProductImage.objects.create(
            product=self.product_a,
            variant=self.variant_a1,
            image="products/images/tee-red.png",
            is_primary=True,
        )
        self.assertIsNone(prod_img.variant_id)
        self.assertEqual(var_img.variant_id, self.variant_a1.pk)

        # Model validation rejects mismatched product-variant ownership
        with self.assertRaises(ValidationError):
            ProductImage.objects.create(
                product=self.product_a,
                variant=self.variant_b1,
                image="products/images/mismatch.png",
            )

        # bulk_create bypasses model save() -> rejected at DB by cat_img_prod_var_fk
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProductImage.objects.bulk_create(
                    [
                        ProductImage(
                            product=self.product_a,
                            variant=self.variant_b1,
                            image="products/images/bulk-bad.png",
                        )
                    ]
                )

        # Direct SQL INSERT and UPDATE bypasses -> rejected at DB by cat_img_prod_var_fk
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO catalog_productimage
                        (id, created_at, updated_at, product_id, variant_id, image, alt_text, is_primary, display_order)
                        VALUES (%s, NOW(), NOW(), %s, %s, 'products/images/sql.png', '', FALSE, 0);
                        """,
                        [str(uuid.uuid4()), str(self.product_a.pk), str(self.variant_b1.pk)],
                    )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProductImage.objects.filter(pk=var_img.pk).update(product_id=self.product_b.pk)

    def test_postgres_scoped_primary_images_and_concurrent_promotion(self):
        # Each scope (product-level, variant A1, variant A2) holds an independent primary image
        p_img1 = ProductImage.objects.create(
            product=self.product_a, variant=None, image="products/images/p1.png", is_primary=True
        )
        p_img2 = ProductImage.objects.create(
            product=self.product_a, variant=None, image="products/images/p2.png", is_primary=False
        )
        v1_img1 = ProductImage.objects.create(
            product=self.product_a, variant=self.variant_a1, image="products/images/v1-1.png", is_primary=True
        )
        v1_img2 = ProductImage.objects.create(
            product=self.product_a, variant=self.variant_a1, image="products/images/v1-2.png", is_primary=False
        )
        v2_img1 = ProductImage.objects.create(
            product=self.product_a, variant=self.variant_a2, image="products/images/v2-1.png", is_primary=True
        )

        # DB rejects second primary image in product-level scope via bulk_create
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProductImage.objects.bulk_create(
                    [
                        ProductImage(
                            product=self.product_a,
                            variant=None,
                            image="products/images/p-dup.png",
                            is_primary=True,
                        )
                    ]
                )

        # DB rejects second primary image in same variant scope via bulk_create
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProductImage.objects.bulk_create(
                    [
                        ProductImage(
                            product=self.product_a,
                            variant=self.variant_a1,
                            image="products/images/v1-dup.png",
                            is_primary=True,
                        )
                    ]
                )

        # Concurrent primary image promotion within same variant scope serializes cleanly
        barrier = threading.Barrier(2, timeout=10)

        def _promote(img_id):
            connections.close_all()
            barrier.wait()
            try:
                img = ProductImage.objects.get(pk=img_id)
                img.is_primary = True
                img.save(update_fields=["is_primary", "updated_at"])
                return "ok"
            except Exception as exc:
                return f"err:{type(exc).__name__}"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_promote, v1_img1.pk)
            f2 = pool.submit(_promote, v1_img2.pk)
            r1, r2 = f1.result(), f2.result()

        self.assertEqual((r1, r2), ("ok", "ok"))
        self.assertEqual(
            ProductImage.objects.filter(variant=self.variant_a1, is_primary=True).count(),
            1,
        )
        # Product-level primary and variant A2 primary remain completely untouched!
        p_img1.refresh_from_db()
        v2_img1.refresh_from_db()
        self.assertTrue(p_img1.is_primary)
        self.assertTrue(v2_img1.is_primary)

        # Also promote p_img2 concurrently with variant promotion and verify zero cross-scope loss
        barrier2 = threading.Barrier(2, timeout=10)

        def _promote_cross(img_id):
            connections.close_all()
            barrier2.wait()
            try:
                img = ProductImage.objects.get(pk=img_id)
                img.is_primary = True
                img.save()
                return "ok"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f3 = pool.submit(_promote_cross, p_img2.pk)
            f4 = pool.submit(_promote_cross, v1_img1.pk)
            r3, r4 = f3.result(), f4.result()

        self.assertEqual((r3, r4), ("ok", "ok"))
        self.assertEqual(
            ProductImage.objects.filter(product=self.product_a, variant__isnull=True, is_primary=True).count(),
            1,
        )
        self.assertEqual(
            ProductImage.objects.filter(variant=self.variant_a1, is_primary=True).count(),
            1,
        )

    def test_postgres_variant_image_cascade_deletion_preserves_product_images(self):
        prod_img = ProductImage.objects.create(
            product=self.product_a, variant=None, image="products/images/keep.png", is_primary=True
        )
        var_img = ProductImage.objects.create(
            product=self.product_a, variant=self.variant_a1, image="products/images/drop.png", is_primary=True
        )

        # Raw SQL delete of variant cascades variant images via cat_img_prod_var_fk
        # without converting them into variant=NULL product images.
        with connection.cursor() as cur:
            cur.execute("DELETE FROM catalog_productvariant WHERE id = %s;", [str(self.variant_a1.pk)])

        self.assertFalse(ProductImage.objects.filter(pk=var_img.pk).exists())
        self.assertTrue(ProductImage.objects.filter(pk=prod_img.pk, variant__isnull=True).exists())

    def test_postgres_check_constraints_for_category_attributes_and_normalization(self):
        # 1. Category self-parent CHECK (cat_no_self_parent)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Category.objects.filter(pk=self.category.pk).update(parent_id=self.category.pk)

        # 2. AttributeDefinition data_type CHECK (attr_def_valid_data_type)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AttributeDefinition.objects.bulk_create(
                    [AttributeDefinition(name="Video", code="video_clip", data_type="video")]
                )

        # 3. Slug / SKU / Code / Option Value normalization CHECKs at DB level
        attr = AttributeDefinition.objects.create(
            name="Material", code="material", data_type=AttributeDefinition.DataType.SELECT
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Category.objects.bulk_create([Category(name="Mixed", slug="Mixed-Slug")])
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Brand.objects.bulk_create([Brand(name="MixedB", slug="Mixed-Brand")])
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Product.objects.bulk_create(
                    [Product(name="BadSku", slug="bad-sku", sku="lowercase-sku", category=self.category)]
                )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProductVariant.objects.bulk_create(
                    [ProductVariant(product=self.product_a, sku="lower-var-sku", combination_key="k:v")]
                )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AttributeDefinition.objects.bulk_create(
                    [AttributeDefinition(name="Hyphen", code="bad-code", data_type="text")]
                )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AttributeOption.objects.bulk_create(
                    [AttributeOption(attribute=attr, label="Bad", value="Bad-Opt")]
                )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TaxRate.objects.bulk_create(
                    [TaxRate(name="BadTax", code="BAD-TAX", rate_percentage=Decimal("5.00"))]
                )

    def test_postgres_hardening_indexes_and_query_plan_eligibility(self):
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT indexname
                FROM pg_indexes
                WHERE schemaname = 'public' AND tablename LIKE 'catalog_%';
                """
            )
            index_names = {row[0] for row in cur.fetchall()}

        expected_present = {
            "prod_attrs_gin_idx",
            "prod_var_attrs_gin_idx",
            "cat_name_upper_trgm_idx",
            "brand_name_upper_trgm_idx",
            "prod_name_upper_trgm_idx",
            "prod_sku_upper_trgm_idx",
            "prod_slug_upper_trgm_idx",
            "prod_desc_upper_trgm_idx",
            "prod_sdesc_upper_trgm_idx",
            "unique_primary_image_per_product_level",
            "unique_primary_image_per_variant",
        }
        self.assertTrue(expected_present.issubset(index_names), f"Missing: {expected_present - index_names}")

        # Verify redundant single-column indexes removed in 0006 are gone
        for prefix in (
            "catalog_product_category_id_",
            "catalog_product_brand_id_",
            "catalog_product_is_active_",
            "catalog_product_is_featured_",
            "catalog_productvariant_product_id_",
            "catalog_productimage_product_id_",
            "catalog_productimage_is_primary_",
            "catalog_category_parent_id_",
            "catalog_attributeoption_attribute_id_",
            "catalog_categoryattribute_category_id_",
        ):
            self.assertFalse(
                any(name.startswith(prefix) for name in index_names),
                f"Redundant index still present for prefix {prefix}",
            )

        # Verify PostgreSQL planner eligibility with enable_seqscan = off inside transaction
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("SET LOCAL enable_seqscan = off;")

                def _explain(qs):
                    sql, params = qs.query.sql_with_params()
                    cur.execute(f"EXPLAIN {sql}", params)
                    return "\n".join(r[0] for r in cur.fetchall())

                plan_prod_json = _explain(Product.objects.filter(attributes__contains={"color": "navy"}))
                self.assertIn("prod_attrs_gin_idx", plan_prod_json)

                plan_var_json = _explain(ProductVariant.objects.filter(attributes__contains={"color": "red"}))
                self.assertIn("prod_var_attrs_gin_idx", plan_var_json)

                plan_prod_search = _explain(
                    Product.objects.filter(
                        Q(name__icontains="cotton")
                        | Q(sku__icontains="cotton")
                        | Q(slug__icontains="cotton")
                        | Q(description__icontains="cotton")
                        | Q(short_description__icontains="cotton")
                    )
                )
                self.assertIn("prod_name_upper_trgm_idx", plan_prod_search)

                plan_cat_search = _explain(Category.objects.filter(name__icontains="apparel"))
                self.assertIn("cat_name_upper_trgm_idx", plan_cat_search)

                plan_brand_search = _explain(Brand.objects.filter(name__icontains="thread"))
                self.assertIn("brand_name_upper_trgm_idx", plan_brand_search)
