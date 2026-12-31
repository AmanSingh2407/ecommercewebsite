# BCA-1 · Complete Backend Architecture Audit

> **Audit Mode:** Strictly read-only. Zero application source files, migrations, database schemas, Docker images, feature flags, or Git history were modified.  
> **Baseline:** `SPA-12A` through `SPA-12G` workspace source code (`411` OpenAPI paths, `535` unique operations, `130` seller-only operations, `0` duplicate operation IDs). Running `ecom_backend` Docker image is intentionally not assumed to match workspace code.  
> **Source Limitation:** The original standalone Company Multi-Vendor Marketplace Requirements document is not stored inside `D:\ecommerce-platform\backend`; alignment checks use existing approved `docs/architecture/` and `docs/frontend/` artifacts without inventing requirements.

## 1. High-Level Inventory Snapshot

| Metric | Verified Count | Evidence / Notes |
| --- | :---: | --- |
| Total `INSTALLED_APPS` | **31** | 7 `django.contrib.*`, 3 third-party (`rest_framework`, `drf_spectacular`, `rest_framework_simplejwt.token_blacklist`), **21** local apps |
| Local Django apps | **21** | `accounts`, `authorization`, `cart`, `catalog`, `checkout`, `content`, `core`, `customers`, `integrations`, `inventory`, `media_assets`, `notifications`, `orders`, `payments`, `promotions`, `reports`, `shipping`, `store`, `tenants`, `vendors`, `warehouses` |
| Stray non-app top-level dirs | **1** | `brands/` (contains single stray file `lam1.jpg`) |
| Concrete models | **88** | `orders` (20), `catalog` (16), `vendors` (9), `payments` (9), `shipping` (7), `authorization` (4), `cart` (4), `checkout` (3), `inventory` (3), `promotions` (3), `tenants` (3), `accounts` (2), `media_assets` (2), `store` (2), `warehouses` (1); 6 apps have 0 models |
| Python source files (excl. `venv`/caches) | **459** | **564** total non-skipped workspace files |
| OpenAPI paths / unique ops | **411 / 535** | `130` seller-only + `171` admin/RBAC/platform + `234` shared/customer/public (`0` duplicate op IDs; `0` warnings) |
| Management commands | **5** | `authorization/seed_rbac`, `cart/expire_guest_carts`, `inventory/expire_stock_reservations`, `media_assets/cleanup_orphan_media`, `payments/process_payment_events` |
| `signals.py` files | **0** | Explicit service-layer orchestration (strong positive architectural trait) |
| Active Django `admin.py` / stubs | **7 / 12** | Active: `accounts`, `authorization`, `cart`, `catalog`, `inventory`, `payments`, `store` |
| `print()` / `TODO`/`FIXME`/`HACK` in app code | **0 / 0** | Clean across all maintained app packages |

## 2. Current Architectural Strengths

- **Explicit service-layer design:** Zero hidden `signals.py` side effects; transactional state transitions, row locking, and audit trails are explicit in service modules.
- **PostgreSQL-enforced integrity:** Rich CHECK constraints, partial unique indexes, and append-only/ownership triggers (`vendors`, `warehouses`, `orders`, `media_assets`, `accounts`).
- **Strong security baseline:** Custom JWT (`15m` access / `7d` rotating blacklisted refresh), custom dynamic RBAC (`127` permissions in source), unaffiliated admin checks (no superuser bypass on marketplace admin routes), fail-closed feature flags, and `REVOKE EXECUTE ... FROM PUBLIC` on triggers.
- **Clean OpenAPI contract:** `411` paths, `535` unique operations, `0` duplicate operation IDs, `0` validation warnings.

## 3. Overlapping & Legacy Architecture Findings

| Overlap Pair | Classification | Source of Truth & Evidence |
| --- | --- | --- |
| `store` vs. `vendors` | Intentional separation + legacy branding | `store.StoreConfig` is actively imported by `cart`, `catalog`, `checkout`, `shipping` for platform currency/tax/mode (`REQUIRED`). `store.StoreProfile` is legacy single-store branding; `vendors.Vendor` is the multi-vendor storefront identity. Do **not** remove `store`. |
| `tenants` vs. `vendors` | Legacy SaaS / white-label layer | `tenants` has 3 models (`Tenant`, `Domain`, `StoreSettings`) and `TenantStatusEnum` in `config/settings.py`. `core/middleware.py:TenantMiddleware` is **not registered** in `MIDDLEWARE`. Requires explicit business decision before any decommissioning plan (`HIGH` risk). |
| `customers` vs. `accounts` | Future placeholder (no duplication yet) | `accounts` owns auth/identity/addresses; `customers` is an empty 58-line scaffold (`0` models, `0` migrations) reserved for CRM/segments/tags (`REQUIRED_BUT_INCOMPLETE`). |
| `catalog` legacy pricing vs. `VendorOfferPrice` | Legacy compatibility + shared master | `ProductPrice` coexists with `VendorOfferPrice` & `VendorOfferBulkPriceTier`; both are locked together inside `store.StoreConfig.save()`. Preserve until catalog decommissioning is approved. |
| Legacy single-store vs. marketplace (`cart`, `checkout`, `orders`, `payments`, `shipping`, `inventory`) | Intentional scope isolation | `order_scope='LEGACY'` vs `'MARKETPLACE'` cleanly isolates existing single-store flows from multi-vendor parent/suborder flows. Not redundant while legacy endpoints remain active. |
| `core/security/private_storage.py` vs. `media_assets/storage.py` | Legacy compatibility + new foundation | Existing `vendors/owner_services.py` and legacy `ReturnEvidence` rows (`media_asset_id IS NULL`) still depend on `core.security.private_storage`. Both must coexist until `SPA-12A M09` migration is approved. |
| `reports` vs. seller analytics | Shared module | `reports` hosts seller analytics (`vendor_analytics_*.py`); zero models; actively used. |
| `notifications` / `integrations` / `content` | Future domain placeholders | Each is 58 lines, `0` models, `0` migrations. Protected for `SPA-13` (notifications), `SPA-14` (carrier integrations), and CMS/SEO (`content`). |
| Django built-in admin vs. custom REST Admin APIs | Separate maintenance surface | Primary admin architecture is custom REST (`171` admin/RBAC/platform ops). `django.contrib.admin` is still installed and mounted at `/admin/` with 7 active `admin.py` registrations. Do not remove without explicit operational sign-off. |

## 4. Secure Media Integration Gaps (SPA-12A–12G)

- **KYC & Bank APIs (`vendors/owner_services.py`):** Existing upload routes still write legacy `object_ref` via `core.security.private_storage`. New `vendors/media_integration.py` services (`attach_kyc_document_via_media_assets`, `attach_bank_evidence_via_media_assets`) are tested and trigger-protected, awaiting live cutover once `M05`/`M06` are provisioned.
- **Return Evidence (`orders/return_evidence_services.py`):** Dual-mode reads (`media_asset` + legacy `object_ref`) and `scan_bytes_fail_closed()` are in place; legacy `attach_return_evidence()` remains active for compatibility.
- **Warehouse Documents (`M11`):** Policy-blocked read-only capability endpoint only; zero mandatory document types invented.
- **Review Images (`M04`):** Model, triggers, and 5 REST endpoints complete; quota defaults to `0` (fail-closed `503`).
- **Stale `SCANNING` recovery & real infrastructure:** No automated stale-claim reaper yet; production S3/R2 (`M05`) and real ClamAV/GuardDuty (`M06`) remain deferred.

## 5. Custom Admin & Built-In Admin Architecture

- **Custom REST Admin / Super Admin:** `171` explicit operations spanning `admin/vendors/`, `admin/offers/`, `admin/inventory/`, `admin/orders/marketplace/`, `admin/payments/marketplace/`, `admin/shipments/`, `admin/returns/`, `admin/invoices/`, `admin/reviews/`, `admin/promotions/marketplace/`, plus shared platform/staff/RBAC routes. Unaffiliated granular RBAC strictly denies `is_superuser=True` bypass on marketplace admin routes.
- **Django Built-In Admin (`/admin/`):** Installed via `django.contrib.admin`, registered in `config/urls.py`, active in 7 `admin.py` files (`accounts`, `authorization`, `cart`, `catalog`, `inventory`, `payments`, `store`). No automated workflow or REST API depends on it. Restriction/removal is a **HIGH-risk optional phase** requiring explicit stakeholder approval.

## 6. Dependency, Configuration & Packaging Findings

- **CRITICAL Packaging Drift:** `requirements.txt` (29 lines) is **outdated** compared to `requirements.lock` (39 lines, used by `Dockerfile`) — missing `gunicorn`, `cryptography`, `cffi`, `pycparser`, `reportlab`, and `font-roboto`.
- **Single-source-of-truth recommendation:** Consolidate to `requirements.in` + `requirements.lock` (and deprecate or regenerate `requirements.txt`).
- **Environment & Postman duplication:** Root holds legacy `MindManthan_Full_API_Postman_Collection.json` (309 KB) and `MindManthan_Auth_Postman_Collection.json` (26 KB) alongside 22 current modular collections under `docs/frontend/`.
