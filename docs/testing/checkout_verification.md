# Phase 4B — Marketplace Checkout Regression Verification

**Result: PASS.** All 45 checkout tests passed on PostgreSQL 16.16 in 86.317 seconds, including all eight marketplace cases and all 37 existing checkout cases. Django applied the current workspace migrations to a fresh test database and reported zero system-check issues.

## Docker verification and isolation

From `D:\ecommerce-platform\backend`, `Test-Path .env.docker` returned `True` and `docker compose --env-file .env.docker ps` succeeded through the approval flow. Compose reported `ecom_backend` and `ecom_db` healthy and `ecom_nginx` running.

The test runner reused the local `backend-backend` image for dependencies and mounted the latest workspace backend source read-only. PostgreSQL ran in a separate disposable container with data on `tmpfs`. The runner shared only that container's network namespace, which had no external network access or published ports. Both containers were removed after the run. Existing containers, databases, volumes, credentials, and persistent settings were preserved.

The first run passed all 37 existing checkout tests but stopped in setup for all eight marketplace cases. Production mode rejected the synthetic seller fixture's local development key provider. The successful rerun used development mode with `.env` loading disabled inside the runner and disposable credentials supplied to the test processes. Online payments and refunds were disabled. No Razorpay gateway orders were created. Execution ended at Phase 4B.

## Marketplace results

| Case | Observed result |
| --- | --- |
| Preview | HTTP 200 with signed quote and expected totals in the configured USD test currency. Allocation received the customer's owned destination. Preview issued no `FOR UPDATE` and created no session or hold. |
| Reserve and replay | HTTP 201 with a complete `RESERVED` snapshot and one active stock hold. Identical replay returned HTTP 200 with the same snapshot when no free stock remained. A changed payload with the same key returned HTTP 409. |
| Address and input guards | A foreign address returned HTTP 404. Client-supplied currency and warehouse fields returned HTTP 400 before allocation. |
| Authentication and policy | Anonymous preview returned HTTP 401. A missing allocation policy returned HTTP 503 without creating a hold. |
| Insufficient stock | Stock lost after the quote caused HTTP 409 with no session or hold. |
| Transaction rollback | An injected item-write failure returned HTTP 503 and rolled back the session, group, reservation, and stock movement. A clean retry returned HTTP 201. |
| Last-unit contention | Concurrent reservations returned one HTTP 201 and one HTTP 409, with one session and one unit held. |
| Expiry | Expiry released the held unit without consuming on-hand stock. Repeating expiry created no duplicate stock movement. |

The result covers the checkout cases documented in the [Phase 4A fix report](checkout_fix_report.md) and the existing checkout suite. The marketplace fixture exercises one eligible seller and warehouse with COD. Multi-seller conversion and payment-provider workflows were outside this test run.

## Test selection

```text
manage.py test checkout.tests_marketplace_api.MarketplaceCheckoutAPITests checkout.tests --settings=config.settings_test_postgres --noinput --verbosity 2
```
