# BCA-1 · Safe Removal Candidate Matrix

> **Audit Only:** Nothing listed below has been deleted or moved. Every removal requires explicit approval matching its risk tier.

## 1. LOW RISK — Disposable Artifacts, Empty Files & Confirmed Unused Imports

| Path | Type | Reason / Evidence | DB / API / FE Impact | Verification & Rollback |
| --- | --- | --- | --- | --- |
| `db.sqlite3` | Stray 0-byte file | Empty unused artifact (PostgreSQL is active DB) | None | Delete after confirmation; recreate never needed |
| `mv7l_ddl.log`, `mv7l_final.log`, `mv7l_mig.log` | Temp log files | Past isolated verification logs at root (`1–6 KB`) | None | Archive or delete; zero runtime references |
| `mv6e_local.py`, `mv7l_isolated.py` | Temp test scripts | Hardcode ephemeral ports `62254` / `62349` and roles (`mv6e`, `mv7l`) | None | Delete/archive under `scripts/archive/` after confirming no CI reference |
| `sample-invoice-draft.pdf` | Generated artifact | One-off draft PDF (`26,668` bytes) at root | None | Delete safely |
| `docs/vendor-management/` | Empty directory | Zero files inside | None | Remove empty dir |
| `core/permissions.py`, `core/utils.py` | Empty `.py` placeholders | `0` bytes; check imports before removal | None | Verify zero imports, delete in BCA-2 |
| `brands/lam1.jpg` + `brands/` | Stray non-app folder | Not in `INSTALLED_APPS`; holds 1 image | None (verify not referenced in fixtures) | Confirm non-use, then remove |
| Confirmed unused imports | Dead imports | e.g., `accounts/models.py:1` (`uuid`), `accounts/serializers.py:12-13` (`UserRoleAssignment`, `assign_role_to_user`, `remove_role_from_user`), `accounts/views.py:65` (`Role`), `authorization/views.py:11-12` (`RolePermission`, `HasDynamicPermission`, `HasAnyRole`), `core/middleware.py:2` (`urlsplit`), `content/models.py:2`, `customers/models.py:2`, `integrations/models.py:2`, `notifications/models.py:2` | None | Remove via approved Ruff check in BCA-2 + run targeted tests |

*(Note: AST reported `178` raw candidates, mostly false positives from `from __future__ import annotations` — manual/Ruff verification required before removing any import!)*

## 2. MEDIUM RISK — Stale / Overlapping Tooling & Duplicate Helpers

| Path | Type | Reason / Evidence | Impact & Replacement | Risk / Approval |
| --- | --- | --- | --- | --- |
| `requirements.txt` (29 lines) | Stale dep file | Missing `gunicorn`, `cryptography`, `cffi`, `pycparser`, `reportlab`, `font-roboto`; `Dockerfile` uses `requirements.lock` (39 lines) | Standardize on `requirements.in` + `requirements.lock` | **MEDIUM** — confirm external CI/devs don't read `requirements.txt` |
| `test_auth.html` | Dev-only HTML | Served only when `DEBUG and DEV_AUTH_ENABLED` (`config/urls.py`) | Move to `docs/` or gate/remove for production cleanliness | **MEDIUM** — confirm local OAuth dev testing workflow |
| `MindManthan_Full_API_Postman_Collection.json` (309 KB), `MindManthan_Auth_Postman_Collection.json` (26 KB) | Outdated Postman | Superseded by 22 modular collections in `docs/frontend/` | Archive to `docs/frontend/archive/` once FE confirms | **MEDIUM** — confirm FE doesn't import root collections |
| 12× `_Strict*InputSerializer` duplicates | Duplicate class | Identical allowlist pattern duplicated in `cart`, `catalog`, `checkout`, `inventory`, `orders`, `payments`, `promotions`, `shipping`, `vendors` | Consolidate to `core/serializers.py` (`StrictInputSerializer`) in BCA-4 | **MEDIUM** — requires updating imports + schema check |
| 2× `_media_error_response` / `_streaming_image_response` | Duplicate helpers | Exact duplicates in `accounts/views.py:393,400` and `vendors/store_profile_views.py:39,46` | Extract shared helper into `media_assets/http.py` in BCA-4 | **MEDIUM** — zero API contract change |
| 12× stub `admin.py` files (3 lines each) | Empty stubs | `checkout`, `content`, `customers`, `integrations`, `notifications`, `orders`, `promotions`, `reports`, `shipping`, `tenants`, `vendors`, `warehouses` | Safe only if Django admin policy approves cleanup | **MEDIUM** |

## 3. HIGH RISK — Do NOT Remove Without Separate Approved Plan

| Path | Reason | DB / Migration / API Impact | Required Action |
| --- | --- | --- | --- |
| `tenants` app + `core/middleware.py` | Unregistered middleware, white-label multi-tenant tables (`Tenant`, `Domain`, `StoreSettings`), `TenantStatusEnum` in `settings.py` | 3 DB tables, `/api/v1/tenants/` endpoints, OpenAPI enum | Separate architecture decision + table decommissioning migration if retired |
| `store.StoreProfile` | Legacy single-store branding (`store.StoreConfig` **MUST STAY**) | DB table + `/api/v1/store/profile/` endpoints | Keep until single-store deprecation approved |
| `django.contrib.admin` + 7 active `admin.py` files | Installed core app, `/admin/` mounted | Admin URL routes, internal maintenance | Keep or restrict to internal network until custom admin parity signed off |
| `core/security/private_storage.py` | Required by `vendors/owner_services.py` and legacy `ReturnEvidence` rows | KYC, bank, return evidence downloads | Keep until `SPA-12A M09` migration completes |
| `content`, `customers`, `integrations`, `notifications` | Protected placeholders for `SPA-13`, `SPA-14`, CMS, CRM | Mounted in `config/urls.py`, `INSTALLED_APPS` | **PROTECT — do NOT remove** |
