from decimal import Decimal
from unittest import skipUnless

from django.db import IntegrityError, connection, transaction
from django.test import TestCase

from catalog.models import TaxRate
from .models import ShippingMethod, ShippingRate, ShippingZone, ShippingZoneRule
from .services import calculate_shipping_quote


# Shipping Integration Tests
class ShippingIntegrationTests(TestCase):
    def setUp(self):
        zone = ShippingZone.objects.create(name="Domestic", code="domestic")
        self.rule = ShippingZoneRule.objects.create(
            zone=zone, country="India", match_type=ShippingZoneRule.MatchType.COUNTRY_STATE,
        )
        tax = TaxRate.objects.create(name="GST", code="gst", rate_percentage=Decimal("18"))
        method = ShippingMethod.objects.create(
            code="ground", name="Ground", tax_rate=tax, is_taxable=True, is_tax_inclusive=False,
        )
        self.slab = dict(
            zone=zone, shipping_method=method, currency="INR",
            rate_type=ShippingRate.RateType.ORDER_VALUE_SLAB, base_charge=Decimal("100"),
        )
        self.rate = ShippingRate.objects.create(
            **self.slab, min_order_value=Decimal("0"), max_order_value=Decimal("500"),
        )

    def test_quote_uses_catalog_tax_and_adjacent_rate(self):
        second = ShippingRate.objects.create(
            **self.slab, min_order_value=Decimal("500"), max_order_value=Decimal("1000"),
        )
        for amount, expected in [("499.99", self.rate), ("500", second)]:
            quote = calculate_shipping_quote(
                country="India", state="Goa", city="Panaji", postal_code="403001",
                eligible_subtotal=Decimal(amount), shipping_method="ground", currency="INR",
            )
            self.assertEqual(quote["matched_rule_id"], self.rule.pk)
            self.assertEqual(quote["shipping_rate_id"], expected.pk)
            self.assertEqual(quote["shipping_tax_amount"], Decimal("18"))
            self.assertEqual(quote["total_shipping_cost"], Decimal("118"))

    @skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL exclusion constraint")
    def test_database_rejects_overlapping_active_rates(self):
        # Bypass model validation to exercise the actual GiST constraint.
        overlap = ShippingRate(
            **self.slab, min_order_value=Decimal("400"), max_order_value=Decimal("600"),
        )
        with self.assertRaises(IntegrityError) as caught, transaction.atomic():
            ShippingRate.objects.bulk_create([overlap])
        self.assertEqual(caught.exception.__cause__.diag.constraint_name, "ship_rate_no_active_overlap")
