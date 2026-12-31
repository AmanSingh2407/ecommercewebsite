# SPA-12G · Sensitive Documents, Review Images & Return Evidence Integration — Completion Report

> **Status:** Complete and verified in disposable PostgreSQL 16 + isolated temporary storage.  
> **Testing Distinction:** All malware scan verdicts (`CLEAN`, `INFECTED`, `UNSCANNED`, `ERROR`) used a **test-only simulated double (`_SimScanner`)** inside `media_assets/tests_document_evidence.py`. Real object storage (`M05`) and real ClamAV / GuardDuty (`M06`) remain deferred; runtime uploads **fail closed with HTTP `503`**.  
> **Persistent Environment:** `ecom_db`, `ecom_backend`, `ecom_nginx`, existing evidence, legacy storage references, and all marketplace feature flags remain **completely unchanged**.

## 1. Existing Integration Gap Matrix

| Domain | Existing Model & Storage | Existing Auth / Perms | Gap Identified | SPA-12G Action |
| --- | --- | --- | --- | --- |
| **Vendor KYC Documents** | `VendorDocument` (`object_ref` in `core.security.private_storage`, `SensitiveSchemaOnly`, `digest`, `state`) | Vendor `OWNER`; Admin `vendors.review_kyc` / `verify_document` / `reveal_kyc` | No `MediaAsset` FK link or centralized `MediaAuditEvent` trail | Added nullable `media_asset` FK + PG trigger enforcing ownership, `PRIVATE`/`CLEAN`, `READY`/`CLEAN`, `sanitized=FALSE`, matching `digest`/`byte_size`; added `vendors/media_integration.py` |
| **Bank Verification Evidence** | `VendorBankAccount` (`evidence_ref`, encrypted bank fields, `SensitiveSchemaOnly`, `BankState`) | Vendor `OWNER`; Admin `vendors.verify_bank` / `reveal_bank` | No `MediaAsset` FK for supporting bank proof | Added nullable `evidence_media_asset` FK + PG trigger (`BANK_DOCUMENT`, `sanitized=FALSE`); never auto-verifies bank account or exposes sensitive data |
| **Warehouse Documents** | `Warehouse` (encrypted contact/address, `SensitiveSchemaOnly`, `WarehouseState`) | Vendor `OWNER`; Admin `warehouses.approve` / `reveal_contact` / `reveal_address` | `M11` unresolved (no approved doc categories or approval blockers) | No speculative schema or invented doc types; added read-only `GET /api/v1/vendors/warehouses/{warehouse_id}/documents/` returning `policy_blocked: true` |
| **Product Review Images** | `ProductReview` (immutable via `review_guard()`, verified-purchase DB trigger, `ReviewModerationHistory`) | Review author (`IsActiveCustomer`); Seller `OWNER` read/reply only; Admin `reviews.admin.*` | No review image model; `M02`/`M03`/`M04`/`M10` unresolved | Added `ReviewImage` model (`removed_at`/`removed_by` soft-detach, no hard delete) + PG trigger enforcing author ownership & `sanitized=TRUE`; `M04` quota fail-closed (`0` → `503`); published-only public stream |
| **Return & Refund Evidence** | `ReturnEvidence` (`object_ref`, `media_type`, `byte_size`, `core.security.private_storage`) | Customer owner; Admin `orders.return.inspect` / `orders.return.evidence.view` | No `MediaAsset` FK link, unbounded scanner call in `attach_return_evidence()`, no vendor metadata helper | Added nullable `media_asset` FK + PG trigger (`RETURN_EVIDENCE`, `sanitized=FALSE`, matching `byte_size`/`media_type`); wrapped `scanner.scan_bytes()` in `scan_bytes_fail_closed()`; added dual-mode `get_return_evidence()` + vendor suborder metadata helper |

## 2. Security Readiness Review Findings

- **Pre-commit public exposure (`SPA-12E` Defect #2):** Zero bytes are written to `MediaStorageZone.PUBLIC` in SPA-12G; all 5 domains use `visibility=PRIVATE` and `storage_zone=CLEAN`.
- **Scanner timeout & resource exhaustion:** `orders/return_evidence_services.py` now routes existing malware scan calls through SPA-12E's `scan_bytes_fail_closed()` (`_MAX_CONCURRENT_SCANS = 4`, bounded timeout, `scanner_busy` fail-closed).
- **Resource-specific permissions preserved:** `media.private.view` NEVER grants standalone access to KYC, bank, warehouse, or return evidence; callers must also hold domain review/verify permissions **and** explicit reveal permissions (`vendors.reveal_kyc`, `vendors.reveal_bank`) when `require_admin_reveal=True`.
- **No superuser / vendor-affiliated admin / `STAFF` bypass.**
- **Stale `SCANNING` claims & compensation:** Unlinked rows stay unreachable inside private `0o700` storage; automated stale-claim reconciliation remains deferred ops work.
- **Confirmed defect fixed during verification:** `WarehouseDocumentsCapabilityView` initially referenced a nonexistent `self.require_membership()` helper; updated to use `IsActiveVendorOwner` and `request._vendor_membership` matching `VendorStoreProfileView`.

## 3. Files Created & Modified

- **Created:**
  - `vendors/migrations/0009_document_bank_media_assets.py`
  - `orders/migrations/0008_review_images_and_return_media.py`
  - `media_assets/document_evidence.py`
  - `vendors/media_integration.py`
  - `orders/review_image_services.py`
  - `media_assets/tests_document_evidence.py`
  - `docs/architecture/media_evidence_integration.md`
- **Modified:**
  - `config/settings.py` (6 policy-neutral settings: review image limits, `M04` quota default `0`, `M11` flag default `False`)
  - `vendors/models.py` (`VendorDocument.media_asset`, `VendorBankAccount.evidence_media_asset`)
  - `orders/review_models.py` (`ReviewImage`)
  - `orders/return_models.py` (`ReturnEvidence.media_asset`)
  - `orders/return_evidence_services.py` (`scan_bytes_fail_closed()`, dual-mode read, `attach_return_evidence_media_asset()`, `list_vendor_suborder_return_evidence_metadata()`)
  - `orders/review_serializers.py`, `orders/review_views.py`, `orders/review_urls.py`
  - `warehouses/views.py`, `warehouses/urls.py`
  - `schema.yml` (`411` paths, `535` unique operations, `0` dup IDs, `0` warnings)
  - `docs/frontend/seller_panel_api_index.md`, `super_admin_panel_api_index.md`, `api_index.md`, `FRONTEND_INTEGRATION.md`, `seller_warehouses_api.md`, `seller_reviews_api.md`
  - `docs/frontend/seller_warehouses.postman_collection.json`, `docs/frontend/seller_reviews.postman_collection.json`

## 4. Domain Integration Status

- **KYC integration:** Foundation & service complete (original PDF/image bytes preserved, `sanitized=False`, never auto-approved, dual-perm + `vendors.reveal_kyc`, legacy `object_ref` untouched). Runtime upload gated by `VENDOR_SENSITIVE_WRITES_ENABLED`, `M05`, `M06`.
- **Bank evidence integration:** Foundation & service complete (`sanitized=False`, never marks `BankState.VERIFIED`, zero sensitive fields returned, dual-perm + `vendors.reveal_bank`). No external bank verification provider added.
- **Warehouse document integration:** Policy-blocked (`M11` unresolved). Read-only capability endpoint added (`GET /api/v1/vendors/warehouses/{warehouse_id}/documents/`); zero mandatory document types or approval blockers invented.
- **Review image integration:** Models, triggers, services, and 5 REST operations complete (`ReviewImage`, sanitized EXIF-stripped raster, Scan #1 + Scan #2, author-only writes, seller writes denied, published-only public stream, soft-detach retention). Runtime upload fails closed (`503`) pending `M02`/`M03`/`M04`/`M05`/`M06`.
- **Return evidence integration:** Hardened existing flow (`scan_bytes_fail_closed`), dual-mode legacy + `MediaAsset` retrieval with fail-closed `MediaAuditEvent`, original bytes preserved (`sanitized=False`), vendor suborder read-only metadata helper added. No auto-approval/refunds added.

## 5. Legacy Compatibility Strategy

- `VendorDocument.media_asset`, `VendorBankAccount.evidence_media_asset`, and `ReturnEvidence.media_asset` are all **nullable**.
- Legacy rows (`media_asset_id IS NULL`) continue reading from `core.security.private_storage`; new `MediaAsset`-backed rows read from `media_assets` `CLEAN` zone.
- Zero bulk migration, zero legacy reference deletions, zero duplicate byte storage.

## 6. Model Associations & Migrations

- `vendors/migrations/0009_document_bank_media_assets.py`
- `orders/migrations/0008_review_images_and_return_media.py`
- Both verified strictly in disposable PostgreSQL 16 (NOT applied to `ecom_db`).

## 7. Database Integrity Controls

- 4 new PostgreSQL triggers (**all with `REVOKE EXECUTE FROM PUBLIC`**):
  1. `vendors_document_media_asset_guard_trg` (`VENDOR`, `KYC_DOCUMENT`, `PRIVATE`, `CLEAN`, `READY`, `CLEAN`, `sanitized=FALSE`, matching `digest` & `byte_size`, immutable once set)
  2. `vendors_bank_media_asset_guard_trg` (`VENDOR`, `BANK_DOCUMENT`, `PRIVATE`, `CLEAN`, `READY`, `CLEAN`, `sanitized=FALSE`, immutable once set)
  3. `orders_review_image_guard_trg` (author == `order.customer_id`, `USER`, `REVIEW_IMAGE`, `PRIVATE`, `CLEAN`, `READY`, `CLEAN`, `sanitized=TRUE`, blocks `DELETE`, immutable after soft-detach)
  4. `orders_return_evidence_media_guard_trg` (`RETURN_EVIDENCE`, `PRIVATE`, `CLEAN`, `READY`, `CLEAN`, `sanitized=FALSE`, matching `byte_size` & `media_type`, immutable once set)
- **Database-enforced:** FK `PROTECT`, trigger invariants, immutability, retention (`no DELETE`), `review_image_removal_pair` check constraint.
- **Service-enforced:** byte-size limits, magic-byte validation, EXIF stripping (review images), Scan #1/Scan #2, bounded timeouts, dual-perm + reveal checks, `M04` quota, `M11` capability gate, moderation publication gate, mandatory audit events.

## 8. Final New API Endpoints

| Method | Path | Auth | Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendors/warehouses/{warehouse_id}/documents/` | Active vendor `OWNER` | Policy-blocked `M11` capabilities (`STAFF` `403`, cross-vendor `404`) |
| `GET` | `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/` | Review author (`IsActiveCustomer`) | List author's attached review images (`MARKETPLACE_REVIEWS_ENABLED`) |
| `POST` | `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/` | Review author | Multipart `file` upload (`503` unconfigured / `M04` quota `0`) |
| `DELETE` | `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/{image_id}/` | Review author | Soft-detach only (row & bytes retained per `M07`) |
| `GET` | `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/{image_id}/content/` | Review author | Authorized stream (`private, no-store`, `nosniff`, `CSP`) |
| `GET` | `/api/v1/catalog/marketplace/products/{product_id}/reviews/{review_id}/images/{image_id}/content/` | Public (gated) | Strictly `PUBLISHED` reviews only (`PUBLIC_CATALOG` + `REVIEWS` flags) |

*(Existing KYC, bank, warehouse, review, and return evidence endpoints preserved without breaking changes or duplicates.)*

## 9. Authorization, Retention & Audit Controls

- Sensitive document reads fail closed if `MediaAuditEvent` creation fails.
- Audit events record only sanitized keys (`purpose`, `visibility`, `reason_code[:64]`) — zero PAN/GST/bank numbers, raw bytes, credentials, signed URLs, paths, or filenames.
- No permanent deletion of KYC, bank, warehouse, review, or return evidence (`M07` unresolved).

## 10. Verification Results (Disposable PostgreSQL 16 + Temp Storage)

- `manage.py check`: `System check identified no issues (0 silenced).` (`EXIT=0`)
- `manage.py makemigrations --check --dry-run`: `No changes detected` (`EXIT=0`)
- `manage.py spectacular --file schema.yml --validate --fail-on-warn`: **`EXIT=0`** (0 warnings)
- **`OPENAPI_PATHS=411`**, **`OPENAPI_OPS=535`**, **`UNIQUE_OPS=535`**, **`SELLER_OPS=130`**, **`DUP_OP_IDS=0`** (`+5` paths, `+6` ops, `+1` seller op)
- `DiscoverRunner` (`VENDOR= postgresql`, `NAME= spa12g_test`, `PORT= 64607`): **`Ran 40 tests in 45.338s — OK`** (`EXIT=0`):
  - `media_assets.tests`: 4/4
  - `media_assets.tests_storage`: 4/4
  - `media_assets.tests_processing`: 4/4
  - `media_assets.tests_access`: 3/3
  - `media_assets.tests_profile_store_media`: 4/4
  - `media_assets.tests_document_evidence`: 5/5 (incl. trigger & `REVOKE PUBLIC EXECUTE` ACL checks)
  - `accounts.tests_profile_picture`: 3/3
  - `vendors.tests_store_profile`: 3/3
  - `orders.tests_marketplace_reviews`: 5/5
  - `orders.tests_return_services`: 5/5
- Postman parity vs `schema.yml`:
  - `seller_warehouses.postman_collection.json`: **`11/11`** (`unmatched=[]`)
  - `seller_reviews.postman_collection.json`: **`22/22`** (`unmatched=[]`)
- Cleanup: `REMOVED=spa12g-pg-057db38b`, `LEFTOVER=`.

## 11. Completed, Partial & Policy-Blocked Summary

- **Completed (with test-only scanner double):** Additive `MediaAsset` links, 4 PostgreSQL triggers (all `PUBLIC EXECUTE` revoked), original-byte KYC/bank/return ingestion & dual-permission/reveal enforcement, hardened `scan_bytes_fail_closed()` in returns, review image model/APIs/moderation gate, OpenAPI & Postman parity.
- **Policy-Blocked:** Warehouse document types (`M11`), review image quotas (`M04`), retention/disposal durations (`M07`), signed URL TTL (`M08`), vendor `STAFF` delegation (`M13`), allowed formats/sizes (`M02`/`M03`).
- **Infrastructure-Deferred:** Production S3/R2 storage (`M05`), real ClamAV / GuardDuty malware scanner (`M06`), legacy byte migration (`M09`), CDN/signed delivery.

## 12. Persistent Environment Confirmation

- `ecom_db`, `ecom_backend`, `ecom_nginx`, existing evidence, legacy storage references, feature flags (`MARKETPLACE_*_ENABLED=False`), and Git history remain **unchanged**. Stopped after **SPA-12G** as requested.
