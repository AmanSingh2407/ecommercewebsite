# SPA-12A · Shared Secure Media Infrastructure Architecture

> **Status:** Proposed architecture only — **no models, migrations, APIs, Docker changes, or cloud resources implemented.**  
> **Baseline:** `75/75` migrations applied, `123` RBAC permissions, `16` system roles, `398` OpenAPI paths / `515` unique operations, all marketplace feature flags `False`.  
> **Scope Warning:** Do **not** create a Django app named `media` — `backend/media/` is already Django's local `MEDIA_ROOT`.

---

## 1. Existing Infrastructure Audit

| Component | Existing Location | Current Capability | Confirmed Gap / Limitation |
| --- | --- | --- | --- |
| Public file storage | `config/settings.py:215`, `config/urls.py:159-160`, `docker/nginx.conf:19-22` | Local `MEDIA_ROOT` (`backend_media_volume`), served by Django in `DEBUG` and by Nginx `/media/` | Unvalidated public path; no CDN; no AV scanning; no signed URLs |
| Legacy `ImageField`s | `catalog/models.py` (category, brand, product), `store/models.py` (logo, favicon), `tenants/models.py` (logo) | Basic Django `ImageField` uploads | Bypasses `core/security/` pipeline; no EXIF stripping, no quarantine, no orphan cleanup |
| Private storage abstraction | `core/security/private_storage.py` | `PrivateStorageBackend` ABC, `quarantine` / `clean` zones, opaque refs, `LocalPrivateStorageBackend` (dev-only) | `PRIVATE_STORAGE_BACKEND=""`, no S3/S3-compatible adapter implemented |
| Content validation | `core/security/file_validation.py` | Magic-byte checks (PDF, JPEG, PNG), MIME/extension consistency, Pillow `13.0.0` decode + `25_000_000` px bomb guard, basic PDF active-content regex | No WebP support, no EXIF/metadata stripping, no image re-encoding/resizing |
| Malware scanning | `core/security/malware.py` | `MalwareScanner` ABC + fail-closed `DisabledMalwareScanner` (`ScanStatus.UNSCANNED`) | `AV_SCANNER_ENABLED=False`; no ClamAV or cloud scanner adapter installed |
| Private KYC uploads | `vendors/owner_services.py:109-140`, `vendors/document_services.py` | Uses `private_storage` + `malware` + `file_validation`, cleans up on rollback | Blocked by unset `PRIVATE_STORAGE_BACKEND` & `AV_SCANNER_ENABLED=False`; no warehouse document flow |
| Return evidence | `orders/return_evidence_services.py` | Uses `private_storage` + `malware` + `file_validation`, promotes only on `CLEAN`, discards on failure | Blocked by same storage/AV gap; streams raw bytes rather than short-lived signed URLs |
| Seller profile picture (SPA-9) | `accounts/profile_picture_services.py`, `vendors/profile_picture_views.py` | Read-only capability metadata (`ACCOUNT`-scoped) | `POST`/`DELETE` intentionally absent (`405`) |
| Store branding (SPA-6) | `vendors/store_profile_services.py` | Reports `logo_upload_enabled=false`, `banner_upload_enabled=false` | No media reference fields on `vendors.Vendor` |
| Review media (SPA-5) | `orders/review_models.py` | Text/rating reviews only | Media attachments deferred |
| Nginx & Docker | `docker/nginx.conf`, `docker-compose.yml` | `client_max_body_size 15M`, `backend_media_volume` mounted RW in backend / RO in nginx | No dedicated private volume, no AV sidecar container, no object-storage env wiring |

---

## 2. Media Requirements Matrix (9 Categories)

| Media Category | Classification | Owner / Scope | Authorized Readers | Validation (Proposed) | Retention Status |
| --- | --- | --- | --- | --- | --- |
| Customer & seller profile pictures | **Public** *(or authenticated-public — see M01)* | `accounts.User` (`ACCOUNT`) | Authenticated / storefront per policy | JPEG/PNG/WebP, re-encoded, EXIF stripped | Open policy (`M07`) |
| Seller store logo & banner | **Public** | `vendors.Vendor` (`VENDOR`) | Public storefront when vendor `ACTIVE` | JPEG/PNG/WebP, aspect/size limits, re-encoded | Open policy (`M07`) |
| Product & variant images | **Public** | Platform catalog (`catalog.Product`) | Public catalog | JPEG/PNG/WebP, thumbnails/variants | Open policy (`M07`) |
| Category & brand images | **Public** | Platform catalog (`catalog`) | Public catalog | JPEG/PNG/WebP, re-encoded | Open policy (`M07`) |
| Vendor KYC documents | **Private** | `vendors.VendorKYC` (`VENDOR`) | Vendor `OWNER` + admin w/ `vendors.review_kyc`/`vendors.reveal_kyc` | PDF/JPEG/PNG, strict quarantine + AV | Open legal policy (`M07`) |
| Bank verification documents | **Private** | `vendors.VendorBankAccount` (`VENDOR`) | Vendor `OWNER` + admin w/ `vendors.verify_bank`/`vendors.reveal_bank` | PDF/JPEG/PNG, strict quarantine + AV | Open legal policy (`M07`) |
| Warehouse documents | **Private** *(new gap)* | `warehouses.Warehouse` (`VENDOR`) | Vendor `OWNER` + admin w/ `warehouses.approve` | PDF/JPEG/PNG, strict quarantine + AV | Open legal policy (`M07`) |
| Product review images | **Public (after moderation)** | `orders.ProductReview` (`CUSTOMER`) | Public only after review `PUBLISHED` | JPEG/PNG/WebP, EXIF stripped, AV | Open policy (`M07`) |
| Return & refund evidence | **Private** | `orders.ReturnRequest` (`CUSTOMER`/`ADMIN`) | Uploader + admin w/ `orders.return.evidence.view` | JPEG/PNG (PDF if approved), strict AV | Open legal policy (`M07`) |

> **All retention windows, max sizes, allowed formats, and public/private overrides remain PROPOSED pending sign-off in [`media_policy_questions.md`](media_policy_questions.md).**

---

## 3. Confirmed Security Gaps

1. **No production object storage adapter** for either private or public buckets (`PRIVATE_STORAGE_BACKEND=""`).
2. **No active malware scanner** (`AV_SCANNER_ENABLED=False`; `DisabledMalwareScanner` fails closed).
3. **No EXIF/GPS/metadata stripping or image re-encoding** (privacy & polyglot-payload risk for avatars, reviews, logos, and banners).
4. **No unified media asset ledger** tracking ownership, scan status, processing status, soft deletion, reference counts, and orphan cleanup across apps.
5. **Legacy `ImageField` bypass:** Catalog, store, and tenant images bypass `core/security/` validation and write directly to `MEDIA_ROOT`.
6. **Nginx serves `/media/` directly** without content-type hardening (`X-Content-Type-Options: nosniff` / `Content-Disposition` policy for untrusted files).
7. **No short-lived signed URL issuance** for S3/CloudFront private reads (current return evidence opens raw bytes through Django).

---

## 4. Architecture & Upload Lifecycle Diagrams

```mermaid
flowchart TD
    Client["Frontend (Seller / Customer / Admin)"] --> API["Django DRF API"]
    API --> Policy["RBAC + Feature Flag + Rate Limit"]
    Policy --> Val["Content Validation (magic bytes, MIME, Pillow bomb guard)"]
    Val --> QStore["Quarantine Bucket / Zone (private, no public URL)"]
    QStore --> AV["Malware Scanner (ClamAV / Managed AV)"]
    AV -- "INFECTED / ERROR / UNSCANNED" --> Del["Delete Quarantine + Audit Event (fail closed)"]
    AV -- "CLEAN" --> San["Image Sanitizer (EXIF strip + re-encode)"]
    San --> Split{"Visibility"}
    Split -- "PUBLIC" --> Pub["Public Object Storage / CDN (immutable key)"]
    Split -- "PRIVATE" --> Priv["Private Object Storage (SSE-KMS, blocked public access)"]
    Priv --> Sign["Short-Lived Signed URL (60s-300s, audited)"]
```

```mermaid
sequenceDiagram
    participant U as Client
    participant A as Django API
    participant DB as PostgreSQL
    participant Q as Quarantine Storage
    participant S as Malware Scanner
    participant P as Target Storage (Public/Private)

    U->>A: POST upload (multipart/form-data)
    A->>A: Auth + Ownership + Feature Gate + Size/Magic-Byte Check
    A->>Q: Put object with opaque UUID/random ref
    A->>DB: Create MediaAsset (status=QUARANTINED)
    A->>S: Scan bytes + verify SHA-256
    alt Scan != CLEAN
        S-->>A: INFECTED / ERROR / UNSCANNED
        A->>Q: Delete quarantined object
        A->>DB: Update status=REJECTED + MediaAuditEvent
        A-->>U: 400 / 422 / 503 (never promoted)
    else Scan == CLEAN
        A->>A: Re-encode image (strip EXIF) / verify PDF
        A->>P: Write clean object (opaque key)
        A->>DB: Atomic txn -> status=READY, swap owner FK, mark old REPLACED
        A->>Q: Delete quarantine copy
        A-->>U: 201 Metadata (+ public URL or private asset ID)
    end
```

---

## 5. Proposed Database Architecture *(Not Implemented)*

Place reusable models in `core` or a new app named **`media_assets`** (never `media/`):

- **`MediaAsset`** (UUID PK, `created_at`, `updated_at`):
  - `object_ref` (opaque unique `[A-Za-z0-9_-]{32,128}`, never original filename or filesystem path)
  - `visibility` (`PUBLIC`, `PRIVATE`)
  - `purpose` (`PROFILE_PICTURE`, `STORE_LOGO`, `STORE_BANNER`, `PRODUCT_IMAGE`, `CATEGORY_IMAGE`, `BRAND_IMAGE`, `KYC_DOCUMENT`, `BANK_DOCUMENT`, `WAREHOUSE_DOCUMENT`, `REVIEW_IMAGE`, `RETURN_EVIDENCE`)
  - `storage_provider` (`local_dev`, `s3`, etc.) & `storage_zone` (`QUARANTINE`, `CLEAN`, `PUBLIC`, `DELETED`)
  - `owner_user` (FK `accounts.User`, `PROTECT`), `owner_vendor` (nullable FK `vendors.Vendor`, `PROTECT`)
  - `media_type`, `byte_size` (`> 0`), `width`/`height` (nullable `> 0`), `sha256_digest` (64-char lowercase hex)
  - `scan_status` (`PENDING`, `CLEAN`, `INFECTED`, `ERROR`, `UNSCANNED`), `scanner_name`, `scanned_at`
  - `processing_status` (`QUARANTINED`, `READY`, `FAILED`, `REJECTED`, `REPLACED`, `DELETED`)
  - `sanitized` (`bool`), `metadata_stripped` (`bool`), `deleted_at` (nullable)
  - **PostgreSQL constraints & indexes:** unique `object_ref`; CHECK `visibility='PUBLIC' OR ...`; CHECK `byte_size > 0`; CHECK `processing_status != 'READY' OR scan_status = 'CLEAN'`; partial index on `(processing_status, created_at)` for orphan cleanup; index on `(owner_vendor, purpose, processing_status)` and `(owner_user, purpose)`.
- **`MediaAuditEvent`** (append-only, zero bytes/URLs/credentials/PII):
  - `asset` (FK `MediaAsset`, `PROTECT`), `actor` (nullable FK `accounts.User`, `PROTECT`), `event_type` (`UPLOADED`, `SCAN_CLEAN`, `SCAN_REJECTED`, `ACCESSED`, `REPLACED`, `DELETED`, `CLEANUP_PURGED`), `created_at`.
- **Owner reference links:** Add nullable FK (`PROTECT`) on `accounts.User.profile_picture_asset`, `vendors.Vendor.logo_asset` / `banner_asset`, and future `review_media` join table while preserving existing `VendorDocument` / `ReturnEvidence` until incremental migration.

---

## 6. Proposed API Contracts *(Not Implemented)*

| Surface | Method & Path | Purpose | Auth / RBAC | Feature Flag |
| --- | --- | --- | --- | --- |
| Personal Avatar | `POST` / `DELETE /api/v1/vendor/profile-picture/` (and `/api/v1/accounts/profile/picture/`) | Upload/replace or remove caller's own avatar | `IsAuthenticated` (`OWNER`, `STAFF`, or customer) | `MEDIA_UPLOADS_ENABLED` + `AVATAR_UPLOADS_ENABLED` |
| Store Branding | `POST` / `DELETE /api/v1/vendor/store-profile/logo/` & `banner/` | Upload/replace/remove storefront logo or banner | `IsActiveVendorOwner` | `MEDIA_UPLOADS_ENABLED` + `STORE_MEDIA_ENABLED` |
| Review Images | `POST /api/v1/catalog/marketplace/reviews/{review_id}/media/` | Attach moderated image(s) to customer review | Review owner (`IsActiveCustomer`) | `MEDIA_UPLOADS_ENABLED` + `MARKETPLACE_REVIEWS_ENABLED` |
| Warehouse Docs | `POST /api/v1/vendors/warehouses/{warehouse_id}/documents/` | Upload private warehouse proof | `IsActiveVendorOwner` | `VENDOR_SENSITIVE_WRITES_ENABLED` + `MEDIA_UPLOADS_ENABLED` |
| Private Signed Read | `GET /api/v1/media/assets/{asset_id}/access-url/` | Mint short-lived signed URL (audited) | Server-derived owner OR explicit admin perm (`media.private.view` + domain perm) | `MEDIA_UPLOADS_ENABLED` |
| Admin Orphan Cleanup | Internal CLI / scheduled job (`cleanup_orphan_media`) | Purge `QUARANTINED`/`FAILED`/`REPLACED` objects past grace TTL | Management command only (no public HTTP) | — |

- **Fail-closed guarantee:** Whenever storage provider is unconfigured or `AV_SCANNER_ENABLED=False`, upload endpoints return `503` (`media_storage_unavailable` / `malware_scanner_unavailable`) and capability endpoints report `upload_enabled=false`.
- **New proposed RBAC permissions (excluded from auto-grants):** `media.asset.view`, `media.asset.manage`, `media.private.view`, `media.cleanup.run`.

---

## 7. Storage & Malware-Scanning Provider Comparison

| Option | Pros | Cons / Risks | Recommended Role |
| --- | --- | --- | --- |
| Local filesystem (`LocalPrivateStorageBackend` + `MEDIA_ROOT`) | Zero cloud cost; fast offline dev | Not horizontally scalable; no CDN; risky if misconfigured behind Nginx | **Local dev & tests only** (prohibited in production) |
| Amazon S3 (separate private + public buckets) | IAM least-privilege, SSE-KMS, versioning, lifecycle rules, presigned URLs | AWS cost & IAM setup | **Recommended production default** |
| S3-compatible (Cloudflare R2 / MinIO) | Same `boto3` S3 API; MinIO works in Docker dev; zero egress on R2 | Minor KMS/AV ecosystem differences | Strong alternative / local S3 rehearsal |
| CloudFront (in front of public bucket + optional signed cookies/URLs) | Low latency, origin-access-control (OAC) hides bucket | Cache invalidation on avatar/logo replace | Recommended for **approved PUBLIC media only** |
| ClamAV (`clamd` sidecar) | Open-source, self-hosted, keeps private KYC bytes on-network | Memory footprint (~1–2 GB RAM), signature updates needed | Good baseline AV engine |
| Cloud-managed AV (GuardDuty Malware Protection for S3 / Lambda) | Serverless, scales cleanly, zero container RAM | Cloud lock-in & per-GB scanning cost | Recommended if deploying on AWS |

---

## 8. Docker & Infrastructure Requirements (Future Phases)

- Keep `MEDIA_ROOT` strictly separate from `PRIVATE_STORAGE_ROOT`.
- Never expose private buckets or private volumes in `docker/nginx.conf`.
- Add `X-Content-Type-Options: nosniff` on Nginx `/media/` location and restrict executable extensions.
- Optional future dev profile (`--profile media-dev`): `minio` (S3-compatible rehearsal) + `clamav` (`clamd` sidecar) without bloating default dev startup.
- New pinned dependencies (only upon approval in `SPA-12C`/`SPA-12D`): `boto3` (for S3 adapter), `clamd` client (if ClamAV chosen).
- Production IAM: separate read/write roles for quarantine, clean private, and public buckets; block public access enabled on private & quarantine buckets; SSE-KMS enabled.

---

## 9. Recommended Incremental Implementation Roadmap

| Phase | Scope | Dependency Order Note |
| --- | --- | --- |
| **SPA-12B** | `media_assets` models, PostgreSQL constraints, indexes, migrations, RBAC permission registration | Depends on `SPA-12A` policy sign-off (`M01`–`M10`) |
| **SPA-12C** | Unified public & private storage adapters (`LocalDev` + `S3Backend` interface), atomic upload/replace/delete & orphan cleanup command | Depends on `SPA-12B` |
| **SPA-12D** | Enhanced validation (WebP option), Pillow EXIF-stripping/re-encoding sanitizer, malware scanner adapter (`ClamAV` / mock-free fail-closed interface) | Can run alongside/right after `SPA-12C` |
| **SPA-12E** | Short-lived signed URLs, private read authorization, `MediaAuditEvent` logging | Depends on `SPA-12C` + `SPA-12D` |
| **SPA-12F** | Personal profile pictures (SPA-9), seller store logos & banners (SPA-6) | Unblocks highest-visibility Seller Panel UI |
| **SPA-12G** | Vendor KYC/bank/warehouse documents, review media (SPA-5), return evidence unification | Migrates existing private paths onto shared ledger |
| **SPA-12H** | OpenAPI regeneration, frontend docs, Postman collections, targeted PostgreSQL + isolated-storage verification | Final gate before enabling feature flags |

---

## 10. Key Risks & Mitigations

- **Dual-write drift (DB commit succeeds, storage delete fails):** Use `MediaAsset` status `REPLACED`/`DELETED` + scheduled `cleanup_orphan_media` reconciliation command; never delete old object before DB swap commits.
- **Unscanned bypass:** PostgreSQL `CHECK` constraint enforces `processing_status != 'READY' OR scan_status = 'CLEAN'`.
- **Cross-vendor IDOR:** Derive `owner_vendor` / `owner_user` strictly server-side; mask unauthorized private asset IDs as `404`.
- **Cost / DoS via large uploads:** Enforce `client_max_body_size`, per-purpose `max_bytes`, Pillow pixel limits, and DRF upload throttles.
- **CDN cache staleness on replacement:** Always generate a **new** opaque `object_ref` on every replacement (immutable URLs; zero cache-poisoning overwrites).
