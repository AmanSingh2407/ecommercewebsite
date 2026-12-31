# FE-1A — Frontend API Gap Audit & Phased Implementation Plan

**Date:** 2026-12-30  
**Workspace:** `D:\ecommerce-platform\backend`  
**Running Container Inspected:** `ecom_backend` (live schema + migration + RBAC read-only probe)  
**Changes Made:** **None** (strictly read-only audit; zero application code, migrations, payment logic, or server config modified; zero Git commits/pushes)

---

## 1. Executive Summary

| # | Requirement | Backend Status | Live `ecom_backend` | Original Company Marketplace Scope? |
| --- | --- | --- | --- | --- |
| 1 | Contact form submission | **MISSING** | Missing | **Optional / CMS & Support extension** *(note: authenticated support tickets exist in workspace COM-1, not public contact form)* |
| 2 | Careers job listing & application | **MISSING** | Missing | **NO (outside core marketplace scope)** — separate HR/CMS feature |
| 3 | Gift card purchase, balance & redemption | **MISSING** | Missing | **NO (outside core marketplace scope)** — financial liability/stored-value policy required |
| 4 | Admin customer list, detail, stats & block/unblock | **MISSING (global admin)** | Missing | **YES (core Super Admin)** — *only seller-scoped `/api/v1/vendor/customers/` and `User.AccountStatus.BLOCKED` exist* |
| 5 | Public active offers & coupon details | **MISSING (public)** | Missing | **Partial** — public **product/offer listings** exist (`/api/v1/catalog/marketplace/`), **no public coupon list/detail** |
| 6 | Marketplace vs legacy cart, checkout & payment APIs | **IMPLEMENTED (dual surface, gated)** | Present (gated `False`) | **YES (core)** — **frontend must strictly use `/marketplace/` routes, never legacy single-store routes** |
| 7 | Coupon preview & application workflow | **PREVIEW ONLY (application disabled)** | Preview present | **YES (core)** — `preview/` works read-only; checkout/order application blocked on tax/funding policy |
| 8 | Workspace V2 schema vs deployed Docker schema | **DRIFT CONFIRMED (69 ops behind)** | `398` paths / `515` ops vs WS `453` / `584` | **Operational deployment gap** — requires reviewed Docker rebuild + migrations + `seed_rbac` |

---

## 2. Detailed Verification by Requirement

### 1. Contact Form Submission
- **Existing implementation & source refs:** `content/` app is a placeholder (`backend/content/models.py` lines 1–4, `content/urls.py` only serves `GET /api/v1/content/` index). Zero contact form models/views exist in workspace, `schema.yml`, or `MindManthan_Full_API_Postman_Collection.json`.
  - *Related existing module:* Authenticated **Support Tickets** (`notifications/ticket_urls.py`, 23 ops — workspace only, missing from running `ecom_backend`) cover logged-in customer/vendor inquiries, not anonymous marketing contact forms.
- **Exact endpoints available:** **None** for anonymous contact form.
- **Sample request / response (proposed future contract):**
  - `POST /api/v1/content/contact/` → `{"name":"Asha Rao","email":"asha@example.com","subject":"Order help","message":"..."}` → `201 {"id":"<uuid>","status":"RECEIVED"}` *(throttled, CAPTCHA/honeypot, no auto-email until `COM-1` provider creds approved)*.
- **Missing functionality:** Model (`ContactSubmission`), public throttled POST view, admin triage list/update, spam protection, privacy retention rule.
- **Original company requirements:** Not a core multi-vendor marketplace transaction module; treat as optional storefront CMS/lead-capture extension.
- **Reusable models/services:** `core.models.BaseModel`, `core.serializers.StrictDictInputSerializer`, `notifications` provider adapters (`COM-1`, once enabled), `authorization` RBAC (`content.contact.view/manage`).

### 2. Careers Job Listing & Application Submission
- **Existing implementation & source refs:** **None** across `backend/`, `schema.yml`, and Postman collections (`content/models.py` is empty placeholder).
- **Exact endpoints available:** **None**.
- **Sample request / response (proposed if approved):**
  - `GET /api/v1/content/careers/` → `200 {"count":1,"results":[{"id":"<uuid>","slug":"backend-engineer","title":"Backend Engineer","location":"Remote","status":"OPEN"}]}`
  - `POST /api/v1/content/careers/{slug}/apply/` (multipart resume PDF) → `201 {"application_id":"<uuid>","status":"RECEIVED"}`
- **Missing functionality:** Job posting CRUD (admin), public listing/detail, application submission, private malware-scanned resume upload, HR RBAC & data retention policy.
- **Original company requirements:** **No** (outside Modules 1–11 multi-vendor marketplace scope).
- **Reusable models/services:** `core.models.BaseModel`, `media_assets` private document pipeline (`preserve_and_scan_private_document`, once scanner/storage configured), `authorization` RBAC.

### 3. Gift Card Purchase, Balance & Redemption
- **Existing implementation & source refs:** **None** across `backend/`, `schema.yml`, and Postman collections.
- **Exact endpoints available:** **None**.
- **Sample request / response (proposed future contract — do NOT build without policy):**
  - `GET /api/v1/gift-cards/balance/` / `POST /api/v1/gift-cards/redeem/` — *not implemented*.
- **Missing functionality:** Stored-value wallet/gift-card ledger, PIN/code hashing, expiry/breakage policy, GST voucher treatment (single- vs multi-purpose voucher), anti-fraud limits, refund-to-gift-card policy, checkout split-tender integration.
- **Original company requirements:** **No** — major financial/regulatory addition requiring formal tax, accounting, RBI/prepaid-instrument compliance review before design.
- **Reusable models/services:** `payments` idempotency patterns, `seller_finance` immutable double-entry ledger pattern, `accounts` auth/throttling, `checkout` atomic reservation architecture.

### 4. Admin Customer List, Detail, Statistics & Block/Unblock
- **Existing implementation & source refs:**
  - `backend/customers/` is a placeholder (`customers/models.py` lines 1–4, `customers/urls.py` serves only index).
  - `backend/accounts/models.py:60` **already defines** `User.AccountStatus` (`active`, `suspended`, `blocked`, `deleted`) — and `accounts/services.py`, `accounts/serializers.py`, `accounts/views.py`, `cart/permissions.py`, and JWT auth **already enforce** blocking (`test_blocked_user_cannot_use_access_or_refresh`).
  - `backend/accounts/urls.py` has **only** `staff/` (`StaffListCreateView`, `StaffDetailView`), **not** global customer management.
  - *Seller-scoped existing alternative:* `GET /api/v1/vendor/customers/` and `GET /api/v1/vendor/analytics/customers/` exist strictly for a vendor `OWNER`'s own buyers (no email/phone/account IDs).
- **Exact endpoints available:** **None** for global admin customer management/statistics/block-unblock (`customers.*` permissions `customer.view` and `customer.manage` **already exist** in `seed_rbac.py`!).
- **Sample request / response (proposed):**
  - `GET /api/v1/admin/customers/?status=active&search=asha&page=1&page_size=20` → `200 {"count":42,"results":[{"id":12,"email":"asha@example.com","status":"active","order_count":3,"total_spent":{"INR":"1647.00"}}]}`
  - `POST /api/v1/admin/customers/{id}/block/` → `{"reason":"Abuse report"}` → `200 {"id":12,"status":"blocked"}` *(plus token blacklist revocation!)*
- **Missing functionality:** Admin customer directory/search/pagination, detail view (profile, order counts, active sessions/reservations summary — masked PII), aggregate customer stats (currency-separated!), audited block/unblock endpoints revoking active refresh tokens, and vendor-affiliation conflict check.
- **Original company requirements:** **YES** — confirmed core Super Admin gap (also flagged in `confirmed_backend_gaps.md`).
- **Reusable models/services:** `accounts.User` (`AccountStatus`), `token_blacklist`, `orders.Order` (aggregates by currency), `authorization` RBAC (`customers.customer.view`, `customers.customer.manage`), `core.serializers.StrictDictInputSerializer`.

### 5. Public Active Offers & Coupon Details
- **Existing implementation & source refs:**
  - **Marketplace Product Offers (exist):** `backend/catalog/offer_urls.py` (`GET /api/v1/catalog/marketplace/products/`, `/{product_id}/`, `/{product_id}/offers/`, `POST .../offers/select/`) — gated by `MARKETPLACE_PUBLIC_CATALOG_ENABLED=False`.
  - **Public Coupons (MISSING):** `backend/promotions/marketplace_urls.py` exposes **only** `POST /api/v1/promotions/marketplace/preview/` for customers (authenticated, feature-gated). There is **no** public `GET` listing of active coupons or coupon detail endpoint. Vendor/Admin coupon CRUD exists under `/api/v1/vendor/coupons/` and `/api/v1/admin/promotions/marketplace/coupons/`.
- **Exact endpoints available:**
  - Products/offers: `GET /api/v1/catalog/marketplace/products/`, `GET /api/v1/catalog/marketplace/products/{product_id}/offers/`
  - Coupon preview (auth required): `POST /api/v1/promotions/marketplace/preview/`
  - Public active coupon list/detail: **None**
- **Missing functionality:** Public-safe active-coupon list/detail (excluding private/targeted/single-use codes, internal funding source, vendor private caps, and usage counts) — gated by `MARKETPLACE_PROMOTIONS_ENABLED`.
- **Original company requirements:** **Partial** (seller offers exist; public promotional coupon banner/list is an optional storefront enhancement needing policy on which coupons are publicly discoverable).
- **Reusable models/services:** `promotions.Coupon`, `promotions.services.compute_coupon_effective_status()`, `catalog.customer_catalog` visibility helpers.

### 6. Marketplace vs Legacy Cart, Checkout & Payment APIs
- **Existing implementation & source refs:** **Both legacy single-store and multi-vendor marketplace surfaces coexist in `config/urls.py` and `schema.yml`.** Frontend **must** integrate with `/marketplace/` routes only for multi-vendor flows:

| Domain | **Marketplace (Multi-Vendor — USE THIS)** | Legacy (Single-Store — DO NOT MIX) |
| --- | --- | --- |
| **Cart** | `/api/v1/cart/marketplace/` (`""`, `items/`, `items/{item_id}/`, `clear/`, `validate/`, `merge/`) | `/api/v1/cart/` (`""`, `items/`, `items/{item_id}/`, `clear/`, `merge/`) |
| **Wishlist** | `/api/v1/wishlist/marketplace/` (and `/api/v1/cart/wishlist/`) | `/api/v1/wishlist/` |
| **Checkout** | `/api/v1/checkout/marketplace/` (`""`, `preview/`, `reserve/`, `sessions/`, `sessions/{session_id}/`, `sessions/{session_id}/cancel/`) | `/api/v1/checkout/` (`""`, `preview/`) — stateless |
| **Orders** | `/api/v1/orders/marketplace/` (`""`, `{order_id}/`, `cancel/`, `history/`, `suborders/`, `invoices/`, `returns/`, `reviewable-items/`) | `/api/v1/orders/` & `/api/v1/orders/admin/` |
| **Payments** | `/api/v1/payments/marketplace/` (`initiate/`, `{order_id}/`, `{order_id}/verify/`, `{order_id}/cod-authorize/`) & `/api/v1/admin/payments/marketplace/` | `/api/v1/payments/` (`initiate/`, `{id}/`, `verify/`, `retry/`, `refunds/`, `admin/`) |

- **Sample Marketplace Checkout Flow (verified in Phases 4B–4F):**
  - `POST /api/v1/cart/marketplace/items/` → `{"offer_id":"<uuid>","quantity":1}` → `200`
  - `POST /api/v1/checkout/marketplace/preview/` → `{"shipping_address_id":1,"payment_method":"ONLINE","shipping_method_selections":[{"vendor_id":"<uuid>","shipping_method_id":"<uuid>"}]}` → `200` (returns `quotation_token`, `totals.grand_total`, `currency`)
  - `POST /api/v1/checkout/marketplace/reserve/` → `{..., "idempotency_key":"...","quotation_token":"..."}` → `201` (`status="RESERVED"`, 15-min hold)
  - `POST /api/v1/orders/marketplace/` → `{"checkout_session_id":"<uuid>","idempotency_key":"...","customer_note":""}` → `201` (`status="PENDING"`, 0 `Payment` rows)
  - `POST /api/v1/payments/marketplace/initiate/` → `{"order_id":"<uuid>"}` → `201` (`gateway_order_id`, `amount_minor`, `currency`, `reused=false`)
- **Missing / gated:** All marketplace rollout flags default to `False` in `config/settings.py`; `COD` authorization returns `409 cod_policy_not_approved`; `shipping_origin_supported=false`.
- **Recommendation:** Do **not** merge or delete legacy routes until storefront migration completes; add clear route-deprecation tags in OpenAPI/frontend docs.

### 7. Coupon Preview & Application Workflow
- **Existing implementation & source refs:**
  - `backend/promotions/marketplace_views.py` (`CustomerCouponPreviewView`, line 360) + `promotions/marketplace_serializers.py` (`CustomerCouponPreviewInputSerializer` / `ResponseSerializer`).
  - `POST /api/v1/promotions/marketplace/preview/` (auth + `MARKETPLACE_PROMOTIONS_ENABLED=True`, read-only, zero DB writes).
- **Sample request:**
  ```json
  { "coupon_code": "WELCOME10" }
  ```
- **Sample response (`200 OK`):**
  ```json
  {
    "coupon_code": "WELCOME10",
    "discount_type": "PERCENTAGE",
    "eligible": false,
    "eligible_subtotal": "0.00",
    "estimated_discount": "0.00",
    "currency": "",
    "reason": "coupon_not_found",
    "tax_policy_resolved": false,
    "checkout_application_enabled": false
  }
  ```
  *(Soft rejection reasons return `200` with `eligible: false`, e.g., `coupon_not_found`, `coupon_inactive`, `coupon_expired`, `min_purchase_not_met`, `free_shipping_policy_unresolved`, `first_order_policy_unresolved`.)*
- **Missing functionality:** **Checkout/order coupon application, reservation, stacking, redemption confirmation, and release on cancel/expire are intentionally disabled** (`coupon_checkout_integration_disabled`, `tax_policy_resolved=false`, `checkout_application_enabled=false`) pending `INV-P05a` (seller- vs platform-funded GST/discount allocation policy).
- **Reusable models/services:** `promotions.Coupon`, `promotions.CouponRedemption`, `promotions.services.preview_cart_coupon()`, `checkout` session/order coupon fields (`checkout.0002`, `orders.0004`).

### 8. Workspace V2 Schema vs Deployed Docker Server Schema (`ecom_backend`)
**Direct live probe measured against running `ecom_backend` container:**

| Metric | Workspace (`backend/schema.yml`) | Running `ecom_backend` | Gap |
| --- | ---: | ---: | ---: |
| OpenAPI Paths | **453** | **398** | **+55 paths missing in Docker** |
| OpenAPI Operations | **584** | **515** | **+69 ops missing in Docker** |
| Live ops missing from workspace | — | `0` | None (`0` regressions) |
| Applied Migrations | All latest (incl. `media_assets.0003`, `notifications.0001–0002`, `seller_finance.0001–0004`, `shipping.0003–0004`) | **75** | Newer migrations not deployed |
| RBAC Permissions (`seed_rbac.py`) | **149** | **123** | **+26 permissions missing in Docker** |
| Roles / Mappings in live DB | `16` roles / `209` mappings (seed def) | `17` roles / `219` mappings | Live has 1 extra custom/local role + 10 grants |

**Breakdown of the 69 operations present in workspace but MISSING from running `ecom_backend`:**
- **Support Tickets (`COM-1`):** **23 ops** (`customer` 8 + `vendor` 8 + `admin` 7 — `/api/v1/support/tickets/`, `/api/v1/vendor/support/tickets/`, `/api/v1/admin/support/tickets/`)
- **Seller & Admin Finance (`FIN-1/2`):** **20 ops** (`vendor` 10 + `admin` 10 — `/api/v1/vendor/finance/*`, `/api/v1/admin/finance/*`)
- **Secure Media (`SPA-12F/G`):** **20 ops** (`/api/v1/accounts/profile-picture/*` 4, `/api/v1/vendor/store-profile/{logo,banner}/*` 6, `/api/v1/catalog/marketplace/stores/{slug}/{logo,banner}/` 2, `/api/v1/catalog/marketplace/.../images/*` 7, `/api/v1/vendors/warehouses/{warehouse_id}/documents/` 1)
- **Shipping Courier & Packing Slips:** **6 ops** (`/api/v1/shipping/courier/events/{account}/`, `courier-binding/`, `courier-sync/`, `courier-notices/`, `packing-slip/` ×2)

---

## 3. Phased Implementation Plan

| Phase | Scope | Priority | Gate / Dependency |
| --- | --- | --- | --- |
| **FE-DEPLOY-1** | Rebuild `backend-backend` Docker image from workspace, run reviewed DB backup + pending migrations + idempotent `seed_rbac` (preserving live custom role/grants!), and re-verify `584/584` live ops | **P0 (Immediate)** | Approved deployment window + DB backup |
| **FE-1B** | **Admin Customer Management APIs** (`/api/v1/admin/customers/`: list, detail, currency-grouped stats, audited block/unblock + refresh-token revocation), reusing `accounts.User`, `token_blacklist`, and existing `customers.customer.view/manage` permissions | **P1 (Core Super Admin)** | Zero statutory blockers |
| **FE-1C** | **Public Active Coupons Endpoint** (`GET /api/v1/promotions/marketplace/coupons/` + detail, strictly public-safe fields, excluding private/targeted codes & funding data) | **P2 (Storefront UX)** | Product decision on public coupon visibility flag |
| **FE-1D** | **Public Contact Form API** (`POST /api/v1/content/contact/` + admin triage list, throttled, spam-protected; notification delivery stays disabled until `COM-1` creds) | **P2 (CMS/Support)** | Privacy retention confirmation |
| **FE-1E** | **Checkout Coupon Application** (`reserve/` + redemption lifecycle + line allocation) | **P2 (Policy-Gated)** | Requires `INV-P05a` signed GST/funding policy |
| **FE-2** *(Optional / Out-of-Core)* | Careers Job Listings & Applications (only if HR confirms requirement; requires malware scanner/private storage for resume PDFs) | **P3 (Optional)** | Product confirmation + media scanner |
| **FE-3** *(Optional / Regulatory)* | Gift Cards / Stored Value (only if business approves prepaid-instrument legal/tax/accounting framework) | **P4 (Deferred)** | Legal, GST voucher & finance approval |

---

## 4. Compliance Statement

- Strictly read-only audit: **zero** application code changes, **zero** migrations, **zero** payment/config/server modifications, **zero** Git commits/pushes.
- Live `ecom_backend` was only queried read-only (`SchemaGenerator`, `MigrationRecorder`, `Permission/Role` counts).
