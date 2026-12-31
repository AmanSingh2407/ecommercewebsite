"""Guard FIN-2 evidence without enabling settlement release or payout dispatch."""
from django.db import migrations

TABLES = (
    "ledgerbalanceclassification", "sellersettlement", "settlementitem", "settlementstatushistory",
    "payoutrequest", "payoutattempt", "payoutreconciliation",
)

FORWARD = """
CREATE FUNCTION public.fin2_classification_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM public.seller_finance_ledgeraccount
        WHERE id=NEW.account_id AND vendor_id IS NOT NULL AND normal_side='CREDIT'
    ) THEN
        RAISE EXCEPTION 'Balance classification requires a credit-normal seller account' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION public.fin2_settlement_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        IF NEW.status <> 'DRAFT' THEN
            RAISE EXCEPTION 'Settlement starts in draft' USING ERRCODE='23514';
        END IF;
    ELSIF (to_jsonb(OLD) - ARRAY['status','changed_by_id','change_reason'])
            IS DISTINCT FROM (to_jsonb(NEW) - ARRAY['status','changed_by_id','change_reason'])
          OR NOT ((OLD.status='DRAFT' AND NEW.status IN ('IN_REVIEW','CANCELLED'))
              OR (OLD.status='IN_REVIEW' AND NEW.status='CANCELLED'))
          OR (NEW.status='IN_REVIEW' AND NOT EXISTS (
              SELECT FROM public.seller_finance_settlementitem WHERE settlement_id=NEW.id
          )) THEN
        RAISE EXCEPTION 'Settlement transition is unavailable' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION public.fin2_settlement_history() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    INSERT INTO public.seller_finance_settlementstatushistory
        (id, settlement_id, status, changed_by_id, reason, recorded_at)
    VALUES (gen_random_uuid(), NEW.id, NEW.status, NEW.changed_by_id, NEW.change_reason, clock_timestamp());
    RETURN NULL;
END $$;

CREATE FUNCTION public.fin2_history_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF pg_trigger_depth() < 2 THEN
        RAISE EXCEPTION 'Settlement history is written by the state transition' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION public.fin2_allocation_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    b public.seller_finance_sellersettlement%ROWTYPE;
BEGIN
    SELECT * INTO b FROM public.seller_finance_sellersettlement
        WHERE id=NEW.settlement_id FOR UPDATE;
    IF NOT FOUND OR b.status <> 'DRAFT' OR current_setting('transaction_isolation') <> 'read committed'
       OR NOT EXISTS (
           SELECT FROM public.seller_finance_ledgerentry e
           JOIN public.seller_finance_ledgeraccount a ON a.id=e.account_id
           JOIN public.seller_finance_financialtransaction t ON t.id=e.transaction_id
           WHERE e.id=NEW.entry_id AND t.sealed AND t.suborder_id=NEW.suborder_id
             AND t.vendor_id=b.vendor_id AND a.vendor_id=b.vendor_id
             AND t.currency=b.currency AND a.currency=b.currency
             AND t.entity_code=b.entity_code AND a.entity_code=b.entity_code
             AND t.recorded_at>=b.period_start AND t.recorded_at<b.cutoff
       ) THEN
        RAISE EXCEPTION 'Invalid settlement entry lineage' USING ERRCODE='23514';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.entry_id::text, 86761));
    IF EXISTS (
        SELECT FROM public.seller_finance_settlementitem i
        JOIN public.seller_finance_sellersettlement s ON s.id=i.settlement_id
        WHERE i.entry_id=NEW.entry_id AND s.status <> 'CANCELLED'
    ) THEN
        RAISE EXCEPTION 'Ledger entry is already claimed by a settlement' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION public.fin2_payout_bank_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM public.vendors_vendorbankaccount b
        JOIN public.vendors_vendorkyc k ON k.id=b.kyc_id
        WHERE b.id=NEW.bank_account_id AND k.vendor_id=NEW.vendor_id
    ) THEN
        RAISE EXCEPTION 'Payout bank reference is outside seller scope' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER fin2_classification BEFORE INSERT ON public.seller_finance_ledgerbalanceclassification
    FOR EACH ROW EXECUTE FUNCTION public.fin2_classification_guard();
CREATE TRIGGER fin2_settlement_state BEFORE INSERT OR UPDATE ON public.seller_finance_sellersettlement
    FOR EACH ROW EXECUTE FUNCTION public.fin2_settlement_guard();
CREATE TRIGGER fin2_settlement_history AFTER INSERT OR UPDATE ON public.seller_finance_sellersettlement
    FOR EACH ROW EXECUTE FUNCTION public.fin2_settlement_history();
CREATE TRIGGER fin2_history_insert BEFORE INSERT ON public.seller_finance_settlementstatushistory
    FOR EACH ROW EXECUTE FUNCTION public.fin2_history_guard();
CREATE TRIGGER fin2_settlement_claim BEFORE INSERT ON public.seller_finance_settlementitem
    FOR EACH ROW EXECUTE FUNCTION public.fin2_allocation_guard();
CREATE TRIGGER fin2_payout_bank BEFORE INSERT ON public.seller_finance_payoutrequest
    FOR EACH ROW EXECUTE FUNCTION public.fin2_payout_bank_guard();

REVOKE ALL ON FUNCTION public.fin2_classification_guard(), public.fin2_settlement_guard(),
    public.fin2_settlement_history(), public.fin2_history_guard(), public.fin2_allocation_guard(),
    public.fin2_payout_bank_guard() FROM PUBLIC;
"""

REVERSE = """
DROP TRIGGER fin2_payout_bank ON public.seller_finance_payoutrequest;
DROP TRIGGER fin2_settlement_claim ON public.seller_finance_settlementitem;
DROP TRIGGER fin2_history_insert ON public.seller_finance_settlementstatushistory;
DROP TRIGGER fin2_settlement_history ON public.seller_finance_sellersettlement;
DROP TRIGGER fin2_settlement_state ON public.seller_finance_sellersettlement;
DROP TRIGGER fin2_classification ON public.seller_finance_ledgerbalanceclassification;
DROP FUNCTION public.fin2_classification_guard(), public.fin2_settlement_guard(),
    public.fin2_settlement_history(), public.fin2_history_guard(), public.fin2_allocation_guard(),
    public.fin2_payout_bank_guard();
"""


def install(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(FORWARD, params=None)
    for suffix in TABLES:
        table = f"public.seller_finance_{suffix}"
        events = "DELETE" if suffix == "sellersettlement" else "UPDATE OR DELETE"
        schema_editor.execute(f"""
            CREATE TRIGGER fin2_no_change BEFORE {events} ON {table}
                FOR EACH ROW EXECUTE FUNCTION public.fin_immutable();
            CREATE TRIGGER fin2_no_truncate BEFORE TRUNCATE ON {table}
                FOR EACH STATEMENT EXECUTE FUNCTION public.fin_immutable();
        """, params=None)


def uninstall(apps, schema_editor):
    db = schema_editor.connection
    tables = [f"public.seller_finance_{suffix}" for suffix in TABLES]
    if db.vendor == "postgresql":
        schema_editor.execute(f"LOCK TABLE {', '.join(tables)} IN ACCESS EXCLUSIVE MODE")
    for model in apps.get_app_config("seller_finance").get_models():
        if model._meta.model_name in TABLES and model.objects.using(db.alias).exists():
            raise RuntimeError("FIN-2 migrations cannot be reversed while financial evidence exists.")
    if db.vendor == "postgresql":
        for table in tables:
            schema_editor.execute(
                f"DROP TRIGGER fin2_no_change ON {table}; DROP TRIGGER fin2_no_truncate ON {table};", params=None)
        schema_editor.execute(REVERSE, params=None)


class Migration(migrations.Migration):
    dependencies = [("seller_finance", "0003_balance_settlement_payout")]
    operations = [migrations.RunPython(install, uninstall)]
