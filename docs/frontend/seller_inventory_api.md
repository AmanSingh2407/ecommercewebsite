# Seller Inventory API

> **Scope:** 11 operations under `/api/v1/vendor/inventory/`.  
> **App:** `inventory` | **Ownership:** Offer + warehouse level, strictly derived server-side from the authenticated active vendor `OWNER`.  
> **Feature Gate:** None on seller inventory endpoints.

## 1. Authentication & Authorization

- Header: `Authorization: Bearer <access_token>`.
- Active vendor **`OWNER`** only (`STAFF` denied with `403`).
- Throttles: `vendor_inventory_read` (`60/minute`), `vendor_inventory_write` (`30/minute`).

## 2. Endpoints (11 Unique Operations)

| Method | Path | Operation ID | Query / Body / Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendor/inventory/` | `vendor_inventory_list` | Filters: `offer_id`, `warehouse_id`, `product_id`, `variant_id`, `is_active`, `stock_status`. |
| `POST` | `/api/v1/vendor/inventory/` | `vendor_inventory_create` | `offer_id`, `warehouse_id`, optional `initial_quantity`, `low_stock_threshold`, `is_active`, `reason` (`201`). |
| `GET` | `/api/v1/vendor/inventory/offers/{offer_id}/availability/` | `vendor_offer_availability` | Query: `quantity`, `warehouse_id`. Returns aggregate & per-warehouse availability. |
| `GET` | `/api/v1/vendor/inventory/{inventory_id}/` | `vendor_inventory_detail` | Single offer inventory record. |
| `PATCH` | `/api/v1/vendor/inventory/{inventory_id}/` | `vendor_inventory_update_config` | `low_stock_threshold`, `is_active` only (cannot overwrite quantities directly). |
| `POST` | `/api/v1/vendor/inventory/{inventory_id}/stock-in/` | `vendor_inventory_stock_in` | `quantity`, optional `reason`, `reference_type`, `reference_id`. Returns `{ inventory, movement }`. |
| `POST` | `/api/v1/vendor/inventory/{inventory_id}/stock-out/` | `vendor_inventory_stock_out` | Removes unreserved physical stock (`quantity`, optional `reason`, `reference_type`, `reference_id`). |
| `POST` | `/api/v1/vendor/inventory/{inventory_id}/adjust/` | `vendor_inventory_adjust` | `new_quantity`, `reason` (mandatory), optional `reference_type`, `reference_id`. |
| `POST` | `/api/v1/vendor/inventory/{inventory_id}/damage/` | `vendor_inventory_damage` | `quantity`, `reason` (mandatory), optional `reference_type`, `reference_id`. |
| `GET` | `/api/v1/vendor/inventory/{inventory_id}/movements/` | `vendor_inventory_movements` | Append-only movement history. |
| `GET` | `/api/v1/vendor/inventory/{inventory_id}/reservations/` | `vendor_inventory_reservations` | Read-only reservation history. |

## 3. Server-Derived Quantities & Restrictions

- `quantity`, `reserved_quantity`, `available_quantity`, `stock_status`, and `can_fulfill_from_single_warehouse` are **always server-derived**. Never submit `reserved_quantity` or `available_quantity`.
- Stock-out/adjust cannot reduce physical stock below `reserved_quantity` (`409`).
- Reservations are created/consumed automatically by checkout/payment services; sellers have read-only access to `/reservations/`.
- Errors: `400` invalid input/filter, `401` unauthenticated, `403` permission denied, `404` not found/cross-vendor masked, `409` duplicate/insufficient stock/conflict.

## 4. Ready-to-Use Axios Examples

```ts
import axios from "axios";

const inv = axios.create({
  baseURL: `${process.env.NEXT_PUBLIC_API_URL}/api/v1/vendor/inventory`,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const listInventory = (params?: {
  offer_id?: string;
  warehouse_id?: string;
  stock_status?: string;
  is_active?: boolean;
}) => inv.get("/", { params }).then((r) => r.data);

export const stockIn = (inventoryId: string, quantity: number, reason: string) =>
  inv.post(`/${inventoryId}/stock-in/`, { quantity, reason }).then((r) => r.data);

export const adjustStock = (inventoryId: string, new_quantity: number, reason: string) =>
  inv.post(`/${inventoryId}/adjust/`, { new_quantity, reason }).then((r) => r.data);

export const getMovements = (inventoryId: string) =>
  inv.get(`/${inventoryId}/movements/`).then((r) => r.data);
```
