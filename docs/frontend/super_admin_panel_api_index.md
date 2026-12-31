# MindManthan Super Admin & Shared Admin API Index

[Styla V2 reconciliation](styla_api_integration_status.md) supersedes older rollout and permission notes.

> **Verified against `backend/schema.yml`:** **411 paths / 535 unique operations** total (`0` duplicate operation IDs, `0` warnings).
> **Explicit Admin / RBAC / Platform operations:** **`171`** unique `(method, path)` pairs (`0` duplicates), broken down into:
> - **superuser for tenant/domain management with scoped settings exception (`tenants/`):** platform multi-tenant admin routes.
> - **Staff/Admin + Dynamic RBAC (`store/`, `accounts/staff/`, `authorization/`, legacy `orders/admin/`, legacy `payments/admin/`):** shared internal administrative operations.
> - **Unaffiliated Granular RBAC — NO superuser bypass (`admin/vendors/`, `admin/offers/`, `admin/inventory/`, `admin/orders/marketplace/`, `admin/payments/marketplace/`, `admin/shipments/`, `admin/returns/`, `admin/invoices/`, `admin/reviews/`, `admin/promotions/marketplace/`):** `is_superuser=True` AND active vendor-affiliated users are intentionally denied `403`.

> **Critical Scope Warning:** Dedicated **Super Admin Seller Payout & Settlement APIs do NOT exist** (pending SPA-4D/SPA-4E policy sign-off). `/api/v1/admin/payments/marketplace/` lists **customer-to-platform payment transactions**, not seller payouts.

## Module Index

| Module | Django App | Ops | Status | Guide | Postman Collection |
| --- | --- | --- | --- | --- | --- |
| Vendor Management & KYC | `vendors` | 27 | `IMPLEMENTED_FEATURE_GATED` | [`admin_vendors_kyc_api.md`](admin_vendors_kyc_api.md) | [`admin_vendors_kyc.postman_collection.json`](admin_vendors_kyc.postman_collection.json) |
| Offer Moderation | `catalog` | 8 | `IMPLEMENTED` | [`admin_offers_inventory_api.md`](admin_offers_inventory_api.md) | [`admin_offers_inventory.postman_collection.json`](admin_offers_inventory.postman_collection.json) |
| Marketplace Inventory | `inventory` | 6 | `IMPLEMENTED` | [`admin_offers_inventory_api.md`](admin_offers_inventory_api.md) | [`admin_offers_inventory.postman_collection.json`](admin_offers_inventory.postman_collection.json) |
| Marketplace Orders | `orders` | 8 | `IMPLEMENTED` | [`admin_orders_shipments_api.md`](admin_orders_shipments_api.md) | [`admin_orders_shipments.postman_collection.json`](admin_orders_shipments.postman_collection.json) |
| Legacy Orders (Admin) | `orders` | 9 | `IMPLEMENTED` | [`admin_orders_shipments_api.md`](admin_orders_shipments_api.md) | [`admin_orders_shipments.postman_collection.json`](admin_orders_shipments.postman_collection.json) |
| Shipments & Fulfillment | `shipping` | 8 | `PARTIALLY_IMPLEMENTED` | [`admin_orders_shipments_api.md`](admin_orders_shipments_api.md) | [`admin_orders_shipments.postman_collection.json`](admin_orders_shipments.postman_collection.json) |
| Marketplace Payments *(NOT payouts)* | `payments` | 4 | `IMPLEMENTED` (deployed, anonymous 401) | [`admin_payments_refunds_api.md`](admin_payments_refunds_api.md) | [`admin_payments_refunds.postman_collection.json`](admin_payments_refunds.postman_collection.json) |
| Legacy Payments, Refunds & COD | `payments` | 21 | `PARTIALLY_IMPLEMENTED` | [`admin_payments_refunds_api.md`](admin_payments_refunds_api.md) | [`admin_payments_refunds.postman_collection.json`](admin_payments_refunds.postman_collection.json) |
| Returns, Pickups & Inspection | `orders` | 25 | `PARTIALLY_IMPLEMENTED` | [`admin_returns_invoices_reviews_promotions_api.md`](admin_returns_invoices_reviews_promotions_api.md) | [`admin_returns.postman_collection.json`](admin_returns.postman_collection.json) |
| Draft Invoices | `orders` | 5 | `PARTIALLY_IMPLEMENTED` | [`admin_returns_invoices_reviews_promotions_api.md`](admin_returns_invoices_reviews_promotions_api.md) | [`admin_invoices_reviews_promotions.postman_collection.json`](admin_invoices_reviews_promotions.postman_collection.json) |
| Review Moderation | `orders` | 6 | `IMPLEMENTED_FEATURE_GATED` | [`admin_returns_invoices_reviews_promotions_api.md`](admin_returns_invoices_reviews_promotions_api.md) | [`admin_invoices_reviews_promotions.postman_collection.json`](admin_invoices_reviews_promotions.postman_collection.json) |
| Marketplace Promotions | `promotions` | 7 | `PARTIALLY_IMPLEMENTED` | [`admin_returns_invoices_reviews_promotions_api.md`](admin_returns_invoices_reviews_promotions_api.md) | [`admin_invoices_reviews_promotions.postman_collection.json`](admin_invoices_reviews_promotions.postman_collection.json) |
| Staff & RBAC | `accounts` / `authorization` | 17 | `IMPLEMENTED` | [`admin_rbac_platform_api.md`](admin_rbac_platform_api.md) | [`admin_rbac_platform.postman_collection.json`](admin_rbac_platform.postman_collection.json) |
| Tenants & Store Platform | `tenants` / `store` | 20 | `IMPLEMENTED` | [`admin_rbac_platform_api.md`](admin_rbac_platform_api.md) | [`admin_rbac_platform.postman_collection.json`](admin_rbac_platform.postman_collection.json) |

**Total explicit Admin/RBAC/Platform operations:** `27+8+6+8+9+8+4+21+25+5+6+7+17+20 = 171`

## Complete Operation Matrix (171 Operations)

| Module | App | Method | Path | Operation ID | Auth / Role | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `admin_inventory` | `inventory` | `GET` | `/api/v1/admin/inventory/` | `admin_inventory_list` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_inventory` | `inventory` | `GET` | `/api/v1/admin/inventory/{inventory_id}/` | `admin_inventory_detail` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_inventory` | `inventory` | `PATCH` | `/api/v1/admin/inventory/{inventory_id}/` | `admin_inventory_update_config` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_inventory` | `inventory` | `POST` | `/api/v1/admin/inventory/{inventory_id}/adjust/` | `admin_inventory_adjust` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_inventory` | `inventory` | `GET` | `/api/v1/admin/inventory/{inventory_id}/movements/` | `admin_inventory_movements` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_inventory` | `inventory` | `GET` | `/api/v1/admin/inventory/{inventory_id}/reservations/` | `admin_inventory_reservations` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_invoices` | `orders` | `GET` | `/api/v1/admin/invoices/` | `admin_invoice_list` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_invoices` | `orders` | `POST` | `/api/v1/admin/invoices/prepare/` | `admin_invoice_prepare` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_invoices` | `orders` | `GET` | `/api/v1/admin/invoices/{invoice_id}/` | `admin_invoice_detail` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_invoices` | `orders` | `GET` | `/api/v1/admin/invoices/{invoice_id}/download/` | `admin_invoice_download` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_invoices` | `orders` | `GET` | `/api/v1/admin/invoices/{invoice_id}/items/` | `admin_invoice_items` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_offers` | `catalog` | `GET` | `/api/v1/admin/offers/` | `v1_admin_offers_list` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_offers` | `catalog` | `GET` | `/api/v1/admin/offers/pending/` | `v1_admin_offers_pending_list` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_offers` | `catalog` | `GET` | `/api/v1/admin/offers/{offer_id}/` | `v1_admin_offers_retrieve` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_offers` | `catalog` | `POST` | `/api/v1/admin/offers/{offer_id}/approve/` | `v1_admin_offers_approve_create` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_offers` | `catalog` | `GET` | `/api/v1/admin/offers/{offer_id}/history/` | `v1_admin_offers_history_retrieve` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_offers` | `catalog` | `POST` | `/api/v1/admin/offers/{offer_id}/reject/` | `v1_admin_offers_reject_create` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_offers` | `catalog` | `POST` | `/api/v1/admin/offers/{offer_id}/suspend/` | `v1_admin_offers_suspend_create` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_offers` | `catalog` | `POST` | `/api/v1/admin/offers/{offer_id}/unsuspend/` | `v1_admin_offers_unsuspend_create` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_orders_legacy` | `orders` | `GET` | `/api/v1/orders/admin/` | `admin_orders_list` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `admin_orders_legacy` | `orders` | `GET` | `/api/v1/orders/admin/{id}/` | `admin_orders_detail` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `admin_orders_legacy` | `orders` | `POST` | `/api/v1/orders/admin/{id}/cancel/` | `admin_orders_cancel` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `admin_orders_legacy` | `orders` | `POST` | `/api/v1/orders/admin/{id}/confirm/` | `admin_orders_confirm` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `admin_orders_legacy` | `orders` | `POST` | `/api/v1/orders/admin/{id}/deliver/` | `admin_orders_deliver` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `admin_orders_legacy` | `orders` | `GET` | `/api/v1/orders/admin/{id}/history/` | `admin_orders_history` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `admin_orders_legacy` | `orders` | `POST` | `/api/v1/orders/admin/{id}/pack/` | `admin_orders_pack` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `admin_orders_legacy` | `orders` | `POST` | `/api/v1/orders/admin/{id}/process/` | `admin_orders_process` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `admin_orders_legacy` | `orders` | `POST` | `/api/v1/orders/admin/{id}/ship/` | `admin_orders_ship` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `admin_orders_marketplace` | `orders` | `GET` | `/api/v1/admin/orders/marketplace/` | `admin_marketplace_orders_list` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_orders_marketplace` | `orders` | `GET` | `/api/v1/admin/orders/marketplace/suborders/` | `admin_marketplace_suborders_list` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_orders_marketplace` | `orders` | `GET` | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/` | `admin_marketplace_suborders_retrieve` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_orders_marketplace` | `orders` | `POST` | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/cancel/` | `admin_marketplace_suborders_cancel` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_orders_marketplace` | `orders` | `GET` | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/history/` | `admin_marketplace_suborders_history` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_orders_marketplace` | `orders` | `POST` | `/api/v1/admin/orders/marketplace/suborders/{suborder_id}/transition/` | `admin_marketplace_suborders_transition` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_orders_marketplace` | `orders` | `GET` | `/api/v1/admin/orders/marketplace/{order_id}/` | `admin_marketplace_orders_retrieve` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_orders_marketplace` | `orders` | `POST` | `/api/v1/admin/orders/marketplace/{order_id}/cancel/` | `admin_marketplace_orders_cancel` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `GET` | `/api/v1/payments/admin/` | `payments_admin_list` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `GET` | `/api/v1/payments/admin/refunds/` | `payments_admin_refunds` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/refunds/` | `payments_refund_request` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `GET` | `/api/v1/payments/admin/refunds/{id}/` | `payments_admin_refund` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/refunds/{id}/approve/` | `payments_refund_approve` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/refunds/{id}/cancel/` | `payments_refund_cancel` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/refunds/{id}/execute/` | `payments_refund_execute` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/refunds/{id}/reconcile/` | `payments_refund_reconcile` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/refunds/{id}/reject/` | `payments_refund_reject` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `GET` | `/api/v1/payments/admin/webhooks/` | `payments_events` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `GET` | `/api/v1/payments/admin/webhooks/{id}/` | `payments_event` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/webhooks/{id}/retry/` | `payments_event_retry` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `GET` | `/api/v1/payments/admin/{id}/` | `payments_admin_detail` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `GET` | `/api/v1/payments/admin/{id}/cod/` | `payments_cod` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/{id}/cod/dispute/` | `payments_cod_dispute` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/{id}/cod/reconcile/` | `payments_cod_reconcile` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/{id}/cod/record/` | `payments_cod_record` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/{id}/cod/reject/` | `payments_cod_reject` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/{id}/cod/verify/` | `payments_cod_verify` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/{id}/reconcile/` | `payments_reconcile` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_legacy` | `payments` | `POST` | `/api/v1/payments/admin/{id}/recover/` | `payments_recover` | Staff/Admin + RBAC | `PARTIALLY_IMPLEMENTED` |
| `admin_payments_marketplace` | `payments` | `GET` | `/api/v1/admin/payments/marketplace/` | `admin_marketplace_payments_list` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_payments_marketplace` | `payments` | `GET` | `/api/v1/admin/payments/marketplace/{payment_id}/` | `admin_marketplace_payments_retrieve` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_payments_marketplace` | `payments` | `GET` | `/api/v1/admin/payments/marketplace/{payment_id}/attempts/` | `admin_marketplace_payments_attempts_list` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_payments_marketplace` | `payments` | `POST` | `/api/v1/admin/payments/marketplace/{payment_id}/reconcile/` | `admin_marketplace_payments_reconcile` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED` |
| `admin_promotions` | `promotions` | `GET` | `/api/v1/admin/promotions/marketplace/coupons/` | `marketplace_admin_coupons_list` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_promotions` | `promotions` | `POST` | `/api/v1/admin/promotions/marketplace/coupons/` | `marketplace_admin_coupons_create` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_promotions` | `promotions` | `GET` | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/` | `marketplace_admin_coupons_retrieve` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_promotions` | `promotions` | `PATCH` | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/` | `marketplace_admin_coupons_partial_update` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_promotions` | `promotions` | `POST` | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/activate/` | `marketplace_admin_coupons_activate` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_promotions` | `promotions` | `POST` | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/deactivate/` | `marketplace_admin_coupons_deactivate` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_promotions` | `promotions` | `GET` | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/redemptions/` | `marketplace_admin_coupon_redemptions_list` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `GET` | `/api/v1/admin/returns/` | `admin_returns_list` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `GET` | `/api/v1/admin/returns/pending/` | `admin_returns_pending` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `GET` | `/api/v1/admin/returns/{return_id}/` | `admin_returns_detail` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/approve/` | `admin_returns_approve` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `GET` | `/api/v1/admin/returns/{return_id}/evidence/` | `admin_returns_evidence` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/evidence/` | `admin_returns_attach_evidence` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `GET` | `/api/v1/admin/returns/{return_id}/evidence/{evidence_id}/download/` | `admin_returns_download_evidence` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `GET` | `/api/v1/admin/returns/{return_id}/history/` | `admin_returns_history` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `GET` | `/api/v1/admin/returns/{return_id}/inspection/` | `admin_returns_inspection_summary` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/inspection/finalize/` | `admin_returns_inspection_finalize` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/inspection/items/` | `admin_returns_inspection_items` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/inspection/start/` | `admin_returns_inspection_start` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `GET` | `/api/v1/admin/returns/{return_id}/items/` | `admin_returns_items` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `GET` | `/api/v1/admin/returns/{return_id}/pickups/` | `admin_returns_pickup_history` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/pickups/` | `admin_returns_schedule` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/pickups/retry/` | `admin_returns_retry` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `GET` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/` | `admin_returns_pickup_detail` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/cancel/` | `admin_returns_pickup_cancel` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/failure/` | `admin_returns_pickup_failure` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/in-transit/` | `admin_returns_pickup_in_transit` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/picked-up/` | `admin_returns_pickup_picked_up` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/receive/` | `admin_returns_pickup_receive` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/reject/` | `admin_returns_reject` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `POST` | `/api/v1/admin/returns/{return_id}/start-review/` | `admin_returns_start_review` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_returns` | `orders` | `GET` | `/api/v1/admin/returns/{return_id}/warehouses/` | `admin_returns_warehouses` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_reviews` | `orders` | `GET` | `/api/v1/admin/reviews/` | `marketplace_reviews_admin_list` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_reviews` | `orders` | `GET` | `/api/v1/admin/reviews/{review_id}/` | `marketplace_reviews_admin_detail` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_reviews` | `orders` | `POST` | `/api/v1/admin/reviews/{review_id}/approve/` | `marketplace_reviews_admin_approve` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_reviews` | `orders` | `POST` | `/api/v1/admin/reviews/{review_id}/hide/` | `marketplace_reviews_admin_hide` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_reviews` | `orders` | `POST` | `/api/v1/admin/reviews/{review_id}/reject/` | `marketplace_reviews_admin_reject` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_reviews` | `orders` | `POST` | `/api/v1/admin/reviews/{review_id}/restore/` | `marketplace_reviews_admin_restore` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_shipments` | `shipping` | `GET` | `/api/v1/admin/shipments/` | `marketplace_admin_shipments_list` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_shipments` | `shipping` | `POST` | `/api/v1/admin/shipments/` | `marketplace_admin_shipments_create` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_shipments` | `shipping` | `GET` | `/api/v1/admin/shipments/{shipment_id}/` | `marketplace_admin_shipments_retrieve` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_shipments` | `shipping` | `POST` | `/api/v1/admin/shipments/{shipment_id}/assign-tracking/` | `marketplace_admin_shipments_assign_tracking` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_shipments` | `shipping` | `POST` | `/api/v1/admin/shipments/{shipment_id}/cancel/` | `marketplace_admin_shipments_cancel` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_shipments` | `shipping` | `POST` | `/api/v1/admin/shipments/{shipment_id}/ready/` | `marketplace_admin_shipments_ready` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_shipments` | `shipping` | `GET` | `/api/v1/admin/shipments/{shipment_id}/tracking/` | `marketplace_admin_shipments_tracking` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_shipments` | `shipping` | `POST` | `/api/v1/admin/shipments/{shipment_id}/transition/` | `marketplace_admin_shipments_transition` | Unaffiliated RBAC (no superuser bypass) | `PARTIALLY_IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `GET` | `/api/v1/store/config/` | `v1_store_config_retrieve` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `PUT` | `/api/v1/store/config/` | `v1_store_config_update` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `PATCH` | `/api/v1/store/config/` | `v1_store_config_partial_update` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `GET` | `/api/v1/store/profile/` | `v1_store_profile_retrieve` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `PUT` | `/api/v1/store/profile/` | `v1_store_profile_update` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `PATCH` | `/api/v1/store/profile/` | `v1_store_profile_partial_update` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `GET` | `/api/v1/tenants/` | `v1_tenants_list` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `POST` | `/api/v1/tenants/` | `v1_tenants_create` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `GET` | `/api/v1/tenants/{id}/` | `v1_tenants_retrieve` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `PUT` | `/api/v1/tenants/{id}/` | `v1_tenants_update` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `PATCH` | `/api/v1/tenants/{id}/` | `v1_tenants_partial_update` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `GET` | `/api/v1/tenants/{tenant_id}/domains/` | `v1_tenants_domains_list` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `POST` | `/api/v1/tenants/{tenant_id}/domains/` | `v1_tenants_domains_create` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `GET` | `/api/v1/tenants/{tenant_id}/domains/{id}/` | `v1_tenants_domains_retrieve` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `PUT` | `/api/v1/tenants/{tenant_id}/domains/{id}/` | `v1_tenants_domains_update` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `PATCH` | `/api/v1/tenants/{tenant_id}/domains/{id}/` | `v1_tenants_domains_partial_update` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `DELETE` | `/api/v1/tenants/{tenant_id}/domains/{id}/` | `v1_tenants_domains_destroy` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `GET` | `/api/v1/tenants/{tenant_id}/settings/` | `v1_tenants_settings_retrieve` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `PUT` | `/api/v1/tenants/{tenant_id}/settings/` | `v1_tenants_settings_update` | See Styla action permissions | `IMPLEMENTED` |
| `admin_tenants_platform` | `tenants / store` | `PATCH` | `/api/v1/tenants/{tenant_id}/settings/` | `v1_tenants_settings_partial_update` | See Styla action permissions | `IMPLEMENTED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/` | `admin_vendors_directory` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/` | `admin_vendors_profile` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/activate/` | `admin_vendors_activate` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/bank-account/` | `admin_vendors_bank` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/bank-account/reject/` | `admin_vendors_reject_bank` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/bank-account/status/` | `admin_vendors_bank_status` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/documents/` | `admin_vendors_documents` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/` | `admin_vendors_document` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/reject/` | `admin_vendors_reject_document` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/verify/` | `admin_vendors_verify_document` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/eligibility/` | `admin_vendors_eligibility` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/history/` | `admin_vendors_history` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/kyc/` | `admin_vendors_current_kyc` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/kyc/history/` | `admin_vendors_kyc_history` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/approve/` | `admin_vendors_approve_kyc` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/reject/` | `admin_vendors_reject_kyc` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/request-changes/` | `admin_vendors_request_changes` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/start-review/` | `admin_vendors_start_review` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/members/` | `admin_vendors_members` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/onboarding-progress/` | `admin_vendors_progress` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/reactivate/` | `admin_vendors_reactivate` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/suspend/` | `admin_vendors_suspend` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/warehouses/` | `admin_vendors_warehouses` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `GET` | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/` | `admin_vendors_warehouse` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/activate/` | `admin_vendors_activate_site` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/deactivate/` | `admin_vendors_deactivate_site` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `admin_vendors` | `vendors` | `POST` | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/reject/` | `admin_vendors_reject_site` | Unaffiliated RBAC (no superuser bypass) | `IMPLEMENTED_FEATURE_GATED` |
| `shared_staff_rbac` | `accounts / authorization` | `GET` | `/api/v1/accounts/staff/` | `v1_accounts_staff_list` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `POST` | `/api/v1/accounts/staff/` | `v1_accounts_staff_create` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `GET` | `/api/v1/accounts/staff/{id}/` | `v1_accounts_staff_member_retrieve` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `PATCH` | `/api/v1/accounts/staff/{id}/` | `v1_accounts_staff_member_update` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `DELETE` | `/api/v1/accounts/staff/{id}/` | `v1_accounts_staff_member_delete` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `GET` | `/api/v1/authorization/me/permissions/` | `v1_authorization_me_permissions_retrieve` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `GET` | `/api/v1/authorization/permissions/` | `v1_authorization_permissions_list` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `GET` | `/api/v1/authorization/roles/` | `v1_authorization_roles_list` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `POST` | `/api/v1/authorization/roles/` | `v1_authorization_roles_create` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `GET` | `/api/v1/authorization/roles/{id}/` | `v1_authorization_roles_retrieve` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `PUT` | `/api/v1/authorization/roles/{id}/` | `v1_authorization_roles_update` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `PATCH` | `/api/v1/authorization/roles/{id}/` | `v1_authorization_roles_partial_update` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `DELETE` | `/api/v1/authorization/roles/{id}/` | `v1_authorization_roles_destroy` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `POST` | `/api/v1/authorization/roles/{role_id}/permissions/` | `v1_authorization_roles_permissions_create` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `GET` | `/api/v1/authorization/users/{user_id}/roles/` | `v1_authorization_users_roles_list` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `POST` | `/api/v1/authorization/users/{user_id}/roles/assign/` | `v1_authorization_users_roles_assign_create` | Staff/Admin + RBAC | `IMPLEMENTED` |
| `shared_staff_rbac` | `accounts / authorization` | `DELETE` | `/api/v1/authorization/users/{user_id}/roles/{role_id}/` | `v1_authorization_users_roles_destroy` | Staff/Admin + RBAC | `IMPLEMENTED` |
