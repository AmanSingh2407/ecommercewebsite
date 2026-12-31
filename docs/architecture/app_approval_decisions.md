# BCA-3 · Approval-Required Decisions & Decommissioning Plans

> Every item below requires explicit written management/technical approval **before** any code, schema, migration, or media deletion occurs.

## 1. Decision A — `tenants` App Retirement (`RETIRE_AFTER_APPROVAL`)
- **Evidence:** `0` rows in all 3 tables (`tenants_tenant`, `tenants_domain`, `tenants_storesettings`), `TenantMiddleware` unregistered, dead import of removed `accounts.models.Membership` in `tenants/views.py:10-13`.
- **Staged Decommissioning Plan (if approved):**
  1. Confirm with product/leadership that white-label multi-tenant SaaS hosting is **not** required on this codebase (single marketplace with multi-vendor `vendors.Vendor`).
  2. Export/verify zero rows in all environments (staging/prod).
  3. Remove `TenantMiddleware` reference (`core/middleware.py`), `TenantStatusEnum` (`config/settings.py:395`), `/api/v1/tenants/` (`config/urls.py:116`), and regenerate OpenAPI schema.
  4. Leave historical `tenants/0001_initial.py` intact until a separate table-drop migration is approved; back up DB before dropping tables.
- **Rollback:** Restore `tenants` entry in `INSTALLED_APPS`/`urls.py` from version control and retain DB backup.

## 2. Decision B — `brands/lam1.jpg` Removal (`RETIRE_AFTER_APPROVAL`)
- **Evidence:** `0` code/test/fixture references; `SELECT count(*) FROM catalog_brand WHERE logo LIKE '%lam1%';` → **`0`** in `ecom_db`.
- **Action needed:** Business owner confirms `lam1.jpg` is disposable → move to backup & delete `brands/`.

## 3. Decision C — Django Built-In `/admin/` Access Policy (`RESTRICT`)
- **Evidence:** Primary administration uses custom REST APIs (`171` ops). Built-in `/admin/` exposes raw model edits (7 active `admin.py` files) that bypass service-layer invariants/auditing on models lacking DB triggers.
- **Recommended Action:** Keep `django.contrib.admin` installed (zero breakage) while restricting `/admin/` at Nginx/env level (`DJANGO_ADMIN_ENABLED=False` in public production; VPN/IP allowlist for maintenance).

## 4. Decision D — `store.StoreProfile` & Legacy Single-Store Mode
- **Evidence:** `store_storeprofile=1` and `store_storeconfig=1` in `ecom_db`. `StoreConfig` **MUST remain**.
- **Action needed:** Confirm whether single-store (`vendor_mode='single_vendor'`) remains a supported white-label offering. If multi-vendor-only, schedule a formal deprecation notice for `/api/v1/store/profile/` while preserving `StoreConfig`.

## 5. Decision E — Root Postman Collections Retirement
- **Blocker:** `MindManthan_Full_API_Postman_Collection.json` has `163` unique operations and `MindManthan_Auth_Postman_Collection.json` has `18` unique Auth operations absent from `docs/frontend/`.
- **Prerequisite:** Create modular Customer, Auth, and Master Catalog Postman collections under `docs/frontend/` before archiving the two root collections.

## 6. Decision F — `core/security/private_storage.py` Retirement
- **Blocker:** Active dependency in `vendors/owner_services.py` and legacy `ReturnEvidence` reads (`media_asset_id IS NULL`).
- **Prerequisite:** Resolve `SPA-12A` (`M05`, `M06`, `M09`), cut over KYC/bank upload routes to `vendors/media_integration.py`, and execute approved legacy byte reconciliation.

## 7. Decision G — Proceed to `BCA-4` (Code Organization)
- Authorize extracting `core/serializers.py:StrictInputSerializer` (12 duplicates), `media_assets/http.py` (2 duplicates), and incrementally splitting oversized modules (`catalog`, `orders`, `cart`, `checkout`, `shipping`, `media_assets/processing.py:process_quarantined_asset`).
