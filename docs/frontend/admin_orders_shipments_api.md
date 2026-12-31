# Admin Orders & Shipments API

> **Total operations:** 25 | **Postman collection:** [`admin_orders_shipments.postman_collection.json`](admin_orders_shipments.postman_collection.json)

Marketplace parent/suborder oversight, legacy single-store admin orders, and shipment/manual AWB tracking management (`DELIVERED` fails closed without trusted carrier verification).

## Authentication & Error Conventions

- Header: `Authorization: Bearer <access_token>` (`AccountJWTAuthentication`).
- Marketplace admin routes return `{"error_code": "lower_snake", "detail": "..."}`; `vendors/` admin routes return `{"code": "UPPER_SNAKE", "detail": "..."}`.
- Marketplace admin routes explicitly **deny** `is_superuser=True` bypass and conflicted active `VendorMembership` (`403`).

## Module: `admin_orders_marketplace` (8 ops)

- **App:** `orders` | **Status:** `IMPLEMENTED`
- **Auth:** Unaffiliated granular RBAC (`is_superuser=True` denied `403`)
- **Permissions:** `orders.marketplace.view` / `orders.marketplace.cancel / orders.suborder.view / orders.suborder.manage / orders.suborder.cancel`
- **Feature flags:** Gate-independent for internal oversight
- **Notes:** Parent orders and vendor suborders; cancellation/expiration guarded.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/orders/marketplace/` | `admin_marketplace_orders_list` | — | `—` | `AdminMarketplaceOrderList` |
| `GET` | `/api/v1/admin/orders/marketplace/suborders/` | `admin_marketplace_suborders_list` | — | `—` | `AdminSubOrderList` |
| `GET` | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/` | `admin_marketplace_suborders_retrieve` | — | `—` | `AdminSubOrderDetail` |
| `POST` | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/cancel/` | `admin_marketplace_suborders_cancel` | — | `MarketplaceCancelInput` | `AdminSubOrderDetail` |
| `GET` | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/history/` | `admin_marketplace_suborders_history` | — | `—` | `array` |
| `POST` | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/transition/` | `admin_marketplace_suborders_transition` | — | `MarketplaceSubOrderTransitionInput` | `AdminSubOrderDetail` |
| `GET` | `/api/v1/admin/orders/marketplace/{order_id}/` | `admin_marketplace_orders_retrieve` | — | `—` | `AdminMarketplaceOrderDetail` |
| `POST` | `/api/v1/admin/orders/marketplace/{order_id}/cancel/` | `admin_marketplace_orders_cancel` | — | `MarketplaceCancelInput` | `AdminMarketplaceOrderDetail` |

## Module: `admin_orders_legacy` (9 ops)

- **App:** `orders` | **Status:** `IMPLEMENTED`
- **Auth:** Staff/Admin + dynamic RBAC
- **Permissions:** `orders.*` legacy permissions
- **Feature flags:** None
- **Notes:** Legacy single-store order management (separate from marketplace orders).

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/orders/admin/` | `admin_orders_list` | customer_email, customer_id, date_from, date_to, ordering, page, page_size, payment_method, payment_status, search, status | `—` | `PaginatedAdminOrderListList` |
| `GET` | `/api/v1/orders/admin/{id}/` | `admin_orders_detail` | — | `—` | `AdminOrderDetail` |
| `POST` | `/api/v1/orders/admin/{id}/cancel/` | `admin_orders_cancel` | — | `CancelOrder` | `OrderList` |
| `POST` | `/api/v1/orders/admin/{id}/confirm/` | `admin_orders_confirm` | — | `—` | `OrderList` |
| `POST` | `/api/v1/orders/admin/{id}/deliver/` | `admin_orders_deliver` | — | `—` | `OrderList` |
| `GET` | `/api/v1/orders/admin/{id}/history/` | `admin_orders_history` | — | `—` | `array` |
| `POST` | `/api/v1/orders/admin/{id}/pack/` | `admin_orders_pack` | — | `—` | `OrderList` |
| `POST` | `/api/v1/orders/admin/{id}/process/` | `admin_orders_process` | — | `—` | `OrderList` |
| `POST` | `/api/v1/orders/admin/{id}/ship/` | `admin_orders_ship` | — | `—` | `OrderList` |

## Module: `admin_shipments` (8 ops)

- **App:** `shipping` | **Status:** `PARTIALLY_IMPLEMENTED`
- **Auth:** Unaffiliated granular RBAC (`is_superuser=True` denied `403`)
- **Permissions:** `shipping.shipment.*`
- **Feature flags:** Gate-independent admin oversight
- **Notes:** Manual AWB tracking; `DELIVERED` fails closed without trusted carrier webhook.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/shipments/` | `marketplace_admin_shipments_list` | awb_number, carrier_code, created_from, created_to, order_id, order_number, page, page_size, shipment_number, status, suborder_id, vendor_id, warehouse_id | `—` | `AdminShipmentList` |
| `POST` | `/api/v1/admin/shipments/` | `marketplace_admin_shipments_create` | — | `CreateShipmentInput` | `AdminShipmentActionResponse` |
| `GET` | `/api/v1/admin/shipments/{shipment_id}/` | `marketplace_admin_shipments_retrieve` | — | `—` | `AdminShipmentDetail` |
| `POST` | `/api/v1/admin/shipments/{shipment_id}/assign-tracking/` | `marketplace_admin_shipments_assign_tracking` | — | `AssignTrackingInput` | `AdminShipmentDetail` |
| `POST` | `/api/v1/admin/shipments/{shipment_id}/cancel/` | `marketplace_admin_shipments_cancel` | — | `ShipmentCancelInput` | `AdminShipmentActionResponse` |
| `POST` | `/api/v1/admin/shipments/{shipment_id}/ready/` | `marketplace_admin_shipments_ready` | — | `ShipmentReadyInput` | `AdminShipmentActionResponse` |
| `GET` | `/api/v1/admin/shipments/{shipment_id}/tracking/` | `marketplace_admin_shipments_tracking` | — | `—` | `array` |
| `POST` | `/api/v1/admin/shipments/{shipment_id}/transition/` | `marketplace_admin_shipments_transition` | — | `ShipmentTransitionInput` | `AdminShipmentActionResponse` |

## Quick Axios Example

```ts
import axios from "axios";

const adminApi = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const fetchList = (params?: Record<string, unknown>) =>
  adminApi.get("/api/v1/admin/orders/marketplace/", { params }).then((r) => r.data);
```


## SHIP-1 courier operations

| Method and path | Access and effect |
| --- | --- |
| GET /api/v1/admin/shipments/{shipment_id}/packing-slip/ | shipping.shipment.view. Serves the private packing PDF. |
| POST /api/v1/admin/shipments/{shipment_id}/courier-binding/ | shipping.shipment.track. Bind a provisioned pickup UUID and the provider order and shipment IDs to an existing matching Shiprocket AWB. Optional label_sha256 records an externally obtained label digest. |
| GET /api/v1/admin/shipments/{shipment_id}/courier-notices/ | shipping.shipment.view. Lists normalized notices for the shipment with page and page_size. |
| POST /api/v1/admin/shipments/{shipment_id}/courier-sync/ | shipping.shipment.track. Send notice_id to apply one accepted scan through existing lifecycle rules. A cancellation also requires shipping.shipment.cancel. |
| POST /api/v1/shipping/courier/events/{account}/ | Dedicated x-api-key, JSON and configured account. Stores normalized notices only. |

Provision a distinct account alias, confirmed scan timezone and long random webhook token via SHIPROCKET_ACCOUNTS in deployment settings. Provision CourierPickupReference using verified provider pickup IDs and names for the original warehouses. SHIPROCKET_TRACKING_ENABLED defaults to false. The callback path is provider-neutral because Shiprocket restricts URL keywords. Use HTTPS and keep callback tokens out of access logs. The endpoint acknowledges the documented test ping and ignores unknown bindings and reverse-order observations. Replays with the same bound AWB and send timestamp do not create more notices. Missing scan evidence or lifecycle gaps require review rather than inferred transitions.

The adapter prepares tracking, AWB assignment and label request data. Network transport, provider onboarding, bookings, provider polling, and label storage or download require separate approval. Existing reverse pickup, tracking, receipt and RET-1 inspection remain the authority for stock restoration. [Shiprocket webhook contract](https://apidocs.shiprocket.in/guides/webhooks/) ? [Status IDs](https://apidocs.shiprocket.in/guides/tracking-statuses/)
