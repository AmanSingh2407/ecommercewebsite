# Seller Shipments & Fulfillment API

> **Scope:** 9 operations under `/api/v1/vendor/shipments/`.  
> **App:** `shipping` | **Error Envelope:** `{"error_code": "lower_snake", "detail": "..."}`.  
> **Feature Gate (all 7 required, default `False` → `404`):** `MARKETPLACE_PUBLIC_CATALOG_ENABLED`, `MARKETPLACE_CART_ENABLED`, `MARKETPLACE_CHECKOUT_ENABLED`, `MARKETPLACE_ORDERS_ENABLED`, `MARKETPLACE_PAYMENTS_ENABLED`, `MARKETPLACE_SHIPPING_ENABLED`, `MARKETPLACE_FULFILLMENT_ENABLED`.  
> **Carrier verification:** Manual AWBs remain unverified. Authorized synchronization of authenticated Shiprocket evidence can mark a shipment event verified after the courier integration is provisioned.

## 1. Authentication & Authorization

- Header: `Authorization: Bearer <access_token>`.
- Active vendor **`OWNER`** only (`STAFF` denied `403`; suspended vendor denied writes `403`).
- Throttles: `mkt_shipments_read` (`60/minute`), `mkt_shipments_write` (`20/minute`).

## 2. Endpoints (9 Unique Operations)

| Method | Path | Operation ID | Query / Body / Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendor/shipments/` | `marketplace_vendor_shipments_list` | Filters: `status`, `order_id`, `order_number`, `suborder_id`, `shipment_number`, `carrier_code`, `awb_number`, `created_from`, `created_to`, `page`, `page_size`. |
| `POST` | `/api/v1/vendor/shipments/` | `marketplace_vendor_shipments_create` | Body: `suborder_id`, `idempotency_key`, `items` (`201` created, `200` replay). Rejects over-shipment & unpaid/COD blocks. |
| `GET` | `/api/v1/vendor/shipments/{shipment_id}/` | `marketplace_vendor_shipments_retrieve` | Shipment detail + `items` + `tracking_events`. Cross-vendor masked `404`. |
| `POST` | `/api/v1/vendor/shipments/{shipment_id}/assign-tracking/` | `marketplace_vendor_shipments_assign_tracking` | Body: `carrier_code`, `awb_number`. Sets `tracking_verified=false`, `tracking_source="MANUAL"`. |
| `POST` | `/api/v1/vendor/shipments/{shipment_id}/ready/` | `marketplace_vendor_shipments_ready` | Optional `{ "reason": "..." }`. Moves `CREATED → READY_TO_SHIP`. |
| `POST` | `/api/v1/vendor/shipments/{shipment_id}/transition/` | `marketplace_vendor_shipments_transition` | Body: `target_status`, optional `reason`, `location`, `metadata`. **`DELIVERED` fails closed (`409 delivery_evidence_required`).** |
| `POST` | `/api/v1/vendor/shipments/{shipment_id}/cancel/` | `marketplace_vendor_shipments_cancel` | Body: `reason`. Pre-dispatch only (`CREATED`/`READY_TO_SHIP`). Does **not** restock inventory, refund payment, or cancel parent order. |
| `GET` | `/api/v1/vendor/shipments/{shipment_id}/tracking/` | `marketplace_vendor_shipments_tracking` | Append-only tracking event history. |

## 3. Allowed Status Enum & Errors

- `status`: `CREATED`, `READY_TO_SHIP`, `PICKED_UP`, `IN_TRANSIT`, `OUT_FOR_DELIVERY`, `DELIVERED`, `FAILED_ATTEMPT`, `RTO_INITIATED`, `RTO_DELIVERED`, `CANCELLED`.
- `transition` `target_status`: `PICKED_UP`, `IN_TRANSIT`, `OUT_FOR_DELIVERY`, `DELIVERED`, `FAILED_ATTEMPT`, `RTO_INITIATED`, `RTO_DELIVERED`.
- Inventory is consumed during payment finalization — creating/readying/cancelling shipments does **not** deduct or restock inventory.
- Errors: `400` invalid input/filter/forbidden field, `401` unauthenticated, `403` role/suspended vendor, `404` disabled or masked, `409` over-shipment/payment block/invalid transition/`delivery_evidence_required`, `429` throttled, `503` unavailable.

## 4. Ready-to-Use Axios Examples

```ts
import axios from "axios";

const ship = axios.create({
  baseURL: `${process.env.NEXT_PUBLIC_API_URL}/api/v1/vendor/shipments`,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const listShipments = (params?: { status?: string; suborder_id?: string; page?: number }) =>
  ship.get("/", { params }).then((r) => r.data);

export const createShipment = (payload: {
  suborder_id: string;
  idempotency_key: string;
  items: Array<{ order_item_id: string; quantity: number }>;
}) => ship.post("/", payload).then((r) => r.data);

export const assignTracking = (shipmentId: string, carrier_code: string, awb_number: string) =>
  ship.post(`/${shipmentId}/assign-tracking/`, { carrier_code, awb_number }).then((r) => r.data);

export const markReady = (shipmentId: string, reason?: string) =>
  ship.post(`/${shipmentId}/ready/`, reason ? { reason } : {}).then((r) => r.data);
```


## Packing slip and dispatch checks

GET /api/v1/vendor/shipments/{shipment_id}/packing-slip/ returns a private PDF listing the shipment's allocated quantities and SKUs. It follows the same feature gates and seller scope as shipment detail. It omits buyer contacts, addresses and prices.

Create, ready and pickup validate the original active vendor pickup warehouse and the stored delivery address. Ready and pickup require allocated items, and pickup requires carrier and AWB. A foreign shipment remains 404. The existing customer tracking API reflects accepted shipment events. Carrier RTO does not confirm return warehouse receipt or restore inventory.
