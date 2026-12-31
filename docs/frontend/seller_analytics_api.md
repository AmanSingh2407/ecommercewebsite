# Seller analytics API

## Connect the seller panel

Set `base_url` to the API origin without a trailing slash. All routes below are GET requests under `/api/v1/vendor/analytics/`. Send `Authorization: Bearer <access_token>`. The account needs current OWNER membership in an ACTIVE vendor. STAFF and administrators without that membership have no access. The server derives the vendor. Omit `vendor_id`. Responses are private, no-store. Keep results out of persistent shared caches.

| Screen | Endpoints | Use |
|---|---|---|
| /seller/dashboard | summary/ | Cards, status counts, comparison and conversion availability |
| /seller/analytics | sales/, customers/, orders/, top-products/ | Time series, acquisition, workflows and rankings |
| /seller/reports | returns/, inventory/ and the same analytics endpoints | Return activity, refund amounts and current inventory |

The existing inventory policy permits inventory reads independently of the order switches. All six other routes require the four order switches. The dedicated returns report also requires the returns switch. Existing aggregate accepted quantities in purchase summaries and product reports remain part of order history. No payment or shipping switch is needed. Use these values only in an isolated development instance with synthetic data and purchasing disconnected.

```dotenv
MARKETPLACE_PUBLIC_CATALOG_ENABLED=true
MARKETPLACE_CART_ENABLED=true
MARKETPLACE_CHECKOUT_ENABLED=true
MARKETPLACE_ORDERS_ENABLED=true
MARKETPLACE_RETURNS_ENABLED=true
```

Analytics uses the shared mkt_orders_read throttle and inventory uses vendor_inventory_read. Both default to 60 requests per minute. Debounce filters and avoid fetching all reports for each dashboard load.

## Filters and time

All parameters are optional unless a custom period is selected. Unknown or repeated keys fail validation.

| Parameter | Endpoints | Meaning |
|---|---|---|
| warehouse_id | All | Owned warehouse UUID. Foreign and unknown warehouses return the same 404. |
| currency | All except inventory | Supported two-decimal ISO 4217 code. Filters historical records. Dashboard stock stays current and independent of currency. |
| period | All except inventory | today, yesterday, last_7_days, last_30_days (default), this_week, this_month, last_month, this_year or custom |
| date_from, date_to | Custom only | Supply both inclusive YYYY-MM-DD dates. No future dates. Maximum 366 days by default, configurable via VENDOR_ANALYTICS_MAX_DAYS. |
| compare_previous | summary, customers | true by default. false returns comparison as null. |
| interval | sales | daily (default), weekly, monthly or yearly |
| product_id | top-products | Product UUID within the scoped sales data |
| group_by | top-products | product (default) or variant, grouped by seller offer |
| ordering | top-products | quantity_sold or gross_sales. Prefix with - for descending. Default -quantity_sold. |
| page, page_size | top-products | Page starts at 1. Size defaults to 20 and is capped at 50. |

**Reporting timezone is Asia/Kolkata.** Timestamps include the offset. Each returned start is inclusive and end is exclusive. The final end is capped at query time. Weeks start Monday. Rolling windows include today. Chart buckets follow the calendar and clip the first and last bucket to the requested range.

Comparisons use the same elapsed time from the prior day, week, month or year for running calendar periods, capped at the prior period end. Last month compares with the entire month before it. Other ranges start the comparison one range length earlier and use the same elapsed duration. The API returns exact comparison boundaries. Change is current minus previous. Percentage is 100 times change divided by previous. A zero baseline returns null percentage with direction new for positive activity or flat for two zeros. Other directions are up and down.

## Financial and customer definitions

- The SPA-2 qualifying set consists of confirmed marketplace suborders with a confirmation timestamp, a status of CONFIRMED, PROCESSING, PACKED, SHIPPED or DELIVERED and parent payment PAID, PARTIALLY_REFUNDED or REFUNDED. Eligibility is evaluated when the report runs.
- Sales, products and customers use seller suborder confirmation time. Amounts use the immutable seller snapshots. Distinct purchases count the same parent once within each group, even when fulfillment splits across warehouses. Do not add per-product or per-warehouse distinct counts to reconstruct a total.
- Gross sales sum grand_total before refunds. The components are product_subtotal + product_tax + shipping + shipping_tax + cod_fee + cod_tax minus coupon_discount. Already reflected discounts must not be deducted again. Product ranking sums line_total less line coupon_discount including item tax and excluding delivery and COD costs.
- Monetary amounts and percentages are two-decimal strings. Average order value divides currency gross by distinct qualifying orders in that currency. A missing denominator yields null. Use decimal-safe formatting. Never sum or rank amounts across currencies.
- Sales refunded_amount includes only PROCESSED purchase allocations linked to qualifying seller suborders in that confirmation cohort, even if processed later. The returns report instead uses actual processing time. Pending, unknown, failed, unattributed and extra-capture recovery amounts are excluded. A zero means no matching allocations. Net sales, earnings, commission, tax deductions, balances and payouts are outside this contract.
- Customer counts deduplicate buyers. A new buyer has no earlier qualifying seller purchase before the start, including outside the selected currency or warehouse. Returning buyers have an earlier purchase. Repeat buyers have at least two distinct purchases inside the selected period. New and repeat can overlap. Repeat purchase rate divides repeat customers by all qualifying customers and multiplies by 100. Orders per customer divides qualifying orders by customers.
- Return percentages divide accepted inspected units associated with the selected purchases by their original sold units and multiply by 100. These are lifetime outcomes for the purchase cohort and can change after the period ends.

## Complete synthetic responses

These examples were captured from the focused PostgreSQL fixtures. Substitute your own fixture UUIDs. All success responses use HTTP 200.

### Dashboard

The current block combines confirmation-based purchase metrics with current status of suborders created in the period. Stock is a live snapshot. Comparison covers customer groups, qualifying orders and gross sales per currency. No verified seller visitor denominator exists. When conversion.available is false, show Unavailable and keep the rate null.

`GET /api/v1/vendor/analytics/summary/?period=custom&date_from=2026-06-01&date_to=2026-06-03`

```json
{
  "start": "2026-06-01T00:00:00+05:30",
  "end": "2026-06-04T00:00:00+05:30",
  "current": {
    "customers": 2,
    "new_customers": 1,
    "returning_customers": 1,
    "repeat_customers": 1,
    "repeat_purchase_rate": "50.00",
    "orders_per_customer": "1.50",
    "qualifying_orders": 3,
    "sales": [
      {
        "currency": "INR",
        "gross_sales": "200.00",
        "orders": 2,
        "suborders": 3,
        "products_sold": 6,
        "refunded_amount": "10.00",
        "average_order_value": "100.00",
        "product_subtotal": "200.00",
        "product_tax": "0.00",
        "shipping": "0.00",
        "shipping_tax": "0.00",
        "coupon_discount": "0.00",
        "cod_fee": "0.00",
        "cod_tax": "0.00"
      },
      {
        "currency": "USD",
        "gross_sales": "10.00",
        "orders": 1,
        "suborders": 1,
        "products_sold": 2,
        "refunded_amount": "0.00",
        "average_order_value": "10.00",
        "product_subtotal": "10.00",
        "product_tax": "0.00",
        "shipping": "0.00",
        "shipping_tax": "0.00",
        "coupon_discount": "0.00",
        "cod_fee": "0.00",
        "cod_tax": "0.00"
      }
    ],
    "operations": {
      "suborders": 5,
      "distinct_orders": 4,
      "status_counts": {
        "PENDING": 1,
        "CONFIRMED": 0,
        "PROCESSING": 0,
        "PACKED": 0,
        "SHIPPED": 0,
        "DELIVERED": 4,
        "CANCELLED": 0,
        "EXPIRED": 0
      },
      "delivery_rate": "80.00",
      "cancellation_rate": "0.00",
      "fulfillment": {
        "samples": 4,
        "average_seconds": 86400.0
      },
      "delivery": {
        "samples": 4,
        "average_seconds": 86400.0
      }
    },
    "products_sold": 8,
    "returned_quantity": 1
  },
  "comparison": {
    "start": "2026-05-29T00:00:00+05:30",
    "end": "2026-06-01T00:00:00+05:30",
    "customers": {
      "current": 2,
      "previous": 1,
      "change": 1,
      "percentage": "100.00",
      "direction": "up"
    },
    "new_customers": {
      "current": 1,
      "previous": 1,
      "change": 0,
      "percentage": "0.00",
      "direction": "flat"
    },
    "returning_customers": {
      "current": 1,
      "previous": 0,
      "change": 1,
      "percentage": null,
      "direction": "new"
    },
    "repeat_customers": {
      "current": 1,
      "previous": 0,
      "change": 1,
      "percentage": null,
      "direction": "new"
    },
    "qualifying_orders": {
      "current": 3,
      "previous": 1,
      "change": 2,
      "percentage": "200.00",
      "direction": "up"
    },
    "gross_sales": [
      {
        "current": "200.00",
        "previous": "50.00",
        "change": "150.00",
        "percentage": "300.00",
        "direction": "up",
        "currency": "INR"
      },
      {
        "current": "10.00",
        "previous": "0.00",
        "change": "10.00",
        "percentage": null,
        "direction": "new",
        "currency": "USD"
      }
    ]
  },
  "stock": {
    "active_offers": 1,
    "low_stock_offers": 1,
    "out_of_stock_offers": 1
  },
  "conversion": {
    "available": false,
    "conversion_rate": null,
    "reason": "visitor_tracking_unavailable"
  }
}
```

### Sales time series

Group points by currency and sort by period_start. The service fills empty buckets for each observed currency. With an explicit currency it fills the range even with no sales. With no currency and no purchases, points is empty. The refund on the first day below belongs to a purchase confirmed that day.

`GET /api/v1/vendor/analytics/sales/?period=custom&date_from=2026-06-01&date_to=2026-06-03&currency=INR`

```json
{
  "start": "2026-06-01T00:00:00+05:30",
  "end": "2026-06-04T00:00:00+05:30",
  "interval": "daily",
  "points": [
    {
      "currency": "INR",
      "gross_sales": "160.00",
      "orders": 1,
      "suborders": 2,
      "products_sold": 4,
      "refunded_amount": "10.00",
      "average_order_value": "160.00",
      "product_subtotal": "160.00",
      "product_tax": "0.00",
      "shipping": "0.00",
      "shipping_tax": "0.00",
      "coupon_discount": "0.00",
      "cod_fee": "0.00",
      "cod_tax": "0.00",
      "period_start": "2026-06-01T00:00:00+05:30",
      "period_end": "2026-06-02T00:00:00+05:30"
    },
    {
      "currency": "INR",
      "gross_sales": "0.00",
      "orders": 0,
      "suborders": 0,
      "products_sold": 0,
      "refunded_amount": "0.00",
      "average_order_value": null,
      "product_subtotal": "0.00",
      "product_tax": "0.00",
      "shipping": "0.00",
      "shipping_tax": "0.00",
      "coupon_discount": "0.00",
      "cod_fee": "0.00",
      "cod_tax": "0.00",
      "period_start": "2026-06-02T00:00:00+05:30",
      "period_end": "2026-06-03T00:00:00+05:30"
    },
    {
      "currency": "INR",
      "gross_sales": "40.00",
      "orders": 1,
      "suborders": 1,
      "products_sold": 2,
      "refunded_amount": "0.00",
      "average_order_value": "40.00",
      "product_subtotal": "40.00",
      "product_tax": "0.00",
      "shipping": "0.00",
      "shipping_tax": "0.00",
      "coupon_discount": "0.00",
      "cod_fee": "0.00",
      "cod_tax": "0.00",
      "period_start": "2026-06-03T00:00:00+05:30",
      "period_end": "2026-06-04T00:00:00+05:30"
    }
  ]
}
```

### Order operations

The creation-time cohort includes unpaid, cancelled and expired seller suborders. distinct_orders counts distinct parent IDs represented in this operational set. Status counts reflect current state. Delivery and cancellation percentages use all selected seller suborders as denominator. Fulfillment measures confirmation to shipment. Delivery measures shipment to delivery. Both show average seconds and valid sample count. Missing or reversed timestamp pairs are omitted.

`GET /api/v1/vendor/analytics/orders/?period=custom&date_from=2026-06-01&date_to=2026-06-03`

```json
{
  "start": "2026-06-01T00:00:00+05:30",
  "end": "2026-06-04T00:00:00+05:30",
  "suborders": 5,
  "distinct_orders": 4,
  "status_counts": {
    "PENDING": 1,
    "CONFIRMED": 0,
    "PROCESSING": 0,
    "PACKED": 0,
    "SHIPPED": 0,
    "DELIVERED": 4,
    "CANCELLED": 0,
    "EXPIRED": 0
  },
  "delivery_rate": "80.00",
  "cancellation_rate": "0.00",
  "fulfillment": {
    "samples": 4,
    "average_seconds": 86400.0
  },
  "delivery": {
    "samples": 4,
    "average_seconds": 86400.0
  }
}
```

### Top products

Each row belongs to one currency. Monetary ordering groups by currency first. Stable identity breaks ties. Product mode combines variants and leaves offer and variant fields null. Variant mode reports seller offers separately. Names, images and attributes come from the latest matching purchase snapshot. Missing images are null. Deactivation does not hide historical purchases. A missing product link falls back to offer identity for grouping. Historical category is unavailable, so category_id is rejected.

`GET /api/v1/vendor/analytics/top-products/?period=custom&date_from=2026-06-01&date_to=2026-06-03&group_by=variant&product_id=b160f035-e6af-4443-a873-798c1d94d215`

```json
{
  "start": "2026-06-01T00:00:00+05:30",
  "end": "2026-06-04T00:00:00+05:30",
  "count": 2,
  "page": 1,
  "page_size": 20,
  "results": [
    {
      "product_id": "b160f035-e6af-4443-a873-798c1d94d215",
      "product_name": "CUP",
      "product_image": null,
      "variant_id": null,
      "variant_sku": "",
      "variant_attributes": {},
      "offer_id": "6e5d2a15-5dc1-4e9f-8d0c-6ec816311ff0",
      "seller_sku": "CUP",
      "currency": "INR",
      "quantity_sold": 4,
      "gross_sales": "140.00",
      "orders": 2,
      "returned_quantity": 1,
      "return_rate": "25.00"
    },
    {
      "product_id": "b160f035-e6af-4443-a873-798c1d94d215",
      "product_name": "CUP",
      "product_image": null,
      "variant_id": null,
      "variant_sku": "",
      "variant_attributes": {},
      "offer_id": "6e5d2a15-5dc1-4e9f-8d0c-6ec816311ff0",
      "seller_sku": "CUP",
      "currency": "USD",
      "quantity_sold": 2,
      "gross_sales": "10.00",
      "orders": 1,
      "returned_quantity": 0,
      "return_rate": "0.00"
    }
  ]
}
```

### Customers

The example restricts the period to a single warehouse. The customer bought from another warehouse of this same seller before the selected period. No account or contact information is included. For a growth chart use the two comparison values as labeled periods. This endpoint does not return a daily acquisition series.

`GET /api/v1/vendor/analytics/customers/?period=custom&date_from=2026-06-01&date_to=2026-06-03&warehouse_id=737779be-8f0c-4694-b6af-81b80e70f960`

```json
{
  "start": "2026-06-01T00:00:00+05:30",
  "end": "2026-06-04T00:00:00+05:30",
  "current": {
    "customers": 1,
    "new_customers": 0,
    "returning_customers": 1,
    "repeat_customers": 0,
    "repeat_purchase_rate": "0.00",
    "orders_per_customer": "1.00",
    "qualifying_orders": 1,
    "sales": [
      {
        "currency": "INR",
        "gross_sales": "60.00",
        "orders": 1,
        "suborders": 1,
        "products_sold": 2,
        "refunded_amount": "5.00",
        "average_order_value": "60.00",
        "product_subtotal": "60.00",
        "product_tax": "0.00",
        "shipping": "0.00",
        "shipping_tax": "0.00",
        "coupon_discount": "0.00",
        "cod_fee": "0.00",
        "cod_tax": "0.00"
      }
    ]
  },
  "comparison": {
    "start": "2026-05-29T00:00:00+05:30",
    "end": "2026-06-01T00:00:00+05:30",
    "customers": {
      "current": 1,
      "previous": 0,
      "change": 1,
      "percentage": null,
      "direction": "new"
    },
    "new_customers": {
      "current": 0,
      "previous": 0,
      "change": 0,
      "percentage": null,
      "direction": "flat"
    },
    "returning_customers": {
      "current": 1,
      "previous": 0,
      "change": 1,
      "percentage": null,
      "direction": "new"
    },
    "repeat_customers": {
      "current": 0,
      "previous": 0,
      "change": 0,
      "percentage": null,
      "direction": "flat"
    },
    "qualifying_orders": {
      "current": 1,
      "previous": 0,
      "change": 1,
      "percentage": null,
      "direction": "new"
    },
    "gross_sales": [
      {
        "current": "60.00",
        "previous": "0.00",
        "change": "60.00",
        "percentage": null,
        "direction": "new",
        "currency": "INR"
      }
    ]
  }
}
```

### Returns and refunds

Activity selects requests by requested_at. Pending means REQUESTED or UNDER_REVIEW. Approved and rejected count recorded decision timestamps on those requests. Reasons count requests. Inspection quantities use inspected_at. Partial quantity is the subset of accepted units from requests with a partially accepted outcome, including recorded prior outcomes. Do not add it to accepted quantity. Refunds group allocations by currency and refund processed_at, counting each matching refund ID once. The cohort block uses purchase confirmation dates instead.

`GET /api/v1/vendor/analytics/returns/?period=custom&date_from=2026-06-01&date_to=2026-06-03`

```json
{
  "start": "2026-06-01T00:00:00+05:30",
  "end": "2026-06-04T00:00:00+05:30",
  "activity": {
    "requests": 1,
    "pending_reviews": 0,
    "approved": 1,
    "rejected": 0,
    "reasons": [
      {
        "code": "DAMAGED",
        "count": 1
      }
    ]
  },
  "inspections": {
    "accepted_quantity": 1,
    "partially_accepted_quantity": 1,
    "rejected_quantity": 1
  },
  "refunds": [
    {
      "currency": "INR",
      "refund_count": 1,
      "refunded_amount": "10.00"
    }
  ],
  "cohort": {
    "products_sold": 8,
    "returned_quantity": 1,
    "return_rate": "12.50"
  }
}
```

### Inventory

This live report accepts only warehouse_id. Tracked records and offers include inactive tracked rows. Active records count rows marked active. Physical, effective reserved and available totals use active tracked rows at active pickup warehouses. The existing bulk availability service discounts expired active holds at read time without releasing or modifying them. Effective reservation figures can differ from stored counters until cleanup.

In-stock offers have positive eligible availability. Out-of-stock offers have eligible rows but no availability. Offers without eligible rows are unclassified. Low stock is a subset of in-stock offers with at least one eligible warehouse above zero and at or below its positive threshold. Active offers count latest approved offers without seller deactivation or admin suspension. This is an operational count, independent of catalog visibility and pricing. With a warehouse filter active offers are restricted to tracked offers there.

`GET /api/v1/vendor/analytics/inventory/`

```json
{
  "active_offers": 1,
  "low_stock_offers": 1,
  "out_of_stock_offers": 1,
  "tracked_records": 2,
  "active_records": 2,
  "physical_quantity": 10,
  "reserved_quantity": 5,
  "available_quantity": 5,
  "offers": 2,
  "in_stock_offers": 1,
  "warehouses": [
    {
      "tracked_records": 1,
      "active_records": 1,
      "physical_quantity": 10,
      "reserved_quantity": 5,
      "available_quantity": 5,
      "warehouse_id": "27be9cb3-9552-469d-a772-09592c8d3c7f"
    },
    {
      "tracked_records": 1,
      "active_records": 1,
      "physical_quantity": 0,
      "reserved_quantity": 0,
      "available_quantity": 0,
      "warehouse_id": "737779be-8f0c-4694-b6af-81b80e70f960"
    }
  ]
}
```

## Frontend mapping

| Component | JSON field | Rendering |
|---|---|---|
| Dashboard sales card | current.sales[].gross_sales, currency | One card per currency |
| Purchase and unit cards | current.qualifying_orders, current.products_sold | Distinct purchases and units |
| Customer cards | current.customers, new_customers, repeat_customers under current | Counts for selected dates |
| Conversion | conversion.available, conversion.conversion_rate | Hide percentage if unavailable |
| Sales line chart | points[].period_start, gross_sales | One series per currency |
| Revenue bar chart | points[].gross_sales, refunded_amount | Label gross purchases and cohort refunds separately |
| Order status pie | status_counts or current.operations.status_counts | Include all eight statuses. Hide pie if total is zero. |
| Customer growth chart | comparison.customers.previous and current | Two points with exact date labels |
| Product table | results[].product_name, seller_sku, quantity_sold, gross_sales, currency, return_rate | Respect server pagination |
| Inventory cards | active_offers, in_stock_offers, low_stock_offers, out_of_stock_offers | Low stock overlaps in-stock |
| Warehouse table | warehouses[].warehouse_id, physical_quantity, reserved_quantity, available_quantity | Current eligible stock |

## Axios integration

```js
import axios from "axios";

export function sellerReports(origin, token) {
  const api = axios.create({
    baseURL: origin + "/api/v1/vendor/analytics/",
    headers: { Authorization: "Bearer " + token }
  });
  const get = async (path, params, signal) =>
    (await api.get(path + "/", { params, signal })).data;
  return {
    summary: (params, signal) => get("summary", params, signal),
    sales: (params, signal) => get("sales", params, signal),
    orders: (params, signal) => get("orders", params, signal),
    products: (params, signal) => get("top-products", params, signal),
    customers: (params, signal) => get("customers", params, signal),
    returns: (params, signal) => get("returns", params, signal),
    inventory: (warehouse_id, signal) => get("inventory", { warehouse_id }, signal)
  };
}

export async function loadDashboard(client, setState, signal) {
  setState({ loading: true });
  try {
    const range = { period: "last_7_days" };
    const [summary, graph] = await Promise.all([
      client.summary({ ...range, compare_previous: true }, signal),
      client.sales({ ...range, interval: "daily" }, signal)
    ]);
    const series = new Map();
    for (const p of graph.points) {
      if (!series.has(p.currency)) series.set(p.currency, []);
      series.get(p.currency).push({ x: p.period_start, y: Number(p.gross_sales) });
    }
    if (!signal?.aborted) setState({
      loading: false, summary, series, empty: graph.points.length === 0,
      growth: summary.comparison?.gross_sales ?? [],
      conversion: summary.conversion.available ? summary.conversion.conversion_rate : null
    });
  } catch (e) {
    if (!axios.isCancel(e)) setState({
      loading: false, error: e.response?.data?.error_code ?? "network_error",
      status: e.response?.status, retryAfter: e.response?.headers?.["retry-after"]
    });
  }
}

export async function productPage(client, page, currency) {
  return client.products({
    period: "custom", date_from: "2026-06-01", date_to: "2026-06-30",
    ordering: "-gross_sales", group_by: "variant", currency, page, page_size: 20
  });
}
```

Use numeric conversion only for chart coordinates. Render a real zero as zero. A missing comparison or null percentage is not zero growth. Use an AbortController when filters change. Load reports independently so a closed returns gate does not block the dashboard.

## Error handling

Errors use `{"error_code":"invalid_request","detail":"Check the request fields."}` for invalid input. Use HTTP status and the code for UI decisions.

| HTTP | Common code | Handling |
|---|---|---|
| 400 | invalid_request | Check filters, supported currency, date limits and pagination |
| 401 | unauthorized | Refresh authentication |
| 403 | forbidden, vendor_inactive | Hide restricted features |
| 404 | not_found, marketplace_orders_disabled, marketplace_returns_disabled | Show unavailable or check development switches |
| 405 | method_not_allowed | Use GET |
| 429 | throttled | Honor Retry-After |
| 503 | orders_unavailable | Retry later |

Import [Seller Analytics Postman collection](seller_analytics.postman_collection.json). Set base_url, access_token, date_from, date_to, currency, warehouse_id and product_id. The token variable contains the raw JWT. Enable optional filters individually.
