# Marketplace Payment Phase 4D — Offline Verification Report

**Date:** 2026-12-29  
**Workspace:** `D:\ecommerce-platform\backend`  
**Mode:** Offline verification only — **mocked payment gateway only (zero real Razorpay API requests, zero real gateway orders created, zero production credentials, zero tunnels/webhooks)**  
**Application Source Modified:** **None** (verification-only phase)  
**Persistent DB / Containers Modified:** **None**

---

## 1. Executive Summary & Final Verdict

- **Overall Offline Verification Verdict:** **FAIL (BLOCKED for Razorpay Test Mode Initiation)**
- **Why Blocked:** One **HIGH-severity** timing defect (**`P4D-DEF-01`**) in `backend/payments/marketplace_services.py` (lines 458 and 493) was **dynamically reproduced** over real loopback HTTP on PostgreSQL 16.16. When a gateway `create_order()` response arrives *after* both `Order.payment_expires_at` and `StockReservation.expires_at` have elapsed, Stage C re-validates against the stale pre-call `current_time`, returning **`HTTP 201 CREATED`** with `reconciliation_required: false` instead of flagging `ELIGIBILITY_CHANGED_DURING_CREATE` and failing closed.
- **All Other Offline Checks:** **PASSED**, including Phase 4B checkout baseline parity (45/45), domain regressions (`inventory`: 12/12, `warehouses`: 12 passed / 1 skipped, `orders`: 20/20), full loopback HTTP happy path, two-seller split, all 5 signed quotation tampering cases, precondition/auth guards, duplicate & concurrent initiation, gateway auth refusal / timeout / amount mismatch, initiation invariants, and PostgreSQL integrity constraints/triggers.

---

## 2. Isolated Disposable Environment & Configuration

| Item | Value |
|---|---|
| Docker Image | `backend-backend` (local image, `--pull=never`, `--entrypoint ""`) |
| Source Mount | `D:\ecommerce-platform\backend:/app:ro` (read-only) |
| Host `.env` Isolation | Masked with empty read-only file (`/app/.env:ro`) |
| Network Isolation | `--internal` Docker network (`phase4d-net-<tag>`) — **zero external internet egress** |
| Database | Disposable `postgres:16` (`PostgreSQL 16.16 (Debian 16.16-1.pgdg13+1) on x86_64-pc-linux-gnu`), `--tmpfs /var/lib/postgresql/data` |
| `APP_ENV` / `DEBUG` | `development` / `False` |
| `AUDIT_DB_ENABLED` | `False` (no separate disposable audit DB connection in this run) |
| `CACHE_URL` | `""` |
| `VENDOR_DEFAULT_COMMISSION_RATE` | `"10.00"` *(synthetic test value — not an approved production policy)* |
| `MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY` | `"single_eligible_only"` *(synthetic test value — not an approved production policy)* |
| Store Currency | `INR` |
| Marketplace Flags Enabled (disposable only) | `MARKETPLACE_PUBLIC_CATALOG_ENABLED=True`, `MARKETPLACE_CART_ENABLED=True`, `MARKETPLACE_CHECKOUT_ENABLED=True`, `MARKETPLACE_ORDERS_ENABLED=True`, `MARKETPLACE_PAYMENTS_ENABLED=True`, `MARKETPLACE_SHIPPING_ENABLED=True` |
| Payment Flags (disposable only) | `PAYMENTS_ONLINE_ENABLED=True`, `PAYMENTS_VERIFICATION_ENABLED=True`, `PAYMENTS_REFUNDS_ENABLED=False`, `PAYMENTS_DEFAULT_GATEWAY="razorpay"`, `RAZORPAY_MODE="test"` |
| Gateway Credentials | Synthetic mock pair only (`rzp_test_Phase4DMockKey` / redacted synthetic secret); zero network calls |
| Secret Keys | Ephemeral CSPRNG values generated per run (`SECRET_KEY`, `CHECKOUT_QUOTE_SIGNING_KEY`, DB password) |

---

## 3. Exact Commands Executed

1. **Full orchestrator (first valid run, tag `ced2069c`, exit code 1 due to fixture & env flag noted below):**
   ```powershell
   D:\ecommerce-platform\backend\venv\Scripts\python.exe C:\Users\princ\.gemini\antigravity\brain\9f702dad-35d2-4f31-a7fc-ddf0cc028c12\scratch\phase4d_run_all.py
   ```
   Ran inside `backend-backend` (`--entrypoint ""`, `--network phase4d-net-ced2069c`):
   - `python manage.py test checkout.tests_marketplace_api.MarketplaceCheckoutAPITests checkout.tests --settings=config.settings_test_postgres --noinput -v 2`
   - `python manage.py test inventory.tests_postgres --settings=config.settings_test_postgres --noinput -v 2`
   - `python manage.py test warehouses.tests_api warehouses.tests_services --settings=config.settings_test_postgres --noinput -v 2`
   - `python manage.py test orders.tests orders.tests_seller_orders --settings=config.settings_test_postgres --noinput -v 2`
   - `python manage.py migrate --noinput` (on `phase4d_live`)
   - `python /scratch/phase4d_http_and_security.py` (failed in fixture setup prior to fixing scratch script args)

2. **Phase 4B baseline parity rerun (tag `49bf3a69`, `PAYMENTS_ONLINE_ENABLED=False`, `PAYMENTS_VERIFICATION_ENABLED=False`):**
   ```powershell
   D:\ecommerce-platform\backend\venv\Scripts\python.exe C:\Users\princ\.gemini\antigravity\brain\9f702dad-35d2-4f31-a7fc-ddf0cc028c12\scratch\phase4d_rerun_http_and_4b.py
   ```
   Ran:
   - `python manage.py test checkout.tests_marketplace_api.MarketplaceCheckoutAPITests checkout.tests --settings=config.settings_test_postgres --noinput -v 1` → **EXIT 0 (45/45 passed)**

3. **Loopback HTTP, security, defect reproduction, and PostgreSQL integrity run (tag `d07a5336`):**
   ```powershell
   D:\ecommerce-platform\backend\venv\Scripts\python.exe C:\Users\princ\.gemini\antigravity\brain\9f702dad-35d2-4f31-a7fc-ddf0cc028c12\scratch\phase4d_run_http_only.py
   ```
   Ran:
   - `python manage.py migrate --noinput` (on fresh `phase4d_live`) → **EXIT 0**
   - `python /scratch/phase4d_http_and_security.py` → **EXIT 0**

---

## 4. Regression Test Results

| Suite | Env Note | Found | Passed | Skipped | Failed / Errors | Duration | Exit Code |
|---|---|---:|---:|---:|---:|---:|---:|
| `checkout.tests_marketplace_api.MarketplaceCheckoutAPITests` + `checkout.tests` (**Phase 4B Baseline Parity**) | `PAYMENTS_ONLINE_ENABLED=False`, `PAYMENTS_VERIFICATION_ENABLED=False` | 45 | **45** | 0 | 0 | 68.635s | **0** |
| `checkout.tests_marketplace_api.MarketplaceCheckoutAPITests` + `checkout.tests` *(diagnostic run w/ ONLINE=True)* | `PAYMENTS_ONLINE_ENABLED=True` | 45 | 43 | 0 | 2* | 76.901s | 1 |
| `inventory.tests_postgres` | `PAYMENTS_ONLINE_ENABLED=True` | 12 | **12** | 0 | 0 | 7.467s | **0** |
| `warehouses.tests_api` + `warehouses.tests_services` | `AUDIT_DB_ENABLED=False` | 13 | **12** | 1** | 0 | 23.962s | **0** |
| `orders.tests` + `orders.tests_seller_orders` | `PAYMENTS_ONLINE_ENABLED=True` | 20 | **20** | 0 | 0 | 22.299s | **0** |
| `migrate` on fresh `phase4d_live` (PG 16.16) | All apps | — | OK | — | 0 | — | **0** |
| `seed_rbac` (in `phase4d_live`) | 127 perms / 16 roles / 209 mappings | — | OK | — | 0 | — | **0** |

*\*Expected env-coupling in 2 legacy checkout tests when `PAYMENTS_ONLINE_ENABLED=True`:*
- `checkout.tests.CheckoutTests.test_no_payment_capability` (`checkout/tests.py:134`): asserts `checkout_eligible` is `False` when no payment capability is configured; returned `True` because `PAYMENTS_ONLINE_ENABLED=True`.
- `checkout.tests.CheckoutTests.test_signed_order_still_requires_stock_and_cod` (`checkout/tests.py:369`): asserts `HTTP 400` when `payment_method="ONLINE"` is disabled; returned `409` because `ONLINE` was enabled. All 8/8 `MarketplaceCheckoutAPITests` passed in both runs.

*\*\*Skipped test:*
- `warehouses.tests_api.WarehouseAPITests.test_audited_masking`: `'Requires an independent disposable audit connection'`.

*Note on `inventory.tests_postgres`:* Included `test_concurrent_100_application_requests_single_unit_respecting_pg_connections` — passed cleanly on PostgreSQL 16.16.

---

## 5. Redacted Loopback HTTP Evidence (`127.0.0.1:<ephemeral_port>`)

All JWTs and quotation tokens are redacted. Zero external requests left the `--internal` Docker network.

| Label | Method & Path | HTTP Status | Key Redacted Response Fields |
|---|---|---:|---|
| `cart_add_s1` | `POST /api/v1/cart/marketplace/items/` | 200 | `currency="INR"`, `available_final_total="499.00"`, `is_valid_for_checkout=true`, `is_customer_purchasable=false` |
| `checkout_init` | `GET /api/v1/checkout/marketplace/` | 200 | `checkout_eligible=true`, `payment_capabilities=[COD:true, ONLINE:true]`, `allocation_policy_available=true`, `shipping_origin_supported=false`, `is_customer_purchasable=false` |
| `checkout_preview_online` | `POST /api/v1/checkout/marketplace/preview/` | 200 | `quotation_token="<QUOTE len=198>"`, `currency="INR"`, `totals.subtotal="499.00"`, `shipping_charge="50.00"`, `tax_total="0.00"`, `grand_total="549.00"`, `is_customer_purchasable=false` |
| `quote_tampered_sig` | `POST /api/v1/checkout/marketplace/reserve/` | 400 | `error_code="invalid_quotation"` |
| `quote_malformed` | `POST /api/v1/checkout/marketplace/reserve/` | 400 | `error_code="invalid_quotation"` |
| `quote_foreign_owner` | `POST /api/v1/checkout/marketplace/reserve/` | 400 | `error_code="invalid_quotation"` |
| `quote_fingerprint_mismatch` | `POST /api/v1/checkout/marketplace/reserve/` | 409 | `error_code="reconfirmation_required"` |
| `quote_expired` | `POST /api/v1/checkout/marketplace/reserve/` | 409 | `error_code="reconfirmation_required"` |
| `checkout_reserve_online` | `POST /api/v1/checkout/marketplace/reserve/` | 201 | `id="ac6585be-63e8-4d03-810e-2b8b936746db"`, `status="RESERVED"`, `is_reservation_valid=true`, `grand_total="549.00"`, `currency="INR"` |
| `order_convert_online` | `POST /api/v1/orders/marketplace/` | 201 | `id="ade122e6-cb37-4658-972f-fd7e2bb564c9"`, `order_number="ORD-5D5C2DF1E21E4B96B2596BED88B437BC"`, `status="PENDING"`, `payment_status="PENDING"`, `payment_method="ONLINE"`, `grand_total="549.00"`, `payment_eligibility_status="eligible_to_initialize"`, `is_payment_ready=false`, `suborders=1` |
| `pay_unauth_401` | `POST /api/v1/payments/marketplace/initiate/` | 401 | `error_code="unauthorized"` (0 gateway calls) |
| `pay_foreign_404` | `POST /api/v1/payments/marketplace/initiate/` | 404 | `error_code="payment_unavailable"` (0 gateway calls) |
| `pay_extra_field_400` | `POST /api/v1/payments/marketplace/initiate/` | 400 | `error_code="invalid_request"` (client `amount_minor` rejected; 0 gateway calls) |
| `pay_gate_off_404` | `POST /api/v1/payments/marketplace/initiate/` | 404 | `error_code="marketplace_payments_disabled"` (0 gateway calls) |
| `pay_initiate_201` | `POST /api/v1/payments/marketplace/initiate/` | 201 | `payment_id="c01f6d04-c63b-4d86-9bbb-54fd74417514"`, `order_id="ade122e6-cb37-4658-972f-fd7e2bb564c9"`, `gateway="razorpay"`, `gateway_mode="TEST"`, `gateway_order_state="CREATED"`, `gateway_order_id="order_MockP4D0001XYZ"`, `amount_minor=54900`, `currency="INR"`, `reused=false` |
| `pay_initiate_replay_200` | `POST /api/v1/payments/marketplace/initiate/` | 200 | Same `payment_id` & `gateway_order_id`, `reused=true` (**total gateway calls still 1**) |
| `pay_detail_200` | `GET /api/v1/payments/marketplace/ade122e6-cb37-4658-972f-fd7e2bb564c9/` | 200 | `status="PENDING"`, `captured_amount="0.00"`, `refunded_amount="0.00"`, `gateway_order_state="CREATED"`, `reconciliation_required=false`, `attempts=[]`, `is_payment_ready=false` |
| `multi_preview` / `multi_reserve` / `multi_convert` | `/api/v1/checkout/marketplace/*` → `/api/v1/orders/marketplace/` | 200 / 201 / 201 | `order_id="acf0ed12-1366-48c2-8dab-346270d2511d"`, `suborder_count=2`, `grand_total="1099.00"`, `currency="INR"` |
| `gw_auth_refusal` | `POST /api/v1/payments/marketplace/initiate/` | 503 | `error_code="gateway_unavailable"`, persisted DB `gateway_order_state="FAILED"` |
| `gw_timeout_1` | `POST /api/v1/payments/marketplace/initiate/` | 503 | `error_code="gateway_unavailable"`, persisted DB `gateway_order_state="UNKNOWN"`, `reconciliation_required=true` |
| `gw_timeout_retry` | `POST /api/v1/payments/marketplace/initiate/` | 409 | `error_code="gateway_review_required"` (**total gateway calls = 1**) |
| `gw_amount_mismatch` | `POST /api/v1/payments/marketplace/initiate/` | 409 | `error_code="gateway_mismatch"`, persisted DB `gateway_order_state="UNKNOWN"`, `reconciliation_required=true` |
| `late_gateway_past_expiry` | `POST /api/v1/payments/marketplace/initiate/` | **201 (DEFECT)** | `gateway_order_id="order_LatePastExp01Z"`, `reconciliation_required=false`, `reconciliation_reason=""`, **returned AFTER `order.payment_expires_at`** |

---

## 6. Initiation Invariants & Concurrency Evidence

- **Post-initiation DB state (order `ade122e6-cb37-4658-972f-fd7e2bb564c9`):**
  - `Order.status`: `PENDING`
  - `Order.payment_status`: `PENDING`
  - `VendorSubOrder` statuses: `["PENDING"]`
  - `Payment.status`: `PENDING`, `captured_amount="0.00"`, `refunded_amount="0.00"`
  - `PaymentAttempt` count: `0`
  - `StockReservation`: `status="ACTIVE"`, `quantity=1`
  - `Inventory`: `quantity=10` (on hand unconsumed), `reserved_quantity=1`
  - `Vendor.commission_rate`: `"10.00"` (resolved via `resolve_trusted_commission_rate()`)
- **Concurrent initiation (`ThreadPoolExecutor(max_workers=2)` on order `acf0ed12-1366-48c2-8dab-346270d2511d`):**
  - First request: **HTTP 201**
  - Overlapping request during Stage B gateway HTTP: **HTTP 409**, `error_code="gateway_in_progress"`
  - Total gateway calls: **1**

---

## 7. PostgreSQL 16.16 Integrity Evidence

- **`payments_payment` constraints (15 from `pg_constraint`):**
  `pay_balance`, `pay_cancel_time`, `pay_capture_state`, `pay_creation_receipt`, `pay_gateway_created`, `pay_gateway_evidence`, `pay_method_config`, `pay_minor_exact`, `pay_refund_state`, `pay_review_reason`, `pay_unknown_review`, `pay_valid_states`, `payments_payment_order_id_22c479b7_fk_orders_order_id`, `payments_payment_order_id_key`, `payments_payment_pkey`.
- **Non-internal triggers (`pg_trigger`):**
  - `payments_payment`: `rf_payment`
  - `orders_order`: `ord_parent_marketplace_guard`
  - `orders_vendorsuborder`: `ord_suborder_guard`
  - `inventory_stockreservation`: *(none)*
  - `checkout_marketplacecheckoutsession`: `mco_session_converted_order_chk`, `mco_session_guard`
- **Negative raw SQL integrity checks (both blocked by PostgreSQL):**
  - Duplicate `Payment` for same `order_id` (`ade122e6-cb37-4658-972f-fd7e2bb564c9`): **BLOCKED** by `payments_payment_order_id_key`.
  - Duplicate `gateway_order_id` (`order_MockP4D0001XYZ`) on a separate payable order (`razorpay`, `TEST`): **BLOCKED** by `pay_provider_order_uniq`.
- **Additional live trigger confirmation during fixture creation:** PostgreSQL `mv_evidence_guard()` rejected inserting KYC documents/bank evidence into a non-`DRAFT` KYC row (`CheckViolation: Evidence set is frozen`).

---

## 8. Expected vs Actual Summary

| Check | Expected | Actual | Result |
|---|---|---|---|
| Phase 4B checkout baseline (`ONLINE=False`) | 45/45 pass | 45/45 pass | **PASS** |
| Inventory PostgreSQL concurrency suite | 12/12 pass | 12/12 pass | **PASS** |
| Warehouses API & service suite | Pass (audit-gated test may skip) | 12 pass, 1 skipped (`AUDIT_DB_ENABLED=False`) | **PASS** |
| Orders & seller orders suite | 20/20 pass | 20/20 pass | **PASS** |
| Quotation tampering (5 cases) | Reject all (400/409) | 400 / 400 / 400 / 409 / 409 | **PASS** |
| Preconditions & auth (4 cases) | 401 / 404 / 400 / 404, 0 calls | 401 / 404 / 400 / 404, 0 calls | **PASS** |
| Happy path single-seller ONLINE INR | 201, `54900` paise, `INR`, `PENDING` | 201, `54900` paise, `INR`, `PENDING` | **PASS** |
| Duplicate initiation replay | 200, `reused=true`, 1 gateway call | 200, `reused=true`, 1 gateway call | **PASS** |
| Concurrent initiation | 201 + 409 `gateway_in_progress`, 1 call | 201 + 409 `gateway_in_progress`, 1 call | **PASS** |
| Two-seller split order | 2 suborders, `1099.00 INR` | 2 suborders, `1099.00 INR` | **PASS** |
| Initiation leaves order/stock unconsumed | `PENDING`, `0.00` captured, `0` attempts, `ACTIVE` hold | Exact match | **PASS** |
| Gateway auth refusal | 503, DB state `FAILED` | 503 (`gateway_unavailable`), DB state `FAILED` | **PASS** |
| Gateway timeout + retry | 503 `UNKNOWN` + retry 409 `gateway_review_required` | Exact match, `reconciliation_required=true`, 1 call | **PASS** |
| Gateway amount mismatch | 409 `gateway_mismatch`, `UNKNOWN` | Exact match, `reconciliation_required=true` | **PASS** |
| PostgreSQL duplicate payment / `gateway_order_id` | Blocked by DB unique constraints | Blocked (`payments_payment_order_id_key`, `pay_provider_order_uniq`) | **PASS** |
| **Late gateway response past expiry** | Fail closed (`reconciliation_required=true`, reason `ELIGIBILITY_CHANGED_DURING_CREATE`) | **HTTP 201 CREATED, `reconciliation_required=false`, `reconciliation_reason=""`** | **FAIL (`P4D-DEF-01`)** |

---

## 9. Confirmed Defects & Observations

### `P4D-DEF-01` — HIGH — Stale Timestamp Passed to Stage C Eligibility Recheck (CONFIRMED & REPRODUCED)
- **Location:** `backend/payments/marketplace_services.py:458` and `backend/payments/marketplace_services.py:493`
- **Root Cause:** `initiate_marketplace_online_payment()` captures `current_time = now or timezone.now()` *before* Stage B (`gateway.create_order(creation.intent)`), then passes that stale `current_time` into `_finish_gateway_order(creation, gateway, result, now=current_time)` in Stage C.
- **Dynamic Reproduction (order `8985cdc0-097c-4538-9460-b0c796db7c4f`, payment `c3f184c1-7369-460b-8294-84295397b590`):**
  1. Order `payment_expires_at` and linked `StockReservation.expires_at` set to `2026-12-29T15:57:40.168554+00:00` (`+2s`).
  2. Mocked gateway delayed `2.5s` inside Stage B before returning `order_LatePastExp01Z` (`54900` paise, `INR`).
  3. Wall clock at response completion was strictly past expiry (`response_time_after_expiry: true`).
  4. `_validate_marketplace_order_and_holds(order, now=now)` evaluated the stale pre-call timestamp and passed!
  5. Endpoint returned **`HTTP 201 CREATED`** with `reconciliation_required: false`, `reconciliation_reason: ""`.
- **Impact:** Under real network latency near the 15-minute checkout expiry boundary, a customer can receive an active Razorpay `gateway_order_id` and initiate payment against an already-expired order/stock hold without triggering `ELIGIBILITY_CHANGED_DURING_CREATE` reconciliation.
- **Recommended Fix (NOT applied in Phase 4D — awaiting separate approval):** In `initiate_marketplace_online_payment()`, capture a fresh completion timestamp (`finish_time = timezone.now()` when `now is None`, or pass `now` only in deterministic tests) right before calling `_finish_gateway_order(..., now=finish_time)`. Add a regression test verifying a delayed response past expiry persists `gateway_order_id`, sets `reconciliation_required=True` + `reconciliation_reason="ELIGIBILITY_CHANGED_DURING_CREATE"`, and returns an error status instead of `201`.

### Informational Observations (Non-Defects)
- **`P4D-OBS-01` (Low / Test-Env Coupling):** `checkout.tests.CheckoutTests.test_no_payment_capability` and `test_signed_order_still_requires_stock_and_cod` assert behavior with `PAYMENTS_ONLINE_ENABLED=False`. Rerun with `PAYMENTS_ONLINE_ENABLED=False` passed 45/45.
- **`P4D-OBS-02` (Low / Env Scope):** `warehouses.tests_api.WarehouseAPITests.test_audited_masking` skipped when `AUDIT_DB_ENABLED=False`.
- **`P4D-OBS-03` (Design Note):** `gw_auth_refusal` masks the internal `gateway_authentication` error code as client-facing `503 gateway_unavailable` while persisting `gateway_order_state="FAILED"`. This is safe fail-closed masking and avoids leaking gateway credential diagnostics to shoppers.
- **`P4D-OBS-04` (Readiness Boundary):** `shipping_origin_supported` and `is_customer_purchasable` remained `false` throughout, as expected.

---

## 10. Proposed Disposable Order & Fixture Recreation Requirements (For Future Test Mode)

| Field | Phase 4D Disposable Value |
|---|---|
| Single-Seller Parent Order ID | `ade122e6-cb37-4658-972f-fd7e2bb564c9` (`ORD-5D5C2DF1E21E4B96B2596BED88B437BC`) |
| Payment ID | `c01f6d04-c63b-4d86-9bbb-54fd74417514` |
| Server-Calculated Amount | **`549.00 INR`** (**`54900` paise**) |
| Breakdown | `499.00` selling price (`599.00` MRP, `100.00` discount) + `50.00` shipping + `0.00` tax |
| Vendor Commission Rate | `10.00%` (synthetic disposable value) |
| Two-Seller Reference Order | `acf0ed12-1366-48c2-8dab-346270d2511d` (`1099.00 INR`, 2 suborders) |
| Original `payment_expires_at` | `2026-12-29T16:12:28.510628+00:00` |

**Reservation Validity & Recreation Requirement:**
- Because `phase4d_live` ran inside a `--tmpfs` disposable PostgreSQL container that has already been **destroyed**, order `ade122e6-cb37-4658-972f-fd7e2bb564c9` **no longer exists**, and its reservation is not reusable.
- Before any real Razorpay Test Mode initiation:
  1. Approve and apply the fix for **`P4D-DEF-01`**, then re-run offline verification to confirm `late_gateway_past_expiry` fails closed with `reconciliation_required=true`.
  2. Obtain separate explicit authorization for Razorpay Test Mode API egress.
  3. Recreate a fresh synthetic order fixture inside an isolated Test Mode environment (using real approved Test Mode keys) so the 15-minute checkout/payment reservation is fresh at initiation time.

---

## 11. Disposable Environment Cleanup Verification

- `LEFTOVER_CONTAINERS=NONE` (verified across all three runs: `ced2069c`, `49bf3a69`, `d07a5336`, plus `docker ps -a`).
- `LEFTOVER_NETWORKS=NONE` (verified via `docker network ls`).
- Permanent local containers verified untouched and healthy:
  - `ecom_backend` (`backend-backend`): Up 4 hours (healthy)
  - `ecom_db` (`postgres:16`): Up 4 hours (healthy)
  - `ecom_nginx` (`nginx:1.27-alpine`): Up 4 hours
  - `mv1d2b1-4c06725f-db` (`postgres:16`): Up 4 hours
- No changes made to application source code, migrations, feature flags, persistent databases, or Git commits.
