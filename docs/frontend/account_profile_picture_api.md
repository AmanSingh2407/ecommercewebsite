# Account Profile Picture API (SPA-12F)

> **Status: Implemented with Fail-Closed Infrastructure Gate.**  
> Personal profile pictures are **account-scoped** (`accounts.User`) — the exact same picture is shared by customers, sellers (`OWNER`/`STAFF`), and staff. Seller storefront logos and banners are completely separate (`vendors.Vendor`).  
> Because production storage (`M05`), real malware scanning (`M06`), and approved image limits/formats (`M02`/`M03`) are not yet configured, `POST` fails closed with **`503 Service Unavailable`** and `upload_enabled=false` until configured. Direct public storage delivery remains **disabled**.

## 1. Endpoints

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/accounts/profile-picture/` | Bearer JWT (any authenticated user) | Retrieve metadata, availability, and runtime upload capabilities (`Cache-Control: private, no-store`). Rejects query parameters (`400`). |
| `POST` | `/api/v1/accounts/profile-picture/` | Bearer JWT | Upload or replace the authenticated user's profile picture (`multipart/form-data`, single field `file`). |
| `DELETE` | `/api/v1/accounts/profile-picture/` | Bearer JWT | Detach active profile picture and mark previous asset `DISPOSAL_PENDING` (no permanent byte deletion while `M07` open). |
| `GET` | `/api/v1/accounts/profile-picture/content/` | Bearer JWT | Stream the authenticated user's own sanitized image bytes (`inline`, `private, no-store`, `nosniff`, `CSP: default-src 'none'`). Returns `404` when unset or unavailable. |

> **Seller read-only companion:** `GET /api/v1/vendor/profile-picture/` returns the exact same account-scoped payload for active vendor members (`OWNER` or `STAFF`) and intentionally rejects write methods (`405`). Seller UIs call `/api/v1/accounts/profile-picture/` for `POST` and `DELETE`.

## 2. Multipart Upload Request

- `Content-Type: multipart/form-data`
- Single allowed form field: **`file`** (any extra field such as `user_id`, `vendor_id`, `scan_status`, `object_ref`, `visibility`, or `purpose` is rejected with `400`).
- Throttles: `profile_media_read` (`60/minute`), `profile_media_write` (`10/minute`).

## 3. Response Shape (`GET` / `POST` / `DELETE /api/v1/accounts/profile-picture/`)

```json
{
  "scope": "ACCOUNT",
  "asset_id": null,
  "profile_picture_url": null,
  "has_profile_picture": false,
  "processing_status": null,
  "availability_status": "NOT_SET",
  "content_type": null,
  "width": null,
  "height": null,
  "byte_size": null,
  "default_avatar_mode": "initials",
  "updated_at": null,
  "upload_enabled": false,
  "replace_enabled": false,
  "remove_enabled": false,
  "allowed_actions": [],
  "unavailable_reason": "secure_media_storage_unconfigured",
  "infrastructure_blockers": [
    "private_storage_unconfigured",
    "malware_scanner_disabled",
    "approved_public_image_storage_missing",
    "image_sanitization_pipeline_missing",
    "media_allowed_types_unconfigured",
    "media_limits_unconfigured",
    "scan_timeout_unconfigured"
  ],
  "allowed_content_types": [],
  "max_bytes": null,
  "max_width": null,
  "max_height": null,
  "max_pixels": null,
  "scope_isolation_note": "Personal profile picture is account-scoped and independent of vendor storefront logo, banner, product images, review media, and KYC documents."
}
```

When an eligible sanitized asset is attached, `has_profile_picture` is `true`, `availability_status` is `"AVAILABLE"`, `profile_picture_url` is `"/api/v1/accounts/profile-picture/content/"`, and `remove_enabled` is `true`.

## 4. Upload & Replacement Lifecycle

1. Authenticate caller (`accounts.User`).
2. Validate storage, malware scanner, and explicit policy configuration (else `503`).
3. Enforce configured `max_bytes` while streaming into private quarantine storage (`413` if exceeded).
4. Validate magic bytes, MIME type, and image integrity (`415`/`400` on invalid).
5. Scan original artifact (`422` if infected, `503` if scanner unavailable/timeout/error).
6. Re-encode and strip EXIF/metadata onto a fresh immutable image (`max_width`/`max_height`/`max_pixels`).
7. Re-validate and re-scan the final sanitized bytes (bound to final SHA-256).
8. Promote to private `CLEAN` storage zone (never `PUBLIC`), verify size & SHA-256, then atomically swap `User.profile_picture_asset` under row lock.
9. Mark any previous asset `DISPOSAL_PENDING` without permanently deleting bytes (`M07` unresolved). Failed uploads never remove the existing picture.

## 5. Error Responses

| HTTP | Code | Meaning |
| --- | --- | --- |
| `400` | `INVALID_QUERY` / `INVALID_IMAGE` / `EMPTY_FILE` | Unsupported query params, unexpected form fields, empty or malformed image |
| `401` | `AUTHENTICATION_REQUIRED` | Missing or invalid Bearer JWT |
| `404` | `NOT_FOUND` | No eligible profile picture available (or cross-account access attempt) |
| `413` | `FILE_TOO_LARGE` | File exceeds configured `max_bytes` |
| `415` | `UNSUPPORTED_MEDIA_TYPE` | Declared or detected content type not in configured allowlist |
| `422` | `MALWARE_DETECTED` | File rejected by malware scanning |
| `429` | — | Rate limit exceeded |
| `503` | `SECURE_MEDIA_STORAGE_UNCONFIGURED` / `MALWARE_SCANNER_DISABLED` / `MALWARE_SCANNER_ERROR` / `MEDIA_STORAGE_ERROR` | Pipeline unconfigured or unavailable (fail-closed) |

## 6. Frontend Fallback & Integration Notes

- When `has_profile_picture === false` or `profile_picture_url === null`, render initials using `first_name` / `last_name` (`default_avatar_mode: "initials"`).
- Enable upload/replace controls **only** when `upload_enabled === true`; enable delete **only** when `remove_enabled === true`.
- Fetch `/api/v1/accounts/profile-picture/content/` with `Authorization: Bearer <token>` (e.g., Axios `responseType: "blob"` → `URL.createObjectURL`), since the endpoint is authenticated and does not rely on public storage URLs.
- Do **not** hardcode file size or dimension limits on the client; read `allowed_content_types`, `max_bytes`, `max_width`, `max_height`, and `max_pixels` dynamically.
