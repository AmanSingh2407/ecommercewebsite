# Marketplace Product Reviews & Moderation API (SPA-5)

## Overview & Feature Flags

All endpoints return `Cache-Control: private, no-store` and fail closed with `404` while `MARKETPLACE_REVIEWS_ENABLED=false`. Public catalog review routes additionally require `MARKETPLACE_PUBLIC_CATALOG_ENABLED=true`. Moderation decisions additionally require `MARKETPLACE_REVIEW_MODERATION_ENABLED=true`.

```dotenv
MARKETPLACE_REVIEWS_ENABLED=false
MARKETPLACE_REVIEW_MODERATION_ENABLED=false
MARKETPLACE_REVIEW_WINDOW_DAYS=0          # 0 (or > 365000) fails closed: disables submission, NOT unlimited
MARKETPLACE_REVIEW_REPEAT_PURCHASES=false   # false = max 1 review per (customer, vendor, product) across repeat orders
MARKETPLACE_REPLY_MAX_LENGTH=2000
REVIEWS_READ_RATE=60/minute
REVIEWS_WRITE_RATE=10/minute
```

| Surface | Prefix | Auth / Access |
|---|---|---|
| Seller | `/api/v1/vendor/reviews/` | `Authorization: Bearer <access_token>`, active `OWNER` membership in an `ACTIVE` vendor only (`STAFF` denied with `403`, cross-vendor returns masked `404`). |
| Customer | `/api/v1/orders/marketplace/reviewable-items/`, `/api/v1/catalog/marketplace/reviews/`, `/api/v1/catalog/marketplace/my-reviews/` | Active customer JWT; one immutable `PENDING` review per eligible delivered purchase line. |
| Public Catalog | `/api/v1/catalog/marketplace/products/{product_id}/reviews/`, `.../rating-summary/` | Anonymous allowed when both `MARKETPLACE_PUBLIC_CATALOG_ENABLED=true` and `MARKETPLACE_REVIEWS_ENABLED=true`. |
| Admin Moderation | `/api/v1/admin/reviews/` | JWT with `reviews.admin.view`; decisions also require `reviews.admin.moderate` (both enforced by API & DB trigger), no vendor affiliation, no superuser bypass, no self-review. |

---

## Seller Authorization & Allowed/Prohibited Actions

- **Architecture:** Seller endpoints intentionally use `OWNER`-only authorization (`IsActiveVendorOrderOwner` + `active_vendor_id()`). Granular `reviews.vendor.view`, `reviews.vendor.reply`, and `reviews.vendor.edit_reply` RBAC permissions are **not** seeded yet until vendor-`STAFF` delegation policy is approved.
- **Allowed seller actions:** List/view `PUBLISHED` reviews for own offers, fetch rating summary, create one initial reply (`POST`), and edit that logical reply (`PATCH`, appending an immutable `ReviewReplyHistory` version).
- **Prohibited seller actions:** Editing/deleting customer reviews, moderating reviews (`approve`/`reject`/`hide`/`restore`), viewing unpublished (`PENDING`/`REJECTED`/`HIDDEN`) reviews, viewing customer email/phone/ID/order IDs, replying as a `STAFF` member or `SUSPENDED` vendor, and accessing another vendor's reviews.
- **`allowed_actions` values:** `["reply"]` when no reply exists; `["edit_reply"]` when a reply exists (only returned when vendor is `ACTIVE`, actor is `OWNER`, feature flag is enabled, and review is `PUBLISHED`).

---

## Seller Endpoints (`/api/v1/vendor/reviews/`)

### 1. List Published Reviews
`GET /api/v1/vendor/reviews/`

| Query Param | Type | Default | Notes |
|---|---|---|---|
| `page` | integer (`>= 1`) | `1` | Deterministic pagination |
| `page_size` | integer (`1..50`) | `20` | Capped at `50` |
| `search` | string (`<= 150`) | — | Matches product name, seller SKU, title, or content |
| `rating` | integer (`1..5`) | — | Exact star rating |
| `has_reply` | boolean | — | `false` filters unanswered reviews; `true` filters replied |
| `product_id` | UUID | — | Master product filter |
| `offer_id` | UUID | — | Seller offer filter |
| `variant_id` | UUID | — | Product variant filter |
| `date_from` / `date_to` | `YYYY-MM-DD` | — | Inclusive date filter (`date_from <= date_to`) |
| `ordering` | enum | `-created_at` | `created_at`, `-created_at`, `rating`, `-rating` |

Duplicate query keys and unknown keys fail with `400`.

```json
{
  "count": 1,
  "page": 1,
  "page_size": 20,
  "results": [
    {
      "id": "22222222-2222-4222-8222-222222222222",
      "product_id": "33333333-3333-4333-8333-333333333333",
      "product_name": "Sample cup",
      "product_image": null,
      "offer_id": "44444444-4444-4444-8444-444444444444",
      "variant_id": null,
      "variant_attributes": {},
      "seller_sku": "CUP-BLUE",
      "rating": 4,
      "title": "Nice cup",
      "content": "Good fit.",
      "customer_alias": "Buyer 22222222",
      "verified_purchase": true,
      "created_at": "2026-12-28T10:00:00+05:30",
      "published_at": "2026-12-28T11:00:00+05:30",
      "reply": null,
      "replied_at": null,
      "reply_edited_at": null,
      "allowed_actions": ["reply"]
    }
  ]
}
```

### 2. Review Detail
`GET /api/v1/vendor/reviews/{review_id}/` — Returns a single `SellerReview` object (same schema as items in `results` above). Returns `404` for unpublished or foreign-vendor reviews.

### 3. Rating Summary & Distribution
`GET /api/v1/vendor/reviews/summary/` — Accepts `product_id`, `offer_id`, `variant_id`, `date_from`, `date_to`. Excludes `PENDING`, `REJECTED`, and `HIDDEN` reviews. Returns `average_rating: null` and `reply_rate: null` when `total_reviews` is `0`.

```json
{
  "total_reviews": 1,
  "average_rating": "4.00",
  "distribution": [
    { "rating": 5, "count": 0, "percentage": "0.00" },
    { "rating": 4, "count": 1, "percentage": "100.00" },
    { "rating": 3, "count": 0, "percentage": "0.00" },
    { "rating": 2, "count": 0, "percentage": "0.00" },
    { "rating": 1, "count": 0, "percentage": "0.00" }
  ],
  "replied": 1,
  "unanswered": 0,
  "reply_rate": "100.00"
}
```

### 4. Create Reply / Edit Reply
- `POST /api/v1/vendor/reviews/{review_id}/reply/` (`201 Created`; `409` if reply already exists)
- `PATCH /api/v1/vendor/reviews/{review_id}/reply/` (`200 OK`; `409` if no reply exists yet; appends immutable `ReviewReplyHistory` version `n+1`)

Request body (plain text only; rejects `<`, `>`, control chars, emails, phone numbers, and unexpected fields):
```json
{
  "reply": "Thank you for your feedback."
}
```

---

## Customer, Public Catalog & Admin Endpoints

### Customer
- `GET /api/v1/orders/marketplace/reviewable-items/` — Eligible delivered `OrderItem` lines.
- `POST /api/v1/catalog/marketplace/reviews/` — `{ "order_item_id", "rating" (int 1..5), "title", "content" }` -> `201 Created` (`PENDING`).
- `GET /api/v1/catalog/marketplace/my-reviews/` and `GET /api/v1/catalog/marketplace/my-reviews/{review_id}/` — Read-only own reviews (editing/deletion disabled).

### Public Catalog
- `GET /api/v1/catalog/marketplace/products/{product_id}/reviews/` — Params: `currency` (required, 3-char), `variant_id`, `offer_id`, `rating` (`1..5`), `verified_purchase` (`true`/`false`), `ordering` (`-created_at` default, `-rating`, `rating`), `page`, `page_size`. Returns `PUBLISHED` reviews for currently eligible offers only.
- `GET /api/v1/catalog/marketplace/products/{product_id}/rating-summary/` — Params: `currency` (required), `variant_id`, `offer_id`.
- **Seller replies remain excluded from public endpoints** pending an approved moderation policy for public vendor replies.

### Admin Moderation (`/api/v1/admin/reviews/`)
- `GET /` (`status`, `page`, `page_size`), `GET /{review_id}/`
- `POST /{review_id}/approve/` (`PENDING -> PUBLISHED`), `reject/` (`PENDING -> REJECTED`), `hide/` (`PUBLISHED -> HIDDEN`), `restore/` (`HIDDEN -> PUBLISHED`) — body `{ "reason": "..." }`.

---

## Frontend Field Mapping

| UI Label | JSON Field | Notes |
|---|---|---|
| Review ID | `id` | UUID |
| Product / Image | `product_name`, `product_image` | `product_image` may be `null` |
| Variant / SKU | `variant_attributes`, `seller_sku` | `variant_attributes` is `{}` for non-variant offers |
| Rating / Title / Body | `rating`, `title`, `content` | Plain text only |
| Buyer Label | `customer_alias` | Masked (`Buyer <8-char-prefix>`) — no PII |
| Verified Badge | `verified_purchase` | Always `true` |
| Reply / Timestamps | `reply`, `replied_at`, `reply_edited_at` | `null` until created / edited |
| Action Button State | `allowed_actions` | Show **Reply** for `"reply"`, **Edit Reply** for `"edit_reply"` |

## Common Error Responses

| HTTP | Typical Cause |
|---|---|
| `400` | Validation error, duplicate/unknown query param, invalid plain text, unexpected JSON field |
| `401` | Missing or expired JWT |
| `403` | `STAFF` role, suspended vendor, or moderation disabled / missing permissions |
| `404` | Feature flag disabled, unpublished review, or cross-vendor / cross-customer ID |
| `409` | Duplicate review/reply, missing initial reply on PATCH, ineligible purchase, or invalid moderation transition (`error_code: "review_conflict"`) |
| `429` | Throttled (`reviews_read` 60/min, `reviews_write` 10/min) |

---

## Ready-to-Use Axios Examples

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

// 1. Fetch reviews
export const fetchSellerReviews = (params = { page: 1, page_size: 20, ordering: "-created_at" }) =>
  api.get("/api/v1/vendor/reviews/", { params }).then((r) => r.data);

// 2. Search reviews
export const searchSellerReviews = (search, page = 1) =>
  api.get("/api/v1/vendor/reviews/", { params: { search, page, page_size: 20 } }).then((r) => r.data);

// 3. Filter by rating
export const fetchReviewsByRating = (rating, page = 1) =>
  api.get("/api/v1/vendor/reviews/", { params: { rating, page, page_size: 20 } }).then((r) => r.data);

// 4. Filter unanswered reviews
export const fetchUnansweredReviews = (page = 1) =>
  api.get("/api/v1/vendor/reviews/", { params: { has_reply: false, page, page_size: 20 } }).then((r) => r.data);

// 5. Fetch review details
export const fetchSellerReviewDetail = (reviewId) =>
  api.get(`/api/v1/vendor/reviews/${reviewId}/`).then((r) => r.data);

// 6. Fetch rating summary
export const fetchSellerRatingSummary = (params = {}) =>
  api.get("/api/v1/vendor/reviews/summary/", { params }).then((r) => r.data);

// 7. Submit seller reply (first reply only)
export const submitSellerReply = (reviewId, reply) =>
  api.post(`/api/v1/vendor/reviews/${reviewId}/reply/`, { reply }).then((r) => r.data);

// 8. Edit seller reply (updates logical reply; history preserved server-side)
export const editSellerReply = (reviewId, reply) =>
  api.patch(`/api/v1/vendor/reviews/${reviewId}/reply/`, { reply }).then((r) => r.data);

// 9. Handle API errors
export const getReviewErrorMessage = (error) => {
  const status = error?.response?.status;
  const data = error?.response?.data;
  if (status === 401) return "Please sign in again.";
  if (status === 403) return "You do not have permission to perform this action.";
  if (status === 404) return "Review not found or feature disabled.";
  if (status === 409) return data?.detail || "Action unavailable. Refresh and try again.";
  if (status === 429) return "Too many requests. Please try again shortly.";
  if (status === 400) return typeof data?.detail === "string" ? data.detail : "Invalid input.";
  return "Unable to load reviews. Please try again.";
};
```

---

## Implementation Limitations & Deferred Scope
- **Carrier-verified delivery dependency:** Customer review submission requires `CARRIER_API` `carrier_verified=true` delivery events, which are not live yet.
- **Public seller replies:** Excluded from public endpoints until seller-reply moderation policy is approved.
- **Review images (SPA-12G):** Customer author-only endpoints exist (`GET`/`POST /api/v1/catalog/marketplace/my-reviews/{review_id}/images/`, `DELETE .../{image_id}/`, `GET .../{image_id}/content/`) plus published-only public stream (`GET /api/v1/catalog/marketplace/products/{product_id}/reviews/{review_id}/images/{image_id}/content/`). Sellers cannot upload/modify customer review images. Uploads fail closed (`503`) until storage, malware scanning, image limits (`M02`/`M03`), and quota (`M04`: `MEDIA_REVIEW_MAX_IMAGES_PER_REVIEW`) are configured. Review videos remain deferred.
- **Granular vendor `STAFF` permissions (`reviews.vendor.*`):** Deferred; `OWNER`-only access enforced.
- **Customer review editing/deletion & returned/refunded review policy:** Fail-closed / disabled pending policy approval.
- **Dedicated seller reply-history API endpoint:** Internal service helper exists (`get_vendor_review_reply_history()`); not exposed over HTTP yet.
