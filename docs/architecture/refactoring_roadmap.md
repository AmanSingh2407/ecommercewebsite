# BCA-1 · Professional Refactoring Roadmap (`BCA-2` – `BCA-6`)

> Phased, risk-isolated plan. Each phase requires explicit approval before execution. Pending features (`SPA-12H`, `SPA-13`, `SPA-14`, `SPA-4B–4E`, GST/legal, returns/coupons/STAFF policies) remain strictly protected.

## Phase Summary

| Phase | Goal | Risk | Key Approvals Required |
| --- | --- | :---: | --- |
| **BCA-2** | Safe cleanup of disposable artifacts, empty files & verified unused imports | `LOW` | Approve exact deletion list (`db.sqlite3`, `mv7l_*.log`, `mv6e_local.py`, `mv7l_isolated.py`, `sample-invoice-draft.pdf`, `brands/lam1.jpg`, empty placeholders) |
| **BCA-3** | Consolidation of stale tooling, Postman archives & overlap decisions (`tenants`, `store.StoreProfile`, Django admin) | `MEDIUM–HIGH` | Stakeholder sign-off on `requirements.txt` deprecation, legacy Postman archive, `tenants` status, and Django admin access policy |
| **BCA-4** | Professional code organization & duplicate helper extraction | `MEDIUM` | Approve `core/serializers.py` (`StrictInputSerializer`), `media_assets/http.py`, and decomposition of `catalog`, `orders`, `cart`, `checkout`, `shipping` |
| **BCA-5** | Quality tooling (`ruff`), prod security headers, sanitized logging & targeted query optimization | `MEDIUM` | Approve adding `ruff` dev dependency, HSTS/CSP/logging config, and `select_related` tweaks |
| **BCA-6** | Full compatibility verification (checks, migration graph, targeted PG suite, OpenAPI, Postman parity) | `LOW` | Approve final cleanup completion report before resuming `SPA-12H` / `SPA-4` / `SPA-13` / `SPA-14` |

## Detailed Phase Plans

### BCA-2 — Safe Cleanup (`LOW RISK`)
- **Scope:** Remove `db.sqlite3`, `mv7l_ddl.log`, `mv7l_final.log`, `mv7l_mig.log`, `mv6e_local.py`, `mv7l_isolated.py`, `sample-invoice-draft.pdf`, `docs/vendor-management/`, confirmed-unused `core/permissions.py` & `core/utils.py`, stray `brands/lam1.jpg` (once confirmed unused), and manually verified dead imports (e.g., `accounts/models.py:1`, `accounts/serializers.py:12-13`, `accounts/views.py:65`, `authorization/views.py:11-12`, `core/middleware.py:2`).
- **Verification:** `manage.py check`, `makemigrations --check --dry-run`, targeted tests on touched apps.
- **Rollback:** Standard version-control restore (no DB/migration changes).

### BCA-3 — Application & Artifact Consolidation (`MEDIUM–HIGH RISK`)
- **Scope:**
  - Retire stale `requirements.txt` in favor of `requirements.in` + `requirements.lock`.
  - Archive root `MindManthan_Full_API_Postman_Collection.json` and `MindManthan_Auth_Postman_Collection.json` to `docs/frontend/archive/`.
  - Move `sql/` scripts and `test_auth.html` under `deployment/` / `docs/` (keeping `config/urls.py` reference aligned).
  - **Separate decision gate (NO auto-removal):** `tenants` retirement/decommissioning migration plan, `store.StoreProfile` deprecation, and Django built-in `/admin/` restriction/removal.
- **Verification:** Docker build dry-run check using `requirements.lock`, `manage.py check`, OpenAPI diff = `0`.
- **Rollback:** Restore archived files; database decommissioning (if ever approved) uses dedicated reversible migrations + backup.

### BCA-4 — Professional Code Organization (`MEDIUM RISK`)
- **Scope:**
  - Extract `core/serializers.py:StrictInputSerializer` to replace 12 duplicate `_Strict*InputSerializer` definitions.
  - Extract `media_assets/http.py` (`media_error_response`, `streaming_image_response`) to eliminate duplication in `accounts/views.py` and `vendors/store_profile_views.py`.
  - Incrementally decompose oversized modules (re-exporting all models/public symbols for 100% backward compatibility): `catalog/{views,models,serializers}`, `orders/{marketplace_services,marketplace_views}`, `cart/services.py`, `checkout/marketplace_services.py`, `media_assets/processing.py:process_quarantined_asset`.
  - Keep simple apps flat; zero model/migration changes; zero API contract changes.
- **Verification:** OpenAPI byte-level/structural parity (`411` paths / `535` ops / `0` warnings), targeted PG suites per refactored app.
- **Rollback:** Revert module split per app (isolated PR-sized steps).

### BCA-5 — Quality, Performance & Security Hardening (`MEDIUM RISK`)
- **Scope:**
  - Add `ruff` configuration (`pyproject.toml`) as single linter/formatter (no overlapping Black/Flake8/isort).
  - Add production-gated `SECURE_HSTS_SECONDS`, `SECURE_CONTENT_TYPE_NOSNIFF`, `SECURE_REFERRER_POLICY`, and structured non-PII `LOGGING` config in `config/settings.py`.
  - Optimize confirmed read paths (`ProfileView.get_object()` `select_related("profile_picture_asset")`, review `catalog/views.py:get_queryset()`).
  - Do **not** alter `StoreConfig.save()` integrity locks, RBAC checks, or feature flags.
- **Verification:** `manage.py check --deploy` (with prod env), `ruff check`, targeted PG query/security tests.

### BCA-6 — Compatibility Verification (`LOW RISK`)
- **Scope:** Full `manage.py check`, `makemigrations --check --dry-run`, migration graph acyclicity verification, targeted PostgreSQL 16 verification suite, OpenAPI validation (`--fail-on-warn`), Postman parity across all 22 modular collections, link validation, and final BCA completion report.
- **Exit Gate:** Zero regressions, zero security weakenings, zero unapproved policy changes; hand back to pending SPA development (`SPA-12H`, `SPA-4B–4E`, `SPA-13`, `SPA-14`).
