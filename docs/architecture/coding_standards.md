# BCA-4A · Professional Backend Coding Standards

> Grounded directly in the MindManthan Django/DRF/PostgreSQL architecture (`21` local apps, `88` concrete models, `535` unique API operations). Apply consistently to all new code and incremental `BCA-4B`–`BCA-4H` refactors.

## 1. Layer Responsibilities (Use Only Layers Justified by Domain Complexity)

| Layer | Owns | Must NOT Contain |
| --- | --- | --- |
| **Models** (`models.py` / `models/`) | Entities, FKs (`PROTECT` for financial/audit/media rows), CHECK/unique constraints, indexes, entity-level `clean()` | HTTP handling, external API calls, cross-domain workflow orchestration |
| **Services** (`services.py` / `*_services.py`) | Mutations, state transitions, `transaction.atomic()`, `select_for_update()` (lock parent row without nullable outer joins!), idempotency, audit appends | DRF `Request`/`Response` objects, hardcoded secrets/unapproved policies |
| **Selectors** (when read complexity warrants) | Reusable complex read queries, `select_related`/`prefetch_related`, aggregations, public projections | Database writes, side effects |
| **Serializers** (`serializers.py` / `*_serializers.py`) | Request validation, strict allowlists (`core.serializers.StrictDictInputSerializer`), response contracts | Multi-step business mutations or raw SQL |
| **Views** (`views.py` / `*_views.py`) | Auth/permission classes, throttling, serializer orchestration, service invocation, HTTP responses (`media_assets.http`) | Business rules, direct ORM state mutations, unguarded `open()` |
| **Permissions** (`permissions.py` / `*_permissions.py`) | RBAC checks, active `VendorMembership`, ownership, unaffiliated admin (no superuser bypass on marketplace admin routes) | Mutation side effects |
| **Exceptions** | Domain-specific typed exceptions with stable `code` and HTTP status mapping | Bare `except Exception: pass` |
| **Integrations** | External gateway/storage/AV/carrier adapters with explicit timeouts and fail-closed errors | Direct DB commits inside network calls |

*Avoid empty modules, unnecessary generic repositories, and `signals.py` side effects (project currently has `0` `signals.py` files — preserve this clarity!).*

## 2. Shared Utility Rules
- **Strict request allowlisting:** Use `core.serializers.StrictDictInputSerializer` for new JSON write serializers returning `{"unexpected_fields": [...]}`. Legacy `cart.serializers.StrictInputSerializer` (`Mapping` + per-field dict) remains intentionally separate.
- **Media HTTP responses:** Use `media_assets.http.media_error_response()` and `streaming_image_response()`. Callers **must** complete auth, ownership, RBAC, and DB eligibility checks before invoking them.
- **No `utils.py` dumping ground:** Name shared modules by clear responsibility (`core/serializers.py`, `media_assets/http.py`).

## 3. Error Envelope Convention (Do Not Break Existing Routes)
- Existing **Seller/Onboarding/Vendor/Account Media** routes use `{"code": "UPPER_SNAKE", "detail": "..."}` (optional `"blockers"`).
- Existing **Marketplace** routes (`orders`, `shipping`, `promotions`, `reviews`, `invoices`, `returns`, `payments`) use `{"error_code": "lower_snake", "detail": "..."}`.
- **Rule:** Freeze existing route envelopes; never alter them silently. Standardize only on newly versioned APIs (`v2`).

## 4. Import Ordering & Type Annotations
1. `from __future__ import annotations` (when used)
2. Standard library imports (sorted)
3. Third-party imports (`django`, `rest_framework`, `drf_spectacular`, etc.)
4. Local app imports (`core`, domain apps, relative imports)
- Type-annotate public service signatures, return dataclasses/DTOs, and new shared helpers.

## 5. PostgreSQL & Security Invariants
- Never combine `select_for_update()` with `select_related()` on nullable FKs (`NotSupportedError` on PostgreSQL); lock the parent row alone or pass `of=("self",)`.
- Wrap expected `IntegrityError` assertions inside `with transaction.atomic():` in Django `TestCase`.
- All new PostgreSQL trigger functions must run `REVOKE EXECUTE ON FUNCTION ... FROM PUBLIC;`.
- Never log raw document bytes, PAN/GST/bank numbers, tokens, signed URLs, filesystem paths, or client filenames.
- Never hardcode unresolved `SPA-12A` / `SPA-4A` policies or enable marketplace feature flags in source defaults.
