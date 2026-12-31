# Marketplace Payment Phase 4F — Razorpay Test Mode Initiation Report

**Date:** 2026-12-29  
**Workspace:** `D:\ecommerce-platform\backend`  
**Mode:** Isolated disposable Docker + `PostgreSQL 16.16` with authorized HTTPS access to `api.razorpay.com` (**Test Mode only**)  
**Application Source Modified:** **None** (zero unrelated changes, zero Git commits/pushes)  
**Secrets Exposed:** **None** (API key and secret read only into process memory, passed via env inheritance without argv/log exposure, and scrubbed on output)

---

## 1. Executive Summary & Final Readiness Verdict

- **Phase 4F Verdict:** **PASS — TEST MODE GATEWAY ORDER CREATION & IDEMPOTENCY VERIFIED**
- **Exact Real Razorpay Test Mode Order Created:** **`order_UHvYORnBTdHZom`** (status `CREATED`, `54900` paise / `549.00 INR`, `amount_paid=0`, `amount_due=54900`, `0` payments)
- **Outbound `create_order` Calls:** **Exactly 1** (duplicate initiation returned `HTTP 200`, `reused=true`, same `order_UHvYORnBTdHZom`, **0** additional POST requests to Razorpay)
- **Read-Only Cross-Check:** `GET https://api.razorpay.com/v1/orders/order_UHvYORnBTdHZom` and `GET .../payments` matched local PostgreSQL records identically.
- **Safety Invariants:** Order and suborder remained `PENDING`, `captured_amount="0.00"`, `PaymentAttempt=0`, `StockReservation="ACTIVE"`, `Inventory.quantity=5` (unconsumed).
- **Next Gate:** Stopping here as requested. Separate explicit authorization is required before testing payment completion, signature verification, or webhooks.

---

## 2. Prior Baseline Preservation

- No application source files, migrations, or feature flags were changed after Phase 4E.
- **Phase 4E verified regression baseline preserved (`113` passing tests, `1` skipped):**
  - `payments.tests_marketplace_initiation_expiry`: `8/8` passed
  - `payments.tests`: `16/16` passed
  - `checkout.tests_marketplace_api.MarketplaceCheckoutAPITests` + `checkout.tests` (Phase 4B baseline parity, `PAYMENTS_ONLINE_ENABLED=False`): `45/45` passed
  - `inventory.tests_postgres`: `12/12` passed
  - `warehouses.tests_api` + `warehouses.tests_services`: `12` passed, `1` skipped (`test_audited_masking`, `AUDIT_DB_ENABLED=False`)
  - `orders.tests` + `orders.tests_seller_orders`: `20/20` passed
- **Re-checked inside Phase 4F disposable environment:**
  - `python manage.py check` → **EXIT 0** (`System check identified no issues (0 silenced).`)
  - `python manage.py makemigrations --check --dry-run` → **EXIT 0** (`No changes detected`)
  - `python manage.py migrate --noinput` (fresh `phase4f_live` on `PostgreSQL 16.16`) → **EXIT 0**

---

## 3. Environment & Test Mode Credential Verification

| Item | Value |
|---|---|
| PostgreSQL Isolation | `postgres:16` (`PostgreSQL 16.16 (Debian 16.16-1.pgdg13+1) on x86_64-pc-linux-gnu`), `--tmpfs`, **strictly on `--internal` Docker network (`phase4f-pgnet-f375f8ab`) — zero internet egress** |
| Runner Container | `backend-backend` (`--pull=never`, `--entrypoint ""`), `/app:ro`, host `/app/.env` masked by empty file; attached to `bridge` strictly for HTTPS to `api.razorpay.com` |
| Disposable Config *(synthetic test values only)* | `VENDOR_DEFAULT_COMMISSION_RATE="10.00"`, `MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY="single_eligible_only"`, `INR`, 6 marketplace flags `True`, `PAYMENTS_ONLINE_ENABLED=True`, `PAYMENTS_VERIFICATION_ENABLED=True`, `PAYMENTS_REFUNDS_ENABLED=False`, `PAYMENTS_DEFAULT_GATEWAY="razorpay"`, `RAZORPAY_MODE="test"`, `AUDIT_DB_ENABLED=False` |
| Credential Check (`backend/.env`, read-only metadata) | `RAZORPAY_KEY_ID`: `PREFIX="rzp_test_"`, `IS_VALID_TEST_FORMAT=True`, `IS_LIVE=False`, `LEN=23`; `RAZORPAY_KEY_SECRET`: `PRESENT=True`, `LEN=24` |
| Read-Only Razorpay Preflight | `GET https://api.razorpay.com/v1/orders?count=1` → **`HTTP 200`**, `entity="collection"`, `mode_verified="test"` |

---

## 4. Identifiers & Server-Calculated Financial Summary

| Field | Local PostgreSQL Value | Razorpay Test Mode Value (`GET /v1/orders/<id>`) | Match |
|---|---|---|---|
| Razorpay Order ID | `order_UHvYORnBTdHZom` | `order_UHvYORnBTdHZom` | **EXACT** |
| Receipt | `mm_a4b7730dff584ca69ff405f3bae2eee9` | `mm_a4b7730dff584ca69ff405f3bae2eee9` | **EXACT** |
| Amount (paise / minor units) | `54900` | `54900` | **EXACT** |
| Amount Paid / Due | `captured_amount="0.00"` | `amount_paid=0`, `amount_due=54900` | **EXACT** |
| Currency | `INR` | `INR` | **EXACT** |
| Gateway Order Status | `CREATED` | `CREATED` | **EXACT** |
| Gateway Mode | `TEST` | `test` | **EXACT** |
| Payments Count | `0` (`PaymentAttempt=0`) | `0` (`list_payment_ids == ()`) | **EXACT** |

### Local Disposable Entity & Pricing Breakdown
- **Parent Order ID:** `0add2f4a-fd46-49d3-a154-0428f353f1a4` (`ORD-F0E837E56EAF4D8FBD18B9885A514C1D`)
- **Payment ID:** `a4b7730d-ff58-4ca6-9ff4-05f3bae2eee9`
- **Vendor ID:** `49ed4e72-3af8-4947-af48-9309e702cdb5` (`commission_rate="10.00"`, synthetic test value)
- **Pricing Breakdown:** `1` unit × `499.00 INR` (`MRP 599.00`, discount `100.00`) + `50.00 INR` shipping + `0.00 INR` tax = **`549.00 INR` (`54900` paise)**
- **Order Deadline (`payment_expires_at`):** `2026-12-29T16:39:24.305809+00:00` (`22:09:24+05:30`)

---

## 5. Sanitized HTTP Evidence (Loopback WSGI + Real `api.razorpay.com`)

*(All JWTs, quotation tokens, and `rzp_test_` keys redacted; note the double-pass redactor displayed `len=26` for the already-redacted string, while the actual verified key length is `23`.)*

| Label | Method & Path | Status | Key Sanitized Response Fields |
|---|---|---:|---|
| `cart_add` | `POST /api/v1/cart/marketplace/items/` | 200 | `currency="INR"`, `available_final_total="499.00"`, `is_valid_for_checkout=true` |
| `checkout_init` | `GET /api/v1/checkout/marketplace/` | 200 | `checkout_eligible=true`, `ONLINE` enabled, `INR` |
| `checkout_preview` | `POST /api/v1/checkout/marketplace/preview/` | 200 | `currency="INR"`, `totals.grand_total="549.00"`, `quotation_token="<REDACTED>"` |
| `checkout_reserve` | `POST /api/v1/checkout/marketplace/reserve/` | 201 | `status="RESERVED"`, `is_reservation_valid=true`, `grand_total="549.00"` |
| `order_create` | `POST /api/v1/orders/marketplace/` | 201 | `id="0add2f4a-fd46-49d3-a154-0428f353f1a4"`, `status="PENDING"`, `payment_status="PENDING"`, `payment_method="ONLINE"`, `grand_total="549.00"`, `is_reservation_valid=true` |
| `initiate_foreign_denied` | `POST /api/v1/payments/marketplace/initiate/` | 404 | `error_code="payment_unavailable"` (blocked before any Razorpay call) |
| **`razorpay_test_initiate_201`** | `POST /api/v1/payments/marketplace/initiate/` | **201** | `payment_id="a4b7730d-ff58-4ca6-9ff4-05f3bae2eee9"`, `gateway="razorpay"`, `gateway_mode="TEST"`, `gateway_order_state="CREATED"`, **`gateway_order_id="order_UHvYORnBTdHZom"`**, `public_key_id="rzp_test_<REDACTED>"`, `amount_minor=54900`, `currency="INR"`, **`reused=false`** |
| **`razorpay_test_initiate_replay_200`** | `POST /api/v1/payments/marketplace/initiate/` | **200** | Same `payment_id` and **`gateway_order_id="order_UHvYORnBTdHZom"`**, **`reused=true`**, **`razorpay_create_order_calls=1`** |
| `customer_payment_detail` | `GET /api/v1/payments/marketplace/0add2f4a-fd46-49d3-a154-0428f353f1a4/` | 200 | `gateway_order_id="order_UHvYORnBTdHZom"`, `payment_eligibility_status="gateway_order_available"`, `captured_amount="0.00"`, `reconciliation_required=false`, `is_payment_ready=false`, `is_customer_purchasable=false`, `attempts=[]` |
| `foreign_payment_detail_denied` | `GET /api/v1/payments/marketplace/0add2f4a-fd46-49d3-a154-0428f353f1a4/` | 404 | `error_code="payment_unavailable"` |
| `admin_payment_detail` | `GET /api/v1/admin/payments/marketplace/a4b7730d-ff58-4ca6-9ff4-05f3bae2eee9/` | 200 | `gateway_order_id="order_UHvYORnBTdHZom"`, `reconciliation_required=false`, `reconciliation_reason=""`, `order_status="PENDING"`, `order_payment_status="PENDING"`, `attempts=[]` |

---

## 6. Initiation Invariants & PostgreSQL 16.16 Integrity Checks

- **Order / Stock State After Initiation (Unconfirmed & Unconsumed):**
  - `Order.status="PENDING"`, `Order.payment_status="PENDING"`
  - `VendorSubOrder` statuses: `["PENDING"]`
  - `Payment.status="PENDING"`, `gateway_order_state="CREATED"`, `captured_amount="0.00"`, `refunded_amount="0.00"`, `reconciliation_required=false`
  - `PaymentAttempt` count: `0`
  - `StockReservation`: `status="ACTIVE"`, `quantity=1`
  - `Inventory`: `quantity=5` (on hand unconsumed), `reserved_quantity=1`
- **`payments_payment` constraints (15 from `pg_constraint`):**
  `pay_balance`, `pay_cancel_time`, `pay_capture_state`, `pay_creation_receipt`, `pay_gateway_created`, `pay_gateway_evidence`, `pay_method_config`, `pay_minor_exact`, `pay_refund_state`, `pay_review_reason`, `pay_unknown_review`, `pay_valid_states`, `payments_payment_order_id_22c479b7_fk_orders_order_id`, `payments_payment_order_id_key`, `payments_payment_pkey`.
- **Negative Raw SQL Integrity Check:**
  - Inserting a second `Payment` for `order_id=0add2f4a-fd46-49d3-a154-0428f353f1a4`: **BLOCKED** by `payments_payment_order_id_key`.
- **Defects Found:** **None** (`0` defects observed).

---

## 7. Disposable Cleanup & Remaining Scope

- `LEFTOVER_CONTAINERS=NONE`
- `LEFTOVER_NETWORKS=NONE`
- Permanent containers untouched and healthy: `ecom_backend`, `ecom_db`, `ecom_nginx`, `mv1d2b1-4c06725f-db`.
- **Note on Ephemeral Fixtures:** The disposable PostgreSQL database (`phase4f_live`) has been destroyed. The Razorpay Test Mode order `order_UHvYORnBTdHZom` exists solely in Razorpay's Test Mode sandbox (`amount_paid=0`, uncaptured).
- **Pending Separate Authorization:** Payment completion/capture in Razorpay Test Mode, callback signature verification, and webhook delivery/reconciliation end-to-end testing.
