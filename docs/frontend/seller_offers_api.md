# Seller Offers & Pricing API

> **Scope:** 22 operations under `/api/v1/vendor/offers/`.  
> **App:** `catalog` | **Architecture:** **Shared master catalog.** Sellers do **not** create master products or variants — they search existing approved master products/variants and create vendor-specific `VendorOffer` records with their own `seller_sku`, pricing, bulk tiers, and warehouse inventory.  
> **Feature Gate:** None on seller `/api/v1/vendor/offers/` routes (customer-facing `/api/v1/catalog/marketplace/` requires `MARKETPLACE_PUBLIC_CATALOG_ENABLED=True`).

## 1. Authentication & Authorization

- Header: `Authorization: Bearer <access_token>`.
- Active vendor **`OWNER`** only (`STAFF` denied with `403`).
- Throttles: `offers_read` (`60/minute`), `offers_write` (`30/minute`).

## 2. Endpoints (22 Unique Operations)

### Shared Master Catalog Discovery (3 ops)
| Method | Path | Operation ID | Query / Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendor/offers/masters/` | `v1_vendor_offers_masters_list` | `search` |
| `GET` | `/api/v1/vendor/offers/masters/{product_id}/` | `v1_vendor_offers_masters_retrieve` | Master product details |
| `GET` | `/api/v1/vendor/offers/masters/{product_id}/variants/` | `v1_vendor_offers_masters_variants_list` | Active variants |

### Vendor Offer Lifecycle (10 ops)
| Method | Path | Operation ID | Body / Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendor/offers/` | `v1_vendor_offers_list` | Paginated vendor offer list |
| `POST` | `/api/v1/vendor/offers/` | `v1_vendor_offers_create` | `product_id`, `variant_id`, `seller_sku` (`201`, creates `DRAFT`) |
| `GET` | `/api/v1/vendor/offers/{offer_id}/` | `v1_vendor_offers_retrieve` | Cross-vendor masked `404` |
| `PATCH` | `/api/v1/vendor/offers/{offer_id}/` | `v1_vendor_offers_partial_update` | `seller_sku` only (`product_id`/`variant_id` immutable) |
| `POST` | `/api/v1/vendor/offers/{offer_id}/submit/` | `v1_vendor_offers_submit_create` | `DRAFT → PENDING_REVIEW` |
| `POST` | `/api/v1/vendor/offers/{offer_id}/resubmit/` | `v1_vendor_offers_resubmit_create` | `REJECTED` / `WITHDRAWN → PENDING_REVIEW` |
| `POST` | `/api/v1/vendor/offers/{offer_id}/withdraw/` | `v1_vendor_offers_withdraw_create` | Withdraw `PENDING_REVIEW` |
| `POST` | `/api/v1/vendor/offers/{offer_id}/deactivate/` | `v1_vendor_offers_deactivate_create` | Seller-controlled deactivation of `APPROVED` offer |
| `POST` | `/api/v1/vendor/offers/{offer_id}/reactivate/` | `v1_vendor_offers_reactivate_create` | Reactivate seller-deactivated `APPROVED` offer (cannot override admin suspension) |
| `GET` | `/api/v1/vendor/offers/{offer_id}/history/` | `v1_vendor_offers_history_list` | Seller-safe review history |

### Offer Pricing & Bulk Tiers (9 ops)
| Method | Path | Operation ID | Query / Body / Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendor/offers/{offer_id}/prices/` | `v1_vendor_offers_prices_list` | Query: `currency`, `include_inactive` |
| `POST` | `/api/v1/vendor/offers/{offer_id}/prices/` | `v1_vendor_offers_prices_create` | `currency`, `mrp`, `selling_price`, `tax_rate_id`, `is_tax_inclusive`, `effective_from`, `effective_until`, `is_active` (`201`) |
| `GET` | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/` | `v1_vendor_offers_prices_retrieve` | Single offer price |
| `PATCH` | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/` | `v1_vendor_offers_prices_partial_update` | `mrp`, `selling_price`, `tax_rate_id`, `is_tax_inclusive`, `effective_from`, `effective_until` |
| `POST` | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/activate/` | `v1_vendor_offers_prices_activate_create` | Activate price |
| `POST` | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/deactivate/` | `v1_vendor_offers_prices_deactivate_create` | Deactivate price |
| `GET` | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/bulk-tiers/` | `v1_vendor_offers_prices_bulk_tiers_list` | Read bulk tiers |
| `PUT` | `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/bulk-tiers/` | `v1_vendor_offers_prices_bulk_tiers_update` | `{ "tiers": [...] }` — atomically replaces active tiers |
| `GET` | `/api/v1/vendor/offers/{offer_id}/price-history/` | `v1_vendor_offers_price_history_list` | Query: `currency` — append-only price history |

## 3. Validation & Business Rules

- Monetary amounts **must be Decimal strings** (e.g. `"499.00"`), with explicit ISO 4217 `currency`. Final tax-inclusive selling price cannot exceed `mrp`.
- Sellers cannot approve, reject, unsuspend, or delete offers (`POST` approval/moderation belongs to `/api/v1/admin/offers/`).
- No `DELETE` route exists on offers or prices; use `/deactivate/`.
- Note: Use `offer_id` to manage stock in [`seller_inventory_api.md`](seller_inventory_api.md).

## 4. Ready-to-Use Axios Examples

```ts
import axios from "axios";

const offers = axios.create({
  baseURL: `${process.env.NEXT_PUBLIC_API_URL}/api/v1/vendor/offers`,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const searchMasters = (search: string) =>
  offers.get("/masters/", { params: { search } }).then((r) => r.data);

export const createOffer = (payload: {
  product_id: string;
  variant_id?: string | null;
  seller_sku: string;
}) => offers.post("/", payload).then((r) => r.data);

export const submitOffer = (offerId: string) =>
  offers.post(`/${offerId}/submit/`, {}).then((r) => r.data);

export const createOfferPrice = (
  offerId: string,
  payload: {
    currency: string;
    mrp: string;
    selling_price: string;
    tax_rate_id: string;
    is_tax_inclusive: boolean;
    effective_from: string;
    effective_until?: string | null;
    is_active?: boolean;
  }
) => offers.post(`/${offerId}/prices/`, payload).then((r) => r.data);
```
