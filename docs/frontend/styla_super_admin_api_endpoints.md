# Admin page contracts

[Page decisions](styla_page_wise_api_mapping.md) / [Authentication and Axios](styla_authentication_guide.md) / [Gates and limits](styla_feature_flag_matrix.md) / [Schemas](../../backend/schema.yml)

These are proposed bindings. Access and gates apply together. A star marks required fields. Omitted search, sort and paging keys have no documented support. Bind response fields by name, arrays or results to rows and detail fields to controls. Exclude readOnly fields from writes. Follow allowed_actions where present and reload after changes. Supply input from the Postman template, params for query fields, headers where specified and ids for path values. Status codes reflect OpenAPI declarations. See the access guide for common additional failures. Named types refer to components.schemas in schema.yml for nested fields, enums, limits and nullability. Synthetic shapes illustrate types only.

## coupons

`app/admin/coupons/page.js`

### marketplace_admin_coupons_list

**GET** `/api/v1/admin/promotions/marketplace/coupons/` / promotions / FRONTEND_VERIFICATION_REQUIRED

marketplace admin coupons list
Gate-independent administrative coupon list (requires `promotions.marketplace.view`).

Access Marketplace / promotions.marketplace.view / Bearer JWT / Gates -

Query `code {"type": "string"}, currency {"type": "string"}, discount_type {"type": "string", "enum": ["FIXED_AMOUNT", "FREE_SHIPPING", "PERCENTAGE"]}, effective_status {"type": "string", "enum": ["ACTIVE", "EXPIRED", "INACTIVE", "SCHEDULED"]}, expired {"type": "boolean"}, funding_source {"type": "string", "enum": ["PLATFORM", "VENDOR"]}, is_active {"type": "boolean"}, ordering {"type": "string", "enum": ["-code", "-created_at", "-discount_value", "-ends_at", "-starts_at", "code", "created_at", "discount_value", "ends_at", "starts_at"]}, owner_type {"type": "string", "enum": ["PLATFORM", "VENDOR"]}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}, valid_from {"type": "string", "format": "date"}, valid_to {"type": "string", "format": "date"}, vendor_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminCouponList` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* AdminCoupon[] }`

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
      "updated_at": "2027-01-01T00:00:00Z",
      "vendor_id": "11111111-1111-4111-8111-111111111111",
      "created_by_id": 1
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/promotions/marketplace/coupons/`, params })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### marketplace_admin_coupons_create

**POST** `/api/v1/admin/promotions/marketplace/coupons/` / promotions / FRONTEND_VERIFICATION_REQUIRED

marketplace admin coupons create
Create a platform or vendor coupon (requires `promotions.marketplace.manage`). Blocks vendor-funded platform promotions.

Access Marketplace / promotions.marketplace.manage / Bearer JWT / Gates -

Send `application/json` / `AdminCouponCreateInput`

Inputs `object { code* string, name* string, description string, discount_type* DiscountTypeEnum, discount_value* decimal, currency string, min_purchase_amount decimal, max_discount_amount decimal, starts_at* date-time, ends_at date-time, is_active boolean, global_usage_limit integer, per_customer_usage_limit integer, first_order_only boolean, target_product_ids uuid[], target_category_ids uuid[], owner_type PromotionOwnerTypeEnum, funding_source unspecified, vendor_id uuid }`

```json
{
  "code": "{{code}}",
  "name": "Example",
  "discount_type": "PERCENTAGE",
  "discount_value": "{{discount_value}}",
  "starts_at": "{{starts_at}}"
}
```


- `201` `AdminCoupon` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { id* uuid, code* string, name* string, description* string, owner_type* PromotionOwnerTypeEnum, funding_source* PromotionOwnerTypeEnum, discount_type* DiscountTypeEnum, discount_value* decimal, currency* string, min_purchase_amount* decimal, max_discount_amount* decimal, starts_at* date-time, ends_at* date-time, is_active* boolean, effective_status* EffectiveStatusEnum, allowed_actions* string[], global_usage_limit* integer, per_customer_usage_limit* integer, first_order_only* boolean, target_product_ids* uuid[], target_category_ids* uuid[], created_at* date-time, updated_at* date-time, vendor_id* uuid, created_by_id* integer }`

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/promotions/marketplace/coupons/`, data: input })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### marketplace_admin_coupons_retrieve

**GET** `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/` / promotions / FRONTEND_VERIFICATION_REQUIRED

marketplace admin coupons retrieve
Retrieve coupon details (requires `promotions.marketplace.view`).

Access Marketplace / promotions.marketplace.view / Bearer JWT / Gates -

Path `coupon_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminCoupon` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { id* uuid, code* string, name* string, description* string, owner_type* PromotionOwnerTypeEnum, funding_source* PromotionOwnerTypeEnum, discount_type* DiscountTypeEnum, discount_value* decimal, currency* string, min_purchase_amount* decimal, max_discount_amount* decimal, starts_at* date-time, ends_at* date-time, is_active* boolean, effective_status* EffectiveStatusEnum, allowed_actions* string[], global_usage_limit* integer, per_customer_usage_limit* integer, first_order_only* boolean, target_product_ids* uuid[], target_category_ids* uuid[], created_at* date-time, updated_at* date-time, vendor_id* uuid, created_by_id* integer }`

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/promotions/marketplace/coupons/${encodeURIComponent(ids.coupon_id)}/` })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### marketplace_admin_coupons_partial_update

**PATCH** `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/` / promotions / FRONTEND_VERIFICATION_REQUIRED

marketplace admin coupons partial update
Update allowed fields on a coupon (requires `promotions.marketplace.manage`).

Access Marketplace / promotions.marketplace.manage / Bearer JWT / Gates -

Path `coupon_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedCouponUpdateInput`

Inputs `object { name string, description string, discount_value decimal, min_purchase_amount decimal, max_discount_amount decimal, starts_at date-time, ends_at date-time, global_usage_limit integer, per_customer_usage_limit integer, first_order_only boolean }`

```json
{
  "name": "Example"
}
```


- `200` `AdminCoupon` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { id* uuid, code* string, name* string, description* string, owner_type* PromotionOwnerTypeEnum, funding_source* PromotionOwnerTypeEnum, discount_type* DiscountTypeEnum, discount_value* decimal, currency* string, min_purchase_amount* decimal, max_discount_amount* decimal, starts_at* date-time, ends_at* date-time, is_active* boolean, effective_status* EffectiveStatusEnum, allowed_actions* string[], global_usage_limit* integer, per_customer_usage_limit* integer, first_order_only* boolean, target_product_ids* uuid[], target_category_ids* uuid[], created_at* date-time, updated_at* date-time, vendor_id* uuid, created_by_id* integer }`

```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/admin/promotions/marketplace/coupons/${encodeURIComponent(ids.coupon_id)}/`, data: input })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### marketplace_admin_coupons_activate

**POST** `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/activate/` / promotions / FRONTEND_VERIFICATION_REQUIRED

marketplace admin coupons activate
Activate a coupon (requires `promotions.marketplace.manage`).

Access Marketplace / promotions.marketplace.manage / Bearer JWT / Gates -

Path `coupon_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminCoupon` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { id* uuid, code* string, name* string, description* string, owner_type* PromotionOwnerTypeEnum, funding_source* PromotionOwnerTypeEnum, discount_type* DiscountTypeEnum, discount_value* decimal, currency* string, min_purchase_amount* decimal, max_discount_amount* decimal, starts_at* date-time, ends_at* date-time, is_active* boolean, effective_status* EffectiveStatusEnum, allowed_actions* string[], global_usage_limit* integer, per_customer_usage_limit* integer, first_order_only* boolean, target_product_ids* uuid[], target_category_ids* uuid[], created_at* date-time, updated_at* date-time, vendor_id* uuid, created_by_id* integer }`

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/promotions/marketplace/coupons/${encodeURIComponent(ids.coupon_id)}/activate/` })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### marketplace_admin_coupons_deactivate

**POST** `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/deactivate/` / promotions / FRONTEND_VERIFICATION_REQUIRED

marketplace admin coupons deactivate
Deactivate a coupon (requires `promotions.marketplace.manage`).

Access Marketplace / promotions.marketplace.manage / Bearer JWT / Gates -

Path `coupon_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminCoupon` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { id* uuid, code* string, name* string, description* string, owner_type* PromotionOwnerTypeEnum, funding_source* PromotionOwnerTypeEnum, discount_type* DiscountTypeEnum, discount_value* decimal, currency* string, min_purchase_amount* decimal, max_discount_amount* decimal, starts_at* date-time, ends_at* date-time, is_active* boolean, effective_status* EffectiveStatusEnum, allowed_actions* string[], global_usage_limit* integer, per_customer_usage_limit* integer, first_order_only* boolean, target_product_ids* uuid[], target_category_ids* uuid[], created_at* date-time, updated_at* date-time, vendor_id* uuid, created_by_id* integer }`

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/promotions/marketplace/coupons/${encodeURIComponent(ids.coupon_id)}/deactivate/` })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### marketplace_admin_coupon_redemptions_list

**GET** `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/redemptions/` / promotions / FRONTEND_VERIFICATION_REQUIRED

marketplace admin coupon redemptions list
Read-only redemption monitoring for a coupon (requires `promotions.marketplace.view`). No redemption mutation/reset endpoints exist.

Access Marketplace / promotions.marketplace.view / Bearer JWT / Gates -

Path `coupon_id* {"type": "string", "format": "uuid"}`

Query `page {"type": "integer"}, page_size {"type": "integer"}, status {"type": "string", "enum": ["EXPIRED", "REDEEMED", "RELEASED", "RESERVED"]}`

No declared request body.

- `200` `AdminCouponRedemptionList` 

- `400` `PromotionError` Invalid input, filter, or rejected protected field.

- `401` `PromotionError` Authentication required.

- `403` `PromotionError` Insufficient role/permission or suspended vendor.

- `404` `PromotionError` Feature disabled or coupon not found.

- `409` `PromotionError` Conflict or unresolved promotion policy.

- `429` `PromotionError` Rate limit exceeded.

- `503` `PromotionError` Promotions service temporarily unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* AdminCouponRedemption[] }`

Synthetic shape

```json
{
  "count": 1,
  "page": 1,
  "page_size": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "coupon_id": "11111111-1111-4111-8111-111111111111",
      "customer_id": 1,
      "checkout_session_id": "11111111-1111-4111-8111-111111111111",
      "order_id": "11111111-1111-4111-8111-111111111111",
      "status": "RESERVED",
      "currency": "Example",
      "discount_amount": "1.00",
      "funding_source": "PLATFORM",
      "reserved_at": "2027-01-01T00:00:00Z",
      "expires_at": "2027-01-01T00:00:00Z",
      "redeemed_at": "2027-01-01T00:00:00Z",
      "released_at": "2027-01-01T00:00:00Z",
      "release_reason": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/promotions/marketplace/coupons/${encodeURIComponent(ids.coupon_id)}/redemptions/`, params })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

## inventory

`app/admin/inventory/page.js`

### admin_inventory_list

**GET** `/api/v1/admin/inventory/` / inventory / FRONTEND_VERIFICATION_REQUIRED

List marketplace offer inventory (excludes conflicted vendor memberships)


Access Marketplace / inventory.offer.view / Bearer JWT / Gates -

Query `is_active {"type": "boolean"}, offer_id {"type": "string", "format": "uuid"}, product_id {"type": "string", "format": "uuid"}, stock_status {"type": "string"}, variant_id {"type": "string", "format": "uuid"}, vendor_id {"type": "string", "format": "uuid"}, warehouse_id {"type": "string", "format": "uuid"}`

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
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/inventory/`, params })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### admin_inventory_detail

**GET** `/api/v1/admin/inventory/{inventory_id}/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Retrieve marketplace offer inventory details (admin)


Access Marketplace / inventory.offer.view / Bearer JWT / Gates -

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
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/inventory/${encodeURIComponent(ids.inventory_id)}/` })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### admin_inventory_update_config

**PATCH** `/api/v1/admin/inventory/{inventory_id}/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Update offer inventory configuration (admin, explicit permission)


Access Marketplace / inventory.offer.manage / Bearer JWT / Gates -

Path `inventory_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedOfferInventoryConfigUpdate`

Inputs `object { low_stock_threshold integer, is_active boolean }`

```json
{
  "low_stock_threshold": 1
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
const { data } = await api.request({ method: "PATCH", url: `/api/v1/admin/inventory/${encodeURIComponent(ids.inventory_id)}/`, data: input })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### admin_inventory_adjust

**POST** `/api/v1/admin/inventory/{inventory_id}/adjust/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Authorized administrative stock adjustment (mandatory reason)


Access Marketplace / inventory.offer.manage / Bearer JWT / Gates -

Path `inventory_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `OfferStockAdjust`

Inputs `object { new_quantity* integer, reason* string, reference_type string, reference_id string }`

```json
{
  "new_quantity": 1,
  "reason": "Example"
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
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/inventory/${encodeURIComponent(ids.inventory_id)}/adjust/`, data: input })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### admin_inventory_movements

**GET** `/api/v1/admin/inventory/{inventory_id}/movements/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Retrieve stock movement history (admin)


Access Marketplace / inventory.offer.view / Bearer JWT / Gates -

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
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/inventory/${encodeURIComponent(ids.inventory_id)}/movements/` })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### admin_inventory_reservations

**GET** `/api/v1/admin/inventory/{inventory_id}/reservations/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Retrieve reservation history (admin, read-only)


Access Marketplace / inventory.offer.view / Bearer JWT / Gates -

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
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/inventory/${encodeURIComponent(ids.inventory_id)}/reservations/` })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### v1_inventory_list

**GET** `/api/v1/inventory/` / inventory / FRONTEND_VERIFICATION_REQUIRED

List inventory records
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.view or inventory.manage or inventory.stock.view / Bearer JWT / Gates -

Query `has_variant {"type": "boolean"}, is_active {"type": "boolean"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, product_id {"type": "string", "format": "uuid"}, search {"type": "string"}, stock_status {"type": "string", "enum": ["INACTIVE", "IN_STOCK", "LOW_STOCK", "OUT_OF_STOCK", "UNTRACKED"]}, track_inventory {"type": "boolean"}, variant_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `PaginatedInventoryList` 

Bind `object { count* integer, next uri, previous uri, results* Inventory[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "product_detail": {
        "id": "11111111-1111-4111-8111-111111111111",
        "name": "Example",
        "sku": "Example",
        "slug": "Example",
        "is_active": false
      },
      "variant": "11111111-1111-4111-8111-111111111111",
      "variant_detail": {
        "id": "11111111-1111-4111-8111-111111111111",
        "sku": "Example",
        "is_active": false
      },
      "quantity": 1,
      "reserved_quantity": 1,
      "available_quantity": 1,
      "low_stock_threshold": 1,
      "track_inventory": false,
      "is_active": false,
      "stock_status": "Example",
      "is_in_stock": false,
      "is_out_of_stock": false,
      "is_low_stock": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/inventory/`, params })
```


### v1_inventory_create

**POST** `/api/v1/inventory/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Initialize inventory record
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.create or inventory.manage or inventory.stock.update / Bearer JWT / Gates -

Send `application/json` / `InventoryCreate`

Inputs `object { product* uuid, variant uuid, initial_quantity integer, low_stock_threshold integer, track_inventory boolean, is_active boolean, reason string, reference_type string, reference_id string }`

```json
{
  "product": "{{product_id}}"
}
```


- `201` `Inventory` 

Bind `object { id* uuid, product* uuid, product_detail* InventoryProductSummary, variant* uuid, variant_detail* InventoryVariantSummary, quantity* integer, reserved_quantity* integer, available_quantity* integer, low_stock_threshold* integer, track_inventory* boolean, is_active* boolean, stock_status* string, is_in_stock* boolean, is_out_of_stock* boolean, is_low_stock* boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "product_detail": {
    "id": "11111111-1111-4111-8111-111111111111",
    "name": "Example",
    "sku": "Example",
    "slug": "Example",
    "is_active": false
  },
  "variant": "11111111-1111-4111-8111-111111111111",
  "variant_detail": {
    "id": "11111111-1111-4111-8111-111111111111",
    "sku": "Example",
    "is_active": false
  },
  "quantity": 1,
  "reserved_quantity": 1,
  "available_quantity": 1,
  "low_stock_threshold": 1,
  "track_inventory": false,
  "is_active": false,
  "stock_status": "Example",
  "is_in_stock": false,
  "is_out_of_stock": false,
  "is_low_stock": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/inventory/`, data: input })
```


### v1_inventory_retrieve

**GET** `/api/v1/inventory/{id}/` / inventory / FRONTEND_VERIFICATION_REQUIRED

v1 inventory retrieve
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.view or inventory.manage or inventory.stock.view / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `Inventory` 

Bind `object { id* uuid, product* uuid, product_detail* InventoryProductSummary, variant* uuid, variant_detail* InventoryVariantSummary, quantity* integer, reserved_quantity* integer, available_quantity* integer, low_stock_threshold* integer, track_inventory* boolean, is_active* boolean, stock_status* string, is_in_stock* boolean, is_out_of_stock* boolean, is_low_stock* boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "product_detail": {
    "id": "11111111-1111-4111-8111-111111111111",
    "name": "Example",
    "sku": "Example",
    "slug": "Example",
    "is_active": false
  },
  "variant": "11111111-1111-4111-8111-111111111111",
  "variant_detail": {
    "id": "11111111-1111-4111-8111-111111111111",
    "sku": "Example",
    "is_active": false
  },
  "quantity": 1,
  "reserved_quantity": 1,
  "available_quantity": 1,
  "low_stock_threshold": 1,
  "track_inventory": false,
  "is_active": false,
  "stock_status": "Example",
  "is_in_stock": false,
  "is_out_of_stock": false,
  "is_low_stock": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/inventory/${encodeURIComponent(ids.id)}/` })
```


### v1_inventory_update

**PUT** `/api/v1/inventory/{id}/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Update inventory configuration
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.update or inventory.manage or inventory.stock.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `InventoryConfiguration`

Inputs `object { low_stock_threshold integer, track_inventory boolean, is_active boolean }`

```json
{
  "low_stock_threshold": 1
}
```


- `200` `Inventory` 

Bind `object { id* uuid, product* uuid, product_detail* InventoryProductSummary, variant* uuid, variant_detail* InventoryVariantSummary, quantity* integer, reserved_quantity* integer, available_quantity* integer, low_stock_threshold* integer, track_inventory* boolean, is_active* boolean, stock_status* string, is_in_stock* boolean, is_out_of_stock* boolean, is_low_stock* boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "product_detail": {
    "id": "11111111-1111-4111-8111-111111111111",
    "name": "Example",
    "sku": "Example",
    "slug": "Example",
    "is_active": false
  },
  "variant": "11111111-1111-4111-8111-111111111111",
  "variant_detail": {
    "id": "11111111-1111-4111-8111-111111111111",
    "sku": "Example",
    "is_active": false
  },
  "quantity": 1,
  "reserved_quantity": 1,
  "available_quantity": 1,
  "low_stock_threshold": 1,
  "track_inventory": false,
  "is_active": false,
  "stock_status": "Example",
  "is_in_stock": false,
  "is_out_of_stock": false,
  "is_low_stock": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/inventory/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_inventory_partial_update

**PATCH** `/api/v1/inventory/{id}/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Partially update inventory configuration
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.update or inventory.manage or inventory.stock.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedInventoryConfiguration`

Inputs `object { low_stock_threshold integer, track_inventory boolean, is_active boolean }`

```json
{
  "low_stock_threshold": 1
}
```


- `200` `Inventory` 

Bind `object { id* uuid, product* uuid, product_detail* InventoryProductSummary, variant* uuid, variant_detail* InventoryVariantSummary, quantity* integer, reserved_quantity* integer, available_quantity* integer, low_stock_threshold* integer, track_inventory* boolean, is_active* boolean, stock_status* string, is_in_stock* boolean, is_out_of_stock* boolean, is_low_stock* boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "product_detail": {
    "id": "11111111-1111-4111-8111-111111111111",
    "name": "Example",
    "sku": "Example",
    "slug": "Example",
    "is_active": false
  },
  "variant": "11111111-1111-4111-8111-111111111111",
  "variant_detail": {
    "id": "11111111-1111-4111-8111-111111111111",
    "sku": "Example",
    "is_active": false
  },
  "quantity": 1,
  "reserved_quantity": 1,
  "available_quantity": 1,
  "low_stock_threshold": 1,
  "track_inventory": false,
  "is_active": false,
  "stock_status": "Example",
  "is_in_stock": false,
  "is_out_of_stock": false,
  "is_low_stock": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/inventory/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_inventory_adjust_stock_create

**POST** `/api/v1/inventory/{id}/adjust-stock/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Adjust physical stock quantity to a target count
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.adjust or inventory.manage or inventory.stock.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `StockAdjustment`

Inputs `object { new_quantity* integer, reason* string, reference_type string, reference_id string }`

```json
{
  "new_quantity": 1,
  "reason": "{{reason}}"
}
```


- `200` `StockMutationResponse` 

Bind `object { inventory* Inventory, movement* StockMovement }`

Synthetic shape

```json
{
  "inventory": {
    "id": "11111111-1111-4111-8111-111111111111",
    "product": "11111111-1111-4111-8111-111111111111",
    "product_detail": {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "sku": "Example",
      "slug": "Example",
      "is_active": false
    },
    "variant": "11111111-1111-4111-8111-111111111111",
    "variant_detail": {
      "id": "11111111-1111-4111-8111-111111111111",
      "sku": "Example",
      "is_active": false
    },
    "quantity": 1,
    "reserved_quantity": 1,
    "available_quantity": 1,
    "low_stock_threshold": 1,
    "track_inventory": false,
    "is_active": false,
    "stock_status": "Example",
    "is_in_stock": false,
    "is_out_of_stock": false,
    "is_low_stock": false,
    "created_at": "2027-01-01T00:00:00Z",
    "updated_at": "2027-01-01T00:00:00Z"
  },
  "movement": {
    "id": "11111111-1111-4111-8111-111111111111",
    "inventory": "11111111-1111-4111-8111-111111111111",
    "movement_type": "INITIAL_STOCK",
    "quantity": 1,
    "previous_quantity": 1,
    "new_quantity": 1,
    "reference_type": "Example",
    "reference_id": "Example",
    "reason": "Example",
    "changed_by": 1,
    "changed_by_email": "demo@example.invalid",
    "created_at": "2027-01-01T00:00:00Z"
  }
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/inventory/${encodeURIComponent(ids.id)}/adjust-stock/`, data: input })
```


### v1_inventory_deactivate_create

**POST** `/api/v1/inventory/{id}/deactivate/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Deactivate an inventory record
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.update or inventory.manage or inventory.stock.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `Inventory` 

Bind `object { id* uuid, product* uuid, product_detail* InventoryProductSummary, variant* uuid, variant_detail* InventoryVariantSummary, quantity* integer, reserved_quantity* integer, available_quantity* integer, low_stock_threshold* integer, track_inventory* boolean, is_active* boolean, stock_status* string, is_in_stock* boolean, is_out_of_stock* boolean, is_low_stock* boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "product_detail": {
    "id": "11111111-1111-4111-8111-111111111111",
    "name": "Example",
    "sku": "Example",
    "slug": "Example",
    "is_active": false
  },
  "variant": "11111111-1111-4111-8111-111111111111",
  "variant_detail": {
    "id": "11111111-1111-4111-8111-111111111111",
    "sku": "Example",
    "is_active": false
  },
  "quantity": 1,
  "reserved_quantity": 1,
  "available_quantity": 1,
  "low_stock_threshold": 1,
  "track_inventory": false,
  "is_active": false,
  "stock_status": "Example",
  "is_in_stock": false,
  "is_out_of_stock": false,
  "is_low_stock": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/inventory/${encodeURIComponent(ids.id)}/deactivate/` })
```


### v1_inventory_movements_list

**GET** `/api/v1/inventory/{id}/movements/` / inventory / FRONTEND_VERIFICATION_REQUIRED

List stock movement audit history for an inventory record
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.history.view or inventory.manage or inventory.stock.view / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Query `movement_type {"type": "string", "enum": ["ADJUSTMENT", "DAMAGE", "INITIAL_STOCK", "ORDER_FULFILLMENT", "RETURN", "STOCK_IN", "STOCK_OUT"]}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}`

No declared request body.

- `200` `PaginatedStockMovementList` 

Bind `object { count* integer, next uri, previous uri, results* StockMovement[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "inventory": "11111111-1111-4111-8111-111111111111",
      "movement_type": "INITIAL_STOCK",
      "quantity": 1,
      "previous_quantity": 1,
      "new_quantity": 1,
      "reference_type": "Example",
      "reference_id": "Example",
      "reason": "Example",
      "changed_by": 1,
      "changed_by_email": "demo@example.invalid",
      "created_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/inventory/${encodeURIComponent(ids.id)}/movements/`, params })
```


### v1_inventory_reservations_list

**GET** `/api/v1/inventory/{id}/reservations/` / inventory / FRONTEND_VERIFICATION_REQUIRED

List stock reservations for an inventory record
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.reservation.view or inventory.manage or inventory.stock.view / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Query `ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}, status {"type": "string", "enum": ["ACTIVE", "CONSUMED", "EXPIRED", "RELEASED"]}`

No declared request body.

- `200` `PaginatedStockReservationList` 

Bind `object { count* integer, next uri, previous uri, results* StockReservation[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "inventory": "11111111-1111-4111-8111-111111111111",
      "quantity": 1,
      "reference_type": "Example",
      "reference_id": "Example",
      "idempotency_key": "Example",
      "status": "ACTIVE",
      "expires_at": "2027-01-01T00:00:00Z",
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/inventory/${encodeURIComponent(ids.id)}/reservations/`, params })
```


### v1_inventory_stock_in_create

**POST** `/api/v1/inventory/{id}/stock-in/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Increase stock (Stock In or Return)
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.stock_in or inventory.manage or inventory.stock.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `StockIn`

Inputs `object { quantity* integer, movement_type StockInMovementTypeEnum, reason string, reference_type string, reference_id string }`

```json
{
  "quantity": 1
}
```


- `200` `StockMutationResponse` 

Bind `object { inventory* Inventory, movement* StockMovement }`

Synthetic shape

```json
{
  "inventory": {
    "id": "11111111-1111-4111-8111-111111111111",
    "product": "11111111-1111-4111-8111-111111111111",
    "product_detail": {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "sku": "Example",
      "slug": "Example",
      "is_active": false
    },
    "variant": "11111111-1111-4111-8111-111111111111",
    "variant_detail": {
      "id": "11111111-1111-4111-8111-111111111111",
      "sku": "Example",
      "is_active": false
    },
    "quantity": 1,
    "reserved_quantity": 1,
    "available_quantity": 1,
    "low_stock_threshold": 1,
    "track_inventory": false,
    "is_active": false,
    "stock_status": "Example",
    "is_in_stock": false,
    "is_out_of_stock": false,
    "is_low_stock": false,
    "created_at": "2027-01-01T00:00:00Z",
    "updated_at": "2027-01-01T00:00:00Z"
  },
  "movement": {
    "id": "11111111-1111-4111-8111-111111111111",
    "inventory": "11111111-1111-4111-8111-111111111111",
    "movement_type": "INITIAL_STOCK",
    "quantity": 1,
    "previous_quantity": 1,
    "new_quantity": 1,
    "reference_type": "Example",
    "reference_id": "Example",
    "reason": "Example",
    "changed_by": 1,
    "changed_by_email": "demo@example.invalid",
    "created_at": "2027-01-01T00:00:00Z"
  }
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/inventory/${encodeURIComponent(ids.id)}/stock-in/`, data: input })
```


### v1_inventory_stock_out_create

**POST** `/api/v1/inventory/{id}/stock-out/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Decrease stock (Stock Out, Damage, or Order Fulfillment)
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.stock_out or inventory.manage or inventory.stock.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `StockOut`

Inputs `object { quantity* integer, movement_type StockOutMovementTypeEnum, reason string, reference_type string, reference_id string }`

```json
{
  "quantity": 1
}
```


- `200` `StockMutationResponse` 

Bind `object { inventory* Inventory, movement* StockMovement }`

Synthetic shape

```json
{
  "inventory": {
    "id": "11111111-1111-4111-8111-111111111111",
    "product": "11111111-1111-4111-8111-111111111111",
    "product_detail": {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "sku": "Example",
      "slug": "Example",
      "is_active": false
    },
    "variant": "11111111-1111-4111-8111-111111111111",
    "variant_detail": {
      "id": "11111111-1111-4111-8111-111111111111",
      "sku": "Example",
      "is_active": false
    },
    "quantity": 1,
    "reserved_quantity": 1,
    "available_quantity": 1,
    "low_stock_threshold": 1,
    "track_inventory": false,
    "is_active": false,
    "stock_status": "Example",
    "is_in_stock": false,
    "is_out_of_stock": false,
    "is_low_stock": false,
    "created_at": "2027-01-01T00:00:00Z",
    "updated_at": "2027-01-01T00:00:00Z"
  },
  "movement": {
    "id": "11111111-1111-4111-8111-111111111111",
    "inventory": "11111111-1111-4111-8111-111111111111",
    "movement_type": "INITIAL_STOCK",
    "quantity": 1,
    "previous_quantity": 1,
    "new_quantity": 1,
    "reference_type": "Example",
    "reference_id": "Example",
    "reason": "Example",
    "changed_by": 1,
    "changed_by_email": "demo@example.invalid",
    "created_at": "2027-01-01T00:00:00Z"
  }
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/inventory/${encodeURIComponent(ids.id)}/stock-out/`, data: input })
```


### v1_inventory_availability_retrieve

**GET** `/api/v1/inventory/availability/` / inventory / FRONTEND_VERIFICATION_REQUIRED

Check public stock availability
Public read-only storefront endpoint to check product or variant stock availability.

Access Public / No token required / Gates -

Query `product_id* {"type": "string", "format": "uuid"}, quantity {"type": "integer"}, variant_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `PublicAvailabilityResponse` 

Bind `object { inventory_id* uuid, product_id* uuid, variant_id* uuid, is_active* boolean, catalog_active* boolean, track_inventory* boolean, available_quantity* integer, low_stock_threshold* integer, stock_status* StockStatusEnum, is_in_stock* boolean, is_out_of_stock* boolean, is_low_stock* boolean, is_available* boolean, requested_quantity* integer, can_fulfill* boolean }`

Synthetic shape

```json
{
  "inventory_id": "11111111-1111-4111-8111-111111111111",
  "product_id": "11111111-1111-4111-8111-111111111111",
  "variant_id": "11111111-1111-4111-8111-111111111111",
  "is_active": false,
  "catalog_active": false,
  "track_inventory": false,
  "available_quantity": 1,
  "low_stock_threshold": 1,
  "stock_status": "IN_STOCK",
  "is_in_stock": false,
  "is_out_of_stock": false,
  "is_low_stock": false,
  "is_available": false,
  "requested_quantity": 1,
  "can_fulfill": false
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/inventory/availability/`, params })
```


### v1_inventory_low_stock_list

**GET** `/api/v1/inventory/low-stock/` / inventory / FRONTEND_VERIFICATION_REQUIRED

List active tracked inventory records currently at or below low-stock threshold
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.view or inventory.manage or inventory.stock.view / Bearer JWT / Gates -

Query `ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}`

No declared request body.

- `200` `PaginatedInventoryList` 

Bind `object { count* integer, next uri, previous uri, results* Inventory[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "product_detail": {
        "id": "11111111-1111-4111-8111-111111111111",
        "name": "Example",
        "sku": "Example",
        "slug": "Example",
        "is_active": false
      },
      "variant": "11111111-1111-4111-8111-111111111111",
      "variant_detail": {
        "id": "11111111-1111-4111-8111-111111111111",
        "sku": "Example",
        "is_active": false
      },
      "quantity": 1,
      "reserved_quantity": 1,
      "available_quantity": 1,
      "low_stock_threshold": 1,
      "track_inventory": false,
      "is_active": false,
      "stock_status": "Example",
      "is_in_stock": false,
      "is_out_of_stock": false,
      "is_low_stock": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/inventory/low-stock/`, params })
```


### v1_inventory_out_of_stock_list

**GET** `/api/v1/inventory/out-of-stock/` / inventory / FRONTEND_VERIFICATION_REQUIRED

List active tracked inventory records currently out of stock
Staff RBAC-protected inventory management endpoints.

Direct DELETE is intentionally omitted (405 Method Not Allowed) to preserve
stock movement and reservation audit history; use ``deactivate`` instead.

Access inventory.view or inventory.manage or inventory.stock.view / Bearer JWT / Gates -

Query `ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}`

No declared request body.

- `200` `PaginatedInventoryList` 

Bind `object { count* integer, next uri, previous uri, results* Inventory[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "product_detail": {
        "id": "11111111-1111-4111-8111-111111111111",
        "name": "Example",
        "sku": "Example",
        "slug": "Example",
        "is_active": false
      },
      "variant": "11111111-1111-4111-8111-111111111111",
      "variant_detail": {
        "id": "11111111-1111-4111-8111-111111111111",
        "sku": "Example",
        "is_active": false
      },
      "quantity": 1,
      "reserved_quantity": 1,
      "available_quantity": 1,
      "low_stock_threshold": 1,
      "track_inventory": false,
      "is_active": false,
      "stock_status": "Example",
      "is_in_stock": false,
      "is_out_of_stock": false,
      "is_low_stock": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/inventory/out-of-stock/`, params })
```


## invoices

`app/admin/invoices/page.js`

### admin_invoice_list

**GET** `/api/v1/admin/invoices/` / orders / PARTIALLY_IMPLEMENTED

admin invoice list
Unaffiliated non-superuser with orders.invoice.view or orders.invoice.manage for prepare. Draft PDFs only. Legal issuance disabled.

Access Marketplace / orders.invoice.view / Bearer JWT / Gates -

Query `date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, financial_year {"type": "string", "maxLength": 16, "minLength": 1}, invoice_number {"type": "string", "maxLength": 80, "minLength": 1}, order_number {"type": "string", "maxLength": 100, "minLength": 1}, page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, status {"enum": ["DRAFT", "ISSUED", "CANCELLED"], "type": "string", "minLength": 1}, suborder_number {"type": "string", "maxLength": 100, "minLength": 1}, vendor_id {"type": "string", "format": "uuid"}`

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
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/invoices/`, params })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### admin_invoice_detail

**GET** `/api/v1/admin/invoices/{invoice_id}/` / orders / PARTIALLY_IMPLEMENTED

admin invoice detail
Unaffiliated non-superuser with orders.invoice.view or orders.invoice.manage for prepare. Draft PDFs only. Legal issuance disabled.

Access Marketplace / orders.invoice.view / Bearer JWT / Gates -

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
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/invoices/${encodeURIComponent(ids.invoice_id)}/` })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### admin_invoice_download

**GET** `/api/v1/admin/invoices/{invoice_id}/download/` / orders / PARTIALLY_IMPLEMENTED

admin invoice download
Unaffiliated non-superuser with orders.invoice.view or orders.invoice.manage for prepare. Draft PDFs only. Legal issuance disabled.

Access Marketplace / orders.invoice.view / Bearer JWT / Gates -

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
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/invoices/${encodeURIComponent(ids.invoice_id)}/download/`, params, responseType: "blob" })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### admin_invoice_items

**GET** `/api/v1/admin/invoices/{invoice_id}/items/` / orders / PARTIALLY_IMPLEMENTED

admin invoice items
Unaffiliated non-superuser with orders.invoice.view or orders.invoice.manage for prepare. Draft PDFs only. Legal issuance disabled.

Access Marketplace / orders.invoice.view / Bearer JWT / Gates -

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
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/invoices/${encodeURIComponent(ids.invoice_id)}/items/`, params })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### admin_invoice_prepare

**POST** `/api/v1/admin/invoices/prepare/` / orders / PARTIALLY_IMPLEMENTED

admin invoice prepare
Unaffiliated non-superuser with orders.invoice.view or orders.invoice.manage for prepare. Draft PDFs only. Legal issuance disabled.

Access Marketplace / orders.invoice.manage / Bearer JWT / Gates -

Send `application/json` / `PrepareInvoice`

Inputs `object { suborder_id* uuid }`

```json
{
  "suborder_id": "{{suborder_id}}"
}
```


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
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/invoices/prepare/`, data: input })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

## orders

`File unconfirmed`

### admin_marketplace_orders_list

**GET** `/api/v1/admin/orders/marketplace/` / orders / FRONTEND_VERIFICATION_REQUIRED

List marketplace parent orders (requires orders.marketplace.view)


Access Marketplace / orders.marketplace.view / Bearer JWT / Gates -

No declared request body.

- `200` `AdminMarketplaceOrderList` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* AdminMarketplaceOrderSummary[] }`

Synthetic shape

```json
{
  "count": 1,
  "page": 1,
  "page_size": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "order_number": "Example",
      "status": "PENDING",
      "payment_status": "UNPAID",
      "payment_method": "COD",
      "payment_expires_at": "2027-01-01T00:00:00Z",
      "currency": "Example",
      "grand_total": "1.00",
      "placed_at": "2027-01-01T00:00:00Z",
      "is_reservation_valid": false,
      "is_payment_ready": false,
      "payment_eligibility_status": "Example",
      "is_adjusted_payable_available": false,
      "is_customer_purchasable": false,
      "customer_id": 1
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/orders/marketplace/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_marketplace_suborders_list

**GET** `/api/v1/admin/orders/marketplace/suborders/` / orders / FRONTEND_VERIFICATION_REQUIRED

List marketplace vendor suborders (requires orders.suborder.view)


Access Marketplace / orders.suborder.view / Bearer JWT / Gates -

No declared request body.

- `200` `AdminSubOrderList` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* AdminSubOrderSummary[] }`

Synthetic shape

```json
{
  "count": 1,
  "page": 1,
  "page_size": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "suborder_number": "Example",
      "order_number": "Example",
      "warehouse_id": "11111111-1111-4111-8111-111111111111",
      "status": "PENDING",
      "currency": "Example",
      "grand_total": "1.00",
      "shipping_method_code": "Example",
      "shipping_method_name": "Example",
      "estimated_min_days": 1,
      "estimated_max_days": 1,
      "created_at": "2027-01-01T00:00:00Z",
      "vendor_id": "11111111-1111-4111-8111-111111111111",
      "order_id": "11111111-1111-4111-8111-111111111111"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/orders/marketplace/suborders/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_orders_list

**GET** `/api/v1/orders/admin/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin orders list
Requires orders.order.view. Search by partial order number. Dates are inclusive local placement dates. Page size defaults to 20, maximum 100.

Access orders.order.view / Bearer JWT / Gates -

Query `customer_email {"type": "string", "format": "email", "minLength": 1}, customer_id {"type": "integer", "maximum": 9223372036854775807, "minimum": 1, "format": "int64"}, date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, ordering {"enum": ["placed_at", "-placed_at", "order_number", "-order_number", "grand_total", "-grand_total"], "type": "string", "default": "-placed_at", "minLength": 1}, page {"type": "integer", "minimum": 1}, page_size {"type": "integer", "maximum": 100, "minimum": 1}, payment_method {"enum": ["COD", "ONLINE"], "type": "string", "minLength": 1}, payment_status {"enum": ["UNPAID", "PENDING", "PAID", "FAILED", "PARTIALLY_REFUNDED", "REFUNDED"], "type": "string", "minLength": 1}, search {"type": "string", "maxLength": 50, "minLength": 1}, status {"enum": ["PENDING", "CONFIRMED", "PROCESSING", "PACKED", "SHIPPED", "DELIVERED", "CANCELLED", "EXPIRED"], "type": "string", "minLength": 1}`

No declared request body.

- `200` `PaginatedAdminOrderListList` 

- `400` `OrderError` Invalid parameters or request body.

- `401` `OrderError` Valid JWT required.

- `403` `OrderError` Inactive, locked or missing the required permission.

- `404` `OrderError` Order or page unavailable.

- `429` `OrderError` Order request throttle exceeded.

- `503` `OrderError` Orders temporarily unavailable.

Bind `object { count* integer, next uri, previous uri, results* AdminOrderList[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "order_number": "Example",
      "status": "PENDING",
      "payment_status": "UNPAID",
      "payment_method": "COD",
      "currency": "Example",
      "grand_total": "1.00",
      "placed_at": "2027-01-01T00:00:00Z",
      "customer_id": 1,
      "customer_email": "demo@example.invalid"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/orders/admin/`, params })
```

[Module collection](admin_orders_shipments.postman_collection.json)

## orders/[id]

`app/admin/orders/[id]/page.js`

### admin_marketplace_orders_retrieve

**GET** `/api/v1/admin/orders/marketplace/{order_id}/` / orders / FRONTEND_VERIFICATION_REQUIRED

Retrieve marketplace parent order details (requires orders.marketplace.view)


Access Marketplace / orders.marketplace.view / Bearer JWT / Gates -

Path `order_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminMarketplaceOrderDetail` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, order_number* string, status* OrderStatusEnum, payment_status* OrderFinancialStatusEnum, payment_method* OrderPaymentMethodEnum, payment_expires_at* date-time, currency* string, grand_total* decimal, placed_at* date-time, is_reservation_valid* boolean, is_payment_ready* boolean, payment_eligibility_status* string, is_adjusted_payable_available* boolean, is_customer_purchasable* boolean, customer_note* string, mrp_total* decimal, subtotal* decimal, discount_total* decimal, tax_total* decimal, shipping_charge* decimal, shipping_discount* decimal, shipping_tax* decimal, cod_fee* decimal, cod_tax* decimal, shipping_method_code* string, shipping_method_name* string, estimated_min_days* integer, estimated_max_days* integer, aggregation* MarketplaceOrderAggregation, addresses* MarketplaceAddressSnapshot[], suborders* CustomerMarketplaceSubOrder[], customer_id* integer }`

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/orders/marketplace/${encodeURIComponent(ids.order_id)}/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_marketplace_orders_cancel

**POST** `/api/v1/admin/orders/marketplace/{order_id}/cancel/` / orders / FRONTEND_VERIFICATION_REQUIRED

Cancel an eligible unpaid marketplace parent order (requires orders.marketplace.cancel)


Access Marketplace / orders.marketplace.cancel / Bearer JWT / Gates -

Path `order_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `MarketplaceCancelInput`

Inputs `object { reason* string }`

```json
{
  "reason": "Example"
}
```


- `200` `AdminMarketplaceOrderDetail` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, order_number* string, status* OrderStatusEnum, payment_status* OrderFinancialStatusEnum, payment_method* OrderPaymentMethodEnum, payment_expires_at* date-time, currency* string, grand_total* decimal, placed_at* date-time, is_reservation_valid* boolean, is_payment_ready* boolean, payment_eligibility_status* string, is_adjusted_payable_available* boolean, is_customer_purchasable* boolean, customer_note* string, mrp_total* decimal, subtotal* decimal, discount_total* decimal, tax_total* decimal, shipping_charge* decimal, shipping_discount* decimal, shipping_tax* decimal, cod_fee* decimal, cod_tax* decimal, shipping_method_code* string, shipping_method_name* string, estimated_min_days* integer, estimated_max_days* integer, aggregation* MarketplaceOrderAggregation, addresses* MarketplaceAddressSnapshot[], suborders* CustomerMarketplaceSubOrder[], customer_id* integer }`

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/orders/marketplace/${encodeURIComponent(ids.order_id)}/cancel/`, data: input })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_marketplace_suborders_retrieve

**GET** `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/` / orders / FRONTEND_VERIFICATION_REQUIRED

Retrieve marketplace vendor suborder detail (requires orders.suborder.view)


Access Marketplace / orders.suborder.view / Bearer JWT / Gates -

Path `suborder_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminSubOrderDetail` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, suborder_number* string, order_number* string, warehouse_id* uuid, status* OrderStatusEnum, currency* string, grand_total* decimal, shipping_method_code* string, shipping_method_name* string, estimated_min_days* integer, estimated_max_days* integer, created_at* date-time, vendor_id* uuid, order_id* uuid, subtotal* decimal, discount_total* decimal, coupon_discount_total* decimal, tax_total* decimal, shipping_charge* decimal, shipping_discount* decimal, shipping_tax* decimal, cod_fee* decimal, cod_tax* decimal, carrier_name* string, cancellation_reason* string, confirmed_at* date-time, shipped_at* date-time, delivered_at* date-time, cancelled_at* date-time, mrp_total* decimal, shipping_address* VendorFulfillmentAddress, fulfillment* MarketplaceFulfillmentSummary, items* CustomerMarketplaceOrderItem[] }`

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/orders/marketplace/suborders/${encodeURIComponent(ids.suborder_id)}/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_marketplace_suborders_cancel

**POST** `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/cancel/` / orders / FRONTEND_VERIFICATION_REQUIRED

Cancel an eligible unpaid suborder (requires orders.suborder.cancel)


Access Marketplace / orders.suborder.cancel / Bearer JWT / Gates -

Path `suborder_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `MarketplaceCancelInput`

Inputs `object { reason* string }`

```json
{
  "reason": "Example"
}
```


- `200` `AdminSubOrderDetail` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, suborder_number* string, order_number* string, warehouse_id* uuid, status* OrderStatusEnum, currency* string, grand_total* decimal, shipping_method_code* string, shipping_method_name* string, estimated_min_days* integer, estimated_max_days* integer, created_at* date-time, vendor_id* uuid, order_id* uuid, subtotal* decimal, discount_total* decimal, coupon_discount_total* decimal, tax_total* decimal, shipping_charge* decimal, shipping_discount* decimal, shipping_tax* decimal, cod_fee* decimal, cod_tax* decimal, carrier_name* string, cancellation_reason* string, confirmed_at* date-time, shipped_at* date-time, delivered_at* date-time, cancelled_at* date-time, mrp_total* decimal, shipping_address* VendorFulfillmentAddress, fulfillment* MarketplaceFulfillmentSummary, items* CustomerMarketplaceOrderItem[] }`

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/orders/marketplace/suborders/${encodeURIComponent(ids.suborder_id)}/cancel/`, data: input })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_marketplace_suborders_history

**GET** `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/history/` / orders / FRONTEND_VERIFICATION_REQUIRED

Retrieve suborder status history (requires orders.suborder.view)


Access Marketplace / orders.suborder.view / Bearer JWT / Gates -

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
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/orders/marketplace/suborders/${encodeURIComponent(ids.suborder_id)}/history/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_marketplace_suborders_transition

**POST** `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/transition/` / orders / FRONTEND_VERIFICATION_REQUIRED

Controlled admin suborder transition (requires orders.suborder.manage; fulfillment fails closed)


Access Marketplace / orders.suborder.manage / Bearer JWT / Gates -

Path `suborder_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `MarketplaceSubOrderTransitionInput`

Inputs `object { target_status* OrderStatusEnum, reason string }`

```json
{
  "target_status": "PENDING"
}
```


- `200` `AdminSubOrderDetail` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, suborder_number* string, order_number* string, warehouse_id* uuid, status* OrderStatusEnum, currency* string, grand_total* decimal, shipping_method_code* string, shipping_method_name* string, estimated_min_days* integer, estimated_max_days* integer, created_at* date-time, vendor_id* uuid, order_id* uuid, subtotal* decimal, discount_total* decimal, coupon_discount_total* decimal, tax_total* decimal, shipping_charge* decimal, shipping_discount* decimal, shipping_tax* decimal, cod_fee* decimal, cod_tax* decimal, carrier_name* string, cancellation_reason* string, confirmed_at* date-time, shipped_at* date-time, delivered_at* date-time, cancelled_at* date-time, mrp_total* decimal, shipping_address* VendorFulfillmentAddress, fulfillment* MarketplaceFulfillmentSummary, items* CustomerMarketplaceOrderItem[] }`

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/orders/marketplace/suborders/${encodeURIComponent(ids.suborder_id)}/transition/`, data: input })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_orders_detail

**GET** `/api/v1/orders/admin/{id}/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin orders detail
Requires orders.order.view. Read the original snapshots and customer instructions.

Access orders.order.view / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminOrderDetail` 

- `400` `OrderError` Invalid parameters or request body.

- `401` `OrderError` Valid JWT required.

- `403` `OrderError` Inactive, locked or missing the required permission.

- `404` `OrderError` Order or page unavailable.

- `429` `OrderError` Order request throttle exceeded.

- `503` `OrderError` Orders temporarily unavailable.

Bind `object { id* uuid, order_number* string, status* OrderStatusEnum, payment_status* OrderFinancialStatusEnum, payment_method* OrderPaymentMethodEnum, currency* string, grand_total* decimal, placed_at* date-time, items* OrderItemSnapshot[], financials* OrderFinancial, shipping_address* OrderAddressSnapshot, billing_address* OrderAddressSnapshot, shipping_method_code* string, shipping_method_name* string, carrier_name* string, estimated_min_days* integer, estimated_max_days* integer, payment_expires_at* date-time, confirmed_at* date-time, cancelled_at* date-time, delivered_at* date-time, created_at* date-time, updated_at* date-time, customer_id* integer, customer_email* email, customer_note* string, cancellation_reason* string }`

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/orders/admin/${encodeURIComponent(ids.id)}/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_orders_cancel

**POST** `/api/v1/orders/admin/{id}/cancel/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin orders cancel
Requires orders.order.cancel. Cancel eligible pending orders or confirmed unpaid COD before processing. Release holds or restore consumed stock with an audit movement. No refunds.

Access orders.order.cancel / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `CancelOrder`

Inputs `object { reason* string }`

```json
{
  "reason": "Customer requested cancellation"
}
```


- `200` `OrderList` 

- `400` `OrderError` Invalid parameters or request body.

- `401` `OrderError` Valid JWT required.

- `403` `OrderError` Inactive, locked or missing the required permission.

- `404` `OrderError` Order or page unavailable.

- `429` `OrderError` Order request throttle exceeded.

- `503` `OrderError` Orders temporarily unavailable.

- `409` `OrderError` Ineligible or duplicate transition.

Bind `object { id* uuid, order_number* string, status* OrderStatusEnum, payment_status* OrderFinancialStatusEnum, payment_method* OrderPaymentMethodEnum, currency* string, grand_total* decimal, placed_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "order_number": "Example",
  "status": "PENDING",
  "payment_status": "UNPAID",
  "payment_method": "COD",
  "currency": "Example",
  "grand_total": "1.00",
  "placed_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/orders/admin/${encodeURIComponent(ids.id)}/cancel/`, data: input })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_orders_confirm

**POST** `/api/v1/orders/admin/{id}/confirm/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin orders confirm
Requires orders.order.update. Confirm a pending COD order and consume valid stock holds. No payment capture.

Access orders.order.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OrderList` 

- `400` `OrderError` Invalid parameters or request body.

- `401` `OrderError` Valid JWT required.

- `403` `OrderError` Inactive, locked or missing the required permission.

- `404` `OrderError` Order or page unavailable.

- `429` `OrderError` Order request throttle exceeded.

- `503` `OrderError` Orders temporarily unavailable.

- `409` `OrderError` Ineligible or duplicate transition.

Bind `object { id* uuid, order_number* string, status* OrderStatusEnum, payment_status* OrderFinancialStatusEnum, payment_method* OrderPaymentMethodEnum, currency* string, grand_total* decimal, placed_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "order_number": "Example",
  "status": "PENDING",
  "payment_status": "UNPAID",
  "payment_method": "COD",
  "currency": "Example",
  "grand_total": "1.00",
  "placed_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/orders/admin/${encodeURIComponent(ids.id)}/confirm/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_orders_deliver

**POST** `/api/v1/orders/admin/{id}/deliver/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin orders deliver
Requires orders.order.update. Mark a shipped order delivered without changing payment status.

Access orders.order.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OrderList` 

- `400` `OrderError` Invalid parameters or request body.

- `401` `OrderError` Valid JWT required.

- `403` `OrderError` Inactive, locked or missing the required permission.

- `404` `OrderError` Order or page unavailable.

- `429` `OrderError` Order request throttle exceeded.

- `503` `OrderError` Orders temporarily unavailable.

- `409` `OrderError` Ineligible or duplicate transition.

Bind `object { id* uuid, order_number* string, status* OrderStatusEnum, payment_status* OrderFinancialStatusEnum, payment_method* OrderPaymentMethodEnum, currency* string, grand_total* decimal, placed_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "order_number": "Example",
  "status": "PENDING",
  "payment_status": "UNPAID",
  "payment_method": "COD",
  "currency": "Example",
  "grand_total": "1.00",
  "placed_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/orders/admin/${encodeURIComponent(ids.id)}/deliver/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_orders_history

**GET** `/api/v1/orders/admin/{id}/history/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin orders history
Requires orders.order.view. Chronological events with actor IDs and reasons.

Access orders.order.view / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminOrderHistory[]` 

- `400` `OrderError` Invalid parameters or request body.

- `401` `OrderError` Valid JWT required.

- `403` `OrderError` Inactive, locked or missing the required permission.

- `404` `OrderError` Order or page unavailable.

- `429` `OrderError` Order request throttle exceeded.

- `503` `OrderError` Orders temporarily unavailable.

Bind `object { previous_status* unspecified, new_status* OrderStatusEnum, created_at* date-time, changed_by_id* integer, reason* string }`

Synthetic shape

```json
[
  {
    "previous_status": "Example",
    "new_status": "PENDING",
    "created_at": "2027-01-01T00:00:00Z",
    "changed_by_id": 1,
    "reason": "Example"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/orders/admin/${encodeURIComponent(ids.id)}/history/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_orders_pack

**POST** `/api/v1/orders/admin/{id}/pack/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin orders pack
Requires orders.order.update. Mark a processing order packed.

Access orders.order.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OrderList` 

- `400` `OrderError` Invalid parameters or request body.

- `401` `OrderError` Valid JWT required.

- `403` `OrderError` Inactive, locked or missing the required permission.

- `404` `OrderError` Order or page unavailable.

- `429` `OrderError` Order request throttle exceeded.

- `503` `OrderError` Orders temporarily unavailable.

- `409` `OrderError` Ineligible or duplicate transition.

Bind `object { id* uuid, order_number* string, status* OrderStatusEnum, payment_status* OrderFinancialStatusEnum, payment_method* OrderPaymentMethodEnum, currency* string, grand_total* decimal, placed_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "order_number": "Example",
  "status": "PENDING",
  "payment_status": "UNPAID",
  "payment_method": "COD",
  "currency": "Example",
  "grand_total": "1.00",
  "placed_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/orders/admin/${encodeURIComponent(ids.id)}/pack/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_orders_process

**POST** `/api/v1/orders/admin/{id}/process/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin orders process
Requires orders.order.update. Start processing a confirmed order.

Access orders.order.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OrderList` 

- `400` `OrderError` Invalid parameters or request body.

- `401` `OrderError` Valid JWT required.

- `403` `OrderError` Inactive, locked or missing the required permission.

- `404` `OrderError` Order or page unavailable.

- `429` `OrderError` Order request throttle exceeded.

- `503` `OrderError` Orders temporarily unavailable.

- `409` `OrderError` Ineligible or duplicate transition.

Bind `object { id* uuid, order_number* string, status* OrderStatusEnum, payment_status* OrderFinancialStatusEnum, payment_method* OrderPaymentMethodEnum, currency* string, grand_total* decimal, placed_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "order_number": "Example",
  "status": "PENDING",
  "payment_status": "UNPAID",
  "payment_method": "COD",
  "currency": "Example",
  "grand_total": "1.00",
  "placed_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/orders/admin/${encodeURIComponent(ids.id)}/process/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### admin_orders_ship

**POST** `/api/v1/orders/admin/{id}/ship/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin orders ship
Requires orders.order.update. Mark a packed order shipped.

Access orders.order.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `OrderList` 

- `400` `OrderError` Invalid parameters or request body.

- `401` `OrderError` Valid JWT required.

- `403` `OrderError` Inactive, locked or missing the required permission.

- `404` `OrderError` Order or page unavailable.

- `429` `OrderError` Order request throttle exceeded.

- `503` `OrderError` Orders temporarily unavailable.

- `409` `OrderError` Ineligible or duplicate transition.

Bind `object { id* uuid, order_number* string, status* OrderStatusEnum, payment_status* OrderFinancialStatusEnum, payment_method* OrderPaymentMethodEnum, currency* string, grand_total* decimal, placed_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "order_number": "Example",
  "status": "PENDING",
  "payment_status": "UNPAID",
  "payment_method": "COD",
  "currency": "Example",
  "grand_total": "1.00",
  "placed_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/orders/admin/${encodeURIComponent(ids.id)}/ship/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

## payments

`File unconfirmed`

### admin_marketplace_payments_list

**GET** `/api/v1/admin/payments/marketplace/` / payments / FRONTEND_VERIFICATION_REQUIRED

List marketplace payments (requires payments.marketplace.view; gate-independent)


Access Marketplace / payments.marketplace.view / Bearer JWT / Gates -

No declared request body.

- `200` `AdminMarketplacePaymentList` 

- `400` `MarketplacePaymentError` Invalid input, identifier, or signature.

- `401` `MarketplacePaymentError` Authentication required.

- `403` `MarketplacePaymentError` Insufficient role or permission.

- `404` `MarketplacePaymentError` Feature disabled or payment not found.

- `409` `MarketplacePaymentError` Conflict, expired, partially cancelled, reconciliation required, or COD policy blocked.

- `429` `MarketplacePaymentError` Rate limit exceeded.

- `503` `MarketplacePaymentError` Gateway or payment service unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* AdminMarketplacePaymentSummary[] }`

Synthetic shape

```json
{
  "count": 1,
  "page": 1,
  "page_size": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "order_id": "11111111-1111-4111-8111-111111111111",
      "order_number": "Example",
      "method": "COD",
      "status": "PENDING",
      "currency": "Example",
      "amount": "1.00",
      "captured_amount": "1.00",
      "refunded_amount": "1.00",
      "gateway": "Example",
      "gateway_mode": "Example",
      "gateway_order_state": "NOT_REQUIRED",
      "gateway_order_id": "Example",
      "reconciliation_required": false,
      "created_at": "2027-01-01T00:00:00Z",
      "expires_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/payments/marketplace/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### admin_marketplace_payments_retrieve

**GET** `/api/v1/admin/payments/marketplace/{payment_id}/` / payments / FRONTEND_VERIFICATION_REQUIRED

Retrieve marketplace payment detail (requires payments.marketplace.view)


Access Marketplace / payments.marketplace.view / Bearer JWT / Gates -

Path `payment_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminMarketplacePaymentDetail` 

- `400` `MarketplacePaymentError` Invalid input, identifier, or signature.

- `401` `MarketplacePaymentError` Authentication required.

- `403` `MarketplacePaymentError` Insufficient role or permission.

- `404` `MarketplacePaymentError` Feature disabled or payment not found.

- `409` `MarketplacePaymentError` Conflict, expired, partially cancelled, reconciliation required, or COD policy blocked.

- `429` `MarketplacePaymentError` Rate limit exceeded.

- `503` `MarketplacePaymentError` Gateway or payment service unavailable.

Bind `object { id* uuid, order_id* uuid, order_number* string, method* OrderPaymentMethodEnum, status* PaymentLedgerStatusEnum, currency* string, amount* decimal, captured_amount* decimal, refunded_amount* decimal, gateway* string, gateway_mode* string, gateway_order_state* GatewayOrderStateEnum, gateway_order_id* string, reconciliation_required* boolean, created_at* date-time, expires_at* date-time, reconciliation_reason* string, last_reconciled_at* date-time, order_status* string, order_payment_status* string, attempts* AdminMarketplaceAttempt[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "order_id": "11111111-1111-4111-8111-111111111111",
  "order_number": "Example",
  "method": "COD",
  "status": "PENDING",
  "currency": "Example",
  "amount": "1.00",
  "captured_amount": "1.00",
  "refunded_amount": "1.00",
  "gateway": "Example",
  "gateway_mode": "Example",
  "gateway_order_state": "NOT_REQUIRED",
  "gateway_order_id": "Example",
  "reconciliation_required": false,
  "created_at": "2027-01-01T00:00:00Z",
  "expires_at": "2027-01-01T00:00:00Z",
  "reconciliation_reason": "Example",
  "last_reconciled_at": "2027-01-01T00:00:00Z",
  "order_status": "Example",
  "order_payment_status": "Example",
  "attempts": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "attempt_number": 1,
      "status": "CREATED",
      "is_settlement": false,
      "reconciliation_required": false,
      "created_at": "2027-01-01T00:00:00Z",
      "captured_at": "2027-01-01T00:00:00Z",
      "failed_at": "2027-01-01T00:00:00Z",
      "gateway": "Example",
      "gateway_mode": "Example",
      "gateway_payment_id": "Example",
      "observed_amount_minor": 1,
      "observed_currency": "Example",
      "verification_source": "Example",
      "authorized_at": "2027-01-01T00:00:00Z",
      "gateway_verified_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/payments/marketplace/${encodeURIComponent(ids.payment_id)}/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### admin_marketplace_payments_attempts_list

**GET** `/api/v1/admin/payments/marketplace/{payment_id}/attempts/` / payments / FRONTEND_VERIFICATION_REQUIRED

List attempts for a marketplace payment (requires payments.marketplace.view)


Access Marketplace / payments.marketplace.view / Bearer JWT / Gates -

Path `payment_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminMarketplaceAttempt[]` 

- `400` `MarketplacePaymentError` Invalid input, identifier, or signature.

- `401` `MarketplacePaymentError` Authentication required.

- `403` `MarketplacePaymentError` Insufficient role or permission.

- `404` `MarketplacePaymentError` Feature disabled or payment not found.

- `409` `MarketplacePaymentError` Conflict, expired, partially cancelled, reconciliation required, or COD policy blocked.

- `429` `MarketplacePaymentError` Rate limit exceeded.

- `503` `MarketplacePaymentError` Gateway or payment service unavailable.

Bind `object { id* uuid, attempt_number* integer, status* PaymentAttemptStatusEnum, is_settlement* boolean, reconciliation_required* boolean, created_at* date-time, captured_at* date-time, failed_at* date-time, gateway* string, gateway_mode* string, gateway_payment_id* string, observed_amount_minor* integer, observed_currency* string, verification_source* string, authorized_at* date-time, gateway_verified_at* date-time }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "attempt_number": 1,
    "status": "CREATED",
    "is_settlement": false,
    "reconciliation_required": false,
    "created_at": "2027-01-01T00:00:00Z",
    "captured_at": "2027-01-01T00:00:00Z",
    "failed_at": "2027-01-01T00:00:00Z",
    "gateway": "Example",
    "gateway_mode": "Example",
    "gateway_payment_id": "Example",
    "observed_amount_minor": 1,
    "observed_currency": "Example",
    "verification_source": "Example",
    "authorized_at": "2027-01-01T00:00:00Z",
    "gateway_verified_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/payments/marketplace/${encodeURIComponent(ids.payment_id)}/attempts/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### admin_marketplace_payments_reconcile

**POST** `/api/v1/admin/payments/marketplace/{payment_id}/reconcile/` / payments / FRONTEND_VERIFICATION_REQUIRED

Reconcile marketplace payment or recover UNKNOWN gateway order (gate-independent)
Requires payments.marketplace.reconcile (no superuser bypass). Provide exactly one of gateway_order_id or payment_id.

Access Marketplace / payments.marketplace.reconcile / Bearer JWT / Gates -

Path `payment_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `MarketplacePaymentReconcileInput`

Inputs `object { gateway_order_id string, payment_id string }`

```json
{
  "gateway_order_id": "{{gateway_order_id}}"
}
```


- `200` `AdminMarketplacePaymentDetail` 

- `400` `MarketplacePaymentError` Invalid input, identifier, or signature.

- `401` `MarketplacePaymentError` Authentication required.

- `403` `MarketplacePaymentError` Insufficient role or permission.

- `404` `MarketplacePaymentError` Feature disabled or payment not found.

- `409` `MarketplacePaymentError` Conflict, expired, partially cancelled, reconciliation required, or COD policy blocked.

- `429` `MarketplacePaymentError` Rate limit exceeded.

- `503` `MarketplacePaymentError` Gateway or payment service unavailable.

Bind `object { id* uuid, order_id* uuid, order_number* string, method* OrderPaymentMethodEnum, status* PaymentLedgerStatusEnum, currency* string, amount* decimal, captured_amount* decimal, refunded_amount* decimal, gateway* string, gateway_mode* string, gateway_order_state* GatewayOrderStateEnum, gateway_order_id* string, reconciliation_required* boolean, created_at* date-time, expires_at* date-time, reconciliation_reason* string, last_reconciled_at* date-time, order_status* string, order_payment_status* string, attempts* AdminMarketplaceAttempt[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "order_id": "11111111-1111-4111-8111-111111111111",
  "order_number": "Example",
  "method": "COD",
  "status": "PENDING",
  "currency": "Example",
  "amount": "1.00",
  "captured_amount": "1.00",
  "refunded_amount": "1.00",
  "gateway": "Example",
  "gateway_mode": "Example",
  "gateway_order_state": "NOT_REQUIRED",
  "gateway_order_id": "Example",
  "reconciliation_required": false,
  "created_at": "2027-01-01T00:00:00Z",
  "expires_at": "2027-01-01T00:00:00Z",
  "reconciliation_reason": "Example",
  "last_reconciled_at": "2027-01-01T00:00:00Z",
  "order_status": "Example",
  "order_payment_status": "Example",
  "attempts": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "attempt_number": 1,
      "status": "CREATED",
      "is_settlement": false,
      "reconciliation_required": false,
      "created_at": "2027-01-01T00:00:00Z",
      "captured_at": "2027-01-01T00:00:00Z",
      "failed_at": "2027-01-01T00:00:00Z",
      "gateway": "Example",
      "gateway_mode": "Example",
      "gateway_payment_id": "Example",
      "observed_amount_minor": 1,
      "observed_currency": "Example",
      "verification_source": "Example",
      "authorized_at": "2027-01-01T00:00:00Z",
      "gateway_verified_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/payments/marketplace/${encodeURIComponent(ids.payment_id)}/reconcile/`, data: input })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_admin_list

**GET** `/api/v1/payments/admin/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments admin list
Staff JWT with payments.payment.view. 

Access Staff / payments.payment.view / Bearer JWT / Gates -

Query `method {"enum": ["COD", "ONLINE"], "type": "string", "minLength": 1}, order_id {"type": "string", "format": "uuid"}, ordering {"enum": ["created_at", "-created_at", "amount", "-amount", "updated_at", "-updated_at"], "type": "string", "default": "-created_at", "minLength": 1}, page {"type": "integer", "minimum": 1}, page_size {"type": "integer", "maximum": 100, "minimum": 1}, reconciliation_required {"type": "boolean"}, search {"type": "string", "maxLength": 80, "minLength": 1}, status {"enum": ["PENDING", "AUTHORIZED", "CAPTURED", "FAILED", "EXPIRED", "CANCELLED", "PARTIALLY_REFUNDED", "REFUNDED"], "type": "string", "minLength": 1}`

No declared request body.

- `200` `PaginatedAdminPaymentSummaryList` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "count": 123,
  "next": "http://api.example.org/accounts/?page=4",
  "previous": "http://api.example.org/accounts/?page=2",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "order_id": "22222222-2222-4222-8222-222222222222",
      "method": "ONLINE",
      "amount": "100.00",
      "currency": "INR",
      "status": "PENDING",
      "order_payment_status": "PENDING",
      "retry_eligible": false,
      "attempts": []
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/payments/admin/`, params })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_admin_detail

**GET** `/api/v1/payments/admin/{id}/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments admin detail
Staff JWT with payments.payment.view and payments.transaction.view. 

Access Staff / payments.payment.view + payments.transaction.view / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminPaymentDetail` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "order_id": "22222222-2222-4222-8222-222222222222",
  "method": "ONLINE",
  "amount": "100.00",
  "currency": "INR",
  "status": "PENDING",
  "order_payment_status": "PENDING",
  "retry_eligible": false,
  "attempts": []
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/payments/admin/${encodeURIComponent(ids.id)}/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_cod

**GET** `/api/v1/payments/admin/{id}/cod/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments cod
Staff JWT with payments.cod.view. 

Access Staff / payments.cod.view / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `CollectionDetail` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "collected_amount": "100.00",
  "currency": "INR",
  "status": "RECORDED"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/payments/admin/${encodeURIComponent(ids.id)}/cod/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_cod_dispute

**POST** `/api/v1/payments/admin/{id}/cod/dispute/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments cod dispute
Staff JWT with payments.cod.reconcile. 

Access Staff / payments.cod.reconcile / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ReasonInput`

Inputs `object { reason* string }`

```json
{
  "reason": "AMOUNT_MISMATCH"
}
```


- `200` `CollectionSummary` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "collected_amount": "100.00",
  "currency": "INR",
  "status": "DISPUTED"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/${encodeURIComponent(ids.id)}/cod/dispute/`, data: input })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_cod_reconcile

**POST** `/api/v1/payments/admin/{id}/cod/reconcile/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments cod reconcile
Staff JWT with payments.cod.reconcile. 

Access Staff / payments.cod.reconcile / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `RemittanceInput`

Inputs `object { remittance_reference string }`

```json
{
  "remittance_reference": "remit-01"
}
```


- `200` `CollectionSummary` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "collected_amount": "100.00",
  "currency": "INR",
  "status": "RECONCILED"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/${encodeURIComponent(ids.id)}/cod/reconcile/`, data: input })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_cod_record

**POST** `/api/v1/payments/admin/{id}/cod/record/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments cod record
Staff JWT with payments.cod.record. Use one stable key per observation. Recording does not settle the order.

Access Staff / payments.cod.record / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `RecordInput`

Inputs `object { idempotency_key* string, collected_amount* decimal, currency* string, collection_method* RecordInputCollectionMethodEnum, collector_type* RecordInputCollectorTypeEnum, courier_name string, courier_reference string }`

```json
{
  "idempotency_key": "{{idempotency_key}}",
  "collected_amount": "100.00",
  "currency": "INR",
  "collection_method": "CASH",
  "collector_type": "STAFF"
}
```


- `200` `CollectionSummary` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "collected_amount": "100.00",
  "currency": "INR",
  "status": "RECORDED"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/${encodeURIComponent(ids.id)}/cod/record/`, data: input })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_cod_reject

**POST** `/api/v1/payments/admin/{id}/cod/reject/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments cod reject
Staff JWT with payments.cod.verify. 

Access Staff / payments.cod.verify / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ReasonInput`

Inputs `object { reason* string }`

```json
{
  "reason": "INVALID_REFERENCE"
}
```


- `200` `CollectionSummary` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "collected_amount": "100.00",
  "currency": "INR",
  "status": "REJECTED"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/${encodeURIComponent(ids.id)}/cod/reject/`, data: input })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_cod_verify

**POST** `/api/v1/payments/admin/{id}/cod/verify/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments cod verify
Staff JWT with payments.cod.verify. Requires an independent verifier. No body.

Access Staff / payments.cod.verify / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `CollectionSummary` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "collected_amount": "100.00",
  "currency": "INR",
  "status": "VERIFIED"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/${encodeURIComponent(ids.id)}/cod/verify/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_reconcile

**POST** `/api/v1/payments/admin/{id}/reconcile/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments reconcile
Staff JWT with payments.transaction.reconcile. For COD send an empty object.

Access Staff / payments.transaction.reconcile / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ReconcileInput`

Inputs `object { gateway_payment_id string }`

```json
{
  "gateway_payment_id": "pay_Example"
}
```


- `200` `ReviewResult` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "payment_id": "11111111-1111-4111-8111-111111111111",
  "status": "PENDING",
  "reconciliation_required": true
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/${encodeURIComponent(ids.id)}/reconcile/`, data: input })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_recover

**POST** `/api/v1/payments/admin/{id}/recover/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments recover
Staff JWT with payments.transaction.reconcile. 

Access Staff / payments.transaction.reconcile / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `RecoverInput`

Inputs `object { gateway_order_id* string }`

```json
{
  "gateway_order_id": "{{gateway_order_id}}"
}
```


- `200` `ReviewResult` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "payment_id": "11111111-1111-4111-8111-111111111111",
  "status": "PENDING",
  "reconciliation_required": true
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/${encodeURIComponent(ids.id)}/recover/`, data: input })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_events

**GET** `/api/v1/payments/admin/webhooks/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments events
Staff JWT with payments.webhook.view. 

Access Staff / payments.webhook.view / Bearer JWT / Gates -

Query `event_type {"type": "string", "maxLength": 100, "minLength": 1}, ordering {"enum": ["received_at", "-received_at"], "type": "string", "default": "-received_at", "minLength": 1}, page {"type": "integer", "minimum": 1}, page_size {"type": "integer", "maximum": 100, "minimum": 1}, search {"type": "string", "maxLength": 80, "minLength": 1}, status {"enum": ["RECEIVED", "PROCESSING", "PROCESSED", "IGNORED", "RETRY_PENDING", "DEAD_LETTER"], "type": "string", "minLength": 1}`

No declared request body.

- `200` `PaginatedEventSummaryList` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "count": 123,
  "next": "http://api.example.org/accounts/?page=4",
  "previous": "http://api.example.org/accounts/?page=2",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "event_type": "payment.captured",
      "status": "RETRY_PENDING"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/payments/admin/webhooks/`, params })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_event

**GET** `/api/v1/payments/admin/webhooks/{id}/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments event
Staff JWT with payments.webhook.view. 

Access Staff / payments.webhook.view / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `EventDetail` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "event_type": "payment.captured",
  "status": "RETRY_PENDING"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/payments/admin/webhooks/${encodeURIComponent(ids.id)}/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_event_retry

**POST** `/api/v1/payments/admin/webhooks/{id}/retry/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments event retry
Staff JWT with payments.webhook.retry. Requeue a supported dead letter or deferred refund event. No body.

Access Staff / payments.webhook.retry / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `RetryResult` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "status": "RETRY_PENDING"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/webhooks/${encodeURIComponent(ids.id)}/retry/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

## permissions

`app/admin/permissions/page.js`

### v1_authorization_me_permissions_retrieve

**GET** `/api/v1/authorization/me/permissions/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization me permissions retrieve
Returns the currently authenticated user's active roles and aggregated permissions.
Used by frontend clients to adapt UI buttons and navigation dynamically.

Access Active account / Bearer JWT / Gates -

No declared request body.

- `200` `MyEffectivePermissions` 

Bind `object { is_superuser* boolean, roles* object[], permissions* string[] }`

Synthetic shape

```json
{
  "is_superuser": false,
  "roles": [
    {}
  ],
  "permissions": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/authorization/me/permissions/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_authorization_permissions_list

**GET** `/api/v1/authorization/permissions/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization permissions list
List all granular system permissions.
Supports filtering by module via query parameter `?module=catalog`.

Access authorization.permission.view / Bearer JWT / Gates -

No declared request body.

- `200` `Permission[]` 

Bind `object { id* uuid, name* string, code* string, description string, module* string, action* string, is_active boolean, created_at* date-time }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "name": "Example",
    "code": "Example",
    "description": "Example",
    "module": "Example",
    "action": "Example",
    "is_active": false,
    "created_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/authorization/permissions/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_authorization_roles_list

**GET** `/api/v1/authorization/roles/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization roles list
List all available roles or create a new custom role.
- Requires 'authorization.role.view' to list.
- Requires 'authorization.role.create' to create.

Access authorization.role.view / Bearer JWT / Gates -

No declared request body.

- `200` `Role[]` 

Bind `object { id* uuid, name* string, code* string, description string, is_system_role* boolean, is_active boolean, permission_count* integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "name": "Example",
    "code": "Example",
    "description": "Example",
    "is_system_role": false,
    "is_active": false,
    "permission_count": 1,
    "created_at": "2027-01-01T00:00:00Z",
    "updated_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/authorization/roles/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_authorization_roles_create

**POST** `/api/v1/authorization/roles/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization roles create
List all available roles or create a new custom role.
- Requires 'authorization.role.view' to list.
- Requires 'authorization.role.create' to create.

Access authorization.role.create / Bearer JWT / Gates -

Send `application/json` / `Role`

Inputs `object { id* uuid, name* string, code* string, description string, is_system_role* boolean, is_active boolean, permission_count* integer, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "Example",
  "code": "{{code}}"
}
```


- `201` `Role` 

Bind `object { id* uuid, name* string, code* string, description string, is_system_role* boolean, is_active boolean, permission_count* integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "description": "Example",
  "is_system_role": false,
  "is_active": false,
  "permission_count": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/authorization/roles/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_authorization_roles_retrieve

**GET** `/api/v1/authorization/roles/{id}/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization roles retrieve
Retrieve, update, or delete a role.
System roles cannot be deleted or have their unique code altered.

Access authorization.role.view / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `RoleDetail` 

Bind `object { id* uuid, name* string, code* string, description string, is_system_role* boolean, is_active boolean, permission_count* integer, created_at* date-time, updated_at* date-time, permissions* Permission[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "description": "Example",
  "is_system_role": false,
  "is_active": false,
  "permission_count": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z",
  "permissions": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "code": "Example",
      "description": "Example",
      "module": "Example",
      "action": "Example",
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/authorization/roles/${encodeURIComponent(ids.id)}/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_authorization_roles_update

**PUT** `/api/v1/authorization/roles/{id}/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization roles update
Retrieve, update, or delete a role.
System roles cannot be deleted or have their unique code altered.

Access authorization.role.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `RoleDetail`

Inputs `object { id* uuid, name* string, code* string, description string, is_system_role* boolean, is_active boolean, permission_count* integer, created_at* date-time, updated_at* date-time, permissions* Permission[] }`

```json
{
  "name": "Example",
  "code": "{{code}}"
}
```


- `200` `RoleDetail` 

Bind `object { id* uuid, name* string, code* string, description string, is_system_role* boolean, is_active boolean, permission_count* integer, created_at* date-time, updated_at* date-time, permissions* Permission[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "description": "Example",
  "is_system_role": false,
  "is_active": false,
  "permission_count": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z",
  "permissions": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "code": "Example",
      "description": "Example",
      "module": "Example",
      "action": "Example",
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/authorization/roles/${encodeURIComponent(ids.id)}/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_authorization_roles_partial_update

**PATCH** `/api/v1/authorization/roles/{id}/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization roles partial update
Retrieve, update, or delete a role.
System roles cannot be deleted or have their unique code altered.

Access authorization.role.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedRoleDetail`

Inputs `object { id uuid, name string, code string, description string, is_system_role boolean, is_active boolean, permission_count integer, created_at date-time, updated_at date-time, permissions Permission[] }`

```json
{
  "name": "Example"
}
```


- `200` `RoleDetail` 

Bind `object { id* uuid, name* string, code* string, description string, is_system_role* boolean, is_active boolean, permission_count* integer, created_at* date-time, updated_at* date-time, permissions* Permission[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "description": "Example",
  "is_system_role": false,
  "is_active": false,
  "permission_count": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z",
  "permissions": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "code": "Example",
      "description": "Example",
      "module": "Example",
      "action": "Example",
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/authorization/roles/${encodeURIComponent(ids.id)}/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_authorization_roles_destroy

**DELETE** `/api/v1/authorization/roles/{id}/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization roles destroy
Retrieve, update, or delete a role.
System roles cannot be deleted or have their unique code altered.

Access authorization.role.delete / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `204` `no declared schema` No response body

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/authorization/roles/${encodeURIComponent(ids.id)}/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_authorization_roles_permissions_create

**POST** `/api/v1/authorization/roles/{role_id}/permissions/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization roles permissions create
Synchronizes permissions assigned to a specific role.
Replaces existing role permissions with the provided list of permission codes.

Access authorization.role.manage_permissions / Bearer JWT / Gates -

Path `role_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `RolePermissionAssign`

Inputs `object { permission_codes* string[] }`

```json
{
  "permission_codes": [
    "{{permission_codes}}"
  ]
}
```


- `200` `RoleDetail` 

Bind `object { id* uuid, name* string, code* string, description string, is_system_role* boolean, is_active boolean, permission_count* integer, created_at* date-time, updated_at* date-time, permissions* Permission[] }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "description": "Example",
  "is_system_role": false,
  "is_active": false,
  "permission_count": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z",
  "permissions": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "code": "Example",
      "description": "Example",
      "module": "Example",
      "action": "Example",
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/authorization/roles/${encodeURIComponent(ids.role_id)}/permissions/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_authorization_users_roles_list

**GET** `/api/v1/authorization/users/{user_id}/roles/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization users roles list
List all role assignments for a specific user.

Access authorization.user_role.view / Bearer JWT / Gates -

Path `user_id* {"type": "integer"}`

No declared request body.

- `200` `UserRoleAssignment[]` 

Bind `object { id* uuid, user* integer, user_email* email, role* uuid, role_code* string, role_name* string, is_active boolean, assigned_at* date-time, assigned_by integer, assigned_by_email* email, expires_at date-time, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "user": 1,
    "user_email": "demo@example.invalid",
    "role": "11111111-1111-4111-8111-111111111111",
    "role_code": "Example",
    "role_name": "Example",
    "is_active": false,
    "assigned_at": "2027-01-01T00:00:00Z",
    "assigned_by": 1,
    "assigned_by_email": "demo@example.invalid",
    "expires_at": "2027-01-01T00:00:00Z",
    "created_at": "2027-01-01T00:00:00Z",
    "updated_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/authorization/users/${encodeURIComponent(ids.user_id)}/roles/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_authorization_users_roles_destroy

**DELETE** `/api/v1/authorization/users/{user_id}/roles/{role_id}/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization users roles destroy
Revokes/deactivates a role from a user.
Protects against removing the last active Store Owner.

Access authorization.user_role.remove / Bearer JWT / Gates -

Path `role_id* {"type": "string", "format": "uuid"}, user_id* {"type": "integer"}`

No declared request body.

- `200` `no declared schema` Role revoked successfully.

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/authorization/users/${encodeURIComponent(ids.user_id)}/roles/${encodeURIComponent(ids.role_id)}/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_authorization_users_roles_assign_create

**POST** `/api/v1/authorization/users/{user_id}/roles/assign/` / authorization / FRONTEND_VERIFICATION_REQUIRED

v1 authorization users roles assign create
Assigns a dynamic role to a user.
Enforces security rules (e.g. Store Owner assignment protection).

Access authorization.user_role.assign / Bearer JWT / Gates -

Path `user_id* {"type": "integer"}`

Send `application/json` / `UserRoleAssignInput`

Inputs `object { role_code* string, expires_at date-time }`

```json
{
  "role_code": "{{role_code}}"
}
```


- `201` `UserRoleAssignment` 

Bind `object { id* uuid, user* integer, user_email* email, role* uuid, role_code* string, role_name* string, is_active boolean, assigned_at* date-time, assigned_by integer, assigned_by_email* email, expires_at date-time, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "user": 1,
  "user_email": "demo@example.invalid",
  "role": "11111111-1111-4111-8111-111111111111",
  "role_code": "Example",
  "role_name": "Example",
  "is_active": false,
  "assigned_at": "2027-01-01T00:00:00Z",
  "assigned_by": 1,
  "assigned_by_email": "demo@example.invalid",
  "expires_at": "2027-01-01T00:00:00Z",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/authorization/users/${encodeURIComponent(ids.user_id)}/roles/assign/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

## products

`app/admin/products/page.js`

### v1_admin_offers_list

**GET** `/api/v1/admin/offers/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List vendor offers (filterable; excludes conflicted memberships)


Access Marketplace / catalog.offer.view / Bearer JWT / Gates -

Query `admin_suspended {"type": "boolean"}, product_id {"type": "string", "format": "uuid"}, seller_disabled {"type": "boolean"}, status {"type": "string"}, variant_id {"type": "string", "format": "uuid"}, vendor_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminOfferSummary[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, vendor_eligible* boolean, target_visible* boolean, is_customer_purchasable* boolean, latest_submission* AdminReviewEntry, latest_event* AdminEventEntry, available_admin_actions* string[] }`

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
    "vendor_eligible": false,
    "target_visible": false,
    "is_customer_purchasable": false,
    "latest_submission": {
      "id": "11111111-1111-4111-8111-111111111111",
      "revision": 1,
      "status": "Example",
      "submitted_by_id": 1,
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_by_id": 1,
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    },
    "latest_event": {
      "id": "11111111-1111-4111-8111-111111111111",
      "sequence": 1,
      "action": "Example",
      "actor_id": 1,
      "withdrawal_id": "11111111-1111-4111-8111-111111111111",
      "reason": "Example",
      "created_at": "2027-01-01T00:00:00Z"
    },
    "available_admin_actions": [
      "Example"
    ]
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/offers/`, params })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### v1_admin_offers_retrieve

**GET** `/api/v1/admin/offers/{offer_id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve administrative offer details


Access Marketplace / catalog.offer.view / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, vendor_eligible* boolean, target_visible* boolean, is_customer_purchasable* boolean, latest_submission* AdminReviewEntry, latest_event* AdminEventEntry, available_admin_actions* string[] }`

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
  "vendor_eligible": false,
  "target_visible": false,
  "is_customer_purchasable": false,
  "latest_submission": {
    "id": "11111111-1111-4111-8111-111111111111",
    "revision": 1,
    "status": "Example",
    "submitted_by_id": 1,
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_by_id": 1,
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "latest_event": {
    "id": "11111111-1111-4111-8111-111111111111",
    "sequence": 1,
    "action": "Example",
    "actor_id": 1,
    "withdrawal_id": "11111111-1111-4111-8111-111111111111",
    "reason": "Example",
    "created_at": "2027-01-01T00:00:00Z"
  },
  "available_admin_actions": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/offers/${encodeURIComponent(ids.offer_id)}/` })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### v1_admin_offers_approve_create

**POST** `/api/v1/admin/offers/{offer_id}/approve/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Approve a pending vendor offer (does not publish)


Access Marketplace / catalog.offer.approve / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `AdminOfferApprove`

Inputs `object { review_id uuid }`

```json
{
  "review_id": "{{review_id}}"
}
```


- `200` `AdminOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, vendor_eligible* boolean, target_visible* boolean, is_customer_purchasable* boolean, latest_submission* AdminReviewEntry, latest_event* AdminEventEntry, available_admin_actions* string[] }`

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
  "vendor_eligible": false,
  "target_visible": false,
  "is_customer_purchasable": false,
  "latest_submission": {
    "id": "11111111-1111-4111-8111-111111111111",
    "revision": 1,
    "status": "Example",
    "submitted_by_id": 1,
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_by_id": 1,
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "latest_event": {
    "id": "11111111-1111-4111-8111-111111111111",
    "sequence": 1,
    "action": "Example",
    "actor_id": 1,
    "withdrawal_id": "11111111-1111-4111-8111-111111111111",
    "reason": "Example",
    "created_at": "2027-01-01T00:00:00Z"
  },
  "available_admin_actions": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/offers/${encodeURIComponent(ids.offer_id)}/approve/`, data: input })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### v1_admin_offers_history_retrieve

**GET** `/api/v1/admin/offers/{offer_id}/history/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve full review and lifecycle event history


Access Marketplace / catalog.offer.view_history / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminOfferHistory` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, reviews* AdminReviewEntry[], events* AdminEventEntry[] }`

Synthetic shape

```json
{
  "offer_id": "11111111-1111-4111-8111-111111111111",
  "vendor_id": "11111111-1111-4111-8111-111111111111",
  "reviews": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "revision": 1,
      "status": "Example",
      "submitted_by_id": 1,
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_by_id": 1,
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    }
  ],
  "events": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "sequence": 1,
      "action": "Example",
      "actor_id": 1,
      "withdrawal_id": "11111111-1111-4111-8111-111111111111",
      "reason": "Example",
      "created_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/offers/${encodeURIComponent(ids.offer_id)}/history/` })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### v1_admin_offers_reject_create

**POST** `/api/v1/admin/offers/{offer_id}/reject/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Reject a pending vendor offer (mandatory reason)


Access Marketplace / catalog.offer.reject / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `AdminOfferReject`

Inputs `object { rejection_reason* string, review_id uuid }`

```json
{
  "rejection_reason": "Example"
}
```


- `200` `AdminOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, vendor_eligible* boolean, target_visible* boolean, is_customer_purchasable* boolean, latest_submission* AdminReviewEntry, latest_event* AdminEventEntry, available_admin_actions* string[] }`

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
  "vendor_eligible": false,
  "target_visible": false,
  "is_customer_purchasable": false,
  "latest_submission": {
    "id": "11111111-1111-4111-8111-111111111111",
    "revision": 1,
    "status": "Example",
    "submitted_by_id": 1,
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_by_id": 1,
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "latest_event": {
    "id": "11111111-1111-4111-8111-111111111111",
    "sequence": 1,
    "action": "Example",
    "actor_id": 1,
    "withdrawal_id": "11111111-1111-4111-8111-111111111111",
    "reason": "Example",
    "created_at": "2027-01-01T00:00:00Z"
  },
  "available_admin_actions": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/offers/${encodeURIComponent(ids.offer_id)}/reject/`, data: input })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### v1_admin_offers_suspend_create

**POST** `/api/v1/admin/offers/{offer_id}/suspend/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Administratively suspend an offer (mandatory reason)


Access Marketplace / catalog.offer.suspend / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `AdminOfferReason`

Inputs `object { reason* string }`

```json
{
  "reason": "Example"
}
```


- `200` `AdminOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, vendor_eligible* boolean, target_visible* boolean, is_customer_purchasable* boolean, latest_submission* AdminReviewEntry, latest_event* AdminEventEntry, available_admin_actions* string[] }`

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
  "vendor_eligible": false,
  "target_visible": false,
  "is_customer_purchasable": false,
  "latest_submission": {
    "id": "11111111-1111-4111-8111-111111111111",
    "revision": 1,
    "status": "Example",
    "submitted_by_id": 1,
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_by_id": 1,
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "latest_event": {
    "id": "11111111-1111-4111-8111-111111111111",
    "sequence": 1,
    "action": "Example",
    "actor_id": 1,
    "withdrawal_id": "11111111-1111-4111-8111-111111111111",
    "reason": "Example",
    "created_at": "2027-01-01T00:00:00Z"
  },
  "available_admin_actions": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/offers/${encodeURIComponent(ids.offer_id)}/suspend/`, data: input })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### v1_admin_offers_unsuspend_create

**POST** `/api/v1/admin/offers/{offer_id}/unsuspend/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Lift administrative suspension (mandatory reason; preserves seller availability)


Access Marketplace / catalog.offer.unsuspend / Bearer JWT / Gates -

Path `offer_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `AdminOfferReason`

Inputs `object { reason* string }`

```json
{
  "reason": "Example"
}
```


- `200` `AdminOfferSummary` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, vendor_eligible* boolean, target_visible* boolean, is_customer_purchasable* boolean, latest_submission* AdminReviewEntry, latest_event* AdminEventEntry, available_admin_actions* string[] }`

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
  "vendor_eligible": false,
  "target_visible": false,
  "is_customer_purchasable": false,
  "latest_submission": {
    "id": "11111111-1111-4111-8111-111111111111",
    "revision": 1,
    "status": "Example",
    "submitted_by_id": 1,
    "submitted_at": "2027-01-01T00:00:00Z",
    "reviewed_by_id": 1,
    "reviewed_at": "2027-01-01T00:00:00Z",
    "rejection_reason": "Example"
  },
  "latest_event": {
    "id": "11111111-1111-4111-8111-111111111111",
    "sequence": 1,
    "action": "Example",
    "actor_id": 1,
    "withdrawal_id": "11111111-1111-4111-8111-111111111111",
    "reason": "Example",
    "created_at": "2027-01-01T00:00:00Z"
  },
  "available_admin_actions": [
    "Example"
  ]
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/offers/${encodeURIComponent(ids.offer_id)}/unsuspend/`, data: input })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### v1_admin_offers_pending_list

**GET** `/api/v1/admin/offers/pending/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List offers awaiting review (oldest submission first)


Access Marketplace / catalog.offer.view / Bearer JWT / Gates -

Query `product_id {"type": "string", "format": "uuid"}, variant_id {"type": "string", "format": "uuid"}, vendor_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminOfferSummary[]` 

- `400` `object { code string, detail string }` Invalid input or filter.

- `401` `object { code string, detail string }` Authentication required.

- `403` `object { code string, detail string }` Permission denied.

- `404` `object { code string, detail string }` Resource not found or inaccessible.

- `409` `object { code string, detail string }` Lifecycle, duplicate, or pricing conflict.

Bind `object { offer_id* uuid, vendor_id* uuid, product_id* uuid, variant_id* uuid, seller_sku* string, status* string, seller_disabled* boolean, admin_suspended* boolean, vendor_eligible* boolean, target_visible* boolean, is_customer_purchasable* boolean, latest_submission* AdminReviewEntry, latest_event* AdminEventEntry, available_admin_actions* string[] }`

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
    "vendor_eligible": false,
    "target_visible": false,
    "is_customer_purchasable": false,
    "latest_submission": {
      "id": "11111111-1111-4111-8111-111111111111",
      "revision": 1,
      "status": "Example",
      "submitted_by_id": 1,
      "submitted_at": "2027-01-01T00:00:00Z",
      "reviewed_by_id": 1,
      "reviewed_at": "2027-01-01T00:00:00Z",
      "rejection_reason": "Example"
    },
    "latest_event": {
      "id": "11111111-1111-4111-8111-111111111111",
      "sequence": 1,
      "action": "Example",
      "actor_id": 1,
      "withdrawal_id": "11111111-1111-4111-8111-111111111111",
      "reason": "Example",
      "created_at": "2027-01-01T00:00:00Z"
    },
    "available_admin_actions": [
      "Example"
    ]
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/offers/pending/`, params })
```

[Module collection](admin_offers_inventory.postman_collection.json)

### v1_catalog_attribute_options_list

**GET** `/api/v1/catalog/attribute-options/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List attribute options
API for managing options for Select/MultiSelect attributes.

Access Public subset / No token required / Gates -

Query `attribute {"type": "string"}, is_active {"type": "boolean"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}`

No declared request body.

- `200` `PaginatedAttributeOptionList` 

Bind `object { count* integer, next uri, previous uri, results* AttributeOption[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "attribute": "11111111-1111-4111-8111-111111111111",
      "label": "Example",
      "value": "Example",
      "display_order": 1,
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/attribute-options/`, params })
```


### v1_catalog_attribute_options_create

**POST** `/api/v1/catalog/attribute-options/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Create option for attribute
API for managing options for Select/MultiSelect attributes.

Access catalog.category.manage / Bearer JWT / Gates -

Send `application/json` / `AttributeOption`

Inputs `object { id* uuid, attribute uuid, label* string, value* string, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "attribute": "{{attribute_id}}",
  "label": "{{label}}",
  "value": "{{value}}"
}
```


- `201` `AttributeOption` 

Bind `object { id* uuid, attribute uuid, label* string, value* string, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "attribute": "11111111-1111-4111-8111-111111111111",
  "label": "Example",
  "value": "Example",
  "display_order": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/attribute-options/`, data: input })
```


### v1_catalog_attribute_options_retrieve

**GET** `/api/v1/catalog/attribute-options/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve option detail
API for managing options for Select/MultiSelect attributes.

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AttributeOption` 

Bind `object { id* uuid, attribute uuid, label* string, value* string, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "attribute": "11111111-1111-4111-8111-111111111111",
  "label": "Example",
  "value": "Example",
  "display_order": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/attribute-options/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_attribute_options_update

**PUT** `/api/v1/catalog/attribute-options/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update option
API for managing options for Select/MultiSelect attributes.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `AttributeOption`

Inputs `object { id* uuid, attribute uuid, label* string, value* string, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "label": "{{label}}",
  "value": "{{value}}"
}
```


- `200` `AttributeOption` 

Bind `object { id* uuid, attribute uuid, label* string, value* string, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "attribute": "11111111-1111-4111-8111-111111111111",
  "label": "Example",
  "value": "Example",
  "display_order": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/catalog/attribute-options/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_attribute_options_partial_update

**PATCH** `/api/v1/catalog/attribute-options/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

v1 catalog attribute options partial update
API for managing options for Select/MultiSelect attributes.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedAttributeOption`

Inputs `object { id uuid, attribute uuid, label string, value string, display_order integer, is_active boolean, created_at date-time, updated_at date-time }`

```json
{
  "attribute": "{{attribute_id}}"
}
```


- `200` `AttributeOption` 

Bind `object { id* uuid, attribute uuid, label* string, value* string, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "attribute": "11111111-1111-4111-8111-111111111111",
  "label": "Example",
  "value": "Example",
  "display_order": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/catalog/attribute-options/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_attribute_options_destroy

**DELETE** `/api/v1/catalog/attribute-options/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Delete option
API for managing options for Select/MultiSelect attributes.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `204` `no declared schema` No response body

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/catalog/attribute-options/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_attributes_list

**GET** `/api/v1/catalog/attributes/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List attribute definitions
Retrieves a paginated list of all platform attribute definitions and their options.

Access Public subset / No token required / Gates -

Query `code {"type": "string"}, data_type {"type": "string"}, is_active {"type": "boolean"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}`

No declared request body.

- `200` `PaginatedAttributeDefinitionList` 

Bind `object { count* integer, next uri, previous uri, results* AttributeDefinition[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "code": "Example",
      "data_type": "text",
      "description": "Example",
      "unit": "Example",
      "is_active": false,
      "options": [
        {
          "id": "11111111-1111-4111-8111-111111111111",
          "attribute": "11111111-1111-4111-8111-111111111111",
          "label": "Example",
          "value": "Example",
          "display_order": 1,
          "is_active": false,
          "created_at": "2027-01-01T00:00:00Z",
          "updated_at": "2027-01-01T00:00:00Z"
        }
      ],
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/attributes/`, params })
```


### v1_catalog_attributes_create

**POST** `/api/v1/catalog/attributes/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Create attribute definition
API for managing master Attribute Definitions.

Access catalog.category.manage / Bearer JWT / Gates -

Send `application/json` / `AttributeDefinition`

Inputs `object { id* uuid, name* string, code unspecified, data_type DataTypeEnum, description string, unit string, is_active boolean, options* AttributeOption[], created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}"
}
```


- `201` `AttributeDefinition` 

Bind `object { id* uuid, name* string, code unspecified, data_type DataTypeEnum, description string, unit string, is_active boolean, options* AttributeOption[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "data_type": "text",
  "description": "Example",
  "unit": "Example",
  "is_active": false,
  "options": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "attribute": "11111111-1111-4111-8111-111111111111",
      "label": "Example",
      "value": "Example",
      "display_order": 1,
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/attributes/`, data: input })
```


### v1_catalog_attributes_retrieve

**GET** `/api/v1/catalog/attributes/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve attribute definition
API for managing master Attribute Definitions.

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AttributeDefinition` 

Bind `object { id* uuid, name* string, code unspecified, data_type DataTypeEnum, description string, unit string, is_active boolean, options* AttributeOption[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "data_type": "text",
  "description": "Example",
  "unit": "Example",
  "is_active": false,
  "options": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "attribute": "11111111-1111-4111-8111-111111111111",
      "label": "Example",
      "value": "Example",
      "display_order": 1,
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/attributes/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_attributes_update

**PUT** `/api/v1/catalog/attributes/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update attribute definition
API for managing master Attribute Definitions.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `AttributeDefinition`

Inputs `object { id* uuid, name* string, code unspecified, data_type DataTypeEnum, description string, unit string, is_active boolean, options* AttributeOption[], created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}"
}
```


- `200` `AttributeDefinition` 

Bind `object { id* uuid, name* string, code unspecified, data_type DataTypeEnum, description string, unit string, is_active boolean, options* AttributeOption[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "data_type": "text",
  "description": "Example",
  "unit": "Example",
  "is_active": false,
  "options": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "attribute": "11111111-1111-4111-8111-111111111111",
      "label": "Example",
      "value": "Example",
      "display_order": 1,
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/catalog/attributes/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_attributes_partial_update

**PATCH** `/api/v1/catalog/attributes/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

v1 catalog attributes partial update
API for managing master Attribute Definitions.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedAttributeDefinition`

Inputs `object { id uuid, name string, code unspecified, data_type DataTypeEnum, description string, unit string, is_active boolean, options AttributeOption[], created_at date-time, updated_at date-time }`

```json
{
  "name": "{{name}}"
}
```


- `200` `AttributeDefinition` 

Bind `object { id* uuid, name* string, code unspecified, data_type DataTypeEnum, description string, unit string, is_active boolean, options* AttributeOption[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "data_type": "text",
  "description": "Example",
  "unit": "Example",
  "is_active": false,
  "options": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "attribute": "11111111-1111-4111-8111-111111111111",
      "label": "Example",
      "value": "Example",
      "display_order": 1,
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/catalog/attributes/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_attributes_destroy

**DELETE** `/api/v1/catalog/attributes/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Delete attribute definition
API for managing master Attribute Definitions.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `204` `no declared schema` No response body

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/catalog/attributes/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_brands_list

**GET** `/api/v1/catalog/brands/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List brands
Retrieves a paginated list of brands/manufacturers. Public clients see active brands only. Authorized staff possessing 'catalog.category.manage' see all brands and can filter by is_active. products_count is optimized via query prefetch/annotation.

Access Public subset / No token required / Gates -

Query `is_active {"type": "boolean"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}, slug {"type": "string"}`

No declared request body.

- `200` `PaginatedBrandList` 

Bind `object { count* integer, next uri, previous uri, results* Brand[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "slug": "Example",
      "description": "Example",
      "logo": "https://example.invalid/",
      "is_active": false,
      "products_count": 1,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/brands/`, params })
```


### v1_catalog_brands_create

**POST** `/api/v1/catalog/brands/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Create a new brand
Creates a new brand profile. Restricted to staff with 'catalog.category.manage'.

Access catalog.category.manage / Bearer JWT / Gates -

Send `application/json` / `Brand`

Inputs `object { id* uuid, name* string, slug unspecified, description string, logo uri, is_active boolean, products_count* integer, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}"
}
```


- `201` `Brand` 

Bind `object { id* uuid, name* string, slug unspecified, description string, logo uri, is_active boolean, products_count* integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "description": "Example",
  "logo": "https://example.invalid/",
  "is_active": false,
  "products_count": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/brands/`, data: input })
```


### v1_catalog_brands_retrieve

**GET** `/api/v1/catalog/brands/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve brand details
Retrieves detailed profile information for a single brand by UUID. Public clients receive 404 for inactive brands.

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `Brand` 

Bind `object { id* uuid, name* string, slug unspecified, description string, logo uri, is_active boolean, products_count* integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "description": "Example",
  "logo": "https://example.invalid/",
  "is_active": false,
  "products_count": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/brands/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_brands_update

**PUT** `/api/v1/catalog/brands/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update a brand (Full)
Replaces all editable fields of a brand. Restricted to staff with 'catalog.category.manage'.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `Brand`

Inputs `object { id* uuid, name* string, slug unspecified, description string, logo uri, is_active boolean, products_count* integer, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}"
}
```


- `200` `Brand` 

Bind `object { id* uuid, name* string, slug unspecified, description string, logo uri, is_active boolean, products_count* integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "description": "Example",
  "logo": "https://example.invalid/",
  "is_active": false,
  "products_count": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/catalog/brands/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_brands_partial_update

**PATCH** `/api/v1/catalog/brands/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update a brand (Partial)
Updates specific fields of a brand. Restricted to staff with 'catalog.category.manage'.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedBrand`

Inputs `object { id uuid, name string, slug unspecified, description string, logo uri, is_active boolean, products_count integer, created_at date-time, updated_at date-time }`

```json
{
  "name": "{{name}}"
}
```


- `200` `Brand` 

Bind `object { id* uuid, name* string, slug unspecified, description string, logo uri, is_active boolean, products_count* integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "description": "Example",
  "logo": "https://example.invalid/",
  "is_active": false,
  "products_count": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/catalog/brands/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_brands_destroy

**DELETE** `/api/v1/catalog/brands/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Delete a brand
Deletes an existing brand. Safely handles RESTRICT relationships: returns 409 Conflict if brand is associated with products.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `204` `no declared schema` No response body

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/catalog/brands/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_categories_list

**GET** `/api/v1/catalog/categories/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List categories
Retrieves a paginated list of categories. Public clients see active categories only. Authorized staff possessing 'catalog.category.manage' see all categories and can filter by is_active.

Access Public subset / No token required / Gates -

Query `is_active {"type": "boolean"}, is_root {"type": "boolean"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, parent {"type": "string"}, search {"type": "string"}, slug {"type": "string"}`

No declared request body.

- `200` `PaginatedCategoryList` 

Bind `object { count* integer, next uri, previous uri, results* Category[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "slug": "Example",
      "description": "Example",
      "image": "https://example.invalid/",
      "parent": "11111111-1111-4111-8111-111111111111",
      "parent_name": "Example",
      "parent_slug": "Example",
      "ancestors": [
        {}
      ],
      "is_active": false,
      "display_order": 1,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/categories/`, params })
```


### v1_catalog_categories_create

**POST** `/api/v1/catalog/categories/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Create a new category
Creates a new category. Restricted to staff with 'catalog.category.manage'.

Access catalog.category.manage / Bearer JWT / Gates -

Send `application/json` / `Category`

Inputs `object { id* uuid, name* string, slug unspecified, description string, image uri, parent uuid, parent_name* string, parent_slug* string, ancestors* object[], is_active boolean, display_order integer, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}"
}
```


- `201` `Category` 

Bind `object { id* uuid, name* string, slug unspecified, description string, image uri, parent uuid, parent_name* string, parent_slug* string, ancestors* object[], is_active boolean, display_order integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "description": "Example",
  "image": "https://example.invalid/",
  "parent": "11111111-1111-4111-8111-111111111111",
  "parent_name": "Example",
  "parent_slug": "Example",
  "ancestors": [
    {}
  ],
  "is_active": false,
  "display_order": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/categories/`, data: input })
```


### v1_catalog_categories_retrieve

**GET** `/api/v1/catalog/categories/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve category details
Retrieves detailed information for a single category by UUID. Public clients receive 404 for inactive categories.

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `Category` 

Bind `object { id* uuid, name* string, slug unspecified, description string, image uri, parent uuid, parent_name* string, parent_slug* string, ancestors* object[], is_active boolean, display_order integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "description": "Example",
  "image": "https://example.invalid/",
  "parent": "11111111-1111-4111-8111-111111111111",
  "parent_name": "Example",
  "parent_slug": "Example",
  "ancestors": [
    {}
  ],
  "is_active": false,
  "display_order": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/categories/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_categories_update

**PUT** `/api/v1/catalog/categories/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update a category (Full)
Replaces all editable fields of a category. Restricted to staff with 'catalog.category.manage'.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `Category`

Inputs `object { id* uuid, name* string, slug unspecified, description string, image uri, parent uuid, parent_name* string, parent_slug* string, ancestors* object[], is_active boolean, display_order integer, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}"
}
```


- `200` `Category` 

Bind `object { id* uuid, name* string, slug unspecified, description string, image uri, parent uuid, parent_name* string, parent_slug* string, ancestors* object[], is_active boolean, display_order integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "description": "Example",
  "image": "https://example.invalid/",
  "parent": "11111111-1111-4111-8111-111111111111",
  "parent_name": "Example",
  "parent_slug": "Example",
  "ancestors": [
    {}
  ],
  "is_active": false,
  "display_order": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/catalog/categories/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_categories_partial_update

**PATCH** `/api/v1/catalog/categories/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update a category (Partial)
Updates specific fields of a category. Restricted to staff with 'catalog.category.manage'.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedCategory`

Inputs `object { id uuid, name string, slug unspecified, description string, image uri, parent uuid, parent_name string, parent_slug string, ancestors object[], is_active boolean, display_order integer, created_at date-time, updated_at date-time }`

```json
{
  "name": "{{name}}"
}
```


- `200` `Category` 

Bind `object { id* uuid, name* string, slug unspecified, description string, image uri, parent uuid, parent_name* string, parent_slug* string, ancestors* object[], is_active boolean, display_order integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "description": "Example",
  "image": "https://example.invalid/",
  "parent": "11111111-1111-4111-8111-111111111111",
  "parent_name": "Example",
  "parent_slug": "Example",
  "ancestors": [
    {}
  ],
  "is_active": false,
  "display_order": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/catalog/categories/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_categories_destroy

**DELETE** `/api/v1/catalog/categories/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Delete a category
Deletes an existing category. Safely handles RESTRICT relationships: returns 409 Conflict if category contains subcategories or products.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `204` `no declared schema` No response body

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/catalog/categories/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_categories_configuration_retrieve

**GET** `/api/v1/catalog/categories/{id}/configuration/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve dynamic category configuration
Returns dynamic form configuration (attributes, data types, units, options) for product creation.

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `CategoryConfiguration` 

Bind `object { category_id* uuid, category_name* string, category_slug* string, attributes* object[] }`

Synthetic shape

```json
{
  "category_id": "11111111-1111-4111-8111-111111111111",
  "category_name": "Example",
  "category_slug": "Example",
  "attributes": [
    {}
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/categories/${encodeURIComponent(ids.id)}/configuration/` })
```


### v1_catalog_category_attributes_list

**GET** `/api/v1/catalog/category-attributes/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List category attribute mappings
API for managing Category-Attribute mappings.

Access Public subset / No token required / Gates -

Query `attribute {"type": "string"}, category {"type": "string"}, is_filterable {"type": "boolean"}, is_variant_attribute {"type": "boolean"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}`

No declared request body.

- `200` `PaginatedCategoryAttributeList` 

Bind `object { count* integer, next uri, previous uri, results* CategoryAttribute[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "category": "11111111-1111-4111-8111-111111111111",
      "category_name": "Example",
      "attribute": "11111111-1111-4111-8111-111111111111",
      "attribute_name": "Example",
      "attribute_code": "Example",
      "data_type": "Example",
      "unit": "Example",
      "is_required": false,
      "is_filterable": false,
      "is_searchable": false,
      "is_variant_attribute": false,
      "display_order": 1,
      "validation_config": "Example",
      "options": [
        {}
      ],
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/category-attributes/`, params })
```


### v1_catalog_category_attributes_create

**POST** `/api/v1/catalog/category-attributes/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Map attribute to category
API for managing Category-Attribute mappings.

Access catalog.category.manage / Bearer JWT / Gates -

Send `application/json` / `CategoryAttribute`

Inputs `object { id* uuid, category* uuid, category_name* string, attribute* uuid, attribute_name* string, attribute_code* string, data_type* string, unit* string, is_required boolean, is_filterable boolean, is_searchable boolean, is_variant_attribute boolean, display_order integer, validation_config unspecified, options* object[], created_at* date-time, updated_at* date-time }`

```json
{
  "category": "{{category_id}}",
  "attribute": "{{attribute_id}}"
}
```


- `201` `CategoryAttribute` 

Bind `object { id* uuid, category* uuid, category_name* string, attribute* uuid, attribute_name* string, attribute_code* string, data_type* string, unit* string, is_required boolean, is_filterable boolean, is_searchable boolean, is_variant_attribute boolean, display_order integer, validation_config unspecified, options* object[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "category": "11111111-1111-4111-8111-111111111111",
  "category_name": "Example",
  "attribute": "11111111-1111-4111-8111-111111111111",
  "attribute_name": "Example",
  "attribute_code": "Example",
  "data_type": "Example",
  "unit": "Example",
  "is_required": false,
  "is_filterable": false,
  "is_searchable": false,
  "is_variant_attribute": false,
  "display_order": 1,
  "validation_config": "Example",
  "options": [
    {}
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/category-attributes/`, data: input })
```


### v1_catalog_category_attributes_retrieve

**GET** `/api/v1/catalog/category-attributes/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve mapping detail
API for managing Category-Attribute mappings.

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `CategoryAttribute` 

Bind `object { id* uuid, category* uuid, category_name* string, attribute* uuid, attribute_name* string, attribute_code* string, data_type* string, unit* string, is_required boolean, is_filterable boolean, is_searchable boolean, is_variant_attribute boolean, display_order integer, validation_config unspecified, options* object[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "category": "11111111-1111-4111-8111-111111111111",
  "category_name": "Example",
  "attribute": "11111111-1111-4111-8111-111111111111",
  "attribute_name": "Example",
  "attribute_code": "Example",
  "data_type": "Example",
  "unit": "Example",
  "is_required": false,
  "is_filterable": false,
  "is_searchable": false,
  "is_variant_attribute": false,
  "display_order": 1,
  "validation_config": "Example",
  "options": [
    {}
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/category-attributes/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_category_attributes_update

**PUT** `/api/v1/catalog/category-attributes/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update mapping configuration
API for managing Category-Attribute mappings.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `CategoryAttribute`

Inputs `object { id* uuid, category* uuid, category_name* string, attribute* uuid, attribute_name* string, attribute_code* string, data_type* string, unit* string, is_required boolean, is_filterable boolean, is_searchable boolean, is_variant_attribute boolean, display_order integer, validation_config unspecified, options* object[], created_at* date-time, updated_at* date-time }`

```json
{
  "category": "{{category_id}}",
  "attribute": "{{attribute_id}}"
}
```


- `200` `CategoryAttribute` 

Bind `object { id* uuid, category* uuid, category_name* string, attribute* uuid, attribute_name* string, attribute_code* string, data_type* string, unit* string, is_required boolean, is_filterable boolean, is_searchable boolean, is_variant_attribute boolean, display_order integer, validation_config unspecified, options* object[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "category": "11111111-1111-4111-8111-111111111111",
  "category_name": "Example",
  "attribute": "11111111-1111-4111-8111-111111111111",
  "attribute_name": "Example",
  "attribute_code": "Example",
  "data_type": "Example",
  "unit": "Example",
  "is_required": false,
  "is_filterable": false,
  "is_searchable": false,
  "is_variant_attribute": false,
  "display_order": 1,
  "validation_config": "Example",
  "options": [
    {}
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/catalog/category-attributes/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_category_attributes_partial_update

**PATCH** `/api/v1/catalog/category-attributes/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

v1 catalog category attributes partial update
API for managing Category-Attribute mappings.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedCategoryAttribute`

Inputs `object { id uuid, category uuid, category_name string, attribute uuid, attribute_name string, attribute_code string, data_type string, unit string, is_required boolean, is_filterable boolean, is_searchable boolean, is_variant_attribute boolean, display_order integer, validation_config unspecified, options object[], created_at date-time, updated_at date-time }`

```json
{
  "category": "{{category_id}}"
}
```


- `200` `CategoryAttribute` 

Bind `object { id* uuid, category* uuid, category_name* string, attribute* uuid, attribute_name* string, attribute_code* string, data_type* string, unit* string, is_required boolean, is_filterable boolean, is_searchable boolean, is_variant_attribute boolean, display_order integer, validation_config unspecified, options* object[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "category": "11111111-1111-4111-8111-111111111111",
  "category_name": "Example",
  "attribute": "11111111-1111-4111-8111-111111111111",
  "attribute_name": "Example",
  "attribute_code": "Example",
  "data_type": "Example",
  "unit": "Example",
  "is_required": false,
  "is_filterable": false,
  "is_searchable": false,
  "is_variant_attribute": false,
  "display_order": 1,
  "validation_config": "Example",
  "options": [
    {}
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/catalog/category-attributes/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_category_attributes_destroy

**DELETE** `/api/v1/catalog/category-attributes/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Remove attribute from category
API for managing Category-Attribute mappings.

Access catalog.category.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `204` `no declared schema` No response body

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/catalog/category-attributes/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_products_list

**GET** `/api/v1/catalog/products/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List products
Retrieves a paginated list of products including dynamic calculated pricing and variant price ranges. Public clients see active products only; staff with 'catalog.product.view' see all products.

Access Public subset / No token required / Gates -

Query `brand {"type": "string"}, category {"type": "string"}, currency {"type": "string"}, is_active {"type": "boolean"}, is_featured {"type": "boolean"}, max_price {"type": "string"}, min_price {"type": "string"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}, slug {"type": "string"}`

No declared request body.

- `200` `PaginatedProductList` 

Bind `object { count* integer, next uri, previous uri, results* Product[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "slug": "Example",
      "sku": "Example",
      "short_description": "Example",
      "description": "Example",
      "category": "11111111-1111-4111-8111-111111111111",
      "category_name": "Example",
      "brand": "11111111-1111-4111-8111-111111111111",
      "brand_name": "Example",
      "attributes": "Example",
      "pricing": {
        "id": "11111111-1111-4111-8111-111111111111",
        "currency": "Example",
        "mrp": "1.00",
        "selling_price": "1.00",
        "base_price": "1.00",
        "discount_amount": "1.00",
        "discount_percentage": "1.00",
        "tax_rate": "11111111-1111-4111-8111-111111111111",
        "tax_rate_code": "Example",
        "tax_percentage": "1.00",
        "tax_amount": "1.00",
        "is_tax_inclusive": false,
        "final_price": "1.00",
        "is_active": false
      },
      "price_range": {
        "currency": "Example",
        "min_price": "1.00",
        "max_price": "1.00"
      },
      "is_purchasable": false,
      "variants": [
        {
          "id": "11111111-1111-4111-8111-111111111111",
          "product": "11111111-1111-4111-8111-111111111111",
          "product_name": "Example",
          "sku": "Example",
          "attributes": "Example",
          "combination_key": "Example",
          "is_active": false,
          "display_order": 1,
          "pricing": {
            "id": "11111111-1111-4111-8111-111111111111",
            "currency": "Example",
            "mrp": "1.00",
            "selling_price": "1.00",
            "base_price": "1.00",
            "discount_amount": "1.00",
            "discount_percentage": "1.00",
            "tax_rate": "11111111-1111-4111-8111-111111111111",
            "tax_rate_code": "Example",
            "tax_percentage": "1.00",
            "tax_amount": "1.00",
            "is_tax_inclusive": false,
            "final_price": "1.00",
            "is_active": false
          },
          "is_purchasable": false,
          "images": [
            {}
          ],
          "created_at": "2027-01-01T00:00:00Z",
          "updated_at": "2027-01-01T00:00:00Z"
        }
      ],
      "images": [
        {
          "id": "11111111-1111-4111-8111-111111111111",
          "product": "11111111-1111-4111-8111-111111111111",
          "variant": "11111111-1111-4111-8111-111111111111",
          "image": "https://example.invalid/",
          "alt_text": "Example",
          "is_primary": false,
          "display_order": 1,
          "created_at": "2027-01-01T00:00:00Z",
          "updated_at": "2027-01-01T00:00:00Z"
        }
      ],
      "primary_image": {},
      "is_active": false,
      "is_featured": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/products/`, params })
```


### v1_catalog_products_create

**POST** `/api/v1/catalog/products/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Create product (with optional nested pricing)
Atomically creates a Product and optional ProductPrice. Requires 'catalog.product.create'.

Access catalog.product.create / Bearer JWT / Gates -

Send `application/json` / `Product`

Inputs `object { id* uuid, name* string, slug unspecified, sku* string, short_description string, description string, category* uuid, category_name* string, brand uuid, brand_name* string, attributes unspecified, pricing ProductPriceCalculated, price_range* ProductPriceRange, is_purchasable* boolean, variants* ProductVariant[], images* ProductImage[], primary_image* object, is_active boolean, is_featured boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}",
  "sku": "{{sku}}",
  "category": "{{category_id}}"
}
```


- `201` `Product` 

Bind `object { id* uuid, name* string, slug unspecified, sku* string, short_description string, description string, category* uuid, category_name* string, brand uuid, brand_name* string, attributes unspecified, pricing ProductPriceCalculated, price_range* ProductPriceRange, is_purchasable* boolean, variants* ProductVariant[], images* ProductImage[], primary_image* object, is_active boolean, is_featured boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "sku": "Example",
  "short_description": "Example",
  "description": "Example",
  "category": "11111111-1111-4111-8111-111111111111",
  "category_name": "Example",
  "brand": "11111111-1111-4111-8111-111111111111",
  "brand_name": "Example",
  "attributes": "Example",
  "pricing": {
    "id": "11111111-1111-4111-8111-111111111111",
    "currency": "Example",
    "mrp": "1.00",
    "selling_price": "1.00",
    "base_price": "1.00",
    "discount_amount": "1.00",
    "discount_percentage": "1.00",
    "tax_rate": "11111111-1111-4111-8111-111111111111",
    "tax_rate_code": "Example",
    "tax_percentage": "1.00",
    "tax_amount": "1.00",
    "is_tax_inclusive": false,
    "final_price": "1.00",
    "is_active": false
  },
  "price_range": {
    "currency": "Example",
    "min_price": "1.00",
    "max_price": "1.00"
  },
  "is_purchasable": false,
  "variants": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "sku": "Example",
      "attributes": "Example",
      "combination_key": "Example",
      "is_active": false,
      "display_order": 1,
      "pricing": {
        "id": "11111111-1111-4111-8111-111111111111",
        "currency": "Example",
        "mrp": "1.00",
        "selling_price": "1.00",
        "base_price": "1.00",
        "discount_amount": "1.00",
        "discount_percentage": "1.00",
        "tax_rate": "11111111-1111-4111-8111-111111111111",
        "tax_rate_code": "Example",
        "tax_percentage": "1.00",
        "tax_amount": "1.00",
        "is_tax_inclusive": false,
        "final_price": "1.00",
        "is_active": false
      },
      "is_purchasable": false,
      "images": [
        {}
      ],
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "images": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "variant": "11111111-1111-4111-8111-111111111111",
      "image": "https://example.invalid/",
      "alt_text": "Example",
      "is_primary": false,
      "display_order": 1,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "primary_image": {},
  "is_active": false,
  "is_featured": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/products/`, data: input })
```


### v1_catalog_products_retrieve

**GET** `/api/v1/catalog/products/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve product detail
Retrieves full product details including pricing, variant pricing, and gallery images.

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `Product` 

Bind `object { id* uuid, name* string, slug unspecified, sku* string, short_description string, description string, category* uuid, category_name* string, brand uuid, brand_name* string, attributes unspecified, pricing ProductPriceCalculated, price_range* ProductPriceRange, is_purchasable* boolean, variants* ProductVariant[], images* ProductImage[], primary_image* object, is_active boolean, is_featured boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "sku": "Example",
  "short_description": "Example",
  "description": "Example",
  "category": "11111111-1111-4111-8111-111111111111",
  "category_name": "Example",
  "brand": "11111111-1111-4111-8111-111111111111",
  "brand_name": "Example",
  "attributes": "Example",
  "pricing": {
    "id": "11111111-1111-4111-8111-111111111111",
    "currency": "Example",
    "mrp": "1.00",
    "selling_price": "1.00",
    "base_price": "1.00",
    "discount_amount": "1.00",
    "discount_percentage": "1.00",
    "tax_rate": "11111111-1111-4111-8111-111111111111",
    "tax_rate_code": "Example",
    "tax_percentage": "1.00",
    "tax_amount": "1.00",
    "is_tax_inclusive": false,
    "final_price": "1.00",
    "is_active": false
  },
  "price_range": {
    "currency": "Example",
    "min_price": "1.00",
    "max_price": "1.00"
  },
  "is_purchasable": false,
  "variants": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "sku": "Example",
      "attributes": "Example",
      "combination_key": "Example",
      "is_active": false,
      "display_order": 1,
      "pricing": {
        "id": "11111111-1111-4111-8111-111111111111",
        "currency": "Example",
        "mrp": "1.00",
        "selling_price": "1.00",
        "base_price": "1.00",
        "discount_amount": "1.00",
        "discount_percentage": "1.00",
        "tax_rate": "11111111-1111-4111-8111-111111111111",
        "tax_rate_code": "Example",
        "tax_percentage": "1.00",
        "tax_amount": "1.00",
        "is_tax_inclusive": false,
        "final_price": "1.00",
        "is_active": false
      },
      "is_purchasable": false,
      "images": [
        {}
      ],
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "images": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "variant": "11111111-1111-4111-8111-111111111111",
      "image": "https://example.invalid/",
      "alt_text": "Example",
      "is_primary": false,
      "display_order": 1,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "primary_image": {},
  "is_active": false,
  "is_featured": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_products_update

**PUT** `/api/v1/catalog/products/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update product (with optional nested pricing)
Updates product fields and optional nested pricing. Requires 'catalog.product.update'.

Access catalog.product.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `Product`

Inputs `object { id* uuid, name* string, slug unspecified, sku* string, short_description string, description string, category* uuid, category_name* string, brand uuid, brand_name* string, attributes unspecified, pricing ProductPriceCalculated, price_range* ProductPriceRange, is_purchasable* boolean, variants* ProductVariant[], images* ProductImage[], primary_image* object, is_active boolean, is_featured boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}",
  "sku": "{{sku}}",
  "category": "{{category_id}}"
}
```


- `200` `Product` 

Bind `object { id* uuid, name* string, slug unspecified, sku* string, short_description string, description string, category* uuid, category_name* string, brand uuid, brand_name* string, attributes unspecified, pricing ProductPriceCalculated, price_range* ProductPriceRange, is_purchasable* boolean, variants* ProductVariant[], images* ProductImage[], primary_image* object, is_active boolean, is_featured boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "sku": "Example",
  "short_description": "Example",
  "description": "Example",
  "category": "11111111-1111-4111-8111-111111111111",
  "category_name": "Example",
  "brand": "11111111-1111-4111-8111-111111111111",
  "brand_name": "Example",
  "attributes": "Example",
  "pricing": {
    "id": "11111111-1111-4111-8111-111111111111",
    "currency": "Example",
    "mrp": "1.00",
    "selling_price": "1.00",
    "base_price": "1.00",
    "discount_amount": "1.00",
    "discount_percentage": "1.00",
    "tax_rate": "11111111-1111-4111-8111-111111111111",
    "tax_rate_code": "Example",
    "tax_percentage": "1.00",
    "tax_amount": "1.00",
    "is_tax_inclusive": false,
    "final_price": "1.00",
    "is_active": false
  },
  "price_range": {
    "currency": "Example",
    "min_price": "1.00",
    "max_price": "1.00"
  },
  "is_purchasable": false,
  "variants": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "sku": "Example",
      "attributes": "Example",
      "combination_key": "Example",
      "is_active": false,
      "display_order": 1,
      "pricing": {
        "id": "11111111-1111-4111-8111-111111111111",
        "currency": "Example",
        "mrp": "1.00",
        "selling_price": "1.00",
        "base_price": "1.00",
        "discount_amount": "1.00",
        "discount_percentage": "1.00",
        "tax_rate": "11111111-1111-4111-8111-111111111111",
        "tax_rate_code": "Example",
        "tax_percentage": "1.00",
        "tax_amount": "1.00",
        "is_tax_inclusive": false,
        "final_price": "1.00",
        "is_active": false
      },
      "is_purchasable": false,
      "images": [
        {}
      ],
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "images": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "variant": "11111111-1111-4111-8111-111111111111",
      "image": "https://example.invalid/",
      "alt_text": "Example",
      "is_primary": false,
      "display_order": 1,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "primary_image": {},
  "is_active": false,
  "is_featured": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_products_partial_update

**PATCH** `/api/v1/catalog/products/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Partial update product (with optional nested pricing)
Partially updates product fields and optional nested pricing. Requires 'catalog.product.update'.

Access catalog.product.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedProduct`

Inputs `object { id uuid, name string, slug unspecified, sku string, short_description string, description string, category uuid, category_name string, brand uuid, brand_name string, attributes unspecified, pricing ProductPriceCalculated, price_range ProductPriceRange, is_purchasable boolean, variants ProductVariant[], images ProductImage[], primary_image object, is_active boolean, is_featured boolean, created_at date-time, updated_at date-time }`

```json
{
  "name": "{{name}}"
}
```


- `200` `Product` 

Bind `object { id* uuid, name* string, slug unspecified, sku* string, short_description string, description string, category* uuid, category_name* string, brand uuid, brand_name* string, attributes unspecified, pricing ProductPriceCalculated, price_range* ProductPriceRange, is_purchasable* boolean, variants* ProductVariant[], images* ProductImage[], primary_image* object, is_active boolean, is_featured boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "sku": "Example",
  "short_description": "Example",
  "description": "Example",
  "category": "11111111-1111-4111-8111-111111111111",
  "category_name": "Example",
  "brand": "11111111-1111-4111-8111-111111111111",
  "brand_name": "Example",
  "attributes": "Example",
  "pricing": {
    "id": "11111111-1111-4111-8111-111111111111",
    "currency": "Example",
    "mrp": "1.00",
    "selling_price": "1.00",
    "base_price": "1.00",
    "discount_amount": "1.00",
    "discount_percentage": "1.00",
    "tax_rate": "11111111-1111-4111-8111-111111111111",
    "tax_rate_code": "Example",
    "tax_percentage": "1.00",
    "tax_amount": "1.00",
    "is_tax_inclusive": false,
    "final_price": "1.00",
    "is_active": false
  },
  "price_range": {
    "currency": "Example",
    "min_price": "1.00",
    "max_price": "1.00"
  },
  "is_purchasable": false,
  "variants": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "sku": "Example",
      "attributes": "Example",
      "combination_key": "Example",
      "is_active": false,
      "display_order": 1,
      "pricing": {
        "id": "11111111-1111-4111-8111-111111111111",
        "currency": "Example",
        "mrp": "1.00",
        "selling_price": "1.00",
        "base_price": "1.00",
        "discount_amount": "1.00",
        "discount_percentage": "1.00",
        "tax_rate": "11111111-1111-4111-8111-111111111111",
        "tax_rate_code": "Example",
        "tax_percentage": "1.00",
        "tax_amount": "1.00",
        "is_tax_inclusive": false,
        "final_price": "1.00",
        "is_active": false
      },
      "is_purchasable": false,
      "images": [
        {}
      ],
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "images": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "variant": "11111111-1111-4111-8111-111111111111",
      "image": "https://example.invalid/",
      "alt_text": "Example",
      "is_primary": false,
      "display_order": 1,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ],
  "primary_image": {},
  "is_active": false,
  "is_featured": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_products_destroy

**DELETE** `/api/v1/catalog/products/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Delete product
Safely deletes a product and cleans up image storage. Requires 'catalog.product.delete' permission.

Access catalog.product.delete / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `204` `no declared schema` No response body

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_products_images_list

**GET** `/api/v1/catalog/products/{id}/images/` / catalog / FRONTEND_VERIFICATION_REQUIRED

v1 catalog products images list
GET: Lists all gallery images for this product.
POST: Uploads a new product image (requires 'catalog.product.update').

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Query `ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}, variant {"type": "string"}`

No declared request body.

- `200` `PaginatedProductImageList` 

Bind `object { count* integer, next uri, previous uri, results* ProductImage[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "variant": "11111111-1111-4111-8111-111111111111",
      "image": "https://example.invalid/",
      "alt_text": "Example",
      "is_primary": false,
      "display_order": 1,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/images/`, params })
```


### v1_catalog_products_images_create

**POST** `/api/v1/catalog/products/{id}/images/` / catalog / FRONTEND_VERIFICATION_REQUIRED

v1 catalog products images create
GET: Lists all gallery images for this product.
POST: Uploads a new product image (requires 'catalog.product.update').

Access catalog.product.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `multipart/form-data` / `object { image* binary, variant uuid, alt_text string, is_primary boolean, display_order integer }`

Inputs `object { image* binary, variant uuid, alt_text string, is_primary boolean, display_order integer }`
FormData `image file, variant text, alt_text text, is_primary text, display_order text`

- `201` `ProductImage` 

Bind `object { id* uuid, product uuid, variant uuid, image* uri, alt_text string, is_primary boolean, display_order integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "variant": "11111111-1111-4111-8111-111111111111",
  "image": "https://example.invalid/",
  "alt_text": "Example",
  "is_primary": false,
  "display_order": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/images/`, data: input })
```


### v1_catalog_products_images_partial_update

**PATCH** `/api/v1/catalog/products/{id}/images/{image_id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update or delete a product image
PATCH: Updates image metadata (alt_text, display_order, is_primary).
DELETE: Deletes image and cleans up file storage.
Requires 'catalog.product.update'.

Access catalog.product.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}, image_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedProductImage`

Inputs `object { id uuid, product uuid, variant uuid, image uri, alt_text string, is_primary boolean, display_order integer, created_at date-time, updated_at date-time }`

```json
{
  "product": "{{product}}"
}
```


- `200` `ProductImage` 

- `204` `no declared schema` No response body

Bind `object { id* uuid, product uuid, variant uuid, image* uri, alt_text string, is_primary boolean, display_order integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "variant": "11111111-1111-4111-8111-111111111111",
  "image": "https://example.invalid/",
  "alt_text": "Example",
  "is_primary": false,
  "display_order": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/images/${encodeURIComponent(ids.image_id)}/`, data: input })
```


### v1_catalog_products_images_destroy

**DELETE** `/api/v1/catalog/products/{id}/images/{image_id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update or delete a product image
PATCH: Updates image metadata (alt_text, display_order, is_primary).
DELETE: Deletes image and cleans up file storage.
Requires 'catalog.product.update'.

Access catalog.product.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}, image_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `ProductImage` 

- `204` `no declared schema` No response body

Bind `object { id* uuid, product uuid, variant uuid, image* uri, alt_text string, is_primary boolean, display_order integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "variant": "11111111-1111-4111-8111-111111111111",
  "image": "https://example.invalid/",
  "alt_text": "Example",
  "is_primary": false,
  "display_order": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/images/${encodeURIComponent(ids.image_id)}/` })
```


### v1_catalog_products_images_set_primary_create

**POST** `/api/v1/catalog/products/{id}/images/{image_id}/set-primary/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Set primary image for a product
Atomically marks the specified image as primary within its scope
(product-level or its variant-level), unmarking only that scope's prior primary.
Requires 'catalog.product.update'.

Access catalog.product.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}, image_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `ProductImage` 

Bind `object { id* uuid, product uuid, variant uuid, image* uri, alt_text string, is_primary boolean, display_order integer, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "variant": "11111111-1111-4111-8111-111111111111",
  "image": "https://example.invalid/",
  "alt_text": "Example",
  "is_primary": false,
  "display_order": 1,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/images/${encodeURIComponent(ids.image_id)}/set-primary/` })
```


### v1_catalog_products_pricing_retrieve

**GET** `/api/v1/catalog/products/{id}/pricing/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Get or set product-level pricing
Retrieve or upsert product-level (variant=NULL) pricing.

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Query `currency {"type": "string"}, include_inactive {"type": "boolean"}`

No declared request body.

- `200` `ProductPriceCalculated` 

Bind `object { id* uuid, currency* string, mrp* decimal, selling_price* decimal, base_price* decimal, discount_amount* decimal, discount_percentage* decimal, tax_rate* uuid, tax_rate_code* string, tax_percentage* decimal, tax_amount* decimal, is_tax_inclusive* boolean, final_price* decimal, is_active* boolean }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "base_price": "1.00",
  "discount_amount": "1.00",
  "discount_percentage": "1.00",
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "tax_percentage": "1.00",
  "tax_amount": "1.00",
  "is_tax_inclusive": false,
  "final_price": "1.00",
  "is_active": false
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/pricing/`, params })
```


### v1_catalog_products_pricing_update

**PUT** `/api/v1/catalog/products/{id}/pricing/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Get or set product-level pricing
Retrieve or upsert product-level (variant=NULL) pricing.

Access catalog.product.update or pricing.price_list.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Query `currency {"type": "string"}, include_inactive {"type": "boolean"}`

Send `application/json` / `ProductPriceWrite`

Inputs `object { currency string, mrp decimal, selling_price decimal, tax_rate uuid, is_tax_inclusive boolean, is_active boolean }`

```json
{
  "mrp": "{{mrp}}",
  "selling_price": "{{selling_price}}"
}
```


- `200` `ProductPriceCalculated` 

Bind `object { id* uuid, currency* string, mrp* decimal, selling_price* decimal, base_price* decimal, discount_amount* decimal, discount_percentage* decimal, tax_rate* uuid, tax_rate_code* string, tax_percentage* decimal, tax_amount* decimal, is_tax_inclusive* boolean, final_price* decimal, is_active* boolean }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "base_price": "1.00",
  "discount_amount": "1.00",
  "discount_percentage": "1.00",
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "tax_percentage": "1.00",
  "tax_amount": "1.00",
  "is_tax_inclusive": false,
  "final_price": "1.00",
  "is_active": false
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/pricing/`, params, data: input })
```


### v1_catalog_products_pricing_partial_update

**PATCH** `/api/v1/catalog/products/{id}/pricing/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Get or set product-level pricing
Retrieve or upsert product-level (variant=NULL) pricing.

Access catalog.product.update or pricing.price_list.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Query `currency {"type": "string"}, include_inactive {"type": "boolean"}`

Send `application/json` / `PatchedProductPriceWrite`

Inputs `object { currency string, mrp decimal, selling_price decimal, tax_rate uuid, is_tax_inclusive boolean, is_active boolean }`

```json
{
  "mrp": "{{mrp}}",
  "selling_price": "{{selling_price}}"
}
```


- `200` `ProductPriceCalculated` 

Bind `object { id* uuid, currency* string, mrp* decimal, selling_price* decimal, base_price* decimal, discount_amount* decimal, discount_percentage* decimal, tax_rate* uuid, tax_rate_code* string, tax_percentage* decimal, tax_amount* decimal, is_tax_inclusive* boolean, final_price* decimal, is_active* boolean }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "base_price": "1.00",
  "discount_amount": "1.00",
  "discount_percentage": "1.00",
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "tax_percentage": "1.00",
  "tax_amount": "1.00",
  "is_tax_inclusive": false,
  "final_price": "1.00",
  "is_active": false
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/pricing/`, params, data: input })
```


### v1_catalog_products_variants_list

**GET** `/api/v1/catalog/products/{id}/variants/` / catalog / FRONTEND_VERIFICATION_REQUIRED

v1 catalog products variants list
Nested endpoint to list or create variants for this product.
GET: Public see active variants only; staff see all.
POST: Requires 'catalog.product.update'.

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Query `ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}`

No declared request body.

- `200` `PaginatedProductVariantList` 

Bind `object { count* integer, next uri, previous uri, results* ProductVariant[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "sku": "Example",
      "attributes": "Example",
      "combination_key": "Example",
      "is_active": false,
      "display_order": 1,
      "pricing": {
        "id": "11111111-1111-4111-8111-111111111111",
        "currency": "Example",
        "mrp": "1.00",
        "selling_price": "1.00",
        "base_price": "1.00",
        "discount_amount": "1.00",
        "discount_percentage": "1.00",
        "tax_rate": "11111111-1111-4111-8111-111111111111",
        "tax_rate_code": "Example",
        "tax_percentage": "1.00",
        "tax_amount": "1.00",
        "is_tax_inclusive": false,
        "final_price": "1.00",
        "is_active": false
      },
      "is_purchasable": false,
      "images": [
        {}
      ],
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/variants/`, params })
```


### v1_catalog_products_variants_create

**POST** `/api/v1/catalog/products/{id}/variants/` / catalog / FRONTEND_VERIFICATION_REQUIRED

v1 catalog products variants create
Nested endpoint to list or create variants for this product.
GET: Public see active variants only; staff see all.
POST: Requires 'catalog.product.update'.

Access catalog.product.create / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ProductVariant`

Inputs `object { id* uuid, product uuid, product_name* string, sku* string, attributes unspecified, combination_key* string, is_active boolean, display_order integer, pricing ProductPriceCalculated, is_purchasable* boolean, images* object[], created_at* date-time, updated_at* date-time }`

```json
{
  "sku": "{{sku}}"
}
```


- `201` `ProductVariant` 

Bind `object { id* uuid, product uuid, product_name* string, sku* string, attributes unspecified, combination_key* string, is_active boolean, display_order integer, pricing ProductPriceCalculated, is_purchasable* boolean, images* object[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "product_name": "Example",
  "sku": "Example",
  "attributes": "Example",
  "combination_key": "Example",
  "is_active": false,
  "display_order": 1,
  "pricing": {
    "id": "11111111-1111-4111-8111-111111111111",
    "currency": "Example",
    "mrp": "1.00",
    "selling_price": "1.00",
    "base_price": "1.00",
    "discount_amount": "1.00",
    "discount_percentage": "1.00",
    "tax_rate": "11111111-1111-4111-8111-111111111111",
    "tax_rate_code": "Example",
    "tax_percentage": "1.00",
    "tax_amount": "1.00",
    "is_tax_inclusive": false,
    "final_price": "1.00",
    "is_active": false
  },
  "is_purchasable": false,
  "images": [
    {}
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/variants/`, data: input })
```


### v1_catalog_products_variants_pricing_retrieve

**GET** `/api/v1/catalog/products/{id}/variants/{variant_id}/pricing/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Get or set variant-level pricing
Retrieve or upsert pricing for a specific ProductVariant belonging to this Product.

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}, variant_id* {"type": "string", "format": "uuid"}`

Query `currency {"type": "string"}, include_inactive {"type": "boolean"}`

No declared request body.

- `200` `ProductPriceCalculated` 

Bind `object { id* uuid, currency* string, mrp* decimal, selling_price* decimal, base_price* decimal, discount_amount* decimal, discount_percentage* decimal, tax_rate* uuid, tax_rate_code* string, tax_percentage* decimal, tax_amount* decimal, is_tax_inclusive* boolean, final_price* decimal, is_active* boolean }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "base_price": "1.00",
  "discount_amount": "1.00",
  "discount_percentage": "1.00",
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "tax_percentage": "1.00",
  "tax_amount": "1.00",
  "is_tax_inclusive": false,
  "final_price": "1.00",
  "is_active": false
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/variants/${encodeURIComponent(ids.variant_id)}/pricing/`, params })
```


### v1_catalog_products_variants_pricing_update

**PUT** `/api/v1/catalog/products/{id}/variants/{variant_id}/pricing/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Get or set variant-level pricing
Retrieve or upsert pricing for a specific ProductVariant belonging to this Product.

Access catalog.product.update or pricing.price_list.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}, variant_id* {"type": "string", "format": "uuid"}`

Query `currency {"type": "string"}, include_inactive {"type": "boolean"}`

Send `application/json` / `ProductPriceWrite`

Inputs `object { currency string, mrp decimal, selling_price decimal, tax_rate uuid, is_tax_inclusive boolean, is_active boolean }`

```json
{
  "mrp": "{{mrp}}",
  "selling_price": "{{selling_price}}"
}
```


- `200` `ProductPriceCalculated` 

Bind `object { id* uuid, currency* string, mrp* decimal, selling_price* decimal, base_price* decimal, discount_amount* decimal, discount_percentage* decimal, tax_rate* uuid, tax_rate_code* string, tax_percentage* decimal, tax_amount* decimal, is_tax_inclusive* boolean, final_price* decimal, is_active* boolean }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "base_price": "1.00",
  "discount_amount": "1.00",
  "discount_percentage": "1.00",
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "tax_percentage": "1.00",
  "tax_amount": "1.00",
  "is_tax_inclusive": false,
  "final_price": "1.00",
  "is_active": false
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/variants/${encodeURIComponent(ids.variant_id)}/pricing/`, params, data: input })
```


### v1_catalog_products_variants_pricing_partial_update

**PATCH** `/api/v1/catalog/products/{id}/variants/{variant_id}/pricing/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Get or set variant-level pricing
Retrieve or upsert pricing for a specific ProductVariant belonging to this Product.

Access catalog.product.update or pricing.price_list.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}, variant_id* {"type": "string", "format": "uuid"}`

Query `currency {"type": "string"}, include_inactive {"type": "boolean"}`

Send `application/json` / `PatchedProductPriceWrite`

Inputs `object { currency string, mrp decimal, selling_price decimal, tax_rate uuid, is_tax_inclusive boolean, is_active boolean }`

```json
{
  "mrp": "{{mrp}}",
  "selling_price": "{{selling_price}}"
}
```


- `200` `ProductPriceCalculated` 

Bind `object { id* uuid, currency* string, mrp* decimal, selling_price* decimal, base_price* decimal, discount_amount* decimal, discount_percentage* decimal, tax_rate* uuid, tax_rate_code* string, tax_percentage* decimal, tax_amount* decimal, is_tax_inclusive* boolean, final_price* decimal, is_active* boolean }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "currency": "Example",
  "mrp": "1.00",
  "selling_price": "1.00",
  "base_price": "1.00",
  "discount_amount": "1.00",
  "discount_percentage": "1.00",
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "tax_rate_code": "Example",
  "tax_percentage": "1.00",
  "tax_amount": "1.00",
  "is_tax_inclusive": false,
  "final_price": "1.00",
  "is_active": false
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/catalog/products/${encodeURIComponent(ids.id)}/variants/${encodeURIComponent(ids.variant_id)}/pricing/`, params, data: input })
```


### v1_catalog_tax_rates_list

**GET** `/api/v1/catalog/tax-rates/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List tax rates
Staff RBAC-protected CRUD API for dynamic reusable TaxRates.

Access catalog.category.manage or catalog.product.view or catalog.product.update or pricing.price_list.view or pricing.price_list.manage / Bearer JWT / Gates -

Query `code {"type": "string"}, is_active {"type": "boolean"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}`

No declared request body.

- `200` `PaginatedCatalogTaxRateList` 

Bind `object { count* integer, next uri, previous uri, results* CatalogTaxRate[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "code": "Example",
      "rate_percentage": "1.00",
      "hsn_sac_code": "Example",
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/catalog/tax-rates/`, params })
```


### v1_catalog_tax_rates_create

**POST** `/api/v1/catalog/tax-rates/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Create tax rate
Staff RBAC-protected CRUD API for dynamic reusable TaxRates.

Access catalog.category.manage or catalog.product.update or pricing.price_list.manage / Bearer JWT / Gates -

Send `application/json` / `CatalogTaxRate`

Inputs `object { id* uuid, name* string, code unspecified, rate_percentage* decimal, hsn_sac_code string, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}",
  "rate_percentage": "{{rate_percentage}}"
}
```


- `201` `CatalogTaxRate` 

Bind `object { id* uuid, name* string, code unspecified, rate_percentage* decimal, hsn_sac_code string, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "rate_percentage": "1.00",
  "hsn_sac_code": "Example",
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/tax-rates/`, data: input })
```


### v1_catalog_tax_rates_retrieve

**GET** `/api/v1/catalog/tax-rates/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve tax rate
Staff RBAC-protected CRUD API for dynamic reusable TaxRates.

Access catalog.category.manage or catalog.product.view or catalog.product.update or pricing.price_list.view or pricing.price_list.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `CatalogTaxRate` 

Bind `object { id* uuid, name* string, code unspecified, rate_percentage* decimal, hsn_sac_code string, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "rate_percentage": "1.00",
  "hsn_sac_code": "Example",
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/catalog/tax-rates/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_tax_rates_update

**PUT** `/api/v1/catalog/tax-rates/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update tax rate
Staff RBAC-protected CRUD API for dynamic reusable TaxRates.

Access catalog.category.manage or catalog.product.update or pricing.price_list.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `CatalogTaxRate`

Inputs `object { id* uuid, name* string, code unspecified, rate_percentage* decimal, hsn_sac_code string, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}",
  "rate_percentage": "{{rate_percentage}}"
}
```


- `200` `CatalogTaxRate` 

Bind `object { id* uuid, name* string, code unspecified, rate_percentage* decimal, hsn_sac_code string, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "rate_percentage": "1.00",
  "hsn_sac_code": "Example",
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/catalog/tax-rates/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_tax_rates_partial_update

**PATCH** `/api/v1/catalog/tax-rates/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Partial update tax rate
Staff RBAC-protected CRUD API for dynamic reusable TaxRates.

Access catalog.category.manage or catalog.product.update or pricing.price_list.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedCatalogTaxRate`

Inputs `object { id uuid, name string, code unspecified, rate_percentage decimal, hsn_sac_code string, is_active boolean, created_at date-time, updated_at date-time }`

```json
{
  "name": "{{name}}"
}
```


- `200` `CatalogTaxRate` 

Bind `object { id* uuid, name* string, code unspecified, rate_percentage* decimal, hsn_sac_code string, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "rate_percentage": "1.00",
  "hsn_sac_code": "Example",
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/catalog/tax-rates/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_tax_rates_destroy

**DELETE** `/api/v1/catalog/tax-rates/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Delete unreferenced tax rate
Staff RBAC-protected CRUD API for dynamic reusable TaxRates.

Access catalog.category.manage or catalog.product.update or pricing.price_list.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `204` `no declared schema` No response body

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/catalog/tax-rates/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_tax_rates_deactivate_create

**POST** `/api/v1/catalog/tax-rates/{id}/deactivate/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Deactivate a tax rate safely
Staff RBAC-protected CRUD API for dynamic reusable TaxRates.

Access catalog.category.manage or catalog.product.update or pricing.price_list.manage / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `CatalogTaxRate` 

Bind `object { id* uuid, name* string, code unspecified, rate_percentage* decimal, hsn_sac_code string, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "rate_percentage": "1.00",
  "hsn_sac_code": "Example",
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/tax-rates/${encodeURIComponent(ids.id)}/deactivate/` })
```


### v1_catalog_variants_list

**GET** `/api/v1/catalog/variants/` / catalog / FRONTEND_VERIFICATION_REQUIRED

List product variants
API for managing purchasable Product Variants.

Access Public subset / No token required / Gates -

Query `is_active {"type": "boolean"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, product {"type": "string"}, sku {"type": "string"}`

No declared request body.

- `200` `PaginatedProductVariantList` 

Bind `object { count* integer, next uri, previous uri, results* ProductVariant[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "product": "11111111-1111-4111-8111-111111111111",
      "product_name": "Example",
      "sku": "Example",
      "attributes": "Example",
      "combination_key": "Example",
      "is_active": false,
      "display_order": 1,
      "pricing": {
        "id": "11111111-1111-4111-8111-111111111111",
        "currency": "Example",
        "mrp": "1.00",
        "selling_price": "1.00",
        "base_price": "1.00",
        "discount_amount": "1.00",
        "discount_percentage": "1.00",
        "tax_rate": "11111111-1111-4111-8111-111111111111",
        "tax_rate_code": "Example",
        "tax_percentage": "1.00",
        "tax_amount": "1.00",
        "is_tax_inclusive": false,
        "final_price": "1.00",
        "is_active": false
      },
      "is_purchasable": false,
      "images": [
        {}
      ],
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/variants/`, params })
```


### v1_catalog_variants_create

**POST** `/api/v1/catalog/variants/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Create product variant
API for managing purchasable Product Variants.

Access catalog.product.create / Bearer JWT / Gates -

Send `application/json` / `ProductVariant`

Inputs `object { id* uuid, product uuid, product_name* string, sku* string, attributes unspecified, combination_key* string, is_active boolean, display_order integer, pricing ProductPriceCalculated, is_purchasable* boolean, images* object[], created_at* date-time, updated_at* date-time }`

```json
{
  "product": "{{product_id}}",
  "sku": "{{sku}}",
  "attributes": "Example"
}
```


- `201` `ProductVariant` 

Bind `object { id* uuid, product uuid, product_name* string, sku* string, attributes unspecified, combination_key* string, is_active boolean, display_order integer, pricing ProductPriceCalculated, is_purchasable* boolean, images* object[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "product_name": "Example",
  "sku": "Example",
  "attributes": "Example",
  "combination_key": "Example",
  "is_active": false,
  "display_order": 1,
  "pricing": {
    "id": "11111111-1111-4111-8111-111111111111",
    "currency": "Example",
    "mrp": "1.00",
    "selling_price": "1.00",
    "base_price": "1.00",
    "discount_amount": "1.00",
    "discount_percentage": "1.00",
    "tax_rate": "11111111-1111-4111-8111-111111111111",
    "tax_rate_code": "Example",
    "tax_percentage": "1.00",
    "tax_amount": "1.00",
    "is_tax_inclusive": false,
    "final_price": "1.00",
    "is_active": false
  },
  "is_purchasable": false,
  "images": [
    {}
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/catalog/variants/`, data: input })
```


### v1_catalog_variants_retrieve

**GET** `/api/v1/catalog/variants/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Retrieve variant detail
API for managing purchasable Product Variants.

Access Public subset / No token required / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `ProductVariant` 

Bind `object { id* uuid, product uuid, product_name* string, sku* string, attributes unspecified, combination_key* string, is_active boolean, display_order integer, pricing ProductPriceCalculated, is_purchasable* boolean, images* object[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "product_name": "Example",
  "sku": "Example",
  "attributes": "Example",
  "combination_key": "Example",
  "is_active": false,
  "display_order": 1,
  "pricing": {
    "id": "11111111-1111-4111-8111-111111111111",
    "currency": "Example",
    "mrp": "1.00",
    "selling_price": "1.00",
    "base_price": "1.00",
    "discount_amount": "1.00",
    "discount_percentage": "1.00",
    "tax_rate": "11111111-1111-4111-8111-111111111111",
    "tax_rate_code": "Example",
    "tax_percentage": "1.00",
    "tax_amount": "1.00",
    "is_tax_inclusive": false,
    "final_price": "1.00",
    "is_active": false
  },
  "is_purchasable": false,
  "images": [
    {}
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/catalog/variants/${encodeURIComponent(ids.id)}/` })
```


### v1_catalog_variants_update

**PUT** `/api/v1/catalog/variants/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Update product variant
API for managing purchasable Product Variants.

Access catalog.product.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ProductVariant`

Inputs `object { id* uuid, product uuid, product_name* string, sku* string, attributes unspecified, combination_key* string, is_active boolean, display_order integer, pricing ProductPriceCalculated, is_purchasable* boolean, images* object[], created_at* date-time, updated_at* date-time }`

```json
{
  "sku": "{{sku}}"
}
```


- `200` `ProductVariant` 

Bind `object { id* uuid, product uuid, product_name* string, sku* string, attributes unspecified, combination_key* string, is_active boolean, display_order integer, pricing ProductPriceCalculated, is_purchasable* boolean, images* object[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "product_name": "Example",
  "sku": "Example",
  "attributes": "Example",
  "combination_key": "Example",
  "is_active": false,
  "display_order": 1,
  "pricing": {
    "id": "11111111-1111-4111-8111-111111111111",
    "currency": "Example",
    "mrp": "1.00",
    "selling_price": "1.00",
    "base_price": "1.00",
    "discount_amount": "1.00",
    "discount_percentage": "1.00",
    "tax_rate": "11111111-1111-4111-8111-111111111111",
    "tax_rate_code": "Example",
    "tax_percentage": "1.00",
    "tax_amount": "1.00",
    "is_tax_inclusive": false,
    "final_price": "1.00",
    "is_active": false
  },
  "is_purchasable": false,
  "images": [
    {}
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/catalog/variants/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_variants_partial_update

**PATCH** `/api/v1/catalog/variants/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

v1 catalog variants partial update
API for managing purchasable Product Variants.

Access catalog.product.update / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedProductVariant`

Inputs `object { id uuid, product uuid, product_name string, sku string, attributes unspecified, combination_key string, is_active boolean, display_order integer, pricing ProductPriceCalculated, is_purchasable boolean, images object[], created_at date-time, updated_at date-time }`

```json
{
  "product": "{{product_id}}"
}
```


- `200` `ProductVariant` 

Bind `object { id* uuid, product uuid, product_name* string, sku* string, attributes unspecified, combination_key* string, is_active boolean, display_order integer, pricing ProductPriceCalculated, is_purchasable* boolean, images* object[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "product": "11111111-1111-4111-8111-111111111111",
  "product_name": "Example",
  "sku": "Example",
  "attributes": "Example",
  "combination_key": "Example",
  "is_active": false,
  "display_order": 1,
  "pricing": {
    "id": "11111111-1111-4111-8111-111111111111",
    "currency": "Example",
    "mrp": "1.00",
    "selling_price": "1.00",
    "base_price": "1.00",
    "discount_amount": "1.00",
    "discount_percentage": "1.00",
    "tax_rate": "11111111-1111-4111-8111-111111111111",
    "tax_rate_code": "Example",
    "tax_percentage": "1.00",
    "tax_amount": "1.00",
    "is_tax_inclusive": false,
    "final_price": "1.00",
    "is_active": false
  },
  "is_purchasable": false,
  "images": [
    {}
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/catalog/variants/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_catalog_variants_destroy

**DELETE** `/api/v1/catalog/variants/{id}/` / catalog / FRONTEND_VERIFICATION_REQUIRED

Delete product variant
Delete a variant safely, returning 409 Conflict when protected by pricing or inventory.

Access catalog.product.delete / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `204` `no declared schema` No response body

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/catalog/variants/${encodeURIComponent(ids.id)}/` })
```


## refunds

`File unconfirmed`

### payments_admin_refunds

**GET** `/api/v1/payments/admin/refunds/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments admin refunds
Staff JWT with payments.refund.view. 

Access Staff / payments.refund.view / Bearer JWT / Gates -

Query `order_id {"type": "string", "format": "uuid"}, ordering {"enum": ["created_at", "-created_at", "amount", "-amount"], "type": "string", "default": "-created_at", "minLength": 1}, page {"type": "integer", "minimum": 1}, page_size {"type": "integer", "maximum": 100, "minimum": 1}, payment_id {"type": "string", "format": "uuid"}, reconciliation_required {"type": "boolean"}, search {"type": "string", "maxLength": 80, "minLength": 1}, status {"enum": ["REQUESTED", "APPROVED", "PROCESSING", "PENDING", "PROCESSED", "FAILED", "REJECTED", "CANCELLED", "UNKNOWN"], "type": "string", "minLength": 1}`

No declared request body.

- `200` `PaginatedAdminRefundList` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "count": 123,
  "next": "http://api.example.org/accounts/?page=4",
  "previous": "http://api.example.org/accounts/?page=2",
  "results": [
    {
      "id": "33333333-3333-4333-8333-333333333333",
      "order_id": "22222222-2222-4222-8222-222222222222",
      "amount": "10.00",
      "currency": "INR",
      "status": "REQUESTED",
      "reason": "Payment adjustment",
      "created_at": "2026-12-01T00:00:00Z",
      "processed_at": null
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/payments/admin/refunds/`, params })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_refund_request

**POST** `/api/v1/payments/admin/refunds/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments refund request
Staff JWT with payments.refund.request. Reuse the same key and payload for replay. Omit attempt_id for accepted settlement.

Access Staff / payments.refund.request / Bearer JWT / Gates -

Send `application/json` / `RefundInput`

Inputs `object { idempotency_key* string, payment_id* uuid, attempt_id uuid, amount* decimal, currency* CurrencyEnum, reason_code* ReasonCodeEnum, source_reference* string }`

```json
{
  "idempotency_key": "{{idempotency_key}}",
  "payment_id": "11111111-1111-4111-8111-111111111111",
  "amount": "10.00",
  "currency": "INR",
  "reason_code": "ADJUSTMENT",
  "source_reference": "case-001"
}
```


- `200` `RefundSummary` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "33333333-3333-4333-8333-333333333333",
  "order_id": "22222222-2222-4222-8222-222222222222",
  "amount": "10.00",
  "currency": "INR",
  "status": "REQUESTED",
  "reason": "Payment adjustment",
  "created_at": "2026-12-01T00:00:00Z",
  "processed_at": null
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/refunds/`, data: input })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_admin_refund

**GET** `/api/v1/payments/admin/refunds/{id}/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments admin refund
Staff JWT with payments.refund.view. 

Access Staff / payments.refund.view / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminRefund` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "33333333-3333-4333-8333-333333333333",
  "order_id": "22222222-2222-4222-8222-222222222222",
  "amount": "10.00",
  "currency": "INR",
  "status": "REQUESTED",
  "reason": "Payment adjustment",
  "created_at": "2026-12-01T00:00:00Z",
  "processed_at": null
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/payments/admin/refunds/${encodeURIComponent(ids.id)}/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_refund_approve

**POST** `/api/v1/payments/admin/refunds/{id}/approve/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments refund approve
Staff JWT with payments.refund.approve. Independent approver required.

Access Staff / payments.refund.approve / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `RefundSummary` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "33333333-3333-4333-8333-333333333333",
  "order_id": "22222222-2222-4222-8222-222222222222",
  "amount": "10.00",
  "currency": "INR",
  "status": "APPROVED",
  "reason": "Payment adjustment",
  "created_at": "2026-12-01T00:00:00Z",
  "processed_at": null
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/refunds/${encodeURIComponent(ids.id)}/approve/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_refund_cancel

**POST** `/api/v1/payments/admin/refunds/{id}/cancel/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments refund cancel
Staff JWT with payments.refund.reject. Before execution only.

Access Staff / payments.refund.reject / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `RefundSummary` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "33333333-3333-4333-8333-333333333333",
  "order_id": "22222222-2222-4222-8222-222222222222",
  "amount": "10.00",
  "currency": "INR",
  "status": "CANCELLED",
  "reason": "Payment adjustment",
  "created_at": "2026-12-01T00:00:00Z",
  "processed_at": null
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/refunds/${encodeURIComponent(ids.id)}/cancel/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_refund_execute

**POST** `/api/v1/payments/admin/refunds/{id}/execute/` / payments / IMPLEMENTED_FEATURE_GATED

payments refund execute
Staff JWT with payments.refund.execute. Test only. Never retry uncertain creation.

Access Staff / payments.refund.execute / Bearer JWT / Gates Refund

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `RefundSummary` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "33333333-3333-4333-8333-333333333333",
  "order_id": "22222222-2222-4222-8222-222222222222",
  "amount": "10.00",
  "currency": "INR",
  "status": "PENDING",
  "reason": "Payment adjustment",
  "created_at": "2026-12-01T00:00:00Z",
  "processed_at": null
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/refunds/${encodeURIComponent(ids.id)}/execute/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_refund_reconcile

**POST** `/api/v1/payments/admin/refunds/{id}/reconcile/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments refund reconcile
Staff JWT with payments.refund.reconcile. Read provider evidence only. Supply the ID for unknown creation.

Access Staff / payments.refund.reconcile / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `RefundReview`

Inputs `object { gateway_refund_id string }`

```json
{
  "gateway_refund_id": "{{gateway_refund_id}}"
}
```


- `200` `RefundSummary` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "33333333-3333-4333-8333-333333333333",
  "order_id": "22222222-2222-4222-8222-222222222222",
  "amount": "10.00",
  "currency": "INR",
  "status": "PROCESSED",
  "reason": "Payment adjustment",
  "created_at": "2026-12-01T00:00:00Z",
  "processed_at": "2026-12-02T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/refunds/${encodeURIComponent(ids.id)}/reconcile/`, data: input })
```

[Module collection](admin_payments_refunds.postman_collection.json)

### payments_refund_reject

**POST** `/api/v1/payments/admin/refunds/{id}/reject/` / payments / FRONTEND_VERIFICATION_REQUIRED

payments refund reject
Staff JWT with payments.refund.reject. Requested only.

Access Staff / payments.refund.reject / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `RefundSummary` 

- `400` `PaymentAPIError` 

- `401` `PaymentAPIError` 

- `403` `PaymentAPIError` 

- `404` `PaymentAPIError` 

- `409` `PaymentAPIError` 

- `429` `PaymentAPIError` 

- `503` `PaymentAPIError` 

Contract example

```json
{
  "id": "33333333-3333-4333-8333-333333333333",
  "order_id": "22222222-2222-4222-8222-222222222222",
  "amount": "10.00",
  "currency": "INR",
  "status": "REJECTED",
  "reason": "Payment adjustment",
  "created_at": "2026-12-01T00:00:00Z",
  "processed_at": null
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/payments/admin/refunds/${encodeURIComponent(ids.id)}/reject/` })
```

[Module collection](admin_payments_refunds.postman_collection.json)

## returns

`app/admin/returns/page.js`

### admin_returns_list

**GET** `/api/v1/admin/returns/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns list
Active non-superuser without vendor membership. Requires orders.return.view.

Access Marketplace / orders.return.view / Bearer JWT / Gates -

Query `customer_id {"type": "integer", "maximum": 9223372036854775807, "minimum": 1, "format": "int64"}, date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, order_id {"type": "string", "format": "uuid"}, page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, reason_id {"type": "string", "format": "uuid"}, status {"enum": ["REQUESTED", "UNDER_REVIEW", "APPROVED", "REJECTED", "RECEIVED", "UNDER_INSPECTION", "ACCEPTED", "PARTIALLY_ACCEPTED", "INSPECTION_REJECTED", "CANCELLED", "COMPLETED"], "type": "string", "minLength": 1}, suborder_id {"type": "string", "format": "uuid"}, vendor_id {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `ReturnRowPage` 

Bind `object { page* integer, page_size* integer, count* integer, results* ReturnRow[] }`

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
      "suborder_id": "11111111-1111-4111-8111-111111111111",
      "reason_id": "11111111-1111-4111-8111-111111111111",
      "requested_at": "2027-01-01T00:00:00Z",
      "status": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/returns/`, params })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_detail

**GET** `/api/v1/admin/returns/{return_id}/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns detail
Active non-superuser without vendor membership. Requires orders.return.view.

Access Marketplace / orders.return.view / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `AdminReturnDetail` 

Bind `object { id* uuid, reference* string, suborder_id* uuid, reason_id* uuid, requested_at* date-time, status* string, explanation* string, rejection_reason* string, approved_at* date-time, rejected_at* date-time, cancelled_at* date-time, completed_at* date-time, items* ReturnLine[], reviewer_id* integer }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "reference": "Example",
  "suborder_id": "11111111-1111-4111-8111-111111111111",
  "reason_id": "11111111-1111-4111-8111-111111111111",
  "requested_at": "2027-01-01T00:00:00Z",
  "status": "Example",
  "explanation": "Example",
  "rejection_reason": "Example",
  "approved_at": "2027-01-01T00:00:00Z",
  "rejected_at": "2027-01-01T00:00:00Z",
  "cancelled_at": "2027-01-01T00:00:00Z",
  "completed_at": "2027-01-01T00:00:00Z",
  "items": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "order_item_id": "11111111-1111-4111-8111-111111111111",
      "reason_id": "11111111-1111-4111-8111-111111111111",
      "requested_quantity": 1,
      "approved_quantity": 1
    }
  ],
  "reviewer_id": 1
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/` })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_approve

**POST** `/api/v1/admin/returns/{return_id}/approve/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns approve
Active non-superuser without vendor membership. Requires orders.return.approve. Include every return item. Zero declines a line. At least one unit must be approved.

Access Marketplace / orders.return.approve / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ReturnApproval`

Inputs `object { quantities* ApprovalLine[] }`

```json
{
  "quantities": [
    {
      "item_id": "00000000-0000-4000-8000-000000000004",
      "approved_quantity": 1
    }
  ]
}
```


- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `ReturnRow` 

Bind `object { id* uuid, reference* string, suborder_id* uuid, reason_id* uuid, requested_at* date-time, status* string }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "reference": "Example",
  "suborder_id": "11111111-1111-4111-8111-111111111111",
  "reason_id": "11111111-1111-4111-8111-111111111111",
  "requested_at": "2027-01-01T00:00:00Z",
  "status": "Example"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/approve/`, data: input })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_evidence

**GET** `/api/v1/admin/returns/{return_id}/evidence/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns evidence
Active non-superuser without vendor membership. Requires orders.return.evidence.view.

Access Marketplace / orders.return.evidence.view / Bearer JWT / Gates -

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

- `200` `EvidenceMetadataPage` 

Bind `object { page* integer, page_size* integer, count* integer, results* EvidenceMetadata[] }`

Synthetic shape

```json
{
  "page": 1,
  "page_size": 1,
  "count": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "category": "Example",
      "media_type": "Example",
      "byte_size": 1,
      "item_id": "11111111-1111-4111-8111-111111111111",
      "created_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/evidence/`, params })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_attach_evidence

**POST** `/api/v1/admin/returns/{return_id}/evidence/` / orders / INFRASTRUCTURE_BLOCKED

admin returns attach evidence
Active non-superuser without vendor membership. Requires orders.return.inspect. Private image only. A clean malware scan is mandatory.

Access Marketplace / orders.return.inspect / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}`

Send `multipart/form-data` / `EvidenceUpload`

Inputs `object { item_id* uuid, category* CategoryEnum, file* binary }`
FormData `item_id text, category text, file file`

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `EvidenceReceipt` 

Bind `object { id* uuid, category* string, media_type* string, byte_size* integer }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "category": "Example",
  "media_type": "Example",
  "byte_size": 1
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/evidence/`, data: input })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_download_evidence

**GET** `/api/v1/admin/returns/{return_id}/evidence/{evidence_id}/download/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns download evidence
Active non-superuser without vendor membership. Requires orders.return.evidence.view.

Access Marketplace / orders.return.evidence.view / Bearer JWT / Gates -

Path `evidence_id* {"type": "string", "format": "uuid"}, return_id* {"type": "string", "format": "uuid"}`

Query `format {"type": "string", "enum": ["image", "json"]}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `binary` 

Download image/jpeg

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/evidence/${encodeURIComponent(ids.evidence_id)}/download/`, params, responseType: "blob" })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_history

**GET** `/api/v1/admin/returns/{return_id}/history/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns history
Active non-superuser without vendor membership. Requires orders.return.view.

Access Marketplace / orders.return.view / Bearer JWT / Gates -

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

- `200` `AdminReturnEventPage` 

Bind `object { page* integer, page_size* integer, count* integer, results* AdminReturnEvent[] }`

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
      "created_at": "2027-01-01T00:00:00Z",
      "changed_by_id": 1
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/history/`, params })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_inspection_summary

**GET** `/api/v1/admin/returns/{return_id}/inspection/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns inspection summary
Active non-superuser without vendor membership. Requires orders.return.inspect.

Access Marketplace / orders.return.inspect / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `InspectionSummary` 

Bind `object { required* integer, inspected* integer, approved* integer, received* integer, accepted* integer, rejected* integer, outcome* string }`

Synthetic shape

```json
{
  "required": 1,
  "inspected": 1,
  "approved": 1,
  "received": 1,
  "accepted": 1,
  "rejected": 1,
  "outcome": "Example"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/inspection/` })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_inspection_finalize

**POST** `/api/v1/admin/returns/{return_id}/inspection/finalize/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns inspection finalize
Active non-superuser without vendor membership. Requires orders.return.inspect.

Access Marketplace / orders.return.inspect / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `ReturnRow` 

Bind `object { id* uuid, reference* string, suborder_id* uuid, reason_id* uuid, requested_at* date-time, status* string }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "reference": "Example",
  "suborder_id": "11111111-1111-4111-8111-111111111111",
  "reason_id": "11111111-1111-4111-8111-111111111111",
  "requested_at": "2027-01-01T00:00:00Z",
  "status": "Example"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/inspection/finalize/` })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_inspection_items

**POST** `/api/v1/admin/returns/{return_id}/inspection/items/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns inspection items
Active non-superuser without vendor membership. Requires orders.return.inspect.

Access Marketplace / orders.return.inspect / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `InspectionInput`

Inputs `object { item_id* uuid, received_quantity* integer, accepted_quantity* integer, rejected_quantity* integer, condition* string, disposition* DispositionEnum, remarks string, reason string }`

```json
{
  "item_id": "{{item_id}}",
  "received_quantity": 1,
  "accepted_quantity": 1,
  "rejected_quantity": 0,
  "condition": "Example",
  "disposition": "RESTOCKABLE"
}
```


- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `InspectionRecord` 

Bind `object { item_id* uuid, received_quantity* integer, accepted_quantity* integer, rejected_quantity* integer, condition* string, disposition* DispositionEnum, remarks string, reason string, id* uuid, inspected_at* date-time }`

Synthetic shape

```json
{
  "item_id": "11111111-1111-4111-8111-111111111111",
  "received_quantity": 1,
  "accepted_quantity": 1,
  "rejected_quantity": 1,
  "condition": "Example",
  "disposition": "RESTOCKABLE",
  "remarks": "Example",
  "reason": "Example",
  "id": "11111111-1111-4111-8111-111111111111",
  "inspected_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/inspection/items/`, data: input })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_inspection_start

**POST** `/api/v1/admin/returns/{return_id}/inspection/start/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns inspection start
Active non-superuser without vendor membership. Requires orders.return.inspect.

Access Marketplace / orders.return.inspect / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `ReturnRow` 

Bind `object { id* uuid, reference* string, suborder_id* uuid, reason_id* uuid, requested_at* date-time, status* string }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "reference": "Example",
  "suborder_id": "11111111-1111-4111-8111-111111111111",
  "reason_id": "11111111-1111-4111-8111-111111111111",
  "requested_at": "2027-01-01T00:00:00Z",
  "status": "Example"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/inspection/start/` })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_items

**GET** `/api/v1/admin/returns/{return_id}/items/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns items
Active non-superuser without vendor membership. Requires orders.return.view.

Access Marketplace / orders.return.view / Bearer JWT / Gates -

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

- `200` `ReturnLinePage` 

Bind `object { page* integer, page_size* integer, count* integer, results* ReturnLine[] }`

Synthetic shape

```json
{
  "page": 1,
  "page_size": 1,
  "count": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "order_item_id": "11111111-1111-4111-8111-111111111111",
      "reason_id": "11111111-1111-4111-8111-111111111111",
      "requested_quantity": 1,
      "approved_quantity": 1
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/items/`, params })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_pickup_history

**GET** `/api/v1/admin/returns/{return_id}/pickups/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns pickup history
Active non-superuser without vendor membership. Requires orders.return.pickup.

Access Marketplace / orders.return.pickup / Bearer JWT / Gates -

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

- `200` `PickupAttemptPage` 

Bind `object { page* integer, page_size* integer, count* integer, results* PickupAttempt[] }`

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
      "failed_at": "2027-01-01T00:00:00Z",
      "warehouse_id": "11111111-1111-4111-8111-111111111111",
      "failure_reason": "Example",
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/pickups/`, params })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_schedule

**POST** `/api/v1/admin/returns/{return_id}/pickups/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns schedule
Active non-superuser without vendor membership. Requires orders.return.pickup. Manual operational record only. No carrier API or verified carrier assertion.

Access Marketplace / orders.return.pickup / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PickupSchedule`

Inputs `object { tracking_number string, warehouse_id* uuid, scheduled_at* date-time, carrier_code* string }`

```json
{
  "warehouse_id": "{{warehouse_id}}",
  "scheduled_at": "{{scheduled_at}}",
  "carrier_code": "{{carrier_code}}"
}
```


- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `PickupAttempt` 

Bind `object { id* uuid, status* string, carrier_code* string, tracking_number* string, scheduled_at* date-time, picked_up_at* date-time, received_at* date-time, failed_at* date-time, warehouse_id* uuid, failure_reason* string, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "status": "Example",
  "carrier_code": "Example",
  "tracking_number": "Example",
  "scheduled_at": "2027-01-01T00:00:00Z",
  "picked_up_at": "2027-01-01T00:00:00Z",
  "received_at": "2027-01-01T00:00:00Z",
  "failed_at": "2027-01-01T00:00:00Z",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "failure_reason": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/pickups/`, data: input })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_pickup_detail

**GET** `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns pickup detail
Active non-superuser without vendor membership. Requires orders.return.pickup.

Access Marketplace / orders.return.pickup / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}, shipment_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `PickupAttempt` 

Bind `object { id* uuid, status* string, carrier_code* string, tracking_number* string, scheduled_at* date-time, picked_up_at* date-time, received_at* date-time, failed_at* date-time, warehouse_id* uuid, failure_reason* string, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "status": "Example",
  "carrier_code": "Example",
  "tracking_number": "Example",
  "scheduled_at": "2027-01-01T00:00:00Z",
  "picked_up_at": "2027-01-01T00:00:00Z",
  "received_at": "2027-01-01T00:00:00Z",
  "failed_at": "2027-01-01T00:00:00Z",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "failure_reason": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/pickups/${encodeURIComponent(ids.shipment_id)}/` })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_pickup_cancel

**POST** `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/cancel/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns pickup cancel
Active non-superuser without vendor membership. Requires orders.return.pickup. Manual operational record only. No carrier API or verified carrier assertion.

Access Marketplace / orders.return.pickup / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}, shipment_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `PickupAttempt` 

Bind `object { id* uuid, status* string, carrier_code* string, tracking_number* string, scheduled_at* date-time, picked_up_at* date-time, received_at* date-time, failed_at* date-time, warehouse_id* uuid, failure_reason* string, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "status": "Example",
  "carrier_code": "Example",
  "tracking_number": "Example",
  "scheduled_at": "2027-01-01T00:00:00Z",
  "picked_up_at": "2027-01-01T00:00:00Z",
  "received_at": "2027-01-01T00:00:00Z",
  "failed_at": "2027-01-01T00:00:00Z",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "failure_reason": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/pickups/${encodeURIComponent(ids.shipment_id)}/cancel/` })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_pickup_failure

**POST** `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/failure/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns pickup failure
Active non-superuser without vendor membership. Requires orders.return.pickup. Manual operational record only. No carrier API or verified carrier assertion.

Access Marketplace / orders.return.pickup / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}, shipment_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PickupFailure`

Inputs `object { failure_reason* string }`

```json
{
  "failure_reason": "Example"
}
```


- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `PickupAttempt` 

Bind `object { id* uuid, status* string, carrier_code* string, tracking_number* string, scheduled_at* date-time, picked_up_at* date-time, received_at* date-time, failed_at* date-time, warehouse_id* uuid, failure_reason* string, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "status": "Example",
  "carrier_code": "Example",
  "tracking_number": "Example",
  "scheduled_at": "2027-01-01T00:00:00Z",
  "picked_up_at": "2027-01-01T00:00:00Z",
  "received_at": "2027-01-01T00:00:00Z",
  "failed_at": "2027-01-01T00:00:00Z",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "failure_reason": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/pickups/${encodeURIComponent(ids.shipment_id)}/failure/`, data: input })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_pickup_in_transit

**POST** `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/in-transit/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns pickup in transit
Active non-superuser without vendor membership. Requires orders.return.pickup. Manual operational record only. No carrier API or verified carrier assertion.

Access Marketplace / orders.return.pickup / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}, shipment_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `PickupAttempt` 

Bind `object { id* uuid, status* string, carrier_code* string, tracking_number* string, scheduled_at* date-time, picked_up_at* date-time, received_at* date-time, failed_at* date-time, warehouse_id* uuid, failure_reason* string, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "status": "Example",
  "carrier_code": "Example",
  "tracking_number": "Example",
  "scheduled_at": "2027-01-01T00:00:00Z",
  "picked_up_at": "2027-01-01T00:00:00Z",
  "received_at": "2027-01-01T00:00:00Z",
  "failed_at": "2027-01-01T00:00:00Z",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "failure_reason": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/pickups/${encodeURIComponent(ids.shipment_id)}/in-transit/` })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_pickup_picked_up

**POST** `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/picked-up/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns pickup picked up
Active non-superuser without vendor membership. Requires orders.return.pickup. Manual operational record only. No carrier API or verified carrier assertion.

Access Marketplace / orders.return.pickup / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}, shipment_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PickupConfirmation`

Inputs `object { tracking_number string }`

```json
{
  "tracking_number": "{{tracking_number}}"
}
```


- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `PickupAttempt` 

Bind `object { id* uuid, status* string, carrier_code* string, tracking_number* string, scheduled_at* date-time, picked_up_at* date-time, received_at* date-time, failed_at* date-time, warehouse_id* uuid, failure_reason* string, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "status": "Example",
  "carrier_code": "Example",
  "tracking_number": "Example",
  "scheduled_at": "2027-01-01T00:00:00Z",
  "picked_up_at": "2027-01-01T00:00:00Z",
  "received_at": "2027-01-01T00:00:00Z",
  "failed_at": "2027-01-01T00:00:00Z",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "failure_reason": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/pickups/${encodeURIComponent(ids.shipment_id)}/picked-up/`, data: input })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_pickup_receive

**POST** `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/receive/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns pickup receive
Active non-superuser without vendor membership. Requires orders.return.pickup. Manual operational record only. No carrier API or verified carrier assertion.

Access Marketplace / orders.return.pickup / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}, shipment_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `PickupAttempt` 

Bind `object { id* uuid, status* string, carrier_code* string, tracking_number* string, scheduled_at* date-time, picked_up_at* date-time, received_at* date-time, failed_at* date-time, warehouse_id* uuid, failure_reason* string, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "status": "Example",
  "carrier_code": "Example",
  "tracking_number": "Example",
  "scheduled_at": "2027-01-01T00:00:00Z",
  "picked_up_at": "2027-01-01T00:00:00Z",
  "received_at": "2027-01-01T00:00:00Z",
  "failed_at": "2027-01-01T00:00:00Z",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "failure_reason": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/pickups/${encodeURIComponent(ids.shipment_id)}/receive/` })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_retry

**POST** `/api/v1/admin/returns/{return_id}/pickups/retry/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns retry
Active non-superuser without vendor membership. Requires orders.return.pickup. Manual operational record only. No carrier API or verified carrier assertion.

Access Marketplace / orders.return.pickup / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PickupSchedule`

Inputs `object { tracking_number string, warehouse_id* uuid, scheduled_at* date-time, carrier_code* string }`

```json
{
  "warehouse_id": "{{warehouse_id}}",
  "scheduled_at": "{{scheduled_at}}",
  "carrier_code": "{{carrier_code}}"
}
```


- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `PickupAttempt` 

Bind `object { id* uuid, status* string, carrier_code* string, tracking_number* string, scheduled_at* date-time, picked_up_at* date-time, received_at* date-time, failed_at* date-time, warehouse_id* uuid, failure_reason* string, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "status": "Example",
  "carrier_code": "Example",
  "tracking_number": "Example",
  "scheduled_at": "2027-01-01T00:00:00Z",
  "picked_up_at": "2027-01-01T00:00:00Z",
  "received_at": "2027-01-01T00:00:00Z",
  "failed_at": "2027-01-01T00:00:00Z",
  "warehouse_id": "11111111-1111-4111-8111-111111111111",
  "failure_reason": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/pickups/retry/`, data: input })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_reject

**POST** `/api/v1/admin/returns/{return_id}/reject/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns reject
Active non-superuser without vendor membership. Requires orders.return.reject.

Access Marketplace / orders.return.reject / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ReturnRejection`

Inputs `object { rejection_reason* string }`

```json
{
  "rejection_reason": "Example"
}
```


- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `ReturnRow` 

Bind `object { id* uuid, reference* string, suborder_id* uuid, reason_id* uuid, requested_at* date-time, status* string }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "reference": "Example",
  "suborder_id": "11111111-1111-4111-8111-111111111111",
  "reason_id": "11111111-1111-4111-8111-111111111111",
  "requested_at": "2027-01-01T00:00:00Z",
  "status": "Example"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/reject/`, data: input })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_start_review

**POST** `/api/v1/admin/returns/{return_id}/start-review/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns start review
Active non-superuser without vendor membership. Requires orders.return.review.

Access Marketplace / orders.return.review / Bearer JWT / Gates -

Path `return_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `ReturnRow` 

Bind `object { id* uuid, reference* string, suborder_id* uuid, reason_id* uuid, requested_at* date-time, status* string }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "reference": "Example",
  "suborder_id": "11111111-1111-4111-8111-111111111111",
  "reason_id": "11111111-1111-4111-8111-111111111111",
  "requested_at": "2027-01-01T00:00:00Z",
  "status": "Example"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/start-review/` })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_warehouses

**GET** `/api/v1/admin/returns/{return_id}/warehouses/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns warehouses
Active non-superuser without vendor membership. Requires orders.return.pickup.

Access Marketplace / orders.return.pickup / Bearer JWT / Gates -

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

- `200` `ReturnSitePage` 

Bind `object { page* integer, page_size* integer, count* integer, results* ReturnSite[] }`

Synthetic shape

```json
{
  "page": 1,
  "page_size": 1,
  "count": 1,
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "label": "Example",
      "city": "Example",
      "region": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/returns/${encodeURIComponent(ids.return_id)}/warehouses/`, params })
```

[Module collection](admin_returns.postman_collection.json)

### admin_returns_pending

**GET** `/api/v1/admin/returns/pending/` / orders / FRONTEND_VERIFICATION_REQUIRED

admin returns pending
Active non-superuser without vendor membership. Requires orders.return.view.

Access Marketplace / orders.return.view / Bearer JWT / Gates -

Query `customer_id {"type": "integer", "maximum": 9223372036854775807, "minimum": 1, "format": "int64"}, date_from {"type": "string", "format": "date"}, date_to {"type": "string", "format": "date"}, order_id {"type": "string", "format": "uuid"}, page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, reason_id {"type": "string", "format": "uuid"}, status {"enum": ["REQUESTED", "UNDER_REVIEW", "APPROVED", "REJECTED", "RECEIVED", "UNDER_INSPECTION", "ACCEPTED", "PARTIALLY_ACCEPTED", "INSPECTION_REJECTED", "CANCELLED", "COMPLETED"], "type": "string", "minLength": 1}, suborder_id {"type": "string", "format": "uuid"}, vendor_id {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `ReturnErrorResponse` Invalid request.

- `401` `ReturnErrorResponse` Authentication required.

- `403` `ReturnErrorResponse` Access denied.

- `404` `ReturnErrorResponse` Resource unavailable.

- `409` `ReturnErrorResponse` Return operation conflicts with the current state.

- `429` `ReturnErrorResponse` Too many requests.

- `503` `ReturnErrorResponse` Required service unavailable.

- `200` `ReturnRowPage` 

Bind `object { page* integer, page_size* integer, count* integer, results* ReturnRow[] }`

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
      "suborder_id": "11111111-1111-4111-8111-111111111111",
      "reason_id": "11111111-1111-4111-8111-111111111111",
      "requested_at": "2027-01-01T00:00:00Z",
      "status": "Example"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/returns/pending/`, params })
```

[Module collection](admin_returns.postman_collection.json)

## reviews

`app/admin/reviews/page.js`

### marketplace_reviews_admin_list

**GET** `/api/v1/admin/reviews/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews admin list
Requires MARKETPLACE_REVIEWS_ENABLED. JWT and reviews.admin.view. No vendor affiliation, superuser bypass or self-review. Decisions require reviews.admin.moderate, a reason and MARKETPLACE_REVIEW_MODERATION_ENABLED.

Access Marketplace / reviews.admin.view / Bearer JWT / Gates V

Query `page {"type": "integer", "maximum": 2147483647, "minimum": 1, "default": 1}, page_size {"type": "integer", "maximum": 50, "minimum": 1, "default": 20}, status {"enum": ["PENDING", "PUBLISHED", "REJECTED", "HIDDEN"], "type": "string", "minLength": 1}`

No declared request body.

- `200` `ModerationPage` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* ModerationReview[] }`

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
      "status": "PENDING"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/reviews/`, params })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### marketplace_reviews_admin_detail

**GET** `/api/v1/admin/reviews/{review_id}/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews admin detail
Requires MARKETPLACE_REVIEWS_ENABLED. JWT and reviews.admin.view. No vendor affiliation, superuser bypass or self-review. Decisions require reviews.admin.moderate, a reason and MARKETPLACE_REVIEW_MODERATION_ENABLED.

Access Marketplace / reviews.admin.view / Bearer JWT / Gates V

Path `review_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `ModerationReview` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, rating* integer, title* string, content* string, verified_purchase* boolean, created_at* date-time, published_at* date-time, variant_id* uuid, product_id* uuid, product_name* string, product_image* string, offer_id* uuid, variant_attributes* unspecified, seller_sku* string, status* ProductReviewStatusEnum }`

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
  "status": "PENDING"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/reviews/${encodeURIComponent(ids.review_id)}/` })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### marketplace_reviews_admin_approve

**POST** `/api/v1/admin/reviews/{review_id}/approve/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews admin approve
Requires MARKETPLACE_REVIEWS_ENABLED. JWT and reviews.admin.view. No vendor affiliation, superuser bypass or self-review. Decisions require reviews.admin.moderate, a reason and MARKETPLACE_REVIEW_MODERATION_ENABLED.

Access Marketplace / reviews.admin.view + reviews.admin.moderate / Bearer JWT / Gates V + M

Path `review_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ModerationInput`

Inputs `object { reason* string }`

```json
{
  "reason": "Manual content assessment."
}
```


- `200` `ModerationReview` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, rating* integer, title* string, content* string, verified_purchase* boolean, created_at* date-time, published_at* date-time, variant_id* uuid, product_id* uuid, product_name* string, product_image* string, offer_id* uuid, variant_attributes* unspecified, seller_sku* string, status* ProductReviewStatusEnum }`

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
  "status": "PENDING"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/reviews/${encodeURIComponent(ids.review_id)}/approve/`, data: input })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### marketplace_reviews_admin_hide

**POST** `/api/v1/admin/reviews/{review_id}/hide/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews admin hide
Requires MARKETPLACE_REVIEWS_ENABLED. JWT and reviews.admin.view. No vendor affiliation, superuser bypass or self-review. Decisions require reviews.admin.moderate, a reason and MARKETPLACE_REVIEW_MODERATION_ENABLED.

Access Marketplace / reviews.admin.view + reviews.admin.moderate / Bearer JWT / Gates V + M

Path `review_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ModerationInput`

Inputs `object { reason* string }`

```json
{
  "reason": "Temporarily hidden for review."
}
```


- `200` `ModerationReview` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, rating* integer, title* string, content* string, verified_purchase* boolean, created_at* date-time, published_at* date-time, variant_id* uuid, product_id* uuid, product_name* string, product_image* string, offer_id* uuid, variant_attributes* unspecified, seller_sku* string, status* ProductReviewStatusEnum }`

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
  "status": "PENDING"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/reviews/${encodeURIComponent(ids.review_id)}/hide/`, data: input })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### marketplace_reviews_admin_reject

**POST** `/api/v1/admin/reviews/{review_id}/reject/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews admin reject
Requires MARKETPLACE_REVIEWS_ENABLED. JWT and reviews.admin.view. No vendor affiliation, superuser bypass or self-review. Decisions require reviews.admin.moderate, a reason and MARKETPLACE_REVIEW_MODERATION_ENABLED.

Access Marketplace / reviews.admin.view + reviews.admin.moderate / Bearer JWT / Gates V + M

Path `review_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ModerationInput`

Inputs `object { reason* string }`

```json
{
  "reason": "Policy violation."
}
```


- `200` `ModerationReview` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, rating* integer, title* string, content* string, verified_purchase* boolean, created_at* date-time, published_at* date-time, variant_id* uuid, product_id* uuid, product_name* string, product_image* string, offer_id* uuid, variant_attributes* unspecified, seller_sku* string, status* ProductReviewStatusEnum }`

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
  "status": "PENDING"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/reviews/${encodeURIComponent(ids.review_id)}/reject/`, data: input })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

### marketplace_reviews_admin_restore

**POST** `/api/v1/admin/reviews/{review_id}/restore/` / orders / IMPLEMENTED_FEATURE_GATED

marketplace reviews admin restore
Requires MARKETPLACE_REVIEWS_ENABLED. JWT and reviews.admin.view. No vendor affiliation, superuser bypass or self-review. Decisions require reviews.admin.moderate, a reason and MARKETPLACE_REVIEW_MODERATION_ENABLED.

Access Marketplace / reviews.admin.view + reviews.admin.moderate / Bearer JWT / Gates V + M

Path `review_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ModerationInput`

Inputs `object { reason* string }`

```json
{
  "reason": "Restored after review."
}
```


- `200` `ModerationReview` 

- `400` `MarketplaceOrderError` Invalid request fields, filters, or parameters.

- `401` `MarketplaceOrderError` Authentication required.

- `403` `MarketplaceOrderError` Insufficient role or permission.

- `404` `MarketplaceOrderError` Feature disabled or resource not found.

- `409` `MarketplaceOrderError` Conflict, expired reservation, invalid transition, or payment safeguard.

- `429` `MarketplaceOrderError` Rate limit exceeded.

- `503` `MarketplaceOrderError` Orders temporarily unavailable.

Bind `object { id* uuid, rating* integer, title* string, content* string, verified_purchase* boolean, created_at* date-time, published_at* date-time, variant_id* uuid, product_id* uuid, product_name* string, product_image* string, offer_id* uuid, variant_attributes* unspecified, seller_sku* string, status* ProductReviewStatusEnum }`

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
  "status": "PENDING"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/reviews/${encodeURIComponent(ids.review_id)}/restore/`, data: input })
```

[Module collection](admin_invoices_reviews_promotions.postman_collection.json)

## settings

`File unconfirmed`

### v1_store_config_retrieve

**GET** `/api/v1/store/config/` / store / FRONTEND_VERIFICATION_REQUIRED

v1 store config retrieve
Retrieve or update the store's core business settings, tax rules, and vendor mode.
- Restricted to store administrators and staff.

Access Staff / store.config.view / Bearer JWT / Gates -

No declared request body.

- `200` `StoreConfig` 

Bind `object { id* uuid, currency string, timezone string, theme unspecified, vendor_mode VendorModeEnum, is_multi_vendor* boolean, enabled_modules unspecified, tax_configuration unspecified, delivery_configuration unspecified, is_maintenance_mode boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "currency": "Exa",
  "timezone": "Example",
  "theme": "Example",
  "vendor_mode": "single_vendor",
  "is_multi_vendor": false,
  "enabled_modules": "Example",
  "tax_configuration": "Example",
  "delivery_configuration": "Example",
  "is_maintenance_mode": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/store/config/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_store_config_update

**PUT** `/api/v1/store/config/` / store / FRONTEND_VERIFICATION_REQUIRED

v1 store config update
Retrieve or update the store's core business settings, tax rules, and vendor mode.
- Restricted to store administrators and staff.

Access Staff / store.config.update / Bearer JWT / Gates -

Send `application/json` / `StoreConfig`

Inputs `object { id* uuid, currency string, timezone string, theme unspecified, vendor_mode VendorModeEnum, is_multi_vendor* boolean, enabled_modules unspecified, tax_configuration unspecified, delivery_configuration unspecified, is_maintenance_mode boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "currency": "{{currency}}"
}
```


- `200` `StoreConfig` 

Bind `object { id* uuid, currency string, timezone string, theme unspecified, vendor_mode VendorModeEnum, is_multi_vendor* boolean, enabled_modules unspecified, tax_configuration unspecified, delivery_configuration unspecified, is_maintenance_mode boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "currency": "Exa",
  "timezone": "Example",
  "theme": "Example",
  "vendor_mode": "single_vendor",
  "is_multi_vendor": false,
  "enabled_modules": "Example",
  "tax_configuration": "Example",
  "delivery_configuration": "Example",
  "is_maintenance_mode": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/store/config/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_store_config_partial_update

**PATCH** `/api/v1/store/config/` / store / FRONTEND_VERIFICATION_REQUIRED

v1 store config partial update
Retrieve or update the store's core business settings, tax rules, and vendor mode.
- Restricted to store administrators and staff.

Access Staff / store.config.update / Bearer JWT / Gates -

Send `application/json` / `PatchedStoreConfig`

Inputs `object { id uuid, currency string, timezone string, theme unspecified, vendor_mode VendorModeEnum, is_multi_vendor boolean, enabled_modules unspecified, tax_configuration unspecified, delivery_configuration unspecified, is_maintenance_mode boolean, created_at date-time, updated_at date-time }`

```json
{
  "currency": "{{currency}}"
}
```


- `200` `StoreConfig` 

Bind `object { id* uuid, currency string, timezone string, theme unspecified, vendor_mode VendorModeEnum, is_multi_vendor* boolean, enabled_modules unspecified, tax_configuration unspecified, delivery_configuration unspecified, is_maintenance_mode boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "currency": "Exa",
  "timezone": "Example",
  "theme": "Example",
  "vendor_mode": "single_vendor",
  "is_multi_vendor": false,
  "enabled_modules": "Example",
  "tax_configuration": "Example",
  "delivery_configuration": "Example",
  "is_maintenance_mode": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/store/config/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_store_profile_retrieve

**GET** `/api/v1/store/profile/` / store / FRONTEND_VERIFICATION_REQUIRED

v1 store profile retrieve
Retrieve or update the store's public profile and branding details.
- GET: Open to all clients (returns store identity and branding).
- PUT / PATCH: Restricted to store administrators.

Access Public / No token required / Gates -

No declared request body.

- `200` `StoreProfile` 

Bind `object { id* uuid, name string, slug unspecified, description string, logo uri, favicon uri, contact_email unspecified, contact_phone string, address string, website_url unspecified, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "description": "Example",
  "logo": "https://example.invalid/",
  "favicon": "https://example.invalid/",
  "contact_email": "Example",
  "contact_phone": "Example",
  "address": "Example",
  "website_url": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await publicApi.request({ method: "GET", url: `/api/v1/store/profile/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_store_profile_update

**PUT** `/api/v1/store/profile/` / store / FRONTEND_VERIFICATION_REQUIRED

v1 store profile update
Retrieve or update the store's public profile and branding details.
- GET: Open to all clients (returns store identity and branding).
- PUT / PATCH: Restricted to store administrators.

Access Staff / store.profile.update / Bearer JWT / Gates -

Send `application/json` / `StoreProfile`

Inputs `object { id* uuid, name string, slug unspecified, description string, logo uri, favicon uri, contact_email unspecified, contact_phone string, address string, website_url unspecified, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "Example"
}
```


- `200` `StoreProfile` 

Bind `object { id* uuid, name string, slug unspecified, description string, logo uri, favicon uri, contact_email unspecified, contact_phone string, address string, website_url unspecified, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "description": "Example",
  "logo": "https://example.invalid/",
  "favicon": "https://example.invalid/",
  "contact_email": "Example",
  "contact_phone": "Example",
  "address": "Example",
  "website_url": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/store/profile/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_store_profile_partial_update

**PATCH** `/api/v1/store/profile/` / store / FRONTEND_VERIFICATION_REQUIRED

v1 store profile partial update
Retrieve or update the store's public profile and branding details.
- GET: Open to all clients (returns store identity and branding).
- PUT / PATCH: Restricted to store administrators.

Access Staff / store.profile.update / Bearer JWT / Gates -

Send `application/json` / `PatchedStoreProfile`

Inputs `object { id uuid, name string, slug unspecified, description string, logo uri, favicon uri, contact_email unspecified, contact_phone string, address string, website_url unspecified, created_at date-time, updated_at date-time }`

```json
{
  "name": "Example"
}
```


- `200` `StoreProfile` 

Bind `object { id* uuid, name string, slug unspecified, description string, logo uri, favicon uri, contact_email unspecified, contact_phone string, address string, website_url unspecified, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "description": "Example",
  "logo": "https://example.invalid/",
  "favicon": "https://example.invalid/",
  "contact_email": "Example",
  "contact_phone": "Example",
  "address": "Example",
  "website_url": "Example",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/store/profile/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

## shipping

`app/admin/shipping/page.js`

### marketplace_admin_shipments_list

**GET** `/api/v1/admin/shipments/` / shipping / FRONTEND_VERIFICATION_REQUIRED

marketplace admin shipments list
Gate-independent administrative shipment list (requires `shipping.shipment.view`, no superuser bypass, no conflicted vendor membership).

Access Marketplace / shipping.shipment.view / Bearer JWT / Gates -

Query `awb_number {"type": "string"}, carrier_code {"type": "string"}, created_from {"type": "string", "format": "date"}, created_to {"type": "string", "format": "date"}, order_id {"type": "string", "format": "uuid"}, order_number {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, shipment_number {"type": "string"}, status {"type": "string", "enum": ["CANCELLED", "CREATED", "DELIVERED", "FAILED_ATTEMPT", "IN_TRANSIT", "OUT_FOR_DELIVERY", "PICKED_UP", "READY_TO_SHIP", "RTO_DELIVERED", "RTO_INITIATED"]}, suborder_id {"type": "string", "format": "uuid"}, vendor_id {"type": "string", "format": "uuid"}, warehouse_id {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminShipmentList` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { count* integer, page* integer, page_size* integer, results* AdminShipmentSummary[] }`

Synthetic shape

```json
{
  "count": 1,
  "page": 1,
  "page_size": 1,
  "results": [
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
      "order_id": "11111111-1111-4111-8111-111111111111",
      "vendor_id": "11111111-1111-4111-8111-111111111111"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/shipments/`, params })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### marketplace_admin_shipments_create

**POST** `/api/v1/admin/shipments/` / shipping / FRONTEND_VERIFICATION_REQUIRED

marketplace admin shipments create
Authorized administrative shipment creation (requires `shipping.shipment.manage`). Preserves paid/consumed/quantity/idempotency protections.

Access Marketplace / shipping.shipment.manage / Bearer JWT / Gates -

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


- `200` `AdminShipmentActionResponse` 

- `201` `AdminShipmentActionResponse` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { shipment* AdminShipmentDetail, fulfillment* ShipmentFulfillmentMetrics }`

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
        "metadata": "Example",
        "provider_event_id": "Example",
        "actor_id": 1
      }
    ],
    "order_id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111"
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
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/shipments/`, data: input })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### marketplace_admin_shipments_retrieve

**GET** `/api/v1/admin/shipments/{shipment_id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

marketplace admin shipments retrieve
Gate-independent administrative shipment detail including suspended-vendor paid obligations (requires `shipping.shipment.view`).

Access Marketplace / shipping.shipment.view / Bearer JWT / Gates -

Path `shipment_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminShipmentDetail` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { id* uuid, shipment_number* string, suborder_id* uuid, suborder_number* string, order_number* string, warehouse_id* uuid, carrier_code* string, awb_number* string, tracking_verified* boolean, tracking_source* string, status* ShipmentStatusEnum, ready_at* date-time, picked_up_at* date-time, shipped_at* date-time, delivered_at* date-time, rto_initiated_at* date-time, rto_delivered_at* date-time, cancelled_at* date-time, cancellation_reason* string, created_at* date-time, shipping_snapshot* unspecified, tracking_snapshot* unspecified, items* CustomerShipmentItem[], tracking_events* AdminTrackingEvent[], order_id* uuid, vendor_id* uuid }`

```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/shipments/${encodeURIComponent(ids.shipment_id)}/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### marketplace_admin_shipments_assign_tracking

**POST** `/api/v1/admin/shipments/{shipment_id}/assign-tracking/` / shipping / FRONTEND_VERIFICATION_REQUIRED

marketplace admin shipments assign tracking
Administrative manual carrier/AWB assignment pre-dispatch (requires `shipping.shipment.track`). Always recorded unverified (`MANUAL`).

Access Marketplace / shipping.shipment.track / Bearer JWT / Gates -

Path `shipment_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `AssignTrackingInput`

Inputs `object { carrier_code* string, awb_number* string }`

```json
{
  "carrier_code": "{{carrier_code}}",
  "awb_number": "{{awb_number}}"
}
```


- `200` `AdminShipmentDetail` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { id* uuid, shipment_number* string, suborder_id* uuid, suborder_number* string, order_number* string, warehouse_id* uuid, carrier_code* string, awb_number* string, tracking_verified* boolean, tracking_source* string, status* ShipmentStatusEnum, ready_at* date-time, picked_up_at* date-time, shipped_at* date-time, delivered_at* date-time, rto_initiated_at* date-time, rto_delivered_at* date-time, cancelled_at* date-time, cancellation_reason* string, created_at* date-time, shipping_snapshot* unspecified, tracking_snapshot* unspecified, items* CustomerShipmentItem[], tracking_events* AdminTrackingEvent[], order_id* uuid, vendor_id* uuid }`

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/shipments/${encodeURIComponent(ids.shipment_id)}/assign-tracking/`, data: input })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### marketplace_admin_shipments_cancel

**POST** `/api/v1/admin/shipments/{shipment_id}/cancel/` / shipping / FRONTEND_VERIFICATION_REQUIRED

marketplace admin shipments cancel
Idempotent administrative pre-dispatch shipment cancellation (requires `shipping.shipment.cancel`). Does not restock inventory or refund payments.

Access Marketplace / shipping.shipment.cancel / Bearer JWT / Gates -

Path `shipment_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ShipmentCancelInput`

Inputs `object { reason* string }`

```json
{
  "reason": "Example"
}
```


- `200` `AdminShipmentActionResponse` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { shipment* AdminShipmentDetail, fulfillment* ShipmentFulfillmentMetrics }`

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
        "metadata": "Example",
        "provider_event_id": "Example",
        "actor_id": 1
      }
    ],
    "order_id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111"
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
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/shipments/${encodeURIComponent(ids.shipment_id)}/cancel/`, data: input })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### marketplace_admin_shipments_ready

**POST** `/api/v1/admin/shipments/{shipment_id}/ready/` / shipping / FRONTEND_VERIFICATION_REQUIRED

marketplace admin shipments ready
Mark a CREATED shipment READY_TO_SHIP (requires `shipping.shipment.manage`).

Access Marketplace / shipping.shipment.manage / Bearer JWT / Gates -

Path `shipment_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ShipmentReadyInput`

Inputs `object { reason string }`

```json
{
  "reason": "Example"
}
```


- `200` `AdminShipmentActionResponse` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { shipment* AdminShipmentDetail, fulfillment* ShipmentFulfillmentMetrics }`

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
        "metadata": "Example",
        "provider_event_id": "Example",
        "actor_id": 1
      }
    ],
    "order_id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111"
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
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/shipments/${encodeURIComponent(ids.shipment_id)}/ready/`, data: input })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### marketplace_admin_shipments_tracking

**GET** `/api/v1/admin/shipments/{shipment_id}/tracking/` / shipping / FRONTEND_VERIFICATION_REQUIRED

marketplace admin shipments tracking
Administrative tracking event history (requires `shipping.shipment.view`).

Access Marketplace / shipping.shipment.view / Bearer JWT / Gates -

Path `shipment_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `AdminTrackingEvent[]` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { id* uuid, previous_status* string, new_status* string, event_source* ShipmentEventSourceEnum, carrier_verified* boolean, occurred_at* date-time, recorded_at* date-time, reason* string, location* string, metadata* unspecified, provider_event_id* string, actor_id* integer }`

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
    "metadata": "Example",
    "provider_event_id": "Example",
    "actor_id": 1
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/shipments/${encodeURIComponent(ids.shipment_id)}/tracking/` })
```

[Module collection](admin_orders_shipments.postman_collection.json)

### marketplace_admin_shipments_transition

**POST** `/api/v1/admin/shipments/{shipment_id}/transition/` / shipping / FRONTEND_VERIFICATION_REQUIRED

marketplace admin shipments transition
Administrative operational transition (requires `shipping.shipment.track`). `DELIVERED` remains fail-closed until trusted carrier verification exists.

Access Marketplace / shipping.shipment.track / Bearer JWT / Gates -

Path `shipment_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `ShipmentTransitionInput`

Inputs `object { target_status* ShipmentTransitionInputTargetStatusEnum, reason string, location string, metadata object }`

```json
{
  "target_status": "PICKED_UP"
}
```


- `200` `AdminShipmentActionResponse` 

- `400` `ShipmentError` Invalid input, identifier, filter, or forbidden client-supplied field.

- `401` `ShipmentError` Authentication required.

- `403` `ShipmentError` Insufficient role/permission or suspended vendor.

- `404` `ShipmentError` Feature disabled or shipment not found.

- `409` `ShipmentError` Conflict, over-shipment, payment/COD block, invalid transition, or delivery evidence required.

- `429` `ShipmentError` Rate limit exceeded.

- `503` `ShipmentError` Shipment service temporarily unavailable.

Bind `object { shipment* AdminShipmentDetail, fulfillment* ShipmentFulfillmentMetrics }`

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
        "metadata": "Example",
        "provider_event_id": "Example",
        "actor_id": 1
      }
    ],
    "order_id": "11111111-1111-4111-8111-111111111111",
    "vendor_id": "11111111-1111-4111-8111-111111111111"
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
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/shipments/${encodeURIComponent(ids.shipment_id)}/transition/`, data: input })
```

[Module collection](admin_orders_shipments.postman_collection.json)

## shipping/methods

`app/admin/shipping/methods/page.js`

### v1_shipping_methods_list

**GET** `/api/v1/shipping/methods/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping methods list
List shipping configuration with filters, search and ordering.

Access shipping.method.view / Bearer JWT / Gates -

Query `is_active {"type": "boolean"}, is_taxable {"type": "boolean"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}, supports_cod {"type": "boolean"}, tax_rate {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `PaginatedShippingMethodList` 

Bind `object { count* integer, next uri, previous uri, results* ShippingMethod[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "code": "Example",
      "name": "Example",
      "description": "Example",
      "carrier_name": "Example",
      "supports_cod": false,
      "is_taxable": false,
      "tax_rate": "11111111-1111-4111-8111-111111111111",
      "is_tax_inclusive": false,
      "estimated_min_days": 1,
      "estimated_max_days": 1,
      "display_order": 1,
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/shipping/methods/`, params })
```


### v1_shipping_methods_create

**POST** `/api/v1/shipping/methods/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping methods create
Creating an active record also requires activate permission. With create permission alone, omit is_active to create an inactive record.

Access shipping.method.create / Bearer JWT / Gates -

Send `application/json` / `ShippingMethod`

Inputs `object { id* uuid, code unspecified, name* string, description string, carrier_name string, supports_cod boolean, is_taxable boolean, tax_rate uuid, is_tax_inclusive boolean, estimated_min_days integer, estimated_max_days integer, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}"
}
```


- `201` `ShippingMethod` 

Bind `object { id* uuid, code unspecified, name* string, description string, carrier_name string, supports_cod boolean, is_taxable boolean, tax_rate uuid, is_tax_inclusive boolean, estimated_min_days integer, estimated_max_days integer, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "Example",
  "name": "Example",
  "description": "Example",
  "carrier_name": "Example",
  "supports_cod": false,
  "is_taxable": false,
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "is_tax_inclusive": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "display_order": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/methods/`, data: input })
```


### v1_shipping_methods_retrieve

**GET** `/api/v1/shipping/methods/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping methods retrieve
Retrieve a shipping configuration by UUID.

Access shipping.method.view / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingMethod` 

Bind `object { id* uuid, code unspecified, name* string, description string, carrier_name string, supports_cod boolean, is_taxable boolean, tax_rate uuid, is_tax_inclusive boolean, estimated_min_days integer, estimated_max_days integer, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "Example",
  "name": "Example",
  "description": "Example",
  "carrier_name": "Example",
  "supports_cod": false,
  "is_taxable": false,
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "is_tax_inclusive": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "display_order": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/shipping/methods/${encodeURIComponent(ids.id)}/` })
```


### v1_shipping_methods_update

**PUT** `/api/v1/shipping/methods/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping methods update
Update configuration. Use status actions to change is_active.

Access shipping.method.update / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

Send `application/json` / `ShippingMethod`

Inputs `object { id* uuid, code unspecified, name* string, description string, carrier_name string, supports_cod boolean, is_taxable boolean, tax_rate uuid, is_tax_inclusive boolean, estimated_min_days integer, estimated_max_days integer, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}"
}
```


- `200` `ShippingMethod` 

Bind `object { id* uuid, code unspecified, name* string, description string, carrier_name string, supports_cod boolean, is_taxable boolean, tax_rate uuid, is_tax_inclusive boolean, estimated_min_days integer, estimated_max_days integer, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "Example",
  "name": "Example",
  "description": "Example",
  "carrier_name": "Example",
  "supports_cod": false,
  "is_taxable": false,
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "is_tax_inclusive": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "display_order": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/shipping/methods/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_shipping_methods_partial_update

**PATCH** `/api/v1/shipping/methods/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping methods partial update
Edit selected fields. Use status actions to change is_active.

Access shipping.method.update / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

Send `application/json` / `PatchedShippingMethod`

Inputs `object { id uuid, code unspecified, name string, description string, carrier_name string, supports_cod boolean, is_taxable boolean, tax_rate uuid, is_tax_inclusive boolean, estimated_min_days integer, estimated_max_days integer, display_order integer, is_active boolean, created_at date-time, updated_at date-time }`

```json
{
  "code": "{{code}}"
}
```


- `200` `ShippingMethod` 

Bind `object { id* uuid, code unspecified, name* string, description string, carrier_name string, supports_cod boolean, is_taxable boolean, tax_rate uuid, is_tax_inclusive boolean, estimated_min_days integer, estimated_max_days integer, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "Example",
  "name": "Example",
  "description": "Example",
  "carrier_name": "Example",
  "supports_cod": false,
  "is_taxable": false,
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "is_tax_inclusive": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "display_order": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/shipping/methods/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_shipping_methods_activate_create

**POST** `/api/v1/shipping/methods/{id}/activate/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping methods activate create
Activate this configuration after validating it.

Access shipping.method.activate / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingMethod` 

Bind `object { id* uuid, code unspecified, name* string, description string, carrier_name string, supports_cod boolean, is_taxable boolean, tax_rate uuid, is_tax_inclusive boolean, estimated_min_days integer, estimated_max_days integer, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "Example",
  "name": "Example",
  "description": "Example",
  "carrier_name": "Example",
  "supports_cod": false,
  "is_taxable": false,
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "is_tax_inclusive": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "display_order": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/methods/${encodeURIComponent(ids.id)}/activate/` })
```


### v1_shipping_methods_deactivate_create

**POST** `/api/v1/shipping/methods/{id}/deactivate/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping methods deactivate create
Deactivate this configuration without deleting it.

Access shipping.method.deactivate / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingMethod` 

Bind `object { id* uuid, code unspecified, name* string, description string, carrier_name string, supports_cod boolean, is_taxable boolean, tax_rate uuid, is_tax_inclusive boolean, estimated_min_days integer, estimated_max_days integer, display_order integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "code": "Example",
  "name": "Example",
  "description": "Example",
  "carrier_name": "Example",
  "supports_cod": false,
  "is_taxable": false,
  "tax_rate": "11111111-1111-4111-8111-111111111111",
  "is_tax_inclusive": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "display_order": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/methods/${encodeURIComponent(ids.id)}/deactivate/` })
```


## shipping/rates

`File unconfirmed`

### v1_shipping_rates_list

**GET** `/api/v1/shipping/rates/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping rates list
List shipping configuration with filters, search and ordering.

Access shipping.rate.view / Bearer JWT / Gates -

Query `currency {"type": "string"}, is_active {"type": "boolean"}, is_cod_eligible {"type": "boolean"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, rate_type {"type": "string", "enum": ["FLAT", "ORDER_VALUE_SLAB"]}, search {"type": "string"}, shipping_method {"type": "string", "format": "uuid"}, zone {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `PaginatedShippingRateList` 

Bind `object { count* integer, next uri, previous uri, results* ShippingRate[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "zone": "11111111-1111-4111-8111-111111111111",
      "shipping_method": "11111111-1111-4111-8111-111111111111",
      "currency": "Exa",
      "rate_type": "FLAT",
      "base_charge": "1.00",
      "cod_fee": "1.00",
      "free_shipping_threshold": "1.00",
      "min_order_value": "1.00",
      "max_order_value": "1.00",
      "is_cod_eligible": false,
      "estimated_min_days": 1,
      "estimated_max_days": 1,
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/shipping/rates/`, params })
```


### v1_shipping_rates_create

**POST** `/api/v1/shipping/rates/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping rates create
Creating an active record also requires activate permission. With create permission alone, omit is_active to create an inactive record.

Access shipping.rate.create / Bearer JWT / Gates -

Send `application/json` / `ShippingRate`

Inputs `object { id* uuid, zone* uuid, shipping_method* uuid, currency string, rate_type RateTypeEnum, base_charge* decimal, cod_fee decimal, free_shipping_threshold decimal, min_order_value decimal, max_order_value decimal, is_cod_eligible boolean, estimated_min_days integer, estimated_max_days integer, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "zone": "{{zone_id}}",
  "shipping_method": "{{shipping_method_id}}",
  "base_charge": "{{base_charge}}"
}
```


- `201` `ShippingRate` 

Bind `object { id* uuid, zone* uuid, shipping_method* uuid, currency string, rate_type RateTypeEnum, base_charge* decimal, cod_fee decimal, free_shipping_threshold decimal, min_order_value decimal, max_order_value decimal, is_cod_eligible boolean, estimated_min_days integer, estimated_max_days integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "shipping_method": "11111111-1111-4111-8111-111111111111",
  "currency": "Exa",
  "rate_type": "FLAT",
  "base_charge": "1.00",
  "cod_fee": "1.00",
  "free_shipping_threshold": "1.00",
  "min_order_value": "1.00",
  "max_order_value": "1.00",
  "is_cod_eligible": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/rates/`, data: input })
```


### v1_shipping_rates_retrieve

**GET** `/api/v1/shipping/rates/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping rates retrieve
Retrieve a shipping configuration by UUID.

Access shipping.rate.view / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingRate` 

Bind `object { id* uuid, zone* uuid, shipping_method* uuid, currency string, rate_type RateTypeEnum, base_charge* decimal, cod_fee decimal, free_shipping_threshold decimal, min_order_value decimal, max_order_value decimal, is_cod_eligible boolean, estimated_min_days integer, estimated_max_days integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "shipping_method": "11111111-1111-4111-8111-111111111111",
  "currency": "Exa",
  "rate_type": "FLAT",
  "base_charge": "1.00",
  "cod_fee": "1.00",
  "free_shipping_threshold": "1.00",
  "min_order_value": "1.00",
  "max_order_value": "1.00",
  "is_cod_eligible": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/shipping/rates/${encodeURIComponent(ids.id)}/` })
```


### v1_shipping_rates_update

**PUT** `/api/v1/shipping/rates/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping rates update
Update configuration. Use status actions to change is_active.

Access shipping.rate.update / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

Send `application/json` / `ShippingRate`

Inputs `object { id* uuid, zone* uuid, shipping_method* uuid, currency string, rate_type RateTypeEnum, base_charge* decimal, cod_fee decimal, free_shipping_threshold decimal, min_order_value decimal, max_order_value decimal, is_cod_eligible boolean, estimated_min_days integer, estimated_max_days integer, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "zone": "{{zone_id}}",
  "shipping_method": "{{shipping_method_id}}",
  "base_charge": "{{base_charge}}"
}
```


- `200` `ShippingRate` 

Bind `object { id* uuid, zone* uuid, shipping_method* uuid, currency string, rate_type RateTypeEnum, base_charge* decimal, cod_fee decimal, free_shipping_threshold decimal, min_order_value decimal, max_order_value decimal, is_cod_eligible boolean, estimated_min_days integer, estimated_max_days integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "shipping_method": "11111111-1111-4111-8111-111111111111",
  "currency": "Exa",
  "rate_type": "FLAT",
  "base_charge": "1.00",
  "cod_fee": "1.00",
  "free_shipping_threshold": "1.00",
  "min_order_value": "1.00",
  "max_order_value": "1.00",
  "is_cod_eligible": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/shipping/rates/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_shipping_rates_partial_update

**PATCH** `/api/v1/shipping/rates/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping rates partial update
Edit selected fields. Use status actions to change is_active.

Access shipping.rate.update / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

Send `application/json` / `PatchedShippingRate`

Inputs `object { id uuid, zone uuid, shipping_method uuid, currency string, rate_type RateTypeEnum, base_charge decimal, cod_fee decimal, free_shipping_threshold decimal, min_order_value decimal, max_order_value decimal, is_cod_eligible boolean, estimated_min_days integer, estimated_max_days integer, is_active boolean, created_at date-time, updated_at date-time }`

```json
{
  "zone": "{{zone_id}}"
}
```


- `200` `ShippingRate` 

Bind `object { id* uuid, zone* uuid, shipping_method* uuid, currency string, rate_type RateTypeEnum, base_charge* decimal, cod_fee decimal, free_shipping_threshold decimal, min_order_value decimal, max_order_value decimal, is_cod_eligible boolean, estimated_min_days integer, estimated_max_days integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "shipping_method": "11111111-1111-4111-8111-111111111111",
  "currency": "Exa",
  "rate_type": "FLAT",
  "base_charge": "1.00",
  "cod_fee": "1.00",
  "free_shipping_threshold": "1.00",
  "min_order_value": "1.00",
  "max_order_value": "1.00",
  "is_cod_eligible": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/shipping/rates/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_shipping_rates_activate_create

**POST** `/api/v1/shipping/rates/{id}/activate/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping rates activate create
Activate this configuration after validating it.

Access shipping.rate.activate / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingRate` 

Bind `object { id* uuid, zone* uuid, shipping_method* uuid, currency string, rate_type RateTypeEnum, base_charge* decimal, cod_fee decimal, free_shipping_threshold decimal, min_order_value decimal, max_order_value decimal, is_cod_eligible boolean, estimated_min_days integer, estimated_max_days integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "shipping_method": "11111111-1111-4111-8111-111111111111",
  "currency": "Exa",
  "rate_type": "FLAT",
  "base_charge": "1.00",
  "cod_fee": "1.00",
  "free_shipping_threshold": "1.00",
  "min_order_value": "1.00",
  "max_order_value": "1.00",
  "is_cod_eligible": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/rates/${encodeURIComponent(ids.id)}/activate/` })
```


### v1_shipping_rates_deactivate_create

**POST** `/api/v1/shipping/rates/{id}/deactivate/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping rates deactivate create
Deactivate this configuration without deleting it.

Access shipping.rate.deactivate / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingRate` 

Bind `object { id* uuid, zone* uuid, shipping_method* uuid, currency string, rate_type RateTypeEnum, base_charge* decimal, cod_fee decimal, free_shipping_threshold decimal, min_order_value decimal, max_order_value decimal, is_cod_eligible boolean, estimated_min_days integer, estimated_max_days integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "shipping_method": "11111111-1111-4111-8111-111111111111",
  "currency": "Exa",
  "rate_type": "FLAT",
  "base_charge": "1.00",
  "cod_fee": "1.00",
  "free_shipping_threshold": "1.00",
  "min_order_value": "1.00",
  "max_order_value": "1.00",
  "is_cod_eligible": false,
  "estimated_min_days": 1,
  "estimated_max_days": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/rates/${encodeURIComponent(ids.id)}/deactivate/` })
```


## shipping/zone-rules

`app/admin/shipping/zone-rules/page.js`

### v1_shipping_zone_rules_list

**GET** `/api/v1/shipping/zone-rules/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zone rules list
List shipping configuration with filters, search and ordering.

Access shipping.zone_rule.view / Bearer JWT / Gates -

Query `city {"type": "string"}, cod_allowed {"type": "boolean"}, country {"type": "string"}, is_active {"type": "boolean"}, is_serviceable {"type": "boolean"}, match_type {"type": "string", "enum": ["EXACT_POSTAL", "POSTAL_PREFIX", "POSTAL_RANGE", "COUNTRY_STATE"]}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, postal_code {"type": "string"}, search {"type": "string"}, state {"type": "string"}, zone {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `PaginatedShippingZoneRuleList` 

Bind `object { count* integer, next uri, previous uri, results* ShippingZoneRule[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "zone": "11111111-1111-4111-8111-111111111111",
      "country": "Example",
      "state": "Example",
      "city": "Example",
      "match_type": "EXACT_POSTAL",
      "postal_code": "Example",
      "postal_range_start": "Example",
      "postal_range_end": "Example",
      "is_serviceable": false,
      "cod_allowed": false,
      "estimated_min_days_override": 1,
      "estimated_max_days_override": 1,
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/shipping/zone-rules/`, params })
```


### v1_shipping_zone_rules_create

**POST** `/api/v1/shipping/zone-rules/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zone rules create
Creating an active record also requires activate permission. With create permission alone, omit is_active to create an inactive record.

Access shipping.zone_rule.create / Bearer JWT / Gates -

Send `application/json` / `ShippingZoneRule`

Inputs `object { id* uuid, zone* uuid, country* string, state string, city string, match_type* MatchTypeEnum, postal_code string, postal_range_start string, postal_range_end string, is_serviceable boolean, cod_allowed boolean, estimated_min_days_override integer, estimated_max_days_override integer, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "zone": "{{zone_id}}",
  "country": "{{country}}",
  "match_type": "EXACT_POSTAL",
  "postal_code": "{{postal_code}}"
}
```


- `201` `ShippingZoneRule` 

Bind `object { id* uuid, zone* uuid, country* string, state string, city string, match_type* MatchTypeEnum, postal_code string, postal_range_start string, postal_range_end string, is_serviceable boolean, cod_allowed boolean, estimated_min_days_override integer, estimated_max_days_override integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "country": "Example",
  "state": "Example",
  "city": "Example",
  "match_type": "EXACT_POSTAL",
  "postal_code": "Example",
  "postal_range_start": "Example",
  "postal_range_end": "Example",
  "is_serviceable": false,
  "cod_allowed": false,
  "estimated_min_days_override": 1,
  "estimated_max_days_override": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/zone-rules/`, data: input })
```


### v1_shipping_zone_rules_retrieve

**GET** `/api/v1/shipping/zone-rules/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zone rules retrieve
Retrieve a shipping configuration by UUID.

Access shipping.zone_rule.view / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingZoneRule` 

Bind `object { id* uuid, zone* uuid, country* string, state string, city string, match_type* MatchTypeEnum, postal_code string, postal_range_start string, postal_range_end string, is_serviceable boolean, cod_allowed boolean, estimated_min_days_override integer, estimated_max_days_override integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "country": "Example",
  "state": "Example",
  "city": "Example",
  "match_type": "EXACT_POSTAL",
  "postal_code": "Example",
  "postal_range_start": "Example",
  "postal_range_end": "Example",
  "is_serviceable": false,
  "cod_allowed": false,
  "estimated_min_days_override": 1,
  "estimated_max_days_override": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/shipping/zone-rules/${encodeURIComponent(ids.id)}/` })
```


### v1_shipping_zone_rules_update

**PUT** `/api/v1/shipping/zone-rules/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zone rules update
Update configuration. Use status actions to change is_active.

Access shipping.zone_rule.update / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

Send `application/json` / `ShippingZoneRule`

Inputs `object { id* uuid, zone* uuid, country* string, state string, city string, match_type* MatchTypeEnum, postal_code string, postal_range_start string, postal_range_end string, is_serviceable boolean, cod_allowed boolean, estimated_min_days_override integer, estimated_max_days_override integer, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "zone": "{{zone_id}}",
  "country": "{{country}}",
  "match_type": "EXACT_POSTAL"
}
```


- `200` `ShippingZoneRule` 

Bind `object { id* uuid, zone* uuid, country* string, state string, city string, match_type* MatchTypeEnum, postal_code string, postal_range_start string, postal_range_end string, is_serviceable boolean, cod_allowed boolean, estimated_min_days_override integer, estimated_max_days_override integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "country": "Example",
  "state": "Example",
  "city": "Example",
  "match_type": "EXACT_POSTAL",
  "postal_code": "Example",
  "postal_range_start": "Example",
  "postal_range_end": "Example",
  "is_serviceable": false,
  "cod_allowed": false,
  "estimated_min_days_override": 1,
  "estimated_max_days_override": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/shipping/zone-rules/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_shipping_zone_rules_partial_update

**PATCH** `/api/v1/shipping/zone-rules/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zone rules partial update
Edit selected fields. Use status actions to change is_active.

Access shipping.zone_rule.update / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

Send `application/json` / `PatchedShippingZoneRule`

Inputs `object { id uuid, zone uuid, country string, state string, city string, match_type MatchTypeEnum, postal_code string, postal_range_start string, postal_range_end string, is_serviceable boolean, cod_allowed boolean, estimated_min_days_override integer, estimated_max_days_override integer, is_active boolean, created_at date-time, updated_at date-time }`

```json
{
  "zone": "{{zone_id}}"
}
```


- `200` `ShippingZoneRule` 

Bind `object { id* uuid, zone* uuid, country* string, state string, city string, match_type* MatchTypeEnum, postal_code string, postal_range_start string, postal_range_end string, is_serviceable boolean, cod_allowed boolean, estimated_min_days_override integer, estimated_max_days_override integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "country": "Example",
  "state": "Example",
  "city": "Example",
  "match_type": "EXACT_POSTAL",
  "postal_code": "Example",
  "postal_range_start": "Example",
  "postal_range_end": "Example",
  "is_serviceable": false,
  "cod_allowed": false,
  "estimated_min_days_override": 1,
  "estimated_max_days_override": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/shipping/zone-rules/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_shipping_zone_rules_activate_create

**POST** `/api/v1/shipping/zone-rules/{id}/activate/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zone rules activate create
Activate this configuration after validating it.

Access shipping.zone_rule.activate / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingZoneRule` 

Bind `object { id* uuid, zone* uuid, country* string, state string, city string, match_type* MatchTypeEnum, postal_code string, postal_range_start string, postal_range_end string, is_serviceable boolean, cod_allowed boolean, estimated_min_days_override integer, estimated_max_days_override integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "country": "Example",
  "state": "Example",
  "city": "Example",
  "match_type": "EXACT_POSTAL",
  "postal_code": "Example",
  "postal_range_start": "Example",
  "postal_range_end": "Example",
  "is_serviceable": false,
  "cod_allowed": false,
  "estimated_min_days_override": 1,
  "estimated_max_days_override": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/zone-rules/${encodeURIComponent(ids.id)}/activate/` })
```


### v1_shipping_zone_rules_deactivate_create

**POST** `/api/v1/shipping/zone-rules/{id}/deactivate/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zone rules deactivate create
Deactivate this configuration without deleting it.

Access shipping.zone_rule.deactivate / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingZoneRule` 

Bind `object { id* uuid, zone* uuid, country* string, state string, city string, match_type* MatchTypeEnum, postal_code string, postal_range_start string, postal_range_end string, is_serviceable boolean, cod_allowed boolean, estimated_min_days_override integer, estimated_max_days_override integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "zone": "11111111-1111-4111-8111-111111111111",
  "country": "Example",
  "state": "Example",
  "city": "Example",
  "match_type": "EXACT_POSTAL",
  "postal_code": "Example",
  "postal_range_start": "Example",
  "postal_range_end": "Example",
  "is_serviceable": false,
  "cod_allowed": false,
  "estimated_min_days_override": 1,
  "estimated_max_days_override": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/zone-rules/${encodeURIComponent(ids.id)}/deactivate/` })
```


## shipping/zones

`app/admin/shipping/zones/page.js`

### v1_shipping_zones_list

**GET** `/api/v1/shipping/zones/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zones list
List shipping configuration with filters, search and ordering.

Access shipping.zone.view / Bearer JWT / Gates -

Query `is_active {"type": "boolean"}, ordering {"type": "string"}, page {"type": "integer"}, page_size {"type": "integer"}, search {"type": "string"}`

No declared request body.

- `200` `PaginatedShippingZoneList` 

Bind `object { count* integer, next uri, previous uri, results* ShippingZone[] }`

Synthetic shape

```json
{
  "count": 1,
  "next": "https://example.invalid/",
  "previous": "https://example.invalid/",
  "results": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "name": "Example",
      "code": "Example",
      "description": "Example",
      "priority": 1,
      "is_active": false,
      "created_at": "2027-01-01T00:00:00Z",
      "updated_at": "2027-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/shipping/zones/`, params })
```


### v1_shipping_zones_create

**POST** `/api/v1/shipping/zones/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zones create
Creating an active record also requires activate permission. With create permission alone, omit is_active to create an inactive record.

Access shipping.zone.create / Bearer JWT / Gates -

Send `application/json` / `ShippingZone`

Inputs `object { id* uuid, name* string, code unspecified, description string, priority integer, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}"
}
```


- `201` `ShippingZone` 

Bind `object { id* uuid, name* string, code unspecified, description string, priority integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "description": "Example",
  "priority": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/zones/`, data: input })
```


### v1_shipping_zones_retrieve

**GET** `/api/v1/shipping/zones/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zones retrieve
Retrieve a shipping configuration by UUID.

Access shipping.zone.view / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingZone` 

Bind `object { id* uuid, name* string, code unspecified, description string, priority integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "description": "Example",
  "priority": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/shipping/zones/${encodeURIComponent(ids.id)}/` })
```


### v1_shipping_zones_update

**PUT** `/api/v1/shipping/zones/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zones update
Update configuration. Use status actions to change is_active.

Access shipping.zone.update / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

Send `application/json` / `ShippingZone`

Inputs `object { id* uuid, name* string, code unspecified, description string, priority integer, is_active boolean, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "{{name}}"
}
```


- `200` `ShippingZone` 

Bind `object { id* uuid, name* string, code unspecified, description string, priority integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "description": "Example",
  "priority": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/shipping/zones/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_shipping_zones_partial_update

**PATCH** `/api/v1/shipping/zones/{id}/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zones partial update
Edit selected fields. Use status actions to change is_active.

Access shipping.zone.update / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

Send `application/json` / `PatchedShippingZone`

Inputs `object { id uuid, name string, code unspecified, description string, priority integer, is_active boolean, created_at date-time, updated_at date-time }`

```json
{
  "name": "{{name}}"
}
```


- `200` `ShippingZone` 

Bind `object { id* uuid, name* string, code unspecified, description string, priority integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "description": "Example",
  "priority": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/shipping/zones/${encodeURIComponent(ids.id)}/`, data: input })
```


### v1_shipping_zones_activate_create

**POST** `/api/v1/shipping/zones/{id}/activate/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zones activate create
Activate this configuration after validating it.

Access shipping.zone.activate / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingZone` 

Bind `object { id* uuid, name* string, code unspecified, description string, priority integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "description": "Example",
  "priority": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/zones/${encodeURIComponent(ids.id)}/activate/` })
```


### v1_shipping_zones_deactivate_create

**POST** `/api/v1/shipping/zones/{id}/deactivate/` / shipping / FRONTEND_VERIFICATION_REQUIRED

v1 shipping zones deactivate create
Deactivate this configuration without deleting it.

Access shipping.zone.deactivate / Bearer JWT / Gates -

Path `id* {"type": "string", "pattern": "^[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$"}`

No declared request body.

- `200` `ShippingZone` 

Bind `object { id* uuid, name* string, code unspecified, description string, priority integer, is_active boolean, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "code": "Example",
  "description": "Example",
  "priority": 1,
  "is_active": false,
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/shipping/zones/${encodeURIComponent(ids.id)}/deactivate/` })
```


## staff

`File unconfirmed`

### v1_accounts_staff_list

**GET** `/api/v1/accounts/staff/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts staff list
List all staff members or onboard a new staff user with assigned dynamic roles.
Restricted to Store Administrators.

Access Staff / accounts.staff.view / Bearer JWT / Gates -

No declared request body.

- `200` `StaffUser[]` 

Bind `object { id* integer, email* email, first_name* string, last_name string, phone string, status UserAccountStatusEnum, is_active boolean, is_staff boolean, roles* RoleSummary[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
[
  {
    "id": 1,
    "email": "demo@example.invalid",
    "first_name": "Example",
    "last_name": "Example",
    "phone": "Example",
    "status": "active",
    "is_active": false,
    "is_staff": false,
    "roles": [
      {
        "name": "Example",
        "code": "Example"
      }
    ],
    "created_at": "2027-01-01T00:00:00Z",
    "updated_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/accounts/staff/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_accounts_staff_create

**POST** `/api/v1/accounts/staff/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts staff create
List all staff members or onboard a new staff user with assigned dynamic roles.
Restricted to Store Administrators.

Access Staff / accounts.staff.create / Bearer JWT / Gates -

Send `application/json` / `StaffCreate`

Inputs `object { email* email, first_name* string, last_name string, phone string, password* string, role_codes* string[] }`

```json
{
  "email": "{{email}}",
  "first_name": "Example",
  "password": "{{password}}",
  "role_codes": [
    "{{role_codes}}"
  ]
}
```


- `201` `StaffUser` 

Bind `object { id* integer, email* email, first_name* string, last_name string, phone string, status UserAccountStatusEnum, is_active boolean, is_staff boolean, roles* RoleSummary[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": 1,
  "email": "demo@example.invalid",
  "first_name": "Example",
  "last_name": "Example",
  "phone": "Example",
  "status": "active",
  "is_active": false,
  "is_staff": false,
  "roles": [
    {
      "name": "Example",
      "code": "Example"
    }
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/accounts/staff/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_accounts_staff_member_retrieve

**GET** `/api/v1/accounts/staff/{id}/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts staff member retrieve
Retrieve, update, or soft-deactivate a staff member.
Enforces Store Owner protection rules.

Access Staff / accounts.staff.view / Bearer JWT / Gates -

Path `id* {"type": "integer"}`

No declared request body.

- `200` `StaffUser` 

Bind `object { id* integer, email* email, first_name* string, last_name string, phone string, status UserAccountStatusEnum, is_active boolean, is_staff boolean, roles* RoleSummary[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": 1,
  "email": "demo@example.invalid",
  "first_name": "Example",
  "last_name": "Example",
  "phone": "Example",
  "status": "active",
  "is_active": false,
  "is_staff": false,
  "roles": [
    {
      "name": "Example",
      "code": "Example"
    }
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/accounts/staff/${encodeURIComponent(ids.id)}/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_accounts_staff_member_update

**PATCH** `/api/v1/accounts/staff/{id}/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts staff member update
Retrieve, update, or soft-deactivate a staff member.
Enforces Store Owner protection rules.

Access Staff / accounts.staff.update / Bearer JWT / Gates -

Path `id* {"type": "integer"}`

Send `application/json` / `PatchedStaffUpdate`

Inputs `object { first_name string, last_name string, phone string, role_codes string[] }`

```json
{
  "first_name": "Example"
}
```


- `200` `StaffUser` 

Bind `object { id* integer, email* email, first_name* string, last_name string, phone string, status UserAccountStatusEnum, is_active boolean, is_staff boolean, roles* RoleSummary[], created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": 1,
  "email": "demo@example.invalid",
  "first_name": "Example",
  "last_name": "Example",
  "phone": "Example",
  "status": "active",
  "is_active": false,
  "is_staff": false,
  "roles": [
    {
      "name": "Example",
      "code": "Example"
    }
  ],
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/accounts/staff/${encodeURIComponent(ids.id)}/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_accounts_staff_member_delete

**DELETE** `/api/v1/accounts/staff/{id}/` / accounts / FRONTEND_VERIFICATION_REQUIRED

v1 accounts staff member delete
Retrieve, update, or soft-deactivate a staff member.
Enforces Store Owner protection rules.

Access Staff / accounts.staff.deactivate / Bearer JWT / Gates -

Path `id* {"type": "integer"}`

No declared request body.

- `200` `no declared schema` Staff user deactivated.

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/accounts/staff/${encodeURIComponent(ids.id)}/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

## tenants

`app/admin/tenants/page.js`

### v1_tenants_list

**GET** `/api/v1/tenants/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants list


Access Django superuser / Bearer JWT / Gates -

No declared request body.

- `200` `Tenant[]` 

Bind `object { id* uuid, name* string, slug* string, status TenantStatusEnum, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
[
  {
    "id": "11111111-1111-4111-8111-111111111111",
    "name": "Example",
    "slug": "Example",
    "status": "active",
    "created_at": "2027-01-01T00:00:00Z",
    "updated_at": "2027-01-01T00:00:00Z"
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/tenants/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_tenants_create

**POST** `/api/v1/tenants/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants create


Access Django superuser / Bearer JWT / Gates -

Send `application/json` / `TenantCreate`

Inputs `object { id* uuid, name* string, slug* string, status* TenantStatusEnum, owner_email* email, owner_first_name* string, owner_last_name string, owner_phone string, owner_password string }`

```json
{
  "name": "Example",
  "slug": "{{slug}}",
  "owner_email": "demo@example.invalid",
  "owner_first_name": "Example"
}
```


- `201` `TenantCreate` 

Bind `object { id* uuid, name* string, slug* string, status* TenantStatusEnum, owner_email* email, owner_first_name* string, owner_last_name string, owner_phone string, owner_password string }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "status": "active"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/tenants/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

## tenants/[id]

`app/admin/tenants/[id]/page.js`

### v1_tenants_retrieve

**GET** `/api/v1/tenants/{id}/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants retrieve


Access Django superuser / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `Tenant` 

Bind `object { id* uuid, name* string, slug* string, status TenantStatusEnum, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "status": "active",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/tenants/${encodeURIComponent(ids.id)}/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_tenants_update

**PUT** `/api/v1/tenants/{id}/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants update


Access Django superuser / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `Tenant`

Inputs `object { id* uuid, name* string, slug* string, status TenantStatusEnum, created_at* date-time, updated_at* date-time }`

```json
{
  "name": "Example",
  "slug": "{{slug}}"
}
```


- `200` `Tenant` 

Bind `object { id* uuid, name* string, slug* string, status TenantStatusEnum, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "status": "active",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/tenants/${encodeURIComponent(ids.id)}/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_tenants_partial_update

**PATCH** `/api/v1/tenants/{id}/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants partial update


Access Django superuser / Bearer JWT / Gates -

Path `id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedTenant`

Inputs `object { id uuid, name string, slug string, status TenantStatusEnum, created_at date-time, updated_at date-time }`

```json
{
  "name": "Example"
}
```


- `200` `Tenant` 

Bind `object { id* uuid, name* string, slug* string, status TenantStatusEnum, created_at* date-time, updated_at* date-time }`

Synthetic shape

```json
{
  "id": "11111111-1111-4111-8111-111111111111",
  "name": "Example",
  "slug": "Example",
  "status": "active",
  "created_at": "2027-01-01T00:00:00Z",
  "updated_at": "2027-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/tenants/${encodeURIComponent(ids.id)}/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_tenants_domains_list

**GET** `/api/v1/tenants/{tenant_id}/domains/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants domains list


Access Django superuser / Bearer JWT / Gates -

Path `tenant_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `Domain[]` 

Bind `object { id* integer, domain* string, is_primary boolean, is_verified* boolean }`

Synthetic shape

```json
[
  {
    "id": 1,
    "domain": "Example",
    "is_primary": false,
    "is_verified": false
  }
]
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/tenants/${encodeURIComponent(ids.tenant_id)}/domains/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_tenants_domains_create

**POST** `/api/v1/tenants/{tenant_id}/domains/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants domains create


Access Django superuser / Bearer JWT / Gates -

Path `tenant_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `Domain`

Inputs `object { id* integer, domain* string, is_primary boolean, is_verified* boolean }`

```json
{
  "domain": "{{domain}}"
}
```


- `201` `Domain` 

Bind `object { id* integer, domain* string, is_primary boolean, is_verified* boolean }`

Synthetic shape

```json
{
  "id": 1,
  "domain": "Example",
  "is_primary": false,
  "is_verified": false
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/tenants/${encodeURIComponent(ids.tenant_id)}/domains/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_tenants_domains_retrieve

**GET** `/api/v1/tenants/{tenant_id}/domains/{id}/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants domains retrieve


Access Django superuser / Bearer JWT / Gates -

Path `id* {"type": "integer"}, tenant_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `Domain` 

Bind `object { id* integer, domain* string, is_primary boolean, is_verified* boolean }`

Synthetic shape

```json
{
  "id": 1,
  "domain": "Example",
  "is_primary": false,
  "is_verified": false
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/tenants/${encodeURIComponent(ids.tenant_id)}/domains/${encodeURIComponent(ids.id)}/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_tenants_domains_update

**PUT** `/api/v1/tenants/{tenant_id}/domains/{id}/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants domains update


Access Django superuser / Bearer JWT / Gates -

Path `id* {"type": "integer"}, tenant_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `Domain`

Inputs `object { id* integer, domain* string, is_primary boolean, is_verified* boolean }`

```json
{
  "domain": "{{domain}}"
}
```


- `200` `Domain` 

Bind `object { id* integer, domain* string, is_primary boolean, is_verified* boolean }`

Synthetic shape

```json
{
  "id": 1,
  "domain": "Example",
  "is_primary": false,
  "is_verified": false
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/tenants/${encodeURIComponent(ids.tenant_id)}/domains/${encodeURIComponent(ids.id)}/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_tenants_domains_partial_update

**PATCH** `/api/v1/tenants/{tenant_id}/domains/{id}/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants domains partial update


Access Django superuser / Bearer JWT / Gates -

Path `id* {"type": "integer"}, tenant_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedDomain`

Inputs `object { id integer, domain string, is_primary boolean, is_verified boolean }`

```json
{
  "domain": "{{domain}}"
}
```


- `200` `Domain` 

Bind `object { id* integer, domain* string, is_primary boolean, is_verified* boolean }`

Synthetic shape

```json
{
  "id": 1,
  "domain": "Example",
  "is_primary": false,
  "is_verified": false
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/tenants/${encodeURIComponent(ids.tenant_id)}/domains/${encodeURIComponent(ids.id)}/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_tenants_domains_destroy

**DELETE** `/api/v1/tenants/{tenant_id}/domains/{id}/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants domains destroy


Access Django superuser / Bearer JWT / Gates -

Path `id* {"type": "integer"}, tenant_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `204` `no declared schema` No response body

```js
const { data } = await api.request({ method: "DELETE", url: `/api/v1/tenants/${encodeURIComponent(ids.tenant_id)}/domains/${encodeURIComponent(ids.id)}/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

## tenants/[id]/settings

`app/admin/tenants/[id]/settings/page.js`

### v1_tenants_settings_retrieve

**GET** `/api/v1/tenants/{tenant_id}/settings/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants settings retrieve


Access Superuser or scoped store settings access / Bearer JWT / Gates -

Path `tenant_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `200` `StoreSettings` 

Bind `object { id* integer, logo uri, currency string, theme unspecified, enabled_modules unspecified }`

Synthetic shape

```json
{
  "id": 1,
  "logo": "https://example.invalid/",
  "currency": "Example",
  "theme": "Example",
  "enabled_modules": "Example"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/tenants/${encodeURIComponent(ids.tenant_id)}/settings/` })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_tenants_settings_update

**PUT** `/api/v1/tenants/{tenant_id}/settings/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants settings update


Access Superuser or scoped store settings access / Bearer JWT / Gates -

Path `tenant_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `StoreSettings`

Inputs `object { id* integer, logo uri, currency string, theme unspecified, enabled_modules unspecified }`

```json
{
  "logo": "https://example.invalid/"
}
```


- `200` `StoreSettings` 

Bind `object { id* integer, logo uri, currency string, theme unspecified, enabled_modules unspecified }`

Synthetic shape

```json
{
  "id": 1,
  "logo": "https://example.invalid/",
  "currency": "Example",
  "theme": "Example",
  "enabled_modules": "Example"
}
```


```js
const { data } = await api.request({ method: "PUT", url: `/api/v1/tenants/${encodeURIComponent(ids.tenant_id)}/settings/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

### v1_tenants_settings_partial_update

**PATCH** `/api/v1/tenants/{tenant_id}/settings/` / tenants / FRONTEND_VERIFICATION_REQUIRED

v1 tenants settings partial update


Access Superuser or scoped store settings access / Bearer JWT / Gates -

Path `tenant_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `PatchedStoreSettings`

Inputs `object { id integer, logo uri, currency string, theme unspecified, enabled_modules unspecified }`

```json
{
  "logo": "https://example.invalid/"
}
```


- `200` `StoreSettings` 

Bind `object { id* integer, logo uri, currency string, theme unspecified, enabled_modules unspecified }`

Synthetic shape

```json
{
  "id": 1,
  "logo": "https://example.invalid/",
  "currency": "Example",
  "theme": "Example",
  "enabled_modules": "Example"
}
```


```js
const { data } = await api.request({ method: "PATCH", url: `/api/v1/tenants/${encodeURIComponent(ids.tenant_id)}/settings/`, data: input })
```

[Module collection](admin_rbac_platform.postman_collection.json)

## vendors

`app/admin/vendors/page.js`

### admin_vendors_directory

**GET** `/api/v1/admin/vendors/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Search store name or slug. Filter by status, latest KYC state and inclusive registration dates.
Bearer JWT and all of vendors.view required. Search store name or slug. Filter by status, latest KYC state and inclusive registration dates.

Access Marketplace / vendors.view / Bearer JWT / Gates -

Query `kyc_status {"enum": ["DRAFT", "SUBMITTED", "REVIEWING", "CHANGES_REQUESTED", "REJECTED", "APPROVED", "WITHDRAWN"], "type": "string", "minLength": 1}, ordering {"enum": ["created_at", "-created_at", "store_name", "-store_name", "slug", "-slug", "status", "-status"], "type": "string", "default": "-created_at", "minLength": 1}, page {"type": "integer", "minimum": 1}, page_size {"type": "integer", "maximum": 100, "minimum": 1}, registered_from {"type": "string", "format": "date"}, registered_to {"type": "string", "format": "date"}, search {"type": "string", "maxLength": 150, "minLength": 1}, status {"enum": ["PENDING", "ACTIVE", "HOLD", "SUSPENDED", "CLOSED"], "type": "string", "minLength": 1}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `AdminPageAdminVendor` 

Contract example

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": "00000000-0000-4000-8000-000000000001",
      "store_name": "Sample Store",
      "slug": "sample-store",
      "status": "PENDING",
      "commission_rate": "10.00",
      "created_at": "2026-01-01T00:00:00Z",
      "updated_at": "2026-01-01T00:00:00Z",
      "kyc_status": "SUBMITTED"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/`, params })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

## vendors/[id]

`app/admin/vendors/[id]/page.js`

### admin_vendors_profile

**GET** `/api/v1/admin/vendors/{vendor_id}/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read vendor profile
Bearer JWT and all of vendors.view required. Read vendor profile

Access Marketplace / vendors.view / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `VendorProfile` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "store_name": "Sample Store",
  "slug": "sample-store",
  "status": "PENDING",
  "commission_rate": "10.00",
  "created_at": "2026-01-01T00:00:00Z",
  "updated_at": "2026-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/` })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_activate

**POST** `/api/v1/admin/vendors/{vendor_id}/activate/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Eligible PENDING to ACTIVE
Bearer JWT and all of vendors.activate required. Eligible PENDING to ACTIVE

Access Marketplace / vendors.activate / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `object`

Inputs `object`

```json
{}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `VendorProfile` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "store_name": "Sample Store",
  "slug": "sample-store",
  "status": "ACTIVE",
  "commission_rate": "10.00",
  "created_at": "2026-01-01T00:00:00Z",
  "updated_at": "2026-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/activate/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_bank

**GET** `/api/v1/admin/vendors/{vendor_id}/bank-account/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read audited bank masks on the latest revision
Bearer JWT and all of vendors.verify_bank, vendors.reveal_bank required. Read audited bank masks on the latest revision

Access Marketplace / vendors.verify_bank + vendors.reveal_bank / Bearer JWT / Gates Sensitive prerequisites

Path `vendor_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `MaskedBankAccount` 

Contract example

```json
{
  "state": "PENDING",
  "checked_at": null,
  "masked": {
    "holder_masked": "S*****",
    "account_number_masked": "********7890",
    "ifsc_masked": "*******1234"
  }
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/bank-account/` })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_reject_bank

**POST** `/api/v1/admin/vendors/{vendor_id}/bank-account/reject/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Bank rejection unavailable without trusted evidence. No state change.
Bearer JWT and all of vendors.verify_bank required. Bank rejection unavailable without trusted evidence. No state change.

Access Marketplace / vendors.verify_bank / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `DecisionReason`

Inputs `object { reason_code* string }`

```json
{
  "reason_code": "BENEFICIARY_MISMATCH"
}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/bank-account/reject/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_bank_status

**GET** `/api/v1/admin/vendors/{vendor_id}/bank-account/status/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read the latest revision's bank decision
Bearer JWT and all of vendors.verify_bank required. Read the latest revision's bank decision

Access Marketplace / vendors.verify_bank / Bearer JWT / Gates Sensitive prerequisites

Path `vendor_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `BankStatus` 

Contract example

```json
{
  "state": "PENDING",
  "checked_at": null
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/bank-account/status/` })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_documents

**GET** `/api/v1/admin/vendors/{vendor_id}/documents/` / vendors / FRONTEND_VERIFICATION_REQUIRED

List document metadata across vendor revisions
Bearer JWT and all of vendors.review_kyc, vendors.verify_document required. List document metadata across vendor revisions

Access Marketplace / vendors.review_kyc + vendors.verify_document / Bearer JWT / Gates Sensitive prerequisites

Path `vendor_id* {"type": "string", "format": "uuid"}`

Query `page {"type": "integer", "minimum": 1}, page_size {"type": "integer", "maximum": 100, "minimum": 1}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `AdminPageAdminDocument` 

Contract example

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": "00000000-0000-4000-8000-000000000001",
      "kyc_id": "00000000-0000-4000-8000-000000000001",
      "kind": "PAN_PROOF",
      "media_type": "application/pdf",
      "byte_size": 2048,
      "state": "CLEAN",
      "reviewed_at": null,
      "reviewed_by_id": null
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/documents/`, params })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_document

**GET** `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read independently audited document metadata only
Bearer JWT and all of vendors.review_kyc, vendors.verify_document required. Read independently audited document metadata only

Access Marketplace / vendors.review_kyc + vendors.verify_document / Bearer JWT / Gates Sensitive prerequisites

Path `document_id* {"type": "string", "format": "uuid"}, vendor_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `AdminDocument` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "kyc_id": "00000000-0000-4000-8000-000000000001",
  "kind": "PAN_PROOF",
  "media_type": "application/pdf",
  "byte_size": 2048,
  "state": "CLEAN",
  "reviewed_at": null,
  "reviewed_by_id": null
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/documents/${encodeURIComponent(ids.document_id)}/` })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_reject_document

**POST** `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/reject/` / vendors / FRONTEND_VERIFICATION_REQUIRED

CLEAN or QUARANTINED to REJECTED on open KYC
Bearer JWT and all of vendors.review_kyc, vendors.verify_document required. CLEAN or QUARANTINED to REJECTED on open KYC

Access Marketplace / vendors.review_kyc + vendors.verify_document / Bearer JWT / Gates -

Path `document_id* {"type": "string", "format": "uuid"}, vendor_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `DocumentRejection`

Inputs `object { rejection_reason* string }`

```json
{
  "rejection_reason": "Unreadable image"
}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `AdminDocument` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "kyc_id": "00000000-0000-4000-8000-000000000001",
  "kind": "PAN_PROOF",
  "media_type": "application/pdf",
  "byte_size": 2048,
  "state": "REJECTED",
  "reviewed_at": "2026-01-01T00:00:00Z",
  "reviewed_by_id": 7
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/documents/${encodeURIComponent(ids.document_id)}/reject/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_verify_document

**POST** `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/verify/` / vendors / FRONTEND_VERIFICATION_REQUIRED

CLEAN to VERIFIED on open KYC
Bearer JWT and all of vendors.review_kyc, vendors.verify_document required. CLEAN to VERIFIED on open KYC

Access Marketplace / vendors.review_kyc + vendors.verify_document / Bearer JWT / Gates -

Path `document_id* {"type": "string", "format": "uuid"}, vendor_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `object`

Inputs `object`

```json
{}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `AdminDocument` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "kyc_id": "00000000-0000-4000-8000-000000000001",
  "kind": "PAN_PROOF",
  "media_type": "application/pdf",
  "byte_size": 2048,
  "state": "VERIFIED",
  "reviewed_at": "2026-01-01T00:00:00Z",
  "reviewed_by_id": 7
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/documents/${encodeURIComponent(ids.document_id)}/verify/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_eligibility

**GET** `/api/v1/admin/vendors/{vendor_id}/eligibility/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Evaluate current activation checks
Bearer JWT and all of vendors.view required. Evaluate current activation checks

Access Marketplace / vendors.view / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `VendorEligibility` 

Contract example

```json
{
  "vendor_id": "00000000-0000-4000-8000-000000000001",
  "status": "PENDING",
  "checks": {
    "ACTIVE_OWNER": true
  },
  "missing_requirements": [],
  "eligible": true,
  "return_warehouse_policy_enforced": false
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/eligibility/` })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_history

**GET** `/api/v1/admin/vendors/{vendor_id}/history/` / vendors / PERMISSION_BLOCKED

List immutable events newest first
Bearer JWT and all of vendors.view_history required. List immutable events newest first

Access Marketplace / vendors.view_history / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}`

Query `page {"type": "integer", "minimum": 1}, page_size {"type": "integer", "maximum": 100, "minimum": 1}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `AdminPageHistory` 

Contract example

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "sequence": 1,
      "event": "REGISTERED",
      "actor_id": 4,
      "before": null,
      "after": "PENDING",
      "reason": null,
      "subject_id": null,
      "kyc_id": null,
      "created_at": "2026-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/history/`, params })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_current_kyc

**GET** `/api/v1/admin/vendors/{vendor_id}/kyc/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read latest KYC with audited masks
Bearer JWT and all of vendors.review_kyc, vendors.reveal_kyc required. Read latest KYC with audited masks

Access Marketplace / vendors.review_kyc + vendors.reveal_kyc / Bearer JWT / Gates Sensitive prerequisites

Path `vendor_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `KYCCurrent` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 1,
  "state": "SUBMITTED",
  "identity_check": "PENDING",
  "submitted_at": "2026-01-01T00:00:00Z",
  "tax_path": "EXEMPT",
  "masked": {
    "legal_name_masked": "S*****",
    "pan_masked": "******123X",
    "tax_id_masked": null
  }
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/kyc/` })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_approve_kyc

**POST** `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/approve/` / vendors / FRONTEND_VERIFICATION_REQUIRED

REVIEWING to APPROVED after identity, document and bank checks. No activation.
Bearer JWT and all of vendors.review_kyc required. REVIEWING to APPROVED after identity, document and bank checks. No activation.

Access Marketplace / vendors.review_kyc / Bearer JWT / Gates -

Path `kyc_id* {"type": "string", "format": "uuid"}, vendor_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `KYCApproval`

Inputs `object { valid_until date-time }`

```json
{
  "valid_until": "2035-01-01T00:00:00Z"
}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `ReviewStatus` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 1,
  "state": "APPROVED",
  "identity_check": "PASS",
  "submitted_at": "2026-01-01T00:00:00Z",
  "valid_until": null,
  "reviewer_id": 7
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/kyc/${encodeURIComponent(ids.kyc_id)}/approve/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_reject_kyc

**POST** `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/reject/` / vendors / FRONTEND_VERIFICATION_REQUIRED

REVIEWING to REJECTED
Bearer JWT and all of vendors.review_kyc required. REVIEWING to REJECTED

Access Marketplace / vendors.review_kyc / Bearer JWT / Gates -

Path `kyc_id* {"type": "string", "format": "uuid"}, vendor_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `DecisionReason`

Inputs `object { reason_code* string }`

```json
{
  "reason_code": "IDENTITY_MISMATCH"
}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `ReviewStatus` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 1,
  "state": "REJECTED",
  "identity_check": "PENDING",
  "submitted_at": "2026-01-01T00:00:00Z",
  "valid_until": null,
  "reviewer_id": 7
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/kyc/${encodeURIComponent(ids.kyc_id)}/reject/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_request_changes

**POST** `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/request-changes/` / vendors / FRONTEND_VERIFICATION_REQUIRED

REVIEWING to CHANGES_REQUESTED
Bearer JWT and all of vendors.review_kyc required. REVIEWING to CHANGES_REQUESTED

Access Marketplace / vendors.review_kyc / Bearer JWT / Gates -

Path `kyc_id* {"type": "string", "format": "uuid"}, vendor_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `DecisionReason`

Inputs `object { reason_code* string }`

```json
{
  "reason_code": "REPLACE_PROOF"
}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `ReviewStatus` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 1,
  "state": "CHANGES_REQUESTED",
  "identity_check": "PENDING",
  "submitted_at": "2026-01-01T00:00:00Z",
  "valid_until": null,
  "reviewer_id": 7
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/kyc/${encodeURIComponent(ids.kyc_id)}/request-changes/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_start_review

**POST** `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/start-review/` / vendors / FRONTEND_VERIFICATION_REQUIRED

SUBMITTED to REVIEWING
Bearer JWT and all of vendors.review_kyc required. SUBMITTED to REVIEWING

Access Marketplace / vendors.review_kyc / Bearer JWT / Gates -

Path `kyc_id* {"type": "string", "format": "uuid"}, vendor_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `object`

Inputs `object`

```json
{}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `ReviewStatus` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "revision": 1,
  "state": "REVIEWING",
  "identity_check": "PENDING",
  "submitted_at": "2026-01-01T00:00:00Z",
  "valid_until": null,
  "reviewer_id": 7
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/kyc/${encodeURIComponent(ids.kyc_id)}/start-review/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_kyc_history

**GET** `/api/v1/admin/vendors/{vendor_id}/kyc/history/` / vendors / FRONTEND_VERIFICATION_REQUIRED

List KYC revisions newest first
Bearer JWT and all of vendors.review_kyc required. List KYC revisions newest first

Access Marketplace / vendors.review_kyc / Bearer JWT / Gates Sensitive prerequisites

Path `vendor_id* {"type": "string", "format": "uuid"}`

Query `page {"type": "integer", "minimum": 1}, page_size {"type": "integer", "maximum": 100, "minimum": 1}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `AdminPageReviewStatus` 

Contract example

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": "00000000-0000-4000-8000-000000000001",
      "revision": 1,
      "state": "REVIEWING",
      "identity_check": "PENDING",
      "submitted_at": "2026-01-01T00:00:00Z",
      "valid_until": null,
      "reviewer_id": 7
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/kyc/history/`, params })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_members

**GET** `/api/v1/admin/vendors/{vendor_id}/members/` / vendors / PERMISSION_BLOCKED

List memberships including revoked members
Bearer JWT and all of vendors.view_members required. List memberships including revoked members

Access Marketplace / vendors.view_members / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}`

Query `page {"type": "integer", "minimum": 1}, page_size {"type": "integer", "maximum": 100, "minimum": 1}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `AdminPageVendorMembership` 

Contract example

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": "00000000-0000-4000-8000-000000000001",
      "vendor_id": "00000000-0000-4000-8000-000000000001",
      "user_id": 4,
      "role": "OWNER",
      "is_active": true,
      "revoked_at": null,
      "created_at": "2026-01-01T00:00:00Z"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/members/`, params })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_progress

**GET** `/api/v1/admin/vendors/{vendor_id}/onboarding-progress/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read onboarding progress
Bearer JWT and all of vendors.view required. Read onboarding progress

Access Marketplace / vendors.view / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `VendorOnboardingProgress` 

Contract example

```json
{
  "vendor_id": "00000000-0000-4000-8000-000000000001",
  "status": "PENDING",
  "checks": {
    "ACTIVE_OWNER": true
  },
  "missing_requirements": [],
  "completed_steps": 10,
  "total_steps": 10,
  "percent_complete": 100
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/onboarding-progress/` })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_reactivate

**POST** `/api/v1/admin/vendors/{vendor_id}/reactivate/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Eligible SUSPENDED or HOLD to ACTIVE
Bearer JWT and all of vendors.activate required. Eligible SUSPENDED or HOLD to ACTIVE

Access Marketplace / vendors.activate / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `DecisionReason`

Inputs `object { reason_code* string }`

```json
{
  "reason_code": "REVIEW_COMPLETE"
}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `VendorProfile` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "store_name": "Sample Store",
  "slug": "sample-store",
  "status": "ACTIVE",
  "commission_rate": "10.00",
  "created_at": "2026-01-01T00:00:00Z",
  "updated_at": "2026-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/reactivate/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_suspend

**POST** `/api/v1/admin/vendors/{vendor_id}/suspend/` / vendors / FRONTEND_VERIFICATION_REQUIRED

PENDING, ACTIVE or HOLD to SUSPENDED
Bearer JWT and all of vendors.suspend required. PENDING, ACTIVE or HOLD to SUSPENDED

Access Marketplace / vendors.suspend / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `DecisionReason`

Inputs `object { reason_code* string }`

```json
{
  "reason_code": "POLICY_REVIEW"
}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `VendorProfile` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "store_name": "Sample Store",
  "slug": "sample-store",
  "status": "SUSPENDED",
  "commission_rate": "10.00",
  "created_at": "2026-01-01T00:00:00Z",
  "updated_at": "2026-01-01T00:00:00Z"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/suspend/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_warehouses

**GET** `/api/v1/admin/vendors/{vendor_id}/warehouses/` / vendors / FRONTEND_VERIFICATION_REQUIRED

List warehouse metadata
Bearer JWT and all of warehouses.approve required. List warehouse metadata

Access Marketplace / warehouses.approve / Bearer JWT / Gates Sensitive prerequisites

Path `vendor_id* {"type": "string", "format": "uuid"}`

Query `page {"type": "integer", "minimum": 1}, page_size {"type": "integer", "maximum": 100, "minimum": 1}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `AdminPageWarehouseList` 

Contract example

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": "00000000-0000-4000-8000-000000000001",
      "label": "North",
      "city": "Delhi",
      "region": "Delhi",
      "country": "IN",
      "postal_code": "110001",
      "pickup": true,
      "returns": true,
      "default_pickup": false,
      "default_return": false,
      "state": "ACTIVE"
    }
  ]
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/warehouses/`, params })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_warehouse

**GET** `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/` / vendors / FRONTEND_VERIFICATION_REQUIRED

Read audited warehouse masks
Bearer JWT and all of warehouses.approve, warehouses.reveal_contact, warehouses.reveal_address required. Read audited warehouse masks

Access Marketplace / warehouses.approve + warehouses.reveal_contact + warehouses.reveal_address / Bearer JWT / Gates Sensitive prerequisites

Path `vendor_id* {"type": "string", "format": "uuid"}, warehouse_id* {"type": "string", "format": "uuid"}`

No declared request body.

- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `WarehouseDetail` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "label": "North",
  "city": "Delhi",
  "region": "Delhi",
  "country": "IN",
  "postal_code": "110001",
  "pickup": true,
  "returns": true,
  "default_pickup": false,
  "default_return": false,
  "state": "ACTIVE",
  "contact": {
    "contact_name_masked": "S*****",
    "contact_phone_masked": "+********0001"
  },
  "address": {
    "address_line1_masked": "R***",
    "address_line2_masked": null
  }
}
```


```js
const { data } = await api.request({ method: "GET", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/warehouses/${encodeURIComponent(ids.warehouse_id)}/` })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_activate_site

**POST** `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/activate/` / vendors / FRONTEND_VERIFICATION_REQUIRED

PENDING or INACTIVE to ACTIVE. Active labels must be unique.
Bearer JWT and all of warehouses.approve required. PENDING or INACTIVE to ACTIVE. Active labels must be unique.

Access Marketplace / warehouses.approve / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}, warehouse_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `object`

Inputs `object`

```json
{}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `WarehouseList` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "label": "North",
  "city": "Delhi",
  "region": "Delhi",
  "country": "IN",
  "postal_code": "110001",
  "pickup": true,
  "returns": true,
  "default_pickup": false,
  "default_return": false,
  "state": "ACTIVE"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/warehouses/${encodeURIComponent(ids.warehouse_id)}/activate/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_deactivate_site

**POST** `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/deactivate/` / vendors / FRONTEND_VERIFICATION_REQUIRED

ACTIVE to INACTIVE and clear both defaults
Bearer JWT and all of warehouses.approve required. ACTIVE to INACTIVE and clear both defaults

Access Marketplace / warehouses.approve / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}, warehouse_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `object`

Inputs `object`

```json
{}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `WarehouseList` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "label": "North",
  "city": "Delhi",
  "region": "Delhi",
  "country": "IN",
  "postal_code": "110001",
  "pickup": true,
  "returns": true,
  "default_pickup": false,
  "default_return": false,
  "state": "INACTIVE"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/warehouses/${encodeURIComponent(ids.warehouse_id)}/deactivate/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)

### admin_vendors_reject_site

**POST** `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/reject/` / vendors / FRONTEND_VERIFICATION_REQUIRED

PENDING to REJECTED
Bearer JWT and all of warehouses.approve required. PENDING to REJECTED

Access Marketplace / warehouses.approve / Bearer JWT / Gates -

Path `vendor_id* {"type": "string", "format": "uuid"}, warehouse_id* {"type": "string", "format": "uuid"}`

Send `application/json` / `DecisionReason`

Inputs `object { reason_code* string }`

```json
{
  "reason_code": "ADDRESS_INVALID"
}
```


- `400` `object { code string, detail string }` Invalid fields, reason, eligibility or verification prerequisites.

- `401` `object { code string, detail string }` Bearer JWT required.

- `403` `object { code string, detail string }` Missing grants, conflicted membership or superuser bypass.

- `404` `object { code string, detail string }` No matching vendor, scoped record or page.

- `409` `object { code string, detail string }` Invalid transition or duplicate.

- `415` `object { code string, detail string }` JSON required.

- `429` `object { code string, detail string }` Vendor throttle exceeded.

- `503` `object { code string, detail string }` Required evidence, audit, provider or sensitive writes unavailable.

- `200` `WarehouseList` 

Contract example

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "label": "North",
  "city": "Delhi",
  "region": "Delhi",
  "country": "IN",
  "postal_code": "110001",
  "pickup": true,
  "returns": true,
  "default_pickup": false,
  "default_return": false,
  "state": "REJECTED"
}
```


```js
const { data } = await api.request({ method: "POST", url: `/api/v1/admin/vendors/${encodeURIComponent(ids.vendor_id)}/warehouses/${encodeURIComponent(ids.warehouse_id)}/reject/`, data: input })
```

[Module collection](admin_vendors_kyc.postman_collection.json)
