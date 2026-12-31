# Admin Payments & Refunds API (Customer Payments — NOT Seller Payouts)

[Styla V2 reconciliation](styla_api_integration_status.md) supersedes older rollout and permission notes.

> **Total operations:** 25 | **Postman collection:** [`admin_payments_refunds.postman_collection.json`](admin_payments_refunds.postman_collection.json)

Customer-to-platform payment reconciliation, legacy refunds (disabled by default), COD verification, and webhook retries.

> GET /api/v1/admin/payments/marketplace/ is deployed and gate-independent. Anonymous GET returned 401. Use payments.marketplace.view for customer payment transactions only.

## Authentication & Error Conventions

- Header: `Authorization: Bearer <access_token>` (`AccountJWTAuthentication`).
- Marketplace admin routes return `{"error_code": "lower_snake", "detail": "..."}`; `vendors/` admin routes return `{"code": "UPPER_SNAKE", "detail": "..."}`.
- Marketplace admin routes explicitly **deny** `is_superuser=True` bypass and conflicted active `VendorMembership` (`403`).

## Module: `admin_payments_marketplace` (4 ops)

- **App:** `payments` | **Status:** `IMPLEMENTED`
- **Auth:** Unaffiliated granular RBAC (`is_superuser=True` & active vendor members denied `403`)
- **Permissions:** `payments.marketplace.view` / `payments.marketplace.reconcile`
- **Feature flags:** None (intentionally gate-independent)
- **Notes:** Customer marketplace **payment transactions**, NOT seller payouts. Running `ecom_backend` image (`2026-12-26`) lacks these routes (HTML 404 until rebuilt).

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/payments/marketplace/` | `admin_marketplace_payments_list` | — | `—` | `AdminMarketplacePaymentList` |
| `GET` | `/api/v1/admin/payments/marketplace/{payment_id}/` | `admin_marketplace_payments_retrieve` | — | `—` | `AdminMarketplacePaymentDetail` |
| `GET` | `/api/v1/admin/payments/marketplace/{payment_id}/attempts/` | `admin_marketplace_payments_attempts_list` | — | `—` | `array` |
| `POST` | `/api/v1/admin/payments/marketplace/{payment_id}/reconcile/` | `admin_marketplace_payments_reconcile` | — | `MarketplacePaymentReconcileInput` | `AdminMarketplacePaymentDetail` |

## Module: `admin_payments_legacy` (21 ops)

- **App:** `payments` | **Status:** `PARTIALLY_IMPLEMENTED`
- **Auth:** Staff/Admin + dynamic RBAC
- **Permissions:** `payments.*` / refund / COD / webhook permissions
- **Feature flags:** `PAYMENTS_REFUNDS_ENABLED=False`, `PAYMENTS_ONLINE_ENABLED=False`
- **Notes:** Legacy payments, webhooks, COD reconciliation, and test-mode refunds. NOT seller payouts.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/payments/admin/` | `payments_admin_list` | method, order_id, ordering, page, page_size, reconciliation_required, search, status | `—` | `PaginatedAdminPaymentSummaryList` |
| `GET` | `/api/v1/payments/admin/refunds/` | `payments_admin_refunds` | order_id, ordering, page, page_size, payment_id, reconciliation_required, search, status | `—` | `PaginatedAdminRefundList` |
| `POST` | `/api/v1/payments/admin/refunds/` | `payments_refund_request` | — | `RefundInput` | `RefundSummary` |
| `GET` | `/api/v1/payments/admin/refunds/{id}/` | `payments_admin_refund` | — | `—` | `AdminRefund` |
| `POST` | `/api/v1/payments/admin/refunds/{id}/approve/` | `payments_refund_approve` | — | `—` | `RefundSummary` |
| `POST` | `/api/v1/payments/admin/refunds/{id}/cancel/` | `payments_refund_cancel` | — | `—` | `RefundSummary` |
| `POST` | `/api/v1/payments/admin/refunds/{id}/execute/` | `payments_refund_execute` | — | `—` | `RefundSummary` |
| `POST` | `/api/v1/payments/admin/refunds/{id}/reconcile/` | `payments_refund_reconcile` | — | `RefundReview` | `RefundSummary` |
| `POST` | `/api/v1/payments/admin/refunds/{id}/reject/` | `payments_refund_reject` | — | `—` | `RefundSummary` |
| `GET` | `/api/v1/payments/admin/webhooks/` | `payments_events` | event_type, ordering, page, page_size, search, status | `—` | `PaginatedEventSummaryList` |
| `GET` | `/api/v1/payments/admin/webhooks/{id}/` | `payments_event` | — | `—` | `EventDetail` |
| `POST` | `/api/v1/payments/admin/webhooks/{id}/retry/` | `payments_event_retry` | — | `—` | `RetryResult` |
| `GET` | `/api/v1/payments/admin/{id}/` | `payments_admin_detail` | — | `—` | `AdminPaymentDetail` |
| `GET` | `/api/v1/payments/admin/{id}/cod/` | `payments_cod` | — | `—` | `CollectionDetail` |
| `POST` | `/api/v1/payments/admin/{id}/cod/dispute/` | `payments_cod_dispute` | — | `ReasonInput` | `CollectionSummary` |
| `POST` | `/api/v1/payments/admin/{id}/cod/reconcile/` | `payments_cod_reconcile` | — | `RemittanceInput` | `CollectionSummary` |
| `POST` | `/api/v1/payments/admin/{id}/cod/record/` | `payments_cod_record` | — | `RecordInput` | `CollectionSummary` |
| `POST` | `/api/v1/payments/admin/{id}/cod/reject/` | `payments_cod_reject` | — | `ReasonInput` | `CollectionSummary` |
| `POST` | `/api/v1/payments/admin/{id}/cod/verify/` | `payments_cod_verify` | — | `—` | `CollectionSummary` |
| `POST` | `/api/v1/payments/admin/{id}/reconcile/` | `payments_reconcile` | — | `ReconcileInput` | `ReviewResult` |
| `POST` | `/api/v1/payments/admin/{id}/recover/` | `payments_recover` | — | `RecoverInput` | `ReviewResult` |

## Quick Axios Example

```ts
import axios from "axios";

const adminApi = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const fetchList = (params?: Record<string, unknown>) =>
  adminApi.get("/api/v1/admin/payments/marketplace/", { params }).then((r) => r.data);
```
