# Phase 4I — Webhook Settlement Expiry Defect Fix

**Defect fix verification: PASS.** All 17 synthetic cases passed, and the final regression run preserved all 139 passing tests with one expected skip.

## P4H-DEF-01 root cause

Marketplace payment verification sampled the clock after locking the parent order and payment, before the order finalizer acquired the suborder, inventory and reservation locks. The finalizer passed that timestamp to inventory consumption. In Phase 4H, a PostgreSQL inventory lock wait crossed both the order and hold expiry, but the pre-wait timestamp still allowed confirmation and stock consumption. The customer callback and webhook both call the same settlement finalizer. Administrative reconciliation also uses that finalizer. [Phase 4H defect evidence](razorpay_webhook_verification.md) · [Marketplace verification](../../backend/payments/marketplace_services.py)

## Changes

| File | Change |
|---|---|
| `backend/orders/marketplace_services.py` | Samples a fresh timestamp after acquiring the existing sorted suborder, inventory and reservation locks. It then checks the shared order/payment deadline and every hold’s expiry before consumption. The same timestamp is used for consumption and parent/suborder confirmation. This applies the post-lock timing pattern already used in Phase 4E gateway initiation. |
| `backend/payments/marketplace_services.py` | Calls the shared finalizer without passing the earlier verification timestamp. The existing settlement savepoint rolls back tentative capture allocation when confirmation raises. The outer transaction retains the verified provider attempt and marks it for reconciliation. |
| `docs/testing/webhook_verification_harness.py` | Retains the 14 Phase 4H cases, adds order-lock, callback reservation-lock and release-race cases, and verifies expired-event replay, capture evidence linkage and exact fulfillment-movement counts. |

The settlement lock order remains parent order → payment → attempt → suborders → inventory → reservations. The worker’s outer inbox transaction, settlement savepoint and existing idempotency checks remain in place. Capture observed after the deadline keeps the existing `LATE_CAPTURE` reason. A deadline or reservation failure in the locked fulfillment step uses the existing `FULFILLMENT_REVIEW` path. In both cases the provider ID, amount, currency and capture evidence are retained without a settlement winner.

## Verification setup

Both suites ran against disposable PostgreSQL 16.16 using fresh migrations, current workspace source mounted read-only and no network egress. The concurrency harness waited for PostgreSQL `pg_blocking_pids()` to confirm that the worker's separate connection was blocked by the intended lock owner, then crossed the actual reservation deadline or released the hold before yielding the lock. Webhook and callback signatures used synthetic credentials and exercised the real signature checks. Gateway responses were synthetic. The 140-test regression selection matched Phase 4H.

## Synthetic results

**17 passed in 100.327 seconds**, including all 14 Phase 4H cases and the three added concurrency cases.

| Scenario | Observed after the fix |
|---|---|
| Inventory lock wait crosses deadline | Original Phase 4H repro now processes the event as `REVIEW_REQUIRED`. Parent and suborder stay pending, the hold stays unconsumed, and the event links to the captured attempt. |
| Parent order lock wait crosses deadline | Webhook retains one captured attempt with `LATE_CAPTURE` and creates no settlement or fulfillment movement. |
| Callback waits on reservation lock while the hold expires | The order payment deadline remains in the future. The signed callback returns HTTP 200 with `reconciliation_required=true` and `is_settlement=false`. The reservation is unconsumed and the capture is retained. |
| Release races with settlement | The release commits while the verified webhook waits on inventory. The released hold stays released, on-hand inventory is unchanged and the capture is retained for `FULFILLMENT_REVIEW`. |
| Valid settlement and concurrent callback/webhook | The order and suborder confirm, stock is consumed once, and one settlement attempt and one fulfillment movement exist after the race and replays. |
| Duplicate late capture | Replaying the same event ID returns 200 without a second worker claim. A distinct `order.paid` event for the same capture links to the same attempt. No fulfillment movement is created. |
| Reconciliation and rollback | Captured ID, observed amount/currency and timestamps survive the blocked allocation. The existing injected inbox-save failure still rolls back settlement and stock mutations. The next retry settles once. |

## Regression results and cleanup

- `manage.py check` reported zero issues. `makemigrations --check --dry-run` reported no changes. Fresh migrations ran successfully in both test environments.
- The final 140-test run finished in 230.155 seconds with **139 passed and one skipped**. The skip was `warehouses.tests_api.WarehouseAPITests.test_audited_masking`, which requires a separate disposable audit connection. The run covered checkout, inventory, warehouses, orders, payment expiry and trusted settlement.
- The first regression run reported one `payment_unavailable` error in `payments.test_settlement.TrustedSettlementTests.test_callback_races_worker`, a legacy checkout path that does not use the marketplace finalizer. The same test passed on the fresh full-suite rerun. The initial database error was masked by the existing domain exception, so its cause remains unconfirmed. No legacy settlement changes were made.
- Both test databases and the disposable database containers were removed. A final Docker check found no Phase 4I containers or networks. No migrations, persistent settings, invoice, refund or payout code, or Git history changed.

## Remaining blocker

Genuine Razorpay Test Mode webhook delivery remains blocked pending a registered, publicly reachable Test Mode endpoint and its separate signing secret. This phase did not change Dashboard settings or send genuine gateway requests. [Phase 4H delivery prerequisites](razorpay_webhook_verification.md)
