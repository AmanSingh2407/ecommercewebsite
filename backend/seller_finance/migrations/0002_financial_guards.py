"""PostgreSQL enforcement for sealed journals and immutable finance evidence."""
from django.db import migrations

TABLES = (
    "commissionrule", "commissionruleversion", "commissionsnapshot",
    "ledgeraccount", "financialtransaction", "ledgerentry",
)

FORWARD = """
CREATE FUNCTION public.fin_immutable() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    RAISE EXCEPTION 'Financial evidence is immutable' USING ERRCODE = '23514';
END $$;

CREATE FUNCTION public.fin_snapshot_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF jsonb_typeof(NEW.inputs) IS DISTINCT FROM 'object' OR NOT EXISTS (
        SELECT FROM public.orders_orderitem i
        JOIN public.orders_vendorsuborder s ON s.id = i.suborder_id
        JOIN public.orders_order o ON o.id = i.order_id
        WHERE i.id = NEW.order_item_id AND s.id = NEW.suborder_id
          AND s.order_id = o.id AND o.order_scope = 'MARKETPLACE'
          AND s.vendor_id = NEW.vendor_id AND s.currency = NEW.currency
          AND o.currency = NEW.currency AND o.placed_at = NEW.placed_at
    ) THEN
        RAISE EXCEPTION 'Invalid commission snapshot lineage' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION public.fin_header_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF OLD.sealed OR NOT NEW.sealed OR
           (to_jsonb(OLD) - 'sealed') IS DISTINCT FROM (to_jsonb(NEW) - 'sealed') THEN
            RAISE EXCEPTION 'Invalid financial transaction update' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.sealed OR (NEW.suborder_id IS NOT NULL AND NOT EXISTS (
        SELECT FROM public.orders_vendorsuborder s
        JOIN public.orders_order o ON o.id = s.order_id
        WHERE s.id = NEW.suborder_id AND o.order_scope = 'MARKETPLACE'
          AND s.vendor_id = NEW.vendor_id AND s.currency = NEW.currency AND o.currency = NEW.currency
    )) THEN
        RAISE EXCEPTION 'Invalid financial transaction header' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION public.fin_line_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    h public.seller_finance_financialtransaction%ROWTYPE;
    a public.seller_finance_ledgeraccount%ROWTYPE;
BEGIN
    SELECT * INTO h FROM public.seller_finance_financialtransaction
        WHERE id = NEW.transaction_id FOR UPDATE;
    IF NOT FOUND OR h.sealed THEN
        RAISE EXCEPTION 'Financial transaction is sealed or unavailable' USING ERRCODE = '23514';
    END IF;
    SELECT * INTO a FROM public.seller_finance_ledgeraccount WHERE id = NEW.account_id;
    IF NOT FOUND OR (a.currency, a.entity_code) IS DISTINCT FROM (h.currency, h.entity_code)
       OR (a.vendor_id IS NOT NULL AND a.vendor_id <> h.vendor_id) THEN
        RAISE EXCEPTION 'Ledger account is outside the transaction scope' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION public.fin_check_posting() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    h public.seller_finance_financialtransaction%ROWTYPE;
    counts record;
BEGIN
    -- Read the final row rather than the deferred INSERT event's original image.
    SELECT * INTO STRICT h FROM public.seller_finance_financialtransaction WHERE id = NEW.id;
    SELECT count(DISTINCT e.account_id) AS accounts,
           count(*) FILTER (WHERE a.vendor_id = h.vendor_id) AS seller_entries,
           sum(CASE WHEN e.side = 'DEBIT' THEN e.amount_minor::numeric
                    ELSE -e.amount_minor::numeric END) AS net
    INTO counts
    FROM public.seller_finance_ledgerentry e
    JOIN public.seller_finance_ledgeraccount a ON a.id = e.account_id
    WHERE e.transaction_id = h.id;
    IF NOT h.sealed OR counts.accounts < 2 OR counts.seller_entries = 0 OR counts.net IS DISTINCT FROM 0 THEN
        RAISE EXCEPTION 'Financial transaction must be sealed, seller-attributed and balanced'
            USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END $$;

CREATE TRIGGER fin_snapshot_lineage BEFORE INSERT ON public.seller_finance_commissionsnapshot
    FOR EACH ROW EXECUTE FUNCTION public.fin_snapshot_guard();
CREATE TRIGGER fin_header_lineage BEFORE INSERT OR UPDATE ON public.seller_finance_financialtransaction
    FOR EACH ROW EXECUTE FUNCTION public.fin_header_guard();
CREATE TRIGGER fin_entry_lineage BEFORE INSERT ON public.seller_finance_ledgerentry
    FOR EACH ROW EXECUTE FUNCTION public.fin_line_guard();
CREATE CONSTRAINT TRIGGER fin_posting_balanced AFTER INSERT ON public.seller_finance_financialtransaction
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.fin_check_posting();

REVOKE ALL ON FUNCTION public.fin_immutable(), public.fin_snapshot_guard(),
    public.fin_header_guard(), public.fin_line_guard(), public.fin_check_posting() FROM PUBLIC;
"""

REVERSE = """
DROP TRIGGER fin_posting_balanced ON public.seller_finance_financialtransaction;
DROP TRIGGER fin_entry_lineage ON public.seller_finance_ledgerentry;
DROP TRIGGER fin_header_lineage ON public.seller_finance_financialtransaction;
DROP TRIGGER fin_snapshot_lineage ON public.seller_finance_commissionsnapshot;
DROP FUNCTION public.fin_check_posting(), public.fin_line_guard(), public.fin_header_guard(),
    public.fin_snapshot_guard(), public.fin_immutable();
"""


def install(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(FORWARD, params=None)
    for suffix in TABLES:
        table = f"public.seller_finance_{suffix}"
        events = "DELETE" if suffix == "financialtransaction" else "UPDATE OR DELETE"
        schema_editor.execute(f"""
            CREATE TRIGGER fin_no_change BEFORE {events} ON {table}
                FOR EACH ROW EXECUTE FUNCTION public.fin_immutable();
            CREATE TRIGGER fin_no_truncate BEFORE TRUNCATE ON {table}
                FOR EACH STATEMENT EXECUTE FUNCTION public.fin_immutable();
        """, params=None)


def uninstall(apps, schema_editor):
    db = schema_editor.connection
    tables = [f"public.seller_finance_{suffix}" for suffix in TABLES]
    if db.vendor == "postgresql":
        schema_editor.execute(f"LOCK TABLE {', '.join(tables)} IN ACCESS EXCLUSIVE MODE")
    for model in apps.get_app_config("seller_finance").get_models():
        if model.objects.using(db.alias).exists():
            raise RuntimeError("Seller finance migrations cannot be reversed while evidence exists.")
    if db.vendor == "postgresql":
        for table in tables:
            schema_editor.execute(f"DROP TRIGGER fin_no_change ON {table}; DROP TRIGGER fin_no_truncate ON {table};",
                                  params=None)
        schema_editor.execute(REVERSE, params=None)


class Migration(migrations.Migration):
    dependencies = [("seller_finance", "0001_initial")]
    operations = [migrations.RunPython(install, uninstall)]
