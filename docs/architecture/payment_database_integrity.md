# PAY-FIX-1 — Payment & Refund Database Integrity Changes

**Date:** 2026-12-30  
**Migration:** [0003_payment_refund_integrity_hardening.py](file:///D:/ecommerce-platform/backend/payments/migrations/0003_payment_refund_integrity_hardening.py)  
**Corrected DDL Export:** [payment_database_schema.sql](file:///D:/ecommerce-platform/docs/architecture/payment_database_schema.sql)

---

## 1. Before / After Constraints Summary

| Issue | Table | Before (`0002`) | After (`0003` — PAY-FIX-1) |
| --- | --- | --- | --- |
| **Issue 1** | `payments_paymentattempt` | Single-column PK `id` only; no `(payment_id, id)` unique key | Added `pay_attempt_pair_uniq`: `UNIQUE (payment_id, id)` |
| **Issue 1** | `payments_refundattempt` | `UNIQUE (refund_id)` only; no `(refund_id, id)` unique key | Added `rf_attempt_pair_uniq`: `UNIQUE (refund_id, id)` |
| **Issue 1** | `payments_paymentwebhookevent` | Separate nullable FKs `payment_id`, `attempt_id` + `CHECK event_parent`; no DB guarantee that `attempt.payment_id = event.payment_id` | Added `pay_event_attempt_pair_fk`: `FOREIGN KEY (payment_id, attempt_id) REFERENCES public.payments_paymentattempt (payment_id, id) ON DELETE RESTRICT` (`MATCH SIMPLE`) |
| **Issue 1** | `payments_refund` | Separate FKs `payment_id`, `attempt_id`; `rf_guard()` checked ownership only for `MARKETPLACE` orders, returning early for `LEGACY` | Added `pay_refund_attempt_pair_fk`: `FOREIGN KEY (payment_id, attempt_id) REFERENCES public.payments_paymentattempt (payment_id, id) ON DELETE RESTRICT` (`MATCH SIMPLE`) |
| **Issue 1** | `payments_refundstatushistory` | Separate FKs `refund_id`, `attempt_id`; no DB composite FK | Added `rf_history_attempt_pair_fk`: `FOREIGN KEY (refund_id, attempt_id) REFERENCES public.payments_refundattempt (refund_id, id) ON DELETE RESTRICT` (`MATCH SIMPLE`) |
| **Issue 2** | `payments_refundattempt` | `OneToOneField(Refund)` (`UNIQUE (refund_id)`) | **Intentionally preserved** — single dispatch intent per authorization |
| **Issue 3** | `payments_refundallocation` + `rf_line()` | `rf_balance()` `DEFERRABLE INITIALLY DEFERRED` enforced exact equality at `COMMIT` only; single/cumulative over-allocation failed only at `COMMIT` | Added immediate fail-fast over-allocation guard in `rf_line()` under parent `Refund FOR UPDATE` lock (`coalesce(sum(amount), 0) + NEW.amount > r.amount`); retained deferred `rf_balance()` for exact equality at `COMMIT` |
| **Issue 4** | All `payments_*` user FKs | All 7 user FKs use `settings.AUTH_USER_MODEL` → `accounts_user(id)` | Unchanged — verified **zero** `users_user` references |

---

## 2. Composite FK Audit & Nullable Semantics

- **Pre-constraint audit:** Migration `0003` executes three read-only SQL checks (`payments_paymentwebhookevent`, `payments_refund`, `payments_refundstatushistory`) before adding composite FKs. If any inconsistent row exists, migration aborts with `RuntimeError` without modifying or deleting financial records.
- **`MATCH SIMPLE` nullable semantics:**
  - `PaymentWebhookEvent`: `(NULL, NULL)` allowed; `(pay_a, NULL)` allowed; `(NULL, att_a)` blocked by `event_parent` CHECK; `(pay_a, att_b)` blocked by `pay_event_attempt_pair_fk`.
  - `Refund`: `(cod_pay, NULL)` allowed for `MANUAL` COD refunds; `(pay_a, att_b)` blocked for **both** `LEGACY` and `MARKETPLACE` orders by `pay_refund_attempt_pair_fk`.
  - `RefundStatusHistory`: `(rf_1, NULL)` allowed for `REQUESTED`/`APPROVED`/`REJECTED`/`CANCELLED`; `(rf_1, ra_2)` blocked by `rf_history_attempt_pair_fk`.

---

## 3. Documented `RefundAttempt` Retry Lifecycle (Issue 2)

```text
Refund (REQUESTED)
  └─ Maker-Checker Approval ──> Refund (APPROVED)
       └─ Single RefundAttempt INSERT (rf_dispatch trigger, UNIQUE(refund_id))
            └─ Refund (PROCESSING)
                 ├─ Transport timeout ──> RefundReconciliation(TRANSPORT, UNKNOWN)
                 │     └─ Refund (UNKNOWN, reconciliation_required=True)
                 │          ├─ Retry/webhook finalization BLOCKED
                 │          ├─ Balance remains RESERVED
                 │          └─ Requires PROVIDER_READ observation to resolve
                 ├─ Provider pending ──> RefundReconciliation(PENDING)
                 │     └─ Refund (PENDING) [same RefundAttempt identity]
                 ├─ Confirmed success ──> RefundReconciliation(PROVIDER_READ, PROCESSED)
                 │     └─ Refund (PROCESSED) [TERMINAL — no further dispatch/transitions]
                 └─ Confirmed failure ──> RefundReconciliation(PROVIDER_READ, FAILED)
                       └─ Refund (FAILED, reconciliation_required=False)
                            └─ Reserved balance released; retry requires a
                               FRESH Refund authorization + approval + RefundAttempt
```

**Why `UNIQUE(refund_id)` must NOT be dropped:**
- `Refund.dispatch` is a `OneToOneField` actively used by `orders/return_services.py` (`.select_related("dispatch")`).
- `rf_history()` assumes a single row per `refund_id` (`SELECT id, initiated_by_id INTO intent, who FROM public.payments_refundattempt WHERE refund_id=NEW.id`).
- Dropping `UNIQUE(refund_id)` would allow multiple gateway dispatches under a single approval, bypassing maker-checker controls and risking duplicate refunds.
- `UNIQUE(refund_id)` is the PostgreSQL concurrency guard preventing concurrent duplicate dispatch intents for the same `Refund`.

---

## 4. `RefundAllocation` Locking & Amount Integrity (Issue 3)

- **Lock order:**
  - `rf_guard()` (`payments_refund` `BEFORE INSERT`): `payments_payment` (`FOR UPDATE`) → `orders_order` → `payments_paymentattempt` (`FOR UPDATE`).
  - `rf_line()` (`payments_refundallocation` `BEFORE INSERT`): `payments_refund` (`FOR UPDATE`) → `pg_advisory_xact_lock(hashtextextended(suborder_id::text, 1701))`.
- **Two-layer defense:**
  1. **Immediate (`BEFORE INSERT`, `rf_line()`):** Rejects negative/zero amounts (`rf_allocation_nonnegative`), duplicates (`rf_line_once`, `rf_shipping_once`), arithmetic mismatches (`rf_allocation_total`), over-allocated seller/item/return snapshots, and now **any line or cumulative sum exceeding `Refund.amount`** before `COMMIT`.
  2. **Deferred (`DEFERRABLE INITIALLY DEFERRED`, `rf_balance()`):** Fires at `COMMIT` on both `payments_refund` and `payments_refundallocation` inserts to reject under-allocation (`sum < Refund.amount`) and missing allocations (`sum IS NULL`) for `RETURN`, `ORDER_CANCELLATION`, and `PARTIAL_CANCELLATION` marketplace refunds.
- **No cross-row `CHECK` constraints** are used.
- **Non-allocation sources:** `EXTRA_CAPTURE`, `LATE_CAPTURE`, and `PAYMENT_RECONCILIATION` explicitly reject allocations inside `rf_line()`.

---

## 5. Reversibility

Running `python manage.py migrate payments 0002` cleanly drops `pay_event_attempt_pair_fk`, `pay_refund_attempt_pair_fk`, `rf_history_attempt_pair_fk`, `pay_attempt_pair_uniq`, `rf_attempt_pair_uniq`, and restores the exact `0002` body of `public.rf_line()`.
