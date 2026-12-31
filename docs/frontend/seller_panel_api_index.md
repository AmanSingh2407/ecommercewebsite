# MindManthan Seller Panel — Consolidated API Index (SPA-10)

[Styla V2 reconciliation](styla_api_integration_status.md) supersedes older rollout and permission notes.

> **Scope:** Consolidated index of Seller Panel APIs verified against `backend/schema.yml` (**411 paths / 535 unique operations** total; **130 unique seller-only `(method, path)` operations**, `0` duplicates, `0` duplicate operation IDs).  
> **Counting Methodology:** Every `(HTTP method, path)` pair matching `/api/v1/vendor/*` or `/api/v1/vendors/*` is counted exactly once. `/api/v1/vendors/warehouses/` (11 ops) is nested inside `vendors/urls.py` and tracked **separately** from the 28 non-warehouse `/api/v1/vendors/` ops (`28 + 11 = 39` total under `/api/v1/vendors/` + `91` under `/api/v1/vendor/` = **`130`**). Shared account profile/picture (`7` ops), public storefront (`3` ops), public/customer review images (`5` ops), and admin vendor routes (`27` ops) are excluded from the seller-only count.  
> **Status Warning:** Development integration checkpoint only — **not production-ready**. All marketplace rollout flags default to `False`, financial modules (SPA-4B–4E) await management approval, and secure media uploads remain infrastructure-blocked.

---

## 1. Global Authentication & Common Conventions

- **Authentication:** `Authorization: Bearer <access_token>` (`AccountJWTAuthentication`, SimpleJWT; access token 15 min, refresh token 7 days with rotation/blacklist).
- **Auth endpoints (`/api/v1/accounts/`):** `register/`, `login/`, `google/`, `login/otp/`, `login/otp/verify/`, `login/otp/resend/`, `token/refresh/`, `logout/`, `forgot-password/`, `reset-password/`, `change-password/`, `verify-email/`, `resend-verification/`, `otp/send/`, `otp/verify/`.
- **Vendor identity:** Always derived server-side from active `VendorMembership`. Never pass `vendor_id` or `user_id` for ownership.
- **Role scoping:** Most seller mutations and sensitive reads require active **`OWNER`** membership (`STAFF` receives `403`). `GET /api/v1/vendor/profile-picture/` allows both `OWNER` and `STAFF` (`IsActiveVendorMember`).
- **URL prefix split:**
  - Plural `/api/v1/vendors/` — onboarding, KYC, documents, bank account, agreements, members, warehouses.
  - Singular `/api/v1/vendor/` — Seller Panel operational modules (offers, inventory, orders, shipments, returns, invoices, customers, analytics, reviews, store profile, notification preferences, coupons, profile picture).
- **Error envelope note:** Onboarding/store/profile-picture views return `{"code": "UPPER_SNAKE", "detail": "..."}`; marketplace modules return `{"error_code": "lower_snake", "detail": "..."}`. Handle both in Axios interceptors.
- **Caching:** All newer Seller Panel endpoints send `Cache-Control: private, no-store`.
- **Same-origin dev proxy:** Preserve trailing slashes and `Authorization` header (see [`FRONTEND_INTEGRATION.md`](../../backend/FRONTEND_INTEGRATION.md)).

---

## 2. Seller Panel Module Index

| Module | Prefix | Ops | Django App | Default Feature Gate(s) | Guide | Postman Collection |
| --- | --- | --- | --- | --- | --- | --- |
| **Account Auth & Profile** | `/api/v1/accounts/` (`profile/` = 3 ops) | 3 (profile) / 27 (app) | `accounts` | None (`profile/` active) | [`FRONTEND_INTEGRATION.md`](../../backend/FRONTEND_INTEGRATION.md) | — *(see root integration doc)* |
| **Vendor Onboarding, KYC, Bank, Agreements & Members** | `/api/v1/vendors/` *(excl. `warehouses/`)* | 28 | `vendors` | `VENDOR_SENSITIVE_WRITES_ENABLED`, `VENDOR_CRYPTO_ENABLED`, `VENDOR_DEFAULT_COMMISSION_RATE` (for sensitive writes/registration) | [`seller_vendor_management_api.md`](seller_vendor_management_api.md) | [`seller_vendor_management.postman_collection.json`](seller_vendor_management.postman_collection.json) (28/28 ✓) |
| **Vendor Warehouses (incl. SPA-12G `documents/` capability)** | `/api/v1/vendors/warehouses/` | 11 | `warehouses` | `VENDOR_SENSITIVE_WRITES_ENABLED` where encrypted contact/address writes apply (`documents/` policy-blocked per `M11`) | [`seller_warehouses_api.md`](seller_warehouses_api.md) | [`seller_warehouses.postman_collection.json`](seller_warehouses.postman_collection.json) |
| **Vendor Offers & Pricing** | `/api/v1/vendor/offers/` | 22 | `catalog` | None on vendor endpoints (`MARKETPLACE_PUBLIC_CATALOG_ENABLED` gates customer catalog only) | [`seller_offers_api.md`](seller_offers_api.md) | [`seller_offers.postman_collection.json`](seller_offers.postman_collection.json) (22/22 ✓) |
| **Vendor Inventory** | `/api/v1/vendor/inventory/` | 11 | `inventory` | None on vendor inventory endpoints | [`seller_inventory_api.md`](seller_inventory_api.md) | [`seller_inventory.postman_collection.json`](seller_inventory.postman_collection.json) (11/11 ✓) |
| **Seller Orders (SPA-1)** | `/api/v1/vendor/orders/` | 6 | `orders` | `PUBLIC_CATALOG` + `CART` + `CHECKOUT` + `ORDERS` | [`seller_order_management_api.md`](seller_order_management_api.md) | [`seller_order_management.postman_collection.json`](seller_order_management.postman_collection.json) (14/14 ✓) |
| **Vendor Shipments & Fulfillment** | `/api/v1/vendor/shipments/` | 8 | `shipping` | All 7 flags (`ORDERS` chain + `PAYMENTS` + `SHIPPING` + `FULFILLMENT`) | [`seller_shipments_api.md`](seller_shipments_api.md) | [`seller_shipments.postman_collection.json`](seller_shipments.postman_collection.json) (8/8 ✓) |
| **Vendor Returns (Read-Only)** | `/api/v1/vendor/returns/` | 5 | `orders` | `MARKETPLACE_RETURNS_ENABLED` | [`seller_returns_api.md`](seller_returns_api.md) | [`seller_returns.postman_collection.json`](seller_returns.postman_collection.json) (5/5 ✓) |
| **Vendor Invoices (Draft)** | `/api/v1/vendor/invoices/` | 4 | `orders` | `MARKETPLACE_INVOICES_ENABLED` + `MARKETPLACE_GST_ENABLED` + orders chain | [`seller_invoices_api.md`](seller_invoices_api.md) | [`seller_invoices.postman_collection.json`](seller_invoices.postman_collection.json) (4/4 ✓) |
| **Seller Customers (SPA-2)** | `/api/v1/vendor/customers/` | 3 | `orders` | `ORDERS` chain (4 flags) | [`seller_customer_management_api.md`](seller_customer_management_api.md) | [`seller_customer_management.postman_collection.json`](seller_customer_management.postman_collection.json) (4/4 ✓) |
| **Seller Analytics (SPA-3)** | `/api/v1/vendor/analytics/` | 7 | `reports` | `ORDERS` chain (`returns/` also requires `MARKETPLACE_RETURNS_ENABLED`) | [`seller_analytics_api.md`](seller_analytics_api.md) | [`seller_analytics.postman_collection.json`](seller_analytics.postman_collection.json) (11/11 ✓) |
| **Ratings & Reviews (SPA-5)** | `/api/v1/vendor/reviews/` | 5 | `orders` | `MARKETPLACE_REVIEWS_ENABLED` (`MARKETPLACE_PUBLIC_CATALOG_ENABLED` for public reads) | [`seller_reviews_api.md`](seller_reviews_api.md) | [`seller_reviews.postman_collection.json`](seller_reviews.postman_collection.json) (17/17 ✓) |
| **Store Profile (SPA-6 + SPA-12F)** | `/api/v1/vendor/store-profile/` *(incl. `logo/`, `banner/` + `content/`)* | 10 | `vendors` | None on seller route (`MARKETPLACE_PUBLIC_CATALOG_ENABLED` gates public `/catalog/marketplace/stores/{slug}/` + `logo/` + `banner/`; uploads fail closed `503` without media config) | [`seller_store_profile_api.md`](seller_store_profile_api.md) | [`seller_store_profile.postman_collection.json`](seller_store_profile.postman_collection.json) |
| **Notification Preferences (SPA-7)** | `/api/v1/vendor/notification-preferences/` | 2 | `vendors` | None (storage only; delivery dispatch unintegrated) | [`seller_notification_preferences_api.md`](seller_notification_preferences_api.md) | [`seller_notification_preferences.postman_collection.json`](seller_notification_preferences.postman_collection.json) (2/2 ✓) |
| **Discounts & Coupons (SPA-8)** | `/api/v1/vendor/coupons/` | 7 | `promotions` | All 8 flags (above + `MARKETPLACE_PROMOTIONS_ENABLED`) | [`seller_coupons_api.md`](seller_coupons_api.md) | [`seller_coupons.postman_collection.json`](seller_coupons.postman_collection.json) (7/7 ✓) |
| **Personal Profile Picture (SPA-9 + SPA-12F)** | `/api/v1/vendor/profile-picture/` (read-only) + `/api/v1/accounts/profile-picture/` | 1 (seller) / 4 (account) | `vendors` / `accounts` | Uploads fail closed `503` without media storage/AV/policy config | [`seller_profile_picture_api.md`](seller_profile_picture_api.md) · [`account_profile_picture_api.md`](account_profile_picture_api.md) | [`seller_profile_picture.postman_collection.json`](seller_profile_picture.postman_collection.json) |
| **Seller finance journal (FIN-1)** | /api/v1/vendor/finance/transactions/ | 2 | seller_finance | Explicit finance.journal.read grant | [FIN-1 contract](../../backend/FRONTEND_INTEGRATION.md#seller-finance-journal-fin-1) | None |
| **Seller finance evidence (FIN-2)** | /api/v1/vendor/finance/ | 8 | seller_finance | Explicit finance read and export grants | [FIN-2 contract](../../backend/FRONTEND_INTEGRATION.md#seller-finance-evidence-fin-2) | None |

> **All 15 Postman collections** in `docs/frontend/` passed read-only parity validation against `backend/schema.yml` with **0 unmatched routes**. (Total unique seller-only `(method, path)` operations: **`121`**; note that some earlier SPA collections also include shared customer/public/admin companion requests for convenience, clearly separated from the 121 seller-only count.)

---

## 3. Recommended Feature Flags for Isolated Dev Integration

All flags default to `False` in `config/settings.py`. Enable **only** inside isolated local/staging development environments (never in production without approval):

- `MARKETPLACE_PUBLIC_CATALOG_ENABLED`
- `MARKETPLACE_CART_ENABLED`
- `MARKETPLACE_CHECKOUT_ENABLED`
- `MARKETPLACE_ORDERS_ENABLED`
- `MARKETPLACE_PAYMENTS_ENABLED`
- `MARKETPLACE_SHIPPING_ENABLED`
- `MARKETPLACE_FULFILLMENT_ENABLED`
- `MARKETPLACE_PROMOTIONS_ENABLED`
- `MARKETPLACE_GST_ENABLED`
- `MARKETPLACE_INVOICES_ENABLED`
- `MARKETPLACE_RETURNS_ENABLED`
- `MARKETPLACE_REVIEWS_ENABLED`

Additionally, sensitive onboarding/KYC/warehouse persistence requires `VENDOR_SENSITIVE_WRITES_ENABLED`, `VENDOR_DEFAULT_COMMISSION_RATE`, and (in production) `VENDOR_CRYPTO_ENABLED` + external KMS/private storage/AV.

---

## 4. Key Frontend Integration Limitations

1. **No file uploads** for personal profile picture (SPA-9), storefront logo/banner (SPA-6), or review media (SPA-5). Render default initials / placeholders when `upload_enabled=false`.
2. **No notification delivery dispatch** (SPA-7 stores preferences only; `EMAIL`/`SMS` delivery unconfigured; `IN_APP`/`PUSH`/`WHATSAPP` unavailable).
3. **No checkout coupon application or redemption confirmation** (SPA-8 manages coupon configurations only; `redemption_analytics_available=false`, `checkout_application_enabled=false`).
4. **No financial dashboards** for commissions, ledger, settlements, or payouts (SPA-4B–4E pending management policy sign-off).
5. **No live legal invoice issuance** — invoice endpoints return non-statutory drafts while GST/legal policy remains pending.
6. **No vendor-side return approval/refund execution** — `/api/v1/vendor/returns/` is read-only.
7. **No STAFF permission delegation** — seller operational APIs are currently `OWNER`-only (except `GET /api/v1/vendor/profile-picture/`).
8. **Handle multi-currency totals per currency** — never sum monetary amounts across currencies on the frontend.

---

## 5. Recommended Frontend Integration Sequence

1. **Immediate (no marketplace flags required):**
   - Authentication & JWT refresh flow (`/api/v1/accounts/`)
   - Account Profile + SPA-9 Profile Picture status (`GET /api/v1/accounts/profile/`, `GET /api/v1/vendor/profile-picture/`)
   - SPA-6 Store Profile (`GET/PATCH /api/v1/vendor/store-profile/`)
   - SPA-7 Notification Preferences (`GET/PATCH /api/v1/vendor/notification-preferences/`)
   - Vendor onboarding shell & status reads (`/api/v1/vendors/me/`, `eligibility/`, `onboarding-progress/`, `members/`, `agreements/`)
   - Vendor Offers & Inventory (`/api/v1/vendor/offers/`, `/api/v1/vendor/inventory/`)
2. **Isolated dev with feature flags enabled:**
   - SPA-1 Seller Orders + Shipments (`/api/v1/vendor/orders/`, `/api/v1/vendor/shipments/`)
   - SPA-2 Seller Customers (`/api/v1/vendor/customers/`)
   - SPA-3 Seller Analytics (`/api/v1/vendor/analytics/`)
   - SPA-5 Ratings & Reviews (`/api/v1/vendor/reviews/`)
   - SPA-8 Discounts & Coupons (`/api/v1/vendor/coupons/`)
   - Vendor Returns (read-only) & Draft Invoices (`/api/v1/vendor/returns/`, `/api/v1/vendor/invoices/`)
3. **Blocked / Do Not Integrate Yet:**
   - Avatar, logo, banner, and review media upload flows
   - Live coupon redemption analytics & checkout discounts
   - Financial modules (commissions, ledger, settlements, payouts)
   - Notification delivery feeds (`IN_APP`, `PUSH`, `WHATSAPP`)
