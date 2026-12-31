# Admin Vendors & KYC API

> **Total operations:** 27 | **Postman collection:** [`admin_vendors_kyc.postman_collection.json`](admin_vendors_kyc.postman_collection.json)

Vendor directory, KYC approval/rejection/changes-requested, document verify/reject, bank status, warehouse approval, and vendor suspend/activate/reactivate.

## Authentication & Error Conventions

- Header: `Authorization: Bearer <access_token>` (`AccountJWTAuthentication`).
- Marketplace admin routes return `{"error_code": "lower_snake", "detail": "..."}`; `vendors/` admin routes return `{"code": "UPPER_SNAKE", "detail": "..."}`.
- Marketplace admin routes explicitly **deny** `is_superuser=True` bypass and conflicted active `VendorMembership` (`403`).

## Module: `admin_vendors` (27 ops)

- **App:** `vendors` | **Status:** `IMPLEMENTED_FEATURE_GATED`
- **Auth:** Unaffiliated granular RBAC (`VendorAdminPermission`, no superuser bypass)
- **Permissions:** `vendors.view`, `vendors.review_kyc`, `vendors.reveal_kyc`, `vendors.verify_bank`, `vendors.reveal_bank`, `warehouses.approve`, `vendors.activate`, `vendors.suspend`
- **Feature flags:** `VENDOR_SENSITIVE_WRITES_ENABLED` / external storage+AV for document actions
- **Notes:** Bank rejection unavailable without trusted evidence; sensitive reveals audited.

| Method | Path | Operation ID | Query Params | Req Schema | Res Schema |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/admin/vendors/` | `admin_vendors_directory` | kyc_status, ordering, page, page_size, registered_from, registered_to, search, status | `—` | `AdminPageAdminVendor` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/` | `admin_vendors_profile` | — | `—` | `VendorProfile` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/activate/` | `admin_vendors_activate` | — | `object` | `VendorProfile` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/bank-account/` | `admin_vendors_bank` | — | `—` | `MaskedBankAccount` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/bank-account/reject/` | `admin_vendors_reject_bank` | — | `DecisionReason` | `—` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/bank-account/status/` | `admin_vendors_bank_status` | — | `—` | `BankStatus` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/documents/` | `admin_vendors_documents` | page, page_size | `—` | `AdminPageAdminDocument` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/` | `admin_vendors_document` | — | `—` | `AdminDocument` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/reject/` | `admin_vendors_reject_document` | — | `DocumentRejection` | `AdminDocument` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/documents/{document_id}/verify/` | `admin_vendors_verify_document` | — | `object` | `AdminDocument` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/eligibility/` | `admin_vendors_eligibility` | — | `—` | `VendorEligibility` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/history/` | `admin_vendors_history` | page, page_size | `—` | `AdminPageHistory` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/kyc/` | `admin_vendors_current_kyc` | — | `—` | `KYCCurrent` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/kyc/history/` | `admin_vendors_kyc_history` | page, page_size | `—` | `AdminPageReviewStatus` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/approve/` | `admin_vendors_approve_kyc` | — | `KYCApproval` | `ReviewStatus` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/reject/` | `admin_vendors_reject_kyc` | — | `DecisionReason` | `ReviewStatus` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/request-changes/` | `admin_vendors_request_changes` | — | `DecisionReason` | `ReviewStatus` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/kyc/{kyc_id}/start-review/` | `admin_vendors_start_review` | — | `object` | `ReviewStatus` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/members/` | `admin_vendors_members` | page, page_size | `—` | `AdminPageVendorMembership` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/onboarding-progress/` | `admin_vendors_progress` | — | `—` | `VendorOnboardingProgress` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/reactivate/` | `admin_vendors_reactivate` | — | `DecisionReason` | `VendorProfile` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/suspend/` | `admin_vendors_suspend` | — | `DecisionReason` | `VendorProfile` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/warehouses/` | `admin_vendors_warehouses` | page, page_size | `—` | `AdminPageWarehouseList` |
| `GET` | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/` | `admin_vendors_warehouse` | — | `—` | `WarehouseDetail` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/activate/` | `admin_vendors_activate_site` | — | `object` | `WarehouseList` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/deactivate/` | `admin_vendors_deactivate_site` | — | `object` | `WarehouseList` |
| `POST` | `/api/v1/admin/vendors/{vendor_id}/warehouses/{warehouse_id}/reject/` | `admin_vendors_reject_site` | — | `DecisionReason` | `WarehouseList` |

## Quick Axios Example

```ts
import axios from "axios";

const adminApi = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const fetchList = (params?: Record<string, unknown>) =>
  adminApi.get("/api/v1/admin/vendors/", { params }).then((r) => r.data);
```
