"""Extend Inventory for isolated VendorOffer + Warehouse stock tracking (MV-1F.8A)."""

import django.db.models.deletion
from django.db import migrations, models


FORWARD = """
CREATE FUNCTION public.inv_offer_warehouse_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    o_vendor uuid;
    o_product uuid;
    o_variant uuid;
    w_vendor uuid;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF (NEW.offer_id, NEW.warehouse_id, NEW.product_id, NEW.variant_id)
           IS DISTINCT FROM
           (OLD.offer_id, OLD.warehouse_id, OLD.product_id, OLD.variant_id) THEN
            RAISE EXCEPTION 'Inventory identity is permanent' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;

    IF NEW.offer_id IS NOT NULL THEN
        SELECT vendor_id, product_id, variant_id
          INTO o_vendor, o_product, o_variant
          FROM public.catalog_vendoroffer
         WHERE id = NEW.offer_id;
        SELECT vendor_id
          INTO w_vendor
          FROM public.warehouses_warehouse
         WHERE id = NEW.warehouse_id;
        IF o_product IS DISTINCT FROM NEW.product_id
           OR o_variant IS DISTINCT FROM NEW.variant_id THEN
            RAISE EXCEPTION 'Inventory target must match VendorOffer target' USING ERRCODE = '23514';
        END IF;
        IF o_vendor IS DISTINCT FROM w_vendor THEN
            RAISE EXCEPTION 'VendorOffer and Warehouse must belong to the same vendor' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER inv_offer_warehouse_guard BEFORE INSERT OR UPDATE ON public.inventory_inventory
  FOR EACH ROW EXECUTE FUNCTION public.inv_offer_warehouse_guard();
REVOKE ALL ON FUNCTION public.inv_offer_warehouse_guard() FROM PUBLIC;

CREATE FUNCTION public.stock_movement_immutability_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    RAISE EXCEPTION 'StockMovement records are immutable' USING ERRCODE = '23514';
END $$;
CREATE TRIGGER stock_movement_immutability_guard BEFORE UPDATE OR DELETE ON public.inventory_stockmovement
  FOR EACH ROW EXECUTE FUNCTION public.stock_movement_immutability_guard();
REVOKE ALL ON FUNCTION public.stock_movement_immutability_guard() FROM PUBLIC;
"""


REVERSE = """
DROP TRIGGER stock_movement_immutability_guard ON public.inventory_stockmovement;
DROP FUNCTION public.stock_movement_immutability_guard();
DROP TRIGGER inv_offer_warehouse_guard ON public.inventory_inventory;
DROP FUNCTION public.inv_offer_warehouse_guard();
"""


def install_guards(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(FORWARD, params=None)


def remove_guards(apps, schema_editor):
    db = schema_editor.connection
    if db.vendor == "postgresql":
        schema_editor.execute("LOCK TABLE inventory_inventory IN ACCESS EXCLUSIVE MODE")
    if apps.get_model("inventory", "Inventory").objects.using(db.alias).filter(
        models.Q(offer__isnull=False) | models.Q(warehouse__isnull=False)
    ).exists():
        raise RuntimeError(
            "Cannot reverse inventory 0003 while marketplace inventory records exist. Retain schema and roll back code."
        )
    if db.vendor == "postgresql":
        schema_editor.execute(REVERSE, params=None)


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0007_vendor_offers"),
        ("inventory", "0002_inventory_composite_variant_fk"),
        ("warehouses", "0003_manager_review_corrections"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="inventory",
            name="inv_unique_product_level",
        ),
        migrations.RemoveConstraint(
            model_name="inventory",
            name="inv_unique_variant_level",
        ),
        migrations.AddField(
            model_name="inventory",
            name="offer",
            field=models.ForeignKey(
                blank=True,
                db_index=False,
                help_text="Optional marketplace VendorOffer. NULL indicates legacy single-vendor inventory.",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="inventories",
                to="catalog.vendoroffer",
            ),
        ),
        migrations.AddField(
            model_name="inventory",
            name="warehouse",
            field=models.ForeignKey(
                blank=True,
                db_index=False,
                help_text="Optional seller Warehouse. Must be set iff offer is set.",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="inventories",
                to="warehouses.warehouse",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventory",
            constraint=models.CheckConstraint(
                condition=models.Q(("offer__isnull", True), ("warehouse__isnull", True))
                | models.Q(("offer__isnull", False), ("warehouse__isnull", False)),
                name="inv_offer_warehouse_pair",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventory",
            constraint=models.UniqueConstraint(
                condition=models.Q(("offer__isnull", True), ("variant__isnull", True)),
                fields=("product",),
                name="inv_unique_product_level",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventory",
            constraint=models.UniqueConstraint(
                condition=models.Q(("offer__isnull", True), ("variant__isnull", False)),
                fields=("variant",),
                name="inv_unique_variant_level",
            ),
        ),
        migrations.AddConstraint(
            model_name="inventory",
            constraint=models.UniqueConstraint(
                condition=models.Q(("offer__isnull", False)),
                fields=("offer", "warehouse"),
                name="inv_unique_offer_warehouse",
            ),
        ),
        migrations.AddIndex(
            model_name="inventory",
            index=models.Index(
                fields=["offer", "warehouse", "is_active"],
                name="inv_offer_wh_active_idx",
            ),
        ),
        migrations.RunPython(install_guards, remove_guards),
    ]
