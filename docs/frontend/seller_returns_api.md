# Seller Returns API (Read-Only)

> **Scope:** 5 **read-only** operations under `/api/v1/vendor/returns/`.  
> **App:** `orders` | **Feature Gate:** `MARKETPLACE_RETURNS_ENABLED=True` (default `False` → `404`).  
> **Important Limitation:** Seller return approval, rejection, reverse-pickup scheduling, inspection, and **refund execution are NOT exposed to sellers** (admin-controlled / `POLICY_BLOCKED`, and `PAYMENTS_REFUNDS_ENABLED=False`).

## 1. Authentication & Authorization

- Header: `Authorization: Bearer <access_token>`.
- Active vendor **`OWNER`** with RBAC permission **`orders.return.view`**.
- Throttle: `vendor_returns_read` (`60/minute`).

## 2. Endpoints (5 Unique Read-Only Operations)

| Method | Path | Operation ID | Query / Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendor/returns/` | `vendor_returns_list` | Filters: `status`, `suborder_id`, `reason_id`, `date_from`, `date_to`, `page`, `page_size`. |
| `GET` | `/api/v1/vendor/returns/{return_id}/` | `vendor_returns_detail` | Fields: `id`, `reference`, `suborder_number`, `reason_code`, `requested_at`, `status`. |
| `GET` | `/api/v1/vendor/returns/{return_id}/history/` | `vendor_returns_history` | Paginated return event history. |
| `GET` | `/api/v1/vendor/returns/{return_id}/items/` | `vendor_returns_items` | Paginated returned items for the vendor suborder. |
| `GET` | `/api/v1/vendor/returns/{return_id}/tracking/` | `vendor_returns_tracking` | Paginated reverse-pickup tracking events. |

## 3. Return Status Enum & Unavailable Actions

- `status`: `REQUESTED`, `UNDER_REVIEW`, `APPROVED`, `REJECTED`, `RECEIVED`, `UNDER_INSPECTION`, `ACCEPTED`, `PARTIALLY_ACCEPTED`, `INSPECTION_REJECTED`, `CANCELLED`, `COMPLETED`.
- **Not available to sellers:** Approve, reject, refund, issue credit note, upload/download return evidence, or schedule reverse pickups (do **not** render seller mutation buttons).
- Errors: `400` invalid request, `401` unauthenticated, `403` access denied, `404` disabled/unavailable, `409` conflict, `429` throttled, `503` service unavailable.

## 4. Ready-to-Use Axios Examples

```ts
import axios from "axios";

const returnsApi = axios.create({
  baseURL: `${process.env.NEXT_PUBLIC_API_URL}/api/v1/vendor/returns`,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const listVendorReturns = (params?: {
  status?: string;
  suborder_id?: string;
  date_from?: string;
  date_to?: string;
  page?: number;
  page_size?: number;
}) => returnsApi.get("/", { params }).then((r) => r.data);

export const getVendorReturn = (returnId: string) =>
  returnsApi.get(`/${returnId}/`).then((r) => r.data);

export const getVendorReturnItems = (returnId: string) =>
  returnsApi.get(`/${returnId}/items/`).then((r) => r.data);
```

## Return evidence and refunds

- GET /api/v1/vendor/returns/{return_id}/evidence/ lists customer evidence metadata for this seller's return.
- GET /api/v1/vendor/returns/{return_id}/refunds/ lists recorded refund statuses and allocations attributed to this seller's suborder.

Both use the existing OWNER and return-view rules and accept page and page_size. A missing or foreign return returns 404. Refund status comes from the existing payment ledger. An empty list means there are no linked refund records.
