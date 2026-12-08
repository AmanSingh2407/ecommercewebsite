# Generated cleanly to enforce Inventory(product_id, variant_id) ownership at PostgreSQL level.

from django.db import migrations


def verify_existing_inventory_ownership(apps, schema_editor):
    """Fail loudly if existing Inventory rows link a variant from another product."""
    if schema_editor.connection.vendor != "postgresql":
        return

    with schema_editor.connection.cursor() as cur:
        cur.execute(
            """
            SELECT inv.id
            FROM inventory_inventory inv
            LEFT JOIN catalog_productvariant pv ON inv.variant_id = pv.id
            WHERE inv.variant_id IS NOT NULL
              AND pv.product_id IS DISTINCT FROM inv.product_id
            LIMIT 1;
            """
        )
        if cur.fetchone():
            raise RuntimeError(
                "Aborting inventory.0002: Found Inventory row whose variant belongs to a different product."
            )


def add_inventory_composite_variant_fk(apps, schema_editor):
    """Add PostgreSQL composite FK on Inventory(product_id, variant_id) -> ProductVariant(product_id, id)."""
    if schema_editor.connection.vendor != "postgresql":
        return

    schema_editor.execute(
        """
        ALTER TABLE inventory_inventory
        ADD CONSTRAINT inv_prod_variant_fk
        FOREIGN KEY (product_id, variant_id)
        REFERENCES catalog_productvariant (product_id, id)
        MATCH SIMPLE
        ON DELETE RESTRICT
        DEFERRABLE INITIALLY DEFERRED;
        """
    )


def drop_inventory_composite_variant_fk(apps, schema_editor):
    """Drop composite product-variant foreign key on Inventory during migration rollback."""
    if schema_editor.connection.vendor != "postgresql":
        return

    schema_editor.execute(
        """
        ALTER TABLE inventory_inventory
        DROP CONSTRAINT IF EXISTS inv_prod_variant_fk;
        """
    )


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0005_pricing_integrity_and_index_optimization"),
        ("inventory", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            code=verify_existing_inventory_ownership,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.RunPython(
            code=add_inventory_composite_variant_fk,
            reverse_code=drop_inventory_composite_variant_fk,
        ),
    ]
