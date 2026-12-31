# PAY-FIX-1 — Payment & Refund Database Integrity Hardening Completion Report

**Date:** 2026-12-30  
**Workspace:** `D:\ecommerce-platform\backend`  
**Status:** Complete & verified on isolated PostgreSQL 16. **FIN-2A remains suspended; FIN-3 not started.** No remote deployment, no `ecom_backend` rebuild, no financial feature flags enabled, no real payments/refunds executed, no Git commits/pushes.

---

## 1. Deliverables

1. **Completion Report:** [payment_integrity_verification.md](file:///D:/ecommerce-platform/docs/testing/payment_integrity_verification.md) *(this report)*
2. **Corrected Live PostgreSQL 16 DDL Export (`74,386` bytes):** [payment_database_schema.sql](file:///D:/ecommerce-platform/docs/architecture/payment_database_schema.sql)
3. **Database Integrity Changes & Retry Lifecycle Spec:** [payment_database_integrity.md](file:///D:/ecommerce-platform/docs/architecture/payment_database_integrity.md)
4. **Django Migration:** [0003_payment_refund_integrity_hardening.py](file:///D:/ecommerce-platform/backend/payments/migrations/0003_payment_refund_integrity_hardening.py)
5. **Updated Models:** [models.py](file:///D:/ecommerce-platform/backend/payments/models.py) (`pay_attempt_pair_uniq`, `rf_attempt_pair_uniq`)
6. **Targeted PostgreSQL 16 Regression Tests:** [tests_pay_fix_1_postgres.py](file:///D:/ecommerce-platform/backend/payments/tests_pay_fix_1_postgres.py)

---

## 2. Issue-by-Issue Resolution Summary

### Issue 1 — Missing Composite Foreign Keys (`CONFIRMED`)
- **Original Problem:** Separate single-column FKs allowed `PaymentWebhookEvent` or `Refund` for Payment A to reference a `PaymentAttempt` belonging to Payment B, and `RefundStatusHistory` for Refund A to reference a `RefundAttempt` belonging to Refund B.
- **Root Cause:** `payments_paymentattempt` lacked `UNIQUE (payment_id, id)`, `payments_refundattempt` lacked `UNIQUE (refund_id, id)`, and none of the three child tables had PostgreSQL composite FKs.
- **Existing Protection:** `rf_guard()` checked `attempt.payment_id = payment.id` for `MARKETPLACE` refunds only (returning early for `LEGACY` orders); `PaymentWebhookEvent.clean()` checked in Python only (bypassable via raw SQL/bulk writes); `RefundStatusHistory` relied on `rf_protect()` trigger depth only.
- **Implemented Solution:** Added `pay_attempt_pair_uniq` (`UNIQUE (payment_id, id)`) on `PaymentAttempt`, `rf_attempt_pair_uniq` (`UNIQUE (refund_id, id)`) on `RefundAttempt`, pre-constraint consistency audits (aborting without mutating/deleting rows if violations exist), and three `MATCH SIMPLE` `ON DELETE RESTRICT` composite FKs:
  - `pay_event_attempt_pair_fk` on `payments_paymentwebhookevent (payment_id, attempt_id)`
  - `pay_refund_attempt_pair_fk` on `payments_refund (payment_id, attempt_id)` (protects both `LEGACY` and `MARKETPLACE`)
  - `rf_history_attempt_pair_fk` on `payments_refundstatushistory (refund_id, attempt_id)`
- **Changed Files:** [models.py](file:///D:/ecommerce-platform/backend/payments/models.py), [0003_payment_refund_integrity_hardening.py](file:///D:/ecommerce-platform/backend/payments/migrations/0003_payment_refund_integrity_hardening.py), [tests_pay_fix_1_postgres.py](file:///D:/ecommerce-platform/backend/payments/tests_pay_fix_1_postgres.py).
- **Before / After:** See [payment_database_integrity.md](file:///D:/ecommerce-platform/docs/architecture/payment_database_integrity.md).
- **PG 16 Verification:** Cross-payment webhook FK, cross-payment `LEGACY` refund FK, cross-refund history FK (`rf_history_attempt_pair_fk` verified directly with `rf_keep` temporarily disabled inside a rolled-back tx, confirming `tgenabled = 'O'` afterwards), and nullable semantics all **PASSED**.

### Issue 2 — `RefundAttempt` Retry Policy (`NOT A DEFECT — INTENTIONAL DESIGN PRESERVED`)
- **Original Problem:** Concern that `UNIQUE(refund_id)` blocks retrying after a temporary gateway failure.
- **Root Cause / Existing Architecture:** `RefundAttempt` is intentionally a `OneToOneField(Refund, related_name="dispatch")` representing **one dispatch intent per authorization** (`orders/return_services.py:245` uses `.select_related("dispatch")`, and `rf_history()` assumes 1 row per `refund_id`).
- **Implemented Solution:** **Preserved `UNIQUE(refund_id)`** (dropping it would break maker-checker authorization and risk double refunds). Documented the exact retry lifecycle in [payment_database_integrity.md](file:///D:/ecommerce-platform/docs/architecture/payment_database_integrity.md):
  - Transport timeout → `UNKNOWN` (`reconciliation_required=True`); retry and webhook finalization blocked until `PROVIDER_READ`.
  - Confirmed `FAILED` via `PROVIDER_READ` → releases reserved balance; retry requires a **fresh** `Refund` authorization + approval + new `RefundAttempt`.
  - Confirmed `PROCESSED` → terminal; no further execution or balance reuse permitted.
- **PG 16 Verification:** Duplicate `RefundAttempt` blocked (both model `ValidationError` and direct SQL `UniqueViolation`), concurrent 2-thread race (exactly 1 wins), `UNKNOWN` blocks webhook resolution and holds balance, fresh retry after `FAILED` succeeds, and duplicate `PROCESSED` refund is rejected — all **PASSED**.

### Issue 3 — `RefundAllocation` Amount Integrity (`MOSTLY PROTECTED — FAIL-FAST HARDENED`)
- **Original Problem:** Concurrent writes or calculation errors could allow `SUM(RefundAllocation.amount)` to exceed or fall below `Refund.amount`.
- **Existing Protection:** `rf_line()` already locked the parent `Refund` (`FOR UPDATE`) and took `pg_advisory_xact_lock(hashtextextended(suborder_id::text, 1701))`. Deferred trigger `rf_balance()` (`DEFERRABLE INITIALLY DEFERRED`) already enforced exact equality (`sum = Refund.amount`) at `COMMIT`. `rf_allocation_nonnegative`, `rf_allocation_total`, `rf_line_once`, and `rf_shipping_once` guarded row validity.
- **Implemented Solution:** Added an immediate fail-fast over-allocation check inside `public.rf_line()` under the parent `Refund FOR UPDATE` lock (`coalesce(sum(amount), 0) + NEW.amount > r.amount → RAISE EXCEPTION 'Refund allocations exceed refund amount'`), while retaining deferred `rf_balance()` for exact equality (under-allocation / missing rows) at `COMMIT`. Zero cross-row `CHECK` constraints used.
- **Changed Files:** [0003_payment_refund_integrity_hardening.py](file:///D:/ecommerce-platform/backend/payments/migrations/0003_payment_refund_integrity_hardening.py), [tests_pay_fix_1_postgres.py](file:///D:/ecommerce-platform/backend/payments/tests_pay_fix_1_postgres.py).
- **PG 16 Verification:** Immediate over-allocation before `COMMIT`, negative amount, duplicate line allocation (model + direct SQL), exact allocation commit, deferred under-allocation rejection at `COMMIT`, missing allocation rejection at `COMMIT`, and concurrent 2-thread refund competition (1 ok, 1 rejected) — all **PASSED**.

### Issue 4 — Verify `users_user` Table Name (`NOT REPRODUCIBLE — `accounts_user` IS CORRECT`)
- **Original Problem:** Risk of hardcoded `users_user` references causing PostgreSQL migration failures.
- **Root Cause:** None found. `settings.AUTH_USER_MODEL = "accounts.User"` and `accounts.User._meta.db_table = "accounts_user"`. Recursive search across the entire repository (`.sql`, `.md`, `.py`) found **0** occurrences of `users_user`. All `payments` models and migrations use `settings.AUTH_USER_MODEL`.
- **Implemented Solution:** Verified in live PostgreSQL 16 `pg_constraint` catalog and in exported [payment_database_schema.sql](file:///D:/ecommerce-platform/docs/architecture/payment_database_schema.sql) — all 7 user FKs on `payments_*` tables reference `accounts_user(id)`. No table rename or code change needed.

---

## 3. Verification Results

Isolated environment: ephemeral `--internal` Docker network (`payfix1_net`), disposable `postgres:16` (`payfix1_pg`), `/app:ro`, cleaned up completely after run (confirmed zero leftover containers/networks).

| Check | Result |
| --- | --- |
| `python manage.py check` | `System check identified no issues (0 silenced).` |
| `python manage.py makemigrations --check --dry-run` | `No changes detected` |
| Full migration including `payments.0003_payment_refund_integrity_hardening` | All migrations applied cleanly on PostgreSQL 16 |
| `payments.tests_pay_fix_1_postgres` (`6` tests) + `payments.tests` (`16` tests) + `payments.tests_marketplace_refunds` (`5` tests) | **`27/27 OK` (`38.321s`)** |
| Live DDL export ([payment_database_schema.sql](file:///D:/ecommerce-platform/docs/architecture/payment_database_schema.sql)) | `74,386` bytes (tables, columns, PKs, FKs, composite FKs, UNIQUE, CHECK, indexes, trigger functions, triggers) |
| Legacy `payments.test_refunds` & `payments.test_settlement` note | Pre-existing environment incompatibility: `TransactionTestCase` teardown `flush` hits `seller_finance`'s PG-only `fin_immutable()` trigger on PG 16 (zero assertion failures on individual tests seen in initial run), and SQLite setup fails on unrelated `media_assets.0002_postgresql_integrity` PG DDL. |
| Disposable Docker cleanup | Confirmed empty |

---

## 4. Boundaries & Next Steps

- **Not deployed to `ecom_backend`:** Both `seller_finance.0005_harden_payout_bank_guard` (FIN-2A) and `payments.0003_payment_refund_integrity_hardening` (PAY-FIX-1) are verified in isolated PostgreSQL 16 and await senior review / next approved deployment.
- **No financial feature flags enabled; no real payments/refunds executed; no Git commits/pushes.**
- **Paused `seller_finance` items preserved:** UUID test assertion mismatch in `seller_finance.tests`, missing Postman collection for 20 read-only finance APIs, pending deployment of `seller_finance.0005`, and **FIN-3** commercial policy approvals (`C01`–`C11`).
