from django.db import migrations

TABLES = ("courierpickupreference", "couriershipmentlink", "couriertrackingnotice")

FORWARD = """
CREATE FUNCTION public.ship_courier_immutable() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    RAISE EXCEPTION 'Courier evidence is immutable' USING ERRCODE='23514';
END $$;
CREATE FUNCTION public.ship_link_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM public.shipping_shipment s
        JOIN public.shipping_courierpickupreference p ON p.warehouse_id=s.warehouse_id
        WHERE s.id=NEW.shipment_id AND p.id=NEW.pickup_id
          AND s.carrier_code='shiprocket' AND s.awb_number=NEW.awb
        FOR UPDATE OF s
    ) THEN
        RAISE EXCEPTION 'Courier binding does not match original warehouse and AWB' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE FUNCTION public.ship_bound_tracking_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF (NEW.carrier_code, NEW.awb_number) IS DISTINCT FROM (OLD.carrier_code, OLD.awb_number)
       AND EXISTS (SELECT FROM public.shipping_couriershipmentlink WHERE shipment_id=OLD.id) THEN
        RAISE EXCEPTION 'Bound carrier identity cannot change' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER ship_link_identity BEFORE INSERT ON public.shipping_couriershipmentlink
    FOR EACH ROW EXECUTE FUNCTION public.ship_link_guard();
CREATE TRIGGER ship_bound_tracking BEFORE UPDATE ON public.shipping_shipment
    FOR EACH ROW EXECUTE FUNCTION public.ship_bound_tracking_guard();
REVOKE ALL ON FUNCTION public.ship_courier_immutable(), public.ship_link_guard(),
    public.ship_bound_tracking_guard() FROM PUBLIC;
"""


def install(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(FORWARD, params=None)
        for name in TABLES:
            schema_editor.execute(f"""
                CREATE TRIGGER ship_courier_no_change BEFORE UPDATE OR DELETE ON public.shipping_{name}
                    FOR EACH ROW EXECUTE FUNCTION public.ship_courier_immutable();
                CREATE TRIGGER ship_courier_no_truncate BEFORE TRUNCATE ON public.shipping_{name}
                    FOR EACH STATEMENT EXECUTE FUNCTION public.ship_courier_immutable();
            """, params=None)


def uninstall(apps, schema_editor):
    db = schema_editor.connection
    if db.vendor == "postgresql":
        tables = ", ".join(f"public.shipping_{name}" for name in TABLES)
        schema_editor.execute(f"LOCK TABLE {tables} IN ACCESS EXCLUSIVE MODE")
    for name in TABLES:
        if apps.get_model("shipping", name).objects.using(db.alias).exists():
            raise RuntimeError("Cannot reverse courier guards while tracking evidence exists.")
    if db.vendor == "postgresql":
        for name in TABLES:
            schema_editor.execute(f"""
                DROP TRIGGER ship_courier_no_change ON public.shipping_{name};
                DROP TRIGGER ship_courier_no_truncate ON public.shipping_{name};
            """, params=None)
        schema_editor.execute("""
            DROP TRIGGER ship_bound_tracking ON public.shipping_shipment;
            DROP TRIGGER ship_link_identity ON public.shipping_couriershipmentlink;
            DROP FUNCTION public.ship_bound_tracking_guard(), public.ship_link_guard(), public.ship_courier_immutable();
        """, params=None)


class Migration(migrations.Migration):
    dependencies = [("shipping", "0003_courier_tracking")]
    operations = [migrations.RunPython(install, uninstall)]
