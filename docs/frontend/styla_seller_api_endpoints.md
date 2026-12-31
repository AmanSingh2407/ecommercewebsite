# Seller page contracts

[Page decisions](styla_page_wise_api_mapping.md) / [Authentication and Axios](styla_authentication_guide.md) / [Gates and limits](styla_feature_flag_matrix.md) / [Schemas](../../backend/schema.yml)

These are proposed bindings. Access and gates apply together. A star marks required fields. Omitted search, sort and paging keys have no documented support. Bind response fields by name, arrays or results to rows and detail fields to controls. Exclude readOnly fields from writes. Follow allowed_actions where present and reload after changes. Supply input from the Postman template, params for query fields, headers where specified and ids for path values. Status codes reflect OpenAPI declarations. See the access guide for common additional failures. Named types refer to components.schemas in schema.yml for nested fields, enums, limits and nullability. Synthetic shapes illustrate types only.

## analytics

`app/seller/analytics/page.js`

### vendor_analytics_customers

**GET** `/api/v1/vendor/analytics/customers/` / reports / IMPLEMENTED_FEATURE_GATED

Customer Analytics
JWT, current OWNER of an ACTIVE vendor. Requires public catalog, cart, checkout and orders gates. Asia/Kolkata, maximum 366 days. Example: ?period=custom&date_from=2026-06-01&date_to=2026-06-30. Amounts are grouped by currency and never indicate settlement. First-ever seller purchase defines new buyers. Repeat requires two purchases within the period.

Access OWNER / Bearer JWT / Gates O

Query `compare_previous {"type": "boolean", "default": true}, currency {"type": "string", "maxLength": 3, "minLength": 1}, date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, period {"enum": ["today", "yesterday", "last_7_days", "last_30_days", "this_week", "this_month", "last_month", "this_year", "custom"], "type": "string", "default": "last_30_days", "minLength": 1}, warehouse_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `CustomerReport` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { start* date-time, end* date-time, current* CustomerMetrics, comparison* Comparison }`

Synthetic shape

```json
{
  "start": "2027-01-01T00:00:00Z",
  "end": "2027-01-01T00:00:00Z",
  "current": {
    "customers": 1,
    "new_customers": 1,
    "returning_customers": 1,
    "repeat_customers": 1,
    "repeat_purchase_rate": "1.00",
    "orders_per_customer": "1.00",
    "qualifying_orders": 1,
    "sales": [
      {
        "currency": "Example",
        "gross_sales": "1.00",
        "orders": 1,
        "suborders": 1,
        "products_sold": 1,
        "refunded_amount": "1.00",
        "average_order_value": "1.00",
        "product_subtotal": "1.00",
        "product_tax": "1.00",
        "shipping": "1.00",
        "shipping_tax": "1.00",
        "coupon_discount": "1.00",
        "cod_fee": "1.00",
        "cod_tax": "1.00"
      }
    ]
  },
  "comparison": {
    "start": "2027-01-01T00:00:00Z",
    "end": "2027-01-01T00:00:00Z",
    "customers": {
      "current": 1,
      "previous": 1,
      "change": 1,
      "percentage": "1.00",
      "direction": "Example"
    },
    "new_customers": {
      "current": 1,
      "previous": 1,
      "change": 1,
      "percentage": "1.00",
      "direction": "Example"
    },
    "returning_customers": {
      "current": 1,
      "previous": 1,
      "change": 1,
      "percentage": "1.00",
      "direction": "Example"
    },
    "repeat_customers": {
      "current": 1,
      "previous": 1,
      "change": 1,
      "percentage": "1.00",
      "direction": "Example"
    },
    "qualifying_orders": {
      "current": 1,
      "previous": 1,
      "change": 1,
      "percentage": "1.00",
      "direction": "Example"
    },
    "gross_sales": [
      {
        "current": "1.00",
        "previous": "1.00",
        "change": "1.00",
        "percentage": "1.00",
        "direction": "Example",
        "currency": "Example"
      }
    ]
  }
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/analytics/customers/`, params })
```

[Module collection](seller_analytics.postman_collection.json)

### vendor_analytics_inventory

**GET** `/api/v1/vendor/analytics/inventory/` / reports / IMPLEMENTED_FEATURE_GATED

Inventory Analytics
JWT, current OWNER of an ACTIVE vendor. Current effective inventory for tracked seller offers. Uses existing inventory read access.

Access OWNER / Bearer JWT / Gates O

Query `warehouse_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `InventoryReport` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { active_offers* integer, low_stock_offers* integer, out_of_stock_offers* integer, tracked_records* integer, active_records* integer, physical_quantity* integer, reserved_quantity* integer, available_quantity* integer, offers* integer, in_stock_offers* integer, warehouses* WarehouseCounts[] }`

Synthetic shape

```json
{
  "active_offers": 1,
  "low_stock_offers": 1,
  "out_of_stock_offers": 1,
  "tracked_records": 1,
  "active_records": 1,
  "physical_quantity": 1,
  "reserved_quantity": 1,
  "available_quantity": 1,
  "offers": 1,
  "in_stock_offers": 1,
  "warehouses": [
    {
      "tracked_records": 1,
      "active_records": 1,
      "physical_quantity": 1,
      "reserved_quantity": 1,
      "available_quantity": 1,
      "warehouse_id": "11111111-1111-4111-8111-111111111111"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/analytics/inventory/`, params })
```

[Module collection](seller_analytics.postman_collection.json)

### vendor_analytics_orders

**GET** `/api/v1/vendor/analytics/orders/` / reports / IMPLEMENTED_FEATURE_GATED

Order Analytics
JWT, current OWNER of an ACTIVE vendor. Requires public catalog, cart, checkout and orders gates. Asia/Kolkata, maximum 366 days. Example: ?period=custom&date_from=2026-06-01&date_to=2026-06-30. Amounts are grouped by currency and never indicate settlement. Current status of suborders created in range. Rates use all suborders. Durations omit missing timestamps.

Access OWNER / Bearer JWT / Gates O

Query `currency {"type": "string", "maxLength": 3, "minLength": 1}, date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, period {"enum": ["today", "yesterday", "last_7_days", "last_30_days", "this_week", "this_month", "last_month", "this_year", "custom"], "type": "string", "default": "last_30_days", "minLength": 1}, warehouse_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OrderReport` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { start* date-time, end* date-time, suborders* integer, distinct_orders* integer, status_counts* object, delivery_rate* decimal, cancellation_rate* decimal, fulfillment* DurationMetric, delivery* DurationMetric }`

Synthetic shape

```json
{
  "start": "2027-01-01T00:00:00Z",
  "end": "2027-01-01T00:00:00Z",
  "suborders": 1,
  "distinct_orders": 1,
  "status_counts": {},
  "delivery_rate": "1.00",
  "cancellation_rate": "1.00",
  "fulfillment": {
    "samples": 1,
    "average_seconds": 1
  },
  "delivery": {
    "samples": 1,
    "average_seconds": 1
  }
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/analytics/orders/`, params })
```

[Module collection](seller_analytics.postman_collection.json)

### vendor_analytics_returns

**GET** `/api/v1/vendor/analytics/returns/` / reports / IMPLEMENTED_FEATURE_GATED

Return Analytics
JWT, current OWNER of an ACTIVE vendor. Requires public catalog, cart, checkout and orders gates. Asia/Kolkata, maximum 366 days. Example: ?period=custom&date_from=2026-06-01&date_to=2026-06-30. Amounts are grouped by currency and never indicate settlement. Requires MARKETPLACE_RETURNS_ENABLED. Activity by request, inspection and refund processing time. Cohort by confirmation date.

Access OWNER / Bearer JWT / Gates O + R

Query `currency {"type": "string", "maxLength": 3, "minLength": 1}, date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, period {"enum": ["today", "yesterday", "last_7_days", "last_30_days", "this_week", "this_month", "last_month", "this_year", "custom"], "type": "string", "default": "last_30_days", "minLength": 1}, warehouse_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `ReturnReport` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { start* date-time, end* date-time, activity* RequestActivity, inspections* InspectionActivity, refunds* RefundActivity[], cohort* ReturnCohort }`

Synthetic shape

```json
{
  "start": "2027-01-01T00:00:00Z",
  "end": "2027-01-01T00:00:00Z",
  "activity": {
    "requests": 1,
    "pending_reviews": 1,
    "approved": 1,
    "rejected": 1,
    "reasons": [
      {
        "code": "Example",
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
      "currency": "Example",
      "refund_count": 1,
      "refunded_amount": "1.00"
    }
  ],
  "cohort": {
    "products_sold": 1,
    "returned_quantity": 1,
    "return_rate": "1.00"
  }
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/analytics/returns/`, params })
```

[Module collection](seller_analytics.postman_collection.json)

### vendor_analytics_sales

**GET** `/api/v1/vendor/analytics/sales/` / reports / IMPLEMENTED_FEATURE_GATED

Sales Analytics
JWT, current OWNER of an ACTIVE vendor. Requires public catalog, cart, checkout and orders gates. Asia/Kolkata, maximum 366 days. Example: ?period=custom&date_from=2026-06-01&date_to=2026-06-30. Amounts are grouped by currency and never indicate settlement. Continuous confirmation-date buckets per currency. A selected currency also fills an empty range.

Access OWNER / Bearer JWT / Gates O

Query `currency {"type": "string", "maxLength": 3, "minLength": 1}, date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, interval {"enum": ["daily", "weekly", "monthly", "yearly"], "type": "string", "default": "daily", "minLength": 1}, period {"enum": ["today", "yesterday", "last_7_days", "last_30_days", "this_week", "this_month", "last_month", "this_year", "custom"], "type": "string", "default": "last_30_days", "minLength": 1}, warehouse_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `SalesGraph` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Contract example

```json
{
  "start": "2026-06-01T00:00:00+05:30",
  "end": "2026-06-02T00:00:00+05:30",
  "interval": "daily",
  "points": [
    {
      "period_start": "2026-06-01T00:00:00+05:30",
      "period_end": "2026-06-02T00:00:00+05:30",
      "currency": "INR",
      "orders": 1,
      "suborders": 1,
      "products_sold": 2,
      "gross_sales": "120.00",
      "average_order_value": "120.00",
      "product_subtotal": "100.00",
      "product_tax": "10.00",
      "shipping": "10.00",
      "shipping_tax": "0.00",
      "coupon_discount": "0.00",
      "cod_fee": "0.00",
      "cod_tax": "0.00",
      "refunded_amount": "0.00"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/analytics/sales/`, params })
```

[Module collection](seller_analytics.postman_collection.json)

### vendor_analytics_top_products

**GET** `/api/v1/vendor/analytics/top-products/` / reports / IMPLEMENTED_FEATURE_GATED

Product Analytics
JWT, current OWNER of an ACTIVE vendor. Requires public catalog, cart, checkout and orders gates. Asia/Kolkata, maximum 366 days. Example: ?period=custom&date_from=2026-06-01&date_to=2026-06-30. Amounts are grouped by currency and never indicate settlement. Confirmed sales by product or seller offer. One-based pages of 20, maximum 50. Gross ranked within currency.

Access OWNER / Bearer JWT / Gates O

Query `currency {"type": "string", "maxLength": 3, "minLength": 1}, date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, group_by {"enum": ["product", "variant"], "type": "string", "default": "product", "minLength": 1}, ordering {"enum": ["quantity_sold", "-quantity_sold", "gross_sales", "-gross_sales"], "type": "string", "default": "-quantity_sold", "minLength": 1}, page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, period {"enum": ["today", "yesterday", "last_7_days", "last_30_days", "this_week", "this_month", "last_month", "this_year", "custom"], "type": "string", "default": "last_30_days", "minLength": 1}, product_id {"type": "string", "format": "uuid"}, warehouse_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `ProductReport` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { start* date-time, end* date-time, count* integer, page* integer, page_size* integer, results* RankedProduct[] }`

Synthetic shape

```json
{
  "start": "2027-01-01T00:00:00Z",
  "end": "2027-01-01T00:00:00Z",
  "count": 1,
  "page": 1,
  "page_size": 1,
  "results": [
    {
      "product_id": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "product_image": "Example",
      "variant_id": "11111111-1111-4111-8111-111111111111",
      "variant_sku": "Example",
      "variant_attributes": "Example",
      "offer_id": "11111111-1111-4111-8111-111111111111",
      "seller_sku": "Example",
      "currency": "Example",
      "quantity_sold": 1,
      "gross_sales": "1.00",
      "orders": 1,
      "returned_quantity": 1,
      "return_rate": "1.00"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/analytics/top-products/`, params })
```

[Module collection](seller_analytics.postman_collection.json)

## coupons

`File unconfirmed`

### marketplace_vendor_coupons_list

**GET** `/api/v1/vendor/coupons/` / promotions / IMPLEMENTED_FEATURE_GATED

marketplace vendor coupons list
List coupons owned by the authenticated active vendor OWNER. Supports search, currency, effective_status, discount_type, date range, and ordering filters. Feature-gated.

Access OWNER / Bearer JWT / Gates P

Query `code {"type": "string"}, currency {"type": "string"}, discount_type {"type": "string", "enum": ["FIXED_AMOUNT", "FREE_SHIPPING", "PERCENTAGE"]}, effective_status {"type": "string", "enum": ["ACTIVE", "EXPIRED", "INACTIVE", "SCHEDULED"]}, expired {"type": "boolean"}, is_active {"type": "boolean"}, ordering {"type": "string", "enum": ["-code", "-created_at", "-discount_value", "-ends_at", "-starts_at", "code", "created_at", "discount_value", "ends_at", "starts_at"]}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}, valid_from {"type": "string", "format": "date"}, valid_to {"type": "string", "format": "date"}`

No declared request body.

- `200` `VendorCouponList` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* VendorCoupon[] }`

Synthetic shape

```json
{
  "count": 1,
  "page": 1,
  "page_size": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "code": "Example",
      "name": "Example",
      "description": "Example",
      "owner_type": "PLATFORM",
      "funding_source": "PLATFORM",
      "discount_type": "PERCENTAGE",
      "discount_value": "1.00",
      "currency": "Example",
      "min_purchase_amount": "1.00",
      "max_discount_amount": "1.00",
      "starts_at": "2027-01-01T00:00:00Z",
      "ends_at": "2027-01-01T00:00:00Z",
      "is_active": false,
      "effective_status": "ACTIVE",
      "allowed_actions": [
        "Example"
      ],
      "global_usage_limit": 1,
      "per_customer_usage_limit": 1,
      "first_order_only": false,
      "target_product_ids": [
        "11111111-1111-4111-8111-111111111111"
      ],
      "target_category_ids": [
        "11111111-1111-4111-8111-111111111111"
      ],
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/coupons/`, params })
```

[Module collection](seller_coupons.postman_collection.json)

### marketplace_vendor_coupons_create

**POST** `/api/v1/vendor/coupons/` / promotions / IMPLEMENTED_FEATURE_GATED

marketplace vendor coupons create
Create a vendor-owned, vendor-funded coupon. Ownership and funding derive strictly server-side.

Access OWNER / Bearer JWT / Gates P

Send `application/json` / `VendorCouponCreateInput`

Inputs `object { code* string, name* string, description string, discount_type* DiscountTypeEnum, discount_value* decimal, currency string, min_purchase_amount decimal, max_discount_amount decimal, starts_at* date-time, ends_at date-time, is_active boolean, global_usage_limit integer, per_customer_usage_limit integer, first_order_only boolean, target_product_ids uuid[], target_category_ids uuid[] }`

```json
{
  "code": "SAVE15",
  "name": "Save Fifteen Percent",
  "description": "Vendor-funded seasonal discount",
  "discount_type": "PERCENTAGE",
  "discount_value": "15.00",
  "currency": "INR",
  "min_purchase_amount": "500.00",
  "max_discount_amount": "200.00",
  "starts_at": "{{starts_at}}",
  "ends_at": "{{ends_at}}",
  "is_active": true,
  "global_usage_limit": 100,
  "per_customer_usage_limit": 2,
  "first_order_only": false,
  "target_product_ids": [
    "{{target_product_ids}}"
  ],
  "target_category_ids": [
    "{{target_category_ids}}"
  ]
}
```


- `201` `VendorCoupon` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { id* uuid, code* string, name* string, description* string, owner_type* PromotionOwnerTypeEnum, funding_source* PromotionOwnerTypeEnum, discount_type* DiscountTypeEnum, discount_value* decimal, currency* string, min_purchase_amount* decimal, max_discount_amount* decimal, starts_at* date-time, ends_at* date-time, is_active* boolean, effective_status* EffectiveStatusEnum, allowed_actions* string[], global_usage_limit* integer, per_customer_usage_limit* integer, first_order_only* boolean, target_product_ids* uuid[], target_category_ids* uuid[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "Example",
  "name": "Example",
  "description": "Example",
  "owner_type": "PLATFORM",
  "funding_source": "PLATFORM",
  "discount_type": "PERCENTAGE",
  "discount_value": "1.00",
  "currency": "Example",
  "min_purchase_amount": "1.00",
  "max_discount_amount": "1.00",
  "starts_at": "2027-01-01T00:00:00Z",
  "ends_at": "2027-01-01T00:00:00Z",
  "is_active": false,
  "effective_status": "ACTIVE",
  "allowed_actions": [
    "Example"
  ],
  "global_usage_limit": 1,
  "per_customer_usage_limit": 1,
  "first_order_only": false,
  "target_product_ids": [
    "11111111-1111-4111-8111-111111111111"
  ],
  "target_category_ids": [
    "11111111-1111-4111-8111-111111111111"
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/coupons/`, data: input })
```

[Module collection](seller_coupons.postman_collection.json)

### marketplace_vendor_coupons_retrieve

**GET** `/api/v1/vendor/coupons/{coupon_id}/` / promotions / IMPLEMENTED_FEATURE_GATED

marketplace vendor coupons retrieve
Retrieve a single vendor-owned coupon. Cross-vendor returns masked 404.

Access OWNER / Bearer JWT / Gates P

Path `coupon_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorCoupon` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { id* uuid, code* string, name* string, description* string, owner_type* PromotionOwnerTypeEnum, funding_source* PromotionOwnerTypeEnum, discount_type* DiscountTypeEnum, discount_value* decimal, currency* string, min_purchase_amount* decimal, max_discount_amount* decimal, starts_at* date-time, ends_at* date-time, is_active* boolean, effective_status* EffectiveStatusEnum, allowed_actions* string[], global_usage_limit* integer, per_customer_usage_limit* integer, first_order_only* boolean, target_product_ids* uuid[], target_category_ids* uuid[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "Example",
  "name": "Example",
  "description": "Example",
  "owner_type": "PLATFORM",
  "funding_source": "PLATFORM",
  "discount_type": "PERCENTAGE",
  "discount_value": "1.00",
  "currency": "Example",
  "min_purchase_amount": "1.00",
  "max_discount_amount": "1.00",
  "starts_at": "2027-01-01T00:00:00Z",
  "ends_at": "2027-01-01T00:00:00Z",
  "is_active": false,
  "effective_status": "ACTIVE",
  "allowed_actions": [
    "Example"
  ],
  "global_usage_limit": 1,
  "per_customer_usage_limit": 1,
  "first_order_only": false,
  "target_product_ids": [
    "11111111-1111-4111-8111-111111111111"
  ],
  "target_category_ids": [
    "11111111-1111-4111-8111-111111111111"
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/coupons/${encodeURIComponent(ids.coupon_id)}/` })
```

[Module collection](seller_coupons.postman_collection.json)

### marketplace_vendor_coupons_partial_update

**PATCH** `/api/v1/vendor/coupons/{coupon_id}/` / promotions / IMPLEMENTED_FEATURE_GATED

marketplace vendor coupons partial update
Update allowed fields on a vendor-owned coupon. Protected identity/funding fields are rejected.

Access OWNER / Bearer JWT / Gates P

Path `coupon_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedCouponUpdateInput`

Inputs `object { name string, description string, discount_value decimal, min_purchase_amount decimal, max_discount_amount decimal, starts_at date-time, ends_at date-time, global_usage_limit integer, per_customer_usage_limit integer, first_order_only boolean }`

```json
{
  "name": "Updated Seasonal Discount",
  "discount_value": "10.00"
}
```


- `200` `VendorCoupon` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { id* uuid, code* string, name* string, description* string, owner_type* PromotionOwnerTypeEnum, funding_source* PromotionOwnerTypeEnum, discount_type* DiscountTypeEnum, discount_value* decimal, currency* string, min_purchase_amount* decimal, max_discount_amount* decimal, starts_at* date-time, ends_at* date-time, is_active* boolean, effective_status* EffectiveStatusEnum, allowed_actions* string[], global_usage_limit* integer, per_customer_usage_limit* integer, first_order_only* boolean, target_product_ids* uuid[], target_category_ids* uuid[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "Example",
  "name": "Example",
  "description": "Example",
  "owner_type": "PLATFORM",
  "funding_source": "PLATFORM",
  "discount_type": "PERCENTAGE",
  "discount_value": "1.00",
  "currency": "Example",
  "min_purchase_amount": "1.00",
  "max_discount_amount": "1.00",
  "starts_at": "2027-01-01T00:00:00Z",
  "ends_at": "2027-01-01T00:00:00Z",
  "is_active": false,
  "effective_status": "ACTIVE",
  "allowed_actions": [
    "Example"
  ],
  "global_usage_limit": 1,
  "per_customer_usage_limit": 1,
  "first_order_only": false,
  "target_product_ids": [
    "11111111-1111-4111-8111-111111111111"
  ],
  "target_category_ids": [
    "11111111-1111-4111-8111-111111111111"
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/vendor/coupons/${encodeURIComponent(ids.coupon_id)}/`, data: input })
```

[Module collection](seller_coupons.postman_collection.json)

### marketplace_vendor_coupons_activate

**POST** `/api/v1/vendor/coupons/{coupon_id}/activate/` / promotions / IMPLEMENTED_FEATURE_GATED

marketplace vendor coupons activate
Activate a vendor-owned coupon.

Access OWNER / Bearer JWT / Gates P

Path `coupon_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorCoupon` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { id* uuid, code* string, name* string, description* string, owner_type* PromotionOwnerTypeEnum, funding_source* PromotionOwnerTypeEnum, discount_type* DiscountTypeEnum, discount_value* decimal, currency* string, min_purchase_amount* decimal, max_discount_amount* decimal, starts_at* date-time, ends_at* date-time, is_active* boolean, effective_status* EffectiveStatusEnum, allowed_actions* string[], global_usage_limit* integer, per_customer_usage_limit* integer, first_order_only* boolean, target_product_ids* uuid[], target_category_ids* uuid[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "Example",
  "name": "Example",
  "description": "Example",
  "owner_type": "PLATFORM",
  "funding_source": "PLATFORM",
  "discount_type": "PERCENTAGE",
  "discount_value": "1.00",
  "currency": "Example",
  "min_purchase_amount": "1.00",
  "max_discount_amount": "1.00",
  "starts_at": "2027-01-01T00:00:00Z",
  "ends_at": "2027-01-01T00:00:00Z",
  "is_active": false,
  "effective_status": "ACTIVE",
  "allowed_actions": [
    "Example"
  ],
  "global_usage_limit": 1,
  "per_customer_usage_limit": 1,
  "first_order_only": false,
  "target_product_ids": [
    "11111111-1111-4111-8111-111111111111"
  ],
  "target_category_ids": [
    "11111111-1111-4111-8111-111111111111"
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/coupons/${encodeURIComponent(ids.coupon_id)}/activate/` })
```

[Module collection](seller_coupons.postman_collection.json)

### marketplace_vendor_coupons_deactivate

**POST** `/api/v1/vendor/coupons/{coupon_id}/deactivate/` / promotions / IMPLEMENTED_FEATURE_GATED

marketplace vendor coupons deactivate
Deactivate a vendor-owned coupon.

Access OWNER / Bearer JWT / Gates P

Path `coupon_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorCoupon` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { id* uuid, code* string, name* string, description* string, owner_type* PromotionOwnerTypeEnum, funding_source* PromotionOwnerTypeEnum, discount_type* DiscountTypeEnum, discount_value* decimal, currency* string, min_purchase_amount* decimal, max_discount_amount* decimal, starts_at* date-time, ends_at* date-time, is_active* boolean, effective_status* EffectiveStatusEnum, allowed_actions* string[], global_usage_limit* integer, per_customer_usage_limit* integer, first_order_only* boolean, target_product_ids* uuid[], target_category_ids* uuid[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "Example",
  "name": "Example",
  "description": "Example",
  "owner_type": "PLATFORM",
  "funding_source": "PLATFORM",
  "discount_type": "PERCENTAGE",
  "discount_value": "1.00",
  "currency": "Example",
  "min_purchase_amount": "1.00",
  "max_discount_amount": "1.00",
  "starts_at": "2027-01-01T00:00:00Z",
  "ends_at": "2027-01-01T00:00:00Z",
  "is_active": false,
  "effective_status": "ACTIVE",
  "allowed_actions": [
    "Example"
  ],
  "global_usage_limit": 1,
  "per_customer_usage_limit": 1,
  "first_order_only": false,
  "target_product_ids": [
    "11111111-1111-4111-8111-111111111111"
  ],
  "target_category_ids": [
    "11111111-1111-4111-8111-111111111111"
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/coupons/${encodeURIComponent(ids.coupon_id)}/deactivate/` })
```

[Module collection](seller_coupons.postman_collection.json)

### marketplace_vendor_coupons_summary

**GET** `/api/v1/vendor/coupons/summary/` / promotions / IMPLEMENTED_FEATURE_GATED

marketplace vendor coupons summary
Server-derived coupon status counts and confirmed redemption totals grouped by currency for the authenticated vendor OWNER. Redemption analytics and checkout coupon application remain disabled.

Access OWNER / Bearer JWT / Gates P

No declared request body.

- `200` `VendorCouponSummary` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { vendor_status* string, as_of* date-time, total_coupons* integer, active_coupons* integer, scheduled_coupons* integer, expired_coupons* integer, inactive_coupons* integer, redeemed_count* integer, redeemed_discount_by_currency* VendorCouponCurrencyTotal[], redemption_analytics_available* boolean, checkout_application_enabled* boolean }`

Synthetic shape

```json
{
  "vendor_status": "Example",
  "as_of": "2027-01-01T00:00:00Z",
  "total_coupons": 1,
  "active_coupons": 1,
  "scheduled_coupons": 1,
  "expired_coupons": 1,
  "inactive_coupons": 1,
  "redeemed_count": 1,
  "redeemed_discount_by_currency": [
    {
      "currency": "Example",
      "redemption_count": 1,
      "total_discount": "1.00"
    }
  ],
  "redemption_analytics_available": false,
  "checkout_application_enabled": false
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/coupons/summary/` })
```

[Module collection](seller_coupons.postman_collection.json)

## customers

`app/seller/customers/page.js`

### vendor_customers_list

**GET** `/api/v1/vendor/customers/` / orders / IMPLEMENTED_FEATURE_GATED

List customers by first and last confirmed purchase
Bearer JWT and current OWNER of an ACTIVE vendor. Requires marketplace public catalog, cart, checkout and orders gates. Seller-only aliases, no contacts or account IDs. Confirmed paid purchases include subsequent refunds. History also shows cancellations. Gross by currency is purchase value, never settlement. Dates are inclusive, page size 1-50 (default 20).

Access OWNER / Bearer JWT / Gates O

Query `date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, max_orders {"type": "integer", "maximum": 2147483647, "minimum": 1}, min_orders {"type": "integer", "maximum": 2147483647, "minimum": 1}, ordering {"enum": ["last_purchase", "-last_purchase", "first_purchase", "-first_purchase", "total_orders", "-total_orders"], "type": "string", "default": "-last_purchase", "minLength": 1}, page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, repeat_customer {"type": "boolean"}, search {"type": "string", "maxLength": 150, "minLength": 1}`

No declared request body.

- `200` `VendorCustomerPage` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Contract example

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


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/customers/`, params })
```

[Module collection](seller_customer_management.postman_collection.json)

### vendor_customers_retrieve

**GET** `/api/v1/vendor/customers/{customer_id}/` / orders / IMPLEMENTED_FEATURE_GATED

Customer purchase summary and five latest suborders
Bearer JWT and current OWNER of an ACTIVE vendor. Requires marketplace public catalog, cart, checkout and orders gates. Seller-only aliases, no contacts or account IDs. Confirmed paid purchases include subsequent refunds. History also shows cancellations. Gross by currency is purchase value, never settlement. Dates are inclusive, page size 1-50 (default 20).

Access OWNER / Bearer JWT / Gates O

Path `customer_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorCustomerDetail` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Contract example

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


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/customers/${encodeURIComponent(ids.customer_id)}/` })
```

[Module collection](seller_customer_management.postman_collection.json)

### vendor_customers_orders

**GET** `/api/v1/vendor/customers/{customer_id}/orders/` / orders / IMPLEMENTED_FEATURE_GATED

Seller suborders by placement date and purchase reference
Bearer JWT and current OWNER of an ACTIVE vendor. Requires marketplace public catalog, cart, checkout and orders gates. Seller-only aliases, no contacts or account IDs. Confirmed paid purchases include subsequent refunds. History also shows cancellations. Gross by currency is purchase value, never settlement. Dates are inclusive, page size 1-50 (default 20).

Access OWNER / Bearer JWT / Gates O

Path `customer_id* {"type": "string", "format": "uuid"}`

Query `date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, ordering {"enum": ["order_date", "-order_date", "grand_total", "-grand_total", "suborder_number", "-suborder_number", "status", "-status"], "type": "string", "default": "-order_date", "minLength": 1}, page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, payment_status {"enum": ["UNPAID", "PENDING", "PAID", "FAILED", "PARTIALLY_REFUNDED", "REFUNDED"], "type": "string", "minLength": 1}, search {"type": "string", "maxLength": 150, "minLength": 1}, status {"enum": ["PENDING", "CONFIRMED", "PROCESSING", "PACKED", "SHIPPED", "DELIVERED", "CANCELLED", "EXPIRED"], "type": "string", "minLength": 1}`

No declared request body.

- `200` `VendorCustomerHistory` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Contract example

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


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/customers/${encodeURIComponent(ids.customer_id)}/orders/`, params })
```

[Module collection](seller_customer_management.postman_collection.json)

## dashboard

`app/seller/dashboard/page.js`

### vendor_analytics_summary

**GET** `/api/v1/vendor/analytics/summary/` / reports / IMPLEMENTED_FEATURE_GATED

Dashboard
JWT, current OWNER of an ACTIVE vendor. Requires public catalog, cart, checkout and orders gates. Asia/Kolkata, maximum 366 days. Example: ?period=custom&date_from=2026-06-01&date_to=2026-06-30. Amounts are grouped by currency and never indicate settlement. Confirmation sales, placement operations, live stock. Conversion unavailable without visitor tracking.

Access OWNER / Bearer JWT / Gates O

Query `compare_previous {"type": "boolean", "default": true}, currency {"type": "string", "maxLength": 3, "minLength": 1}, date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, period {"enum": ["today", "yesterday", "last_7_days", "last_30_days", "this_week", "this_month", "last_month", "this_year", "custom"], "type": "string", "default": "last_30_days", "minLength": 1}, warehouse_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `DashboardReport` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { start* date-time, end* date-time, current* DashboardMetrics, comparison* Comparison, stock* StockCards, conversion* ConversionAvailability }`

Synthetic shape

```json
{
  "start": "2027-01-01T00:00:00Z",
  "end": "2027-01-01T00:00:00Z",
  "current": {
    "customers": 1,
    "new_customers": 1,
    "returning_customers": 1,
    "repeat_customers": 1,
    "repeat_purchase_rate": "1.00",
    "orders_per_customer": "1.00",
    "qualifying_orders": 1,
    "sales": [
      {
        "currency": "Example",
        "gross_sales": "1.00",
        "orders": 1,
        "suborders": 1,
        "products_sold": 1,
        "refunded_amount": "1.00",
        "average_order_value": "1.00",
        "product_subtotal": "1.00",
        "product_tax": "1.00",
        "shipping": "1.00",
        "shipping_tax": "1.00",
        "coupon_discount": "1.00",
        "cod_fee": "1.00",
        "cod_tax": "1.00"
      }
    ],
    "operations": {
      "suborders": 1,
      "distinct_orders": 1,
      "status_counts": {},
      "delivery_rate": "1.00",
      "cancellation_rate": "1.00",
      "fulfillment": {
        "samples": 1,
        "average_seconds": 1
      },
      "delivery": {
        "samples": 1,
        "average_seconds": 1
      }
    },
    "products_sold": 1,
    "returned_quantity": 1
  },
  "comparison": {
    "start": "2027-01-01T00:00:00Z",
    "end": "2027-01-01T00:00:00Z",
    "customers": {
      "current": 1,
      "previous": 1,
      "change": 1,
      "percentage": "1.00",
      "direction": "Example"
    },
    "new_customers": {
      "current": 1,
      "previous": 1,
      "change": 1,
      "percentage": "1.00",
      "direction": "Example"
    },
    "returning_customers": {
      "current": 1,
      "previous": 1,
      "change": 1,
      "percentage": "1.00",
      "direction": "Example"
    },
    "repeat_customers": {
      "current": 1,
      "previous": 1,
      "change": 1,
      "percentage": "1.00",
      "direction": "Example"
    },
    "qualifying_orders": {
      "current": 1,
      "previous": 1,
      "change": 1,
      "percentage": "1.00",
      "direction": "Example"
    },
    "gross_sales": [
      {
        "current": "1.00",
        "previous": "1.00",
        "change": "1.00",
        "percentage": "1.00",
        "direction": "Example",
        "currency": "Example"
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
    "conversion_rate": "1.00",
    "reason": "Example"
  }
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/analytics/summary/`, params })
```

[Module collection](seller_analytics.postman_collection.json)

## inventory

`app/seller/inventory/page.js`

### vendor_inventory_list

**GET** `/api/v1/vendor/inventory/` / inventory / FRONTEND_VERIFICATION_REQUIRED

List authenticated vendor's marketplace offer inventory


Access OWNER / Bearer JWT / Gates -

Query `is_active {"type": "boolean"}, offer_id {"type": "string", "format": "uuid"}, product_id {"type": "string", "format": "uuid"}, stock_status {"type": "string"}, variant_id {"type": "string", "format": "uuid"}, warehouse_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OfferInventoryResponse[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Inventory or offer not found / inaccessible.

- `409` `object { code string, detail string }` Duplicate, insufficient stock, or conflict.

Bind `object { id* uuid, offer_id* uuid, vendor_id* uuid, warehouse_id* uuid, product_id* uuid, variant_id* uuid, quantity* integer, reserved_quantity* integer, available_quantity* integer, low_stock_threshold* integer, track_inventory* boolean, is_active* boolean, stock_status* string }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "offer_id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111",
    "warehouse_id": "11111111-1111-4111-8111-111111111111",
    "product_id": "11111111-1111-4111-8111-111111111111",
    "variant_id": "11111111-1111-4111-8111-111111111111",
    "quantity": 1,
    "reserved_quantity": 1,
    "available_quantity": 1,
    "low_stock_threshold": 1,
    "track_inventory": false,
    "is_active": false,
    "stock_status": "Example"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/inventory/`, params })
```

[Module collection](seller_inventory.postman_collection.json)

### vendor_inventory_create

**POST** `/api/v1/vendor/inventory/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Create offer+warehouse inventory record (tracked)


Access OWNER / Bearer JWT / Gates -

Send `application/json` / `OfferInventoryCreate`

Inputs `object { offer_id* uuid, warehouse_id* uuid, initial_quantity integer, low_stock_threshold integer, is_active boolean, reason string }`

```json
{
  "offer_id": "{{offer_id}}",
  "warehouse_id": "{{warehouse_id}}",
  "initial_quantity": 25,
  "low_stock_threshold": 5,
  "is_active": true,
  "reason": "Initial stock"
}
```


- `201` `OfferInventoryResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Inventory or offer not found / inaccessible.

- `409` `object { code string, detail string }` Duplicate, insufficient stock, or conflict.

Bind `object { id* uuid, offer_id* uuid, vendor_id* uuid, warehouse_id* uuid, product_id* uuid, variant_id* uuid, quantity* integer, reserved_quantity* integer, available_quantity* integer, low_stock_threshold* integer, track_inventory* boolean, is_active* boolean, stock_status* string }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "quantity": 1,
  "reserved_quantity": 1,
  "available_quantity": 1,
  "low_stock_threshold": 1,
  "track_inventory": false,
  "is_active": false,
  "stock_status": "Example"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/inventory/`, data: input })
```

[Module collection](seller_inventory.postman_collection.json)

### vendor_inventory_detail

**GET** `/api/v1/vendor/inventory/{inventory_id}/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Retrieve one authorized offer inventory record


Access OWNER / Bearer JWT / Gates -

Path `inventory_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OfferInventoryResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Inventory or offer not found / inaccessible.

- `409` `object { code string, detail string }` Duplicate, insufficient stock, or conflict.

Bind `object { id* uuid, offer_id* uuid, vendor_id* uuid, warehouse_id* uuid, product_id* uuid, variant_id* uuid, quantity* integer, reserved_quantity* integer, available_quantity* integer, low_stock_threshold* integer, track_inventory* boolean, is_active* boolean, stock_status* string }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "quantity": 1,
  "reserved_quantity": 1,
  "available_quantity": 1,
  "low_stock_threshold": 1,
  "track_inventory": false,
  "is_active": false,
  "stock_status": "Example"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/inventory/${encodeURIComponent(ids.inventory_id)}/` })
```

[Module collection](seller_inventory.postman_collection.json)

### vendor_inventory_update_config

**PATCH** `/api/v1/vendor/inventory/{inventory_id}/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Update supported offer inventory configuration fields


Access OWNER / Bearer JWT / Gates -

Path `inventory_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedOfferInventoryConfigUpdate`

Inputs `object { low_stock_threshold integer, is_active boolean }`

```json
{
  "low_stock_threshold": 10,
  "is_active": true
}
```


- `200` `OfferInventoryResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Inventory or offer not found / inaccessible.

- `409` `object { code string, detail string }` Duplicate, insufficient stock, or conflict.

Bind `object { id* uuid, offer_id* uuid, vendor_id* uuid, warehouse_id* uuid, product_id* uuid, variant_id* uuid, quantity* integer, reserved_quantity* integer, available_quantity* integer, low_stock_threshold* integer, track_inventory* boolean, is_active* boolean, stock_status* string }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "quantity": 1,
  "reserved_quantity": 1,
  "available_quantity": 1,
  "low_stock_threshold": 1,
  "track_inventory": false,
  "is_active": false,
  "stock_status": "Example"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/vendor/inventory/${encodeURIComponent(ids.inventory_id)}/`, data: input })
```

[Module collection](seller_inventory.postman_collection.json)

### vendor_inventory_adjust

**POST** `/api/v1/vendor/inventory/{inventory_id}/adjust/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Adjust on-hand stock quantity (mandatory reason)


Access OWNER / Bearer JWT / Gates -

Path `inventory_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `OfferStockAdjust`

Inputs `object { new_quantity* integer, reason* string, reference_type string, reference_id string }`

```json
{
  "new_quantity": 30,
  "reason": "Cycle count reconciliation"
}
```


- `200` `OfferStockMutationResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Inventory or offer not found / inaccessible.

- `409` `object { code string, detail string }` Duplicate, insufficient stock, or conflict.

Bind `object { inventory* OfferInventoryResponse, movement* OfferStockMovementResponse }`

Synthetic shape

```json
{
  "inventory": {
    "id": "11111111-1111-4111-8111-111111111111",
    "offer_id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111",
    "warehouse_id": "11111111-1111-4111-8111-111111111111",
    "product_id": "11111111-1111-4111-8111-111111111111",
    "variant_id": "11111111-1111-4111-8111-111111111111",
    "quantity": 1,
    "reserved_quantity": 1,
    "available_quantity": 1,
    "low_stock_threshold": 1,
    "track_inventory": false,
    "is_active": false,
    "stock_status": "Example"
  },
  "movement": {
    "id": "11111111-1111-4111-8111-111111111111",
    "inventory_id": "11111111-1111-4111-8111-111111111111",
    "movement_type": "Example",
    "quantity": 1,
    "previous_quantity": 1,
    "new_quantity": 1,
    "reference_type": "Example",
    "reference_id": "Example",
    "reason": "Example",
    "changed_by_id": 1,
    "created_at": "2027-01-01T00:00:00Z"
  }
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/inventory/${encodeURIComponent(ids.inventory_id)}/adjust/`, data: input })
```

[Module collection](seller_inventory.postman_collection.json)

### vendor_inventory_damage

**POST** `/api/v1/vendor/inventory/{inventory_id}/damage/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Record damaged stock write-off (mandatory reason)


Access OWNER / Bearer JWT / Gates -

Path `inventory_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `OfferStockReasonDelta`

Inputs `object { quantity* integer, reason* string, reference_type string, reference_id string }`

```json
{
  "quantity": 1,
  "reason": "Damaged in warehouse"
}
```


- `200` `OfferStockMutationResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Inventory or offer not found / inaccessible.

- `409` `object { code string, detail string }` Duplicate, insufficient stock, or conflict.

Bind `object { inventory* OfferInventoryResponse, movement* OfferStockMovementResponse }`

Synthetic shape

```json
{
  "inventory": {
    "id": "11111111-1111-4111-8111-111111111111",
    "offer_id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111",
    "warehouse_id": "11111111-1111-4111-8111-111111111111",
    "product_id": "11111111-1111-4111-8111-111111111111",
    "variant_id": "11111111-1111-4111-8111-111111111111",
    "quantity": 1,
    "reserved_quantity": 1,
    "available_quantity": 1,
    "low_stock_threshold": 1,
    "track_inventory": false,
    "is_active": false,
    "stock_status": "Example"
  },
  "movement": {
    "id": "11111111-1111-4111-8111-111111111111",
    "inventory_id": "11111111-1111-4111-8111-111111111111",
    "movement_type": "Example",
    "quantity": 1,
    "previous_quantity": 1,
    "new_quantity": 1,
    "reference_type": "Example",
    "reference_id": "Example",
    "reason": "Example",
    "changed_by_id": 1,
    "created_at": "2027-01-01T00:00:00Z"
  }
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/inventory/${encodeURIComponent(ids.inventory_id)}/damage/`, data: input })
```

[Module collection](seller_inventory.postman_collection.json)

### vendor_inventory_movements

**GET** `/api/v1/vendor/inventory/{inventory_id}/movements/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Retrieve append-only stock movement history for an offer inventory record


Access OWNER / Bearer JWT / Gates -

Path `inventory_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OfferStockMovementResponse[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Inventory or offer not found / inaccessible.

- `409` `object { code string, detail string }` Duplicate, insufficient stock, or conflict.

Bind `object { id* uuid, inventory_id* uuid, movement_type* string, quantity* integer, previous_quantity* integer, new_quantity* integer, reference_type* string, reference_id* string, reason* string, changed_by_id* integer, created_at* date-time }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "inventory_id": "11111111-1111-4111-8111-111111111111",
    "movement_type": "Example",
    "quantity": 1,
    "previous_quantity": 1,
    "new_quantity": 1,
    "reference_type": "Example",
    "reference_id": "Example",
    "reason": "Example",
    "changed_by_id": 1,
    "created_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/inventory/${encodeURIComponent(ids.inventory_id)}/movements/` })
```

[Module collection](seller_inventory.postman_collection.json)

### vendor_inventory_reservations

**GET** `/api/v1/vendor/inventory/{inventory_id}/reservations/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Retrieve read-only reservation history for an offer inventory record


Access OWNER / Bearer JWT / Gates -

Path `inventory_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OfferStockReservationResponse[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Inventory or offer not found / inaccessible.

- `409` `object { code string, detail string }` Duplicate, insufficient stock, or conflict.

Bind `object { id* uuid, inventory_id* uuid, quantity* integer, reference_type* string, reference_id* string, status* string, expires_at* date-time, created_at* date-time }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "inventory_id": "11111111-1111-4111-8111-111111111111",
    "quantity": 1,
    "reference_type": "Example",
    "reference_id": "Example",
    "status": "Example",
    "expires_at": "2027-01-01T00:00:00Z",
    "created_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/inventory/${encodeURIComponent(ids.inventory_id)}/reservations/` })
```

[Module collection](seller_inventory.postman_collection.json)

### vendor_inventory_stock_in

**POST** `/api/v1/vendor/inventory/{inventory_id}/stock-in/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Add physical stock to an offer inventory record


Access OWNER / Bearer JWT / Gates -

Path `inventory_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `OfferStockDelta`

Inputs `object { quantity* integer, reason string, reference_type string, reference_id string }`

```json
{
  "quantity": 10,
  "reason": "Restock shipment"
}
```


- `200` `OfferStockMutationResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Inventory or offer not found / inaccessible.

- `409` `object { code string, detail string }` Duplicate, insufficient stock, or conflict.

Bind `object { inventory* OfferInventoryResponse, movement* OfferStockMovementResponse }`

Synthetic shape

```json
{
  "inventory": {
    "id": "11111111-1111-4111-8111-111111111111",
    "offer_id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111",
    "warehouse_id": "11111111-1111-4111-8111-111111111111",
    "product_id": "11111111-1111-4111-8111-111111111111",
    "variant_id": "11111111-1111-4111-8111-111111111111",
    "quantity": 1,
    "reserved_quantity": 1,
    "available_quantity": 1,
    "low_stock_threshold": 1,
    "track_inventory": false,
    "is_active": false,
    "stock_status": "Example"
  },
  "movement": {
    "id": "11111111-1111-4111-8111-111111111111",
    "inventory_id": "11111111-1111-4111-8111-111111111111",
    "movement_type": "Example",
    "quantity": 1,
    "previous_quantity": 1,
    "new_quantity": 1,
    "reference_type": "Example",
    "reference_id": "Example",
    "reason": "Example",
    "changed_by_id": 1,
    "created_at": "2027-01-01T00:00:00Z"
  }
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/inventory/${encodeURIComponent(ids.inventory_id)}/stock-in/`, data: input })
```

[Module collection](seller_inventory.postman_collection.json)

### vendor_inventory_stock_out

**POST** `/api/v1/vendor/inventory/{inventory_id}/stock-out/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Remove unreserved physical stock from an offer inventory record


Access OWNER / Bearer JWT / Gates -

Path `inventory_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `OfferStockDelta`

Inputs `object { quantity* integer, reason string, reference_type string, reference_id string }`

```json
{
  "quantity": 2,
  "reason": "Internal transfer"
}
```


- `200` `OfferStockMutationResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Inventory or offer not found / inaccessible.

- `409` `object { code string, detail string }` Duplicate, insufficient stock, or conflict.

Bind `object { inventory* OfferInventoryResponse, movement* OfferStockMovementResponse }`

Synthetic shape

```json
{
  "inventory": {
    "id": "11111111-1111-4111-8111-111111111111",
    "offer_id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111",
    "warehouse_id": "11111111-1111-4111-8111-111111111111",
    "product_id": "11111111-1111-4111-8111-111111111111",
    "variant_id": "11111111-1111-4111-8111-111111111111",
    "quantity": 1,
    "reserved_quantity": 1,
    "available_quantity": 1,
    "low_stock_threshold": 1,
    "track_inventory": false,
    "is_active": false,
    "stock_status": "Example"
  },
  "movement": {
    "id": "11111111-1111-4111-8111-111111111111",
    "inventory_id": "11111111-1111-4111-8111-111111111111",
    "movement_type": "Example",
    "quantity": 1,
    "previous_quantity": 1,
    "new_quantity": 1,
    "reference_type": "Example",
    "reference_id": "Example",
    "reason": "Example",
    "changed_by_id": 1,
    "created_at": "2027-01-01T00:00:00Z"
  }
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/inventory/${encodeURIComponent(ids.inventory_id)}/stock-out/`, data: input })
```

[Module collection](seller_inventory.postman_collection.json)

### vendor_offer_availability

**GET** `/api/v1/vendor/inventory/offers/{offer_id}/availability/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Retrieve aggregate and per-warehouse availability for an authorized offer


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

Query `quantity {"type": "integer"}, warehouse_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OfferAvailabilityResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Inventory or offer not found / inaccessible.

- `409` `object { code string, detail string }` Duplicate, insufficient stock, or conflict.

Bind `object { offer_id* uuid, requested_quantity* integer, warehouses* WarehouseStockResponse[], total_physical_quantity* integer, total_reserved_quantity* integer, total_available_quantity* integer, max_single_warehouse_available* integer, can_fulfill_from_single_warehouse* boolean }`

Synthetic shape

```json
{
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "requested_quantity": 1,
  "warehouses": [
    {
      "inventory_id": "11111111-1111-4111-8111-111111111111",
      "warehouse_id": "11111111-1111-4111-8111-111111111111",
      "warehouse_state": "Example",
      "pickup": false,
      "is_active": false,
      "track_inventory": false,
      "quantity": 1,
      "reserved_quantity": 1,
      "effective_reserved": 1,
      "available_quantity": 1,
      "is_eligible_for_reservation": false,
      "can_fulfill_requested": false
    }
  ],
  "total_physical_quantity": 1,
  "total_reserved_quantity": 1,
  "total_available_quantity": 1,
  "max_single_warehouse_available": 1,
  "can_fulfill_from_single_warehouse": false
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/inventory/offers/${encodeURIComponent(ids.offer_id)}/availability/`, params })
```

[Module collection](seller_inventory.postman_collection.json)

### v1_vendors_warehouses_list

**GET** `/api/v1/vendors/warehouses/` / warehouses / FRONTEND_VERIFICATION_REQUIRED

List sites by state and purpose. Search label, city or region. Default page size 20, maximum 100.
Bearer JWT. Active vendor member required. List sites by state and purpose. Search label, city or region. Default page size 20, maximum 100.

Access OWNER or STAFF / Bearer JWT / Gates -

Query `ordering {"enum": ["created_at", "-created_at", "updated_at", "-updated_at", "label", "-label", "city", "-city", "region", "-region", "state", "-state"], "type": "string", "minLength": 1}, page {"type": "integer", "minimum": 1}, page_size {"type": "integer", "maximum": 100, "minimum": 1}, pickup {"type": "boolean"}, returns {"type": "boolean"}, search {"type": "string", "maxLength": 100}, state {"enum": ["PENDING", "ACTIVE", "INACTIVE", "REJECTED"], "type": "string", "minLength": 1}`

No declared request body.

- `200` `WarehousePage` 

- `400` `object { code string, detail string }` Invalid fields, purpose, ISO country, postal code, contact or filters.

- `401` `object { code string, detail string }` Missing or invalid JWT.

- `403` `object { code string, detail string }` Membership or owner permission required.

- `404` `object { code string, detail string }` Warehouse or page unavailable.

- `409` `object { code string, detail string }` Duplicate warehouse name. Also returned for invalid transitions or defaults.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "count": 1,
  "previous": null,
  "next": null,
  "results": [
    {
      "id": "00000000-0000-4000-8000-000000000001",
      "label": "North Hub",
      "city": "Delhi",
      "region": "Delhi",
      "postal_code": "110001",
      "country": "IN",
      "state": "PENDING",
      "pickup": true,
      "returns": true,
      "default_pickup": false,
      "default_return": false
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/warehouses/`, params })
```

[Module collection](seller_warehouses.postman_collection.json)

### v1_vendors_warehouses_create

**POST** `/api/v1/vendors/warehouses/` / warehouses / FRONTEND_VERIFICATION_REQUIRED

Create a PENDING site with pickup or returns enabled
Bearer JWT. Eligible active vendor owner required. Create a PENDING site with pickup or returns enabled

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Send `application/json` / `WarehouseCreate`

Inputs `object { label* string, contact_name* string, contact_phone* string, address_line1* string, address_line2 string, city* string, region* string, postal_code* string, country* string, pickup boolean, returns boolean }`

```json
{
  "label": "Primary Dispatch Hub",
  "contact_name": "Dispatch Manager",
  "contact_phone": "+91 9876500001",
  "address_line1": "Plot 12 Industrial Area",
  "address_line2": "Unit B",
  "city": "Bengaluru",
  "region": "Karnataka",
  "postal_code": "560001",
  "country": "IN",
  "pickup": true,
  "returns": true
}
```


- `201` `WarehouseList` 

- `400` `object { code string, detail string }` Invalid fields, purpose, ISO country, postal code, contact or filters.

- `401` `object { code string, detail string }` Missing or invalid JWT.

- `403` `object { code string, detail string }` Membership or owner permission required.

- `404` `object { code string, detail string }` Warehouse or page unavailable.

- `409` `object { code string, detail string }` Duplicate warehouse name. Also returned for invalid transitions or defaults.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "label": "North Hub",
  "city": "Delhi",
  "region": "Delhi",
  "postal_code": "110001",
  "country": "IN",
  "state": "PENDING",
  "pickup": true,
  "returns": true,
  "default_pickup": false,
  "default_return": false
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/warehouses/`, data: input })
```

[Module collection](seller_warehouses.postman_collection.json)

### v1_vendors_warehouses_retrieve

**GET** `/api/v1/vendors/warehouses/{warehouse_id}/` / warehouses / FRONTEND_VERIFICATION_REQUIRED

Read a site. Owners receive audited masks. Staff receive null contact and address.
Bearer JWT. Active vendor member required. Read a site. Owners receive audited masks. Staff receive null contact and address.

Access OWNER or STAFF / Bearer JWT / Gates -

Path `warehouse_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `WarehouseDetail` 

- `400` `object { code string, detail string }` Invalid fields, purpose, ISO country, postal code, contact or filters.

- `401` `object { code string, detail string }` Missing or invalid JWT.

- `403` `object { code string, detail string }` Membership or owner permission required.

- `404` `object { code string, detail string }` Warehouse or page unavailable.

- `409` `object { code string, detail string }` Duplicate warehouse name. Also returned for invalid transitions or defaults.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "label": "North Hub",
  "city": "Delhi",
  "region": "Delhi",
  "postal_code": "110001",
  "country": "IN",
  "state": "PENDING",
  "pickup": true,
  "returns": true,
  "default_pickup": false,
  "default_return": false,
  "contact": {
    "contact_name_masked": "S***** C******",
    "contact_phone_masked": "+********0001"
  },
  "address": {
    "address_line1_masked": "1** E****** R***",
    "address_line2_masked": null
  }
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/warehouses/${encodeURIComponent(ids.warehouse_id)}/` })
```

[Module collection](seller_warehouses.postman_collection.json)

### v1_vendors_warehouses_partial_update

**PATCH** `/api/v1/vendors/warehouses/{warehouse_id}/` / warehouses / FRONTEND_VERIFICATION_REQUIRED

Edit a site. Only PENDING addresses may change.
Bearer JWT. Eligible active vendor owner required. Edit a site. Only PENDING addresses may change.

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Path `warehouse_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedWarehouseUpdate`

Inputs `object { label string, contact_name string, contact_phone string, address_line1 string, address_line2 string, city string, region string, postal_code string, country string, pickup boolean, returns boolean }`

```json
{
  "label": "Primary Dispatch Hub Revised"
}
```


- `200` `WarehouseList` 

- `400` `object { code string, detail string }` Invalid fields, purpose, ISO country, postal code, contact or filters.

- `401` `object { code string, detail string }` Missing or invalid JWT.

- `403` `object { code string, detail string }` Membership or owner permission required.

- `404` `object { code string, detail string }` Warehouse or page unavailable.

- `409` `object { code string, detail string }` Duplicate warehouse name. Also returned for invalid transitions or defaults.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "label": "North Hub",
  "city": "Delhi",
  "region": "Delhi",
  "postal_code": "110001",
  "country": "IN",
  "state": "PENDING",
  "pickup": true,
  "returns": true,
  "default_pickup": false,
  "default_return": false
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/vendors/warehouses/${encodeURIComponent(ids.warehouse_id)}/`, data: input })
```

[Module collection](seller_warehouses.postman_collection.json)

### v1_vendors_warehouses_deactivate_create

**POST** `/api/v1/vendors/warehouses/{warehouse_id}/deactivate/` / warehouses / FRONTEND_VERIFICATION_REQUIRED

Change ACTIVE to INACTIVE and clear both defaults without fallback
Bearer JWT. Eligible active vendor owner required. Change ACTIVE to INACTIVE and clear both defaults without fallback

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Path `warehouse_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `WarehouseDeactivation`

Inputs `object { reason_code string }`

```json
{
  "reason_code": "SITE_RELOCATED"
}
```


- `200` `WarehouseList` 

- `400` `object { code string, detail string }` Invalid fields, purpose, ISO country, postal code, contact or filters.

- `401` `object { code string, detail string }` Missing or invalid JWT.

- `403` `object { code string, detail string }` Membership or owner permission required.

- `404` `object { code string, detail string }` Warehouse or page unavailable.

- `409` `object { code string, detail string }` Duplicate warehouse name. Also returned for invalid transitions or defaults.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "label": "North Hub",
  "city": "Delhi",
  "region": "Delhi",
  "postal_code": "110001",
  "country": "IN",
  "state": "INACTIVE",
  "pickup": true,
  "returns": true,
  "default_pickup": false,
  "default_return": false
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/warehouses/${encodeURIComponent(ids.warehouse_id)}/deactivate/`, data: input })
```

[Module collection](seller_warehouses.postman_collection.json)

### vendor_warehouse_documents_capabilities

**GET** `/api/v1/vendors/warehouses/{warehouse_id}/documents/` / warehouses / IMPLEMENTED_NOT_DEPLOYED

Get warehouse document upload capabilities (policy-blocked M11)
Returns owner-scoped warehouse document capability metadata. Mandatory document types and approval requirements remain pending SPA-12A M11 policy sign-off; uploads are disabled and existing warehouse workflows are unblocked.

Access OWNER / Bearer JWT / Gates -

Path `warehouse_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `no declared schema` Warehouse document capability metadata

- `401` `no declared schema` Authentication required

- `403` `no declared schema` Active vendor OWNER required

- `404` `no declared schema` Warehouse not found

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/warehouses/${encodeURIComponent(ids.warehouse_id)}/documents/` })
```

[Module collection](seller_warehouses.postman_collection.json)

### v1_vendors_warehouses_replace_create

**POST** `/api/v1/vendors/warehouses/{warehouse_id}/replace/` / warehouses / FRONTEND_VERIFICATION_REQUIRED

Create a new PENDING site. deactivate_old optionally retires the ACTIVE original.
Bearer JWT. Eligible active vendor owner required. Create a new PENDING site. deactivate_old optionally retires the ACTIVE original.

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Path `warehouse_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `WarehouseReplacement`

Inputs `object { label* string, contact_name* string, contact_phone* string, address_line1* string, address_line2 string, city* string, region* string, postal_code* string, country* string, pickup boolean, returns boolean, deactivate_old boolean }`

```json
{
  "label": "Replacement Dispatch Hub",
  "contact_name": "Dispatch Manager",
  "contact_phone": "+91 9876500002",
  "address_line1": "Plot 44 Logistics Park",
  "city": "Bengaluru",
  "region": "Karnataka",
  "postal_code": "560002",
  "country": "IN",
  "pickup": true,
  "returns": true,
  "deactivate_old": false
}
```


- `201` `WarehouseList` 

- `400` `object { code string, detail string }` Invalid fields, purpose, ISO country, postal code, contact or filters.

- `401` `object { code string, detail string }` Missing or invalid JWT.

- `403` `object { code string, detail string }` Membership or owner permission required.

- `404` `object { code string, detail string }` Warehouse or page unavailable.

- `409` `object { code string, detail string }` Duplicate warehouse name. Also returned for invalid transitions or defaults.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "label": "North Hub",
  "city": "Delhi",
  "region": "Delhi",
  "postal_code": "110001",
  "country": "IN",
  "state": "PENDING",
  "pickup": true,
  "returns": true,
  "default_pickup": false,
  "default_return": false
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/warehouses/${encodeURIComponent(ids.warehouse_id)}/replace/`, data: input })
```

[Module collection](seller_warehouses.postman_collection.json)

### v1_vendors_warehouses_set_default_pickup_create

**POST** `/api/v1/vendors/warehouses/{warehouse_id}/set-default-pickup/` / warehouses / FRONTEND_VERIFICATION_REQUIRED

Select an ACTIVE pickup site
Bearer JWT. Eligible active vendor owner required. Select an ACTIVE pickup site

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Path `warehouse_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `object`

Inputs `object`

```json
{}
```


- `200` `WarehouseList` 

- `400` `object { code string, detail string }` Invalid fields, purpose, ISO country, postal code, contact or filters.

- `401` `object { code string, detail string }` Missing or invalid JWT.

- `403` `object { code string, detail string }` Membership or owner permission required.

- `404` `object { code string, detail string }` Warehouse or page unavailable.

- `409` `object { code string, detail string }` Duplicate warehouse name. Also returned for invalid transitions or defaults.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "label": "North Hub",
  "city": "Delhi",
  "region": "Delhi",
  "postal_code": "110001",
  "country": "IN",
  "state": "ACTIVE",
  "pickup": true,
  "returns": true,
  "default_pickup": true,
  "default_return": false
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/warehouses/${encodeURIComponent(ids.warehouse_id)}/set-default-pickup/`, data: input })
```

[Module collection](seller_warehouses.postman_collection.json)

### v1_vendors_warehouses_set_default_return_create

**POST** `/api/v1/vendors/warehouses/{warehouse_id}/set-default-return/` / warehouses / FRONTEND_VERIFICATION_REQUIRED

Select an ACTIVE returns site
Bearer JWT. Eligible active vendor owner required. Select an ACTIVE returns site

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Path `warehouse_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `object`

Inputs `object`

```json
{}
```


- `200` `WarehouseList` 

- `400` `object { code string, detail string }` Invalid fields, purpose, ISO country, postal code, contact or filters.

- `401` `object { code string, detail string }` Missing or invalid JWT.

- `403` `object { code string, detail string }` Membership or owner permission required.

- `404` `object { code string, detail string }` Warehouse or page unavailable.

- `409` `object { code string, detail string }` Duplicate warehouse name. Also returned for invalid transitions or defaults.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "label": "North Hub",
  "city": "Delhi",
  "region": "Delhi",
  "postal_code": "110001",
  "country": "IN",
  "state": "ACTIVE",
  "pickup": true,
  "returns": true,
  "default_pickup": false,
  "default_return": true
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/warehouses/${encodeURIComponent(ids.warehouse_id)}/set-default-return/`, data: input })
```

[Module collection](seller_warehouses.postman_collection.json)

### v1_vendors_warehouses_default_pickup_retrieve

**GET** `/api/v1/vendors/warehouses/default-pickup/` / warehouses / FRONTEND_VERIFICATION_REQUIRED

Read the pickup default, or null if unset
Bearer JWT. Active vendor member required. Read the pickup default, or null if unset

Access OWNER or STAFF / Bearer JWT / Gates -

No declared request body.

- `200` `WarehouseDefaultResponse` 

- `400` `object { code string, detail string }` Invalid fields, purpose, ISO country, postal code, contact or filters.

- `401` `object { code string, detail string }` Missing or invalid JWT.

- `403` `object { code string, detail string }` Membership or owner permission required.

- `404` `object { code string, detail string }` Warehouse or page unavailable.

- `409` `object { code string, detail string }` Duplicate warehouse name. Also returned for invalid transitions or defaults.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "warehouse": null
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/warehouses/default-pickup/` })
```

[Module collection](seller_warehouses.postman_collection.json)

### v1_vendors_warehouses_default_return_retrieve

**GET** `/api/v1/vendors/warehouses/default-return/` / warehouses / FRONTEND_VERIFICATION_REQUIRED

Read the return default, or null if unset
Bearer JWT. Active vendor member required. Read the return default, or null if unset

Access OWNER or STAFF / Bearer JWT / Gates -

No declared request body.

- `200` `WarehouseDefaultResponse` 

- `400` `object { code string, detail string }` Invalid fields, purpose, ISO country, postal code, contact or filters.

- `401` `object { code string, detail string }` Missing or invalid JWT.

- `403` `object { code string, detail string }` Membership or owner permission required.

- `404` `object { code string, detail string }` Warehouse or page unavailable.

- `409` `object { code string, detail string }` Duplicate warehouse name. Also returned for invalid transitions or defaults.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "warehouse": null
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/warehouses/default-return/` })
```

[Module collection](seller_warehouses.postman_collection.json)

## invoices

`File unconfirmed`

### vendor_invoice_list

**GET** `/api/v1/vendor/invoices/` / orders / IMPLEMENTED_FEATURE_GATED

vendor invoice list
Active vendor OWNER. Only this vendor's invoices. Requires marketplace order gates, GST and invoices enabled. Draft PDFs only. Legal issuance disabled.

Access OWNER / Bearer JWT / Gates I

Query `date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, financial_year {"type": "string", "maxLength": 16, "minLength": 1}, invoice_number {"type": "string", "maxLength": 80, "minLength": 1}, order_number {"type": "string", "maxLength": 100, "minLength": 1}, page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, status {"enum": ["DRAFT", "ISSUED", "CANCELLED"], "type": "string", "minLength": 1}, suborder_number {"type": "string", "maxLength": 100, "minLength": 1}`

No declared request body.

- `200` `InvoicePage` 

- `400` `no declared schema` Invalid input

- `401` `no declared schema` JWT required

- `403` `no declared schema` Access denied

- `404` `no declared schema` Disabled or unavailable

- `409` `no declared schema` Missing trusted context or unavailable draft

- `429` `no declared schema` Throttled

- `503` `no declared schema` Temporarily unavailable

Bind `object { page integer, page_size integer, count* integer, results* InvoiceSnapshot[] }`

Synthetic shape

```json
{
  "page": 1,
  "page_size": 1,
  "count": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "invoice_number": "Example",
      "order_number": "Example",
      "suborder_number": "Example",
      "vendor_id": "11111111-1111-4111-8111-111111111111",
      "financial_year": "Example",
      "status": "DRAFT",
      "is_legal_tax_invoice": false,
      "issue_date": "2027-01-01",
      "created_at": "2027-01-01T00:00:00Z",
      "supplier_legal_name": "Example",
      "supplier_gstin_masked": "Example",
      "supplier_is_gst_registered": false,
      "supplier_state": "Example",
      "place_of_supply_state": "Example",
      "buyer_name": "Example",
      "billing_address_snapshot": {
        "full_name": "Example",
        "address_line_1": "Example",
        "address_line_2": "Example",
        "city": "Example",
        "state": "Example",
        "postal_code": "Example",
        "country": "Example"
      },
      "shipping_address_snapshot": {
        "full_name": "Example",
        "address_line_1": "Example",
        "address_line_2": "Example",
        "city": "Example",
        "state": "Example",
        "postal_code": "Example",
        "country": "Example"
      },
      "currency": "Example",
      "gross_merchandise_total": "1.00",
      "product_discount_total": "1.00",
      "coupon_discount_total": "1.00",
      "taxable_value": "1.00",
      "cgst_total": "1.00",
      "sgst_total": "1.00",
      "igst_total": "1.00",
      "utgst_total": "1.00",
      "cess_total": "1.00",
      "tax_total": "1.00",
      "shipping_charge": "1.00",
      "shipping_discount": "1.00",
      "shipping_tax": "1.00",
      "cod_fee": "1.00",
      "cod_tax": "1.00",
      "grand_total": "1.00"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/invoices/`, params })
```

[Module collection](seller_invoices.postman_collection.json)

### vendor_invoice_detail

**GET** `/api/v1/vendor/invoices/{invoice_id}/` / orders / IMPLEMENTED_FEATURE_GATED

vendor invoice detail
Active vendor OWNER. Only this vendor's invoices. Requires marketplace order gates, GST and invoices enabled. Draft PDFs only. Legal issuance disabled.

Access OWNER / Bearer JWT / Gates I

Path `invoice_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `InvoiceSnapshot` 

- `400` `no declared schema` Invalid input

- `401` `no declared schema` JWT required

- `403` `no declared schema` Access denied

- `404` `no declared schema` Disabled or unavailable

- `409` `no declared schema` Missing trusted context or unavailable draft

- `429` `no declared schema` Throttled

- `503` `no declared schema` Temporarily unavailable

Bind `object { id* uuid, invoice_number* string, order_number* string, suborder_number* string, vendor_id* uuid, financial_year* string, status* InvoiceSnapshotStatusEnum, is_legal_tax_invoice* boolean, issue_date* date, created_at* date-time, supplier_legal_name* string, supplier_gstin_masked* string, supplier_is_gst_registered* boolean, supplier_state* string, place_of_supply_state* string, buyer_name* string, billing_address_snapshot* InvoiceAddress, shipping_address_snapshot* InvoiceAddress, currency* string, gross_merchandise_total* decimal, product_discount_total* decimal, coupon_discount_total* decimal, taxable_value* decimal, cgst_total* decimal, sgst_total* decimal, igst_total* decimal, utgst_total* decimal, cess_total* decimal, tax_total* decimal, shipping_charge* decimal, shipping_discount* decimal, shipping_tax* decimal, cod_fee* decimal, cod_tax* decimal, grand_total* decimal }`

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/invoices/${encodeURIComponent(ids.invoice_id)}/` })
```

[Module collection](seller_invoices.postman_collection.json)

### vendor_invoice_download

**GET** `/api/v1/vendor/invoices/{invoice_id}/download/` / orders / IMPLEMENTED_FEATURE_GATED

vendor invoice download
Active vendor OWNER. Only this vendor's invoices. Requires marketplace order gates, GST and invoices enabled. Draft PDFs only. Legal issuance disabled.

Access OWNER / Bearer JWT / Gates I

Path `invoice_id* {"type": "string", "format": "uuid"}`

Query `format {"type": "string", "enum": ["json", "pdf"]}`

No declared request body.

- `200` `binary` 

- `400` `no declared schema` Invalid input

- `401` `no declared schema` JWT required

- `403` `no declared schema` Access denied

- `404` `no declared schema` Disabled or unavailable

- `409` `no declared schema` Missing trusted context or unavailable draft

- `429` `no declared schema` Throttled

- `503` `no declared schema` Temporarily unavailable

Download application/pdf

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/invoices/${encodeURIComponent(ids.invoice_id)}/download/`, params, responseType: "blob" })
```

[Module collection](seller_invoices.postman_collection.json)

### vendor_invoice_items

**GET** `/api/v1/vendor/invoices/{invoice_id}/items/` / orders / IMPLEMENTED_FEATURE_GATED

vendor invoice items
Active vendor OWNER. Only this vendor's invoices. Requires marketplace order gates, GST and invoices enabled. Draft PDFs only. Legal issuance disabled.

Access OWNER / Bearer JWT / Gates I

Path `invoice_id* {"type": "string", "format": "uuid"}`

Query `page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}`

No declared request body.

- `200` `InvoiceLinePage` 

- `400` `no declared schema` Invalid input

- `401` `no declared schema` JWT required

- `403` `no declared schema` Access denied

- `404` `no declared schema` Disabled or unavailable

- `409` `no declared schema` Missing trusted context or unavailable draft

- `429` `no declared schema` Throttled

- `503` `no declared schema` Temporarily unavailable

Bind `object { page integer, page_size integer, count* integer, results* InvoiceLine[] }`

Synthetic shape

```json
{
  "page": 1,
  "page_size": 1,
  "count": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "seller_sku": "Example",
      "variant_sku": "Example",
      "hsn_sac_code": "Example",
      "quantity": 1,
      "unit_price": "1.00",
      "product_discount": "1.00",
      "coupon_discount": "1.00",
      "taxable_value": "1.00",
      "tax_percentage": "1.00",
      "cgst_amount": "1.00",
      "sgst_amount": "1.00",
      "igst_amount": "1.00",
      "utgst_amount": "1.00",
      "cess_amount": "1.00",
      "tax_amount": "1.00",
      "line_total": "1.00"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/invoices/${encodeURIComponent(ids.invoice_id)}/items/`, params })
```

[Module collection](seller_invoices.postman_collection.json)

## orders

`app/seller/orders/page.js`

### vendor_orders_list

**GET** `/api/v1/vendor/orders/` / orders / IMPLEMENTED_FEATURE_GATED

List vendor-owned suborders (active OWNER only)
Bearer JWT, active OWNER membership. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS}_ENABLED. Writes require ACTIVE vendor and only allow eligible unpaid PENDING cancellation.

Access OWNER / Bearer JWT / Gates O

Query `date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, order_number {"type": "string", "maxLength": 100, "minLength": 1}, ordering {"enum": ["created_at", "-created_at", "grand_total", "-grand_total", "suborder_number", "-suborder_number", "status", "-status"], "type": "string", "default": "-created_at", "minLength": 1}, page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, payment_status {"enum": ["UNPAID", "PENDING", "PAID", "FAILED", "PARTIALLY_REFUNDED", "REFUNDED"], "type": "string", "minLength": 1}, search {"type": "string", "maxLength": 150, "minLength": 1}, status {"enum": ["PENDING", "CONFIRMED", "PROCESSING", "PACKED", "SHIPPED", "DELIVERED", "CANCELLED", "EXPIRED"], "type": "string", "minLength": 1}, suborder_number {"type": "string", "maxLength": 100, "minLength": 1}, warehouse_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorSubOrderList` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Contract example

```json
{
  "count": 0,
  "page": 1,
  "page_size": 20,
  "results": []
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/orders/`, params })
```

[Module collection](seller_order_management.postman_collection.json)

## orders/[id]

`app/seller/orders/[id]/page.js`

### vendor_orders_retrieve

**GET** `/api/v1/vendor/orders/{suborder_id}/` / orders / IMPLEMENTED_FEATURE_GATED

Retrieve vendor-owned suborder detail (masked 404 cross-vendor)
Bearer JWT, active OWNER membership. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS}_ENABLED. Writes require ACTIVE vendor and only allow eligible unpaid PENDING cancellation.

Access OWNER / Bearer JWT / Gates O

Path `suborder_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorSubOrderDetail` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, suborder_number* string, order_number* string, warehouse_id* uuid, status* OrderStatusEnum, currency* string, grand_total* decimal, shipping_method_code* string, shipping_method_name* string, estimated_min_days* integer, estimated_max_days* integer, created_at* date-time, subtotal* decimal, discount_total* decimal, coupon_discount_total* decimal, tax_total* decimal, shipping_charge* decimal, shipping_discount* decimal, shipping_tax* decimal, cod_fee* decimal, cod_tax* decimal, customer_display_name* string, order_date* date-time, item_count* integer, total_quantity* integer, payment_method* OrderPaymentMethodEnum, payment_status* OrderFinancialStatusEnum, allowed_actions* AllowedActionsEnum[], carrier_name* string, cancellation_reason* string, confirmed_at* date-time, shipped_at* date-time, delivered_at* date-time, cancelled_at* date-time, mrp_total* decimal, shipping_address* VendorFulfillmentAddress, fulfillment* MarketplaceFulfillmentSummary, items* SellerOrderItem[] }`

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/orders/${encodeURIComponent(ids.suborder_id)}/` })
```

[Module collection](seller_customer_management.postman_collection.json)

### vendor_orders_cancel

**POST** `/api/v1/vendor/orders/{suborder_id}/cancel/` / orders / IMPLEMENTED_FEATURE_GATED

Cancel an eligible unpaid vendor-owned suborder
Bearer JWT, active OWNER membership. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS}_ENABLED. Writes require ACTIVE vendor and only allow eligible unpaid PENDING cancellation.

Access OWNER / Bearer JWT / Gates O

Path `suborder_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `MarketplaceCancelInput`

Inputs `object { reason* string }`

```json
{
  "reason": "Out of stock"
}
```


- `200` `VendorSubOrderDetail` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, suborder_number* string, order_number* string, warehouse_id* uuid, status* OrderStatusEnum, currency* string, grand_total* decimal, shipping_method_code* string, shipping_method_name* string, estimated_min_days* integer, estimated_max_days* integer, created_at* date-time, subtotal* decimal, discount_total* decimal, coupon_discount_total* decimal, tax_total* decimal, shipping_charge* decimal, shipping_discount* decimal, shipping_tax* decimal, cod_fee* decimal, cod_tax* decimal, customer_display_name* string, order_date* date-time, item_count* integer, total_quantity* integer, payment_method* OrderPaymentMethodEnum, payment_status* OrderFinancialStatusEnum, allowed_actions* AllowedActionsEnum[], carrier_name* string, cancellation_reason* string, confirmed_at* date-time, shipped_at* date-time, delivered_at* date-time, cancelled_at* date-time, mrp_total* decimal, shipping_address* VendorFulfillmentAddress, fulfillment* MarketplaceFulfillmentSummary, items* SellerOrderItem[] }`

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/orders/${encodeURIComponent(ids.suborder_id)}/cancel/`, data: input })
```

[Module collection](seller_order_management.postman_collection.json)

### vendor_orders_history

**GET** `/api/v1/vendor/orders/{suborder_id}/history/` / orders / IMPLEMENTED_FEATURE_GATED

List append-only status history for a vendor-owned suborder
Bearer JWT, active OWNER membership. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS}_ENABLED. Writes require ACTIVE vendor and only allow eligible unpaid PENDING cancellation.

Access OWNER / Bearer JWT / Gates O

Path `suborder_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `MarketplaceStatusHistory[]` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, previous_status* string, new_status* string, reason* string, created_at* date-time }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "previous_status": "Example",
    "new_status": "Example",
    "reason": "Example",
    "created_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/orders/${encodeURIComponent(ids.suborder_id)}/history/` })
```

[Module collection](seller_order_management.postman_collection.json)

### vendor_orders_items_list

**GET** `/api/v1/vendor/orders/{suborder_id}/items/` / orders / IMPLEMENTED_FEATURE_GATED

List vendor-owned items inside a suborder
Bearer JWT, active OWNER membership. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS}_ENABLED. Writes require ACTIVE vendor and only allow eligible unpaid PENDING cancellation.

Access OWNER / Bearer JWT / Gates O

Path `suborder_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `SellerOrderItem[]` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, offer_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, product_name* string, product_sku* string, variant_sku* string, variant_attributes* unspecified, quantity* integer, unit_mrp* decimal, unit_selling_price* decimal, unit_base_price* decimal, unit_tax_amount* decimal, tax_percentage* decimal, tax_rate_code* string, hsn_sac_code* string, is_tax_inclusive* boolean, line_subtotal* decimal, line_discount* decimal, line_tax* decimal, line_total* decimal, product_image* string }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "offer_id": "11111111-1111-4111-8111-111111111111",
    "product_id": "11111111-1111-4111-8111-111111111111",
    "variant_id": "11111111-1111-4111-8111-111111111111",
    "seller_sku": "Example",
    "product_name": "Example",
    "product_sku": "Example",
    "variant_sku": "Example",
    "variant_attributes": "Example",
    "quantity": 1,
    "unit_mrp": "1.00",
    "unit_selling_price": "1.00",
    "unit_base_price": "1.00",
    "unit_tax_amount": "1.00",
    "tax_percentage": "1.00",
    "tax_rate_code": "Example",
    "hsn_sac_code": "Example",
    "is_tax_inclusive": false,
    "line_subtotal": "1.00",
    "line_discount": "1.00",
    "line_tax": "1.00",
    "line_total": "1.00",
    "product_image": "Example"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/orders/${encodeURIComponent(ids.suborder_id)}/items/` })
```

[Module collection](seller_order_management.postman_collection.json)

### vendor_orders_transition

**POST** `/api/v1/vendor/orders/{suborder_id}/transition/` / orders / IMPLEMENTED_FEATURE_GATED

Cancel a pending suborder (direct fulfillment transitions denied)
Bearer JWT, active OWNER membership. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS}_ENABLED. Writes require ACTIVE vendor and only allow eligible unpaid PENDING cancellation.

Access OWNER / Bearer JWT / Gates O

Path `suborder_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `MarketplaceSubOrderTransitionInput`

Inputs `object { target_status* OrderStatusEnum, reason string }`

```json
{
  "target_status": "CANCELLED",
  "reason": "Out of stock"
}
```


- `200` `VendorSubOrderDetail` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, suborder_number* string, order_number* string, warehouse_id* uuid, status* OrderStatusEnum, currency* string, grand_total* decimal, shipping_method_code* string, shipping_method_name* string, estimated_min_days* integer, estimated_max_days* integer, created_at* date-time, subtotal* decimal, discount_total* decimal, coupon_discount_total* decimal, tax_total* decimal, shipping_charge* decimal, shipping_discount* decimal, shipping_tax* decimal, cod_fee* decimal, cod_tax* decimal, customer_display_name* string, order_date* date-time, item_count* integer, total_quantity* integer, payment_method* OrderPaymentMethodEnum, payment_status* OrderFinancialStatusEnum, allowed_actions* AllowedActionsEnum[], carrier_name* string, cancellation_reason* string, confirmed_at* date-time, shipped_at* date-time, delivered_at* date-time, cancelled_at* date-time, mrp_total* decimal, shipping_address* VendorFulfillmentAddress, fulfillment* MarketplaceFulfillmentSummary, items* SellerOrderItem[] }`

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/orders/${encodeURIComponent(ids.suborder_id)}/transition/`, data: input })
```

[Module collection](seller_order_management.postman_collection.json)

## products

`app/seller/products/page.js`

### v1_vendor_offers_list

**GET** `/api/v1/vendor/offers/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List authenticated vendor's offers (paginated)


Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `VendorOfferSummary[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, available_actions* string[], latest_submission* SellerReviewSummary, review_history* SellerReviewSummary[] }`

Synthetic shape

```json
[
  {
    "offer_id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111",
    "product_id": "11111111-1111-4111-8111-111111111111",
    "variant_id": "11111111-1111-4111-8111-111111111111",
    "seller_sku": "Example",
    "status": "Example",
    "seller_disabled": false,
    "admin_suspended": false,
    "available_actions": [
      "Example"
    ],
    "latest_submission": {
      "revision": 1,
      "status": "Example",
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    },
    "review_history": [
      {
        "revision": 1,
        "status": "Example",
        "submitted_at": "2027-01-01T00:00:00Z",
        "reviewed_at": "2027-01-01T00:00:00Z",
        "rejection_reason": "Example"
      }
    ]
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/offers/` })
```

[Module collection](seller_offers.postman_collection.json)

## products/[id]

`app/seller/products/[id]/page.js`

### v1_vendor_offers_retrieve

**GET** `/api/v1/vendor/offers/{offer_id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve one vendor offer


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, available_actions* string[], latest_submission* SellerReviewSummary, review_history* SellerReviewSummary[] }`

Synthetic shape

```json
{
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "seller_sku": "Example",
  "status": "Example",
  "seller_disabled": false,
  "admin_suspended": false,
  "available_actions": [
    "Example"
  ],
  "latest_submission": {
    "revision": 1,
    "status": "Example",
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "review_history": [
    {
      "revision": 1,
      "status": "Example",
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/` })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_partial_update

**PATCH** `/api/v1/vendor/offers/{offer_id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update editable offer attributes (identity fields are immutable)
Offer identity is permanent; returns 409 UNSUPPORTED_OFFER_CHANGE.

Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedVendorOfferUpdate`

Inputs `object { seller_sku string }`

```json
{
  "seller_sku": "SKU-EXAMPLE-002"
}
```


- `200` `VendorOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, available_actions* string[], latest_submission* SellerReviewSummary, review_history* SellerReviewSummary[] }`

Synthetic shape

```json
{
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "seller_sku": "Example",
  "status": "Example",
  "seller_disabled": false,
  "admin_suspended": false,
  "available_actions": [
    "Example"
  ],
  "latest_submission": {
    "revision": 1,
    "status": "Example",
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "review_history": [
    {
      "revision": 1,
      "status": "Example",
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/`, data: input })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_deactivate_create

**POST** `/api/v1/vendor/offers/{offer_id}/deactivate/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Deactivate an APPROVED offer (seller-controlled)


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, available_actions* string[], latest_submission* SellerReviewSummary, review_history* SellerReviewSummary[] }`

Synthetic shape

```json
{
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "seller_sku": "Example",
  "status": "Example",
  "seller_disabled": false,
  "admin_suspended": false,
  "available_actions": [
    "Example"
  ],
  "latest_submission": {
    "revision": 1,
    "status": "Example",
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "review_history": [
    {
      "revision": 1,
      "status": "Example",
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/deactivate/` })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_history_list

**GET** `/api/v1/vendor/offers/{offer_id}/history/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve seller-safe review history for an offer


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `SellerReviewSummary[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { revision* integer, status* string, submitted_at* date-time, reviewed_at* date-time, rejection_reason* string }`

Synthetic shape

```json
[
  {
    "revision": 1,
    "status": "Example",
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/history/` })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_price_history_list

**GET** `/api/v1/vendor/offers/{offer_id}/price-history/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve append-only price history for an offer


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

Query `currency {"type": "string"}`

No declared request body.

- `200` `OfferPriceHistoryResponse[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, offer_id* uuid, offer_price_id* uuid, sequence* integer, action* string, actor_id* integer, currency* string, mrp* decimal, selling_price* decimal, tax_rate_id* uuid, is_tax_inclusive* boolean, effective_from* date-time, effective_until* date-time, is_active* boolean, bulk_tiers_snapshot* object[], created_at* date-time }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "offer_id": "11111111-1111-4111-8111-111111111111",
    "offer_price_id": "11111111-1111-4111-8111-111111111111",
    "sequence": 1,
    "action": "Example",
    "actor_id": 1,
    "currency": "Example",
    "mrp": "1.00",
    "selling_price": "1.00",
    "tax_rate_id": "11111111-1111-4111-8111-111111111111",
    "is_tax_inclusive": false,
    "effective_from": "2027-01-01T00:00:00Z",
    "effective_until": "2027-01-01T00:00:00Z",
    "is_active": false,
    "bulk_tiers_snapshot": [
      {}
    ],
    "created_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/price-history/`, params })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_prices_list

**GET** `/api/v1/vendor/offers/{offer_id}/prices/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List prices for an authorized vendor offer


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

Query `currency {"type": "string"}, include_inactive {"type": "boolean"}`

No declared request body.

- `200` `OfferPriceResponse[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, offer_id* uuid, vendor_id* uuid, currency* string, mrp* decimal, selling_price* decimal, tax_rate_id* uuid, tax_rate_code* string, is_tax_inclusive* boolean, effective_from* date-time, effective_until* date-time, is_active* boolean, bulk_tiers* BulkPriceTierResponse[] }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "offer_id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111",
    "currency": "Example",
    "mrp": "1.00",
    "selling_price": "1.00",
    "tax_rate_id": "11111111-1111-4111-8111-111111111111",
    "tax_rate_code": "Example",
    "is_tax_inclusive": false,
    "effective_from": "2027-01-01T00:00:00Z",
    "effective_until": "2027-01-01T00:00:00Z",
    "is_active": false,
    "bulk_tiers": [
      {
        "id": "11111111-1111-4111-8111-111111111111",
        "min_quantity": 1,
        "max_quantity": 1,
        "unit_selling_price": "1.00",
        "is_active": false
      }
    ]
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/prices/`, params })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_prices_create

**POST** `/api/v1/vendor/offers/{offer_id}/prices/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Create an offer price (Decimal monetary strings, explicit ISO 4217 currency)


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `OfferPriceCreate`

Inputs `object { currency* string, mrp* decimal, selling_price* decimal, tax_rate_id uuid, is_tax_inclusive boolean, effective_from date-time, effective_until date-time, is_active boolean }`

```json
{
  "currency": "INR",
  "mrp": "1000.00",
  "selling_price": "799.00",
  "tax_rate_id": "{{tax_rate_id}}",
  "is_tax_inclusive": true,
  "effective_from": "2026-12-28T00:00:00Z",
  "is_active": false
}
```


- `201` `OfferPriceResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, offer_id* uuid, vendor_id* uuid, currency* string, mrp* decimal, selling_price* decimal, tax_rate_id* uuid, tax_rate_code* string, is_tax_inclusive* boolean, effective_from* date-time, effective_until* date-time, is_active* boolean, bulk_tiers* BulkPriceTierResponse[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "tax_rate_id": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "is_tax_inclusive": false,
  "effective_from": "2027-01-01T00:00:00Z",
  "effective_until": "2027-01-01T00:00:00Z",
  "is_active": false,
  "bulk_tiers": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "min_quantity": 1,
      "max_quantity": 1,
      "unit_selling_price": "1.00",
      "is_active": false
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/prices/`, data: input })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_prices_retrieve

**GET** `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve a single offer price


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}, price_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OfferPriceResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, offer_id* uuid, vendor_id* uuid, currency* string, mrp* decimal, selling_price* decimal, tax_rate_id* uuid, tax_rate_code* string, is_tax_inclusive* boolean, effective_from* date-time, effective_until* date-time, is_active* boolean, bulk_tiers* BulkPriceTierResponse[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "tax_rate_id": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "is_tax_inclusive": false,
  "effective_from": "2027-01-01T00:00:00Z",
  "effective_until": "2027-01-01T00:00:00Z",
  "is_active": false,
  "bulk_tiers": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "min_quantity": 1,
      "max_quantity": 1,
      "unit_selling_price": "1.00",
      "is_active": false
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/prices/${encodeURIComponent(ids.price_id)}/` })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_prices_partial_update

**PATCH** `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update mutable fields on an offer price


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}, price_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedOfferPriceUpdate`

Inputs `object { mrp decimal, selling_price decimal, tax_rate_id uuid, is_tax_inclusive boolean, effective_from date-time, effective_until date-time }`

```json
{
  "selling_price": "749.00"
}
```


- `200` `OfferPriceResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, offer_id* uuid, vendor_id* uuid, currency* string, mrp* decimal, selling_price* decimal, tax_rate_id* uuid, tax_rate_code* string, is_tax_inclusive* boolean, effective_from* date-time, effective_until* date-time, is_active* boolean, bulk_tiers* BulkPriceTierResponse[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "tax_rate_id": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "is_tax_inclusive": false,
  "effective_from": "2027-01-01T00:00:00Z",
  "effective_until": "2027-01-01T00:00:00Z",
  "is_active": false,
  "bulk_tiers": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "min_quantity": 1,
      "max_quantity": 1,
      "unit_selling_price": "1.00",
      "is_active": false
    }
  ]
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/prices/${encodeURIComponent(ids.price_id)}/`, data: input })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_prices_activate_create

**POST** `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/activate/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Activate an offer price


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}, price_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OfferPriceResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, offer_id* uuid, vendor_id* uuid, currency* string, mrp* decimal, selling_price* decimal, tax_rate_id* uuid, tax_rate_code* string, is_tax_inclusive* boolean, effective_from* date-time, effective_until* date-time, is_active* boolean, bulk_tiers* BulkPriceTierResponse[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "tax_rate_id": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "is_tax_inclusive": false,
  "effective_from": "2027-01-01T00:00:00Z",
  "effective_until": "2027-01-01T00:00:00Z",
  "is_active": false,
  "bulk_tiers": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "min_quantity": 1,
      "max_quantity": 1,
      "unit_selling_price": "1.00",
      "is_active": false
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/prices/${encodeURIComponent(ids.price_id)}/activate/` })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_prices_bulk_tiers_list

**GET** `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/bulk-tiers/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve bulk pricing tiers for an offer price


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}, price_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `BulkPriceTierResponse[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, min_quantity* integer, max_quantity* integer, unit_selling_price* decimal, is_active* boolean }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "min_quantity": 1,
    "max_quantity": 1,
    "unit_selling_price": "1.00",
    "is_active": false
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/prices/${encodeURIComponent(ids.price_id)}/bulk-tiers/` })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_prices_bulk_tiers_update

**PUT** `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/bulk-tiers/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Atomically replace active bulk pricing tiers


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}, price_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `BulkPriceTierReplace`

Inputs `object { tiers* BulkPriceTierInput[] }`

```json
{
  "tiers": [
    {
      "min_quantity": 1,
      "unit_selling_price": "{{unit_selling_price}}"
    }
  ]
}
```


- `200` `OfferPriceResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, offer_id* uuid, vendor_id* uuid, currency* string, mrp* decimal, selling_price* decimal, tax_rate_id* uuid, tax_rate_code* string, is_tax_inclusive* boolean, effective_from* date-time, effective_until* date-time, is_active* boolean, bulk_tiers* BulkPriceTierResponse[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "tax_rate_id": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "is_tax_inclusive": false,
  "effective_from": "2027-01-01T00:00:00Z",
  "effective_until": "2027-01-01T00:00:00Z",
  "is_active": false,
  "bulk_tiers": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "min_quantity": 1,
      "max_quantity": 1,
      "unit_selling_price": "1.00",
      "is_active": false
    }
  ]
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/prices/${encodeURIComponent(ids.price_id)}/bulk-tiers/`, data: input })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_prices_deactivate_create

**POST** `/api/v1/vendor/offers/{offer_id}/prices/{price_id}/deactivate/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Deactivate an offer price


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}, price_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OfferPriceResponse` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, offer_id* uuid, vendor_id* uuid, currency* string, mrp* decimal, selling_price* decimal, tax_rate_id* uuid, tax_rate_code* string, is_tax_inclusive* boolean, effective_from* date-time, effective_until* date-time, is_active* boolean, bulk_tiers* BulkPriceTierResponse[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "tax_rate_id": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "is_tax_inclusive": false,
  "effective_from": "2027-01-01T00:00:00Z",
  "effective_until": "2027-01-01T00:00:00Z",
  "is_active": false,
  "bulk_tiers": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "min_quantity": 1,
      "max_quantity": 1,
      "unit_selling_price": "1.00",
      "is_active": false
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/prices/${encodeURIComponent(ids.price_id)}/deactivate/` })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_reactivate_create

**POST** `/api/v1/vendor/offers/{offer_id}/reactivate/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Reactivate a seller-deactivated APPROVED offer


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, available_actions* string[], latest_submission* SellerReviewSummary, review_history* SellerReviewSummary[] }`

Synthetic shape

```json
{
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "seller_sku": "Example",
  "status": "Example",
  "seller_disabled": false,
  "admin_suspended": false,
  "available_actions": [
    "Example"
  ],
  "latest_submission": {
    "revision": 1,
    "status": "Example",
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "review_history": [
    {
      "revision": 1,
      "status": "Example",
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/reactivate/` })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_resubmit_create

**POST** `/api/v1/vendor/offers/{offer_id}/resubmit/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Resubmit a REJECTED or WITHDRAWN offer


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, available_actions* string[], latest_submission* SellerReviewSummary, review_history* SellerReviewSummary[] }`

Synthetic shape

```json
{
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "seller_sku": "Example",
  "status": "Example",
  "seller_disabled": false,
  "admin_suspended": false,
  "available_actions": [
    "Example"
  ],
  "latest_submission": {
    "revision": 1,
    "status": "Example",
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "review_history": [
    {
      "revision": 1,
      "status": "Example",
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/resubmit/` })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_submit_create

**POST** `/api/v1/vendor/offers/{offer_id}/submit/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Submit a DRAFT offer for review


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, available_actions* string[], latest_submission* SellerReviewSummary, review_history* SellerReviewSummary[] }`

Synthetic shape

```json
{
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "seller_sku": "Example",
  "status": "Example",
  "seller_disabled": false,
  "admin_suspended": false,
  "available_actions": [
    "Example"
  ],
  "latest_submission": {
    "revision": 1,
    "status": "Example",
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "review_history": [
    {
      "revision": 1,
      "status": "Example",
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/submit/` })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_withdraw_create

**POST** `/api/v1/vendor/offers/{offer_id}/withdraw/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Withdraw a PENDING_REVIEW submission


Access OWNER / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, available_actions* string[], latest_submission* SellerReviewSummary, review_history* SellerReviewSummary[] }`

Synthetic shape

```json
{
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "seller_sku": "Example",
  "status": "Example",
  "seller_disabled": false,
  "admin_suspended": false,
  "available_actions": [
    "Example"
  ],
  "latest_submission": {
    "revision": 1,
    "status": "Example",
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "review_history": [
    {
      "revision": 1,
      "status": "Example",
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/offers/${encodeURIComponent(ids.offer_id)}/withdraw/` })
```

[Module collection](seller_offers.postman_collection.json)

## products/add

`app/seller/products/add/page.js`

### v1_vendor_offers_create

**POST** `/api/v1/vendor/offers/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Create a private vendor offer draft


Access OWNER / Bearer JWT / Gates -

Send `application/json` / `VendorOfferCreate`

Inputs `object { product_id* uuid, variant_id uuid, seller_sku* string }`

```json
{
  "product_id": "{{product_id}}",
  "variant_id": "{{variant_id}}",
  "seller_sku": "SKU-EXAMPLE-001"
}
```


- `201` `VendorOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, available_actions* string[], latest_submission* SellerReviewSummary, review_history* SellerReviewSummary[] }`

Synthetic shape

```json
{
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "seller_sku": "Example",
  "status": "Example",
  "seller_disabled": false,
  "admin_suspended": false,
  "available_actions": [
    "Example"
  ],
  "latest_submission": {
    "revision": 1,
    "status": "Example",
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "review_history": [
    {
      "revision": 1,
      "status": "Example",
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/offers/`, data: input })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_masters_list

**GET** `/api/v1/vendor/offers/masters/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Search available master products


Access OWNER / Bearer JWT / Gates -

Query `search {"type": "string"}`

No declared request body.

- `200` `MasterProductSummary[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, name* string, slug* string, sku* string, category_id* uuid, brand_id* uuid }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "name": "Example",
    "slug": "Example",
    "sku": "Example",
    "category_id": "11111111-1111-4111-8111-111111111111",
    "brand_id": "11111111-1111-4111-8111-111111111111"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/offers/masters/`, params })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_masters_retrieve

**GET** `/api/v1/vendor/offers/masters/{product_id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve master product details


Access OWNER / Bearer JWT / Gates -

Path `product_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `MasterProductDetail` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, name* string, slug* string, sku* string, category_id* uuid, brand_id* uuid, description* string, attributes* unspecified }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "sku": "Example",
  "category_id": "11111111-1111-4111-8111-111111111111",
  "brand_id": "11111111-1111-4111-8111-111111111111",
  "description": "Example",
  "attributes": "Example"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/offers/masters/${encodeURIComponent(ids.product_id)}/` })
```

[Module collection](seller_offers.postman_collection.json)

### v1_vendor_offers_masters_variants_list

**GET** `/api/v1/vendor/offers/masters/{product_id}/variants/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List active variants for a master product


Access OWNER / Bearer JWT / Gates -

Path `product_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `MasterVariantSummary[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, product_id* uuid, sku* string, attributes* unspecified }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "product_id": "11111111-1111-4111-8111-111111111111",
    "sku": "Example",
    "attributes": "Example"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/offers/masters/${encodeURIComponent(ids.product_id)}/variants/` })
```

[Module collection](seller_offers.postman_collection.json)

## returns

`app/seller/returns/page.js`

### vendor_returns_list

**GET** `/api/v1/vendor/returns/` / orders / IMPLEMENTED_FEATURE_GATED

vendor returns list
Active seller OWNER with orders.return.view. Requires MARKETPLACE_RETURNS_ENABLED.

Access OWNER / Bearer JWT / Gates R

Query `date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, reason_id {"type": "string", "format": "uuid"}, status {"enum": ["REQUESTED", "UNDER_REVIEW", "APPROVED", "REJECTED", "RECEIVED", "UNDER_INSPECTION", "ACCEPTED", "PARTIALLY_ACCEPTED", "INSPECTION_REJECTED", "CANCELLED", "COMPLETED"], "type": "string", "minLength": 1}, suborder_id {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `SellerReturnPage` 

Bind `object { page* integer, page_size* integer, count* integer, results* SellerReturn[] }`

Synthetic shape

```json
{
  "page": 1,
  "page_size": 1,
  "count": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "reference": "Example",
      "suborder_number": "Example",
      "reason_code": "Example",
      "requested_at": "2027-01-01T00:00:00Z",
      "status": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/returns/`, params })
```

[Module collection](seller_returns.postman_collection.json)

### vendor_returns_detail

**GET** `/api/v1/vendor/returns/{return_id}/` / orders / IMPLEMENTED_FEATURE_GATED

vendor returns detail
Active seller OWNER with orders.return.view. Requires MARKETPLACE_RETURNS_ENABLED.

Access OWNER / Bearer JWT / Gates R

Path `return_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `SellerReturn` 

Bind `object { id* uuid, reference* string, suborder_number* string, reason_code* string, requested_at* date-time, status* string }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "reference": "Example",
  "suborder_number": "Example",
  "reason_code": "Example",
  "requested_at": "2027-01-01T00:00:00Z",
  "status": "Example"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/returns/${encodeURIComponent(ids.return_id)}/` })
```

[Module collection](seller_returns.postman_collection.json)

### vendor_returns_history

**GET** `/api/v1/vendor/returns/{return_id}/history/` / orders / IMPLEMENTED_FEATURE_GATED

vendor returns history
Active seller OWNER with orders.return.view. Requires MARKETPLACE_RETURNS_ENABLED.

Access OWNER / Bearer JWT / Gates R

Path `return_id* {"type": "string", "format": "uuid"}`

Query `page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `ReturnEventPage` 

Bind `object { page* integer, page_size* integer, count* integer, results* ReturnEvent[] }`

Synthetic shape

```json
{
  "page": 1,
  "page_size": 1,
  "count": 1,
  "results": [
    {
      "previous_status": "Example",
      "new_status": "Example",
      "created_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/returns/${encodeURIComponent(ids.return_id)}/history/`, params })
```

[Module collection](seller_returns.postman_collection.json)

### vendor_returns_items

**GET** `/api/v1/vendor/returns/{return_id}/items/` / orders / IMPLEMENTED_FEATURE_GATED

vendor returns items
Active seller OWNER with orders.return.view. Requires MARKETPLACE_RETURNS_ENABLED.

Access OWNER / Bearer JWT / Gates R

Path `return_id* {"type": "string", "format": "uuid"}`

Query `page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `SellerReturnLinePage` 

Bind `object { page* integer, page_size* integer, count* integer, results* SellerReturnLine[] }`

Synthetic shape

```json
{
  "page": 1,
  "page_size": 1,
  "count": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "seller_sku": "Example",
      "product_name": "Example",
      "requested_quantity": 1,
      "approved_quantity": 1,
      "reason_code": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/returns/${encodeURIComponent(ids.return_id)}/items/`, params })
```

[Module collection](seller_returns.postman_collection.json)

### vendor_returns_tracking

**GET** `/api/v1/vendor/returns/{return_id}/tracking/` / orders / IMPLEMENTED_FEATURE_GATED

vendor returns tracking
Active seller OWNER with orders.return.view. Requires MARKETPLACE_RETURNS_ENABLED.

Access OWNER / Bearer JWT / Gates R

Path `return_id* {"type": "string", "format": "uuid"}`

Query `page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `ReturnTrackingPage` 

Bind `object { page* integer, page_size* integer, count* integer, results* ReturnTracking[] }`

Synthetic shape

```json
{
  "page": 1,
  "page_size": 1,
  "count": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "status": "Example",
      "carrier_code": "Example",
      "tracking_number": "Example",
      "scheduled_at": "2027-01-01T00:00:00Z",
      "picked_up_at": "2027-01-01T00:00:00Z",
      "received_at": "2027-01-01T00:00:00Z",
      "failed_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/returns/${encodeURIComponent(ids.return_id)}/tracking/`, params })
```

[Module collection](seller_returns.postman_collection.json)

## reviews

`app/seller/reviews/page.js`

### marketplace_reviews_mine

**GET** `/api/v1/catalog/marketplace/my-reviews/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews mine
Requires MARKETPLACE_REVIEWS_ENABLED. Active customer JWT. One pending review per eligible purchase line. Submission requires a configured window and verified carrier delivery. Editing and deletion are disabled.

Access Active account / Bearer JWT / Gates V

Query `page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}`

No declared request body.

- `200` `CustomerReviewPage` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* CustomerReview[] }`

Synthetic shape

```json
{
  "count": 1,
  "page": 1,
  "page_size": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "rating": 1,
      "title": "Example",
      "content": "Example",
      "verified_purchase": false,
      "created_at": "2027-01-01T00:00:00Z",
      "published_at": "2027-01-01T00:00:00Z",
      "variant_id": "11111111-1111-4111-8111-111111111111",
      "product_id": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "product_image": "Example",
      "offer_id": "11111111-1111-4111-8111-111111111111",
      "variant_attributes": "Example",
      "seller_sku": "Example",
      "order_item_id": "11111111-1111-4111-8111-111111111111",
      "status": "PENDING"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/catalog/marketplace/my-reviews/`, params })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_mine_detail

**GET** `/api/v1/catalog/marketplace/my-reviews/{review_id}/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews mine detail
Requires MARKETPLACE_REVIEWS_ENABLED. Active customer JWT. One pending review per eligible purchase line. Submission requires a configured window and verified carrier delivery. Editing and deletion are disabled.

Access Active account / Bearer JWT / Gates V

Path `review_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `CustomerReview` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, rating* integer, title* string, content* string, verified_purchase* boolean, created_at* date-time, published_at* date-time, variant_id* uuid, product_id* uuid, product_name* string, product_image* string, offer_id* uuid, variant_attributes* unspecified, seller_sku* string, order_item_id* uuid, status* ProductReviewStatusEnum }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "rating": 1,
  "title": "Example",
  "content": "Example",
  "verified_purchase": false,
  "created_at": "2027-01-01T00:00:00Z",
  "published_at": "2027-01-01T00:00:00Z",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "product_name": "Example",
  "product_image": "Example",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "variant_attributes": "Example",
  "seller_sku": "Example",
  "order_item_id": "11111111-1111-4111-8111-111111111111",
  "status": "PENDING"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/catalog/marketplace/my-reviews/${encodeURIComponent(ids.review_id)}/` })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_my_review_images_list

**GET** `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/` / orders / IMPLEMENTED_NOT_DEPLOYED

marketplace reviews my review images list
Requires MARKETPLACE_REVIEWS_ENABLED. Active customer JWT. One pending review per eligible purchase line. Submission requires a configured window and verified carrier delivery. Editing and deletion are disabled.

Access Active account / Bearer JWT / Gates V

Path `review_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `ReviewImage[]` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, url* string, content_type* string, width* integer, height* integer, byte_size* integer, created_at* date-time }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "url": "Example",
    "content_type": "Example",
    "width": 1,
    "height": 1,
    "byte_size": 1,
    "created_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/catalog/marketplace/my-reviews/${encodeURIComponent(ids.review_id)}/images/` })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_my_review_images_upload

**POST** `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/` / orders / IMPLEMENTED_NOT_DEPLOYED

Attach a sanitized image to the author's own review
Customer author-only review image list & multipart upload (SPA-12G).

Access Active account / Bearer JWT / Gates V

Path `review_id* {"type": "string", "format": "uuid"}`

Send `multipart/form-data` / `ReviewImageUpload`

Inputs `object { file* uri }`
FormData `file file`

- `201` `ReviewImage` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, url* string, content_type* string, width* integer, height* integer, byte_size* integer, created_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "url": "Example",
  "content_type": "Example",
  "width": 1,
  "height": 1,
  "byte_size": 1,
  "created_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/marketplace/my-reviews/${encodeURIComponent(ids.review_id)}/images/`, data: input })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_my_review_image_delete

**DELETE** `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/{image_id}/` / orders / IMPLEMENTED_NOT_DEPLOYED

Detach an image from the author's own review (retained for audit)
Customer author-only soft-detach of a review image (retained per M07).

Access Active account / Bearer JWT / Gates V

Path `image_id* {"type": "string", "format": "uuid"}, review_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `object { id uuid, removed boolean }` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id uuid, removed boolean }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "removed": false
}
```


```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/catalog/marketplace/my-reviews/${encodeURIComponent(ids.review_id)}/images/${encodeURIComponent(ids.image_id)}/` })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_my_review_image_content

**GET** `/api/v1/catalog/marketplace/my-reviews/{review_id}/images/{image_id}/content/` / orders / IMPLEMENTED_NOT_DEPLOYED

Stream author's own sanitized review image
Customer author-only streaming retrieval of a sanitized review image.

Access Active account / Bearer JWT / Gates V

Path `image_id* {"type": "string", "format": "uuid"}, review_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `binary` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Download application/json

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/catalog/marketplace/my-reviews/${encodeURIComponent(ids.review_id)}/images/${encodeURIComponent(ids.image_id)}/content/`, responseType: "blob" })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_product_list

**GET** `/api/v1/catalog/marketplace/products/{product_id}/reviews/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews product list
Requires MARKETPLACE_REVIEWS_ENABLED. Requires MARKETPLACE_PUBLIC_CATALOG_ENABLED. Only published reviews of currently eligible offers. Optional variant restriction. No seller reply publication.

Access Public / No token required / Gates V + C

Path `product_id* {"type": "string", "format": "uuid"}`

Query `currency* {"type": "string", "maxLength": 3, "minLength": 3}, offer_id {"type": "string", "format": "uuid"}, ordering {"enum": ["-created_at", "-rating", "rating"], "type": "string", "default": "-created_at", "minLength": 1}, page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, rating {"type": "integer", "maximum": 5, "minimum": 1}, variant_id {"type": "string", "format": "uuid"}, verified_purchase {"type": "boolean"}`

No declared request body.

- `200` `PublishedReviewPage` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* PublishedReview[] }`

Synthetic shape

```json
{
  "count": 1,
  "page": 1,
  "page_size": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "rating": 1,
      "title": "Example",
      "content": "Example",
      "verified_purchase": false,
      "created_at": "2027-01-01T00:00:00Z",
      "published_at": "2027-01-01T00:00:00Z",
      "variant_id": "11111111-1111-4111-8111-111111111111"
    }
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/marketplace/products/${encodeURIComponent(ids.product_id)}/reviews/`, params })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_public_image_content

**GET** `/api/v1/catalog/marketplace/products/{product_id}/reviews/{review_id}/images/{image_id}/content/` / orders / IMPLEMENTED_NOT_DEPLOYED

Stream sanitized image for a PUBLISHED product review
Public streaming retrieval strictly gated on review moderation status == PUBLISHED.

Access Public / No token required / Gates V + C

Path `image_id* {"type": "string", "format": "uuid"}, product_id* {"type": "string", "format": "uuid"}, review_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `binary` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Download application/json

```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/marketplace/products/${encodeURIComponent(ids.product_id)}/reviews/${encodeURIComponent(ids.review_id)}/images/${encodeURIComponent(ids.image_id)}/content/`, responseType: "blob" })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_submit

**POST** `/api/v1/catalog/marketplace/reviews/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews submit
Requires MARKETPLACE_REVIEWS_ENABLED. Active customer JWT. One pending review per eligible purchase line. Submission requires a configured window and verified carrier delivery. Editing and deletion are disabled.

Access Active account / Bearer JWT / Gates V

Send `application/json` / `ReviewSubmission`

Inputs `object { order_item_id* uuid, rating* integer, title string, content* string }`

```json
{
  "order_item_id": "{{order_item_id}}",
  "rating": 4,
  "title": "Good fit",
  "content": "Matches description."
}
```


- `201` `CustomerReview` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, rating* integer, title* string, content* string, verified_purchase* boolean, created_at* date-time, published_at* date-time, variant_id* uuid, product_id* uuid, product_name* string, product_image* string, offer_id* uuid, variant_attributes* unspecified, seller_sku* string, order_item_id* uuid, status* ProductReviewStatusEnum }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "rating": 1,
  "title": "Example",
  "content": "Example",
  "verified_purchase": false,
  "created_at": "2027-01-01T00:00:00Z",
  "published_at": "2027-01-01T00:00:00Z",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "product_name": "Example",
  "product_image": "Example",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "variant_attributes": "Example",
  "seller_sku": "Example",
  "order_item_id": "11111111-1111-4111-8111-111111111111",
  "status": "PENDING"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/marketplace/reviews/`, data: input })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_eligible_items

**GET** `/api/v1/orders/marketplace/reviewable-items/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews eligible items
Requires MARKETPLACE_REVIEWS_ENABLED. Active customer JWT. One pending review per eligible purchase line. Submission requires a configured window and verified carrier delivery. Editing and deletion are disabled.

Access Active account / Bearer JWT / Gates V

Query `page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}`

No declared request body.

- `200` `ReviewablePage` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* ReviewableItem[] }`

Synthetic shape

```json
{
  "count": 1,
  "page": 1,
  "page_size": 1,
  "results": [
    {
      "product_id": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "product_image": "Example",
      "offer_id": "11111111-1111-4111-8111-111111111111",
      "variant_id": "11111111-1111-4111-8111-111111111111",
      "variant_attributes": "Example",
      "seller_sku": "Example",
      "order_item_id": "11111111-1111-4111-8111-111111111111",
      "delivered_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/orders/marketplace/reviewable-items/`, params })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_seller_list

**GET** `/api/v1/vendor/reviews/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews seller list
Requires MARKETPLACE_REVIEWS_ENABLED. JWT, active vendor OWNER only. Published product reviews only. One plain-text reply per review.

Access OWNER / Bearer JWT / Gates V

Query `date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, has_reply {"type": "boolean"}, offer_id {"type": "string", "format": "uuid"}, ordering {"enum": ["created_at", "-created_at", "rating", "-rating"], "type": "string", "default": "-created_at", "minLength": 1}, page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, product_id {"type": "string", "format": "uuid"}, rating {"type": "integer", "maximum": 5, "minimum": 1}, search {"type": "string", "maxLength": 150, "minLength": 1}, variant_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `SellerReviewPage` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* SellerReview[] }`

Synthetic shape

```json
{
  "count": 1,
  "page": 1,
  "page_size": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "rating": 1,
      "title": "Example",
      "content": "Example",
      "verified_purchase": false,
      "created_at": "2027-01-01T00:00:00Z",
      "published_at": "2027-01-01T00:00:00Z",
      "variant_id": "11111111-1111-4111-8111-111111111111",
      "product_id": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "product_image": "Example",
      "offer_id": "11111111-1111-4111-8111-111111111111",
      "variant_attributes": "Example",
      "seller_sku": "Example",
      "customer_alias": "Example",
      "reply": "Example",
      "replied_at": "2027-01-01T00:00:00Z",
      "reply_edited_at": "2027-01-01T00:00:00Z",
      "allowed_actions": [
        "Example"
      ]
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/reviews/`, params })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_seller_detail

**GET** `/api/v1/vendor/reviews/{review_id}/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews seller detail
Requires MARKETPLACE_REVIEWS_ENABLED. JWT, active vendor OWNER only. Published product reviews only. One plain-text reply per review.

Access OWNER / Bearer JWT / Gates V

Path `review_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `SellerReview` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, rating* integer, title* string, content* string, verified_purchase* boolean, created_at* date-time, published_at* date-time, variant_id* uuid, product_id* uuid, product_name* string, product_image* string, offer_id* uuid, variant_attributes* unspecified, seller_sku* string, customer_alias* string, reply* string, replied_at* date-time, reply_edited_at* date-time, allowed_actions* string[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "rating": 1,
  "title": "Example",
  "content": "Example",
  "verified_purchase": false,
  "created_at": "2027-01-01T00:00:00Z",
  "published_at": "2027-01-01T00:00:00Z",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "product_name": "Example",
  "product_image": "Example",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "variant_attributes": "Example",
  "seller_sku": "Example",
  "customer_alias": "Example",
  "reply": "Example",
  "replied_at": "2027-01-01T00:00:00Z",
  "reply_edited_at": "2027-01-01T00:00:00Z",
  "allowed_actions": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/reviews/${encodeURIComponent(ids.review_id)}/` })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_reply_create

**POST** `/api/v1/vendor/reviews/{review_id}/reply/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews reply create
Requires MARKETPLACE_REVIEWS_ENABLED. JWT, active vendor OWNER only. Published product reviews only. One plain-text reply per review.

Access OWNER / Bearer JWT / Gates V

Path `review_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ReplyInput`

Inputs `object { reply* string }`

```json
{
  "reply": "Thank you for your feedback."
}
```


- `201` `SellerReview` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, rating* integer, title* string, content* string, verified_purchase* boolean, created_at* date-time, published_at* date-time, variant_id* uuid, product_id* uuid, product_name* string, product_image* string, offer_id* uuid, variant_attributes* unspecified, seller_sku* string, customer_alias* string, reply* string, replied_at* date-time, reply_edited_at* date-time, allowed_actions* string[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "rating": 1,
  "title": "Example",
  "content": "Example",
  "verified_purchase": false,
  "created_at": "2027-01-01T00:00:00Z",
  "published_at": "2027-01-01T00:00:00Z",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "product_name": "Example",
  "product_image": "Example",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "variant_attributes": "Example",
  "seller_sku": "Example",
  "customer_alias": "Example",
  "reply": "Example",
  "replied_at": "2027-01-01T00:00:00Z",
  "reply_edited_at": "2027-01-01T00:00:00Z",
  "allowed_actions": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/reviews/${encodeURIComponent(ids.review_id)}/reply/`, data: input })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_reply_edit

**PATCH** `/api/v1/vendor/reviews/{review_id}/reply/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews reply edit
Requires MARKETPLACE_REVIEWS_ENABLED. JWT, active vendor OWNER only. Published product reviews only. One plain-text reply per review.

Access OWNER / Bearer JWT / Gates V

Path `review_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `object { reply* string }`

Inputs `object { reply* string }`

```json
{
  "reply": "Thank you for shopping with us."
}
```


- `200` `SellerReview` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, rating* integer, title* string, content* string, verified_purchase* boolean, created_at* date-time, published_at* date-time, variant_id* uuid, product_id* uuid, product_name* string, product_image* string, offer_id* uuid, variant_attributes* unspecified, seller_sku* string, customer_alias* string, reply* string, replied_at* date-time, reply_edited_at* date-time, allowed_actions* string[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "rating": 1,
  "title": "Example",
  "content": "Example",
  "verified_purchase": false,
  "created_at": "2027-01-01T00:00:00Z",
  "published_at": "2027-01-01T00:00:00Z",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "product_name": "Example",
  "product_image": "Example",
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "variant_attributes": "Example",
  "seller_sku": "Example",
  "customer_alias": "Example",
  "reply": "Example",
  "replied_at": "2027-01-01T00:00:00Z",
  "reply_edited_at": "2027-01-01T00:00:00Z",
  "allowed_actions": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/vendor/reviews/${encodeURIComponent(ids.review_id)}/reply/`, data: input })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_reviews_seller_summary

**GET** `/api/v1/vendor/reviews/summary/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews seller summary
Requires MARKETPLACE_REVIEWS_ENABLED. JWT, active vendor OWNER only. Published product reviews only. One plain-text reply per review.

Access OWNER / Bearer JWT / Gates V

Query `date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, offer_id {"type": "string", "format": "uuid"}, product_id {"type": "string", "format": "uuid"}, variant_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorRatingSummary` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { total_reviews* integer, average_rating* decimal, distribution* RatingBand[], replied* integer, unanswered* integer, reply_rate* decimal }`

Synthetic shape

```json
{
  "total_reviews": 1,
  "average_rating": "1.00",
  "distribution": [
    {
      "rating": 1,
      "count": 1,
      "percentage": "1.00"
    }
  ],
  "replied": 1,
  "unanswered": 1,
  "reply_rate": "1.00"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/reviews/summary/`, params })
```

[Module collection](seller_reviews.postman_collection.json)

## settings

`app/seller/settings/page.js`

### v1_accounts_addresses_list

**GET** `/api/v1/accounts/addresses/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts addresses list
Lists all saved addresses for the authenticated user, or creates a new one.
Ownership is strictly enforced from request.user.

Access Active account / Bearer JWT / Gates -

No declared request body.

- `200` `Address[]` 

Bind `object { id* integer, address_type AddressTypeEnum, full_name* string, phone* string, address_line_1* string, address_line_2 string, landmark string, city* string, state* string, postal_code* string, country string, is_default boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
[
  {
    "id": 1,
    "address_type": "home",
    "full_name": "Example",
    "phone": "Example",
    "address_line_1": "Example",
    "address_line_2": "Example",
    "landmark": "Example",
    "city": "Example",
    "state": "Example",
    "postal_code": "Example",
    "country": "Example",
    "is_default": false,
    "created_at": "2027-01-01T00:00:00Z",
    "updated_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/accounts/addresses/` })
```


### v1_accounts_addresses_create

**POST** `/api/v1/accounts/addresses/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts addresses create
Lists all saved addresses for the authenticated user, or creates a new one.
Ownership is strictly enforced from request.user.

Access Active account / Bearer JWT / Gates -

Send `application/json` / `Address`

Inputs `object { id* integer, address_type AddressTypeEnum, full_name* string, phone* string, address_line_1* string, address_line_2 string, landmark string, city* string, state* string, postal_code* string, country string, is_default boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "full_name": "{{full_name}}",
  "phone": "{{phone}}",
  "address_line_1": "{{address_line_1}}",
  "city": "{{city}}",
  "state": "{{state}}",
  "postal_code": "{{postal_code}}"
}
```


- `201` `Address` 

Bind `object { id* integer, address_type AddressTypeEnum, full_name* string, phone* string, address_line_1* string, address_line_2 string, landmark string, city* string, state* string, postal_code* string, country string, is_default boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": 1,
  "address_type": "home",
  "full_name": "Example",
  "phone": "Example",
  "address_line_1": "Example",
  "address_line_2": "Example",
  "landmark": "Example",
  "city": "Example",
  "state": "Example",
  "postal_code": "Example",
  "country": "Example",
  "is_default": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/accounts/addresses/`, data: input })
```


### v1_accounts_addresses_retrieve

**GET** `/api/v1/accounts/addresses/{id}/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts addresses retrieve
Retrieves, updates, or deletes a specific address owned by the authenticated user.

Access Active account / Bearer JWT / Gates -

Path `id* {"type": "integer"}`

No declared request body.

- `200` `Address` 

Bind `object { id* integer, address_type AddressTypeEnum, full_name* string, phone* string, address_line_1* string, address_line_2 string, landmark string, city* string, state* string, postal_code* string, country string, is_default boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": 1,
  "address_type": "home",
  "full_name": "Example",
  "phone": "Example",
  "address_line_1": "Example",
  "address_line_2": "Example",
  "landmark": "Example",
  "city": "Example",
  "state": "Example",
  "postal_code": "Example",
  "country": "Example",
  "is_default": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/accounts/addresses/${encodeURIComponent(ids.id)}/` })
```


### v1_accounts_addresses_update

**PUT** `/api/v1/accounts/addresses/{id}/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts addresses update
Retrieves, updates, or deletes a specific address owned by the authenticated user.

Access Active account / Bearer JWT / Gates -

Path `id* {"type": "integer"}`

Send `application/json` / `Address`

Inputs `object { id* integer, address_type AddressTypeEnum, full_name* string, phone* string, address_line_1* string, address_line_2 string, landmark string, city* string, state* string, postal_code* string, country string, is_default boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "full_name": "{{full_name}}",
  "phone": "{{phone}}",
  "address_line_1": "{{address_line_1}}",
  "city": "{{city}}",
  "state": "{{state}}",
  "postal_code": "{{postal_code}}"
}
```


- `200` `Address` 

Bind `object { id* integer, address_type AddressTypeEnum, full_name* string, phone* string, address_line_1* string, address_line_2 string, landmark string, city* string, state* string, postal_code* string, country string, is_default boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": 1,
  "address_type": "home",
  "full_name": "Example",
  "phone": "Example",
  "address_line_1": "Example",
  "address_line_2": "Example",
  "landmark": "Example",
  "city": "Example",
  "state": "Example",
  "postal_code": "Example",
  "country": "Example",
  "is_default": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/accounts/addresses/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_accounts_addresses_partial_update

**PATCH** `/api/v1/accounts/addresses/{id}/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts addresses partial update
Retrieves, updates, or deletes a specific address owned by the authenticated user.

Access Active account / Bearer JWT / Gates -

Path `id* {"type": "integer"}`

Send `application/json` / `PatchedAddress`

Inputs `object { id integer, address_type AddressTypeEnum, full_name string, phone string, address_line_1 string, address_line_2 string, landmark string, city string, state string, postal_code string, country string, is_default boolean, created_at date-time, updated_at date-time }`

```json
{
  "address_type": "home"
}
```


- `200` `Address` 

Bind `object { id* integer, address_type AddressTypeEnum, full_name* string, phone* string, address_line_1* string, address_line_2 string, landmark string, city* string, state* string, postal_code* string, country string, is_default boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": 1,
  "address_type": "home",
  "full_name": "Example",
  "phone": "Example",
  "address_line_1": "Example",
  "address_line_2": "Example",
  "landmark": "Example",
  "city": "Example",
  "state": "Example",
  "postal_code": "Example",
  "country": "Example",
  "is_default": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/accounts/addresses/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_accounts_addresses_destroy

**DELETE** `/api/v1/accounts/addresses/{id}/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts addresses destroy
Retrieves, updates, or deletes a specific address owned by the authenticated user.

Access Active account / Bearer JWT / Gates -

Path `id* {"type": "integer"}`

No declared request body.

- `204` `no declared schema` No response body

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/accounts/addresses/${encodeURIComponent(ids.id)}/` })
```


### v1_accounts_change_password_create

**POST** `/api/v1/accounts/change-password/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts change password create
Allows an authenticated user to change their password.
Invalidates outstanding JWT sessions upon successful update.

Access Active account / Bearer JWT / Gates -

Send `application/json` / `ChangePassword`

Inputs `object { old_password* string, new_password* string, new_password_confirm* string }`

```json
{
  "old_password": "{{old_password}}",
  "new_password": "{{new_password}}",
  "new_password_confirm": "{{new_password}}"
}
```


- `200` `no declared schema` Password changed successfully.

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/accounts/change-password/`, data: input })
```


### v1_accounts_forgot_password_create

**POST** `/api/v1/accounts/forgot-password/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts forgot password create
Generates a secure password reset token and dispatches reset instructions.
Prevents email enumeration by returning a generic success message.

Access Public / No token required / Gates -

Send `application/json` / `ForgotPassword`

Inputs `object { email* email }`

```json
{
  "email": "{{email}}"
}
```


- `200` `no declared schema` If an active account exists with that email, a password reset link has been sent.

```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/accounts/forgot-password/`, data: input })
```


### v1_accounts_google_create

**POST** `/api/v1/accounts/google/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts google create
Authenticates or registers a customer using Google OAuth 2.0 ID Token.
Validates token signature and issuer against Google's tokeninfo endpoint,
links existing accounts safely by verified email, and returns MindManthan JWT tokens.

Access Public / No token required / Gates -

Send `application/json` / `GoogleAuth`

Inputs `object { id_token* string }`

```json
{
  "id_token": "{{id_token}}"
}
```


- `200` `no declared schema` Google authentication successful. Returns JWT access & refresh tokens.

- `400` `no declared schema` Invalid or expired Google ID token.

```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/accounts/google/`, data: input })
```


### v1_accounts_login_create

**POST** `/api/v1/accounts/login/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts login create
Authenticates user with email and password.
Enforces account status (active/suspended/blocked) and temporary lockout.
Returns access token, refresh token, and user roles.

Access Public / No token required / Gates -

Send `application/json` / `CustomTokenObtainPair`

Inputs `object { email* string, password* string }`

```json
{
  "email": "{{email}}",
  "password": "{{password}}"
}
```


- `200` `CustomerLoginResult` 

Bind `object { access* string, refresh* string, user* LoginUserSummary }`

Synthetic shape

```json
{
  "access": "Example",
  "refresh": "Example",
  "user": {
    "id": 1,
    "email": "demo@example.invalid",
    "first_name": "Example",
    "last_name": "Example",
    "status": "Example",
    "roles": [
      "Example"
    ]
  }
}
```


```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/accounts/login/`, data: input })
```


### v1_accounts_login_otp_create

**POST** `/api/v1/accounts/login/otp/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts login otp create
Step 1 of Two-Step Login: Verifies email & password credentials,
validates that the user holds a verified phone number, and dispatches a 6-digit OTP challenge.
Does NOT issue final JWT tokens.

Access Public / No token required / Gates -

Send `application/json` / `LoginOTPChallengeInput`

Inputs `object { email* email, password* string }`

```json
{
  "email": "{{email}}",
  "password": "{{password}}"
}
```


- `200` `LoginOTPChallengeResponse` OTP challenge generated. Enter OTP in Step 2.

- `400` `no declared schema` Invalid credentials or phone not verified.

Bind `object { challenge_id* string, message* string, expires_in* integer, resend_cooldown* integer, masked_phone* string }`

Synthetic shape

```json
{
  "challenge_id": "Example",
  "message": "Example",
  "expires_in": 1,
  "resend_cooldown": 1,
  "masked_phone": "Example"
}
```


```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/accounts/login/otp/`, data: input })
```


### v1_accounts_login_otp_resend_create

**POST** `/api/v1/accounts/login/otp/resend/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts login otp resend create
Resends a new 6-digit OTP code for an active login challenge.
Enforces a strict 60-second cooldown between resend requests.

Access Public / No token required / Gates -

Send `application/json` / `LoginOTPResend`

Inputs `object { challenge_id* string }`

```json
{
  "challenge_id": "{{challenge_id}}"
}
```


- `200` `LoginOTPChallengeResponse` New OTP dispatched to verified phone.

- `400` `no declared schema` Cooldown active or challenge expired.

Bind `object { challenge_id* string, message* string, expires_in* integer, resend_cooldown* integer, masked_phone* string }`

Synthetic shape

```json
{
  "challenge_id": "Example",
  "message": "Example",
  "expires_in": 1,
  "resend_cooldown": 1,
  "masked_phone": "Example"
}
```


```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/accounts/login/otp/resend/`, data: input })
```


### v1_accounts_login_otp_verify_create

**POST** `/api/v1/accounts/login/otp/verify/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts login otp verify create
Step 2 of Two-Step Login: Validates the 6-digit OTP code against the active challenge.
Enforces maximum 5 attempts. Issues final JWT access and refresh tokens upon success.

Access Public / No token required / Gates -

Send `application/json` / `LoginOTPVerify`

Inputs `object { challenge_id* string, otp* string }`

```json
{
  "challenge_id": "{{challenge_id}}",
  "otp": "{{otp}}"
}
```


- `200` `no declared schema` OTP verified successfully. Final JWT access and refresh tokens returned.

- `400` `no declared schema` Invalid OTP code or expired challenge.

```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/accounts/login/otp/verify/`, data: input })
```


### v1_accounts_logout_create

**POST** `/api/v1/accounts/logout/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts logout create
Logs out the user by blacklisting their provided refresh token.

Access Active account / Bearer JWT / Gates -

Send `application/json` / `object { refresh* string }`

Inputs `object { refresh* string }`

```json
{
  "refresh": "{{refresh_token}}"
}
```


- `200` `no declared schema` Logout successful.

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/accounts/logout/`, data: input })
```


### v1_accounts_otp_send_create

**POST** `/api/v1/accounts/otp/send/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts otp send create
Generates and dispatches a 6-digit numeric OTP code to the user's phone.
Enforces a strict 60-second cooldown between requests.

Access Active account / Bearer JWT / Gates -

Send `application/json` / `SendPhoneOTP`

Inputs `object { phone string }`

```json
{
  "phone": "{{phone}}"
}
```


- `200` `SendPhoneOTP` 

Bind `object { phone string }`

Synthetic shape

```json
{
  "phone": "Example"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/accounts/otp/send/`, data: input })
```


### v1_accounts_otp_verify_create

**POST** `/api/v1/accounts/otp/verify/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts otp verify create
Validates a 6-digit OTP code against the secure hashed cache.
Enforces a maximum of 3 failed attempts before token invalidation.

Access Active account / Bearer JWT / Gates -

Send `application/json` / `VerifyPhoneOTP`

Inputs `object { otp* string }`

```json
{
  "otp": "{{otp}}"
}
```


- `200` `VerifyPhoneOTP` 

Bind `object { otp* string }`

Synthetic shape

```json
{
  "otp": "Exampl"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/accounts/otp/verify/`, data: input })
```


### v1_accounts_profile_retrieve

**GET** `/api/v1/accounts/profile/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts profile retrieve
Retrieves or updates the authenticated user's profile.
Returns contact details and active assigned roles.

Access Active account / Bearer JWT / Gates -

No declared request body.

- `200` `UserProfile` 

Bind `object { id* integer, email* email, first_name* string, last_name string, phone string, status* UserAccountStatusEnum, email_verified* boolean, phone_verified* boolean, roles* RoleSummary[], profile_picture* ProfilePictureStatus, last_login* date-time, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": 1,
  "email": "demo@example.invalid",
  "first_name": "Example",
  "last_name": "Example",
  "phone": "Example",
  "status": "active",
  "email_verified": false,
  "phone_verified": false,
  "roles": [
    {
      "name": "Example",
      "code": "Example"
    }
  ],
  "profile_picture": {
    "scope": "Example",
    "asset_id": "11111111-1111-4111-8111-111111111111",
    "profile_picture_url": "Example",
    "has_profile_picture": false,
    "processing_status": "Example",
    "availability_status": "Example",
    "content_type": "Example",
    "width": 1,
    "height": 1,
    "byte_size": 1,
    "default_avatar_mode": "Example",
    "updated_at": "2027-01-01T00:00:00Z",
    "upload_enabled": false,
    "replace_enabled": false,
    "remove_enabled": false,
    "allowed_actions": [
      "Example"
    ],
    "unavailable_reason": "Example",
    "infrastructure_blockers": [
      "Example"
    ],
    "allowed_content_types": [
      "Example"
    ],
    "max_bytes": 1,
    "max_width": 1,
    "max_height": 1,
    "max_pixels": 1,
    "scope_isolation_note": "Example"
  },
  "last_login": "2027-01-01T00:00:00Z",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/accounts/profile/` })
```

[Module collection](seller_profile_picture.postman_collection.json)

### v1_accounts_profile_update

**PUT** `/api/v1/accounts/profile/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts profile update
Retrieves or updates the authenticated user's profile.
Returns contact details and active assigned roles.

Access Active account / Bearer JWT / Gates -

Send `application/json` / `UserProfile`

Inputs `object { id* integer, email* email, first_name* string, last_name string, phone string, status* UserAccountStatusEnum, email_verified* boolean, phone_verified* boolean, roles* RoleSummary[], profile_picture* ProfilePictureStatus, last_login* date-time, created_at* date-time, updated_at* date-time }`

```json
{
  "first_name": "{{first_name}}"
}
```


- `200` `UserProfile` 

Bind `object { id* integer, email* email, first_name* string, last_name string, phone string, status* UserAccountStatusEnum, email_verified* boolean, phone_verified* boolean, roles* RoleSummary[], profile_picture* ProfilePictureStatus, last_login* date-time, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": 1,
  "email": "demo@example.invalid",
  "first_name": "Example",
  "last_name": "Example",
  "phone": "Example",
  "status": "active",
  "email_verified": false,
  "phone_verified": false,
  "roles": [
    {
      "name": "Example",
      "code": "Example"
    }
  ],
  "profile_picture": {
    "scope": "Example",
    "asset_id": "11111111-1111-4111-8111-111111111111",
    "profile_picture_url": "Example",
    "has_profile_picture": false,
    "processing_status": "Example",
    "availability_status": "Example",
    "content_type": "Example",
    "width": 1,
    "height": 1,
    "byte_size": 1,
    "default_avatar_mode": "Example",
    "updated_at": "2027-01-01T00:00:00Z",
    "upload_enabled": false,
    "replace_enabled": false,
    "remove_enabled": false,
    "allowed_actions": [
      "Example"
    ],
    "unavailable_reason": "Example",
    "infrastructure_blockers": [
      "Example"
    ],
    "allowed_content_types": [
      "Example"
    ],
    "max_bytes": 1,
    "max_width": 1,
    "max_height": 1,
    "max_pixels": 1,
    "scope_isolation_note": "Example"
  },
  "last_login": "2027-01-01T00:00:00Z",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/accounts/profile/`, data: input })
```


### v1_accounts_profile_partial_update

**PATCH** `/api/v1/accounts/profile/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts profile partial update
Retrieves or updates the authenticated user's profile.
Returns contact details and active assigned roles.

Access Active account / Bearer JWT / Gates -

Send `application/json` / `PatchedUserProfile`

Inputs `object { id integer, email email, first_name string, last_name string, phone string, status UserAccountStatusEnum, email_verified boolean, phone_verified boolean, roles RoleSummary[], profile_picture ProfilePictureStatus, last_login date-time, created_at date-time, updated_at date-time }`

```json
{
  "first_name": "{{first_name}}"
}
```


- `200` `UserProfile` 

Bind `object { id* integer, email* email, first_name* string, last_name string, phone string, status* UserAccountStatusEnum, email_verified* boolean, phone_verified* boolean, roles* RoleSummary[], profile_picture* ProfilePictureStatus, last_login* date-time, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": 1,
  "email": "demo@example.invalid",
  "first_name": "Example",
  "last_name": "Example",
  "phone": "Example",
  "status": "active",
  "email_verified": false,
  "phone_verified": false,
  "roles": [
    {
      "name": "Example",
      "code": "Example"
    }
  ],
  "profile_picture": {
    "scope": "Example",
    "asset_id": "11111111-1111-4111-8111-111111111111",
    "profile_picture_url": "Example",
    "has_profile_picture": false,
    "processing_status": "Example",
    "availability_status": "Example",
    "content_type": "Example",
    "width": 1,
    "height": 1,
    "byte_size": 1,
    "default_avatar_mode": "Example",
    "updated_at": "2027-01-01T00:00:00Z",
    "upload_enabled": false,
    "replace_enabled": false,
    "remove_enabled": false,
    "allowed_actions": [
      "Example"
    ],
    "unavailable_reason": "Example",
    "infrastructure_blockers": [
      "Example"
    ],
    "allowed_content_types": [
      "Example"
    ],
    "max_bytes": 1,
    "max_width": 1,
    "max_height": 1,
    "max_pixels": 1,
    "scope_isolation_note": "Example"
  },
  "last_login": "2027-01-01T00:00:00Z",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/accounts/profile/`, data: input })
```


### accounts_profile_picture_retrieve

**GET** `/api/v1/accounts/profile-picture/` / accounts / IMPLEMENTED_NOT_DEPLOYED

Get account profile picture metadata and capabilities
Account-scoped profile picture metadata, upload/replace, and removal (SPA-12F).

Access Active account / Bearer JWT / Gates -

No declared request body.

- `200` `ProfilePictureStatus` 

- `400` `ProfilePictureError` Unsupported query parameter

- `401` `ProfilePictureError` Authentication required

Bind `object { scope* string, asset_id* uuid, profile_picture_url* string, has_profile_picture* boolean, processing_status* string, availability_status* string, content_type* string, width* integer, height* integer, byte_size* integer, default_avatar_mode* string, updated_at* date-time, upload_enabled* boolean, replace_enabled* boolean, remove_enabled* boolean, allowed_actions* string[], unavailable_reason* string, infrastructure_blockers* string[], allowed_content_types* string[], max_bytes* integer, max_width* integer, max_height* integer, max_pixels* integer, scope_isolation_note* string }`

Synthetic shape

```json
{
  "scope": "Example",
  "asset_id": "11111111-1111-4111-8111-111111111111",
  "profile_picture_url": "Example",
  "has_profile_picture": false,
  "processing_status": "Example",
  "availability_status": "Example",
  "content_type": "Example",
  "width": 1,
  "height": 1,
  "byte_size": 1,
  "default_avatar_mode": "Example",
  "updated_at": "2027-01-01T00:00:00Z",
  "upload_enabled": false,
  "replace_enabled": false,
  "remove_enabled": false,
  "allowed_actions": [
    "Example"
  ],
  "unavailable_reason": "Example",
  "infrastructure_blockers": [
    "Example"
  ],
  "allowed_content_types": [
    "Example"
  ],
  "max_bytes": 1,
  "max_width": 1,
  "max_height": 1,
  "max_pixels": 1,
  "scope_isolation_note": "Example"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/accounts/profile-picture/` })
```

[Module collection](seller_profile_picture.postman_collection.json)

### accounts_profile_picture_upload

**POST** `/api/v1/accounts/profile-picture/` / accounts / IMPLEMENTED_NOT_DEPLOYED

Upload or replace account profile picture
Accepts multipart/form-data with a single 'file' field. Executes quarantine-first validation, malware scanning, metadata-stripping image re-encoding, and rescanning. Fails closed with 503 when storage, malware scanner, or media policy limits are unconfigured.

Access Active account / Bearer JWT / Gates -

Send `multipart/form-data` / `ProfilePictureUpload`

Inputs `object { file* uri }`
FormData `file file`

- `200` `ProfilePictureStatus` 

- `400` `ProfilePictureError` Invalid image or unexpected fields

- `401` `ProfilePictureError` Authentication required

- `413` `ProfilePictureError` Uploaded file exceeds configured size limit

- `415` `ProfilePictureError` Unsupported media type

- `422` `ProfilePictureError` Rejected by malware scanner

- `503` `ProfilePictureError` Media storage, scanner, or policy unavailable

Bind `object { scope* string, asset_id* uuid, profile_picture_url* string, has_profile_picture* boolean, processing_status* string, availability_status* string, content_type* string, width* integer, height* integer, byte_size* integer, default_avatar_mode* string, updated_at* date-time, upload_enabled* boolean, replace_enabled* boolean, remove_enabled* boolean, allowed_actions* string[], unavailable_reason* string, infrastructure_blockers* string[], allowed_content_types* string[], max_bytes* integer, max_width* integer, max_height* integer, max_pixels* integer, scope_isolation_note* string }`

Synthetic shape

```json
{
  "scope": "Example",
  "asset_id": "11111111-1111-4111-8111-111111111111",
  "profile_picture_url": "Example",
  "has_profile_picture": false,
  "processing_status": "Example",
  "availability_status": "Example",
  "content_type": "Example",
  "width": 1,
  "height": 1,
  "byte_size": 1,
  "default_avatar_mode": "Example",
  "updated_at": "2027-01-01T00:00:00Z",
  "upload_enabled": false,
  "replace_enabled": false,
  "remove_enabled": false,
  "allowed_actions": [
    "Example"
  ],
  "unavailable_reason": "Example",
  "infrastructure_blockers": [
    "Example"
  ],
  "allowed_content_types": [
    "Example"
  ],
  "max_bytes": 1,
  "max_width": 1,
  "max_height": 1,
  "max_pixels": 1,
  "scope_isolation_note": "Example"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/accounts/profile-picture/`, data: input })
```

[Module collection](seller_profile_picture.postman_collection.json)

### accounts_profile_picture_delete

**DELETE** `/api/v1/accounts/profile-picture/` / accounts / IMPLEMENTED_NOT_DEPLOYED

Remove active account profile picture association
Detaches the user's current profile picture and transitions the previous asset to DISPOSAL_PENDING without permanently deleting stored bytes (M07 unresolved).

Access Active account / Bearer JWT / Gates -

No declared request body.

- `200` `ProfilePictureStatus` 

- `401` `ProfilePictureError` Authentication required

Bind `object { scope* string, asset_id* uuid, profile_picture_url* string, has_profile_picture* boolean, processing_status* string, availability_status* string, content_type* string, width* integer, height* integer, byte_size* integer, default_avatar_mode* string, updated_at* date-time, upload_enabled* boolean, replace_enabled* boolean, remove_enabled* boolean, allowed_actions* string[], unavailable_reason* string, infrastructure_blockers* string[], allowed_content_types* string[], max_bytes* integer, max_width* integer, max_height* integer, max_pixels* integer, scope_isolation_note* string }`

Synthetic shape

```json
{
  "scope": "Example",
  "asset_id": "11111111-1111-4111-8111-111111111111",
  "profile_picture_url": "Example",
  "has_profile_picture": false,
  "processing_status": "Example",
  "availability_status": "Example",
  "content_type": "Example",
  "width": 1,
  "height": 1,
  "byte_size": 1,
  "default_avatar_mode": "Example",
  "updated_at": "2027-01-01T00:00:00Z",
  "upload_enabled": false,
  "replace_enabled": false,
  "remove_enabled": false,
  "allowed_actions": [
    "Example"
  ],
  "unavailable_reason": "Example",
  "infrastructure_blockers": [
    "Example"
  ],
  "allowed_content_types": [
    "Example"
  ],
  "max_bytes": 1,
  "max_width": 1,
  "max_height": 1,
  "max_pixels": 1,
  "scope_isolation_note": "Example"
}
```


```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/accounts/profile-picture/` })
```

[Module collection](seller_profile_picture.postman_collection.json)

### accounts_profile_picture_content

**GET** `/api/v1/accounts/profile-picture/content/` / accounts / IMPLEMENTED_NOT_DEPLOYED

Stream authenticated user's own profile picture
Authorized streaming download for the authenticated user's own profile picture.

Access Active account / Bearer JWT / Gates -

No declared request body.

- `200` `no declared schema` Sanitized image bytes (inline, private, no-store, nosniff)

- `401` `no declared schema` Authentication required

- `404` `no declared schema` No eligible profile picture set

- `503` `no declared schema` Media storage unavailable

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/accounts/profile-picture/content/` })
```

[Module collection](seller_profile_picture.postman_collection.json)

### v1_accounts_register_create

**POST** `/api/v1/accounts/register/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts register create
Public customer registration endpoint.
Creates a new customer identity without multi-tenant constraints.
Dispatches email verification token upon creation.

Access Public / No token required / Gates -

Send `application/json` / `Register`

Inputs `object { id* integer, email* email, first_name* string, last_name string, phone string, password* string, password2* string }`

```json
{
  "email": "{{email}}",
  "first_name": "{{first_name}}",
  "password": "{{password}}",
  "password2": "{{password}}"
}
```


- `201` `RegistrationResult` 

Bind `object { message* string, email* email, email_verified* boolean }`

Synthetic shape

```json
{
  "message": "Example",
  "email": "demo@example.invalid",
  "email_verified": false
}
```


```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/accounts/register/`, data: input })
```


### v1_accounts_resend_verification_create

**POST** `/api/v1/accounts/resend-verification/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts resend verification create
Dispatches a new email verification link to an unverified user.
Always returns 200 OK with a generic message to prevent account enumeration.

Access Public / No token required / Gates -

Send `application/json` / `ResendEmailVerification`

Inputs `object { email* email }`

```json
{
  "email": "{{email}}"
}
```


- `200` `ResendEmailVerification` 

Bind `object { email* email }`

Synthetic shape

```json
{
  "email": "demo@example.invalid"
}
```


```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/accounts/resend-verification/`, data: input })
```


### v1_accounts_reset_password_create

**POST** `/api/v1/accounts/reset-password/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts reset password create
Validates a cryptographic reset token and sets a new password.

Access Public / No token required / Gates -

Send `application/json` / `ResetPassword`

Inputs `object { uid* string, token* string, new_password* string, new_password_confirm* string }`

```json
{
  "uid": "{{uid}}",
  "token": "{{token}}",
  "new_password": "{{new_password}}",
  "new_password_confirm": "{{new_password}}"
}
```


- `200` `no declared schema` Password reset successful.

```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/accounts/reset-password/`, data: input })
```


### v1_accounts_token_refresh_create

**POST** `/api/v1/accounts/token/refresh/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts token refresh create
Refreshes an expired JWT access token using a valid refresh token.

Access Public / No token required / Gates -

Send `application/json` / `TokenRefresh`

Inputs `object { access* string, refresh* string }`

```json
{
  "refresh": "{{refresh_token}}"
}
```


- `200` `TokenRefresh` 

Bind `object { access* string, refresh* string }`

Synthetic shape

```json
{
  "access": "Example",
  "refresh": "Example"
}
```


```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/accounts/token/refresh/`, data: input })
```


### v1_accounts_verify_email_retrieve

**GET** `/api/v1/accounts/verify-email/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts verify email retrieve
POST a registration OTP for verification and login. Signed links only verify.

Access Public / No token required / Gates -

No declared request body.

- `200` `VerifyEmail` 

Bind `object { email email, otp string, token string }`

Synthetic shape

```json
{
  "email": "demo@example.invalid",
  "otp": "Exampl",
  "token": "Example"
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/accounts/verify-email/` })
```


### v1_accounts_verify_email_create

**POST** `/api/v1/accounts/verify-email/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts verify email create
POST a registration OTP for verification and login. Signed links only verify.

Access Public / No token required / Gates -

Send `application/json` / `VerifyEmail`

Inputs `object { email email, otp string, token string }`

```json
{
  "email": "{{email}}",
  "otp": "{{otp}}"
}
```


- `200` `VerifyEmail` 

Bind `object { email email, otp string, token string }`

Synthetic shape

```json
{
  "email": "demo@example.invalid",
  "otp": "Exampl",
  "token": "Example"
}
```


```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/accounts/verify-email/`, data: input })
```


### vendor_notification_preferences_retrieve

**GET** `/api/v1/vendor/notification-preferences/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Get effective seller notification preferences
Returns supported categories, dynamic channel availability, effective preferences (explicit saved vs defaults without writing rows on GET), mandatory/locked metadata, and allowed_actions. Active vendor OWNER only (STAFF denied). Preferences are stored for future dispatch integration; no live delivery consumer enforces them yet.

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `VendorNotificationPreferencesResponse` 

- `401` `NotificationPreferenceError` Authentication required

- `403` `NotificationPreferenceError` Active vendor OWNER required

- `404` `NotificationPreferenceError` Vendor not found

Bind `object { vendor_id* uuid, scope* string, vendor_status* string, categories* NotificationCategoryMeta[], channels* NotificationChannelMeta[], preferences* EffectiveNotificationPreference[], allowed_actions* string[], delivery_dispatch_integrated* boolean, limitations* string[] }`

Synthetic shape

```json
{
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "scope": "Example",
  "vendor_status": "Example",
  "categories": [
    {
      "code": "Example",
      "label": "Example",
      "group": "Example",
      "status": "Example",
      "available": false,
      "mandatory": false,
      "unavailable_reason": "Example"
    }
  ],
  "channels": [
    {
      "code": "Example",
      "label": "Example",
      "preference_storage_available": false,
      "delivery_available": false,
      "delivery_enforced": false,
      "unavailable_reason": "Example"
    }
  ],
  "preferences": [
    {
      "category": "Example",
      "channel": "Example",
      "enabled": false,
      "is_saved": false,
      "mandatory": false,
      "available": false,
      "editable": false,
      "unavailable_reason": "Example",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "allowed_actions": [
    "Example"
  ],
  "delivery_dispatch_integrated": false,
  "limitations": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/notification-preferences/` })
```

[Module collection](seller_notification_preferences.postman_collection.json)

### vendor_notification_preferences_update

**PATCH** `/api/v1/vendor/notification-preferences/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Atomically update seller notification preferences
OWNER-only, all-or-nothing bulk update (1..50 entries). Rejects unknown categories/channels, duplicates, non-boolean enabled values, planned financial categories, unconfigured channels (IN_APP/PUSH/WHATSAPP), mandatory alerts (SECURITY_ALERT/VENDOR_ACCOUNT_UPDATE/KYC_UPDATE), and unexpected fields. Suspended vendors receive 403; closed vendors receive 409. Idempotent repeats skip redundant audit events.

Access OWNER / Bearer JWT / Gates -

Send `application/json` / `PatchedNotificationPreferencesUpdate`

Inputs `object { preferences NotificationPreferenceItemInput[] }`

```json
{
  "preferences": [
    {
      "category": "NEW_ORDER",
      "channel": "EMAIL",
      "enabled": true
    }
  ]
}
```


- `200` `VendorNotificationPreferencesResponse` 

- `400` `NotificationPreferenceError` Validation or locked preference error

- `401` `NotificationPreferenceError` Authentication required

- `403` `NotificationPreferenceError` OWNER required or suspended vendor

- `409` `NotificationPreferenceError` Closed vendor or conflict

Bind `object { vendor_id* uuid, scope* string, vendor_status* string, categories* NotificationCategoryMeta[], channels* NotificationChannelMeta[], preferences* EffectiveNotificationPreference[], allowed_actions* string[], delivery_dispatch_integrated* boolean, limitations* string[] }`

Synthetic shape

```json
{
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "scope": "Example",
  "vendor_status": "Example",
  "categories": [
    {
      "code": "Example",
      "label": "Example",
      "group": "Example",
      "status": "Example",
      "available": false,
      "mandatory": false,
      "unavailable_reason": "Example"
    }
  ],
  "channels": [
    {
      "code": "Example",
      "label": "Example",
      "preference_storage_available": false,
      "delivery_available": false,
      "delivery_enforced": false,
      "unavailable_reason": "Example"
    }
  ],
  "preferences": [
    {
      "category": "Example",
      "channel": "Example",
      "enabled": false,
      "is_saved": false,
      "mandatory": false,
      "available": false,
      "editable": false,
      "unavailable_reason": "Example",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "allowed_actions": [
    "Example"
  ],
  "delivery_dispatch_integrated": false,
  "limitations": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/vendor/notification-preferences/`, data: input })
```

[Module collection](seller_notification_preferences.postman_collection.json)

### vendor_profile_picture_retrieve

**GET** `/api/v1/vendor/profile-picture/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Get personal profile picture metadata and upload availability
Returns account-scoped profile picture metadata and capability flags for the authenticated active vendor member (OWNER or STAFF). Personal avatars are distinct from vendor storefront logos/banners. Upload and removal endpoints (POST/DELETE) are intentionally not exposed because secure media storage, active malware scanning (AV_SCANNER_ENABLED=False), and image sanitization are currently unconfigured. Rejects all query parameters.

Access OWNER or STAFF / Bearer JWT / Gates -

No declared request body.

- `200` `ProfilePictureStatus` 

- `400` `ProfilePictureError` Unsupported query parameter

- `401` `ProfilePictureError` Authentication required

- `403` `ProfilePictureError` Active vendor membership required

Bind `object { scope* string, asset_id* uuid, profile_picture_url* string, has_profile_picture* boolean, processing_status* string, availability_status* string, content_type* string, width* integer, height* integer, byte_size* integer, default_avatar_mode* string, updated_at* date-time, upload_enabled* boolean, replace_enabled* boolean, remove_enabled* boolean, allowed_actions* string[], unavailable_reason* string, infrastructure_blockers* string[], allowed_content_types* string[], max_bytes* integer, max_width* integer, max_height* integer, max_pixels* integer, scope_isolation_note* string }`

Synthetic shape

```json
{
  "scope": "Example",
  "asset_id": "11111111-1111-4111-8111-111111111111",
  "profile_picture_url": "Example",
  "has_profile_picture": false,
  "processing_status": "Example",
  "availability_status": "Example",
  "content_type": "Example",
  "width": 1,
  "height": 1,
  "byte_size": 1,
  "default_avatar_mode": "Example",
  "updated_at": "2027-01-01T00:00:00Z",
  "upload_enabled": false,
  "replace_enabled": false,
  "remove_enabled": false,
  "allowed_actions": [
    "Example"
  ],
  "unavailable_reason": "Example",
  "infrastructure_blockers": [
    "Example"
  ],
  "allowed_content_types": [
    "Example"
  ],
  "max_bytes": 1,
  "max_width": 1,
  "max_height": 1,
  "max_pixels": 1,
  "scope_isolation_note": "Example"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/profile-picture/` })
```

[Module collection](seller_profile_picture.postman_collection.json)

### v1_vendors_agreements_accept_create

**POST** `/api/v1/vendors/agreements/accept/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Accept the current seller agreement (owner-only)


Access OWNER / Bearer JWT / Gates -

Send `application/json` / `SellerAgreementAcceptance`

Inputs `object { agreement_id uuid, agreement_version string }`

```json
{
  "agreement_id": "{{agreement_id}}",
  "agreement_version": "1.0"
}
```


- `201` `SellerAgreementAcceptanceResponse` 

- `400` `no declared schema` Agreement not current or validation error

- `403` `no declared schema` Owner required

- `404` `no declared schema` Agreement not found

- `409` `no declared schema` Duplicate acceptance

Bind `object { id* uuid, agreement_id* uuid, agreement_version* string, accepted_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "agreement_id": "11111111-1111-4111-8111-111111111111",
  "agreement_version": "Example",
  "accepted_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/agreements/accept/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_agreements_current_retrieve

**GET** `/api/v1/vendors/agreements/current/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Get currently effective seller agreement


Access Eligible account / Bearer JWT / Gates -

No declared request body.

- `200` `SellerAgreement` 

- `404` `no declared schema` No effective agreement configured

Bind `object { id* uuid, version* string, digest* string, effective_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "version": "Example",
  "digest": "Example",
  "effective_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/agreements/current/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_agreements_status_retrieve

**GET** `/api/v1/vendors/agreements/status/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Check whether the vendor has accepted the current seller agreement


Access OWNER or STAFF / Bearer JWT / Gates -

No declared request body.

- `200` `SellerAgreementStatus` 

- `403` `no declared schema` Membership required

Bind `object { accepted* boolean, current_agreement_id* uuid, current_version* string }`

Synthetic shape

```json
{
  "accepted": false,
  "current_agreement_id": "11111111-1111-4111-8111-111111111111",
  "current_version": "Example"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/agreements/status/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_eligibility_retrieve

**GET** `/api/v1/vendors/eligibility/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Get vendor activation eligibility


Access OWNER or STAFF / Bearer JWT / Gates -

No declared request body.

- `200` `VendorEligibility` 

- `403` `no declared schema` Membership required

Bind `object { vendor_id* uuid, status* string, eligible* boolean, checks* object, missing_requirements* string[], return_warehouse_policy_enforced* boolean }`

Synthetic shape

```json
{
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "status": "Example",
  "eligible": false,
  "checks": {},
  "missing_requirements": [
    "Example"
  ],
  "return_warehouse_policy_enforced": false
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/eligibility/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_bank_account_retrieve

**GET** `/api/v1/vendors/kyc/bank-account/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read the masked beneficiary with independent auditing
Bearer JWT. Eligible active vendor owner only. Read the masked beneficiary with independent auditing

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `MaskedBankAccount` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "state": "PENDING",
  "checked_at": null,
  "masked": {
    "holder_masked": "E****** S****",
    "account_number_masked": "********7890",
    "ifsc_masked": "*******1234"
  }
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/kyc/bank-account/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_bank_account_create

**POST** `/api/v1/vendors/kyc/bank-account/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Add the draft beneficiary
Bearer JWT. Eligible active vendor owner only. Add the draft beneficiary DRAFT only. PENDING is local and does not queue verification. Use a string of 6-34 digits. Supply IFSC, number and confirmation together. PATCH accepts a holder-only change while PENDING.

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Send `application/json` / `BankAccountCreate`

Inputs `object { holder_name* string, ifsc* string, account_number* string, account_number_confirmation* string }`

```json
{
  "holder_name": "Example Artisan Private Limited",
  "ifsc": "EXMP0000001",
  "account_number": "000000000000",
  "account_number_confirmation": "000000000000"
}
```


- `201` `BankStatus` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "state": "PENDING",
  "checked_at": null
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/kyc/bank-account/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_bank_account_partial_update

**PATCH** `/api/v1/vendors/kyc/bank-account/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Edit the pending draft beneficiary
Bearer JWT. Eligible active vendor owner only. Edit the pending draft beneficiary DRAFT only. PENDING is local and does not queue verification. Use a string of 6-34 digits. Supply IFSC, number and confirmation together. PATCH accepts a holder-only change while PENDING.

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Send `application/json` / `PatchedBankAccountUpdate`

Inputs `object { holder_name string, ifsc string, account_number string, account_number_confirmation string }`

```json
{
  "holder_name": "Example Artisan Pvt Ltd"
}
```


- `200` `BankStatus` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "state": "PENDING",
  "checked_at": null
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/vendors/kyc/bank-account/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_bank_account_status_retrieve

**GET** `/api/v1/vendors/kyc/bank-account/status/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read the local verification decision
Bearer JWT. Eligible active vendor owner only. Read the local verification decision

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `BankStatus` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "state": "PENDING",
  "checked_at": null
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/kyc/bank-account/status/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_bank_account_submit_verification_create

**POST** `/api/v1/vendors/kyc/bank-account/submit-verification/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Request bank verification (provider unavailable)
Bearer JWT. Eligible active vendor owner only. Request bank verification (provider unavailable)

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Send `application/json` / `object`

Inputs `object`

```json
{}
```


- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` No approved bank provider. Nothing is queued or changed.

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/kyc/bank-account/submit-verification/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_current_retrieve

**GET** `/api/v1/vendors/kyc/current/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read the latest masked revision
Bearer JWT. Eligible active vendor owner only. Read the latest masked revision

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `KYCCurrent` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 1,
  "state": "DRAFT",
  "identity_check": "PENDING",
  "submitted_at": null,
  "tax_path": "EXEMPT",
  "masked": null
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/kyc/current/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_documents_list

**GET** `/api/v1/vendors/kyc/documents/` / vendors / FRONTEND_VERIFICATION_REQUIRED

List latest revision documents
Bearer JWT. Eligible active vendor owner only. List latest revision documents

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `DocumentMetadata[]` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
[
  {
    "id": "00000000-0000-4000-8000-000000000002",
    "kind": "PAN_PROOF",
    "media_type": "application/pdf",
    "byte_size": 256,
    "state": "CLEAN",
    "reviewed_at": null
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/kyc/documents/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_documents_create

**POST** `/api/v1/vendors/kyc/documents/` / vendors / INFRASTRUCTURE_BLOCKED

Upload evidence to a DRAFT
Bearer JWT. Eligible active vendor owner only. Upload evidence to a DRAFT Upload a PDF, PNG or JPEG up to 10 MiB with matching MIME, signature and extension. A clean scan is required.

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Send `multipart/form-data` / `DocumentUpload`

Inputs `object { file* binary, kind* KindEnum }`
FormData `file file, kind text`

- `201` `DocumentMetadata` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000002",
  "kind": "PAN_PROOF",
  "media_type": "application/pdf",
  "byte_size": 256,
  "state": "CLEAN",
  "reviewed_at": null
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/kyc/documents/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_documents_retrieve

**GET** `/api/v1/vendors/kyc/documents/{document_id}/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read latest revision document metadata
Bearer JWT. Eligible active vendor owner only. Read latest revision document metadata

Access OWNER / Bearer JWT / Gates -

Path `document_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `DocumentMetadata` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000002",
  "kind": "PAN_PROOF",
  "media_type": "application/pdf",
  "byte_size": 256,
  "state": "CLEAN",
  "reviewed_at": null
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/kyc/documents/${encodeURIComponent(ids.document_id)}/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_documents_replace_create

**POST** `/api/v1/vendors/kyc/documents/{document_id}/replace/` / vendors / INFRASTRUCTURE_BLOCKED

Replace REJECTED evidence on a DRAFT
Bearer JWT. Eligible active vendor owner only. Replace REJECTED evidence on a DRAFT Upload a PDF, PNG or JPEG up to 10 MiB with matching MIME, signature and extension. A clean scan is required.

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Path `document_id* {"type": "string", "format": "uuid"}`

Send `multipart/form-data` / `DocumentReplacement`

Inputs `object { file* binary }`
FormData `file file`

- `201` `DocumentMetadata` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000002",
  "kind": "PAN_PROOF",
  "media_type": "application/pdf",
  "byte_size": 256,
  "state": "CLEAN",
  "reviewed_at": null
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/kyc/documents/${encodeURIComponent(ids.document_id)}/replace/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_draft_create

**POST** `/api/v1/vendors/kyc/draft/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Create the first DRAFT
Bearer JWT. Eligible active vendor owner only. Create the first DRAFT GSTIN and ENROLMENT require tax_identifier in the same request. EXEMPT forbids it. Submit requires legal_name, constitution, pan and tax_path.

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Send `application/json` / `KYCDraft`

Inputs `object { legal_name string, trade_name string, constitution string, pan string, tax_path TaxPathEnum, tax_identifier string }`

```json
{
  "legal_name": "Example Artisan Private Limited",
  "trade_name": "Example Artisan",
  "constitution": "PRIVATE_LIMITED",
  "pan": "AAAAA0000A",
  "tax_path": "GSTIN",
  "tax_identifier": "29AAAAA0000A1Z5"
}
```


- `201` `KYCStatus` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 1,
  "state": "DRAFT",
  "identity_check": "PENDING",
  "submitted_at": null
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/kyc/draft/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_draft_partial_update

**PATCH** `/api/v1/vendors/kyc/draft/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Edit a DRAFT only
Bearer JWT. Eligible active vendor owner only. Edit a DRAFT only GSTIN and ENROLMENT require tax_identifier in the same request. EXEMPT forbids it. Submit requires legal_name, constitution, pan and tax_path.

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Send `application/json` / `PatchedKYCDraft`

Inputs `object { legal_name string, trade_name string, constitution string, pan string, tax_path TaxPathEnum, tax_identifier string }`

```json
{
  "trade_name": "Example Artisan Updated"
}
```


- `200` `KYCStatus` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 1,
  "state": "DRAFT",
  "identity_check": "PENDING",
  "submitted_at": null
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/vendors/kyc/draft/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_history_list

**GET** `/api/v1/vendors/kyc/history/` / vendors / FRONTEND_VERIFICATION_REQUIRED

List revision statuses newest first
Bearer JWT. Eligible active vendor owner only. List revision statuses newest first

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `KYCStatus[]` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
[
  {
    "id": "00000000-0000-4000-8000-000000000001",
    "revision": 1,
    "state": "DRAFT",
    "identity_check": "PENDING",
    "submitted_at": null
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/kyc/history/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_resubmit_create

**POST** `/api/v1/vendors/kyc/resubmit/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Start a new DRAFT after WITHDRAWN, REJECTED or CHANGES_REQUESTED
Bearer JWT. Eligible active vendor owner only. Start a new DRAFT after WITHDRAWN, REJECTED or CHANGES_REQUESTED GSTIN and ENROLMENT require tax_identifier in the same request. EXEMPT forbids it. Submit requires legal_name, constitution, pan and tax_path.

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Send `application/json` / `KYCResubmit`

Inputs `object { legal_name* string, trade_name string, constitution* string, pan* string, tax_path* TaxPathEnum, tax_identifier string }`

```json
{
  "legal_name": "Example Artisan Private Limited",
  "trade_name": "Example Artisan",
  "constitution": "PRIVATE_LIMITED",
  "pan": "AAAAA0000A",
  "tax_path": "GSTIN",
  "tax_identifier": "29AAAAA0000A1Z5"
}
```


- `201` `KYCStatus` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 2,
  "state": "DRAFT",
  "identity_check": "PENDING",
  "submitted_at": null
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/kyc/resubmit/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_status_retrieve

**GET** `/api/v1/vendors/kyc/status/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read latest KYC status
Bearer JWT. Eligible active vendor owner only. Read latest KYC status

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `KYCStatus` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 1,
  "state": "DRAFT",
  "identity_check": "PENDING",
  "submitted_at": null
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/kyc/status/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_submit_create

**POST** `/api/v1/vendors/kyc/submit/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Submit a complete DRAFT
Bearer JWT. Eligible active vendor owner only. Submit a complete DRAFT

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Send `application/json` / `object`

Inputs `object`

```json
{}
```


- `200` `KYCStatus` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 1,
  "state": "SUBMITTED",
  "identity_check": "PENDING",
  "submitted_at": "2026-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/kyc/submit/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_kyc_withdraw_create

**POST** `/api/v1/vendors/kyc/withdraw/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Withdraw a DRAFT or SUBMITTED revision
Bearer JWT. Eligible active vendor owner only. Withdraw a DRAFT or SUBMITTED revision

Access OWNER / Bearer JWT / Gates Sensitive prerequisites

Send `application/json` / `object`

Inputs `object`

```json
{}
```


- `200` `KYCStatus` 

- `400` `object { code string, detail* string }` Invalid identity, tax path, bank details, document or request fields.

- `401` `object { code string, detail* string }` Missing or invalid JWT.

- `403` `object { code string, detail* string }` Eligible active owner required.

- `404` `object { code string, detail* string }` No matching revision, document or bank account.

- `409` `object { code string, detail* string }` Duplicate identity or invalid workflow transition.

- `415` `object { code string, detail* string }` Unsupported content type.

- `429` `object { code string, detail* string }` Vendor throttle exceeded.

- `503` `object { code string, detail* string }` Writes disabled or required service unavailable.

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 1,
  "state": "WITHDRAWN",
  "identity_check": "PENDING",
  "submitted_at": null
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/kyc/withdraw/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_me_retrieve

**GET** `/api/v1/vendors/me/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Get authenticated vendor profile


Access OWNER or STAFF / Bearer JWT / Gates -

No declared request body.

- `200` `VendorProfile` 

- `401` `no declared schema` Authentication required

- `403` `no declared schema` Active vendor membership required

Bind `object { id* uuid, store_name* string, slug* string, status* string, commission_rate* decimal, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "store_name": "Example",
  "slug": "Example",
  "status": "Example",
  "commission_rate": "1.00",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/me/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_me_partial_update

**PATCH** `/api/v1/vendors/me/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Update editable vendor profile fields (owner-only)
Only 'store_name' and 'slug' may be updated. Protected fields such as commission_rate or status are rejected (400).

Access OWNER / Bearer JWT / Gates -

Send `application/json` / `PatchedVendorProfileUpdate`

Inputs `object { store_name string, slug string }`

```json
{
  "store_name": "Example Artisan Studio Updated",
  "slug": "example-artisan-studio"
}
```


- `200` `VendorProfile` 

- `400` `no declared schema` Validation error or protected field

- `401` `no declared schema` Authentication required

- `403` `no declared schema` Owner permission required

- `409` `no declared schema` Duplicate slug or closed vendor

Bind `object { id* uuid, store_name* string, slug* string, status* string, commission_rate* decimal, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "store_name": "Example",
  "slug": "Example",
  "status": "Example",
  "commission_rate": "1.00",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/vendors/me/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_members_list

**GET** `/api/v1/vendors/members/` / vendors / FRONTEND_VERIFICATION_REQUIRED

List vendor members (owner-only, paginated)


Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `VendorMembership[]` 

- `403` `no declared schema` Owner required

Bind `object { id* uuid, vendor_id* uuid, user_id* integer, role* string, is_active* boolean, revoked_at* date-time, created_at* date-time }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111",
    "user_id": 1,
    "role": "Example",
    "is_active": false,
    "revoked_at": "2027-01-01T00:00:00Z",
    "created_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/members/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_members_create

**POST** `/api/v1/vendors/members/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Add a STAFF member to the vendor (owner-only)
Always assigns STAFF role. Cannot assign OWNER or expose account existence details.

Access OWNER / Bearer JWT / Gates -

Send `application/json` / `VendorStaffCreate`

Inputs `object { user_id* integer }`

```json
{
  "user_id": 1
}
```


- `201` `VendorMembership` 

- `400` `no declared schema` Invalid or ineligible account

- `403` `no declared schema` Owner required

- `409` `no declared schema` Active affiliation conflict

Bind `object { id* uuid, vendor_id* uuid, user_id* integer, role* string, is_active* boolean, revoked_at* date-time, created_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "user_id": 1,
  "role": "Example",
  "is_active": false,
  "revoked_at": "2027-01-01T00:00:00Z",
  "created_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/members/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_members_revoke_create

**POST** `/api/v1/vendors/members/{membership_id}/revoke/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Revoke a STAFF membership (owner-only; last owner protected)


Access OWNER / Bearer JWT / Gates -

Path `membership_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `VendorStaffRevoke`

Inputs `object { reason_code string }`

```json
{
  "reason_code": "STAFF_DEPARTED"
}
```


- `200` `VendorMembership` 

- `403` `no declared schema` Owner required or cannot revoke owner

- `404` `no declared schema` Membership not found for this vendor

- `409` `no declared schema` Already revoked

Bind `object { id* uuid, vendor_id* uuid, user_id* integer, role* string, is_active* boolean, revoked_at* date-time, created_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "user_id": 1,
  "role": "Example",
  "is_active": false,
  "revoked_at": "2027-01-01T00:00:00Z",
  "created_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/members/${encodeURIComponent(ids.membership_id)}/revoke/`, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_onboarding_progress_retrieve

**GET** `/api/v1/vendors/onboarding-progress/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Get onboarding progress checklist


Access OWNER or STAFF / Bearer JWT / Gates -

No declared request body.

- `200` `VendorOnboardingProgress` 

- `403` `no declared schema` Membership required

Bind `object { vendor_id* uuid, status* string, completed_steps* integer, total_steps* integer, percent_complete* integer, checks* object, missing_requirements* string[] }`

Synthetic shape

```json
{
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "status": "Example",
  "completed_steps": 1,
  "total_steps": 1,
  "percent_complete": 1,
  "checks": {},
  "missing_requirements": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendors/onboarding-progress/` })
```

[Module collection](seller_vendor_management.postman_collection.json)

### v1_vendors_register_create

**POST** `/api/v1/vendors/register/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Register a new vendor (idempotent)
Creates a PENDING vendor, assigns the authenticated user as OWNER, and logs REGISTERED history. Commission rate is resolved solely from trusted server configuration and fails closed (503) if unset. Client-supplied commission_rate or unknown fields are rejected (400).

Access Eligible account / Bearer JWT / Gates Sensitive prerequisites

Header `Idempotency-Key {"type": "string"}`

Send `application/json` / `VendorRegistration`

Inputs `object { store_name* string, slug string, idempotency_key uuid }`

```json
{
  "store_name": "Example Artisan Studio",
  "slug": "example-artisan-studio",
  "idempotency_key": "{{idempotency_key}}"
}
```


- `201` `VendorRegistrationResponse` 

- `200` `VendorRegistrationResponse` 

- `400` `no declared schema` Validation error or forbidden field

- `401` `no declared schema` Authentication required

- `409` `no declared schema` Duplicate affiliation or store slug

- `503` `no declared schema` Commission policy not configured

Contract example

```json
{
  "vendor": {
    "id": "00000000-0000-0000-0000-000000000001",
    "store_name": "MindManthan Crafts",
    "slug": "mindmanthan-crafts",
    "status": "PENDING",
    "commission_rate": "10.00",
    "created_at": "2026-12-27T00:00:00Z",
    "updated_at": "2026-12-27T00:00:00Z"
  },
  "membership": {
    "id": "00000000-0000-0000-0000-000000000002",
    "vendor_id": "00000000-0000-0000-0000-000000000001",
    "user_id": 1,
    "role": "OWNER",
    "is_active": true,
    "revoked_at": null,
    "created_at": "2026-12-27T00:00:00Z"
  },
  "was_duplicate": false
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendors/register/`, headers, data: input })
```

[Module collection](seller_vendor_management.postman_collection.json)

## shipping

`app/seller/shipping/page.js`

### marketplace_vendor_shipments_list

**GET** `/api/v1/vendor/shipments/` / shipping / IMPLEMENTED_FEATURE_GATED

marketplace vendor shipments list
JWT OWNER, ACTIVE vendor for writes. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS,PAYMENTS,SHIPPING,FULFILLMENT}_ENABLED. List shipments scoped strictly to the authenticated active vendor OWNER. Feature-gated.

Access OWNER / Bearer JWT / Gates F

Query `awb_number {"type": "string"}, carrier_code {"type": "string"}, created_from {"type": "string", "format": "date"}, created_to {"type": "string", "format": "date"}, order_id {"type": "string", "format": "uuid"}, order_number {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, shipment_number {"type": "string"}, status {"type": "string", "enum": ["CANCELLED", "CREATED", "DELIVERED", "FAILED_ATTEMPT", "IN_TRANSIT", "OUT_FOR_DELIVERY", "PICKED_UP", "READY_TO_SHIP", "RTO_DELIVERED", "RTO_INITIATED"]}, suborder_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorShipmentList` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Contract example

```json
{
  "count": 0,
  "page": 1,
  "page_size": 20,
  "results": []
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/shipments/`, params })
```

[Module collection](seller_order_management.postman_collection.json)

### marketplace_vendor_shipments_create

**POST** `/api/v1/vendor/shipments/` / shipping / IMPLEMENTED_FEATURE_GATED

marketplace vendor shipments create
JWT OWNER, ACTIVE vendor for writes. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS,PAYMENTS,SHIPPING,FULFILLMENT}_ENABLED. Create a partial or full shipment for a confirmed, paid marketplace VendorSubOrder (201 created, 200 idempotent retry). Rejects over-shipment, unpaid/COD orders, and client-supplied verification fields.

Access OWNER / Bearer JWT / Gates F

Send `application/json` / `CreateShipmentInput`

Inputs `object { suborder_id* uuid, idempotency_key* string, items* ShipmentItemInput[] }`

```json
{
  "suborder_id": "{{suborder_id}}",
  "idempotency_key": "{{idempotency_key}}",
  "items": [
    {
      "order_item_id": "{{order_item_id}}",
      "quantity": 1
    }
  ]
}
```


- `200` `VendorShipmentActionResponse` 

- `201` `VendorShipmentActionResponse` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { shipment* VendorShipmentDetail, fulfillment* ShipmentFulfillmentMetrics }`

Synthetic shape

```json
{
  "shipment": {
    "id": "11111111-1111-4111-8111-111111111111",
    "shipment_number": "Example",
    "suborder_id": "11111111-1111-4111-8111-111111111111",
    "suborder_number": "Example",
    "order_number": "Example",
    "warehouse_id": "11111111-1111-4111-8111-111111111111",
    "carrier_code": "Example",
    "awb_number": "Example",
    "tracking_verified": false,
    "tracking_source": "Example",
    "status": "CREATED",
    "ready_at": "2027-01-01T00:00:00Z",
    "picked_up_at": "2027-01-01T00:00:00Z",
    "shipped_at": "2027-01-01T00:00:00Z",
    "delivered_at": "2027-01-01T00:00:00Z",
    "rto_initiated_at": "2027-01-01T00:00:00Z",
    "rto_delivered_at": "2027-01-01T00:00:00Z",
    "cancelled_at": "2027-01-01T00:00:00Z",
    "cancellation_reason": "Example",
    "created_at": "2027-01-01T00:00:00Z",
    "shipping_snapshot": "Example",
    "tracking_snapshot": "Example",
    "items": [
      {
        "order_item_id": "11111111-1111-4111-8111-111111111111",
        "product_name": "Example",
        "product_sku": "Example",
        "variant_sku": "Example",
        "quantity": 1
      }
    ],
    "tracking_events": [
      {
        "id": "11111111-1111-4111-8111-111111111111",
        "previous_status": "Example",
        "new_status": "Example",
        "event_source": "INTERNAL",
        "carrier_verified": false,
        "occurred_at": "2027-01-01T00:00:00Z",
        "recorded_at": "2027-01-01T00:00:00Z",
        "reason": "Example",
        "location": "Example",
        "metadata": "Example"
      }
    ]
  },
  "fulfillment": {
    "ordered_qty": 1,
    "allocated_qty": 1,
    "remaining_qty": 1,
    "packed_qty": 1,
    "shipped_qty": 1,
    "delivered_qty": 1,
    "rto_qty": 1,
    "is_partially_allocated": false,
    "is_partially_packed": false,
    "is_partially_shipped": false,
    "is_partially_delivered": false,
    "has_rto": false
  }
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/shipments/`, data: input })
```

[Module collection](seller_order_management.postman_collection.json)

### marketplace_vendor_shipments_retrieve

**GET** `/api/v1/vendor/shipments/{shipment_id}/` / shipping / IMPLEMENTED_FEATURE_GATED

marketplace vendor shipments retrieve
JWT OWNER, ACTIVE vendor for writes. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS,PAYMENTS,SHIPPING,FULFILLMENT}_ENABLED. Retrieve vendor-isolated shipment detail. Cross-vendor returns masked 404.

Access OWNER / Bearer JWT / Gates F

Path `shipment_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorShipmentDetail` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { id* uuid, shipment_number* string, suborder_id* uuid, suborder_number* string, order_number* string, warehouse_id* uuid, carrier_code* string, awb_number* string, tracking_verified* boolean, tracking_source* string, status* ShipmentStatusEnum, ready_at* date-time, picked_up_at* date-time, shipped_at* date-time, delivered_at* date-time, rto_initiated_at* date-time, rto_delivered_at* date-time, cancelled_at* date-time, cancellation_reason* string, created_at* date-time, shipping_snapshot* unspecified, tracking_snapshot* unspecified, items* CustomerShipmentItem[], tracking_events* VendorTrackingEvent[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "shipment_number": "Example",
  "suborder_id": "11111111-1111-4111-8111-111111111111",
  "suborder_number": "Example",
  "order_number": "Example",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "carrier_code": "Example",
  "awb_number": "Example",
  "tracking_verified": false,
  "tracking_source": "Example",
  "status": "CREATED",
  "ready_at": "2027-01-01T00:00:00Z",
  "picked_up_at": "2027-01-01T00:00:00Z",
  "shipped_at": "2027-01-01T00:00:00Z",
  "delivered_at": "2027-01-01T00:00:00Z",
  "rto_initiated_at": "2027-01-01T00:00:00Z",
  "rto_delivered_at": "2027-01-01T00:00:00Z",
  "cancelled_at": "2027-01-01T00:00:00Z",
  "cancellation_reason": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "shipping_snapshot": "Example",
  "tracking_snapshot": "Example",
  "items": [
    {
      "order_item_id": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "product_sku": "Example",
      "variant_sku": "Example",
      "quantity": 1
    }
  ],
  "tracking_events": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "previous_status": "Example",
      "new_status": "Example",
      "event_source": "INTERNAL",
      "carrier_verified": false,
      "occurred_at": "2027-01-01T00:00:00Z",
      "recorded_at": "2027-01-01T00:00:00Z",
      "reason": "Example",
      "location": "Example",
      "metadata": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/shipments/${encodeURIComponent(ids.shipment_id)}/` })
```

[Module collection](seller_order_management.postman_collection.json)

### marketplace_vendor_shipments_assign_tracking

**POST** `/api/v1/vendor/shipments/{shipment_id}/assign-tracking/` / shipping / IMPLEMENTED_FEATURE_GATED

marketplace vendor shipments assign tracking
JWT OWNER, ACTIVE vendor for writes. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS,PAYMENTS,SHIPPING,FULFILLMENT}_ENABLED. Assign manual provider-neutral carrier_code and AWB pre-dispatch. Always recorded with `tracking_verified=false` and `tracking_source=MANUAL`.

Access OWNER / Bearer JWT / Gates F

Path `shipment_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `AssignTrackingInput`

Inputs `object { carrier_code* string, awb_number* string }`

```json
{
  "carrier_code": "{{carrier_code}}",
  "awb_number": "{{awb_number}}"
}
```


- `200` `VendorShipmentDetail` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { id* uuid, shipment_number* string, suborder_id* uuid, suborder_number* string, order_number* string, warehouse_id* uuid, carrier_code* string, awb_number* string, tracking_verified* boolean, tracking_source* string, status* ShipmentStatusEnum, ready_at* date-time, picked_up_at* date-time, shipped_at* date-time, delivered_at* date-time, rto_initiated_at* date-time, rto_delivered_at* date-time, cancelled_at* date-time, cancellation_reason* string, created_at* date-time, shipping_snapshot* unspecified, tracking_snapshot* unspecified, items* CustomerShipmentItem[], tracking_events* VendorTrackingEvent[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "shipment_number": "Example",
  "suborder_id": "11111111-1111-4111-8111-111111111111",
  "suborder_number": "Example",
  "order_number": "Example",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "carrier_code": "Example",
  "awb_number": "Example",
  "tracking_verified": false,
  "tracking_source": "Example",
  "status": "CREATED",
  "ready_at": "2027-01-01T00:00:00Z",
  "picked_up_at": "2027-01-01T00:00:00Z",
  "shipped_at": "2027-01-01T00:00:00Z",
  "delivered_at": "2027-01-01T00:00:00Z",
  "rto_initiated_at": "2027-01-01T00:00:00Z",
  "rto_delivered_at": "2027-01-01T00:00:00Z",
  "cancelled_at": "2027-01-01T00:00:00Z",
  "cancellation_reason": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "shipping_snapshot": "Example",
  "tracking_snapshot": "Example",
  "items": [
    {
      "order_item_id": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "product_sku": "Example",
      "variant_sku": "Example",
      "quantity": 1
    }
  ],
  "tracking_events": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "previous_status": "Example",
      "new_status": "Example",
      "event_source": "INTERNAL",
      "carrier_verified": false,
      "occurred_at": "2027-01-01T00:00:00Z",
      "recorded_at": "2027-01-01T00:00:00Z",
      "reason": "Example",
      "location": "Example",
      "metadata": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/shipments/${encodeURIComponent(ids.shipment_id)}/assign-tracking/`, data: input })
```

[Module collection](seller_order_management.postman_collection.json)

### marketplace_vendor_shipments_cancel

**POST** `/api/v1/vendor/shipments/{shipment_id}/cancel/` / shipping / IMPLEMENTED_FEATURE_GATED

marketplace vendor shipments cancel
JWT OWNER, ACTIVE vendor for writes. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS,PAYMENTS,SHIPPING,FULFILLMENT}_ENABLED. Idempotently cancel a pre-dispatch (CREATED/READY_TO_SHIP) shipment. Does not restock inventory, refund payments, or cancel the parent order.

Access OWNER / Bearer JWT / Gates F

Path `shipment_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ShipmentCancelInput`

Inputs `object { reason* string }`

```json
{
  "reason": "Packing error prior to dispatch"
}
```


- `200` `VendorShipmentActionResponse` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { shipment* VendorShipmentDetail, fulfillment* ShipmentFulfillmentMetrics }`

Synthetic shape

```json
{
  "shipment": {
    "id": "11111111-1111-4111-8111-111111111111",
    "shipment_number": "Example",
    "suborder_id": "11111111-1111-4111-8111-111111111111",
    "suborder_number": "Example",
    "order_number": "Example",
    "warehouse_id": "11111111-1111-4111-8111-111111111111",
    "carrier_code": "Example",
    "awb_number": "Example",
    "tracking_verified": false,
    "tracking_source": "Example",
    "status": "CREATED",
    "ready_at": "2027-01-01T00:00:00Z",
    "picked_up_at": "2027-01-01T00:00:00Z",
    "shipped_at": "2027-01-01T00:00:00Z",
    "delivered_at": "2027-01-01T00:00:00Z",
    "rto_initiated_at": "2027-01-01T00:00:00Z",
    "rto_delivered_at": "2027-01-01T00:00:00Z",
    "cancelled_at": "2027-01-01T00:00:00Z",
    "cancellation_reason": "Example",
    "created_at": "2027-01-01T00:00:00Z",
    "shipping_snapshot": "Example",
    "tracking_snapshot": "Example",
    "items": [
      {
        "order_item_id": "11111111-1111-4111-8111-111111111111",
        "product_name": "Example",
        "product_sku": "Example",
        "variant_sku": "Example",
        "quantity": 1
      }
    ],
    "tracking_events": [
      {
        "id": "11111111-1111-4111-8111-111111111111",
        "previous_status": "Example",
        "new_status": "Example",
        "event_source": "INTERNAL",
        "carrier_verified": false,
        "occurred_at": "2027-01-01T00:00:00Z",
        "recorded_at": "2027-01-01T00:00:00Z",
        "reason": "Example",
        "location": "Example",
        "metadata": "Example"
      }
    ]
  },
  "fulfillment": {
    "ordered_qty": 1,
    "allocated_qty": 1,
    "remaining_qty": 1,
    "packed_qty": 1,
    "shipped_qty": 1,
    "delivered_qty": 1,
    "rto_qty": 1,
    "is_partially_allocated": false,
    "is_partially_packed": false,
    "is_partially_shipped": false,
    "is_partially_delivered": false,
    "has_rto": false
  }
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/shipments/${encodeURIComponent(ids.shipment_id)}/cancel/`, data: input })
```

[Module collection](seller_order_management.postman_collection.json)

### marketplace_vendor_shipments_ready

**POST** `/api/v1/vendor/shipments/{shipment_id}/ready/` / shipping / IMPLEMENTED_FEATURE_GATED

marketplace vendor shipments ready
JWT OWNER, ACTIVE vendor for writes. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS,PAYMENTS,SHIPPING,FULFILLMENT}_ENABLED. Mark a CREATED shipment READY_TO_SHIP without deducting inventory again.

Access OWNER / Bearer JWT / Gates F

Path `shipment_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ShipmentReadyInput`

Inputs `object { reason string }`

```json
{
  "reason": "Packed and labelled"
}
```


- `200` `VendorShipmentActionResponse` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { shipment* VendorShipmentDetail, fulfillment* ShipmentFulfillmentMetrics }`

Synthetic shape

```json
{
  "shipment": {
    "id": "11111111-1111-4111-8111-111111111111",
    "shipment_number": "Example",
    "suborder_id": "11111111-1111-4111-8111-111111111111",
    "suborder_number": "Example",
    "order_number": "Example",
    "warehouse_id": "11111111-1111-4111-8111-111111111111",
    "carrier_code": "Example",
    "awb_number": "Example",
    "tracking_verified": false,
    "tracking_source": "Example",
    "status": "CREATED",
    "ready_at": "2027-01-01T00:00:00Z",
    "picked_up_at": "2027-01-01T00:00:00Z",
    "shipped_at": "2027-01-01T00:00:00Z",
    "delivered_at": "2027-01-01T00:00:00Z",
    "rto_initiated_at": "2027-01-01T00:00:00Z",
    "rto_delivered_at": "2027-01-01T00:00:00Z",
    "cancelled_at": "2027-01-01T00:00:00Z",
    "cancellation_reason": "Example",
    "created_at": "2027-01-01T00:00:00Z",
    "shipping_snapshot": "Example",
    "tracking_snapshot": "Example",
    "items": [
      {
        "order_item_id": "11111111-1111-4111-8111-111111111111",
        "product_name": "Example",
        "product_sku": "Example",
        "variant_sku": "Example",
        "quantity": 1
      }
    ],
    "tracking_events": [
      {
        "id": "11111111-1111-4111-8111-111111111111",
        "previous_status": "Example",
        "new_status": "Example",
        "event_source": "INTERNAL",
        "carrier_verified": false,
        "occurred_at": "2027-01-01T00:00:00Z",
        "recorded_at": "2027-01-01T00:00:00Z",
        "reason": "Example",
        "location": "Example",
        "metadata": "Example"
      }
    ]
  },
  "fulfillment": {
    "ordered_qty": 1,
    "allocated_qty": 1,
    "remaining_qty": 1,
    "packed_qty": 1,
    "shipped_qty": 1,
    "delivered_qty": 1,
    "rto_qty": 1,
    "is_partially_allocated": false,
    "is_partially_packed": false,
    "is_partially_shipped": false,
    "is_partially_delivered": false,
    "has_rto": false
  }
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/shipments/${encodeURIComponent(ids.shipment_id)}/ready/`, data: input })
```

[Module collection](seller_order_management.postman_collection.json)

### marketplace_vendor_shipments_tracking

**GET** `/api/v1/vendor/shipments/{shipment_id}/tracking/` / shipping / IMPLEMENTED_FEATURE_GATED

marketplace vendor shipments tracking
JWT OWNER, ACTIVE vendor for writes. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS,PAYMENTS,SHIPPING,FULFILLMENT}_ENABLED. Append-only shipment tracking history scoped to the owning vendor.

Access OWNER / Bearer JWT / Gates F

Path `shipment_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `VendorTrackingEvent[]` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { id* uuid, previous_status* string, new_status* string, event_source* ShipmentEventSourceEnum, carrier_verified* boolean, occurred_at* date-time, recorded_at* date-time, reason* string, location* string, metadata* unspecified }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "previous_status": "Example",
    "new_status": "Example",
    "event_source": "INTERNAL",
    "carrier_verified": false,
    "occurred_at": "2027-01-01T00:00:00Z",
    "recorded_at": "2027-01-01T00:00:00Z",
    "reason": "Example",
    "location": "Example",
    "metadata": "Example"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/shipments/${encodeURIComponent(ids.shipment_id)}/tracking/` })
```

[Module collection](seller_order_management.postman_collection.json)

### marketplace_vendor_shipments_transition

**POST** `/api/v1/vendor/shipments/{shipment_id}/transition/` / shipping / IMPLEMENTED_FEATURE_GATED

marketplace vendor shipments transition
JWT OWNER, ACTIVE vendor for writes. Requires MARKETPLACE_{PUBLIC_CATALOG,CART,CHECKOUT,ORDERS,PAYMENTS,SHIPPING,FULFILLMENT}_ENABLED. Apply an allowlisted operational transition. Event source is strictly derived server-side (`MANUAL`). `DELIVERED` fails closed (409 `delivery_evidence_required`) until trusted carrier verification exists.

Access OWNER / Bearer JWT / Gates F

Path `shipment_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ShipmentTransitionInput`

Inputs `object { target_status* ShipmentTransitionInputTargetStatusEnum, reason string, location string, metadata object }`

```json
{
  "target_status": "PICKED_UP",
  "reason": "Handed to courier",
  "location": "Bengaluru Hub"
}
```


- `200` `VendorShipmentActionResponse` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { shipment* VendorShipmentDetail, fulfillment* ShipmentFulfillmentMetrics }`

Synthetic shape

```json
{
  "shipment": {
    "id": "11111111-1111-4111-8111-111111111111",
    "shipment_number": "Example",
    "suborder_id": "11111111-1111-4111-8111-111111111111",
    "suborder_number": "Example",
    "order_number": "Example",
    "warehouse_id": "11111111-1111-4111-8111-111111111111",
    "carrier_code": "Example",
    "awb_number": "Example",
    "tracking_verified": false,
    "tracking_source": "Example",
    "status": "CREATED",
    "ready_at": "2027-01-01T00:00:00Z",
    "picked_up_at": "2027-01-01T00:00:00Z",
    "shipped_at": "2027-01-01T00:00:00Z",
    "delivered_at": "2027-01-01T00:00:00Z",
    "rto_initiated_at": "2027-01-01T00:00:00Z",
    "rto_delivered_at": "2027-01-01T00:00:00Z",
    "cancelled_at": "2027-01-01T00:00:00Z",
    "cancellation_reason": "Example",
    "created_at": "2027-01-01T00:00:00Z",
    "shipping_snapshot": "Example",
    "tracking_snapshot": "Example",
    "items": [
      {
        "order_item_id": "11111111-1111-4111-8111-111111111111",
        "product_name": "Example",
        "product_sku": "Example",
        "variant_sku": "Example",
        "quantity": 1
      }
    ],
    "tracking_events": [
      {
        "id": "11111111-1111-4111-8111-111111111111",
        "previous_status": "Example",
        "new_status": "Example",
        "event_source": "INTERNAL",
        "carrier_verified": false,
        "occurred_at": "2027-01-01T00:00:00Z",
        "recorded_at": "2027-01-01T00:00:00Z",
        "reason": "Example",
        "location": "Example",
        "metadata": "Example"
      }
    ]
  },
  "fulfillment": {
    "ordered_qty": 1,
    "allocated_qty": 1,
    "remaining_qty": 1,
    "packed_qty": 1,
    "shipped_qty": 1,
    "delivered_qty": 1,
    "rto_qty": 1,
    "is_partially_allocated": false,
    "is_partially_packed": false,
    "is_partially_shipped": false,
    "is_partially_delivered": false,
    "has_rto": false
  }
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/shipments/${encodeURIComponent(ids.shipment_id)}/transition/`, data: input })
```

[Module collection](seller_order_management.postman_collection.json)

## store

`app/seller/store/page.js`

### v1_catalog_marketplace_offers_select_create

**POST** `/api/v1/catalog/marketplace/offers/select/` / catalog / IMPLEMENTED_FEATURE_GATED

Validate and resolve a specific customer-selected offer (no cart/stock side effects)


Access Public / No token required / Gates C

Send `application/json` / `CustomerOfferSelect`

Inputs `object { offer_id* uuid, product_id* uuid, variant_id uuid, currency* string, quantity integer }`

```json
{
  "offer_id": "{{offer_id}}",
  "product_id": "{{product_id}}",
  "currency": "{{currency}}"
}
```


- `200` `SelectedCustomerOffer` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, seller* PublicSeller, price* PublicOfferPrice, as_of* date-time, is_price_reservation* boolean, is_customer_purchasable* boolean, stock_availability* PublicStockAvailability }`

Synthetic shape

```json
{
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "seller_sku": "Example",
  "seller": {
    "vendor_id": "11111111-1111-4111-8111-111111111111",
    "store_name": "Example",
    "slug": "Example"
  },
  "price": {
    "offer_price_id": "11111111-1111-4111-8111-111111111111",
    "currency": "Example",
    "quantity": 1,
    "applied_bulk_tier_id": "11111111-1111-4111-8111-111111111111",
    "mrp": "1.00",
    "unit_selling_price": "1.00",
    "unit_base_price": "1.00",
    "unit_tax_amount": "1.00",
    "unit_final_price": "1.00",
    "unit_discount_amount": "1.00",
    "discount_percentage": "1.00",
    "tax_rate_code": "Example",
    "tax_percentage": "1.00",
    "is_tax_inclusive": false,
    "line_base_price": "1.00",
    "line_tax_amount": "1.00",
    "line_final_price": "1.00",
    "line_discount_amount": "1.00"
  },
  "as_of": "2027-01-01T00:00:00Z",
  "is_price_reservation": false,
  "is_customer_purchasable": false,
  "stock_availability": {
    "stock_status": "Example",
    "in_stock": false,
    "available_for_requested_quantity": false
  }
}
```


```js
const { data } = await publicApi.request({ method: "POST", url: `/api/v1/catalog/marketplace/offers/select/`, data: input })
```


### marketplace_products_list

**GET** `/api/v1/catalog/marketplace/products/` / catalog / IMPLEMENTED_FEATURE_GATED

Discover deduplicated master products with eligible marketplace offers
Disabled (404) until MARKETPLACE_PUBLIC_CATALOG_ENABLED is enabled.

Access Public / No token required / Gates C

Query `attributes {"type": "string"}, brand_id {"type": "string", "format": "uuid"}, category_id {"type": "string", "format": "uuid"}, currency* {"type": "string"}, max_price {"type": "string"}, min_price {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, quantity {"type": "integer"}, search {"type": "string"}, sort {"type": "string"}`

No declared request body.

- `200` `CustomerProductPage` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { results* CustomerProductCard[], total_count* integer, page* integer, page_size* integer }`

Synthetic shape

```json
{
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "slug": "Example",
      "sku": "Example",
      "category_id": "11111111-1111-4111-8111-111111111111",
      "category_name": "Example",
      "brand_id": "11111111-1111-4111-8111-111111111111",
      "brand_name": "Example",
      "primary_image_url": "Example",
      "price_summary": {
        "currency": "Example",
        "quantity": 1,
        "min_price": "1.00",
        "max_price": "1.00",
        "eligible_seller_count": 1
      },
      "stock_availability": {
        "stock_status": "Example",
        "in_stock": false,
        "available_for_requested_quantity": false
      }
    }
  ],
  "total_count": 1,
  "page": 1,
  "page_size": 1
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/marketplace/products/`, params })
```


### marketplace_products_detail

**GET** `/api/v1/catalog/marketplace/products/{product_id}/` / catalog / IMPLEMENTED_FEATURE_GATED

Public master product detail with eligible variants and seller offers


Access Public / No token required / Gates C

Path `product_id* {"type": "string", "format": "uuid"}`

Query `currency* {"type": "string"}, quantity {"type": "integer"}, variant_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `CustomerProductDetail` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { id* uuid, name* string, slug* string, sku* string, description* string, attributes* unspecified, category* object, brand* object, images* PublicImage[], variants* CustomerVariant[], offers* CustomerOffer[], price_summary* ProductPriceSummary, is_customer_purchasable* boolean, stock_availability* PublicStockAvailability }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "sku": "Example",
  "description": "Example",
  "attributes": "Example",
  "category": {},
  "brand": {},
  "images": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "url": "Example",
      "alt_text": "Example",
      "is_primary": false,
      "display_order": 1,
      "variant_id": "11111111-1111-4111-8111-111111111111"
    }
  ],
  "variants": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "sku": "Example",
      "attributes": "Example",
      "display_order": 1,
      "price_summary": {
        "currency": "Example",
        "quantity": 1,
        "min_price": "1.00",
        "max_price": "1.00",
        "eligible_seller_count": 1
      },
      "images": [
        {
          "id": "11111111-1111-4111-8111-111111111111",
          "url": "Example",
          "alt_text": "Example",
          "is_primary": false,
          "display_order": 1,
          "variant_id": "11111111-1111-4111-8111-111111111111"
        }
      ],
      "stock_availability": {
        "stock_status": "Example",
        "in_stock": false,
        "available_for_requested_quantity": false
      }
    }
  ],
  "offers": [
    {
      "offer_id": "11111111-1111-4111-8111-111111111111",
      "product_id": "11111111-1111-4111-8111-111111111111",
      "variant_id": "11111111-1111-4111-8111-111111111111",
      "seller_sku": "Example",
      "seller": {
        "vendor_id": "11111111-1111-4111-8111-111111111111",
        "store_name": "Example",
        "slug": "Example"
      },
      "price": {
        "offer_price_id": "11111111-1111-4111-8111-111111111111",
        "currency": "Example",
        "quantity": 1,
        "applied_bulk_tier_id": "11111111-1111-4111-8111-111111111111",
        "mrp": "1.00",
        "unit_selling_price": "1.00",
        "unit_base_price": "1.00",
        "unit_tax_amount": "1.00",
        "unit_final_price": "1.00",
        "unit_discount_amount": "1.00",
        "discount_percentage": "1.00",
        "tax_rate_code": "Example",
        "tax_percentage": "1.00",
        "is_tax_inclusive": false,
        "line_base_price": "1.00",
        "line_tax_amount": "1.00",
        "line_final_price": "1.00",
        "line_discount_amount": "1.00"
      },
      "is_catalog_eligible": false,
      "is_customer_purchasable": false,
      "stock_availability": {
        "stock_status": "Example",
        "in_stock": false,
        "available_for_requested_quantity": false
      }
    }
  ],
  "price_summary": {
    "currency": "Example",
    "quantity": 1,
    "min_price": "1.00",
    "max_price": "1.00",
    "eligible_seller_count": 1
  },
  "is_customer_purchasable": false,
  "stock_availability": {
    "stock_status": "Example",
    "in_stock": false,
    "available_for_requested_quantity": false
  }
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/marketplace/products/${encodeURIComponent(ids.product_id)}/`, params })
```


### v1_catalog_marketplace_products_offers_list

**GET** `/api/v1/catalog/marketplace/products/{product_id}/offers/` / catalog / IMPLEMENTED_FEATURE_GATED

List eligible seller offers for a product or exact variant


Access Public / No token required / Gates C

Path `product_id* {"type": "string", "format": "uuid"}`

Query `currency* {"type": "string"}, quantity {"type": "integer"}, variant_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `CustomerOffer[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, seller* PublicSeller, price* PublicOfferPrice, is_catalog_eligible* boolean, is_customer_purchasable* boolean, stock_availability* PublicStockAvailability }`

Synthetic shape

```json
[
  {
    "offer_id": "11111111-1111-4111-8111-111111111111",
    "product_id": "11111111-1111-4111-8111-111111111111",
    "variant_id": "11111111-1111-4111-8111-111111111111",
    "seller_sku": "Example",
    "seller": {
      "vendor_id": "11111111-1111-4111-8111-111111111111",
      "store_name": "Example",
      "slug": "Example"
    },
    "price": {
      "offer_price_id": "11111111-1111-4111-8111-111111111111",
      "currency": "Example",
      "quantity": 1,
      "applied_bulk_tier_id": "11111111-1111-4111-8111-111111111111",
      "mrp": "1.00",
      "unit_selling_price": "1.00",
      "unit_base_price": "1.00",
      "unit_tax_amount": "1.00",
      "unit_final_price": "1.00",
      "unit_discount_amount": "1.00",
      "discount_percentage": "1.00",
      "tax_rate_code": "Example",
      "tax_percentage": "1.00",
      "is_tax_inclusive": false,
      "line_base_price": "1.00",
      "line_tax_amount": "1.00",
      "line_final_price": "1.00",
      "line_discount_amount": "1.00"
    },
    "is_catalog_eligible": false,
    "is_customer_purchasable": false,
    "stock_availability": {
      "stock_status": "Example",
      "in_stock": false,
      "available_for_requested_quantity": false
    }
  }
]
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/marketplace/products/${encodeURIComponent(ids.product_id)}/offers/`, params })
```


### marketplace_reviews_product_summary

**GET** `/api/v1/catalog/marketplace/products/{product_id}/rating-summary/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews product summary
Requires MARKETPLACE_REVIEWS_ENABLED. Requires MARKETPLACE_PUBLIC_CATALOG_ENABLED. Only published reviews of currently eligible offers. Optional variant restriction. No seller reply publication.

Access Public / No token required / Gates V + C

Path `product_id* {"type": "string", "format": "uuid"}`

Query `currency* {"type": "string", "maxLength": 3, "minLength": 3}, offer_id {"type": "string", "format": "uuid"}, variant_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `ProductRatingSummary` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { total_reviews* integer, average_rating* decimal, distribution* RatingBand[] }`

Synthetic shape

```json
{
  "total_reviews": 1,
  "average_rating": "1.00",
  "distribution": [
    {
      "rating": 1,
      "count": 1,
      "percentage": "1.00"
    }
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/marketplace/products/${encodeURIComponent(ids.product_id)}/rating-summary/`, params })
```

[Module collection](seller_reviews.postman_collection.json)

### marketplace_public_store_profile

**GET** `/api/v1/catalog/marketplace/stores/{slug}/` / vendors / IMPLEMENTED_FEATURE_GATED

Get public vendor store profile
Returns strictly approved public storefront fields and eligible logo/banner metadata for ACTIVE vendors. Requires MARKETPLACE_PUBLIC_CATALOG_ENABLED=true (returns 404 when disabled). Never exposes private account avatars or documents.

Access Public / No token required / Gates C

Path `slug* {"type": "string"}`

No declared request body.

- `200` `PublicVendorStoreProfile` 

- `404` `StoreProfileError` Disabled or store not found

Bind `object { store_name* string, slug* string, store_description* string, logo_url* string, banner_url* string, logo* PublicStoreMediaItem, banner* PublicStoreMediaItem, public_email* string, public_phone* string, website_url* string, public_address* unspecified, social_links* unspecified, is_verified* boolean }`

Synthetic shape

```json
{
  "store_name": "Example",
  "slug": "Example",
  "store_description": "Example",
  "logo_url": "Example",
  "banner_url": "Example",
  "logo": {
    "url": "Example",
    "available": false,
    "content_type": "Example",
    "width": 1,
    "height": 1
  },
  "banner": {
    "url": "Example",
    "available": false,
    "content_type": "Example",
    "width": 1,
    "height": 1
  },
  "public_email": "Example",
  "public_phone": "Example",
  "website_url": "Example",
  "public_address": "Example",
  "social_links": "Example",
  "is_verified": false
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/marketplace/stores/${encodeURIComponent(ids.slug)}/` })
```

[Module collection](seller_store_profile.postman_collection.json)

### marketplace_public_store_banner

**GET** `/api/v1/catalog/marketplace/stores/{slug}/banner/` / vendors / IMPLEMENTED_NOT_DEPLOYED

Stream active vendor's eligible storefront banner


Access Public / No token required / Gates C

Path `slug* {"type": "string"}`

No declared request body.

- `200` `no declared schema` Sanitized storefront banner image

- `404` `StoreProfileError` 

- `503` `StoreProfileError` 

```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/marketplace/stores/${encodeURIComponent(ids.slug)}/banner/` })
```

[Module collection](seller_store_profile.postman_collection.json)

### marketplace_public_store_logo

**GET** `/api/v1/catalog/marketplace/stores/{slug}/logo/` / vendors / IMPLEMENTED_NOT_DEPLOYED

Stream active vendor's eligible storefront logo


Access Public / No token required / Gates C

Path `slug* {"type": "string"}`

No declared request body.

- `200` `no declared schema` Sanitized storefront logo image

- `404` `StoreProfileError` 

- `503` `StoreProfileError` 

```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/marketplace/stores/${encodeURIComponent(ids.slug)}/logo/` })
```

[Module collection](seller_store_profile.postman_collection.json)

### vendor_store_profile_retrieve

**GET** `/api/v1/vendor/store-profile/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Get authenticated vendor store profile
Returns the seller-safe storefront profile, KYC verification boolean, media slot metadata & runtime capabilities, and server-derived allowed_actions. Active vendor OWNER only (STAFF denied).

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `VendorStoreProfile` 

- `401` `StoreProfileError` Authentication required

- `403` `StoreProfileError` Active vendor OWNER required

- `404` `StoreProfileError` Vendor not found

Bind `object { id* uuid, store_name* string, slug* string, store_description* string, public_email* string, public_phone* string, website_url* string, public_address* unspecified, social_links* unspecified, status* string, kyc_verified* boolean, is_publicly_visible* boolean, media* StoreProfileMedia, allowed_actions* string[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "store_name": "Example",
  "slug": "Example",
  "store_description": "Example",
  "public_email": "Example",
  "public_phone": "Example",
  "website_url": "Example",
  "public_address": "Example",
  "social_links": "Example",
  "status": "Example",
  "kyc_verified": false,
  "is_publicly_visible": false,
  "media": {
    "logo_url": "Example",
    "banner_url": "Example",
    "logo_upload_enabled": false,
    "banner_upload_enabled": false,
    "unavailable_reason": "Example",
    "logo": {
      "asset_id": "11111111-1111-4111-8111-111111111111",
      "url": "Example",
      "has_media": false,
      "processing_status": "Example",
      "availability_status": "Example",
      "content_type": "Example",
      "width": 1,
      "height": 1,
      "byte_size": 1,
      "updated_at": "2027-01-01T00:00:00Z",
      "upload_enabled": false,
      "replace_enabled": false,
      "remove_enabled": false,
      "allowed_actions": [
        "Example"
      ],
      "unavailable_reason": "Example",
      "infrastructure_blockers": [
        "Example"
      ],
      "allowed_content_types": [
        "Example"
      ],
      "max_bytes": 1,
      "max_width": 1,
      "max_height": 1,
      "max_pixels": 1
    },
    "banner": {
      "asset_id": "11111111-1111-4111-8111-111111111111",
      "url": "Example",
      "has_media": false,
      "processing_status": "Example",
      "availability_status": "Example",
      "content_type": "Example",
      "width": 1,
      "height": 1,
      "byte_size": 1,
      "updated_at": "2027-01-01T00:00:00Z",
      "upload_enabled": false,
      "replace_enabled": false,
      "remove_enabled": false,
      "allowed_actions": [
        "Example"
      ],
      "unavailable_reason": "Example",
      "infrastructure_blockers": [
        "Example"
      ],
      "allowed_content_types": [
        "Example"
      ],
      "max_bytes": 1,
      "max_width": 1,
      "max_height": 1,
      "max_pixels": 1
    }
  },
  "allowed_actions": [
    "Example"
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/store-profile/` })
```

[Module collection](seller_store_profile.postman_collection.json)

### vendor_store_profile_partial_update

**PATCH** `/api/v1/vendor/store-profile/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Update editable vendor store profile fields
OWNER-only. Accepts only store_name, store_description, public_email, public_phone, website_url (HTTPS only), public_address, and social_links (approved HTTPS domains: facebook, instagram, linkedin, youtube, x). Protected fields (slug, commission_rate, status, vendor_id, legal/KYC/bank/RBAC/media fields) are rejected with 400. Suspended vendors receive 403; closed vendors receive 409. Logs STORE_PROFILE_UPDATED in VendorStatusHistory.

Access OWNER / Bearer JWT / Gates -

Send `application/json` / `PatchedVendorStoreProfileUpdate`

Inputs `object { store_name string, store_description string, public_email unspecified, public_phone string, website_url string, public_address PublicAddressInput, social_links SocialLinksInput }`

```json
{
  "store_name": "MindManthan Crafts Studio",
  "store_description": "Handmade home goods.",
  "public_email": "hello@example.invalid",
  "public_phone": "+91 9876543210",
  "website_url": "https://example.com",
  "public_address": {
    "city": "Bengaluru",
    "state": "Karnataka",
    "postal_code": "560001",
    "country": "IN"
  },
  "social_links": {
    "instagram": "https://instagram.com/example"
  }
}
```


- `200` `VendorStoreProfile` 

- `400` `StoreProfileError` Validation error or protected field

- `401` `StoreProfileError` Authentication required

- `403` `StoreProfileError` OWNER required or suspended vendor

- `409` `StoreProfileError` Closed vendor or conflict

Bind `object { id* uuid, store_name* string, slug* string, store_description* string, public_email* string, public_phone* string, website_url* string, public_address* unspecified, social_links* unspecified, status* string, kyc_verified* boolean, is_publicly_visible* boolean, media* StoreProfileMedia, allowed_actions* string[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "store_name": "Example",
  "slug": "Example",
  "store_description": "Example",
  "public_email": "Example",
  "public_phone": "Example",
  "website_url": "Example",
  "public_address": "Example",
  "social_links": "Example",
  "status": "Example",
  "kyc_verified": false,
  "is_publicly_visible": false,
  "media": {
    "logo_url": "Example",
    "banner_url": "Example",
    "logo_upload_enabled": false,
    "banner_upload_enabled": false,
    "unavailable_reason": "Example",
    "logo": {
      "asset_id": "11111111-1111-4111-8111-111111111111",
      "url": "Example",
      "has_media": false,
      "processing_status": "Example",
      "availability_status": "Example",
      "content_type": "Example",
      "width": 1,
      "height": 1,
      "byte_size": 1,
      "updated_at": "2027-01-01T00:00:00Z",
      "upload_enabled": false,
      "replace_enabled": false,
      "remove_enabled": false,
      "allowed_actions": [
        "Example"
      ],
      "unavailable_reason": "Example",
      "infrastructure_blockers": [
        "Example"
      ],
      "allowed_content_types": [
        "Example"
      ],
      "max_bytes": 1,
      "max_width": 1,
      "max_height": 1,
      "max_pixels": 1
    },
    "banner": {
      "asset_id": "11111111-1111-4111-8111-111111111111",
      "url": "Example",
      "has_media": false,
      "processing_status": "Example",
      "availability_status": "Example",
      "content_type": "Example",
      "width": 1,
      "height": 1,
      "byte_size": 1,
      "updated_at": "2027-01-01T00:00:00Z",
      "upload_enabled": false,
      "replace_enabled": false,
      "remove_enabled": false,
      "allowed_actions": [
        "Example"
      ],
      "unavailable_reason": "Example",
      "infrastructure_blockers": [
        "Example"
      ],
      "allowed_content_types": [
        "Example"
      ],
      "max_bytes": 1,
      "max_width": 1,
      "max_height": 1,
      "max_pixels": 1
    }
  },
  "allowed_actions": [
    "Example"
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/vendor/store-profile/`, data: input })
```

[Module collection](seller_store_profile.postman_collection.json)

### vendor_store_banner_retrieve

**GET** `/api/v1/vendor/store-profile/banner/` / vendors / IMPLEMENTED_NOT_DEPLOYED

Get vendor store banner metadata and capabilities
OWNER-only vendor store banner metadata, upload/replace, and removal (SPA-12F).

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `StoreMediaSlot` 

- `400` `StoreProfileError` 

- `401` `StoreProfileError` 

- `403` `StoreProfileError` 

Bind `object { asset_id* uuid, url* string, has_media* boolean, processing_status* string, availability_status* string, content_type* string, width* integer, height* integer, byte_size* integer, updated_at* date-time, upload_enabled* boolean, replace_enabled* boolean, remove_enabled* boolean, allowed_actions* string[], unavailable_reason* string, infrastructure_blockers* string[], allowed_content_types* string[], max_bytes* integer, max_width* integer, max_height* integer, max_pixels* integer }`

Synthetic shape

```json
{
  "asset_id": "11111111-1111-4111-8111-111111111111",
  "url": "Example",
  "has_media": false,
  "processing_status": "Example",
  "availability_status": "Example",
  "content_type": "Example",
  "width": 1,
  "height": 1,
  "byte_size": 1,
  "updated_at": "2027-01-01T00:00:00Z",
  "upload_enabled": false,
  "replace_enabled": false,
  "remove_enabled": false,
  "allowed_actions": [
    "Example"
  ],
  "unavailable_reason": "Example",
  "infrastructure_blockers": [
    "Example"
  ],
  "allowed_content_types": [
    "Example"
  ],
  "max_bytes": 1,
  "max_width": 1,
  "max_height": 1,
  "max_pixels": 1
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/store-profile/banner/` })
```

[Module collection](seller_store_profile.postman_collection.json)

### vendor_store_banner_upload

**POST** `/api/v1/vendor/store-profile/banner/` / vendors / IMPLEMENTED_NOT_DEPLOYED

Upload or replace vendor store banner
OWNER-only vendor store banner metadata, upload/replace, and removal (SPA-12F).

Access OWNER / Bearer JWT / Gates -

Send `multipart/form-data` / `StoreMediaUpload`

Inputs `object { file* uri }`
FormData `file file`

- `200` `StoreMediaSlot` 

- `400` `StoreProfileError` 

- `401` `StoreProfileError` 

- `403` `StoreProfileError` 

- `409` `StoreProfileError` 

- `413` `StoreProfileError` 

- `415` `StoreProfileError` 

- `422` `StoreProfileError` 

- `503` `StoreProfileError` 

Bind `object { asset_id* uuid, url* string, has_media* boolean, processing_status* string, availability_status* string, content_type* string, width* integer, height* integer, byte_size* integer, updated_at* date-time, upload_enabled* boolean, replace_enabled* boolean, remove_enabled* boolean, allowed_actions* string[], unavailable_reason* string, infrastructure_blockers* string[], allowed_content_types* string[], max_bytes* integer, max_width* integer, max_height* integer, max_pixels* integer }`

Synthetic shape

```json
{
  "asset_id": "11111111-1111-4111-8111-111111111111",
  "url": "Example",
  "has_media": false,
  "processing_status": "Example",
  "availability_status": "Example",
  "content_type": "Example",
  "width": 1,
  "height": 1,
  "byte_size": 1,
  "updated_at": "2027-01-01T00:00:00Z",
  "upload_enabled": false,
  "replace_enabled": false,
  "remove_enabled": false,
  "allowed_actions": [
    "Example"
  ],
  "unavailable_reason": "Example",
  "infrastructure_blockers": [
    "Example"
  ],
  "allowed_content_types": [
    "Example"
  ],
  "max_bytes": 1,
  "max_width": 1,
  "max_height": 1,
  "max_pixels": 1
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/store-profile/banner/`, data: input })
```

[Module collection](seller_store_profile.postman_collection.json)

### vendor_store_banner_delete

**DELETE** `/api/v1/vendor/store-profile/banner/` / vendors / IMPLEMENTED_NOT_DEPLOYED

Remove active vendor store banner association
OWNER-only vendor store banner metadata, upload/replace, and removal (SPA-12F).

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `StoreMediaSlot` 

- `401` `StoreProfileError` 

- `403` `StoreProfileError` 

- `409` `StoreProfileError` 

Bind `object { asset_id* uuid, url* string, has_media* boolean, processing_status* string, availability_status* string, content_type* string, width* integer, height* integer, byte_size* integer, updated_at* date-time, upload_enabled* boolean, replace_enabled* boolean, remove_enabled* boolean, allowed_actions* string[], unavailable_reason* string, infrastructure_blockers* string[], allowed_content_types* string[], max_bytes* integer, max_width* integer, max_height* integer, max_pixels* integer }`

Synthetic shape

```json
{
  "asset_id": "11111111-1111-4111-8111-111111111111",
  "url": "Example",
  "has_media": false,
  "processing_status": "Example",
  "availability_status": "Example",
  "content_type": "Example",
  "width": 1,
  "height": 1,
  "byte_size": 1,
  "updated_at": "2027-01-01T00:00:00Z",
  "upload_enabled": false,
  "replace_enabled": false,
  "remove_enabled": false,
  "allowed_actions": [
    "Example"
  ],
  "unavailable_reason": "Example",
  "infrastructure_blockers": [
    "Example"
  ],
  "allowed_content_types": [
    "Example"
  ],
  "max_bytes": 1,
  "max_width": 1,
  "max_height": 1,
  "max_pixels": 1
}
```


```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/vendor/store-profile/banner/` })
```

[Module collection](seller_store_profile.postman_collection.json)

### vendor_store_banner_content

**GET** `/api/v1/vendor/store-profile/banner/content/` / vendors / IMPLEMENTED_NOT_DEPLOYED

Stream authenticated vendor's store banner


Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `no declared schema` Sanitized image stream

- `401` `StoreProfileError` 

- `403` `StoreProfileError` 

- `404` `StoreProfileError` 

- `503` `StoreProfileError` 

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/store-profile/banner/content/` })
```

[Module collection](seller_store_profile.postman_collection.json)

### vendor_store_logo_retrieve

**GET** `/api/v1/vendor/store-profile/logo/` / vendors / IMPLEMENTED_NOT_DEPLOYED

Get vendor store logo metadata and capabilities
OWNER-only vendor store logo metadata, upload/replace, and removal (SPA-12F).

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `StoreMediaSlot` 

- `400` `StoreProfileError` 

- `401` `StoreProfileError` 

- `403` `StoreProfileError` 

Bind `object { asset_id* uuid, url* string, has_media* boolean, processing_status* string, availability_status* string, content_type* string, width* integer, height* integer, byte_size* integer, updated_at* date-time, upload_enabled* boolean, replace_enabled* boolean, remove_enabled* boolean, allowed_actions* string[], unavailable_reason* string, infrastructure_blockers* string[], allowed_content_types* string[], max_bytes* integer, max_width* integer, max_height* integer, max_pixels* integer }`

Synthetic shape

```json
{
  "asset_id": "11111111-1111-4111-8111-111111111111",
  "url": "Example",
  "has_media": false,
  "processing_status": "Example",
  "availability_status": "Example",
  "content_type": "Example",
  "width": 1,
  "height": 1,
  "byte_size": 1,
  "updated_at": "2027-01-01T00:00:00Z",
  "upload_enabled": false,
  "replace_enabled": false,
  "remove_enabled": false,
  "allowed_actions": [
    "Example"
  ],
  "unavailable_reason": "Example",
  "infrastructure_blockers": [
    "Example"
  ],
  "allowed_content_types": [
    "Example"
  ],
  "max_bytes": 1,
  "max_width": 1,
  "max_height": 1,
  "max_pixels": 1
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/store-profile/logo/` })
```

[Module collection](seller_store_profile.postman_collection.json)

### vendor_store_logo_upload

**POST** `/api/v1/vendor/store-profile/logo/` / vendors / IMPLEMENTED_NOT_DEPLOYED

Upload or replace vendor store logo
OWNER-only vendor store logo metadata, upload/replace, and removal (SPA-12F).

Access OWNER / Bearer JWT / Gates -

Send `multipart/form-data` / `StoreMediaUpload`

Inputs `object { file* uri }`
FormData `file file`

- `200` `StoreMediaSlot` 

- `400` `StoreProfileError` 

- `401` `StoreProfileError` 

- `403` `StoreProfileError` 

- `409` `StoreProfileError` 

- `413` `StoreProfileError` 

- `415` `StoreProfileError` 

- `422` `StoreProfileError` 

- `503` `StoreProfileError` 

Bind `object { asset_id* uuid, url* string, has_media* boolean, processing_status* string, availability_status* string, content_type* string, width* integer, height* integer, byte_size* integer, updated_at* date-time, upload_enabled* boolean, replace_enabled* boolean, remove_enabled* boolean, allowed_actions* string[], unavailable_reason* string, infrastructure_blockers* string[], allowed_content_types* string[], max_bytes* integer, max_width* integer, max_height* integer, max_pixels* integer }`

Synthetic shape

```json
{
  "asset_id": "11111111-1111-4111-8111-111111111111",
  "url": "Example",
  "has_media": false,
  "processing_status": "Example",
  "availability_status": "Example",
  "content_type": "Example",
  "width": 1,
  "height": 1,
  "byte_size": 1,
  "updated_at": "2027-01-01T00:00:00Z",
  "upload_enabled": false,
  "replace_enabled": false,
  "remove_enabled": false,
  "allowed_actions": [
    "Example"
  ],
  "unavailable_reason": "Example",
  "infrastructure_blockers": [
    "Example"
  ],
  "allowed_content_types": [
    "Example"
  ],
  "max_bytes": 1,
  "max_width": 1,
  "max_height": 1,
  "max_pixels": 1
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/vendor/store-profile/logo/`, data: input })
```

[Module collection](seller_store_profile.postman_collection.json)

### vendor_store_logo_delete

**DELETE** `/api/v1/vendor/store-profile/logo/` / vendors / IMPLEMENTED_NOT_DEPLOYED

Remove active vendor store logo association
OWNER-only vendor store logo metadata, upload/replace, and removal (SPA-12F).

Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `StoreMediaSlot` 

- `401` `StoreProfileError` 

- `403` `StoreProfileError` 

- `409` `StoreProfileError` 

Bind `object { asset_id* uuid, url* string, has_media* boolean, processing_status* string, availability_status* string, content_type* string, width* integer, height* integer, byte_size* integer, updated_at* date-time, upload_enabled* boolean, replace_enabled* boolean, remove_enabled* boolean, allowed_actions* string[], unavailable_reason* string, infrastructure_blockers* string[], allowed_content_types* string[], max_bytes* integer, max_width* integer, max_height* integer, max_pixels* integer }`

Synthetic shape

```json
{
  "asset_id": "11111111-1111-4111-8111-111111111111",
  "url": "Example",
  "has_media": false,
  "processing_status": "Example",
  "availability_status": "Example",
  "content_type": "Example",
  "width": 1,
  "height": 1,
  "byte_size": 1,
  "updated_at": "2027-01-01T00:00:00Z",
  "upload_enabled": false,
  "replace_enabled": false,
  "remove_enabled": false,
  "allowed_actions": [
    "Example"
  ],
  "unavailable_reason": "Example",
  "infrastructure_blockers": [
    "Example"
  ],
  "allowed_content_types": [
    "Example"
  ],
  "max_bytes": 1,
  "max_width": 1,
  "max_height": 1,
  "max_pixels": 1
}
```


```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/vendor/store-profile/logo/` })
```

[Module collection](seller_store_profile.postman_collection.json)

### vendor_store_logo_content

**GET** `/api/v1/vendor/store-profile/logo/content/` / vendors / IMPLEMENTED_NOT_DEPLOYED

Stream authenticated vendor's store logo


Access OWNER / Bearer JWT / Gates -

No declared request body.

- `200` `no declared schema` Sanitized image stream

- `401` `StoreProfileError` 

- `403` `StoreProfileError` 

- `404` `StoreProfileError` 

- `503` `StoreProfileError` 

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/vendor/store-profile/logo/content/` })
```

[Module collection](seller_store_profile.postman_collection.json)
