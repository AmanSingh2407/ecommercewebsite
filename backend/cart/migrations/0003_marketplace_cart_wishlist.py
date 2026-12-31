"""Extend CartItem and WishlistItem for isolated VendorOffer marketplace support (MV-1F.9A)."""

import django.db.models.deletion
from django.db import migrations, models


FORWARD = """
CREATE FUNCTION public.cart_item_offer_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    o_product uuid;
    o_variant uuid;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF (NEW.cart_id, NEW.product_id, NEW.variant_id, NEW.offer_id)
           IS DISTINCT FROM
           (OLD.cart_id, OLD.product_id, OLD.variant_id, OLD.offer_id) THEN
            RAISE EXCEPTION 'CartItem identity is permanent' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;

    -- Serialize concurrent cart-scope checks even on direct SQL inserts.
    PERFORM 1 FROM public.cart_cart WHERE id = NEW.cart_id FOR UPDATE;
    IF NEW.offer_id IS NOT NULL THEN
        SELECT product_id, variant_id INTO o_product, o_variant
          FROM public.catalog_vendoroffer WHERE id = NEW.offer_id;
        IF o_product IS DISTINCT FROM NEW.product_id
           OR o_variant IS DISTINCT FROM NEW.variant_id THEN
            RAISE EXCEPTION 'CartItem target must match VendorOffer target' USING ERRCODE = '23514';
        END IF;
        IF EXISTS (SELECT 1 FROM public.cart_cartitem WHERE cart_id = NEW.cart_id AND offer_id IS NULL) THEN
            RAISE EXCEPTION 'Cannot mix legacy and marketplace items in the same cart' USING ERRCODE = '23514';
        END IF;
    ELSE
        IF EXISTS (SELECT 1 FROM public.cart_cartitem WHERE cart_id = NEW.cart_id AND offer_id IS NOT NULL) THEN
            RAISE EXCEPTION 'Cannot mix legacy and marketplace items in the same cart' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER cart_item_offer_guard BEFORE INSERT OR UPDATE ON public.cart_cartitem
  FOR EACH ROW EXECUTE FUNCTION public.cart_item_offer_guard();
REVOKE ALL ON FUNCTION public.cart_item_offer_guard() FROM PUBLIC;

CREATE FUNCTION public.wishlist_item_offer_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    o_product uuid;
    o_variant uuid;
BEGIN
    IF NEW.preferred_offer_id IS NOT NULL THEN
        SELECT product_id, variant_id INTO o_product, o_variant
          FROM public.catalog_vendoroffer WHERE id = NEW.preferred_offer_id;
        IF o_product IS DISTINCT FROM NEW.product_id
           OR o_variant IS DISTINCT FROM NEW.variant_id THEN
            RAISE EXCEPTION 'Wishlist preferred_offer must match product and variant' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER wishlist_item_offer_guard BEFORE INSERT OR UPDATE ON public.cart_wishlistitem
  FOR EACH ROW EXECUTE FUNCTION public.wishlist_item_offer_guard();
REVOKE ALL ON FUNCTION public.wishlist_item_offer_guard() FROM PUBLIC;
"""


REVERSE = """
DROP TRIGGER wishlist_item_offer_guard ON public.cart_wishlistitem;
DROP FUNCTION public.wishlist_item_offer_guard();
DROP TRIGGER cart_item_offer_guard ON public.cart_cartitem;
DROP FUNCTION public.cart_item_offer_guard();
"""


def install_guards(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(FORWARD, params=None)


def remove_guards(apps, schema_editor):
    db = schema_editor.connection
    if db.vendor == "postgresql":
        schema_editor.execute("LOCK TABLE cart_cartitem, cart_wishlistitem IN ACCESS EXCLUSIVE MODE")
    cart_item = apps.get_model("cart", "CartItem")
    wishlist_item = apps.get_model("cart", "WishlistItem")
    if (
        cart_item.objects.using(db.alias).filter(
            models.Q(offer__isnull=False) | models.Q(added_unit_price__isnull=False)
        ).exists()
        or wishlist_item.objects.using(db.alias).filter(preferred_offer__isnull=False).exists()
    ):
        raise RuntimeError(
            "Cannot reverse cart 0003 while marketplace cart items, reference prices, or preferred offers exist."
        )
    if db.vendor == "postgresql":
        schema_editor.execute(REVERSE, params=None)


class Migration(migrations.Migration):

    dependencies = [
        ("cart", "0002_guest_cart"),
        ("catalog", "0007_vendor_offers"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="cartitem",
            name="cart_item_uniq_product",
        ),
        migrations.RemoveConstraint(
            model_name="cartitem",
            name="cart_item_uniq_variant",
        ),
        migrations.AddField(
            model_name="cartitem",
            name="added_currency",
            field=models.CharField(
                blank=True,
                help_text="ISO 4217 currency paired with added_unit_price.",
                max_length=3,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="cartitem",
            name="added_unit_price",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="Informational server-resolved final unit price captured on addition (never authoritative for checkout).",
                max_digits=12,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="cartitem",
            name="offer",
            field=models.ForeignKey(
                blank=True,
                db_index=False,
                help_text="Optional marketplace VendorOffer. NULL denotes a legacy single-store cart line.",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="cart_items",
                to="catalog.vendoroffer",
            ),
        ),
        migrations.AddField(
            model_name="wishlistitem",
            name="preferred_offer",
            field=models.ForeignKey(
                blank=True,
                help_text="Optional preferred VendorOffer matching this product/variant.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="wishlist_preferences",
                to="catalog.vendoroffer",
            ),
        ),
        migrations.AddConstraint(
            model_name="cartitem",
            constraint=models.CheckConstraint(
                condition=models.Q(("added_currency__isnull", True), ("added_unit_price__isnull", True))
                | (
                    models.Q(("added_currency__isnull", False), ("added_unit_price__isnull", False))
                    & models.Q(("added_unit_price__gte", 0))
                    & models.Q(("added_currency__regex", "^[A-Z]{3}$"))
                ),
                name="cart_item_ref_price_pair",
            ),
        ),
        migrations.AddConstraint(
            model_name="cartitem",
            constraint=models.UniqueConstraint(
                condition=models.Q(("offer__isnull", True), ("variant__isnull", True)),
                fields=("cart", "product"),
                name="cart_item_uniq_product",
            ),
        ),
        migrations.AddConstraint(
            model_name="cartitem",
            constraint=models.UniqueConstraint(
                condition=models.Q(("offer__isnull", True), ("variant__isnull", False)),
                fields=("cart", "variant"),
                name="cart_item_uniq_variant",
            ),
        ),
        migrations.AddConstraint(
            model_name="cartitem",
            constraint=models.UniqueConstraint(
                condition=models.Q(("offer__isnull", False)),
                fields=("cart", "offer"),
                name="cart_item_uniq_offer",
            ),
        ),
        migrations.AddIndex(
            model_name="cartitem",
            index=models.Index(fields=["cart", "offer"], name="cart_item_offer_idx"),
        ),
        migrations.RunPython(install_guards, remove_guards),
    ]
