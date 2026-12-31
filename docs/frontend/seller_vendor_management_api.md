# Seller Vendor Management, Onboarding & KYC API

> **Scope:** 28 seller-facing endpoints under `/api/v1/vendors/` (excluding nested `/api/v1/vendors/warehouses/`, documented separately in [`seller_warehouses_api.md`](seller_warehouses_api.md)).  
> **App:** `vendors` | **Error Envelope:** `{"code": "UPPER_SNAKE", "detail": "..."}` (note: differs from marketplace `error_code`).  
> **Security / Gating:** Sensitive KYC, document, and bank-account writes require `VENDOR_SENSITIVE_WRITES_ENABLED=True` (default `False` → `503`), plus `VENDOR_CRYPTO_ENABLED=True`, external KMS, `PRIVATE_STORAGE_BACKEND`, and `AV_SCANNER_ENABLED=True` in production. Vendor registration requires `VENDOR_DEFAULT_COMMISSION_RATE` (fails closed if unset).

## 1. Authentication & Authorization

- Header: `Authorization: Bearer <access_token>` (`AccountJWTAuthentication`).
- `POST /api/v1/vendors/register/`: any eligible authenticated account without an existing active vendor affiliation (`IsEligibleAuthenticatedUser`).
- `GET /api/v1/vendors/me/`, `GET /api/v1/vendors/onboarding-progress/`, `GET /api/v1/vendors/eligibility/`, `GET /api/v1/vendors/agreements/current/`, `GET /api/v1/vendors/agreements/status/`: active member (`OWNER` or `STAFF`, `IsActiveVendorMember`) where permitted.
- All profile updates, agreement acceptance, member management, KYC, document, and bank-account endpoints: active **`OWNER`** only (`STAFF` → `403`).
- Throttles: `vendors_register` (`5/minute`), `vendors_read` (`60/minute`), `vendors_write` (`20/minute`).

## 2. Endpoints (28 Unique Operations)

### Registration, Profile, Onboarding & Agreements (10 ops)
| Method | Path | Operation ID | Notes |
| --- | --- | --- | --- |
| `POST` | `/api/v1/vendors/register/` | `v1_vendors_register_create` | Body: `store_name`, `slug`, `idempotency_key` (`201` created, `200` idempotent replay). Fails closed without `VENDOR_DEFAULT_COMMISSION_RATE`. |
| `GET` | `/api/v1/vendors/me/` | `v1_vendors_me_retrieve` | Onboarding/identity profile (distinct from public storefront `GET /api/v1/vendor/store-profile/`). |
| `PATCH` | `/api/v1/vendors/me/` | `v1_vendors_me_partial_update` | Body: `store_name`, `slug` (OWNER-only). |
| `GET` | `/api/v1/vendors/onboarding-progress/` | `v1_vendors_onboarding_progress_retrieve` | Checklist of onboarding steps. |
| `GET` | `/api/v1/vendors/eligibility/` | `v1_vendors_eligibility_retrieve` | Server-derived activation eligibility (`can_sell`). |
| `GET` | `/api/v1/vendors/agreements/current/` | `v1_vendors_agreements_current_retrieve` | Currently effective seller agreement. |
| `GET` | `/api/v1/vendors/agreements/status/` | `v1_vendors_agreements_status_retrieve` | Acceptance status for the vendor. |
| `POST` | `/api/v1/vendors/agreements/accept/` | `v1_vendors_agreements_accept_create` | Body: `agreement_id`, `agreement_version` (`201`, OWNER-only). |
| `GET` | `/api/v1/vendors/members/` | `v1_vendors_members_list` | Paginated member list (OWNER-only). |
| `POST` | `/api/v1/vendors/members/` | `v1_vendors_members_create` | Body: `user_id` (`201`, adds `STAFF`, OWNER-only). |
| `POST` | `/api/v1/vendors/members/{membership_id}/revoke/` | `v1_vendors_members_revoke_create` | Body: `reason_code` (`200`, revokes `STAFF`; last owner protected). |

*(Subtotal above is 11 ops: registration + profile + onboarding + eligibility + 3 agreements + 3 members = 11 ops.)*

### KYC Revisions (7 ops)
| Method | Path | Operation ID | Body / Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendors/kyc/current/` | `v1_vendors_kyc_current_retrieve` | Latest masked KYC revision. |
| `GET` | `/api/v1/vendors/kyc/status/` | `v1_vendors_kyc_status_retrieve` | Latest KYC state. |
| `GET` | `/api/v1/vendors/kyc/history/` | `v1_vendors_kyc_history_list` | Revision statuses, newest first. |
| `POST` | `/api/v1/vendors/kyc/draft/` | `v1_vendors_kyc_draft_create` | `legal_name`, `trade_name`, `constitution`, `pan`, `tax_path`, `tax_identifier` (`201`). |
| `PATCH` | `/api/v1/vendors/kyc/draft/` | `v1_vendors_kyc_draft_partial_update` | Edit `DRAFT` revision only. |
| `POST` | `/api/v1/vendors/kyc/submit/` | `v1_vendors_kyc_submit_create` | `{}` — submit complete `DRAFT`. |
| `POST` | `/api/v1/vendors/kyc/withdraw/` | `v1_vendors_kyc_withdraw_create` | `{}` — withdraw `DRAFT` or `SUBMITTED`. |
| `POST` | `/api/v1/vendors/kyc/resubmit/` | `v1_vendors_kyc_resubmit_create` | Same fields as `draft/` (`201` — starts new `DRAFT` after `WITHDRAWN`, `REJECTED`, or `CHANGES_REQUESTED`). |

*(KYC revisions subtotal = 8 ops.)*

### KYC Evidence Documents (4 ops)
| Method | Path | Operation ID | Body / Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendors/kyc/documents/` | `v1_vendors_kyc_documents_list` | List latest revision document metadata. |
| `POST` | `/api/v1/vendors/kyc/documents/` | `v1_vendors_kyc_documents_create` | `multipart/form-data`: `file`, `kind` (`201`, `DRAFT` only). **Blocked without private storage + AV scanner.** |
| `GET` | `/api/v1/vendors/kyc/documents/{document_id}/` | `v1_vendors_kyc_documents_retrieve` | Read document metadata (no raw bytes/URL). |
| `POST` | `/api/v1/vendors/kyc/documents/{document_id}/replace/` | `v1_vendors_kyc_documents_replace_create` | `multipart/form-data`: `file` (`201`, replaces `REJECTED` evidence on a `DRAFT`). |

### Bank Account Verification (5 ops)
| Method | Path | Operation ID | Body / Notes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendors/kyc/bank-account/` | `v1_vendors_kyc_bank_account_retrieve` | Masked beneficiary (independently audited). |
| `POST` | `/api/v1/vendors/kyc/bank-account/` | `v1_vendors_kyc_bank_account_create` | `holder_name`, `ifsc`, `account_number`, `account_number_confirmation` (`201`). |
| `PATCH` | `/api/v1/vendors/kyc/bank-account/` | `v1_vendors_kyc_bank_account_partial_update` | Edit pending draft beneficiary. |
| `GET` | `/api/v1/vendors/kyc/bank-account/status/` | `v1_vendors_kyc_bank_account_status_retrieve` | Local verification decision. |
| `POST` | `/api/v1/vendors/kyc/bank-account/submit-verification/` | `v1_vendors_kyc_bank_account_submit_verification_create` | `{}` — **provider unavailable (returns `503`)**. |

*(11 + 8 + 4 + 5 = **28** unique operations.)*

## 3. Synthetic Request Examples

```json
// POST /api/v1/vendors/register/
{
  "store_name": "Example Artisan Studio",
  "slug": "example-artisan-studio",
  "idempotency_key": "vendor-reg-001"
}
```

```json
// POST /api/v1/vendors/kyc/draft/ (synthetic placeholder values only)
{
  "legal_name": "Example Artisan Private Limited",
  "trade_name": "Example Artisan",
  "constitution": "PRIVATE_LIMITED",
  "pan": "AAAAA0000A",
  "tax_path": "GSTIN",
  "tax_identifier": "29AAAAA0000A1Z5"
}
```

## 4. Error Responses & Limitations

- `400`: validation failure or disallowed field (`{"code": "...", "detail": "..."}`).
- `401`: missing/invalid JWT.
- `403`: missing `OWNER` role or suspended/ineligible vendor.
- `404`: resource not found or cross-vendor masked.
- `409`: duplicate slug/PAN/bank conflict or invalid KYC state transition.
- `429`: `vendors_read`/`vendors_write`/`vendors_register` throttle exceeded.
- `503`: `VENDOR_SENSITIVE_WRITES_ENABLED=False`, `VENDOR_DEFAULT_COMMISSION_RATE` unset, private storage/AV unavailable, or bank verification provider unavailable.
- **Note:** Never send real PAN/GSTIN/bank numbers in tests or logs. Responses return masked values only.

## 5. Ready-to-Use Axios Examples

```ts
import axios from "axios";

const vendors = axios.create({
  baseURL: `${process.env.NEXT_PUBLIC_API_URL}/api/v1/vendors`,
  headers: { Authorization: `Bearer ${accessToken}` },
});

export const registerVendor = (payload: {
  store_name: string;
  slug: string;
  idempotency_key: string;
}) => vendors.post("/register/", payload).then((r) => r.data);

export const getOnboardingProgress = () =>
  vendors.get("/onboarding-progress/").then((r) => r.data);

export const getVendorEligibility = () =>
  vendors.get("/eligibility/").then((r) => r.data);

export const getCurrentKyc = () =>
  vendors.get("/kyc/current/").then((r) => r.data);

export const createKycDraft = (payload: {
  legal_name: string;
  trade_name: string;
  constitution: string;
  pan: string;
  tax_path: string;
  tax_identifier: string;
}) => vendors.post("/kyc/draft/", payload).then((r) => r.data);

export const listMembers = () => vendors.get("/members/").then((r) => r.data);
export const revokeMember = (membershipId: string, reason_code: string) =>
  vendors.post(`/members/${membershipId}/revoke/`, { reason_code }).then((r) => r.data);
```
