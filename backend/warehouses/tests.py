"""Model guards only. Persisted site tests require private storage and encryption approval."""

from unittest.mock import patch
from uuid import uuid4

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db.models.functions import Now
from django.test import SimpleTestCase

from .models import Warehouse


# Warehouse Schema Tests
class WarehouseSchemaTests(SimpleTestCase):
    def test_ownership_is_immutable(self):
        old = Warehouse(vendor_id=uuid4(), label="Site A", country="IN", pickup=True)
        changed = Warehouse(pk=old.pk, vendor_id=uuid4(), label="Site A", country="IN", pickup=True)
        changed._state.adding = False
        with patch.object(Warehouse.objects, "get", return_value=old):
            with self.assertRaises(ValidationError):
                changed.clean()

    def test_verified_address_is_immutable(self):
        old = Warehouse(vendor_id=uuid4(), label="Site A", country="IN", pickup=True, state="ACTIVE", city="Original")
        changed = Warehouse(pk=old.pk, vendor_id=old.vendor_id, label="Site A", country="IN", pickup=True, city="Changed")
        changed._state.adding = False
        with patch.object(Warehouse.objects, "get", return_value=old):
            with self.assertRaises(ValidationError):
                changed.clean()

    def test_site_requires_purpose(self):
        with self.assertRaises(ValidationError):
            Warehouse(label="Site A", country="IN").clean()

    def test_default_requires_active_matching_purpose(self):
        for site in (
            Warehouse(label="Site A", country="IN", pickup=True, default_pickup=True),
            Warehouse(label="Site A", country="IN", returns=True, default_return=True, state="INACTIVE"),
            Warehouse(label="Site A", country="IN", pickup=True, default_return=True, state="ACTIVE"),
            Warehouse(label="Site A", country="IN", returns=True, default_pickup=True, state="ACTIVE"),
        ):
            with self.assertRaises(ValidationError):
                site.clean()

    def test_one_site_can_fulfill_both_purposes(self):
        with patch.object(Warehouse.objects, "annotate") as mock_qs:
            mock_qs.return_value.filter.return_value.exclude.return_value.exists.return_value = False
            Warehouse(label="Site A", country="IN", pickup=True, returns=True, default_pickup=True, default_return=True, state="ACTIVE").clean()

    def test_country_code_validation(self):
        for valid in ("IN", "US", "GB"):
            Warehouse(label="Site A", country=valid, pickup=True).clean()
        for invalid in ("in", "IND", "12", "I", "I1", "IN\n", "", "  "):
            with self.subTest(country=invalid):
                with self.assertRaises(ValidationError):
                    Warehouse(label="Site A", country=invalid, pickup=True).clean()

    def test_label_blank_and_duplicate_active_validation(self):
        for blank in ("", "   ", None):
            with self.assertRaises(ValidationError):
                Warehouse(label=blank, country="IN", pickup=True).clean()
        site = Warehouse(vendor_id=uuid4(), label="  Main Hub  ", country="IN", pickup=True, state="ACTIVE")
        with patch.object(Warehouse.objects, "annotate") as mock_qs:
            mock_qs.return_value.filter.return_value.exclude.return_value.exists.return_value = True
            with self.assertRaises(ValidationError) as ctx:
                site.clean()
            self.assertIn("Duplicate warehouse name.", str(ctx.exception))

    def test_courier_ref_optional_and_timestamp_defaults(self):
        w = Warehouse(label="Site A", country="IN", pickup=True)
        self.assertIsNone(w.courier_location_ref)
        w.clean()
        for fname in ("created_at", "updated_at"):
            self.assertIsInstance(Warehouse._meta.get_field(fname).db_default, Now)

    def test_defaults_unique_per_vendor_by_design(self):
        constraints = {c.name: c for c in Warehouse._meta.constraints}
        for field in ("default_pickup", "default_return"):
            constraint = constraints["warehouse_" + field]
            self.assertEqual(constraint.fields, ("vendor",))
            self.assertEqual(constraint.condition.children, [(field, True)])

    def test_site_write_and_exposure_guards(self):
        site = Warehouse(label="private-demo")
        self.assertFalse(admin.site.is_registered(Warehouse))
        self.assertNotIn(site.label, str(site))
        with self.assertRaises(ValidationError):
            site.save()
        with self.assertRaises(ValidationError):
            Warehouse.objects.bulk_create([site])
        with self.assertRaises(ValidationError):
            Warehouse.objects.update(state="ACTIVE")
