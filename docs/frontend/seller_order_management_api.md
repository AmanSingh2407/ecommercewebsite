# Seller order management

## A. Authentication and local setup

Send `Authorization: Bearer <access_token>` on every request and `Content-Type: application/json` on POST. Use an active account with a current, unrevoked OWNER membership. STAFF and unaffiliated administrators have no seller access. No separate admin permission is needed. The server chooses the vendor. An inactive business can retain historical access through an eligible owner. Writes require ACTIVE business status. Never send `vendor_id`.

For a disposable development instance with synthetic data, the four order gates must all be true.

```dotenv
MARKETPLACE_PUBLIC_CATALOG_ENABLED=true
MARKETPLACE_CART_ENABLED=true
MARKETPLACE_CHECKOUT_ENABLED=true
MARKETPLACE_ORDERS_ENABLED=true
MARKETPLACE_PAYMENTS_ENABLED=false
MARKETPLACE_SHIPPING_ENABLED=false
MARKETPLACE_FULFILLMENT_ENABLED=false
```

This configuration keeps shipment routes closed. Even shipment reads require **all seven** flags true. Use isolated test overrides with external payments and purchasing disconnected for shipment integration. Do not apply these settings to shared or production environments. The default for each flag is false. Historical access inherits purchasing gates. There is no separate seller read switch. Authentication and permission checks precede the gate.

All URLs below use the API origin. Responses are private and marked no-store. Avoid persistent caching or logging tokens, addresses and contacts. Default scoped limits for each resource family are 60 reads and 20 writes per minute. Deployment overrides and global throttles may also apply.

## B. Seller orders list

**GET `/api/v1/vendor/orders/`** returns `VendorSubOrderListSerializer`. Query parameters are optional. Omit empty inputs. Unknown and repeated keys fail validation.

| Parameter | Meaning |
|---|---|
| search | Case-insensitive substring of parent number, suborder number or shipping recipient name, up to 150 characters. No phone or email lookup. |
| order_number, suborder_number | Separate case-insensitive substring filters, up to 100 characters each |
| status | Exact suborder state from section D |
| payment_status | Parent UNPAID, PENDING, PAID, FAILED, PARTIALLY_REFUNDED or REFUNDED |
| warehouse_id | Warehouse UUID within the seller scope |
| date_from, date_to | Inclusive suborder creation dates, YYYY-MM-DD in Asia/Kolkata. Start must precede or equal end. |
| ordering | created_at, grand_total, suborder_number or status. Prefix with - for descending. Default -created_at. UUID descending breaks ties. |
| page, page_size | 1-based page up to 2147483647. Size 1?50, default 20. Out-of-range pages return empty results. |

```http
GET /api/v1/vendor/orders/?search=Sample
GET /api/v1/vendor/orders/?order_number=TEST&suborder_number=SUB&status=PENDING&payment_status=PENDING
GET /api/v1/vendor/orders/?date_from=2026-12-01&date_to=2026-12-31&ordering=-grand_total&page=2&page_size=10
```

Filters combine with AND. Search alternatives combine with OR inside the seller scope. Reset page to 1 after changing filters. Successful list response (200)

```json
{
  "count": 1,
  "page": 1,
  "page_size": 20,
  "results": [
    {
      "id": "388d4808-5a88-4201-84df-fa3f2e24de6b",
      "suborder_number": "SUB-101",
      "order_number": "TEST-101",
      "warehouse_id": "f06194ef-be0f-434b-baa6-59a844166fa7",
      "status": "PENDING",
      "currency": "INR",
      "grand_total": "200.00",
      "shipping_method_code": "STD",
      "shipping_method_name": "Standard",
      "estimated_min_days": 2,
      "estimated_max_days": 5,
      "created_at": "2026-12-28T17:27:13.209816+05:30",
      "subtotal": "200.00",
      "discount_total": "0.00",
      "coupon_discount_total": "0.00",
      "tax_total": "0.00",
      "shipping_charge": "0.00",
      "shipping_discount": "0.00",
      "shipping_tax": "0.00",
      "cod_fee": "0.00",
      "cod_tax": "0.00",
      "customer_display_name": "Sample Recipient",
      "order_date": "2026-12-28T17:27:13.206408+05:30",
      "item_count": 1,
      "total_quantity": 2,
      "payment_method": "ONLINE",
      "payment_status": "PENDING",
      "allowed_actions": [
        "cancel"
      ]
    }
  ]
}
```

## C. Order details and timeline

**GET `/api/v1/vendor/orders/{suborder_id}/`** takes the list row's `id` UUID. Successful `VendorSubOrderDetailSerializer` response (200)

```json
{
  "id": "388d4808-5a88-4201-84df-fa3f2e24de6b",
  "suborder_number": "SUB-101",
  "order_number": "TEST-101",
  "warehouse_id": "f06194ef-be0f-434b-baa6-59a844166fa7",
  "status": "PENDING",
  "currency": "INR",
  "grand_total": "200.00",
  "shipping_method_code": "STD",
  "shipping_method_name": "Standard",
  "estimated_min_days": 2,
  "estimated_max_days": 5,
  "created_at": "2026-12-28T17:27:13.209816+05:30",
  "subtotal": "200.00",
  "discount_total": "0.00",
  "coupon_discount_total": "0.00",
  "tax_total": "0.00",
  "shipping_charge": "0.00",
  "shipping_discount": "0.00",
  "shipping_tax": "0.00",
  "cod_fee": "0.00",
  "cod_tax": "0.00",
  "customer_display_name": "Sample Recipient",
  "order_date": "2026-12-28T17:27:13.206408+05:30",
  "item_count": 1,
  "total_quantity": 2,
  "payment_method": "ONLINE",
  "payment_status": "PENDING",
  "allowed_actions": [
    "cancel"
  ],
  "carrier_name": "",
  "cancellation_reason": "",
  "confirmed_at": null,
  "shipped_at": null,
  "delivered_at": null,
  "cancelled_at": null,
  "mrp_total": "200.00",
  "shipping_address": {
    "full_name": "Sample Recipient",
    "phone": "+910000000000",
    "address_line_1": "1 Example Road",
    "address_line_2": "",
    "landmark": "",
    "city": "Pune",
    "state": "Maharashtra",
    "postal_code": "411001",
    "country": "India"
  },
  "fulfillment": {
    "ordered_qty": 2,
    "allocated_qty": 0,
    "remaining_qty": 2,
    "packed_qty": 0,
    "shipped_qty": 0,
    "delivered_qty": 0,
    "rto_qty": 0,
    "is_partially_allocated": false,
    "is_partially_packed": false,
    "is_partially_shipped": false,
    "is_partially_delivered": false,
    "has_rto": false
  },
  "items": [
    {
      "id": "4357bd8b-654f-40b9-b37f-6e2fc384febf",
      "offer_id": "d925c263-0367-4b6d-bd67-96e379d421a8",
      "product_id": "87c5c7ea-6714-4c81-8cb7-5f77d5589657",
      "variant_id": "e500e123-503a-45f1-ae4b-5b9d6fd528d4",
      "seller_sku": "CUP",
      "product_name": "Sample cup",
      "product_sku": "CUP1",
      "variant_sku": "BLUE",
      "variant_attributes": {
        "color": "Blue"
      },
      "quantity": 2,
      "unit_mrp": "100.00",
      "unit_selling_price": "100.00",
      "unit_base_price": "100.00",
      "unit_tax_amount": "0.00",
      "tax_percentage": "0.00",
      "tax_rate_code": "",
      "hsn_sac_code": "",
      "is_tax_inclusive": false,
      "line_subtotal": "200.00",
      "line_discount": "0.00",
      "line_tax": "0.00",
      "line_total": "200.00",
      "product_image": null
    }
  ]
}
```

The shipping recipient can differ from the purchaser. Use the shipping phone solely for fulfillment. A missing address yields null. Billing, account email, private notes, parent totals, gateway records and other sellers' data are excluded. Free-text reasons are blanked on seller reads. Product images prefer the saved item value, then a current primary variant or product image. Handle null and relative paths.

**GET `/api/v1/vendor/orders/{suborder_id}/items/`** returns the same `items` array directly (SellerOrderItemSerializer). Skip this call when detail is loaded.

**GET `/api/v1/vendor/orders/{suborder_id}/history/`** returns an unpaginated MarketplaceStatusHistorySerializer array, oldest first. Neither child route takes query parameters.

```json
[
  {
    "id": "94652c30-f93e-4964-8e3c-de449641d423",
    "previous_status": null,
    "new_status": "PENDING",
    "reason": "",
    "created_at": "2026-12-28T17:27:13.216611+05:30"
  }
]
```

Fetch shipments separately with `GET /api/v1/vendor/shipments/?suborder_id={suborder_id}`. Use each shipment's `id`, `status`, `carrier_code`, `awb_number` and `tracking_verified`. A manual AWB does not establish delivery. Detail fulfillment counters remain useful when shipment routes are gated.

## D. Updating an order

Render buttons from `allowed_actions`. An empty array hides both order actions. Hints can become stale. The server checks eligibility again under the workflow's locks.

| Endpoint | Input serializer | JSON body |
|---|---|---|
| POST /api/v1/vendor/orders/{suborder_id}/cancel/ | MarketplaceCancelInputSerializer | `{"reason":"Out of stock"}` |
| POST /api/v1/vendor/orders/{suborder_id}/transition/ | MarketplaceSubOrderTransitionInputSerializer | `{"target_status":"CANCELLED","reason":"Out of stock"}` |

Use one route per cancellation. Prefer `cancel/` when `cancel` is present. Send a nonblank reason up to 500 characters. The generic serializer recognizes all order statuses, but only cancellation can change state here. A pending suborder requires parent payment UNPAID, PENDING or FAILED. Capture, reconciliation, an active or uncertain gateway order, unsafe attempts and refunds can all block it. Stock holds must match. An eligible repeated cancellation is idempotent.

Both return the updated detail (200). This synthetic example is a successful cancellation retry. Refresh history and the list afterward.

```json
{
  "id": "388d4808-5a88-4201-84df-fa3f2e24de6b",
  "suborder_number": "SUB-101",
  "order_number": "TEST-101",
  "warehouse_id": "f06194ef-be0f-434b-baa6-59a844166fa7",
  "status": "CANCELLED",
  "currency": "INR",
  "grand_total": "200.00",
  "shipping_method_code": "STD",
  "shipping_method_name": "Standard",
  "estimated_min_days": 2,
  "estimated_max_days": 5,
  "created_at": "2026-12-28T17:27:13.209816+05:30",
  "subtotal": "200.00",
  "discount_total": "0.00",
  "coupon_discount_total": "0.00",
  "tax_total": "0.00",
  "shipping_charge": "0.00",
  "shipping_discount": "0.00",
  "shipping_tax": "0.00",
  "cod_fee": "0.00",
  "cod_tax": "0.00",
  "customer_display_name": "Sample Recipient",
  "order_date": "2026-12-28T17:27:13.206408+05:30",
  "item_count": 1,
  "total_quantity": 2,
  "payment_method": "ONLINE",
  "payment_status": "PENDING",
  "allowed_actions": [],
  "carrier_name": "",
  "cancellation_reason": "",
  "confirmed_at": null,
  "shipped_at": null,
  "delivered_at": null,
  "cancelled_at": "2026-12-28T17:27:14.222508+05:30",
  "mrp_total": "200.00",
  "shipping_address": {
    "full_name": "Sample Recipient",
    "phone": "+910000000000",
    "address_line_1": "1 Example Road",
    "address_line_2": "",
    "landmark": "",
    "city": "Pune",
    "state": "Maharashtra",
    "postal_code": "411001",
    "country": "India"
  },
  "fulfillment": {
    "ordered_qty": 2,
    "allocated_qty": 0,
    "remaining_qty": 2,
    "packed_qty": 0,
    "shipped_qty": 0,
    "delivered_qty": 0,
    "rto_qty": 0,
    "is_partially_allocated": false,
    "is_partially_packed": false,
    "is_partially_shipped": false,
    "is_partially_delivered": false,
    "has_rto": false
  },
  "items": [
    {
      "id": "4357bd8b-654f-40b9-b37f-6e2fc384febf",
      "offer_id": "d925c263-0367-4b6d-bd67-96e379d421a8",
      "product_id": "87c5c7ea-6714-4c81-8cb7-5f77d5589657",
      "variant_id": "e500e123-503a-45f1-ae4b-5b9d6fd528d4",
      "seller_sku": "CUP",
      "product_name": "Sample cup",
      "product_sku": "CUP1",
      "variant_sku": "BLUE",
      "variant_attributes": {
        "color": "Blue"
      },
      "quantity": 2,
      "unit_mrp": "100.00",
      "unit_selling_price": "100.00",
      "unit_base_price": "100.00",
      "unit_tax_amount": "0.00",
      "tax_percentage": "0.00",
      "tax_rate_code": "",
      "hsn_sac_code": "",
      "is_tax_inclusive": false,
      "line_subtotal": "200.00",
      "line_discount": "0.00",
      "line_tax": "0.00",
      "line_total": "200.00",
      "product_image": null
    }
  ]
}
```

| State | How the suborder enters this state |
|---|---|
| PENDING | Checkout conversion creates the suborder. |
| CONFIRMED | Verified online payment and inventory consumption. No manual seller or admin confirmation. |
| PROCESSING | Shipment allocation starts. Partial progress can keep this state. |
| PACKED | Fulfillment aggregation sees all quantities packed. |
| SHIPPED | All quantities shipped. |
| DELIVERED | All units delivered through trusted carrier evidence. Manual delivery is denied. |
| CANCELLED | Eligible unpaid pending suborder cancellation by owner or authorized administrator, or eligible parent cancellation. |
| EXPIRED | System expiration of unpaid holds. No seller expiry endpoint. |

Administrators use separate permissioned routes and cannot force fulfillment through the order transition API. Mixed orders may have different states for each row. Payment status refers to the whole purchase. It conveys neither seller settlement nor the refund allocation. Always display the original seller snapshot, even after cancellation or partial refund. Never recalculate grand_total by subtracting discounts again.

### Shipment controls

Use the prefix `/api/v1/vendor/shipments/`. Below, `{id}` means shipment UUID. Each action response wraps `shipment` and `fulfillment` in VendorShipmentActionResponseSerializer. Other operations return the indicated data directly. POST requests are JSON.

| Method and suffix | Input | Success |
|---|---|---|
| GET collection | Optional query below | 200 VendorShipmentListSerializer |
| POST collection | CreateShipmentInputSerializer | 201 action response, 200 on matching retry |
| GET {id}/ | None | 200 VendorShipmentDetailSerializer |
| GET {id}/tracking/ | None | 200 VendorTrackingEventSerializer array, chronological |
| POST {id}/assign-tracking/ | AssignTrackingInputSerializer `{"carrier_code":"demo","awb_number":"DEMO123"}` | 200 VendorShipmentDetailSerializer |
| POST {id}/ready/ | ShipmentReadyInputSerializer `{"reason":"Packed"}` | 200 action response |
| POST {id}/transition/ | ShipmentTransitionInputSerializer `{"target_status":"PICKED_UP"}` | 200 action response |
| POST {id}/cancel/ | ShipmentCancelInputSerializer `{"reason":"Repack"}` | 200 action response |

Shipment list accepts `suborder_id`, `order_id` (UUID if already known), `status`, `shipment_number`, `order_number`, `carrier_code`, `awb_number`, `created_from`, `created_to`, `page` and `page_size`. Numbers are exact, dates inclusive and pagination defaults and size limits match orders. Newest first with UUID descending as tie-breaker.

Use `create_shipment` to open the allocation form. Fulfillment requires eligible parent and suborder states, verified fully captured online payment without reconciliation and consumed reservations. COD is blocked. Allocate positive integers within each line's remaining quantity. Review all shipment pages and exclude cancelled allocations. Reuse the same key (1?128 characters) only for identical retries on the same suborder. Example body for a separate eligible paid fixture

```json
{"suborder_id":"11111111-1111-4111-8111-111111111111","idempotency_key":"demo-package-1","items":[{"order_item_id":"22222222-2222-4222-8222-222222222222","quantity":1}]}
```

For existing shipments, derive controls from shipment status and active vendor access. Assign tracking or cancel only before dispatch (CREATED or READY_TO_SHIP). Cancellation requires a reason up to 255 characters. Ready accepts an optional reason. Transition accepts optional reason, location and allowlisted metadata. Omit verification fields.

| Shipment state | Operational next steps |
|---|---|
| CREATED | ready or cancel |
| READY_TO_SHIP | PICKED_UP or cancel |
| PICKED_UP | IN_TRANSIT |
| IN_TRANSIT | OUT_FOR_DELIVERY, FAILED_ATTEMPT or RTO_INITIATED |
| OUT_FOR_DELIVERY | FAILED_ATTEMPT or RTO_INITIATED. DELIVERED requires a trusted carrier event. |
| FAILED_ATTEMPT | OUT_FOR_DELIVERY, IN_TRANSIT or RTO_INITIATED |
| RTO_INITIATED | RTO_DELIVERED |
| DELIVERED, RTO_DELIVERED, CANCELLED | Terminal |

Refresh order detail, history and shipments after each shipment write. Quantity aggregation may skip intermediate order states.

## E. Errors

Order examples use the actual response envelope. Treat malformed path UUIDs as router-level 404s that may lack JSON.

| HTTP | Example |
|---|---|
| 400 | `{"error_code":"invalid_request","detail":"Check the request fields."}` |
| 401 | `{"error_code":"unauthorized","detail":"Sign in with a valid token."}` |
| 403 | `{"error_code":"forbidden","detail":"Access denied."}` |
| 404 | `{"error_code":"order_not_found","detail":"Order not found."}` |
| 404 | `{"error_code":"marketplace_orders_disabled","detail":"Marketplace orders are not enabled."}` |
| 409 | `{"error_code":"invalid_transition","detail":"Invalid lifecycle transition."}` |
| 429 | `{"error_code":"throttled","detail":"Too many requests."}` |
| 503 | `{"error_code":"orders_unavailable","detail":"Orders temporarily unavailable."}` |

Cross-vendor resources and absent records look alike. Shipment gate code is `marketplace_shipments_disabled`. Shipment validation may return `{"error_code":"invalid_input","detail":{"reason":["This field is required."]}}`. DRF authentication, permission and throttle failures on shipments can have only `detail`. Use HTTP status for control flow. Refresh on 409, honor Retry-After on 429 and avoid blindly replaying writes on 503.

## F. Field mapping

| Frontend field | Backend JSON field | Type | Nullable | Description |
|---|---|---|---|---|
| Route key | id | UUID string | No | Seller suborder |
| References | suborder_number, order_number | string | No | Seller and parent references |
| Dates | order_date, created_at | ISO datetime | No | Parent creation and suborder creation |
| Warehouse | warehouse_id | UUID string | No | Fulfillment location |
| Recipient | customer_display_name | string | Yes | Shipping snapshot |
| Destination | shipping_address | object | Yes | full_name, phone, address_line_1, address_line_2, landmark, city, state, postal_code, country |
| Lines and units | item_count, total_quantity | integer | No | Separate line count and quantity sum |
| Payment | payment_method, payment_status | string | No | Parent method ONLINE or COD and purchase payment state |
| Lifecycle | status, allowed_actions | string, string[] | No | Seller state and current hints |
| Amount | grand_total, currency | decimal string, string | No | Seller amount and currency |
| Breakdown | subtotal, discount_total, coupon_discount_total, tax_total | decimal string | No | Item snapshot totals |
| Delivery and COD | shipping_charge, shipping_discount, shipping_tax, cod_fee, cod_tax | decimal string | No | Separate snapshot components |
| Line key | items[].id | UUID string | No | Shipment order_item_id |
| Catalog | items[].product_id, items[].variant_id, items[].product_image | string | Yes | Optional identifiers and image |
| Product | items[].product_name, items[].seller_sku, items[].variant_attributes | string, string, JSON | No | Purchase-time values |
| Line cost | items[].quantity, unit_selling_price, line_discount, line_tax, line_total | integer, decimal strings | No | Fields on each item |
| Progress | fulfillment | object | No | Quantity counters and partial flags |
| Timeline | history[].new_status, history[].created_at | string, datetime | No | Separate history response |

## G. Axios integration

```js
import axios from "axios";

export function sellerOrders(origin, accessToken) {
  const api = axios.create({
    baseURL: origin + "/api/v1/vendor/",
    headers: { Authorization: "Bearer " + accessToken }
  });
  const get = async (path, params) => (await api.get(path, { params })).data;
  const post = async (path, body) => (await api.post(path, body)).data;
  const order = id => "orders/" + id + "/";
  const shipment = id => "shipments/" + id + "/";
  return {
    list: params => get("orders/", params),
    detail: id => get(order(id)),
    items: id => get(order(id) + "items/"),
    history: id => get(order(id) + "history/"),
    cancel: (id, reason) => post(order(id) + "cancel/", { reason }),
    shipments: (id, page = 1) => get("shipments/", { suborder_id: id, page }),
    shipment: id => get(shipment(id)),
    tracking: id => get(shipment(id) + "tracking/"),
    create: (id, items, key) => post("shipments/", {
      suborder_id: id, items, idempotency_key: key
    }),
    assign: (id, carrier_code, awb_number) =>
      post(shipment(id) + "assign-tracking/", { carrier_code, awb_number }),
    ready: id => post(shipment(id) + "ready/", {}),
    move: (id, target_status) =>
      post(shipment(id) + "transition/", { target_status }),
    cancelShipment: (id, reason) => post(shipment(id) + "cancel/", { reason })
  };
}

export async function loadSellerPage(client, page = 1) {
  try {
    const data = await client.list({
      search: "Sample", status: "PENDING", payment_status: "PENDING",
      page, page_size: 20, ordering: "-created_at"
    });
    const id = data.results[0]?.id;
    if (!id) return { data };
    const [detail, history] = await Promise.all([client.detail(id), client.history(id)]);
    return { data, detail, history };
  } catch (error) {
    const response = error.response;
    return { error: response?.data?.error_code ?? "request_failed",
             status: response?.status, retryAfter: response?.headers?.["retry-after"] };
  }
}

// Invoke only after user confirmation.
export async function cancelOrder(client, row, reason) {
  if (!row.allowed_actions.includes("cancel")) throw Error("Refresh order");
  return client.cancel(row.id, reason);
}

export async function allocate(client, row, itemId, quantity, stableKey) {
  if (!row.allowed_actions.includes("create_shipment")) throw Error("Refresh order");
  return client.create(row.id, [{ order_item_id: itemId, quantity }], stableKey);
}
```

## H. Routing and Postman

`/seller/orders` loads the seller list. `/seller/orders/[id]` uses the **VendorSubOrder UUID** from `results[].id`. The parent number is display-only. Load shipment information independently so a disabled shipment gate does not hide the order.

Import [Seller Order Management](seller_order_management.postman_collection.json). Set `base_url` to the origin without trailing slash, `access_token` to the raw JWT and `suborder_id`, `warehouse_id`, `shipment_id` from fixtures. Creation also uses `order_item_id` and `idempotency_key`. Enable optional query parameters individually. Run writes only against disposable data and choose a valid sequence.

## I. Implementation status

| Requirement | Audit outcome | Current behavior |
|---|---|---|
| Six order and eight shipment operations, scoped items, shipping address and timeline | IMPLEMENTED | Existing routes retained |
| List filters and summary, detail image and payment context | PARTIALLY_IMPLEMENTED | SPA-1 adds search, payment and order filters, ordering, date checks, image fallback, recipient, counts and seller financial fields |
| Action hints, suspension guard for cancellation and frontend handoff | MISSING | Added in SPA-1 |
| Contact search, private notes, billing, seller settlement inference, manual confirmation or delivery | RESTRICTED_BY_POLICY | Keep hidden |
| Independent historical read gates and COD fulfillment | RESTRICTED_BY_POLICY | Pending policy decisions. Use the isolated configuration in section A. |
