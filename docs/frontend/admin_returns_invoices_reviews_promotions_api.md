# Admin Returns, Invoices, Reviews & Promotions API

> **Total operations:** 43 | **Postman collection:** [`admin_invoices_reviews_promotions.postman_collection.json`](admin_invoices_reviews_promotions.postman_collection.json)

Return review/reverse-logistics/inspection (`admin_returns.postman_collection.json`), non-statutory draft invoice preparation, review moderation queue, and platform/vendor coupon administration.

## Authentication & Error Conventions

- Header: `Authorization: Bearer <access_token>` (`AccountJWTAuthentication`).
- Marketplace admin routes return `{"error_code": "lower_snake", "detail": "..."}`; `vendors/` admin routes return `{"code": "UPPER_SNAKE", "detail": "..."}`.
- Marketplace admin routes explicitly **deny** `is_superuser=True` bypass and conflicted active `VendorMembership` (`403`).

## Module: `admin_returns` (25 ops)

- **App:** `orders` | **Status:** `PARTIALLY_IMPLEMENTED`
- **Auth:** Unaffiliated granular RBAC (`is_superuser=True` denied `403`)
- **Permissions:** `orders.return.view/review/approve/reject/evidence.view/pickup/inspect`
- **Feature flags:** Admin routes gate-independent; evidence requires private storage+AV
- **Notes:** No automatic refund execution; evidence upload blocked without storage/AV.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/returns/` | `admin_returns_list` | customer_id, date_from, date_to, order_id, page, page_size, reason_id, status, suborder_id, vendor_id | `—` | `ReturnRowPage` |
| `GET` | `/api/v1/admin/returns/pending/` | `admin_returns_pending` | customer_id, date_from, date_to, order_id, page, page_size, reason_id, status, suborder_id, vendor_id | `—` | `ReturnRowPage` |
| `GET` | `/api/v1/admin/returns/{return_id}/` | `admin_returns_detail` | — | `—` | `AdminReturnDetail` |
| `POST` | `/api/v1/admin/returns/{return_id}/approve/` | `admin_returns_approve` | — | `ReturnApproval` | `ReturnRow` |
| `GET` | `/api/v1/admin/returns/{return_id}/evidence/` | `admin_returns_evidence` | page, page_size | `—` | `EvidenceMetadataPage` |
| `POST` | `/api/v1/admin/returns/{return_id}/evidence/` | `admin_returns_attach_evidence` | — | `EvidenceUpload` | `EvidenceReceipt` |
| `GET` | `/api/v1/admin/returns/{return_id}/evidence/{evidence_id}/download/` | `admin_returns_download_evidence` | format | `—` | `string` |
| `GET` | `/api/v1/admin/returns/{return_id}/history/` | `admin_returns_history` | page, page_size | `—` | `AdminReturnEventPage` |
| `GET` | `/api/v1/admin/returns/{return_id}/inspection/` | `admin_returns_inspection_summary` | — | `—` | `InspectionSummary` |
| `POST` | `/api/v1/admin/returns/{return_id}/inspection/finalize/` | `admin_returns_inspection_finalize` | — | `—` | `ReturnRow` |
| `POST` | `/api/v1/admin/returns/{return_id}/inspection/items/` | `admin_returns_inspection_items` | — | `InspectionInput` | `InspectionRecord` |
| `POST` | `/api/v1/admin/returns/{return_id}/inspection/start/` | `admin_returns_inspection_start` | — | `—` | `ReturnRow` |
| `GET` | `/api/v1/admin/returns/{return_id}/items/` | `admin_returns_items` | page, page_size | `—` | `ReturnLinePage` |
| `GET` | `/api/v1/admin/returns/{return_id}/pickups/` | `admin_returns_pickup_history` | page, page_size | `—` | `PickupAttemptPage` |
| `POST` | `/api/v1/admin/returns/{return_id}/pickups/` | `admin_returns_schedule` | — | `PickupSchedule` | `PickupAttempt` |
| `POST` | `/api/v1/admin/returns/{return_id}/pickups/retry/` | `admin_returns_retry` | — | `PickupSchedule` | `PickupAttempt` |
| `GET` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/` | `admin_returns_pickup_detail` | — | `—` | `PickupAttempt` |
| `POST` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/cancel/` | `admin_returns_pickup_cancel` | — | `—` | `PickupAttempt` |
| `POST` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/failure/` | `admin_returns_pickup_failure` | — | `PickupFailure` | `PickupAttempt` |
| `POST` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/in-transit/` | `admin_returns_pickup_in_transit` | — | `—` | `PickupAttempt` |
| `POST` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/picked-up/` | `admin_returns_pickup_picked_up` | — | `PickupConfirmation` | `PickupAttempt` |
| `POST` | `/api/v1/admin/returns/{return_id}/pickups/{shipment_id}/receive/` | `admin_returns_pickup_receive` | — | `—` | `PickupAttempt` |
| `POST` | `/api/v1/admin/returns/{return_id}/reject/` | `admin_returns_reject` | — | `ReturnRejection` | `ReturnRow` |
| `POST` | `/api/v1/admin/returns/{return_id}/start-review/` | `admin_returns_start_review` | — | `—` | `ReturnRow` |
| `GET` | `/api/v1/admin/returns/{return_id}/warehouses/` | `admin_returns_warehouses` | page, page_size | `—` | `ReturnSitePage` |

## Module: `admin_invoices` (5 ops)

- **App:** `orders` | **Status:** `PARTIALLY_IMPLEMENTED`
- **Auth:** Unaffiliated granular RBAC (`is_superuser=True` denied `403`)
- **Permissions:** `orders.invoice.view` / `orders.invoice.manage`
- **Feature flags:** Admin routes gate-independent; `MARKETPLACE_GST_ENABLED=False` blocks finalization
- **Notes:** Non-statutory draft PDFs only; legal GST issuance `POLICY_BLOCKED`.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/invoices/` | `admin_invoice_list` | date_from, date_to, financial_year, invoice_number, order_number, page, page_size, status, suborder_number, vendor_id | `—` | `InvoicePage` |
| `POST` | `/api/v1/admin/invoices/prepare/` | `admin_invoice_prepare` | — | `PrepareInvoice` | `InvoiceSnapshot` |
| `GET` | `/api/v1/admin/invoices/{invoice_id}/` | `admin_invoice_detail` | — | `—` | `InvoiceSnapshot` |
| `GET` | `/api/v1/admin/invoices/{invoice_id}/download/` | `admin_invoice_download` | None | None | PDF attachment |
| `GET` | `/api/v1/admin/invoices/{invoice_id}/items/` | `admin_invoice_items` | page, page_size | `—` | `InvoiceLinePage` |

## Module: `admin_reviews` (6 ops)

- **App:** `orders` | **Status:** `IMPLEMENTED_FEATURE_GATED`
- **Auth:** Unaffiliated granular RBAC (`is_superuser=True` denied `403`)
- **Permissions:** `reviews.admin.view` / `reviews.admin.moderate`
- **Feature flags:** `MARKETPLACE_REVIEW_MODERATION_ENABLED=False` on transitions
- **Notes:** Review queue and moderation decisions.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/reviews/` | `marketplace_reviews_admin_list` | page, page_size, status | `—` | `ModerationPage` |
| `GET` | `/api/v1/admin/reviews/{review_id}/` | `marketplace_reviews_admin_detail` | — | `—` | `ModerationReview` |
| `POST` | `/api/v1/admin/reviews/{review_id}/approve/` | `marketplace_reviews_admin_approve` | — | `ModerationInput` | `ModerationReview` |
| `POST` | `/api/v1/admin/reviews/{review_id}/hide/` | `marketplace_reviews_admin_hide` | — | `ModerationInput` | `ModerationReview` |
| `POST` | `/api/v1/admin/reviews/{review_id}/reject/` | `marketplace_reviews_admin_reject` | — | `ModerationInput` | `ModerationReview` |
| `POST` | `/api/v1/admin/reviews/{review_id}/restore/` | `marketplace_reviews_admin_restore` | — | `ModerationInput` | `ModerationReview` |

## Module: `admin_promotions` (7 ops)

- **App:** `promotions` | **Status:** `PARTIALLY_IMPLEMENTED`
- **Auth:** Unaffiliated granular RBAC (`is_superuser=True` denied `403`)
- **Permissions:** `promotions.marketplace.view` / `promotions.marketplace.manage`
- **Feature flags:** Gate-independent
- **Notes:** Coupon config & read-only redemption list; checkout application/stacking disabled.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/promotions/marketplace/coupons/` | `marketplace_admin_coupons_list` | code, currency, discount_type, effective_status, expired, funding_source, is_active, ordering, owner_type, page, page_size, search, valid_from, valid_to, vendor_id | `—` | `AdminCouponList` |
| `POST` | `/api/v1/admin/promotions/marketplace/coupons/` | `marketplace_admin_coupons_create` | — | `AdminCouponCreateInput` | `AdminCoupon` |
| `GET` | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/` | `marketplace_admin_coupons_retrieve` | — | `—` | `AdminCoupon` |
| `PATCH` | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/` | `marketplace_admin_coupons_partial_update` | — | `PatchedCouponUpdateInput` | `AdminCoupon` |
| `POST` | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/activate/` | `marketplace_admin_coupons_activate` | — | `—` | `AdminCoupon` |
| `POST` | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/deactivate/` | `marketplace_admin_coupons_deactivate` | — | `—` | `AdminCoupon` |
| `GET` | `/api/v1/admin/promotions/marketplace/coupons/{coupon_id}/redemptions/` | `marketplace_admin_coupon_redemptions_list` | page, page_size, status | `—` | `AdminCouponRedemptionList` |

## Quick Axios Example

```ts
import axios from "axios";

const adminApi = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const fetchList = (params?: Record<string, unknown>) =>
  adminApi.get("/api/v1/admin/returns/", { params }).then((r) => r.data);
```

## Return financial evidence and stock restoration

- GET /api/v1/orders/marketplace/returns/{return_id}/refunds/ lists linked refund records for the owning customer.
- GET /api/v1/admin/returns/{return_id}/refunds/ lists linked refund records, seller allocations, dispatch and latest observation metadata. Requires orders.return.financial.view.
- GET /api/v1/admin/returns/{return_id}/financial-context/ shows inspection quantities and original merchandise and tax ceilings. Requires orders.return.financial.view. These ceilings precede prior allocation and policy deductions and do not authorize a refund.
- POST /api/v1/admin/returns/{return_id}/inspection/restock/ takes an item_id from that return. Requires inventory.offer.manage and orders.return.inspect. After final inspection, it adds accepted RESTOCKABLE units to the consumed reservation's original active, tracked inventory when that warehouse received the return. Retries return the existing movement.

Marketplace refund requests, approvals and gateway execution require approved financial rules and a marketplace-capable trusted service. Return-window configuration, coupon and shipping treatment, COD refunds, seller liability, cross-warehouse stock transfer and credit notes remain pending.
