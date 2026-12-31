# BCA-1 · Code Quality, Security & Performance Audit Report

> Read-only findings supported by live workspace inspection (`459` Python files). No code, settings, or queries were altered.

## 1. Code Quality Findings

### Largest Source Files (Top Decomposition Candidates)
| File | LOC | Primary Issue |
| --- | :---: | --- |
| `catalog/tests.py` | 3,202 | Monolithic test file — split by domain (`tests_products`, `tests_pricing`, etc.) |
| `catalog/views.py` | 1,628 | Mixes categories, brands, products, variants, prices, tax rates |
| `catalog/models.py` | 1,601 | 16 models across master catalog, pricing & `VendorOffer` |
| `catalog/serializers.py` | 1,455 | Overloaded serializer module |
| `cart/services.py` | 1,427 | Cart + wishlist + summary builders in one file |
| `shipping/models.py` | 1,298 | Shipping rules + shipments + events |
| `inventory/services.py` | 1,261 | Legacy + reservation + bulk stock checks |
| `checkout/marketplace_services.py` | 1,166 | Planning + reservation + expiration |
| `orders/marketplace_services.py` | 1,159 | Conversion + lifecycle + payment capture hooks |
| `orders/marketplace_views.py` | 1,072 | Customer + vendor + admin views combined |
| `shipping/fulfillment_views.py` | 1,040 | Multiple actor surfaces combined |

### Longest Functions (Complexity Hotspots)
- `media_assets/processing.py:351 process_quarantined_asset` (**336 LOC**) — split into claim/validate/sanitize-promote phases.
- `orders/marketplace_services.py:300 convert_checkout_to_order` (**286 LOC**) — extract snapshot/reservation-handoff helpers.
- `checkout/marketplace_services.py:683 reserve_marketplace_checkout` (**232 LOC**) & `289 _plan_checkout` (**209 LOC**).
- `cart/services.py:516 _build_cart_summary_dict` (**221 LOC**) & `739 _build_wishlist_dict` (**197 LOC**).
- `media_assets/profile_store_media.py:398 process_and_validate_image_upload` (**164 LOC**).

### Confirmed Duplication & Hygiene Issues
- **12× duplicated `_Strict*InputSerializer`** across 9 apps (`cart`, `catalog`, `checkout`, `inventory`, `orders`, `payments`, `promotions`, `shipping`, `vendors`).
- **2× duplicated `_media_error_response()` & `_streaming_image_response()`** (`accounts/views.py:393,400` and `vendors/store_profile_views.py:39,46`).
- **Two inconsistent API error envelopes:** `{"code": "UPPER_SNAKE", "detail": "..."}` vs. `{"error_code": "lower_snake", "detail": "..."}`.
- **Clean hygiene:** `0` `print()` statements in production apps; `0` `TODO`/`FIXME`/`HACK`/`XXX` comments.
- **Recommended Tooling (do NOT install in BCA-1):** Add **`ruff`** alone (replaces Flake8 + isort + pyupgrade + basic formatting) in `BCA-5` once approved — avoid overlapping linters/formatters.

## 2. Security Audit Findings

| Severity | Finding | Location / Evidence | Recommendation |
| --- | --- | --- | --- |
| **HIGH** | Dependency manifest drift (`requirements.txt` missing `cryptography`, `gunicorn`, `reportlab`, `font-roboto`, `cffi`, `pycparser`) | `requirements.txt` (29 lines) vs `requirements.lock` (39 lines) | Standardize on `requirements.in` + `requirements.lock` in `BCA-3` |
| **HIGH** | Production HTTP hardening headers absent (`SECURE_HSTS_SECONDS`, `SECURE_SSL_REDIRECT`, `SECURE_CONTENT_TYPE_NOSNIFF`, structured `LOGGING`) | `config/settings.py` | Add explicit prod-gated security headers & sanitized JSON logging in `BCA-5` |
| **MEDIUM** | Legacy KYC/bank upload routes (`vendors/owner_services.py`) not yet cut over to `MediaAsset` integration | `vendors/owner_services.py` | Keep `core.security.private_storage` until `M05`/`M06` + `M09` migration approved |
| **MEDIUM** | `django-cors-headers` not configured (relies solely on Nginx same-origin proxy) | `config/settings.py` | Document same-origin requirement or configure strict allowlist if multi-origin FE needed |
| **LOW** | `TenantMiddleware` exists but is unregistered in `MIDDLEWARE` | `core/middleware.py` vs `config/settings.py` | Clarify `tenants` retirement decision (`BCA-3`) |
| **LOW** | Stray `test_auth.html` at repo root | `backend/test_auth.html` (gated by `DEBUG and DEV_AUTH_ENABLED`) | Confirm `.dockerignore` exclusion & keep dev-only |
| **INFO** | Positive controls confirmed | `SimpleJWT` (`15m`/`7d`, rotate + blacklist), `REVOKE EXECUTE FROM PUBLIC` on triggers, non-root `appuser` in `Dockerfile`, `backend_safe` query-stripped Nginx logs, unaffiliated admin checks (no superuser bypass on marketplace admin routes), fail-closed feature flags | Preserve strictly in all refactoring phases |

## 3. Performance & Query Optimization Audit

- **Confirmed positive baseline:** `53` source files already use `select_related`, `prefetch_related`, or explicit pagination.
- **Optimization candidates for `BCA-5` (do not change during `BCA-1`):**
  - `accounts/serializers.py:UserProfileSerializer.get_profile_picture`: triggers a lazy FK query on `profile_picture_asset` unless `ProfileView.get_object()` calls `select_related("profile_picture_asset")`.
  - `accounts/serializers.py:UserProfileSerializer.get_roles` + JWT issuance: verify `get_user_roles(obj)` isn't evaluated repeatedly per request/list.
  - `vendors/store_profile_services.py:_serialize_vendor_profile`: runs an extra `VendorKYC.objects.filter(...).exists()` query on every profile read; acceptable for single-object reads, avoid in directory list loops.
  - `orders/marketplace_views.py` / `catalog/views.py`: audit `get_queryset()` (`catalog/views.py:852` is 160 LOC!) for redundant counts/joins and confirm bounded pagination on all list endpoints.
  - `store/models.py:StoreConfig.save()`: acquires exclusive advisory/table locks on active prices — **intentional financial/tax integrity guard**, do **not** weaken.
  - Unlinked `SCANNING` / `QUARANTINED` media rows: add scheduled reconciliation job once `M05`/`M06`/`M07` infrastructure is approved.
