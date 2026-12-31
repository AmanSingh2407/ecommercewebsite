# Seller Discounts & Coupons API (SPA-8)

> **Important architectural boundary:** These endpoints manage **vendor-owned, vendor-funded coupon configurations** only. Checkout coupon application, automatic order discounts, stacking, `FREE_SHIPPING` allocation, `first_order_only` qualification, and live redemption confirmation remain **disabled (fail-closed)** pending business policy approval. All customer-facing and vendor coupon endpoints are gated behind all eight marketplace feature flags (default `False` → `404 marketplace_promotions_disabled`).

## 1. Authentication, Authorization & Isolation

- Base prefix: `/api/v1/vendor/coupons/`
- Requires `Authorization: Bearer <access_token>` for an active **`OWNER`** membership. `STAFF` accounts receive `403`.
- Ownership (`owner_type="VENDOR"`, `vendor_id`) and funding (`funding_source="VENDOR"`) are derived strictly server-side. Never send `vendor_id`, `owner_type`, `funding_source`, or `created_by`.
- Cross-vendor and platform coupons return masked `404`.
- Suspended/inactive vendors retain read-only `GET` access (`allowed_actions: []`), while `POST`/`PATCH` mutations return `403 vendor_not_active`.
- No `DELETE` endpoint exists; deactivate coupons instead.
- Responses include `Cache-Control: private, no-store`.
- Throttles: `mkt_promotions_read` on `GET`, `mkt_promotions_write` on `POST`/`PATCH`.

## 2. Endpoints Overview

| Method | Path | Operation ID | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendor/coupons/summary/` | `marketplace_vendor_coupons_summary` | Server-derived coupon counts & confirmed redemptions grouped by currency |
| `GET` | `/api/v1/vendor/coupons/` | `marketplace_vendor_coupons_list` | Paginated, filtered list of the vendor's coupons |
| `POST` | `/api/v1/vendor/coupons/` | `marketplace_vendor_coupons_create` | Create a vendor-owned, vendor-funded coupon |
| `GET` | `/api/v1/vendor/coupons/{coupon_id}/` | `marketplace_vendor_coupons_retrieve` | Retrieve a single vendor-owned coupon |
| `PATCH` | `/api/v1/vendor/coupons/{coupon_id}/` | `marketplace_vendor_coupons_partial_update` | Update mutable fields only (protected fields rejected `400`) |
| `POST` | `/api/v1/vendor/coupons/{coupon_id}/activate/` | `marketplace_vendor_coupons_activate` | Activate an unexpired vendor coupon |
| `POST` | `/api/v1/vendor/coupons/{coupon_id}/deactivate/` | `marketplace_vendor_coupons_deactivate` | Deactivate a vendor coupon (idempotent) |

## 3. Coupon Summary

`GET /api/v1/vendor/coupons/summary/`

```json
{
  "vendor_status": "ACTIVE",
  "as_of": "2026-12-28T13:30:00Z",
  "total_coupons": 3,
  "active_coupons": 1,
  "scheduled_coupons": 1,
  "expired_coupons": 1,
  "inactive_coupons": 0,
  "redeemed_count": 0,
  "redeemed_discount_by_currency": [],
  "redemption_analytics_available": false,
  "checkout_application_enabled": false
}
```

Redemption totals are always grouped per ISO 4217 currency (`[{ "currency": "INR", "redemption_count": 1, "total_discount": "120.50" }]`) and never summed across currencies. Because checkout redemption confirmation is not yet active, `redemption_analytics_available` is `false`.

## 4. List & Filter Coupons

`GET /api/v1/vendor/coupons/`

Supported query parameters (unknown parameters return `400 invalid_filter`):

- `code` — exact normalized coupon code match
- `search` — case-insensitive partial match on `code` or `name`
- `currency` — 3-letter ISO 4217 currency code
- `is_active` — `true`/`false`
- `effective_status` — `ACTIVE`, `SCHEDULED`, `EXPIRED`, `INACTIVE` (derived from server clock)
- `discount_type` — `PERCENTAGE`, `FIXED_AMOUNT`, `FREE_SHIPPING`
- `valid_from` / `valid_to` — ISO date (`YYYY-MM-DD`)
- `expired` — `true`/`false`
- `ordering` — `created_at`, `-created_at` (default), `starts_at`, `-starts_at`, `ends_at`, `-ends_at`, `code`, `-code`, `discount_value`, `-discount_value` (tie-broken by `-id`)
- `page` (default `1`), `page_size` (default `20`, max `50`)

## 5. Coupon Response Shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "SAVE15",
  "name": "Save Fifteen Percent",
  "description": "",
  "owner_type": "VENDOR",
  "funding_source": "VENDOR",
  "discount_type": "PERCENTAGE",
  "discount_value": "15.00",
  "currency": "INR",
  "min_purchase_amount": "500.00",
  "max_discount_amount": "200.00",
  "starts_at": "2026-12-28T12:00:00Z",
  "ends_at": "2027-01-04T12:00:00Z",
  "is_active": true,
  "effective_status": "ACTIVE",
  "allowed_actions": ["update", "deactivate"],
  "global_usage_limit": 100,
  "per_customer_usage_limit": 2,
  "first_order_only": false,
  "target_product_ids": [],
  "target_category_ids": [],
  "created_at": "2026-12-28T13:00:00Z",
  "updated_at": "2026-12-28T13:00:00Z"
}
```

- `effective_status` is derived server-side: `EXPIRED` (`ends_at <= now`), `INACTIVE` (`!is_active`), `SCHEDULED` (`is_active && starts_at > now`), or `ACTIVE`.
- `allowed_actions` is authoritative: `[]` when vendor is not `ACTIVE`; otherwise `["update"]` plus `"deactivate"` (when `is_active`) or `"activate"` (when inactive and not expired).
- `FREE_SHIPPING` and `first_order_only` can be stored in configuration, but preview/checkout fail closed with `409 free_shipping_policy_unresolved` / `409 first_order_policy_unresolved`.

## 6. Create & Update Rules

- **Create (`POST /api/v1/vendor/coupons/`)**:
  - `code` (3–64 chars, auto-uppercased, `A-Z`, `0-9`, `_`, `-`, globally unique).
  - `PERCENTAGE`: `discount_value` in `(0.00, 100.00]`.
  - `FIXED_AMOUNT`: `discount_value > 0.00` and `currency` required.
  - `FREE_SHIPPING`: `discount_value == 0.00`.
  - `currency` is required whenever `min_purchase_amount > 0` or `max_discount_amount` is provided.
  - `ends_at` (optional) must be strictly after `starts_at`.
  - `per_customer_usage_limit` (optional) must be `<= global_usage_limit` when both are set.
  - `target_product_ids` and `target_category_ids` must reference existing catalog UUIDs (`400 invalid_coupon` otherwise).
- **Update (`PATCH /api/v1/vendor/coupons/{coupon_id}/`)**:
  - Mutable fields only: `name`, `description`, `discount_value`, `min_purchase_amount`, `max_discount_amount`, `starts_at`, `ends_at`, `global_usage_limit`, `per_customer_usage_limit`, `first_order_only`.
  - Protected fields (`code`, `owner_type`, `funding_source`, `vendor_id`, `discount_type`, `currency`, `is_active`, `created_by`, etc.) are rejected with `400`.
- **Audit History:** All vendor coupon creations, meaningful updates, activations, and deactivations append immutable `VendorStatusHistory` records (`COUPON_CREATED`, `COUPON_UPDATED`, `COUPON_ACTIVATED`, `COUPON_DEACTIVATED`) with zero customer PII.

## 7. Ready-to-Use Axios Examples

```ts
import axios from "axios";

const api = axios.create({
  baseURL: `${process.env.NEXT_PUBLIC_API_URL}/api/v1/vendor/coupons`,
  headers: { Authorization: `Bearer ${accessToken}` },
});

// 1. Fetch coupon summary cards
export const getCouponSummary = () => api.get("/summary/").then((r) => r.data);

// 2. List coupons with filters & ordering
export const listCoupons = (params?: {
  search?: string;
  effective_status?: "ACTIVE" | "SCHEDULED" | "EXPIRED" | "INACTIVE";
  discount_type?: "PERCENTAGE" | "FIXED_AMOUNT" | "FREE_SHIPPING";
  currency?: string;
  ordering?: string;
  page?: number;
  page_size?: number;
}) => api.get("/", { params }).then((r) => r.data);

// 3. Create coupon
export const createCoupon = (payload: {
  code: string;
  name: string;
  description?: string;
  discount_type: "PERCENTAGE" | "FIXED_AMOUNT" | "FREE_SHIPPING";
  discount_value: string;
  currency?: string;
  min_purchase_amount?: string;
  max_discount_amount?: string | null;
  starts_at: string;
  ends_at?: string | null;
  is_active?: boolean;
  global_usage_limit?: number | null;
  per_customer_usage_limit?: number | null;
  first_order_only?: boolean;
  target_product_ids?: string[];
  target_category_ids?: string[];
}) => api.post("/", payload).then((r) => r.data);

// 4. Retrieve single coupon
export const getCoupon = (couponId: string) =>
  api.get(`/${couponId}/`).then((r) => r.data);

// 5. Update mutable coupon fields
export const updateCoupon = (
  couponId: string,
  patch: Partial<{
    name: string;
    description: string;
    discount_value: string;
    min_purchase_amount: string;
    max_discount_amount: string | null;
    starts_at: string;
    ends_at: string | null;
    global_usage_limit: number | null;
    per_customer_usage_limit: number | null;
    first_order_only: boolean;
  }>
) => api.patch(`/${couponId}/`, patch).then((r) => r.data);

// 6. Activate coupon
export const activateCoupon = (couponId: string) =>
  api.post(`/${couponId}/activate/`, {}).then((r) => r.data);

// 7. Deactivate coupon
export const deactivateCoupon = (couponId: string) =>
  api.post(`/${couponId}/deactivate/`, {}).then((r) => r.data);
```
