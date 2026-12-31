# MindManthan — Seller & Super Admin Consolidated API Gap Report

> **Verified Baseline:** `backend/schema.yml` — **398 paths / 515 unique operations / 0 warnings** (`121` seller-only + `171` explicit admin/RBAC/platform + `223` customer/public/shared).  
> **Scope Note:** Standalone original frontend requirement documents are not present inside `D:\ecommerce-platform\backend`; coverage reflects the live Django codebase, `schema.yml`, SPA-1 through SPA-11, and `SPA-4A`. Do not interpret this report as claiming 100% coverage of external unseen specs.

## 1. Status Matrix — Seller & Super Admin

| Domain | Seller Status | Admin / Super Admin Status | Primary Blocker / Limitation |
| --- | --- | --- | --- |
| Auth & Personal Account (`accounts`) | `IMPLEMENTED` | `IMPLEMENTED` | External SMTP/SMS/Google credentials |
| Staff & Dynamic RBAC (`accounts/staff`, `authorization`) | `IMPLEMENTED` (`/vendors/members/`) | `IMPLEMENTED` (`17` ops) | Seller `STAFF` delegation policy pending |
| Multi-Tenant & Store Settings (`tenants`, `store`) | `NOT_APPLICABLE` | `IMPLEMENTED` (`20` ops) | Only `tenants/` is strictly `is_superuser=True`-exclusive |
| Vendor Onboarding & Agreements (`vendors`) | `IMPLEMENTED_FEATURE_GATED` | `IMPLEMENTED_FEATURE_GATED` | `VENDOR_DEFAULT_COMMISSION_RATE`, `VENDOR_SENSITIVE_WRITES_ENABLED` |
| KYC, Documents & Bank Verification (`vendors`) | `INFRASTRUCTURE_BLOCKED` | `PARTIALLY_IMPLEMENTED` | Private storage, AV scanner, bank verification provider (`503`) |
| Warehouses (`warehouses`) | `PARTIALLY_IMPLEMENTED` | `IMPLEMENTED_FEATURE_GATED` | Encrypted writes gated by `VENDOR_SENSITIVE_WRITES_ENABLED` |
| Master Catalog & Vendor Offers (`catalog`) | `IMPLEMENTED` (`22` ops) | `IMPLEMENTED` (`8` ops) | No seller master-product creation (shared master catalog) |
| Inventory (`inventory`) | `IMPLEMENTED` (`11` ops) | `IMPLEMENTED` (`6` ops) | Reservations read-only |
| Marketplace Orders & Customers (`orders`) | `IMPLEMENTED_FEATURE_GATED` | `IMPLEMENTED` (`8` mkt + `9` legacy) | 4-flag chain on seller routes |
| Shipments & Fulfillment (`shipping`) | `PARTIALLY_IMPLEMENTED` | `PARTIALLY_IMPLEMENTED` | Manual AWB only; `DELIVERED` fails closed without carrier webhooks |
| Customer Marketplace Payments (`payments`) | `NOT_APPLICABLE` | `IMPLEMENTED` *(stale container `404`)* | **Not seller payouts.** Running `ecom_backend` (`2026-12-26`) lacks MV-1F.12C routes |
| Legacy Payments, Refunds & COD (`payments`) | `NOT_APPLICABLE` | `PARTIALLY_IMPLEMENTED` (`21` ops) | `PAYMENTS_ONLINE_ENABLED=False`, `PAYMENTS_REFUNDS_ENABLED=False` |
| Returns, Pickups & Inspection (`orders`) | `PARTIALLY_IMPLEMENTED` (read-only) | `PARTIALLY_IMPLEMENTED` (`25` ops) | Evidence upload blocked; refund execution disabled |
| GST Invoices (`orders`) | `PARTIALLY_IMPLEMENTED` (drafts) | `PARTIALLY_IMPLEMENTED` (drafts) | Legal GST issuance `POLICY_BLOCKED` (SPA-4A T01–T05) |
| Analytics & Dashboard (`reports`) | `IMPLEMENTED_FEATURE_GATED` | `MISSING` *(no dedicated admin analytics API)* | No profit/payout metrics until SPA-4B–4E |
| Reviews & Moderation (`orders`) | `PARTIALLY_IMPLEMENTED` | `IMPLEMENTED_FEATURE_GATED` | Review media uploads `INFRASTRUCTURE_BLOCKED` |
| Store Profile (`vendors`) | `PARTIALLY_IMPLEMENTED` | `NOT_APPLICABLE` | Logo/banner uploads `INFRASTRUCTURE_BLOCKED` |
| Notification Preferences (`vendors`) | `PARTIALLY_IMPLEMENTED` | `NOT_APPLICABLE` | Delivery dispatch & `notifications` inbox `MISSING` |
| Coupons & Promotions (`promotions`) | `PARTIALLY_IMPLEMENTED` | `PARTIALLY_IMPLEMENTED` | Checkout application/stacking/redemption confirmation `POLICY_BLOCKED` |
| Personal Profile Picture (`vendors` + `accounts`) | `INFRASTRUCTURE_BLOCKED` | `NOT_APPLICABLE` | Read-only metadata only; `POST`/`DELETE` absent (`405`) |
| **Commissions, Ledger, Settlements & Payouts (SPA-4B–4E)** | **`POLICY_BLOCKED`** | **`POLICY_BLOCKED` / `MISSING`** | **Zero payout or settlement APIs exist** pending `SPA-4A` sign-off |
| CMS / Notifications Inbox / External Integrations | `MISSING` | `MISSING` | `notifications/` & `integrations/` are placeholder index stubs |

## 2. Confirmed `GET /api/v1/admin/payments/marketplace/` HTML 404 Finding

- **Workspace & `schema.yml`:** Registered in `payments/marketplace_urls.py` and `config/urls.py:142`; Django `resolve("/api/v1/admin/payments/marketplace/")` succeeds (`AdminMarketplacePaymentListView`). Missing trailing slash returns `Resolver404`.
- **Feature Flags:** **None** (intentionally gate-independent).
- **Permissions:** Requires explicit `payments.marketplace.view` on a **non-superuser, non-vendor** admin account (`is_superuser=True` returns `403`).
- **Confirmed Root Cause:** The locally running `ecom_backend` Docker container uses an older `backend-backend` image (`2026-12-26T12:22:40Z`) without `/app/payments/marketplace_urls.py` or the `config/urls.py` registration → Django returns HTML `404`.
- **Scope Clarification:** Represents **customer-to-platform payment transactions**, **never** seller payouts. Dedicated Super Admin payout APIs do **not** exist yet.
