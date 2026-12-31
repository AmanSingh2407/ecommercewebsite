"""Add mandatory reason persistence for administrative offer suspension/lift events."""

import django.db.models.functions.text
from django.db import migrations, models


FORWARD = """
CREATE OR REPLACE FUNCTION public.catalog_guard_offer_event() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    target public.catalog_vendoroffer%ROWTYPE;
    latest public.catalog_vendorofferreview%ROWTYPE;
    disabled boolean;
    suspended boolean;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Offer events are permanent' USING ERRCODE = '23514';
    END IF;
    SELECT * INTO STRICT target FROM public.catalog_vendoroffer WHERE id=NEW.offer_id FOR UPDATE;
    SELECT * INTO latest FROM public.catalog_vendorofferreview
      WHERE offer_id=target.id ORDER BY revision DESC LIMIT 1 FOR UPDATE;
    SELECT COALESCE(MAX(sequence), 0)+1 INTO NEW.sequence
      FROM public.catalog_vendorofferevent WHERE offer_id=target.id;
    NEW.created_at := clock_timestamp();
    NEW.updated_at := NEW.created_at;
    SELECT action='DEACTIVATE' INTO disabled FROM public.catalog_vendorofferevent
      WHERE offer_id=target.id AND action IN ('DEACTIVATE','REACTIVATE') ORDER BY sequence DESC LIMIT 1;
    SELECT action='SUSPEND' INTO suspended FROM public.catalog_vendorofferevent
      WHERE offer_id=target.id AND action IN ('SUSPEND','LIFT') ORDER BY sequence DESC LIMIT 1;

    IF NOT EXISTS (SELECT 1 FROM public.accounts_user WHERE id=NEW.actor_id AND is_active AND status='active') THEN
        RAISE EXCEPTION 'Inactive actor' USING ERRCODE = '23514';
    END IF;
    IF NEW.action IN ('SUSPEND','LIFT') THEN
        IF NEW.reason IS NULL OR btrim(NEW.reason) = '' OR NEW.reason <> btrim(NEW.reason) THEN
            RAISE EXCEPTION 'Reason required for administrative event' USING ERRCODE = '23514';
        END IF;
        IF EXISTS (SELECT 1 FROM public.vendors_vendormembership
                   WHERE vendor_id=target.vendor_id AND user_id=NEW.actor_id)
           OR (NEW.action='LIFT') IS DISTINCT FROM COALESCE(suspended,false) THEN
            RAISE EXCEPTION 'Invalid suspension change' USING ERRCODE = '23514';
        END IF;
    ELSE
        IF NEW.reason IS NOT NULL THEN
            RAISE EXCEPTION 'Seller event cannot carry an administrative reason' USING ERRCODE = '23514';
        END IF;
        IF NOT EXISTS (SELECT 1 FROM public.vendors_vendormembership WHERE vendor_id=target.vendor_id
                       AND user_id=NEW.actor_id AND role='OWNER' AND revoked_at IS NULL) THEN
            RAISE EXCEPTION 'Owner required' USING ERRCODE = '23514';
        END IF;
        IF NEW.action='WITHDRAW' THEN
            IF latest.status IS DISTINCT FROM 'PENDING_REVIEW' OR latest.id IS DISTINCT FROM NEW.withdrawal_id THEN
                RAISE EXCEPTION 'Pending submission required' USING ERRCODE = '23514';
            END IF;
        ELSIF latest.status IS DISTINCT FROM 'APPROVED'
              OR (NEW.action='REACTIVATE') IS DISTINCT FROM COALESCE(disabled,false) THEN
            RAISE EXCEPTION 'Invalid availability change' USING ERRCODE = '23514';
        ELSIF NEW.action='REACTIVATE' AND (
            suspended IS TRUE OR NOT EXISTS (
                SELECT 1 FROM public.vendors_vendor v JOIN public.catalog_product p ON p.id=target.product_id
                LEFT JOIN public.catalog_brand b ON b.id=p.brand_id
                LEFT JOIN public.catalog_productvariant pv ON pv.id=target.variant_id
                WHERE v.id=target.vendor_id AND v.status='ACTIVE' AND p.is_active
                  AND (p.brand_id IS NULL OR b.is_active)
                  AND (target.variant_id IS NULL OR pv.is_active)
                  AND NOT EXISTS (
                    WITH RECURSIVE ancestors AS (
                      SELECT id,parent_id,is_active FROM public.catalog_category WHERE id=p.category_id
                      UNION SELECT c.id,c.parent_id,c.is_active FROM public.catalog_category c
                            JOIN ancestors a ON c.id=a.parent_id
                    ) SELECT 1 FROM ancestors WHERE NOT is_active
                  )
            )) THEN
            RAISE EXCEPTION 'Reactivation blocked' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.catalog_guard_offer_event() FROM PUBLIC;

DROP FUNCTION public.catalog_admin_event(uuid, bigint, text);
CREATE FUNCTION public.catalog_admin_event(target uuid, person bigint, kind text, event_reason text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF kind IS NULL OR kind NOT IN ('SUSPEND','LIFT') THEN
        RAISE EXCEPTION 'Invalid administrator event' USING ERRCODE = '23514';
    END IF;
    IF event_reason IS NULL OR btrim(event_reason) = '' OR event_reason <> btrim(event_reason) THEN
        RAISE EXCEPTION 'Reason required for administrative event' USING ERRCODE = '23514';
    END IF;
    INSERT INTO public.catalog_vendorofferevent(id,offer_id,actor_id,action,reason)
      VALUES(gen_random_uuid(),target,person,kind,event_reason);
END $$;
REVOKE ALL ON FUNCTION public.catalog_admin_event(uuid, bigint, text, text) FROM PUBLIC;
"""


REVERSE = """
DROP FUNCTION public.catalog_admin_event(uuid, bigint, text, text);
CREATE FUNCTION public.catalog_admin_event(target uuid, person bigint, kind text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF kind IS NULL OR kind NOT IN ('SUSPEND','LIFT') THEN
        RAISE EXCEPTION 'Invalid administrator event' USING ERRCODE = '23514';
    END IF;
    INSERT INTO public.catalog_vendorofferevent(id,offer_id,actor_id,action)
      VALUES(gen_random_uuid(),target,person,kind);
END $$;
REVOKE ALL ON FUNCTION public.catalog_admin_event(uuid, bigint, text) FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.catalog_guard_offer_event() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    target public.catalog_vendoroffer%ROWTYPE;
    latest public.catalog_vendorofferreview%ROWTYPE;
    disabled boolean;
    suspended boolean;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'Offer events are permanent' USING ERRCODE = '23514';
    END IF;
    SELECT * INTO STRICT target FROM public.catalog_vendoroffer WHERE id=NEW.offer_id FOR UPDATE;
    SELECT * INTO latest FROM public.catalog_vendorofferreview
      WHERE offer_id=target.id ORDER BY revision DESC LIMIT 1 FOR UPDATE;
    SELECT COALESCE(MAX(sequence), 0)+1 INTO NEW.sequence
      FROM public.catalog_vendorofferevent WHERE offer_id=target.id;
    NEW.created_at := clock_timestamp();
    NEW.updated_at := NEW.created_at;
    SELECT action='DEACTIVATE' INTO disabled FROM public.catalog_vendorofferevent
      WHERE offer_id=target.id AND action IN ('DEACTIVATE','REACTIVATE') ORDER BY sequence DESC LIMIT 1;
    SELECT action='SUSPEND' INTO suspended FROM public.catalog_vendorofferevent
      WHERE offer_id=target.id AND action IN ('SUSPEND','LIFT') ORDER BY sequence DESC LIMIT 1;

    IF NOT EXISTS (SELECT 1 FROM public.accounts_user WHERE id=NEW.actor_id AND is_active AND status='active') THEN
        RAISE EXCEPTION 'Inactive actor' USING ERRCODE = '23514';
    END IF;
    IF NEW.action IN ('SUSPEND','LIFT') THEN
        IF EXISTS (SELECT 1 FROM public.vendors_vendormembership
                   WHERE vendor_id=target.vendor_id AND user_id=NEW.actor_id)
           OR (NEW.action='LIFT') IS DISTINCT FROM COALESCE(suspended,false) THEN
            RAISE EXCEPTION 'Invalid suspension change' USING ERRCODE = '23514';
        END IF;
    ELSE
        IF NOT EXISTS (SELECT 1 FROM public.vendors_vendormembership WHERE vendor_id=target.vendor_id
                       AND user_id=NEW.actor_id AND role='OWNER' AND revoked_at IS NULL) THEN
            RAISE EXCEPTION 'Owner required' USING ERRCODE = '23514';
        END IF;
        IF NEW.action='WITHDRAW' THEN
            IF latest.status IS DISTINCT FROM 'PENDING_REVIEW' OR latest.id IS DISTINCT FROM NEW.withdrawal_id THEN
                RAISE EXCEPTION 'Pending submission required' USING ERRCODE = '23514';
            END IF;
        ELSIF latest.status IS DISTINCT FROM 'APPROVED'
              OR (NEW.action='REACTIVATE') IS DISTINCT FROM COALESCE(disabled,false) THEN
            RAISE EXCEPTION 'Invalid availability change' USING ERRCODE = '23514';
        ELSIF NEW.action='REACTIVATE' AND (
            suspended IS TRUE OR NOT EXISTS (
                SELECT 1 FROM public.vendors_vendor v JOIN public.catalog_product p ON p.id=target.product_id
                LEFT JOIN public.catalog_brand b ON b.id=p.brand_id
                LEFT JOIN public.catalog_productvariant pv ON pv.id=target.variant_id
                WHERE v.id=target.vendor_id AND v.status='ACTIVE' AND p.is_active
                  AND (p.brand_id IS NULL OR b.is_active)
                  AND (target.variant_id IS NULL OR pv.is_active)
                  AND NOT EXISTS (
                    WITH RECURSIVE ancestors AS (
                      SELECT id,parent_id,is_active FROM public.catalog_category WHERE id=p.category_id
                      UNION SELECT c.id,c.parent_id,c.is_active FROM public.catalog_category c
                            JOIN ancestors a ON c.id=a.parent_id
                    ) SELECT 1 FROM ancestors WHERE NOT is_active
                  )
            )) THEN
            RAISE EXCEPTION 'Reactivation blocked' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.catalog_guard_offer_event() FROM PUBLIC;
"""


def install(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(FORWARD, params=None)


def rollback(apps, schema_editor):
    db = schema_editor.connection
    if db.vendor == "postgresql":
        schema_editor.execute("LOCK TABLE catalog_vendorofferevent IN ACCESS EXCLUSIVE MODE")
    if apps.get_model("catalog", "VendorOfferEvent").objects.using(db.alias).filter(reason__isnull=False).exists():
        raise RuntimeError(
            "Cannot reverse catalog 0009 while administrative event reasons exist. Retain schema and roll back code."
        )
    if db.vendor == "postgresql":
        schema_editor.execute(REVERSE, params=None)


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0008_offer_lifecycle"),
    ]

    operations = [
        migrations.AddField(
            model_name="vendorofferevent",
            name="reason",
            field=models.CharField(blank=True, max_length=255, null=True),
        ),
        migrations.AddConstraint(
            model_name="vendorofferevent",
            constraint=models.CheckConstraint(
                condition=models.Q(("reason__isnull", True))
                | (
                    models.Q(("reason", django.db.models.functions.text.Trim("reason")))
                    & models.Q(("reason__regex", r"\S"))
                ),
                name="offer_event_reason_format",
            ),
        ),
        migrations.RunPython(install, rollback),
    ]
