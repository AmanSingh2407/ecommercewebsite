# Seller Profile Picture API (SPA-9 + SPA-12F)

> **Status: Account-Level Integration Implemented; Production Upload Infrastructure Fail-Closed (`503`).**  
> Personal profile pictures are **account-scoped** (`accounts.User`), shared identically across customer, seller (`OWNER`/`STAFF`), and staff sessions. They are completely distinct from vendor storefront logos and banners (`vendors.Vendor`).  
> See [`account_profile_picture_api.md`](account_profile_picture_api.md) for the complete multipart upload, replacement, removal, streaming, and error contract.

## 1. Endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendor/profile-picture/` | Active `OWNER` or `STAFF` vendor member | Read-only seller view of the user's account-scoped profile picture metadata & capabilities (`405` on write methods; rejects query params with `400`). |
| `GET` | `/api/v1/accounts/profile-picture/` | Any authenticated user | Same account-scoped metadata & capabilities payload. |
| `POST` | `/api/v1/accounts/profile-picture/` | Any authenticated user | Upload or replace profile picture (`multipart/form-data`, field `file`). Fails closed with `503` while storage/scanner/policy remain unconfigured. |
| `DELETE` | `/api/v1/accounts/profile-picture/` | Any authenticated user | Remove active picture association (`DISPOSAL_PENDING`; no permanent deletion while `M07` open). |
| `GET` | `/api/v1/accounts/profile-picture/content/` | Any authenticated user | Authenticated image stream (`inline`, `private, no-store`, `nosniff`, `CSP: default-src 'none'`). |
| `GET` | `/api/v1/accounts/profile/` | Any authenticated user | Account profile including `profile_picture` metadata. |

## 2. Response Compatibility

All SPA-9 fields are preserved verbatim (`scope`, `profile_picture_url`, `has_profile_picture`, `default_avatar_mode`, `updated_at`, `upload_enabled`, `remove_enabled`, `allowed_actions`, `unavailable_reason`, `infrastructure_blockers`, `allowed_content_types`, `max_bytes`, `scope_isolation_note`), with additive SPA-12F fields:
- `asset_id`
- `processing_status`
- `availability_status` (`"NOT_SET"`, `"AVAILABLE"`, or `"UNAVAILABLE"`)
- `content_type`, `width`, `height`, `byte_size`
- `replace_enabled`
- `max_width`, `max_height`, `max_pixels`

## 3. Infrastructure & Policy Status

Uploads remain fail-closed (`upload_enabled: false`, `POST` returns `503`) until:
- `M01`: Avatar visibility policy approved (currently private app-authorized delivery only).
- `M02`/`M03`: Allowed image formats, byte sizes, and dimension/pixel limits configured.
- `M05`: Production object storage backend approved (`MEDIA_STORAGE_BACKEND`).
- `M06`: Active malware scanner deployed (`AV_SCANNER_ENABLED=true`, real adapter).
- `M07`: Retention and permanent deletion policy approved.
