# Seller Store Profile Management API (SPA-6)

## 1. Authentication & Authorization

Set `base_url` to the API origin without a trailing slash.

- **Seller endpoints:** `/api/v1/vendor/store-profile/` require `Authorization: Bearer <access_token>` for an active `OWNER` membership. `STAFF` accounts receive `403`. Vendor identity is derived strictly server-side from the authenticated membership — never from request input. Responses set `Cache-Control: private, no-store`.
- **Public storefront endpoint:** `GET /api/v1/catalog/marketplace/stores/{slug}/` is anonymous and requires `MARKETPLACE_PUBLIC_CATALOG_ENABLED=true` (returns `404` when disabled or when vendor is not `ACTIVE`).
- **Throttles:** `vendors_read` (`60/minute`), `vendors_write` (`20/minute`), `marketplace_read` (`120/minute`).

## 2. Fetch Store Profile

`GET /api/v1/vendor/store-profile/`

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "store_name": "MindManthan Crafts",
  "slug": "mindmanthan-crafts",
  "store_description": "Handmade home goods.",
  "public_email": "hello@example.invalid",
  "public_phone": "+91 9876543210",
  "website_url": "https://example.com",
  "public_address": {
    "city": "Bengaluru",
    "state": "Karnataka",
    "postal_code": "560001",
    "country": "IN"
  },
  "social_links": {
    "instagram": "https://instagram.com/example"
  },
  "status": "ACTIVE",
  "kyc_verified": true,
  "is_publicly_visible": true,
  "media": {
    "logo_url": null,
    "banner_url": null,
    "logo_upload_enabled": false,
    "banner_upload_enabled": false,
    "unavailable_reason": "secure_media_storage_unconfigured"
  },
  "allowed_actions": ["update_profile"],
  "created_at": "2026-12-28T10:00:00+05:30",
  "updated_at": "2026-12-28T12:00:00+05:30"
}
```

## 3. Update Store Profile

`PATCH /api/v1/vendor/store-profile/`

Send one or more editable fields only (omit protected fields). Returns `200 OK` with the updated profile object above and appends a `STORE_PROFILE_UPDATED` record in `VendorStatusHistory` (no PII logged in audit rows).

```json
{
  "store_name": "MindManthan Crafts Studio",
  "store_description": "Handmade ceramics and linens.",
  "public_email": "hello@example.invalid",
  "public_phone": "+91 9876543210",
  "website_url": "https://example.com",
  "public_address": {
    "address_line_1": "12 MG Road",
    "city": "Bengaluru",
    "state": "Karnataka",
    "postal_code": "560001",
    "country": "IN"
  },
  "social_links": {
    "instagram": "https://instagram.com/example",
    "x": "https://x.com/example"
  }
}
```

## 4. Editable Fields

| Field | Validation |
|---|---|
| `store_name` | Required non-blank string, max 150 chars |
| `store_description` | Plain text (no `<`, `>`, or control chars), max 2000 chars |
| `public_email` | Valid email, normalized lowercase (blank allowed to clear) |
| `public_phone` | Digits, spaces, `()`, `-`, optional leading `+`, 7–19 chars (blank allowed) |
| `website_url` | Strictly `https://` URL with valid host, no userinfo (blank allowed) |
| `public_address` | Optional object with keys: `address_line_1`, `address_line_2`, `city`, `state`, `postal_code`, `country` (ISO 3166-1 alpha-2 validated) |
| `social_links` | Optional object with approved HTTPS domains only: `facebook`, `instagram`, `linkedin`, `youtube`, `x` |

## 5. Protected Fields (Explicitly Rejected with `400`)

`slug` (protected pending URL-stability & redirect policy — onboarding edits remain on `/api/v1/vendors/me/`), `id`, `vendor_id`, `commission_rate`, `status`, `legal_name`, `pan`, `gstin`, `kyc_*`, `bank_*`, `role`, `permissions`, `logo`, `banner`, and financial balances.

## 6. Store Logo & Banner Media Endpoints (SPA-12F)

Logo and banner management are implemented independently on `vendors.Vendor` (strictly `OWNER`-only; `STAFF` receives `403`; `SUSPENDED` returns `403`; `CLOSED` returns `409`). Uploads fail closed with **`503 Service Unavailable`** until storage (`M05`), malware scanning (`M06`), and explicit image limits (`M02`/`M03`) are configured. Direct public storage delivery remains **disabled**.

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendor/store-profile/logo/` | Active `OWNER` | Logo metadata & runtime capabilities |
| `POST` | `/api/v1/vendor/store-profile/logo/` | Active `OWNER` | Upload or replace logo (`multipart/form-data`, field `file`) |
| `DELETE` | `/api/v1/vendor/store-profile/logo/` | Active `OWNER` | Detach logo (`DISPOSAL_PENDING`; no permanent deletion while `M07` open) |
| `GET` | `/api/v1/vendor/store-profile/logo/content/` | Active `OWNER` | Stream owner's sanitized logo (`inline`, `private, no-store`, `nosniff`) |
| `GET` | `/api/v1/vendor/store-profile/banner/` | Active `OWNER` | Banner metadata & runtime capabilities |
| `POST` | `/api/v1/vendor/store-profile/banner/` | Active `OWNER` | Upload or replace banner (`multipart/form-data`, field `file`) |
| `DELETE` | `/api/v1/vendor/store-profile/banner/` | Active `OWNER` | Detach banner (`DISPOSAL_PENDING`; no permanent deletion while `M07` open) |
| `GET` | `/api/v1/vendor/store-profile/banner/content/` | Active `OWNER` | Stream owner's sanitized banner (`inline`, `private, no-store`, `nosniff`) |
| `GET` | `/api/v1/catalog/marketplace/stores/{slug}/logo/` | Public (gated) | Stream eligible active vendor logo (`MARKETPLACE_PUBLIC_CATALOG_ENABLED=true`) |
| `GET` | `/api/v1/catalog/marketplace/stores/{slug}/banner/` | Public (gated) | Stream eligible active vendor banner (`MARKETPLACE_PUBLIC_CATALOG_ENABLED=true`) |

- `GET /api/v1/vendor/store-profile/` preserves `media.logo_url`, `media.banner_url`, `media.logo_upload_enabled`, `media.banner_upload_enabled`, and `media.unavailable_reason`, plus additive `media.logo` and `media.banner` slot metadata objects.
- `GET /api/v1/catalog/marketplace/stores/{slug}/` preserves `logo_url` and `banner_url`, plus additive `logo` and `banner` objects (`url`, `available`, `content_type`, `width`, `height`). Private account avatars and private documents are never exposed.
- Audit events logged in `VendorStatusHistory`: `STORE_LOGO_UPDATED`, `STORE_LOGO_REMOVED`, `STORE_BANNER_UPDATED`, `STORE_BANNER_REMOVED`.
- Multipart upload rejects any extra field outside `file` with `400`. Throttles: `store_media_read` (`60/minute`), `store_media_write` (`10/minute`).

## 7. Contact Information & Social Links Validation

- No server-side URL fetching is performed on `website_url` or `social_links`.
- Unsafe schemes (`http:`, `javascript:`, `data:`) and unapproved social domains are rejected with `400`.
- Public contact updates never alter verified KYC/legal contact records or warehouse addresses.

## 8. Allowed Actions

- `["update_profile"]`: authenticated active `OWNER` of a non-suspended, non-closed vendor.
- `[]`: `SUSPENDED` or `CLOSED` vendor (mutations return `403` / `409`).

## 9. Public Storefront Endpoint

`GET /api/v1/catalog/marketplace/stores/{slug}/` (requires `MARKETPLACE_PUBLIC_CATALOG_ENABLED=true`):

```json
{
  "store_name": "MindManthan Crafts Studio",
  "slug": "mindmanthan-crafts",
  "store_description": "Handmade ceramics and linens.",
  "logo_url": null,
  "banner_url": null,
  "public_email": "hello@example.invalid",
  "public_phone": "+91 9876543210",
  "website_url": "https://example.com",
  "public_address": { "city": "Bengaluru", "state": "Karnataka", "postal_code": "560001", "country": "IN" },
  "social_links": { "instagram": "https://instagram.com/example" },
  "is_verified": true
}
```

## 10. Error Responses

| HTTP | Meaning |
|---|---|
| `400` | Validation error, unsafe URL, invalid country/postal/email/phone, or protected/unknown field |
| `401` | Missing or expired JWT |
| `403` | `STAFF` role, missing ownership, or `SUSPENDED` vendor mutation |
| `404` | Store not found, inactive vendor on public route, or public marketplace flag disabled |
| `409` | `CLOSED` vendor or uniqueness conflict |
| `429` | Rate limit exceeded |

## 11. Frontend Field Mapping

| UI Control | Field | Editable |
|---|---|---|
| Store Display Name | `store_name` | Yes |
| Store URL Slug | `slug` | Read-only here |
| Description / Bio | `store_description` | Yes |
| Public Email / Phone / Website | `public_email`, `public_phone`, `website_url` | Yes |
| Public Business Address | `public_address` | Yes |
| Social Links | `social_links` | Yes |
| Verification Badge | `kyc_verified` | Read-only |
| Store Status | `status`, `is_publicly_visible` | Read-only |
| Logo / Banner Upload | `media.*` | Disabled (`*_upload_enabled: false`) |
| Save Button State | `allowed_actions` | Enable only when `"update_profile"` is present |

## 12. Ready-to-Use Axios Examples

```js
import axios from "axios";

const api = axios.create({
  baseURL: process.env.REACT_APP_API_URL || "http://127.0.0.1:8000",
  headers: { "Content-Type": "application/json" },
});

api.interceptors.request.use((config) => {
  const token = getAccessToken();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// Fetch authenticated seller store profile
export const fetchStoreProfile = () =>
  api.get("/api/v1/vendor/store-profile/").then((r) => r.data);

// Update editable seller store profile fields
export const updateStoreProfile = (payload) =>
  api.patch("/api/v1/vendor/store-profile/", payload).then((r) => r.data);

// Fetch public storefront profile (requires MARKETPLACE_PUBLIC_CATALOG_ENABLED=true)
export const fetchPublicStoreProfile = (slug) =>
  api.get(`/api/v1/catalog/marketplace/stores/${slug}/`).then((r) => r.data);
```

## 13. Feature Flags & Implementation Limitations
- `MARKETPLACE_PUBLIC_CATALOG_ENABLED` defaults to `false` (public storefront profile, logo, and banner routes return `404`).
- Logo/banner upload endpoints (`POST`) fail closed with `503` until storage, malware scanning, and approved image limits/formats (`M02`/`M03`/`M05`/`M06`) are configured. Direct public storage delivery remains disabled.
- `slug` updates are restricted on `/api/v1/vendor/store-profile/` pending URL-stability/redirect policy.
- `STAFF` access is denied (`OWNER`-only policy).
