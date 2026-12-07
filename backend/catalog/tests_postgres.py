"""PostgreSQL-specific constraint and SQL price query tests for Catalog pricing.

Runs only when Django's active database backend is PostgreSQL.
"""

from __future__ import annotations

from decimal import Decimal
import unittest
import uuid

from django.db import IntegrityError, connection
from django.test import TransactionTestCase

from catalog.models import Category, Product, ProductPrice, ProductVariant, TaxRate


@unittest.skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL constraint tests require PostgreSQL database backend.",
)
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
