# Admin Offers & Inventory API

> **Total operations:** 14 | **Postman collection:** [`admin_offers_inventory.postman_collection.json`](admin_offers_inventory.postman_collection.json)

Marketplace offer moderation queue (`approve`, `reject`, `suspend`, `unsuspend`) and administrative offer inventory visibility/adjustments.

## Authentication & Error Conventions

- Header: `Authorization: Bearer <access_token>` (`AccountJWTAuthentication`).
- Marketplace admin routes return `{"error_code": "lower_snake", "detail": "..."}`; `vendors/` admin routes return `{"code": "UPPER_SNAKE", "detail": "..."}`.
- Marketplace admin routes explicitly **deny** `is_superuser=True` bypass and conflicted active `VendorMembership` (`403`).

## Module: `admin_offers` (8 ops)

- **App:** `catalog` | **Status:** `IMPLEMENTED`
- **Auth:** Unaffiliated granular RBAC (`is_superuser=True` denied `403`)
- **Permissions:** `catalog.offer.view` / `catalog.offer.approve / reject / suspend / unsuspend / view_history`
- **Feature flags:** None (independent of public catalog gate)
- **Notes:** Approve, reject, suspend, unsuspend vendor offers.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/offers/` | `v1_admin_offers_list` | admin_suspended, product_id, seller_disabled, status, variant_id, vendor_id | `—` | `array` |
| `GET` | `/api/v1/admin/offers/pending/` | `v1_admin_offers_pending_list` | product_id, variant_id, vendor_id | `—` | `array` |
| `GET` | `/api/v1/admin/offers/{offer_id}/` | `v1_admin_offers_retrieve` | — | `—` | `AdminOfferSummary` |
| `POST` | `/api/v1/admin/offers/{offer_id}/approve/` | `v1_admin_offers_approve_create` | — | `AdminOfferApprove` | `AdminOfferSummary` |
| `GET` | `/api/v1/admin/offers/{offer_id}/history/` | `v1_admin_offers_history_retrieve` | — | `—` | `AdminOfferHistory` |
| `POST` | `/api/v1/admin/offers/{offer_id}/reject/` | `v1_admin_offers_reject_create` | — | `AdminOfferReject` | `AdminOfferSummary` |
| `POST` | `/api/v1/admin/offers/{offer_id}/suspend/` | `v1_admin_offers_suspend_create` | — | `AdminOfferReason` | `AdminOfferSummary` |
| `POST` | `/api/v1/admin/offers/{offer_id}/unsuspend/` | `v1_admin_offers_unsuspend_create` | — | `AdminOfferReason` | `AdminOfferSummary` |

## Module: `admin_inventory` (6 ops)

- **App:** `inventory` | **Status:** `IMPLEMENTED`
- **Auth:** Unaffiliated granular RBAC (`is_superuser=True` denied `403`)
- **Permissions:** `inventory.offer.view` / `inventory.offer.manage`
- **Feature flags:** None
- **Notes:** Read-only reservation history; manual stock adjustments audited.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/inventory/` | `admin_inventory_list` | is_active, offer_id, product_id, stock_status, variant_id, vendor_id, warehouse_id | `—` | `array` |
| `GET` | `/api/v1/admin/inventory/{inventory_id}/` | `admin_inventory_detail` | — | `—` | `OfferInventoryResponse` |
| `PATCH` | `/api/v1/admin/inventory/{inventory_id}/` | `admin_inventory_update_config` | — | `PatchedOfferInventoryConfigUpdate` | `OfferInventoryResponse` |
| `POST` | `/api/v1/admin/inventory/{inventory_id}/adjust/` | `admin_inventory_adjust` | — | `OfferStockAdjust` | `OfferStockMutationResponse` |
| `GET` | `/api/v1/admin/inventory/{inventory_id}/movements/` | `admin_inventory_movements` | — | `—` | `array` |
| `GET` | `/api/v1/admin/inventory/{inventory_id}/reservations/` | `admin_inventory_reservations` | — | `—` | `array` |

## Quick Axios Example

```ts
import axios from "axios";

const adminApi = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const fetchList = (params?: Record<string, unknown>) =>
  adminApi.get("/api/v1/admin/offers/", { params }).then((r) => r.data);
```
