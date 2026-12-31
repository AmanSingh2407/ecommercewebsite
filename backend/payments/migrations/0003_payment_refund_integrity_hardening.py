"""PAY-FIX-1 — Composite foreign keys and fail-fast RefundAllocation over-allocation guard.

Issues addressed:
- Issue 1 (confirmed): Add composite UNIQUE keys (payment_id, id) on
  payments_paymentattempt and (refund_id, id) on payments_refundattempt, and
  enforce composite FOREIGN KEY constraints (MATCH SIMPLE, preserving nullable
  attempt_id semantics) on:
    - payments_paymentwebhookevent (payment_id, attempt_id)
    - payments_refund (payment_id, attempt_id)
    - payments_refundstatushistory (refund_id, attempt_id)
  Audits existing rows before adding constraints and refuses to silently delete
  or mutate inconsistent financial records.
- Issue 2: Intentionally preserves RefundAttempt.refund OneToOneField UNIQUE
  constraint (single dispatch intent per authorization; confirmed failure
  requires a fresh Refund authorization).
- Issue 3: Adds immediate fail-fast over-allocation check inside rf_line()
  under the existing Refund FOR UPDATE lock while retaining rf_balance()
  DEFERRABLE INITIALLY DEFERRED exact-equality check at COMMIT.
- Issue 4: Verified zero hardcoded users_user references; AUTH_USER_MODEL is
  accounts.User (db_table = 'accounts_user').
"""

from django.db import migrations, models


AUDIT_SQL = [
    (
        "payments_paymentwebhookevent -> payments_paymentattempt",
        """
        SELECT COUNT(*) FROM public.payments_paymentwebhookevent e
        WHERE e.attempt_id IS NOT NULL
          AND (
              e.payment_id IS NULL
              OR NOT EXISTS (
                  SELECT 1 FROM public.payments_paymentattempt a
                  WHERE a.id = e.attempt_id AND a.payment_id = e.payment_id
              )
          )
        """,
    ),
    (
        "payments_refund -> payments_paymentattempt",
        """
        SELECT COUNT(*) FROM public.payments_refund r
        WHERE r.attempt_id IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM public.payments_paymentattempt a
              WHERE a.id = r.attempt_id AND a.payment_id = r.payment_id
          )
        """,
    ),
    (
        "payments_refundstatushistory -> payments_refundattempt",
        """
        SELECT COUNT(*) FROM public.payments_refundstatushistory h
        WHERE h.attempt_id IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM public.payments_refundattempt a
              WHERE a.id = h.attempt_id AND a.refund_id = h.refund_id
          )
        """,
    ),
]

FORWARD_PG = r"""
ALTER TABLE public.payments_paymentwebhookevent
    ADD CONSTRAINT pay_event_attempt_pair_fk
    FOREIGN KEY (payment_id, attempt_id)
    REFERENCES public.payments_paymentattempt (payment_id, id)
    ON DELETE RESTRICT;

ALTER TABLE public.payments_refund
    ADD CONSTRAINT pay_refund_attempt_pair_fk
    FOREIGN KEY (payment_id, attempt_id)
    REFERENCES public.payments_paymentattempt (payment_id, id)
    ON DELETE RESTRICT;

ALTER TABLE public.payments_refundstatushistory
    ADD CONSTRAINT rf_history_attempt_pair_fk
    FOREIGN KEY (refund_id, attempt_id)
    REFERENCES public.payments_refundattempt (refund_id, id)
    ON DELETE RESTRICT;

CREATE OR REPLACE FUNCTION public.rf_line() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    r public.payments_refund%ROWTYPE;
    s public.orders_vendorsuborder%ROWTYPE;
    i public.orders_orderitem%ROWTYPE;
    accepted integer;
    refund_allocated numeric;
    totals record;
BEGIN
    SELECT * INTO STRICT r FROM public.payments_refund WHERE id=NEW.refund_id FOR UPDATE;
    IF r.status <> 'REQUESTED' OR current_setting('transaction_isolation') <> 'read committed'
       OR r.source_type NOT IN ('RETURN','ORDER_CANCELLATION','PARTIAL_CANCELLATION') THEN
        RAISE EXCEPTION 'No allocations for this refund' USING ERRCODE='23514';
    END IF;
    -- Fail fast on immediate over-allocation under the parent Refund FOR UPDATE lock.
    -- Exact equality (including under-allocation and missing rows) remains enforced at COMMIT by rf_balance().
    SELECT coalesce(sum(amount),0) INTO refund_allocated
      FROM public.payments_refundallocation
      WHERE refund_id=r.id;
    IF refund_allocated + NEW.amount > r.amount THEN
        RAISE EXCEPTION 'Refund allocations exceed refund amount' USING ERRCODE='23514';
    END IF;
    SELECT sub.* INTO s FROM public.orders_vendorsuborder sub
        JOIN public.payments_payment p ON p.order_id=sub.order_id
        JOIN public.orders_order o ON o.id=p.order_id
        WHERE sub.id=NEW.suborder_id AND p.id=r.payment_id AND o.order_scope='MARKETPLACE'
          AND sub.currency=r.currency;
    IF NOT FOUND OR (r.source_type='PARTIAL_CANCELLATION' AND
                     (s.status <> 'CANCELLED' OR r.source_reference<>s.id::text))
       OR (r.source_type='RETURN' AND NOT EXISTS (SELECT FROM public.orders_returnrequest
            WHERE id=r.return_request_id AND suborder_id=s.id))
       OR (NEW.return_item_id IS NOT NULL) IS DISTINCT FROM
          (r.source_type='RETURN' AND NEW.order_item_id IS NOT NULL) THEN
        RAISE EXCEPTION 'Invalid seller or return attribution' USING ERRCODE='23514';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(s.id::text,1701));
    SELECT coalesce(sum(l.amount),0) AS total, coalesce(sum(l.shipping_amount),0) AS shipping,
           coalesce(sum(l.shipping_tax),0) AS tax INTO totals
      FROM public.payments_refundallocation l JOIN public.payments_refund h ON h.id=l.refund_id
      WHERE l.suborder_id=s.id AND h.status NOT IN ('FAILED','CANCELLED','REJECTED');
    IF totals.total+NEW.amount>s.grand_total OR totals.shipping+NEW.shipping_amount>s.shipping_charge
       OR totals.tax+NEW.shipping_tax>s.shipping_tax THEN
        RAISE EXCEPTION 'Seller allocation exceeds snapshot' USING ERRCODE='23514';
    END IF;
    IF NEW.order_item_id IS NULL THEN RETURN NEW; END IF;
    SELECT * INTO i FROM public.orders_orderitem WHERE id=NEW.order_item_id
        AND order_id=s.order_id AND suborder_id=s.id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Wrong original item' USING ERRCODE='23514';
    END IF;
    SELECT coalesce(sum(l.quantity),0) AS qty, coalesce(sum(l.product_amount),0) AS product,
           coalesce(sum(l.tax_amount),0) AS tax, coalesce(sum(l.coupon_discount),0) AS coupon,
           coalesce(sum(l.amount),0) AS total,
           coalesce(sum(l.quantity) FILTER (WHERE l.return_item_id=NEW.return_item_id),0) AS returned
      INTO totals FROM public.payments_refundallocation l JOIN public.payments_refund h ON h.id=l.refund_id
      WHERE l.order_item_id=i.id AND h.status NOT IN ('FAILED','CANCELLED','REJECTED');
    IF NEW.product_amount*i.quantity>i.line_subtotal*NEW.quantity
       OR NEW.tax_amount*i.quantity>i.line_tax*NEW.quantity
       OR totals.qty+NEW.quantity>i.quantity OR totals.product+NEW.product_amount>i.line_subtotal
       OR totals.tax+NEW.tax_amount>i.line_tax OR totals.coupon+NEW.coupon_discount>i.coupon_discount
       OR totals.total+NEW.amount>i.line_total-i.coupon_discount THEN
        RAISE EXCEPTION 'Item allocation exceeds snapshot' USING ERRCODE='23514';
    END IF;
    IF NEW.return_item_id IS NOT NULL THEN
        SELECT x.accepted_quantity INTO accepted FROM public.orders_returnitem ri
          JOIN public.orders_returninspection x ON x.item_id=ri.id
          WHERE ri.id=NEW.return_item_id AND ri.request_id=r.return_request_id AND ri.order_item_id=i.id;
        IF NOT FOUND OR totals.returned+NEW.quantity>accepted THEN
            RAISE EXCEPTION 'Allocation exceeds accepted units' USING ERRCODE='23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;

REVOKE ALL ON FUNCTION public.rf_line() FROM PUBLIC;
"""

REVERSE_PG = r"""
ALTER TABLE public.payments_paymentwebhookevent DROP CONSTRAINT pay_event_attempt_pair_fk;
ALTER TABLE public.payments_refund DROP CONSTRAINT pay_refund_attempt_pair_fk;
ALTER TABLE public.payments_refundstatushistory DROP CONSTRAINT rf_history_attempt_pair_fk;

CREATE OR REPLACE FUNCTION public.rf_line() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    r public.payments_refund%ROWTYPE;
    s public.orders_vendorsuborder%ROWTYPE;
    i public.orders_orderitem%ROWTYPE;
    accepted integer;
    totals record;
BEGIN
    SELECT * INTO STRICT r FROM public.payments_refund WHERE id=NEW.refund_id FOR UPDATE;
    IF r.status <> 'REQUESTED' OR current_setting('transaction_isolation') <> 'read committed'
       OR r.source_type NOT IN ('RETURN','ORDER_CANCELLATION','PARTIAL_CANCELLATION') THEN
        RAISE EXCEPTION 'No allocations for this refund' USING ERRCODE='23514';
    END IF;
    SELECT sub.* INTO s FROM public.orders_vendorsuborder sub
        JOIN public.payments_payment p ON p.order_id=sub.order_id
        JOIN public.orders_order o ON o.id=p.order_id
        WHERE sub.id=NEW.suborder_id AND p.id=r.payment_id AND o.order_scope='MARKETPLACE'
          AND sub.currency=r.currency;
    IF NOT FOUND OR (r.source_type='PARTIAL_CANCELLATION' AND
                     (s.status <> 'CANCELLED' OR r.source_reference<>s.id::text))
       OR (r.source_type='RETURN' AND NOT EXISTS (SELECT FROM public.orders_returnrequest
            WHERE id=r.return_request_id AND suborder_id=s.id))
       OR (NEW.return_item_id IS NOT NULL) IS DISTINCT FROM
          (r.source_type='RETURN' AND NEW.order_item_id IS NOT NULL) THEN
        RAISE EXCEPTION 'Invalid seller or return attribution' USING ERRCODE='23514';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(s.id::text,1701));
    SELECT coalesce(sum(l.amount),0) AS total, coalesce(sum(l.shipping_amount),0) AS shipping,
           coalesce(sum(l.shipping_tax),0) AS tax INTO totals
      FROM public.payments_refundallocation l JOIN public.payments_refund h ON h.id=l.refund_id
      WHERE l.suborder_id=s.id AND h.status NOT IN ('FAILED','CANCELLED','REJECTED');
    IF totals.total+NEW.amount>s.grand_total OR totals.shipping+NEW.shipping_amount>s.shipping_charge
       OR totals.tax+NEW.shipping_tax>s.shipping_tax THEN
        RAISE EXCEPTION 'Seller allocation exceeds snapshot' USING ERRCODE='23514';
    END IF;
    IF NEW.order_item_id IS NULL THEN RETURN NEW; END IF;
    SELECT * INTO i FROM public.orders_orderitem WHERE id=NEW.order_item_id
        AND order_id=s.order_id AND suborder_id=s.id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Wrong original item' USING ERRCODE='23514';
    END IF;
    SELECT coalesce(sum(l.quantity),0) AS qty, coalesce(sum(l.product_amount),0) AS product,
           coalesce(sum(l.tax_amount),0) AS tax, coalesce(sum(l.coupon_discount),0) AS coupon,
           coalesce(sum(l.amount),0) AS total,
           coalesce(sum(l.quantity) FILTER (WHERE l.return_item_id=NEW.return_item_id),0) AS returned
      INTO totals FROM public.payments_refundallocation l JOIN public.payments_refund h ON h.id=l.refund_id
      WHERE l.order_item_id=i.id AND h.status NOT IN ('FAILED','CANCELLED','REJECTED');
    IF NEW.product_amount*i.quantity>i.line_subtotal*NEW.quantity
       OR NEW.tax_amount*i.quantity>i.line_tax*NEW.quantity
       OR totals.qty+NEW.quantity>i.quantity OR totals.product+NEW.product_amount>i.line_subtotal
       OR totals.tax+NEW.tax_amount>i.line_tax OR totals.coupon+NEW.coupon_discount>i.coupon_discount
       OR totals.total+NEW.amount>i.line_total-i.coupon_discount THEN
        RAISE EXCEPTION 'Item allocation exceeds snapshot' USING ERRCODE='23514';
    END IF;
    IF NEW.return_item_id IS NOT NULL THEN
        SELECT x.accepted_quantity INTO accepted FROM public.orders_returnitem ri
          JOIN public.orders_returninspection x ON x.item_id=ri.id
          WHERE ri.id=NEW.return_item_id AND ri.request_id=r.return_request_id AND ri.order_item_id=i.id;
        IF NOT FOUND OR totals.returned+NEW.quantity>accepted THEN
            RAISE EXCEPTION 'Allocation exceeds accepted units' USING ERRCODE='23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;

REVOKE ALL ON FUNCTION public.rf_line() FROM PUBLIC;
"""


def install_pg(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cur:
        violations = []
        for label, sql in AUDIT_SQL:
            cur.execute(sql)
            count = cur.fetchone()[0]
            if count:
                violations.append(f"{label}: {count} inconsistent row(s)")
        if violations:
            raise RuntimeError(
                "PAY-FIX-1 audit failed; refusing to mutate/delete financial rows: " + "; ".join(violations)
            )
    schema_editor.execute(FORWARD_PG, params=None)


def remove_pg(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(REVERSE_PG, params=None)


class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0002_marketplace_refunds"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="paymentattempt",
            constraint=models.UniqueConstraint(fields=("payment", "id"), name="pay_attempt_pair_uniq"),
        ),
        migrations.AddConstraint(
            model_name="refundattempt",
            constraint=models.UniqueConstraint(fields=("refund", "id"), name="rf_attempt_pair_uniq"),
        ),
        migrations.RunPython(install_pg, remove_pg),
    ]
