"""Create persisted MarketplaceCheckoutSession, FulfillmentGroup, and Item models (MV-1F.10A)."""

from decimal import Decimal
import django.core.validators
import django.db.models.deletion
import django.db.models.functions.comparison
import django.db.models.functions.math
import uuid
from django.conf import settings
from django.db import migrations, models


FORWARD = """
CREATE FUNCTION public.mco_session_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Checkout sessions cannot be deleted' USING ERRCODE = '23514';
    END IF;
    IF OLD.status IN ('CONVERTED', 'EXPIRED', 'CANCELLED') THEN
        RAISE EXCEPTION 'Terminal checkout session is immutable' USING ERRCODE = '23514';
    END IF;
    IF OLD.status = 'RESERVED' THEN
        IF (to_jsonb(NEW) - 'status' - 'updated_at')
           IS DISTINCT FROM
           (to_jsonb(OLD) - 'status' - 'updated_at') THEN
            RAISE EXCEPTION 'Reserved checkout snapshots are immutable' USING ERRCODE = '23514';
        END IF;
        IF NEW.status NOT IN ('RESERVED', 'CONVERTED', 'EXPIRED', 'CANCELLED') THEN
            RAISE EXCEPTION 'Invalid reserved checkout transition' USING ERRCODE = '23514';
        END IF;
    ELSIF OLD.status = 'OPEN' THEN
        IF NEW.status NOT IN ('OPEN', 'RESERVED', 'CANCELLED', 'EXPIRED') THEN
            RAISE EXCEPTION 'Invalid open checkout transition' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER mco_session_guard BEFORE UPDATE OR DELETE ON public.checkout_marketplacecheckoutsession
  FOR EACH ROW EXECUTE FUNCTION public.mco_session_guard();
REVOKE ALL ON FUNCTION public.mco_session_guard() FROM PUBLIC;

CREATE FUNCTION public.mco_group_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    sess_status text;
    wh_vendor uuid;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Checkout fulfillment groups cannot be deleted' USING ERRCODE = '23514';
    END IF;
    SELECT status INTO sess_status FROM public.checkout_marketplacecheckoutsession
     WHERE id = COALESCE(NEW.session_id, OLD.session_id);
    IF sess_status IS DISTINCT FROM 'OPEN' THEN
        RAISE EXCEPTION 'Checkout fulfillment group is frozen' USING ERRCODE = '23514';
    END IF;
    SELECT vendor_id INTO wh_vendor FROM public.warehouses_warehouse WHERE id = NEW.warehouse_id;
    IF wh_vendor IS DISTINCT FROM NEW.vendor_id THEN
        RAISE EXCEPTION 'Fulfillment group warehouse must belong to vendor' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER mco_group_guard BEFORE INSERT OR UPDATE OR DELETE ON public.checkout_marketplacecheckoutfulfillmentgroup
  FOR EACH ROW EXECUTE FUNCTION public.mco_group_guard();
REVOKE ALL ON FUNCTION public.mco_group_guard() FROM PUBLIC;

CREATE FUNCTION public.mco_item_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    sess_status text;
    g_session uuid;
    g_vendor uuid;
    g_warehouse uuid;
    o_vendor uuid;
    o_product uuid;
    o_variant uuid;
    r_qty integer;
    r_offer uuid;
    r_warehouse uuid;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Checkout items cannot be deleted' USING ERRCODE = '23514';
    END IF;
    SELECT status INTO sess_status FROM public.checkout_marketplacecheckoutsession
     WHERE id = COALESCE(NEW.session_id, OLD.session_id);
    IF sess_status IS DISTINCT FROM 'OPEN' THEN
        RAISE EXCEPTION 'Checkout item snapshot is frozen' USING ERRCODE = '23514';
    END IF;
    SELECT session_id, vendor_id, warehouse_id INTO g_session, g_vendor, g_warehouse
      FROM public.checkout_marketplacecheckoutfulfillmentgroup WHERE id = NEW.group_id;
    IF g_session IS DISTINCT FROM NEW.session_id THEN
        RAISE EXCEPTION 'Checkout item group must belong to same session' USING ERRCODE = '23514';
    END IF;
    SELECT vendor_id, product_id, variant_id INTO o_vendor, o_product, o_variant
      FROM public.catalog_vendoroffer WHERE id = NEW.offer_id;
    IF o_vendor IS DISTINCT FROM g_vendor
       OR o_product IS DISTINCT FROM NEW.product_id
       OR o_variant IS DISTINCT FROM NEW.variant_id THEN
        RAISE EXCEPTION 'Checkout item must match VendorOffer and group vendor' USING ERRCODE = '23514';
    END IF;
    IF NEW.stock_reservation_id IS NOT NULL THEN
        SELECT r.quantity, i.offer_id, i.warehouse_id
          INTO r_qty, r_offer, r_warehouse
          FROM public.inventory_stockreservation r
          JOIN public.inventory_inventory i ON i.id = r.inventory_id
         WHERE r.id = NEW.stock_reservation_id;
        IF r_qty IS DISTINCT FROM NEW.quantity
           OR r_offer IS DISTINCT FROM NEW.offer_id
           OR r_warehouse IS DISTINCT FROM g_warehouse THEN
            RAISE EXCEPTION 'Checkout item reservation mismatch' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER mco_item_guard BEFORE INSERT OR UPDATE OR DELETE ON public.checkout_marketplacecheckoutitem
  FOR EACH ROW EXECUTE FUNCTION public.mco_item_guard();
REVOKE ALL ON FUNCTION public.mco_item_guard() FROM PUBLIC;
"""


REVERSE = """
DROP TRIGGER mco_item_guard ON public.checkout_marketplacecheckoutitem;
DROP FUNCTION public.mco_item_guard();
DROP TRIGGER mco_group_guard ON public.checkout_marketplacecheckoutfulfillmentgroup;
DROP FUNCTION public.mco_group_guard();
DROP TRIGGER mco_session_guard ON public.checkout_marketplacecheckoutsession;
DROP FUNCTION public.mco_session_guard();
"""


def install_guards(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(FORWARD, params=None)


def remove_guards(apps, schema_editor):
    db = schema_editor.connection
    if db.vendor == "postgresql":
        schema_editor.execute(
            "LOCK TABLE checkout_marketplacecheckoutsession, checkout_marketplacecheckoutfulfillmentgroup, checkout_marketplacecheckoutitem IN ACCESS EXCLUSIVE MODE"
        )
    if (
        apps.get_model("checkout", "MarketplaceCheckoutSession").objects.using(db.alias).exists()
        or apps.get_model("checkout", "MarketplaceCheckoutItem").objects.using(db.alias).exists()
    ):
        raise RuntimeError(
            "Cannot reverse checkout 0001 while marketplace checkout sessions or reservation-linked items exist."
        )
    if db.vendor == "postgresql":
        schema_editor.execute(REVERSE, params=None)


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("cart", "0003_marketplace_cart_wishlist"),
        ("catalog", "0007_vendor_offers"),
        ("inventory", "0003_vendor_offer_inventory"),
        ("shipping", "0001_initial"),
        ("vendors", "0004_document_review_trigger"),
        ("warehouses", "0003_manager_review_corrections"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="MarketplaceCheckoutSession",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("idempotency_key", models.CharField(max_length=128)),
                ("request_fingerprint", models.CharField(max_length=64, validators=[django.core.validators.RegexValidator("\\A[0-9a-fA-F]{64}\\Z", "Expected a SHA-256 hex digest.")])),
                ("cart_fingerprint", models.CharField(max_length=64, validators=[django.core.validators.RegexValidator("\\A[0-9a-fA-F]{64}\\Z", "Expected a SHA-256 hex digest.")])),
                ("status", models.CharField(choices=[("OPEN", "Open"), ("RESERVED", "Reserved"), ("CONVERTED", "Converted"), ("EXPIRED", "Expired"), ("CANCELLED", "Cancelled")], default="OPEN", max_length=16)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("currency", models.CharField(max_length=3)),
                ("payment_method", models.CharField(choices=[("COD", "Cash on Delivery"), ("ONLINE", "Online Payment")], max_length=16)),
                ("shipping_address_snapshot", models.JSONField(default=dict)),
                ("billing_address_snapshot", models.JSONField(default=dict)),
                ("mrp_total", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("subtotal", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("tax_total", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("discount_total", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("coupon_discount_total", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("shipping_charge", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("shipping_discount", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("shipping_tax", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("cod_fee", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("cod_tax", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("grand_total", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("cart", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="marketplace_checkouts", to="cart.cart")),
                ("customer", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="marketplace_checkouts", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-created_at", "-id"],
            },
        ),
        migrations.CreateModel(
            name="MarketplaceCheckoutFulfillmentGroup",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("shipping_method_code", models.CharField(max_length=64)),
                ("shipping_method_name", models.CharField(max_length=120)),
                ("carrier_name", models.CharField(blank=True, default="", max_length=100)),
                ("estimated_min_days", models.PositiveIntegerField()),
                ("estimated_max_days", models.PositiveIntegerField()),
                ("mrp_total", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("subtotal", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("tax_total", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("discount_total", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("shipping_charge", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("shipping_discount", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("shipping_tax", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("cod_fee", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("cod_tax", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("grand_total", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("session", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="fulfillment_groups", to="checkout.marketplacecheckoutsession")),
                ("shipping_method", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="shipping.shippingmethod")),
                ("vendor", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="checkout_groups", to="vendors.vendor")),
                ("warehouse", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="checkout_groups", to="warehouses.warehouse")),
            ],
        ),
        migrations.CreateModel(
            name="MarketplaceCheckoutItem",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("seller_sku", models.CharField(max_length=100)),
                ("product_name", models.CharField(max_length=255)),
                ("product_sku", models.CharField(max_length=100)),
                ("variant_sku", models.CharField(blank=True, default="", max_length=100)),
                ("variant_attributes", models.JSONField(blank=True, default=dict)),
                ("quantity", models.PositiveIntegerField(validators=[django.core.validators.MinValueValidator(1)])),
                ("unit_mrp", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("unit_selling_price", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("unit_base_price", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("unit_tax_amount", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("tax_percentage", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=5)),
                ("tax_rate_code", models.CharField(blank=True, default="", max_length=60)),
                ("hsn_sac_code", models.CharField(blank=True, default="", max_length=20)),
                ("is_tax_inclusive", models.BooleanField(default=False)),
                ("line_subtotal", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("line_tax", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("line_discount", models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("line_total", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.00"))])),
                ("group", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="items", to="checkout.marketplacecheckoutfulfillmentgroup")),
                ("offer", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="checkout_items", to="catalog.vendoroffer")),
                ("product", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="catalog.product")),
                ("session", models.ForeignKey(db_index=False, on_delete=django.db.models.deletion.PROTECT, related_name="items", to="checkout.marketplacecheckoutsession")),
                ("stock_reservation", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="marketplace_checkout_item", to="inventory.stockreservation")),
                ("variant", models.ForeignKey(blank=True, db_index=False, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="catalog.productvariant")),
            ],
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutsession",
            constraint=models.UniqueConstraint(fields=("customer", "idempotency_key"), name="mco_customer_idem_uniq"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutsession",
            constraint=models.UniqueConstraint(condition=models.Q(("status", "RESERVED")), fields=("cart",), name="mco_one_reserved_per_cart"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutsession",
            constraint=models.CheckConstraint(condition=models.Q(("status__in", ["OPEN", "RESERVED", "CONVERTED", "EXPIRED", "CANCELLED"]), ("payment_method__in", ["COD", "ONLINE"])), name="mco_valid_states"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutsession",
            constraint=models.CheckConstraint(condition=models.Q(("currency__regex", "^[A-Z]{3}$")), name="mco_currency_format"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutsession",
            constraint=models.CheckConstraint(condition=models.Q(("idempotency_key", ""), _negated=True), name="mco_idem_nonblank"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutsession",
            constraint=models.CheckConstraint(condition=models.Q(("status", "RESERVED"), _negated=True) | models.Q(("expires_at__isnull", False)), name="mco_reserved_expiry"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutsession",
            constraint=models.CheckConstraint(condition=models.Q(("cod_fee__gte", 0), ("cod_tax__gte", 0), ("coupon_discount_total__gte", 0), ("discount_total__gte", 0), ("grand_total__gte", 0), ("mrp_total__gte", 0), ("shipping_charge__gte", 0), ("shipping_discount__gte", 0), ("shipping_tax__gte", 0), ("subtotal__gte", 0), ("tax_total__gte", 0)), name="mco_nonneg_amounts"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutsession",
            constraint=models.CheckConstraint(condition=models.Q(("grand_total", django.db.models.functions.math.Round(models.F("subtotal") + models.F("tax_total") + models.F("shipping_charge") + models.F("shipping_tax") + models.F("cod_fee") + models.F("cod_tax") - models.F("coupon_discount_total"), 2))), name="mco_grand_total_balanced"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutsession",
            constraint=models.CheckConstraint(condition=models.Q(("discount_total", django.db.models.functions.comparison.Greatest(django.db.models.functions.math.Round(models.F("mrp_total") - models.F("subtotal") - models.F("tax_total"), 2), Decimal("0.00")))), name="mco_discount_balanced"),
        ),
        migrations.AddIndex(
            model_name="marketplacecheckoutsession",
            index=models.Index(fields=["customer", "-created_at"], name="mco_customer_created_idx"),
        ),
        migrations.AddIndex(
            model_name="marketplacecheckoutsession",
            index=models.Index(fields=["status", "expires_at"], name="mco_status_expiry_idx"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutfulfillmentgroup",
            constraint=models.UniqueConstraint(fields=("session", "vendor", "warehouse"), name="mco_group_uniq"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutfulfillmentgroup",
            constraint=models.CheckConstraint(condition=models.Q(("estimated_max_days__gte", models.F("estimated_min_days"))), name="mco_group_days"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutfulfillmentgroup",
            constraint=models.CheckConstraint(condition=models.Q(("cod_fee__gte", 0), ("cod_tax__gte", 0), ("discount_total__gte", 0), ("grand_total__gte", 0), ("mrp_total__gte", 0), ("shipping_charge__gte", 0), ("shipping_discount__gte", 0), ("shipping_tax__gte", 0), ("subtotal__gte", 0), ("tax_total__gte", 0)), name="mco_group_nonneg"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutfulfillmentgroup",
            constraint=models.CheckConstraint(condition=models.Q(("grand_total", django.db.models.functions.math.Round(models.F("subtotal") + models.F("tax_total") + models.F("shipping_charge") + models.F("shipping_tax") + models.F("cod_fee") + models.F("cod_tax"), 2))), name="mco_group_balanced"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutfulfillmentgroup",
            constraint=models.CheckConstraint(condition=models.Q(("discount_total", django.db.models.functions.comparison.Greatest(django.db.models.functions.math.Round(models.F("mrp_total") - models.F("subtotal") - models.F("tax_total"), 2), Decimal("0.00")))), name="mco_group_discount_balanced"),
        ),
        migrations.AddIndex(
            model_name="marketplacecheckoutfulfillmentgroup",
            index=models.Index(fields=["session", "vendor"], name="mco_group_session_vendor_idx"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutitem",
            constraint=models.UniqueConstraint(fields=("session", "offer"), name="mco_item_uniq_offer"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutitem",
            constraint=models.CheckConstraint(condition=models.Q(("quantity__gte", 1)), name="mco_item_qty_pos"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutitem",
            constraint=models.CheckConstraint(condition=models.Q(("tax_percentage__range", (0, 100))), name="mco_item_tax_range"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutitem",
            constraint=models.CheckConstraint(condition=models.Q(("line_discount__gte", 0), ("line_subtotal__gte", 0), ("line_tax__gte", 0), ("line_total__gte", 0), ("unit_base_price__gte", 0), ("unit_mrp__gte", 0), ("unit_selling_price__gte", 0), ("unit_tax_amount__gte", 0)), name="mco_item_nonneg"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutitem",
            constraint=models.CheckConstraint(condition=models.Q(("line_total", django.db.models.functions.math.Round(models.F("line_subtotal") + models.F("line_tax"), 2))), name="mco_item_balanced"),
        ),
        migrations.AddConstraint(
            model_name="marketplacecheckoutitem",
            constraint=models.CheckConstraint(condition=models.Q(("line_discount", django.db.models.functions.comparison.Greatest(django.db.models.functions.math.Round(models.F("unit_mrp") * models.F("quantity") - models.F("line_total"), 2), Decimal("0.00")))), name="mco_item_discount_balanced"),
        ),
        migrations.AddIndex(
            model_name="marketplacecheckoutitem",
            index=models.Index(fields=["session", "group"], name="mco_item_session_group_idx"),
        ),
        migrations.RunPython(install_guards, remove_guards),
    ]
