# Public Offers & Coupons APIs (FE-1C)

> **Base Path:** `/api/v1/promotions/marketplace/`  
> **Postman Collection:** [`public_offers_coupons.postman_collection.json`](public_offers_coupons.postman_collection.json)  
> **Feature Gate:** Requires all 8 marketplace flags (`MARKETPLACE_PUBLIC_CATALOG_ENABLED`, `MARKETPLACE_CART_ENABLED`, `MARKETPLACE_CHECKOUT_ENABLED`, `MARKETPLACE_ORDERS_ENABLED`, `MARKETPLACE_PAYMENTS_ENABLED`, `MARKETPLACE_SHIPPING_ENABLED`, `MARKETPLACE_FULFILLMENT_ENABLED`, `MARKETPLACE_PROMOTIONS_ENABLED`). All default to `False` → `404 marketplace_promotions_disabled`.  
> **Policy Gate (`INV-P05a`):** Actual coupon checkout application, reservation, stacking, and tax attribution remain **disabled** (`tax_policy_resolved=false`, `checkout_application_enabled=false`).

---

## 1. Endpoints Overview

| Method | Path | Operation ID | Auth | Purpose |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/promotions/marketplace/offers/` | `marketplace_public_offers_list` | Public (`AllowAny`) | List active, published, discoverable platform & active-vendor offers |
| `GET` | `/api/v1/promotions/marketplace/offers/{code}/` | `marketplace_public_offer_detail` | Public (`AllowAny`) | Offer details by normalized coupon code (masked `404` for hidden/invalid) |
| `POST` | `/api/v1/promotions/marketplace/preview/` | `marketplace_customer_coupon_preview` | Customer JWT (`IsActiveCustomer`) | Read-only discount preview against authenticated customer's marketplace cart |

---

## 2. Public Discovery Rules (`offers/` & `offers/{code}/`)

A coupon is publicly discoverable **only** when **all** of the following hold:
1. `is_public = True` (explicitly published — defaults to `False` so existing coupons stay private!)
2. `is_active = True`
3. `starts_at <= now` (scheduled future offers excluded)
4. `ends_at IS NULL OR ends_at > now` (expired offers excluded)
5. `owner_type == "PLATFORM"`, OR (`owner_type == "VENDOR"` and `vendor.status == "ACTIVE"`)
6. `first_order_only = False` (customer-specific / policy-unresolved first-order coupons excluded)
7. `discount_type IN ("PERCENTAGE", "FIXED_AMOUNT")` (`FREE_SHIPPING` excluded until shipping funding policy is approved)
8. Not globally exhausted (`global_usage_limit IS NULL` or active `RESERVED` + `REDEEMED` count `< global_usage_limit`)

**Never exposed publicly:** internal coupon UUID, `funding_source`, `created_by`, `is_active`, `is_public`, `global_usage_limit`, `per_customer_usage_limit`, redemption records, customer data, or vendor commission/KYC fields.

**Masked `404`:** On `GET /offers/{code}/`, any missing, private, inactive, scheduled, expired, suspended-vendor, customer-specific, policy-unresolved, or exhausted coupon returns the exact same `404 {"error_code": "offer_not_found", "detail": "Public offer not found."}` response.

---

## 3. Endpoint Contracts

### 3.1 `GET /api/v1/promotions/marketplace/offers/`

**Query Parameters (unknown or repeated params return `400`):**
- `search`: case-insensitive match on `code`, `name`, or `public_terms`
- `scope`: `PLATFORM` | `VENDOR`
- `vendor_id`: UUID (strictly filters to that active vendor's `VENDOR` offers)
- `vendor_slug`: slug (strictly filters to that active vendor's `VENDOR` offers)
- `category_id`: UUID (matches coupons targeting that category OR untargeted across categories)
- `product_id`: UUID (matches coupons targeting that product OR untargeted across products)
- `discount_type`: `PERCENTAGE` | `FIXED_AMOUNT` (`FREE_SHIPPING` rejected with `400`)
- `currency`: 3-letter ISO 4217 code (e.g., `INR`)
- `ordering`: `starts_at`, `-starts_at` (default), `ends_at`, `-ends_at`, `discount_value`, `-discount_value`, `code`, `-code`
- `page` (≥ 1, default `1`), `page_size` (1–50, default `20`)

**Response `200`:**
```json
{
  "count": 2,
  "page": 1,
  "page_size": 20,
  "discovery_only": true,
  "tax_policy_resolved": false,
  "checkout_application_enabled": false,
  "results": [
    {
      "code": "PLAT10",
      "name": "Platform 10 Percent",
      "description": "Platform-wide festive discount",
      "public_terms": "Minimum cart value INR 500.",
      "scope": "PLATFORM",
      "vendor": null,
      "discount_type": "PERCENTAGE",
      "discount_value": "10.00",
      "currency": "INR",
      "min_purchase_amount": "500.00",
      "max_discount_amount": "200.00",
      "starts_at": "2026-12-29T10:00:00Z",
      "ends_at": "2027-01-09T10:00:00Z",
      "eligibility_scope": {
        "applies_to_all_products": true,
        "applies_to_all_categories": true,
        "products": [],
        "categories": []
      },
      "discovery_only": true,
      "tax_policy_resolved": false,
      "checkout_application_enabled": false
    }
  ]
}
```

### 3.2 `GET /api/v1/promotions/marketplace/offers/{code}/`

Path parameter `code` is trimmed and uppercased before lookup (e.g. `book100` → `BOOK100`). Returns a single offer object with the same structure as items in `results[]` above. For vendor-scoped offers, `vendor` contains strictly public storefront fields (`id`, `store_name`, `slug`), and `eligibility_scope.products`/`categories` contain only active targeted entities.

### 3.3 `POST /api/v1/promotions/marketplace/preview/` (Existing — Preserved)

**Request Body:**
```json
{
  "coupon_code": "PLAT10"
}
```
**Response `200` (eligible example):**
```json
{
  "coupon_code": "PLAT10",
  "discount_type": "PERCENTAGE",
  "eligible": true,
  "eligible_subtotal": "1000.00",
  "estimated_discount": "100.00",
  "currency": "INR",
  "reason": null,
  "tax_policy_resolved": false,
  "checkout_application_enabled": false
}
```
**Response `200` (ineligible soft reason example):**
```json
{
  "coupon_code": "PLAT10",
  "discount_type": null,
  "eligible": false,
  "eligible_subtotal": "0.00",
  "estimated_discount": "0.00",
  "currency": "",
  "reason": "min_purchase_not_met",
  "tax_policy_resolved": false,
  "checkout_application_enabled": false
}
```
Possible soft `reason` values: `coupon_not_found`, `coupon_inactive`, `coupon_not_started`, `coupon_expired`, `currency_mismatch`, `vendor_not_active`, `global_usage_limit_exceeded`, `customer_usage_limit_exceeded`, `no_eligible_items`, `min_purchase_not_met`, `free_shipping_policy_unresolved`, `first_order_policy_unresolved`.

---

## 4. Complete Frontend Workflow (Discovery → Preview → Checkout)

1. **Public Offer Discovery (Unauthenticated or Authenticated):**
   - Call `GET /api/v1/promotions/marketplace/offers/` (optionally filtered by `vendor_slug`, `category_id`, `product_id`, or `scope`).
   - Show an informational badge if needed — **never** treat a listed offer as guaranteed eligible for a specific customer's cart (`discovery_only: true`).
2. **Offer Details Modal / Terms:**
   - Call `GET /api/v1/promotions/marketplace/offers/{code}/` to display `public_terms`, `min_purchase_amount`, `max_discount_amount`, validity window, and eligible vendor/product/category scope.
3. **Cart Coupon Entry & Preview (Authenticated Customer Only):**
   - Customers can enter either a discovered offer code **or** a private/VIP coupon code (private coupons are intentionally hidden from `offers/` but still validated by `preview/`).
   - Call `POST /api/v1/promotions/marketplace/preview/` with `{"coupon_code": "..."}`.
   - Display `estimated_discount` strictly as an **estimate** — handle `eligible: false` gracefully by mapping `reason` to user-friendly copy.
4. **Checkout Validation (`INV-P05a` Fail-Closed Gate):**
   - Whenever `checkout_application_enabled === false` or `tax_policy_resolved === false`, **do NOT submit the coupon to checkout totals or deduct it from payable amounts.**
   - Show a clear informational notice that coupon checkout application is not yet enabled pending tax/discount allocation policy approval (`INV-P05a`).
   - Backend checkout continues to reject live coupon application with `409 coupon_checkout_integration_disabled`.

---

## 5. Publishing Offers (Vendor & Admin)

Existing coupon creation and update APIs (`/api/v1/vendor/coupons/` and `/api/v1/admin/promotions/marketplace/coupons/`) now accept two optional fields:
- `is_public` (boolean, default `false`) — explicitly opt a coupon into public discovery.
- `public_terms` (string, max 2000 chars, default `""`) — customer-facing terms shown on public offer cards.
