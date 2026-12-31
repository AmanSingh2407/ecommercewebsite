# Seller Warehouses API

> **Scope:** 10 operations under `/api/v1/vendors/warehouses/` (nested inside `vendors/urls.py`, counted separately from the 28 non-warehouse `/api/v1/vendors/` ops).  
> **App:** `warehouses` | **Error Envelope:** `{"code": "UPPER_SNAKE", "detail": "..."}`.  
> **Feature Gate:** Encrypted contact/address writes require `VENDOR_SENSITIVE_WRITES_ENABLED=True` (default `False` → `503`).

## 1. Authentication & Role Visibility

- Header: `Authorization: Bearer <access_token>`.
- Reads (`GET`): active vendor member (`OWNER` or `STAFF`). On detail reads, **`OWNER`** receives audited masked contact/address; **`STAFF`** receives `contact: null` and `address: null`.
- Writes (`POST`/`PATCH`): eligible active vendor **`OWNER`** only.
- Throttles: `vendors_read` (`60/minute`), `vendors_write` (`20/minute`).

## 2. Endpoints (10 Unique Operations)

| Method | Path | Operation ID | Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendors/warehouses/` | `v1_vendors_warehouses_list` | Filters: `state` (`PENDING`, `ACTIVE`, `INACTIVE`, `REJECTED`), `pickup`, `returns`, `search` (label/city/region), `ordering`, `page`, `page_size` (default `20`, max `100`). |
| `POST` | `/api/v1/vendors/warehouses/` | `v1_vendors_warehouses_create` | Creates a `PENDING` site with `pickup` and/or `returns` enabled (`201`). |
| `GET` | `/api/v1/vendors/warehouses/default-pickup/` | `v1_vendors_warehouses_default_pickup_retrieve` | Returns `{ "warehouse": ... \| null }`. |
| `GET` | `/api/v1/vendors/warehouses/default-return/` | `v1_vendors_warehouses_default_return_retrieve` | Returns `{ "warehouse": ... \| null }`. |
| `GET` | `/api/v1/vendors/warehouses/{warehouse_id}/` | `v1_vendors_warehouses_retrieve` | Detail with owner-masked / staff-null contact & address. |
| `PATCH` | `/api/v1/vendors/warehouses/{warehouse_id}/` | `v1_vendors_warehouses_partial_update` | Edit site; **only `PENDING` addresses may change**. |
| `POST` | `/api/v1/vendors/warehouses/{warehouse_id}/deactivate/` | `v1_vendors_warehouses_deactivate_create` | Body: `{ "reason_code": "..." }`. Moves `ACTIVE → INACTIVE` and clears defaults with no fallback. |
| `POST` | `/api/v1/vendors/warehouses/{warehouse_id}/replace/` | `v1_vendors_warehouses_replace_create` | Creates a new `PENDING` site; optional `deactivate_old: true` retires the `ACTIVE` original (`201`). |
| `POST` | `/api/v1/vendors/warehouses/{warehouse_id}/set-default-pickup/` | `v1_vendors_warehouses_set_default_pickup_create` | Selects an `ACTIVE` pickup-enabled site. |
| `POST` | `/api/v1/vendors/warehouses/{warehouse_id}/set-default-return/` | `v1_vendors_warehouses_set_default_return_create` | Selects an `ACTIVE` return-enabled site. |

## 3. Validation Rules & Lifecycle Restrictions

- Required on create/replace: `label`, `contact_name`, `contact_phone`, `address_line1`, `city`, `region`, `postal_code`, `country` (ISO 2-letter code). Optional: `address_line2`, `pickup`, `returns` (at least one purpose must be enabled).
- Case-insensitive duplicate active warehouse names within the same vendor return `409`.
- Cross-vendor IDs return masked `404`.
- Sellers cannot self-activate (`PENDING → ACTIVE`) or delete warehouses; activation is admin-controlled (`/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/activate/`).
- No `DELETE` route exists; use `/deactivate/`.

## 4. Ordering & Error Responses

- `ordering`: `created_at`, `-created_at`, `updated_at`, `-updated_at`, `label`, `-label`, `city`, `-city`, `region`, `-region`, `state`, `-state`.
- Errors: `400` invalid fields/country/postal/filter, `401` unauthenticated, `403` membership/OWNER required, `404` unavailable, `409` duplicate label/invalid transition/default conflict, `415` JSON required, `429` throttled, `503` sensitive writes disabled.

## 5. Ready-to-Use Axios Examples

```ts
import axios from "axios";

const wh = axios.create({
  baseURL: `${process.env.NEXT_PUBLIC_API_URL}/api/v1/vendors/warehouses`,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const listWarehouses = (params?: {
  state?: "PENDING" | "ACTIVE" | "INACTIVE" | "REJECTED";
  pickup?: boolean;
  returns?: boolean;
  search?: string;
  ordering?: string;
  page?: number;
  page_size?: number;
}) => wh.get("/", { params }).then((r) => r.data);

export const createWarehouse = (payload: {
  label: string;
  contact_name: string;
  contact_phone: string;
  address_line1: string;
  address_line2?: string;
  city: string;
  region: string;
  postal_code: string;
  country: string;
  pickup: boolean;
  returns: boolean;
}) => wh.post("/", payload).then((r) => r.data);

export const setDefaultPickup = (warehouseId: string) =>
  wh.post(`/${warehouseId}/set-default-pickup/`, {}).then((r) => r.data);

export const deactivateWarehouse = (warehouseId: string, reason_code?: string) =>
  wh.post(`/${warehouseId}/deactivate/`, reason_code ? { reason_code } : {}).then((r) => r.data);
```

## Warehouse Document Capabilities (SPA-12G — `M11` Policy-Blocked)

`GET /api/v1/vendors/warehouses/{warehouse_id}/documents/` (active `OWNER` only; `STAFF` denied `403`, cross-vendor `404`, `Cache-Control: private, no-store`).

Returns policy-neutral capability metadata (`policy_blocked: true`, `upload_enabled: false`, `required_document_types: []`, `blocks_warehouse_approval: false`, `unavailable_reason: "warehouse_document_policy_unapproved"`). No mandatory document types are invented and existing warehouse workflows remain unblocked pending `SPA-12A M11` approval.
