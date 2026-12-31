# SPA-12A · Shared Secure Media Policy Decisions

> **Purpose:** Management, security, legal, and operations should resolve the open questions below before authorizing `SPA-12B` through `SPA-12H`. Existing `core/security/` fail-closed rules remain enforced in the meantime. Do **not** invent retention periods, file limits, or cloud credentials in code.

## Approved Existing Constraints (Do Not Re-Open)

- Private documents (KYC, bank, return evidence) MUST remain outside public `MEDIA_ROOT`.
- Unscanned, erroring, or infected files MUST NEVER be promoted to `CLEAN`.
- `LocalPrivateStorageBackend` is prohibited when `APP_ENV=production`.
- Original client filenames, paths, and untrusted remote URLs (e.g., OAuth `picture` URLs) MUST NOT be stored as storage keys or fetched server-side.
- Marketplace and media upload feature flags default to `False`.

---

## Open Decisions Required Before `SPA-12B`–`SPA-12H`

| ID | Category | Decision Requested |
| --- | --- | --- |
| **M01** | Visibility | Should customer/seller **profile pictures** be publicly cacheable CDN URLs or authenticated-only signed URLs? |
| **M02** | Formats | Confirm allowed formats per category: are **WebP** uploads allowed for avatars/logos/banners/reviews? Confirm whether **SVG** remains strictly prohibited everywhere. |
| **M03** | Size & Dimensions | Specify exact max byte size, max width/height, max pixel count, and thumbnail variants per category (avatar, logo, banner, product, review, KYC, bank, warehouse, return evidence). |
| **M04** | Quotas & Limits | Maximum images per product/variant, per review, per return request, and per-user/vendor daily upload rate limits. |
| **M05** | Storage Provider | Approve target production storage (Amazon S3 vs. Cloudflare R2 vs. other S3-compatible) and region/data-residency requirements (e.g., India `ap-south-1`). |
| **M06** | Malware Scanner | Approve AV scanning backend: self-hosted ClamAV sidecar vs. cloud-managed scanning (e.g., GuardDuty Malware Protection for S3), plus maximum scan timeout & alert escalation. |
| **M07** | Retention & Deletion | Legal/compliance retention duration for **KYC documents, bank verification proofs, warehouse proofs, return evidence, and deleted user/vendor media**, plus GDPR/DPDP erasure behavior. |
| **M08** | Signed URL TTL | Approved expiry duration for private document signed URLs (e.g., `60s` vs. `300s`) and whether watermarking or download audit notifications are required. |
| **M09** | Legacy Migration | Approve whether existing catalog/store/tenant `ImageField` records stay on legacy storage temporarily or migrate onto `MediaAsset` in a dedicated phase. |
| **M10** | Moderation & Permissions | Confirm review-image moderation workflow (publish only after review approval vs. automated screening) and confirm exact RBAC grants for `media.private.view` / `media.asset.manage`. |
| **M11** | Warehouse Documents | Define exact required warehouse document types (e.g., lease agreement, utility bill, GST principal-place certificate) and whether they block warehouse activation. |
| **M12** | Budget & Ops | Approve cloud storage, CDN, KMS encryption, backup/versioning, and AV scanning cost ceiling and on-call ownership for orphan cleanup / scan-failure alerts. |
| **M13** | Staff Delegation | Confirm whether vendor `STAFF` accounts may upload/manage store branding, product/offer images, or warehouse docs, or remain `OWNER`-only. |

## Recommended Sign-Off Before Proceeding to `SPA-12B`

At minimum, resolve **M01–M03, M05–M08, and M10** in writing before creating `media_assets` models, migrations, or S3/AV adapters.
