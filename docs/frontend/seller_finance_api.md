# Seller & Admin Finance API Integration Guide (Read-Only)

> **Status:** Read-only sealed ledger, balance, draft settlement, prepared payout, and statement export APIs (**`20` operations total**: `10` Seller + `10` Admin).  
> **Critical Notice:** `payable_available` is **always `false`**. Automated ledger postings, commission engine, settlement release, and payout execution remain **disabled** (`SELLER_FINANCE_INTERNAL_POSTING_ENABLED=False`).

- **Postman Collections:**
  - Seller (`10` ops): [`seller_finance.postman_collection.json`](seller_finance.postman_collection.json)
  - Admin (`10` ops): [`admin_finance.postman_collection.json`](admin_finance.postman_collection.json)
- **OpenAPI Source of Truth:** [`backend/schema.yml`](../../backend/schema.yml) (`20/20` exact parity)

---

## 1. Authentication, Scope & RBAC Rules

| Scope | Base Prefix | Auth & Isolation Rules |
| --- | --- | --- |
| **Seller** | `/api/v1/vendor/finance/` | Requires authenticated **non-superuser** account with active **`OWNER`** `VendorMembership`, **`ACTIVE`** vendor status, and explicit seller `finance.*` permission(s). **Never** pass `vendor_id` as a query parameter (strictly rejected with `HTTP 400`). Cross-vendor resource IDs return masked `HTTP 404`. |
| **Admin** | `/api/v1/admin/finance/` | Requires dedicated **unaffiliated** RBAC admin account (`is_superuser=True` and active vendor-affiliated users are **DENIED `HTTP 403`**) with explicit `finance.*` permission(s). |

All finance responses include `Cache-Control: private, no-store`. Export downloads also include `X-Content-Type-Options: nosniff`.

---

## 2. Complete Endpoint & RBAC Matrix (20 Operations)

### Seller Endpoints (`10` ops)
| Method | Endpoint | Operation ID | Required Permission(s) |
| --- | --- | --- | --- |
| `GET` | `/api/v1/vendor/finance/balances/` | `vendor_finance_balances` | `finance.balance.read` |
| `GET` | `/api/v1/vendor/finance/transactions/` | `vendor_finance_transactions` | `finance.journal.read` |
| `GET` | `/api/v1/vendor/finance/transactions/{transaction_id}/` | `vendor_finance_transaction` | `finance.journal.read` |
| `GET` | `/api/v1/vendor/finance/settlements/` | `vendor_finance_settlements` | `finance.settlement.read` |
| `GET` | `/api/v1/vendor/finance/settlements/{record_id}/` | `vendor_finance_settlement` | `finance.settlement.read` |
| `GET` | `/api/v1/vendor/finance/payouts/` | `vendor_finance_payouts` | `finance.payout.read` |
| `GET` | `/api/v1/vendor/finance/payouts/{record_id}/` | `vendor_finance_payout` | `finance.payout.read` |
| `GET` | `/api/v1/vendor/finance/statements/` | `vendor_finance_statement` | `finance.statement.read` |
| `GET` | `/api/v1/vendor/finance/statements/csv/` | `vendor_finance_statement_csv` | `finance.statement.read` + `finance.statement.download` |
| `GET` | `/api/v1/vendor/finance/statements/pdf/` | `vendor_finance_statement_pdf` | `finance.statement.read` + `finance.statement.download` |

### Admin Endpoints (`10` ops)
| Method | Endpoint | Operation ID | Required Permission(s) |
| --- | --- | --- | --- |
| `GET` | `/api/v1/admin/finance/balances/` | `admin_finance_balances` | `finance.balance.view` |
| `GET` | `/api/v1/admin/finance/transactions/` | `admin_finance_transactions` | `finance.ledger.view` |
| `GET` | `/api/v1/admin/finance/transactions/{transaction_id}/` | `admin_finance_transaction` | `finance.ledger.view` |
| `GET` | `/api/v1/admin/finance/settlements/` | `admin_finance_settlements` | `finance.settlement.view` |
| `GET` | `/api/v1/admin/finance/settlements/{record_id}/` | `admin_finance_settlement` | `finance.settlement.view` |
| `GET` | `/api/v1/admin/finance/payouts/` | `admin_finance_payouts` | `finance.payout.view` |
| `GET` | `/api/v1/admin/finance/payouts/{record_id}/` | `admin_finance_payout` | `finance.payout.view` |
| `GET` | `/api/v1/admin/finance/statements/` | `admin_finance_statement` | `finance.statement.view` |
| `GET` | `/api/v1/admin/finance/statements/csv/` | `admin_finance_statement_csv` | `finance.statement.view` + `finance.statement.export` |
| `GET` | `/api/v1/admin/finance/statements/pdf/` | `admin_finance_statement_pdf` | `finance.statement.view` + `finance.statement.export` |

---

## 3. Query Parameters & Validation

- **Balances:**
  - Seller: optional `currency` (ISO 4217 uppercase 3-letter code).
  - Admin: **required** `vendor_id` (UUID); optional `currency`.
- **Transactions / Settlements / Payouts (list):**
  - Optional `currency`, `date_from` (`YYYY-MM-DD`, UTC), `date_to` (`YYYY-MM-DD`, UTC), `page` (default `1`), `page_size` (default `20`, max `50`).
  - Admin additionally accepts optional `vendor_id`.
- **Statements (JSON / CSV / PDF):**
  - **Required:** `currency`, `date_from`, `date_to` (inclusive UTC range, maximum `366` days).
  - Admin additionally requires `vendor_id`.
- **Strict query validation:** Unknown parameters (including `vendor_id` on Seller routes) return `HTTP 400`.
- **Write methods:** All endpoints are `GET`-only; `POST`/`PUT`/`PATCH`/`DELETE` return `HTTP 405`.

---

## 4. Security, Multi-Currency & Export Notes

- **Multi-currency:** Monetary amounts are decimal strings (e.g. `"100.00"`) grouped per ISO 4217 currency. Never sum across currencies.
- **Payout privacy:** `PayoutRow` omits private bank account numbers, KYC documents, and UTR references. `status` is always `"DRAFT"` (even when `utr_evidence_recorded` is `true`).
- **CSV formula-injection protection (FIN-2A):** `sanitize_csv_text()` prefixes any untrusted text cell starting with `=`, `+`, `-`, `@`, `\t`, `\r`, `\n`, control chars `< 0x20`, or leading-whitespace-stripped formula prefixes with `'`, while preserving numeric `amount` values unmodified.
- **Error codes:** `400` invalid/unexpected query params, `401` missing/expired JWT, `403` missing RBAC permission / superuser / inactive vendor / affiliated admin, `404` missing or cross-vendor record, `405` non-`GET` method.

---

## 5. Pending Policy & Execution Blockers

- Automated ledger postings, commission rules (`C01`–`C11`), TCS/TDS (`T01`–`T05`), return-window settlement eligibility (`S01`–`S08`), and payout approval/rail execution (`P01`–`P09`) remain policy-blocked (`FIN-3`–`FIN-7`).
- `seller_finance.0005_harden_payout_bank_guard` enforces `ACTIVE` vendor, `APPROVED` non-expired KYC, and `VERIFIED` vendor-owned bank account at the PostgreSQL `BEFORE INSERT` layer on `seller_finance_payoutrequest`.
