# MindManthan Seller Panel — Final Consolidated Gap Report (SPA-10)

> **Audit Mode:** Read-only source inspection against `backend/schema.yml`, registered URLconfs, permissions, services, `config/settings.py`, `docs/frontend/`, and `docs/architecture/`.  
> **Scope Limitation:** Original standalone frontend requirement specs are not checked into `D:\ecommerce-platform\backend`; feature coverage is audited against the approved SPA-1 through SPA-9 contracts, `SPA-4A`, `FRONTEND_INTEGRATION.md`, and live backend modules.  
> **OpenAPI Baseline:** **398 paths / 515 unique operations / 0 warnings** (**121 seller-only operations** + 3 shared `/api/v1/accounts/profile/` ops + 27 `/api/v1/admin/vendors/` ops + 1 public storefront op).

---

## 1. Status Legend

- `IMPLEMENTED` — Active endpoints exist without marketplace rollout flag blocking.
- `IMPLEMENTED_FEATURE_GATED` — Implemented and verified behind default-`False` marketplace feature flags.
- `PARTIALLY_IMPLEMENTED` — Core subset exists; explicit capabilities remain deferred or read-only.
- `INFRASTRUCTURE_BLOCKED` — Requires unconfigured storage, AV scanning, image sanitization, email/SMS, or carrier infrastructure.
- `POLICY_BLOCKED` — Requires written management/legal/tax/finance approval before safe implementation.
- `MISSING` — Not implemented.
- `NOT_APPLICABLE` — Owned by Admin/Platform rather than Seller Panel.

---

## 2. Complete Seller Panel Feature Coverage Matrix

| Feature / Page | Django App | Endpoints / Ops | Auth / Role | Feature Flag(s) | Status | Doc / Postman | Key Limitations |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Seller Registration & Auth (JWT, Google, 2FA OTP, Password) | `accounts` | `/api/v1/accounts/*` (27 ops total; 3 on `profile/`) | `AllowAny` / `IsAuthenticated` | `SMS_GATEWAY_CONFIGURED`, SMTP, `GOOGLE_CLIENT_ID` | `PARTIALLY_IMPLEMENTED` | `FRONTEND_INTEGRATION.md` | Real SMS/email/Google credentials external; personal auth works |
| Vendor Onboarding, Agreements & Identity Profile | `vendors` | `/api/v1/vendors/` (`register/`, `me/`, `onboarding-progress/`, `eligibility/`, `agreements/*`) | `IsEligibleAuthenticatedUser` / `IsActiveVendorOwner` / `IsActiveVendorMember` | `VENDOR_DEFAULT_COMMISSION_RATE`, `VENDOR_SENSITIVE_WRITES_ENABLED` | `IMPLEMENTED_FEATURE_GATED` | *Missing* | Commission policy fails closed when env unset |
| Vendor KYC, Documents & Bank Account | `vendors` | `/api/v1/vendors/kyc/*` (part of 28 ops) | `IsActiveVendorOwner` | `VENDOR_SENSITIVE_WRITES_ENABLED`, `VENDOR_CRYPTO_ENABLED`, private storage + AV | `INFRASTRUCTURE_BLOCKED` | *Missing* | Production encryption/KMS, private storage, and AV scanner unconfigured |
| Vendor Staff Management | `vendors` | `/api/v1/vendors/members/*` (3 ops) | `IsActiveVendorOwner` | None | `IMPLEMENTED` | *Missing* | Staff accounts can be added/revoked, but RBAC delegation on seller APIs is not yet approved |
| Seller Authorization & RBAC | `authorization` + `vendors` | Internal (`has_permission`, `IsActiveVendorOwner`, `IsActiveVendorMember`) | Server-derived `VendorMembership` | None | `PARTIALLY_IMPLEMENTED` | *Missing* | No approved granular seller STAFF permission delegation yet (`OWNER`-only on operational APIs) |
| Vendor Warehouses | `warehouses` | `/api/v1/vendors/warehouses/` (10 ops) | `IsActiveVendorOwner` | `VENDOR_SENSITIVE_WRITES_ENABLED` for encrypted writes | `PARTIALLY_IMPLEMENTED` | *Missing* | Warehouse CRUD exists; encrypted persistence gated off; no dedicated frontend doc |
| Master Product & Variant Creation (Seller) | `catalog` | *No seller master-product creation route* | N/A | N/A | `NOT_APPLICABLE` | — | Marketplace uses shared master catalog; sellers browse masters and manage `VendorOffer`s |
| Vendor Offer & Offer Pricing Management | `catalog` | `/api/v1/vendor/offers/` (22 ops) | `IsActiveVendorOwner` | None on vendor routes | `IMPLEMENTED` | *Missing* | Lacks dedicated frontend guide & Postman collection; public catalog gated by `MARKETPLACE_PUBLIC_CATALOG_ENABLED` |
| Vendor Inventory Management | `inventory` | `/api/v1/vendor/inventory/` (11 ops) | `IsActiveVendorOwner` | None on vendor routes | `IMPLEMENTED` | *Missing* | Lacks dedicated frontend guide & Postman collection |
| Seller Orders (SPA-1) | `orders` | `/api/v1/vendor/orders/` (6 ops) | `IsActiveVendorOwner` | 4-flag orders chain | `IMPLEMENTED_FEATURE_GATED` | `seller_order_management_api.md` + Postman (14/14 ✓) | Marketplace fulfillment transitions rely on shipment/policy gates |
| Shipping & Fulfillment | `shipping` | `/api/v1/vendor/shipments/` (8 ops) | `IsActiveVendorOwner` | 7-flag chain (`SHIPPING` + `FULFILLMENT`) | `PARTIALLY_IMPLEMENTED` | *Missing* | Manual AWB/tracking only; trusted carrier webhook/delivery verification fail-closed; lacks frontend doc |
| Returns & Refunds (Seller View) | `orders` / `payments` | `/api/v1/vendor/returns/` (5 read-only ops) | `IsActiveVendorOwner` (`orders.return.view`) | `MARKETPLACE_RETURNS_ENABLED` | `PARTIALLY_IMPLEMENTED` | *Missing* | Read-only for sellers; seller approval/refund execution `POLICY_BLOCKED` & `PAYMENTS_REFUNDS_ENABLED=False` |
| GST Draft Invoices | `orders` | `/api/v1/vendor/invoices/` (4 ops) | `IsActiveVendorOwner` | `INVOICES` + `GST` + orders chain | `PARTIALLY_IMPLEMENTED` | *Missing* | Non-statutory draft PDFs only; legal invoice issuance `POLICY_BLOCKED` (SPA-4A T01–T05) |
| Seller Customers (SPA-2) | `orders` | `/api/v1/vendor/customers/` (3 ops) | `IsActiveVendorOwner` | 4-flag orders chain | `IMPLEMENTED_FEATURE_GATED` | `seller_customer_management_api.md` + Postman (4/4 ✓) | Order-derived seller customer summaries only |
| Seller Analytics & Dashboard (SPA-3) | `reports` | `/api/v1/vendor/analytics/` (7 ops) | `IsActiveVendorOwner` | 4-flag orders chain (`returns/` + `RETURNS`) | `IMPLEMENTED_FEATURE_GATED` | `seller_analytics_api.md` + Postman (11/11 ✓) | No profit/net-payout/settlement metrics until SPA-4B–4E |
| Commission (SPA-4B) | *Planned* | None | — | — | `POLICY_BLOCKED` | `finance_policy_questions.md` (C01–C11) | Pending management approval |
| Financial Ledger (SPA-4C) | *Planned* | None | — | — | `POLICY_BLOCKED` | `finance_policy_questions.md` (F01–F11) | Pending management approval |
| Settlement (SPA-4D) | *Planned* | None | — | — | `POLICY_BLOCKED` | `finance_policy_questions.md` (S01–S08) | Pending management approval |
| Payouts (SPA-4E) | *Planned* | None | — | — | `POLICY_BLOCKED` | `finance_policy_questions.md` (P01–P09) | Pending management approval |
| Ratings & Reviews (SPA-5) | `orders` | `/api/v1/vendor/reviews/` (5 ops) | `IsActiveVendorOwner` | `MARKETPLACE_REVIEWS_ENABLED` | `PARTIALLY_IMPLEMENTED` | `seller_reviews_api.md` + Postman (17/17 ✓) | Review media uploads deferred (`INFRASTRUCTURE_BLOCKED`); `OWNER`-only |
| Store Profile (SPA-6) | `vendors` | `/api/v1/vendor/store-profile/` (2 ops) | `IsActiveVendorOwner` | None (public store route gated by `PUBLIC_CATALOG`) | `PARTIALLY_IMPLEMENTED` | `seller_store_profile_api.md` + Postman (3/3 ✓) | Logo/banner uploads deferred (`INFRASTRUCTURE_BLOCKED`) |
| Notification Preferences (SPA-7) | `vendors` | `/api/v1/vendor/notification-preferences/` (2 ops) | `IsActiveVendorOwner` | None | `PARTIALLY_IMPLEMENTED` | `seller_notification_preferences_api.md` + Postman (2/2 ✓) | Storage only; delivery dispatch (`EMAIL`/`SMS`) and `IN_APP`/`PUSH`/`WHATSAPP` unimplemented |
| Discounts & Coupons (SPA-8) | `promotions` | `/api/v1/vendor/coupons/` (7 ops) | `IsActiveVendorOwner` | All 8 flags (incl. `PROMOTIONS`) | `PARTIALLY_IMPLEMENTED` | `seller_coupons_api.md` + Postman (7/7 ✓) | Checkout application, stacking, `FREE_SHIPPING`, `first_order_only`, and redemption confirmation `POLICY_BLOCKED` |
| Personal Account Profile | `accounts` | `/api/v1/accounts/profile/` (3 ops: `GET`, `PUT`, `PATCH`) | `IsAuthenticated` | None | `IMPLEMENTED` | `FRONTEND_INTEGRATION.md` + SPA-9 Postman (2/2 ✓) | Read-only `profile_picture` metadata embedded |
| Personal Profile Picture (SPA-9) | `vendors` + `accounts` | `/api/v1/vendor/profile-picture/` (1 `GET` op) | `IsActiveVendorMember` (`OWNER` & `STAFF`) | None | `INFRASTRUCTURE_BLOCKED` | `seller_profile_picture_api.md` + Postman (2/2 ✓) | Metadata/capabilities only; `POST`/`DELETE` intentionally absent (`405`) |
| Notifications Inbox / History | `notifications` | Placeholder index only | — | — | `MISSING` | None | App contains `NotificationsIndexView` stub only |
| External Integrations | `integrations` | Placeholder index only | — | — | `MISSING` | None | App contains `IntegrationsIndexView` stub only |

---

## 3. Confirmed Documentation & Contract Inconsistencies

1. **Outdated root guide:** `FRONTEND_INTEGRATION.md` still cites `231 operations across 146 paths` (actual `schema.yml`: **398 paths / 515 unique operations**) and states Returns are unimplemented (read-only/admin routes now exist behind `MARKETPLACE_RETURNS_ENABLED`).
2. **Missing frontend docs & Postman collections (7 active modules):**
   - `/api/v1/vendors/` (28 ops — onboarding, KYC, bank, agreements, members)
   - `/api/v1/vendors/warehouses/` (10 ops)
   - `/api/v1/vendor/offers/` (22 ops)
   - `/api/v1/vendor/inventory/` (11 ops)
   - `/api/v1/vendor/shipments/` (8 ops)
   - `/api/v1/vendor/returns/` (5 ops)
   - `/api/v1/vendor/invoices/` (4 ops)
3. **Inconsistent error response schemas:** `vendors/` (`code` uppercase) vs. marketplace modules (`error_code` lowercase snake_case).
4. **Inconsistent URL prefixing:** Plural `/api/v1/vendors/` (onboarding/warehouses) vs. singular `/api/v1/vendor/` (operational Seller Panel modules).
5. **Inconsistent update verbs:** `accounts/profile/` supports `PUT` and `PATCH`; newer seller endpoints strictly accept `PATCH`.
6. **Postman parity:** All **8** existing Postman collections in `docs/frontend/` passed exact parity (`UNMATCHED=0`).

---

## 4. Grouped Cross-Module Dependencies

| Shared Dependency | Blocked / Affected Modules | Recommended Centralized Solution |
| --- | --- | --- |
| **1. Secure Media Storage, Malware Scanning & Image Sanitization** | SPA-9 (avatars), SPA-6 (store logo/banner), SPA-5 (review media), KYC docs, return evidence | Provision external private/public object storage + CDN, ClamAV/managed AV engine (`AV_SCANNER_ENABLED=True`), and Pillow EXIF-stripping re-encoder |
| **2. Notification & Communication Providers** | SPA-7 (delivery), OTP/2FA SMS, transactional email, alerts | Configure SMTP/transactional email provider, SMS adapter (`SMS_GATEWAY_CONFIGURED`), async task queue, and `notifications` in-app inbox |
| **3. Trusted Carrier / Logistics Integration** | Shipments (`shipping`), reverse pickups (`orders`), delivery verification | Integrate approved courier API + signed webhooks for verified delivery/RTO evidence |
| **4. Financial, Tax & Promotion Policy Sign-Off (`SPA-4A`)** | SPA-4B–4E, SPA-8 (checkout coupons/stacking/tax), legal GST invoices, paid cancellations & refunds | Obtain written management/tax/legal decisions for C01–C11, F01–F11, S01–S08, T01–T05, P01–P09 |
| **5. Seller Staff RBAC Delegation Policy** | Orders, Customers, Analytics, Reviews, Store Profile, Coupons, Offers, Inventory, Warehouses | Approve granular `OWNER` vs. `STAFF` permission matrix before enabling non-owner mutations |

---

## 5. Prioritized Remaining Implementation Roadmap

1. **Priority 1 — Documentation Parity (Zero Code Risk):** Author frontend guides & Postman collections for existing `/api/v1/vendors/`, `/warehouses/`, `/vendor/offers/`, `/vendor/inventory/`, `/vendor/shipments/`, `/vendor/returns/`, and `/vendor/invoices/`; update `FRONTEND_INTEGRATION.md` counts.
2. **Priority 2 — Shared Media Pipeline:** Provision object storage + AV + sanitization once; unblock KYC docs, SPA-9 avatars, SPA-6 logo/banner, and SPA-5 review media together.
3. **Priority 3 — Communications & Notifications:** Wire email/SMS adapters, background worker, and `notifications` in-app feed respecting SPA-7 preferences.
4. **Priority 4 — Management Policy Sign-Off → SPA-4B–4E + Coupon/Invoice/Return Completion:** Implement commission, ledger, settlement, payouts, legal GST invoicing, checkout coupon redemption, and refund orchestration only after written approval.
5. **Priority 5 — Carrier Integration & Staff Delegation:** Wire verified delivery webhooks and approved `STAFF` RBAC permissions.
6. **Priority 6 — Final Verification Gate:** Execute full 391+ PostgreSQL regression suite, concurrency tests, restricted-role DB security audit, and load/penetration testing before staging/production approval.

---

## 6. Final Testing Requirements (Deferred)

- Full PostgreSQL 16.16 regression suite (all apps + newly added SPA-5–SPA-9 tests).
- End-to-end marketplace flow with all dev feature flags enabled (catalog → cart → checkout → order → payment → shipment → review → return → draft invoice → coupon preview).
- Restricted PostgreSQL role (`ecom_runtime` / `ecom_audit_writer` / `ecom_migration`) grant verification covering new migrations (`vendors.0005–0007`, `orders.0005–0007`, `promotions.0001`).
- Media upload security, malware quarantine, and atomic rollback tests once storage/AV are provisioned.
- Financial reconciliation & concurrency tests once SPA-4B–4E are implemented.
