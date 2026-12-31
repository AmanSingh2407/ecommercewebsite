# BCA-1 · Application Dependency & Classification Matrix

> Every local Django application (`21` total) plus stray root directories is classified using live AST import edges, foreign-key references, migration graphs, and business alignment. No app is marked unnecessary merely because its feature flag is `False`, its tables are empty, or its policy is pending.

## 1. Complete 21-App Classification Matrix

| App | Classification | Py Files | LOC | Models | Tests | Migs | Imports Out | Imports In | FKs Out | FKs In | Evidence / Role |
| --- | --- | :---: | :---: | :---: | :---: | :---: | --- | --- | --- | --- | --- |
| `accounts` | `REQUIRED` | 19 | 4,585 | 2 | 4 | 3 | `authorization`, `core`, `media_assets`, `vendors` | 13 apps | `media_assets` | — *(via `AUTH_USER_MODEL`)* | Auth, JWT, 2FA OTP, Google OAuth, addresses, profile picture |
| `authorization` | `REQUIRED` | 16 | 2,032 | 4 | 2 | 1 | — | 11 apps | — | — | Custom dynamic RBAC (`127` perms in `seed_rbac.py`), roles |
| `core` | `SHARED_INFRASTRUCTURE` | 20 | 2,872 | 0 | 1 | 0 | `tenants` | 17 apps | — | — | `BaseModel`, `core/security/*` crypto/KMS/blind-index/storage/AV |
| `media_assets` | `REQUIRED` / `INFRASTRUCTURE_BLOCKED` | 21 | 5,522 | 2 | 6 | 2 | `accounts`, `authorization`, `core`, `orders`, `vendors`, `warehouses` | `accounts`, `orders`, `vendors` | `vendors` | `accounts`, `orders`, `vendors` | Centralized secure media (`SPA-12B–12G`); awaits `M05`/`M06` |
| `vendors` | `REQUIRED` | 54 | 14,235 | 9 | 13 | 9 | `accounts`, `authorization`, `core`, `media_assets`, `warehouses` | 11 apps | `media_assets` | 6 apps | Vendor identity, KYC, bank, agreements, store profile, prefs |
| `warehouses` | `REQUIRED` / `POLICY_BLOCKED` | 19 | 3,082 | 1 | 4 | 3 | `accounts`, `authorization`, `core`, `vendors` | 8 apps | `vendors` | 4 apps | Encrypted vendor pickup/return hubs (`M11` docs pending) |
| `catalog` | `REQUIRED` | 33 | 16,807 | 16 | 5 | 10 | `accounts`, `authorization`, `core`, `inventory`, `store`, `vendors`, `warehouses` | 9 apps | `vendors` | 6 apps | Master products, variants, attributes, pricing, `VendorOffer` |
| `inventory` | `REQUIRED` | 23 | 7,138 | 3 | 2 | 3 | `accounts`, `authorization`, `catalog`, `core`, `vendors`, `warehouses` | 7 apps | `catalog`, `warehouses` | `checkout`, `orders` | Stock ledger, movements, reservations (legacy + offer-level) |
| `cart` | `REQUIRED` | 24 | 6,789 | 4 | 3 | 3 | `accounts`, `catalog`, `core`, `inventory`, `store`, `vendors` | 5 apps | `catalog` | `checkout` | Customer & guest carts + wishlists (legacy + marketplace) |
| `checkout` | `REQUIRED` | 17 | 3,463 | 3 | 1 | 2 | 10 apps | `orders`, `payments`, `promotions` | 6 apps | `orders`, `promotions` | Checkout sessions, fulfillment groups, 15m reservations |
| `orders` | `REQUIRED` | 60 | 12,291 | 20 | 10 | 8 | 12 apps | 5 apps | 7 apps | 3 apps | Parent orders, suborders, invoices, returns, reviews, `ReviewImage` |
| `payments` | `REQUIRED` / `POLICY_BLOCKED` | 38 | 7,749 | 9 | 7 | 2 | 9 apps | 4 apps | `orders` | — | Payment ledger, attempts, webhooks, COD, refunds (Razorpay test; payouts pending `SPA-4`) |
| `shipping` | `REQUIRED` / `INFRASTRUCTURE_BLOCKED` | 20 | 7,013 | 7 | 2 | 2 | 11 apps | `checkout`, `orders` | `catalog`, `orders`, `warehouses` | `checkout`, `orders` | Zones, rates, shipments, events (`SPA-14` carrier API pending) |
| `promotions` | `REQUIRED` / `POLICY_BLOCKED` | 16 | 3,208 | 3 | 2 | 1 | 7 apps | — | 4 apps | — | Seller/platform coupons, redemptions, allocations (stacking pending) |
| `reports` | `REQUIRED_BUT_INCOMPLETE` | 14 | 952 | 0 | 2 | 0 | 8 apps | — | — | — | Seller analytics (`SPA-3`); platform/financial reports pending |
| `store` | `REQUIRED` + `LEGACY_COMPATIBILITY` | 10 | 873 | 2 | 1 | 1 | `authorization`, `catalog` | `cart`, `catalog`, `checkout`, `shipping` | — | — | Active `StoreConfig` singleton + legacy `StoreProfile` branding |
| `tenants` | `LEGACY_COMPATIBILITY` / `CONSOLIDATION_CANDIDATE` | 10 | 663 | 3 | 1 | 1 | `accounts` | `core` | — | — | White-label multi-tenant schema; `TenantMiddleware` unregistered; referenced by `SPECTACULAR_SETTINGS` |
| `customers` | `REQUIRED_BUT_INCOMPLETE` | 8 | 58 | 0 | 1 | 0 | `core` | — | — | — | Scaffold for future CRM segments/tags/preferences |
| `content` | `REQUIRED_BUT_INCOMPLETE` | 8 | 58 | 0 | 1 | 0 | `core` | — | — | — | Scaffold for future CMS banners, pages, SEO |
| `notifications` | `REQUIRED_BUT_INCOMPLETE` | 8 | 58 | 0 | 1 | 0 | `core` | — | — | — | Reserved for `SPA-13` notification & communication infrastructure |
| `integrations` | `REQUIRED_BUT_INCOMPLETE` | 8 | 58 | 0 | 1 | 0 | `core` | — | — | — | Reserved for `SPA-14` carrier & third-party ERP adapters |

## 2. Notable Circular / Tight Coupling Edges (for BCA-4 Awareness)

- **`core` ↔ `tenants`:** `core/middleware.py:6` imports `tenants.models`. Moving or removing `tenants` requires resolving `core/middleware.py` and `config/settings.py:395` (`TenantStatusEnum`) first.
- **`accounts` ↔ `vendors` ↔ `media_assets`:** `accounts` imports `media_assets` & `vendors`; `media_assets` imports `accounts`, `vendors`, `warehouses`, `orders` (because `profile_store_media.py` & `document_evidence.py` act as integration orchestrators). Cleanest target in BCA-4 is keeping pure `media_assets` core independent of `orders`/`vendors`/`warehouses`!
- **`orders` ↔ `checkout` ↔ `payments` ↔ `shipping`:** Normal transactional e-commerce coupling, but large `marketplace_services.py` files (`1,100+` LOC) should be split into focused modules (e.g., conversion, lifecycle, cancellation).
- **`store` ↔ `catalog`:** `StoreConfig.save()` imports `catalog.pricing` & `catalog.models` to lock active prices on tax/currency changes — intentional data-integrity protection (do **not** break).
- **`vendors` ↔ `warehouses`:** Mutual imports for ownership verification and store profile validation (`validate_country_code`, `validate_postal_code`).

## 3. Stray / Non-App Directories

| Path | Contents | Classification |
| --- | --- | --- |
| `brands/` | `lam1.jpg` (1 stray image) | `SAFE_REMOVAL_CANDIDATE` (after confirming image is not needed) |
| `docs/vendor-management/` | empty directory | `SAFE_REMOVAL_CANDIDATE` |
| `sql/` | 11 `mv1f*.sql` provisioning scripts | `LEGACY_COMPATIBILITY` / Ops reference (keep under `deployment/sql/`) |
