"""Add vendor-offer-specific pricing, bulk tiers, and append-only price history."""

from decimal import Decimal
import django.core.validators
import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


FORWARD = """
CREATE FUNCTION public.catalog_offer_price_identity_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Offer prices cannot be deleted' USING ERRCODE = '23514';
    END IF;
    IF (NEW.id, NEW.offer_id, NEW.currency, NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.offer_id, OLD.currency, OLD.created_at) THEN
        RAISE EXCEPTION 'Offer price identity is permanent' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER offer_price_identity_guard BEFORE UPDATE OR DELETE ON public.catalog_vendorofferprice
  FOR EACH ROW EXECUTE FUNCTION public.catalog_offer_price_identity_guard();
REVOKE ALL ON FUNCTION public.catalog_offer_price_identity_guard() FROM PUBLIC;

CREATE FUNCTION public.catalog_offer_price_history_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    RAISE EXCEPTION 'Offer price history is permanent' USING ERRCODE = '23514';
END $$;
CREATE TRIGGER offer_price_history_guard BEFORE UPDATE OR DELETE ON public.catalog_vendorofferpricehistory
  FOR EACH ROW EXECUTE FUNCTION public.catalog_offer_price_history_guard();
REVOKE ALL ON FUNCTION public.catalog_offer_price_history_guard() FROM PUBLIC;
"""


REVERSE = """
DROP TRIGGER offer_price_history_guard ON public.catalog_vendorofferpricehistory;
DROP FUNCTION public.catalog_offer_price_history_guard();
DROP TRIGGER offer_price_identity_guard ON public.catalog_vendorofferprice;
DROP FUNCTION public.catalog_offer_price_identity_guard();
"""


def install_guards(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(FORWARD, params=None)


def remove_guards(apps, schema_editor):
    db = schema_editor.connection
    if db.vendor == "postgresql":
        schema_editor.execute(
            "LOCK TABLE catalog_vendorofferprice, catalog_vendorofferbulkpricetier, catalog_vendorofferpricehistory IN ACCESS EXCLUSIVE MODE"
        )
    if (
        apps.get_model("catalog", "VendorOfferPrice").objects.using(db.alias).exists()
        or apps.get_model("catalog", "VendorOfferPriceHistory").objects.using(db.alias).exists()
    ):
        raise RuntimeError(
            "Cannot reverse catalog 0010 while offer pricing records exist. Retain schema and roll back code."
        )
    if db.vendor == "postgresql":
        schema_editor.execute(REVERSE, params=None)


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0009_offer_event_reason"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="VendorOfferPrice",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("currency", models.CharField(max_length=3)),
                ("mrp", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("selling_price", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("is_tax_inclusive", models.BooleanField(blank=True, default=None, null=True)),
                ("effective_from", models.DateTimeField(blank=True, null=True)),
                ("effective_until", models.DateTimeField(blank=True, null=True)),
                ("is_active", models.BooleanField(default=True)),
                ("offer", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="prices", to="catalog.vendoroffer")),
                ("tax_rate", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="offer_prices", to="catalog.taxrate")),
            ],
        ),
        migrations.CreateModel(
            name="VendorOfferBulkPriceTier",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("min_quantity", models.PositiveIntegerField(validators=[django.core.validators.MinValueValidator(1)])),
                ("max_quantity", models.PositiveIntegerField(blank=True, null=True, validators=[django.core.validators.MinValueValidator(1)])),
                ("unit_selling_price", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("is_active", models.BooleanField(default=True)),
                ("offer_price", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="bulk_tiers", to="catalog.vendorofferprice")),
            ],
            options={
                "ordering": ["min_quantity", "id"],
            },
        ),
        migrations.CreateModel(
            name="VendorOfferPriceHistory",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("sequence", models.PositiveBigIntegerField()),
                ("action", models.CharField(choices=[("CREATED", "Created"), ("UPDATED", "Updated"), ("ACTIVATED", "Activated"), ("DEACTIVATED", "Deactivated"), ("BULK_TIERS_UPDATED", "Bulk Tiers Updated")], max_length=20)),
                ("currency", models.CharField(max_length=3)),
                ("mrp", models.DecimalField(decimal_places=2, max_digits=12)),
                ("selling_price", models.DecimalField(decimal_places=2, max_digits=12)),
                ("is_tax_inclusive", models.BooleanField(blank=True, null=True)),
                ("effective_from", models.DateTimeField(blank=True, null=True)),
                ("effective_until", models.DateTimeField(blank=True, null=True)),
                ("is_active", models.BooleanField()),
                ("bulk_tiers_snapshot", models.JSONField(blank=True, default=list)),
                ("actor", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("offer", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="price_history", to="catalog.vendoroffer")),
                ("offer_price", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="history", to="catalog.vendorofferprice")),
                ("tax_rate", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="catalog.taxrate")),
            ],
        ),
        migrations.AddConstraint(
            model_name="vendorofferprice",
            constraint=models.CheckConstraint(condition=models.Q(("mrp__gte", Decimal("0.00"))), name="offer_price_mrp_non_neg"),
        ),
        migrations.AddConstraint(
            model_name="vendorofferprice",
            constraint=models.CheckConstraint(condition=models.Q(("selling_price__gte", Decimal("0.00"))), name="offer_price_selling_non_neg"),
        ),
        migrations.AddConstraint(
            model_name="vendorofferprice",
            constraint=models.CheckConstraint(condition=models.Q(("selling_price__lte", models.F("mrp"))), name="offer_price_selling_lte_mrp"),
        ),
        migrations.AddConstraint(
            model_name="vendorofferprice",
            constraint=models.CheckConstraint(condition=models.Q(("currency__regex", "^[A-Z]{3}$")), name="offer_price_currency_iso3_upper"),
        ),
        migrations.AddConstraint(
            model_name="vendorofferprice",
            constraint=models.CheckConstraint(
                condition=models.Q(("effective_from__isnull", True))
                | models.Q(("effective_until__isnull", True))
                | models.Q(("effective_until__gt", models.F("effective_from"))),
                name="offer_price_effective_range",
            ),
        ),
        migrations.AddConstraint(
            model_name="vendorofferprice",
            constraint=models.UniqueConstraint(condition=models.Q(("is_active", True)), fields=("offer", "currency"), name="offer_price_uniq_active_curr"),
        ),
        migrations.AddIndex(
            model_name="vendorofferprice",
            index=models.Index(fields=["offer", "currency", "is_active"], name="offer_price_lookup_idx"),
        ),
        migrations.AddConstraint(
            model_name="vendorofferbulkpricetier",
            constraint=models.CheckConstraint(condition=models.Q(("min_quantity__gte", 1)), name="offer_bulk_min_qty_pos"),
        ),
        migrations.AddConstraint(
            model_name="vendorofferbulkpricetier",
            constraint=models.CheckConstraint(
                condition=models.Q(("max_quantity__isnull", True)) | models.Q(("max_quantity__gte", models.F("min_quantity"))),
                name="offer_bulk_qty_range",
            ),
        ),
        migrations.AddConstraint(
            model_name="vendorofferbulkpricetier",
            constraint=models.CheckConstraint(condition=models.Q(("unit_selling_price__gte", Decimal("0.00"))), name="offer_bulk_price_non_neg"),
        ),
        migrations.AddConstraint(
            model_name="vendorofferbulkpricetier",
            constraint=models.UniqueConstraint(condition=models.Q(("is_active", True)), fields=("offer_price", "min_quantity"), name="offer_bulk_uniq_active_min_qty"),
        ),
        migrations.AddIndex(
            model_name="vendorofferbulkpricetier",
            index=models.Index(fields=["offer_price", "is_active", "min_quantity"], name="offer_bulk_lookup_idx"),
        ),
        migrations.AddConstraint(
            model_name="vendorofferpricehistory",
            constraint=models.UniqueConstraint(fields=("offer", "sequence"), name="offer_price_history_seq_uniq"),
        ),
        migrations.AddConstraint(
            model_name="vendorofferpricehistory",
            constraint=models.CheckConstraint(condition=models.Q(("sequence__gte", 1)), name="offer_price_history_seq_pos"),
        ),
        migrations.AddIndex(
            model_name="vendorofferpricehistory",
            index=models.Index(fields=["offer", "currency", "-sequence"], name="offer_price_hist_curr_idx"),
        ),
        migrations.RunPython(install_guards, remove_guards),
    ]
