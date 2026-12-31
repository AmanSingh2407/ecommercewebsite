# Marketplace Payment Phase 4E — Defect Fix & Offline Reverification Report

**Date:** 2026-12-29  
**Workspace:** `D:\ecommerce-platform\backend`  
**Defect Addressed:** **`P4D-DEF-01` (HIGH)** — Stale timestamp passed into Stage C post-gateway eligibility revalidation  
**Mode:** Offline verification only — **mocked payment gateway only (zero real Razorpay API requests, zero production credentials, zero persistent feature-flag changes, zero Git commits/pushes)**

---

## 1. Executive Summary & Final Readiness Verdict

- **Defect Status:** **`P4D-DEF-01` RESOLVED & VERIFIED**
- **Phase 4E Offline Reverification Verdict:** **PASS — READY FOR SEPARATE RAZORPAY TEST MODE AUTHORIZATION**
- All previously passing regression suites passed (`101` existing tests: `16` payments, `45` checkout baseline, `12` inventory PostgreSQL, `12` warehouses + `1` audit-gated skip, `20` orders), plus **`8/8` new Phase 4E expiry/concurrency PostgreSQL tests**, Django system checks (`0` issues), `makemigrations --check --dry-run` (`No changes detected`), fresh `PostgreSQL 16.16` migrations, and the full Phase 4D/4E loopback HTTP & PostgreSQL integrity suite (`defects: []`).
- **Remaining Restriction:** No live Razorpay Test Mode order creation has been performed. Separate explicit authorization (and fresh Test Mode fixture creation with Test Mode credentials) is required before any external Razorpay call.

---

## 2. Root Cause (`P4D-DEF-01`)

In `backend/payments/marketplace_services.py` (previously lines 458 and 493):
1. `initiate_marketplace_online_payment()` captured `current_time = now or timezone.now()` **before** Stage B external HTTP (`gateway.create_order(creation.intent)`).
2. Stage C called `_finish_gateway_order(creation, gateway, result, now=current_time)`, passing the **stale pre-HTTP timestamp** into `_validate_marketplace_order_and_holds()`.
3. Under network latency crossing `Order.payment_expires_at` or `StockReservation.expires_at` (reproduced in Phase 4D with a 2.5s delay against a 2s deadline), Stage C falsely passed expiry validation and returned **`HTTP 201 CREATED`** with `reconciliation_required: false`.
4. Additionally, in `backend/payments/marketplace_views.py` (`_serialize_customer_payment()`) and `backend/payments/marketplace_services.py` (`get_marketplace_payment()`), customer-facing payment detail responses returned the raw `gateway_order_id` even when `payment_eligibility_status` was `"reconciliation_required"`, `"blocked_expired"`, or `"blocked_cancelled"`.

---

## 3. Source Changes Applied

Only files directly required for `P4D-DEF-01` and its regression tests were modified/added:

### A. [marketplace_services.py](file:///d:/ecommerce-platform/backend/payments/marketplace_services.py)
1. **`_validate_marketplace_order_and_holds(order, *, now: datetime | None = None, payment: Payment | None = None)`:**
   - Captures `check_time = timezone.now() if now is None else now` **strictly after** acquiring all row locks (`VendorSubOrder` → `Inventory` → `StockReservation`, sorted by `pk`).
   - Enforces strict inequality `>` on `order.payment_expires_at > check_time`, `payment.expires_at > check_time` (when `payment` is provided and `method == ONLINE`), and `hold.expires_at > check_time` (`hold.expires_at <= check_time` fails closed).
   - Preserves backwards compatibility for all existing callers passing `now=...`.
2. **`_finish_gateway_order(creation, gateway, result, *, now: datetime | None = None)`:**
   - Defaults `now=None` so callers evaluate fresh post-gateway, post-lock time.
   - Continues to persist `payment.gateway_order_id = result.order_id` and `payment.gateway_order_state = GatewayOrderState.CREATED` **first** so external references are never lost for reconciliation.
   - Re-runs `_validate_snapshot(order, payment)` and `_validate_marketplace_order_and_holds(order, now=now, payment=payment)`. On any `PaymentError`, sets `reconciliation_required=True`, `reconciliation_reason="ELIGIBILITY_CHANGED_DURING_CREATE"`, commits the row, and returns `{"_blocked": True, "code": eligibility_error}` so the API fails closed (`409`).
3. **`initiate_marketplace_online_payment(..., now: datetime | None = None)`:**
   - Stage A uses `begin_time = timezone.now() if now is None else now`.
   - Stage B runs `gateway.create_order(creation.intent)` strictly outside DB transactions.
   - Stage C **always** invokes `_finish_gateway_order(creation, gateway, result, now=None)` so even callers supplying `now=` for Stage A cannot bypass fresh post-gateway, post-lock expiry revalidation.
4. **`get_marketplace_payment(..., admin_mode: bool = False)`:**
   - Suppresses `gateway_order_id` (`None`) on non-admin projections when `reconciliation_required`, `gateway_order_state == UNKNOWN`, order is `CANCELLED`/`EXPIRED`, or `ONLINE` `expires_at <= timezone.now()`. Admin mode always returns the preserved `gateway_order_id`.

### B. [marketplace_views.py](file:///d:/ecommerce-platform/backend/payments/marketplace_views.py)
1. **`_serialize_customer_payment(payment)`:**
   - Suppresses `gateway_order_id` (`None`) whenever `eligibility in ("reconciliation_required", "blocked_expired", "blocked_cancelled")`, ensuring an expired, cancelled, or reconciliation-flagged payment is never presented as payable to the customer.
   - Admin views (`_serialize_admin_payment_summary`, `_serialize_admin_payment_detail`) remain unchanged and expose preserved `gateway_order_id` and `reconciliation_reason` for authorized reconciliation.

### C. New Regression Test Module: [tests_marketplace_initiation_expiry.py](file:///d:/ecommerce-platform/backend/payments/tests_marketplace_initiation_expiry.py)
8 PostgreSQL tests covering:
1. `test_gateway_response_before_expiry_succeeds_and_replays`
2. `test_gateway_response_at_exact_order_expiry_fails_closed`
3. `test_gateway_response_at_exact_reservation_expiry_fails_closed`
4. `test_gateway_response_after_expiry_fails_closed_via_http_and_ignores_stale_now`
5. `test_payment_deadline_drift_rejected_by_model_and_service`
6. `test_concurrent_reservation_expiry_during_stage_b_fails_closed`
7. `test_concurrent_lock_wait_crossing_expiry_fails_closed`
8. `test_expired_created_payment_hidden_from_customer_detail_but_visible_to_admin`

**Schema / Migration Impact:** None (`makemigrations --check --dry-run` → `No changes detected`).

---

## 4. Isolated Verification Environment

- **Image:** `backend-backend` (`--pull=never`, `--entrypoint ""`), source mounted read-only (`/app:ro`), host `.env` masked.
- **Network:** Isolated `--internal` Docker network (`phase4e-net-*`) — **zero external internet egress**.
- **Database:** Disposable `postgres:16` (`PostgreSQL 16.16 (Debian 16.16-1.pgdg13+1) on x86_64-pc-linux-gnu`), `--tmpfs /var/lib/postgresql/data`.
- **Disposable Config (synthetic values only):** `VENDOR_DEFAULT_COMMISSION_RATE="10.00"`, `MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY="single_eligible_only"`, `INR`, 6 marketplace flags `True`, `PAYMENTS_ONLINE_ENABLED=True` (except Phase 4B baseline parity run where `False`), `PAYMENTS_VERIFICATION_ENABLED=True`, `PAYMENTS_REFUNDS_ENABLED=False`, `PAYMENTS_DEFAULT_GATEWAY="razorpay"`, `RAZORPAY_MODE="test"`, `AUDIT_DB_ENABLED=False`, synthetic mock keys only.

---

## 5. Regression & Test Results

| Check / Test Suite | Found | Passed | Skipped | Failed / Errors | Duration | Exit Code |
|---|---:|---:|---:|---:|---:|---:|
| `python manage.py check` | — | 0 issues | — | 0 | — | **0** |
| `python manage.py makemigrations --check --dry-run` | — | No changes | — | 0 | — | **0** |
| `payments.tests_marketplace_initiation_expiry` *(new Phase 4E)* | 8 | **8** | 0 | 0 | 45.150s | **0** |
| `payments.tests` | 16 | **16** | 0 | 0 | 23.519s | **0** |
| `checkout.tests_marketplace_api.MarketplaceCheckoutAPITests` + `checkout.tests` *(Phase 4B parity, `ONLINE=False`)* | 45 | **45** | 0 | 0 | 78.809s | **0** |
| `inventory.tests_postgres` | 12 | **12** | 0 | 0 | 8.416s | **0** |
| `warehouses.tests_api` + `warehouses.tests_services` | 13 | **12** | 1* | 0 | 27.963s | **0** |
| `orders.tests` + `orders.tests_seller_orders` | 20 | **20** | 0 | 0 | 36.529s | **0** |
| `migrate` on fresh `phase4e_live` (PG 16.16) | — | OK | — | 0 | — | **0** |
| `seed_rbac` (in `phase4e_live`) | — | 127 / 16 / 209 | — | 0 | — | **0** |
| Phase 4E Loopback HTTP & PG Integrity Suite | — | All passed | — | 0 (`defects: []`) | — | **0** |

*\*`warehouses.tests_api.WarehouseAPITests.test_audited_masking`: skipped (`'Requires an independent disposable audit connection'`, since `AUDIT_DB_ENABLED=False`).*

**Note on Phase 4E test iterations (transparent log):**
- Initial run caught two test-script defects (not production bugs): (a) admin payment detail route uses `<payment_id>` (`/api/v1/admin/payments/marketplace/<payment_id>/`), not `<order_id>`; (b) `test_payment_deadline_drift` triggered `Payment.clean()` (`Order deadline mismatch.`) and `pay_provider_order_uniq` when reusing the same mock `gateway_order_id`. Both test fixtures were corrected without weakening any trigger, model guard, or service check, and `payments.tests_marketplace_initiation_expiry` then passed **8/8 (exit 0)**.

---

## 6. Redacted Loopback HTTP Evidence (`phase4e_live`)

| Check | Endpoint | Status | Key Redacted Response / State |
|---|---|---:|---|
| Quotation tampering (5 cases) | `POST /api/v1/checkout/marketplace/reserve/` | 400 / 400 / 400 / 409 / 409 | `invalid_quotation` (tampered sig, malformed, foreign owner), `reconfirmation_required` (fingerprint mismatch, expired quote) |
| Preconditions (4 cases) | `POST /api/v1/payments/marketplace/initiate/` | 401 / 404 / 400 / 404 | `unauthorized`, `payment_unavailable`, `invalid_request`, `marketplace_payments_disabled` (**0 gateway calls**) |
| Single-seller happy path | `POST /api/v1/payments/marketplace/initiate/` | 201 | Order `63319be4-ccca-4d27-ab26-e510a6197138`, Payment `14d75d2d-23f5-484d-afbf-10d605701d51`, `54900` paise (`549.00 INR`), `PENDING`, `reused=false` |
| Duplicate replay | `POST /api/v1/payments/marketplace/initiate/` | 200 | `reused=true`, **total gateway calls = 1** |
| Two-seller split | `/api/v1/orders/marketplace/` | 201 | Order `cb0a9792-dd25-40d7-9bac-b2adb48f8c89`, `2` suborders, `1099.00 INR` |
| Concurrent initiation | `POST /api/v1/payments/marketplace/initiate/` (2 threads) | 201 + 409 | Overlap rejected with `gateway_in_progress`, **total gateway calls = 1** |
| Gateway auth refusal | `POST /api/v1/payments/marketplace/initiate/` | 503 | `gateway_unavailable`, persisted DB `gateway_order_state="FAILED"` |
| Gateway timeout + retry | `POST /api/v1/payments/marketplace/initiate/` | 503 + 409 | `gateway_unavailable` (`UNKNOWN`, `reconciliation_required=true`) → retry `gateway_review_required`, **1 gateway call** |
| Gateway amount mismatch | `POST /api/v1/payments/marketplace/initiate/` | 409 | `gateway_mismatch`, DB `UNKNOWN`, `reconciliation_required=true` |
| **Late response past expiry (`P4D-DEF-01` fix)** | `POST /api/v1/payments/marketplace/initiate/` | **409** | **`error_code="payment_expired"`**, no `gateway_order_id` in response, `response_time_after_expiry=true` |
| **Late response retry** | `POST /api/v1/payments/marketplace/initiate/` | **409** | **`error_code="gateway_review_required"`**, **total gateway calls = 1** |
| **Customer detail after late expiry** | `GET /api/v1/payments/marketplace/ef7fa911-0b40-4147-8510-3f3bc5045119/` | **200** | **`gateway_order_id=null`**, `payment_eligibility_status="reconciliation_required"`, `reconciliation_required=true`, `captured_amount="0.00"`, `attempts=[]` |
| **Admin detail after late expiry** | `GET /api/v1/admin/payments/marketplace/2a2a250d-cad3-4f5c-8ffc-adf7780d740e/` | **200** | **`gateway_order_id="order_LatePastExp01Z"`** preserved, `gateway_order_state="CREATED"`, `reconciliation_required=true`, **`reconciliation_reason="ELIGIBILITY_CHANGED_DURING_CREATE"`**, `order_status="PENDING"`, `order_payment_status="PENDING"` |

### Initiation Invariants Verified
- Happy-path post-initiation (`63319be4-ccca-4d27-ab26-e510a6197138`): `Order.status="PENDING"`, `Order.payment_status="PENDING"`, `VendorSubOrder=["PENDING"]`, `Payment.status="PENDING"`, `captured_amount="0.00"`, `refunded_amount="0.00"`, `PaymentAttempt=0`, `StockReservation.status="ACTIVE"`, `Inventory.quantity=10` (unconsumed), `Inventory.reserved_quantity=1`, `vendor_commission_rate="10.00"`.
- Late-expiry post-initiation (`ef7fa911-0b40-4147-8510-3f3bc5045119`): `Order.status="PENDING"`, `Order.payment_status="PENDING"`, `captured_amount="0.00"`, `PaymentAttempt=0`, `reconciliation_required=true`.

---

## 7. PostgreSQL 16.16 Integrity Verification

- **`payments_payment` constraints (15):** `pay_balance`, `pay_cancel_time`, `pay_capture_state`, `pay_creation_receipt`, `pay_gateway_created`, `pay_gateway_evidence`, `pay_method_config`, `pay_minor_exact`, `pay_refund_state`, `pay_review_reason`, `pay_unknown_review`, `pay_valid_states`, `payments_payment_order_id_22c479b7_fk_orders_order_id`, `payments_payment_order_id_key`, `payments_payment_pkey`.
- **Non-internal triggers:** `payments_payment` (`rf_payment`), `orders_order` (`ord_parent_marketplace_guard`), `orders_vendorsuborder` (`ord_suborder_guard`), `checkout_marketplacecheckoutsession` (`mco_session_converted_order_chk`, `mco_session_guard`), `inventory_stockreservation` (none).
- **Negative SQL duplicate checks:**
  - Duplicate `Payment` for same `order_id`: **BLOCKED** (`payments_payment_order_id_key`).
  - Duplicate `gateway_order_id` (`razorpay`, `TEST`): **BLOCKED** (`pay_provider_order_uniq`).
- **Immutability trigger live check:** `rf_payment` prevented mutating `Payment.expires_at` after creation; `Payment.clean()` prevented persisting drifted `Order.payment_expires_at != Payment.expires_at`.

---

## 8. Remaining Risks & Pre-Live Checklist

1. **No Live Gateway Verification Yet:** Razorpay HTTP transport, real Test Mode credentials, error payloads, and timeout behavior have not yet been exercised against Razorpay's Test Mode API (blocked pending separate user authorization).
2. **Webhook / Verification End-to-End Test Pending:** Phase 4E covers initiation and expiry boundaries only; real Razorpay Test Mode payment verification and webhook delivery remain pending later authorized phases.
3. **Production Policies Still Unapproved:** `VENDOR_DEFAULT_COMMISSION_RATE="10.00"` and `MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY="single_eligible_only"` remain synthetic testing values; `shipping_origin_supported=false` and `is_customer_purchasable=false` remain unchanged.
4. **Audit DB Connection:** `warehouses.tests_api.WarehouseAPITests.test_audited_masking` requires a separate disposable audit DB connection (`AUDIT_DB_ENABLED=True`).
5. **Disposable Fixtures Destroyed:** All `phase4e_live` orders (including `63319be4-ccca-4d27-ab26-e510a6197138`) ran on `--tmpfs` and have been removed; a fresh fixture must be created in an approved Test Mode isolate before initiating any real Razorpay Test Mode order.

---

## 9. Cleanup Verification

- `LEFTOVER_CONTAINERS=NONE` (verified across runs `f05a05a3`, `d4959a96`, `2165af73`).
- `LEFTOVER_NETWORKS=NONE`.
- Permanent containers untouched and healthy:
  - `ecom_backend` (`backend-backend`): Up 5 hours (healthy)
  - `ecom_db` (`postgres:16`): Up 5 hours (healthy)
  - `ecom_nginx` (`nginx:1.27-alpine`): Up 5 hours
  - `mv1d2b1-4c06725f-db` (`postgres:16`): Up 5 hours
- Zero Git commits or pushes made.
