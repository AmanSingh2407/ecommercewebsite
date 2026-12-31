"""Enforce commit-time Order completeness for CONVERTED checkout sessions (MV-1F.11C)."""

from django.db import migrations


FORWARD = """
CREATE FUNCTION public.mco_session_converted_order_chk() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    ord_id uuid;
    ord_customer bigint;
    ord_currency text;
    fg_count integer;
    sub_count integer;
    ci_count integer;
    oi_count integer;
BEGIN
    IF NEW.status IS DISTINCT FROM 'CONVERTED' THEN
        RETURN NULL;
    END IF;
    SELECT id, customer_id, currency
      INTO ord_id, ord_customer, ord_currency
      FROM public.orders_order
     WHERE checkout_session_id = NEW.id
       AND order_scope = 'MARKETPLACE';
    IF ord_id IS NULL THEN
        RAISE EXCEPTION 'Converted checkout session requires a matching marketplace Order' USING ERRCODE = '23514';
    END IF;
    IF ord_customer IS DISTINCT FROM NEW.customer_id OR ord_currency IS DISTINCT FROM NEW.currency THEN
        RAISE EXCEPTION 'Converted checkout session does not match marketplace Order identity' USING ERRCODE = '23514';
    END IF;
    SELECT COUNT(*) INTO fg_count
      FROM public.checkout_marketplacecheckoutfulfillmentgroup
     WHERE session_id = NEW.id;
    SELECT COUNT(*) INTO sub_count
      FROM public.orders_vendorsuborder
     WHERE order_id = ord_id;
    IF fg_count = 0 OR sub_count IS DISTINCT FROM fg_count THEN
        RAISE EXCEPTION 'Converted checkout session fulfillment groups must match VendorSubOrders' USING ERRCODE = '23514';
    END IF;
    SELECT COUNT(*) INTO ci_count
      FROM public.checkout_marketplacecheckoutitem
     WHERE session_id = NEW.id;
    SELECT COUNT(*) INTO oi_count
      FROM public.orders_orderitem
     WHERE order_id = ord_id AND suborder_id IS NOT NULL;
    IF ci_count = 0 OR oi_count IS DISTINCT FROM ci_count THEN
        RAISE EXCEPTION 'Converted checkout session items must match marketplace OrderItems' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER mco_session_converted_order_chk
    AFTER UPDATE OF status ON public.checkout_marketplacecheckoutsession
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW
    WHEN (NEW.status = 'CONVERTED')
    EXECUTE FUNCTION public.mco_session_converted_order_chk();

REVOKE ALL ON FUNCTION public.mco_session_converted_order_chk() FROM PUBLIC;
"""

REVERSE = """
DROP TRIGGER mco_session_converted_order_chk ON public.checkout_marketplacecheckoutsession;
DROP FUNCTION public.mco_session_converted_order_chk();
"""


def install_trigger(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(FORWARD, params=None)


def remove_trigger(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(REVERSE, params=None)


class Migration(migrations.Migration):

    dependencies = [
        ("orders", "0002_marketplace_orders"),
        ("checkout", "0001_marketplace_checkout"),
    ]

    operations = [
        migrations.RunPython(install_trigger, remove_trigger),
    ]
