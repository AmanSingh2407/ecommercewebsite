# MindManthan Frontend API Master Index

[Styla V2 reconciliation](styla_api_integration_status.md) supersedes older rollout and permission notes.

> **Latest Workspace OpenAPI Schema:** **`488` paths / `619` unique operations** (`0` duplicate operation IDs, `0` warnings) in [`schema.yml`](../../backend/schema.yml) (includes FE-1F Phase 3 Admin Gift Cards `+9` ops, Phase 2 Customer Gift Cards `+8` ops, FE-1D Contact Us `+5` ops, FE-1C Public Offers `+2` ops, FE-1B Admin Customers `+5` ops, and synced `orders/return_urls.py` `+6` ops).  
> **Operation Breakdown:** **`130`** seller-only + **`171`** explicit admin/RBAC/platform + **`234`** shared/customer/public (`130 + 171 + 234 = 535`).  
> **Status Warning:** Development integration package only — **not production-ready**. All marketplace rollout flags default to `False`, automated financial postings/settlement release/payout execution remain policy-blocked (20 read-only `seller_finance` APIs exist; `payable_available=false`), secure media uploads remain infrastructure-blocked, and remote production deployment remains pending.

---

## 1. Quick Navigation

- **Seller Panel Index (121 ops, 15 guides, 15 Postman collections):** [`seller_panel_api_index.md`](seller_panel_api_index.md)
- **Super Admin & Shared Admin Index (171 ops, 6 guides, 7 Postman collections):** [`super_admin_panel_api_index.md`](super_admin_panel_api_index.md)
- **Combined Gap Report:** [`confirmed_backend_gaps.md`](../architecture/confirmed_backend_gaps.md)
- **Admin Gift Card Management (FE-1F Phase 3):** [`gift_card_admin_api.md`](gift_card_admin_api.md) · [`gift_cards_admin.postman_collection.json`](gift_cards_admin.postman_collection.json) (9 ops; unaffiliated RBAC `gift_cards.card.view` / `gift_cards.card.manage` / `gift_cards.reconciliation.view`; feature-gated `False`)
- **Gift Card Customer APIs (FE-1F Phase 2):** [`gift_card_customer_api.md`](gift_card_customer_api.md) · [`gift_cards_customer.postman_collection.json`](gift_cards_customer.postman_collection.json) (8 ops; all feature gates default `False`, live purchase/redemption fail-closed)
- **Contact Us & Admin Inquiries (FE-1D):** [`contact_us_api.md`](contact_us_api.md) · [`contact_us.postman_collection.json`](contact_us.postman_collection.json) (5 ops: 1 public submit + 4 unaffiliated RBAC `content.contact.view` / `content.contact.manage`; delivery disabled)
- **Public Offers & Coupons Discovery (FE-1C):** [`public_offers_api.md`](public_offers_api.md) · [`public_offers_coupons.postman_collection.json`](public_offers_coupons.postman_collection.json) (3 ops: 2 public discovery + 1 authenticated preview; feature-gated & `INV-P05a` checkout-disabled)
- **Admin Customer Management (FE-1B):** [`admin_customers_api.md`](admin_customers_api.md) · [`admin_customers.postman_collection.json`](admin_customers.postman_collection.json) (5 ops; unaffiliated RBAC `customers.customer.view` / `customers.customer.manage`)
- **Support Tickets & Transactional Notifications (COM-1 / Module 11):** [`support_tickets_and_notifications_api.md`](support_tickets_and_notifications_api.md) · [`support_tickets.postman_collection.json`](support_tickets.postman_collection.json) (23 ops; delivery disabled by default)
- **Seller & Admin Finance Read-Only APIs (FIN-2B / 20 ops):** [`seller_finance_api.md`](seller_finance_api.md) · [`seller_finance.postman_collection.json`](seller_finance.postman_collection.json) (10 ops) · [`admin_finance.postman_collection.json`](admin_finance.postman_collection.json) (10 ops) (`payable_available=false`; execution policy-blocked)
- **Seller Finance Policy Questions (SPA-4A):** [Finance limitations](../architecture/confirmed_backend_gaps.md)
- **Backend Setup & Checkout Guide:** [`FRONTEND_INTEGRATION.md`](../../backend/FRONTEND_INTEGRATION.md)
- **Swagger UI / ReDoc / Schema:** `/api/docs/`, `/api/redoc/`, `/api/schema/` (`backend/schema.yml`)

---

## 2. Base URL, JWT Authentication & Error Handling

- **Base URL:** `http://localhost:8000` (local dev proxy `/api` → `http://127.0.0.1:8000`; preserve trailing slashes!).
- **Login:** `POST /api/v1/accounts/login/` → returns `access` (15 min), `refresh` (7 days), and `user` summary.
- **Authorization Header:** `Authorization: Bearer <access_token>`.
- **Token Refresh:** `POST /api/v1/accounts/token/refresh/` with `{"refresh": "<token>"}`. Replace **both** tokens atomically (rotation blacklists the old refresh token).
- **Logout:** `POST /api/v1/accounts/logout/` with Bearer header and `{"refresh": "<token>"}`.
- **Two Error Envelopes (handle both in Axios interceptor):**
  - `{"code": "UPPER_SNAKE", "detail": "..."}` — `vendors/`, `warehouses/`, `vendor/profile-picture/`.
  - `{"error_code": "lower_snake", "detail": "..."}` — marketplace `orders/`, `shipping/`, `promotions/`, `reviews/`, `invoices/`, `returns/`, `payments/`.
- **Multi-Currency:** Always display monetary decimal strings per ISO 4217 currency; never sum across currencies.

---

## 3. Shared Authentication & Account APIs (`/api/v1/accounts/`)

- Registration & verification: `register/`, `verify-email/`, `resend-verification/`.
- Login & 2FA: `login/`, `google/`, `login/otp/`, `login/otp/verify/`, `login/otp/resend/`, `token/refresh/`, `logout/`.
- Password lifecycle: `forgot-password/`, `reset-password/`, `change-password/`.
- Phone OTP: `otp/send/`, `otp/verify/` (requires SMS adapter or local dev mode).
- Profile (shared by customers, sellers, admins): `GET/PUT/PATCH /api/v1/accounts/profile/` and SPA-12F account profile picture `GET/POST/DELETE /api/v1/accounts/profile-picture/` + `GET /api/v1/accounts/profile-picture/content/` (see [`account_profile_picture_api.md`](account_profile_picture_api.md); uploads fail closed `503` without configured storage/AV/policy).

---

## 4. Seller Panel vs. Super Admin Access Rules

| Panel | Auth Model | Key Gotcha |
| --- | --- | --- |
| **Seller Panel** (`/api/v1/vendor/*`, `/api/v1/vendors/*`) | Active `VendorMembership` (`OWNER`-only on operational APIs; `OWNER` or `STAFF` on `GET /api/v1/vendor/profile-picture/` and selected onboarding/warehouse reads) | Never send `vendor_id` for ownership; cross-vendor IDs return masked `404`. |
| **Marketplace Admin** (`/api/v1/admin/*`) | Explicit unaffiliated granular RBAC permissions | **`is_superuser=True` AND active vendor-affiliated users are DENIED `403`!** Use dedicated unaffiliated admin accounts granted exact permissions (e.g. `payments.marketplace.view`). |
| **Platform / Legacy Admin** (`tenants/`, `store/`, `accounts/staff/`, `authorization/`, `orders/admin/`, `payments/admin/`) | `tenants/`: **superuser for tenant/domain management with scoped settings exception**; others: `is_staff`/`is_superuser` + dynamic RBAC | Do not confuse legacy single-store `/payments/admin/` with marketplace `/admin/payments/marketplace/`. |

---

## 5. Marketplace Feature Flags (All Default `False` in `config/settings.py`)

- Rollout chain: `MARKETPLACE_PUBLIC_CATALOG_ENABLED`, `MARKETPLACE_CART_ENABLED`, `MARKETPLACE_CHECKOUT_ENABLED`, `MARKETPLACE_ORDERS_ENABLED`, `MARKETPLACE_PAYMENTS_ENABLED`, `MARKETPLACE_SHIPPING_ENABLED`, `MARKETPLACE_FULFILLMENT_ENABLED`, `MARKETPLACE_PROMOTIONS_ENABLED`.
- Independent module flags: `MARKETPLACE_REVIEWS_ENABLED`, `MARKETPLACE_REVIEW_MODERATION_ENABLED`, `MARKETPLACE_RETURNS_ENABLED`, `MARKETPLACE_GST_ENABLED`, `MARKETPLACE_INVOICES_ENABLED`.
- Vendor security flags: `VENDOR_SENSITIVE_WRITES_ENABLED`, `VENDOR_CRYPTO_ENABLED`, `VENDOR_DEFAULT_COMMISSION_RATE`.
- Payment execution flags: `PAYMENTS_ONLINE_ENABLED`, `PAYMENTS_REFUNDS_ENABLED`.
> GET /api/v1/admin/payments/marketplace/ is deployed and gate-independent. Anonymous GET returned 401. Use payments.marketplace.view for customer payment transactions only.

---

## 6. Missing or Blocked Functionality Summary

- **Seller Payouts, Settlements, Financial Ledger & Commissions (SPA-4B–4E):** 20 read-only `seller_finance` APIs exist (`/api/v1/vendor/finance/*` and `/api/v1/admin/finance/*`; `payable_available=false`; see [`seller_finance_api.md`](seller_finance_api.md), [`seller_finance.postman_collection.json`](seller_finance.postman_collection.json), and [`admin_finance.postman_collection.json`](admin_finance.postman_collection.json)). Automated ledger postings, commission engine, settlement release, and payout execution remain `POLICY_BLOCKED` (`SELLER_FINANCE_INTERNAL_POSTING_ENABLED=False`).
- **Media Uploads (SPA-9 avatars, SPA-6 logo/banner, SPA-5 review media, KYC docs, return evidence):** `INFRASTRUCTURE_BLOCKED` (`PRIVATE_STORAGE_BACKEND=""`, `AV_SCANNER_ENABLED=False`).
- **Notification Delivery (`EMAIL`/`SMS`/`IN_APP`/`PUSH`/`WHATSAPP`) & `notifications` inbox:** `INFRASTRUCTURE_BLOCKED` / `MISSING`.
- **Checkout Coupon Application / Stacking / Redemption Confirmation (SPA-8):** `POLICY_BLOCKED`.
- **Trusted Carrier Webhooks & Verified `DELIVERED` Transitions:** `INFRASTRUCTURE_BLOCKED`.
- **Legal GST Tax Invoice Issuance:** `POLICY_BLOCKED` (draft PDFs only).
- **Seller Staff RBAC Delegation:** `POLICY_BLOCKED`.
