# Seller customer management

## Access and routes

Set `base_url` to the API origin without a trailing slash, for example `http://localhost:8000`. Send `Authorization: Bearer <access_token>`. All operations are read-only. The server resolves the active account's unrevoked OWNER membership and requires an ACTIVE vendor. STAFF and administrators without that membership cannot access this API. No extra RBAC grants are needed. Never send `vendor_id`.

| Frontend | GET path | Identifier |
|---|---|---|
| /seller/customers | /api/v1/vendor/customers/ | None |
| /seller/customers/[id] | /api/v1/vendor/customers/{customer_id}/ | List row customer_id |
| Purchase history on detail page | /api/v1/vendor/customers/{customer_id}/orders/ | Same customer_id |
| /seller/orders/[id] | /api/v1/vendor/orders/{suborder_id}/ | History row id |

Use the opaque customer key exactly as returned. It is the UUID of this seller's earliest qualifying suborder, with UUID order breaking confirmation-time ties. Other suborder IDs are rejected. The same buyer has different keys across sellers. If eligibility changes and a key stops resolving, reload the list. Use the full key for selection, since aliases can collide.

### Development configuration

In an isolated development instance with synthetic orders, the existing order gate requires all four settings below. These switches also control purchasing routes. Keep real purchasing and gateway connections isolated. No payment, shipping, fulfillment or refund feature switch is needed for these reads.

```dotenv
MARKETPLACE_PUBLIC_CATALOG_ENABLED=true
MARKETPLACE_CART_ENABLED=true
MARKETPLACE_CHECKOUT_ENABLED=true
MARKETPLACE_ORDERS_ENABLED=true
```

## List customers

`GET /api/v1/vendor/customers/` returns one result per buyer. Each buyer must have at least one marketplace suborder with a confirmation timestamp, status CONFIRMED, PROCESSING, PACKED, SHIPPED or DELIVERED, and parent payment status PAID, PARTIALLY_REFUNDED or REFUNDED. Refunded purchases preserve the historical relationship. Legacy orders, failed or unpaid attempts, pending checkouts, expired orders and cancellations do not establish one.

| Query parameter | Behavior |
|---|---|
| search | Case-insensitive substring of the displayed alias, qualifying order number or seller suborder number. Up to 150 characters. Matching one purchase preserves the customer's full seller totals. |
| date_from | First qualifying confirmation on or after this date |
| date_to | Last qualifying confirmation on or before this date |
| min_orders, max_orders | Inclusive distinct purchase count, positive integers |
| repeat_customer | true for two or more distinct purchases, false for one |
| ordering | last_purchase, first_purchase or total_orders. Default -last_purchase. Customer UUID breaks ties. |
| page, page_size | Page starts at 1. Size defaults to 20, maximum 50. |

Dates use YYYY-MM-DD in Asia/Kolkata. Together the list dates constrain the entire purchase span. Prefix sorting fields with `-` for descending order. Filters combine with AND. Omit empty parameters and reset page to 1 on filter changes. The maximum page or count input is 2147483647. Both paginated endpoints return count, page, page_size and results. Pages beyond the end have empty results.

```http
GET /api/v1/vendor/customers/?search=Customer%20a1234567
GET /api/v1/vendor/customers/?search=TEST-101&date_from=2026-06-01&date_to=2026-06-30
GET /api/v1/vendor/customers/?repeat_customer=true&min_orders=2&max_orders=10&ordering=-total_orders&page=2&page_size=10
```

Complete synthetic 200 response

```json
{
  "count": 1,
  "page": 1,
  "page_size": 20,
  "results": [
    {
      "customer_id": "a1234567-0000-4000-8000-000000000001",
      "display_name": "Customer a1234567",
      "first_purchase": "2026-06-02T10:05:00+05:30",
      "last_purchase": "2026-06-02T10:05:00+05:30",
      "total_orders": 1,
      "total_quantity": 2,
      "repeat_customer": false,
      "purchase_totals": [
        {
          "currency": "INR",
          "gross_amount": "400.00",
          "refunded_amount": "0.00"
        }
      ]
    }
  ]
}
```

## Customer detail

`GET /api/v1/vendor/customers/{customer_id}/` takes no query parameters. It includes at most five recent seller suborders. The cancellation count covers distinct parent orders with at least one cancelled suborder for this seller. An order split across warehouses can have both a qualifying purchase and a cancellation.

```json
{
  "customer_id": "a1234567-0000-4000-8000-000000000001",
  "display_name": "Customer a1234567",
  "first_purchase": "2026-06-02T10:05:00+05:30",
  "last_purchase": "2026-06-02T10:05:00+05:30",
  "total_orders": 1,
  "total_quantity": 2,
  "repeat_customer": false,
  "purchase_totals": [
    {
      "currency": "INR",
      "gross_amount": "400.00",
      "refunded_amount": "0.00"
    }
  ],
  "cancelled_orders": 0,
  "returned_quantity": 0,
  "recent_orders": [
    {
      "id": "a1234567-0000-4000-8000-000000000001",
      "suborder_number": "SUB-101",
      "order_number": "TEST-101",
      "order_date": "2026-06-02T10:00:00+05:30",
      "status": "CONFIRMED",
      "payment_status": "PAID",
      "item_count": 1,
      "total_quantity": 2,
      "grand_total": "400.00",
      "currency": "INR",
      "fulfillment": {
        "allocated_qty": 0,
        "packed_qty": 0,
        "shipped_qty": 0,
        "delivered_qty": 0
      },
      "returned_quantity": 0
    }
  ]
}
```

## Customer order history

`GET /api/v1/vendor/customers/{customer_id}/orders/` returns qualifying purchases and cancelled suborders for this seller and buyer, including unpaid cancellations. The history count measures suborders. Multiple rows may belong to one purchase. Only a qualifying relationship opens this endpoint.

| Query parameter | Behavior |
|---|---|
| search | Partial parent or suborder reference, case-insensitive, up to 150 characters |
| status | Exact suborder status. PENDING and EXPIRED are valid filters but excluded from this history. |
| payment_status | Parent state UNPAID, PENDING, PAID, FAILED, PARTIALLY_REFUNDED or REFUNDED |
| date_from, date_to | Inclusive parent placement dates |
| ordering | order_date, grand_total, suborder_number or status. Default -order_date. Descending UUID breaks ties. Amount ordering uses nominal values without currency conversion. |
| page, page_size | Same limits as the customer list |

```http
GET /api/v1/vendor/customers/a1234567-0000-4000-8000-000000000001/orders/?search=SUB-101&status=CONFIRMED&payment_status=PAID&page=1&page_size=20
```

```json
{
  "count": 1,
  "page": 1,
  "page_size": 20,
  "results": [
    {
      "id": "a1234567-0000-4000-8000-000000000001",
      "suborder_number": "SUB-101",
      "order_number": "TEST-101",
      "order_date": "2026-06-02T10:00:00+05:30",
      "status": "CONFIRMED",
      "payment_status": "PAID",
      "item_count": 1,
      "total_quantity": 2,
      "grand_total": "400.00",
      "currency": "INR",
      "fulfillment": {
        "allocated_qty": 0,
        "packed_qty": 0,
        "shipped_qty": 0,
        "delivered_qty": 0
      },
      "returned_quantity": 0
    }
  ]
}
```

## Frontend field mapping and financial definitions

| Frontend field | Backend JSON field | Data type | Nullable | Description |
|---|---|---|---|---|
| Customer key | customer_id | UUID string | No | Seller-specific relationship |
| Name | display_name | string | No | Searchable alias |
| Purchase span | first_purchase, last_purchase | datetime strings | No | Earliest and latest qualifying confirmations |
| Orders | total_orders | integer | No | Count distinct parent purchases, including warehouse splits once |
| Repeat badge | repeat_customer | boolean | No | At least two purchases |
| Items purchased | total_quantity | integer | No | Sum of purchased units before returns |
| Currency | purchase_totals[].currency | string | No | One entry per currency |
| Gross purchases | purchase_totals[].gross_amount | decimal string | No | Sum of immutable qualifying seller suborder totals before refunds |
| Confirmed refunds | purchase_totals[].refunded_amount | decimal string | No | PROCESSED purchase refund allocations for those same suborders and currency |
| Orders with cancellations | cancelled_orders | integer | No | Detail only |
| Accepted returns | returned_quantity | integer | No | Accepted inspection units on qualifying purchases, or on the specific history row |
| Recent activity | recent_orders | array | No | Latest five history rows |
| Order link | results[].id | UUID string | No | Seller suborder key in history |
| References | order_number, suborder_number | strings | No | Display references on history rows |
| Purchase date | order_date | datetime string | No | Parent placement timestamp |
| States | status, payment_status | strings | No | Seller lifecycle and parent payment |
| Line and unit counts | item_count, total_quantity | integers | No | Per suborder in history |
| Order value | grand_total, currency | decimal string, string | No | Seller snapshot, including original amount on cancelled rows |
| Fulfillment | fulfillment | object | No | allocated_qty, packed_qty, shipped_qty and delivered_qty across non-cancelled shipments |

Keep currency buckets separate and display decimal strings with decimal-safe formatting. Refunds without matching allocations, pending refunds and recovery of duplicate captures are excluded. A zero allocated amount cannot establish that the parent purchase has no refunds. Net spend is omitted because complete attribution is not guaranteed. Purchase values do not represent seller earnings or settlement.

## Privacy and errors

No profile name, contact, account identifier, shipping recipient, address, payment credentials or private notes are exposed. Contact search and export are unavailable. The SPA-1 shipping recipient serves fulfillment only. Keep results private and out of persistent storage. Responses use `Cache-Control: private, no-store`. The shared `mkt_orders_read` throttle defaults to 60 requests per minute.

| HTTP | Example response | Frontend behavior |
|---|---|---|
| 400 | `{"error_code":"invalid_request","detail":"Check the request fields."}` | Check unknown, repeated or invalid filters and ranges. |
| 401 | `{"error_code":"unauthorized","detail":"Sign in with a valid token."}` | Renew authentication. |
| 403 | `{"error_code":"forbidden","detail":"Access denied."}` | Hide customer controls. Inactive vendors may receive vendor_inactive. |
| 404 | `{"error_code":"not_found","detail":"Resource not found."}` | Use the same unavailable state for unknown and foreign keys. |
| 404 | `{"error_code":"marketplace_orders_disabled","detail":"Marketplace orders are not enabled."}` | Check the four gates. |
| 405 | `{"error_code":"method_not_allowed","detail":"Method not allowed."}` | Use GET only. |
| 429 | `{"error_code":"throttled","detail":"Too many requests."}` | Honor Retry-After when present. |
| 503 | `{"error_code":"orders_unavailable","detail":"Orders temporarily unavailable."}` | Retry later. |

A malformed UUID can return a router-level 404 without this JSON envelope.

## Axios integration

```js
import axios from "axios";

export function sellerCustomers(origin, token) {
  const api = axios.create({
    baseURL: origin + "/api/v1/vendor/customers/",
    headers: { Authorization: "Bearer " + token }
  });
  const read = async (path, params) => (await api.get(path, { params })).data;
  return {
    list: (params = {}) => read("", params),
    detail: id => read(encodeURIComponent(id) + "/"),
    orders: (id, params = {}) => read(encodeURIComponent(id) + "/orders/", params)
  };
}

export async function loadCustomers(client, page = 1, search = "") {
  try {
    return await client.list({
      page, page_size: 20, search: search.trim() || undefined,
      repeat_customer: true, ordering: "-last_purchase"
    });
  } catch (error) {
    const response = error.response;
    return { error: response?.data?.error_code ?? "request_failed",
             status: response?.status, retryAfter: response?.headers?.["retry-after"] };
  }
}

export async function loadCustomer(client, customerId, page = 1) {
  const [detail, history] = await Promise.all([
    client.detail(customerId),
    client.orders(customerId, { page, page_size: 20, ordering: "-order_date" })
  ]);
  return { detail, history };
}

export function openOrder(router, historyRow) {
  router.push("/seller/orders/" + encodeURIComponent(historyRow.id));
}
```

Call `client.list()` for all qualifying buyers or `client.list({ search: "SUB-101" })` for a reference lookup. The example `loadCustomers` selects repeat buyers. Handle detail and history failures using the same HTTP rules.

## Implementation status

The three GET endpoints are implemented. Customer records are derived on demand. There is no profile editing, customer deletion, marketing access or independent historical-read gate. Import [the Postman collection](seller_customer_management.postman_collection.json), set `base_url` and the raw `access_token`, then copy `customer_id` from a list result. The optional SPA-1 navigation request uses `suborder_id` from history.
