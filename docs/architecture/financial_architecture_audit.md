# FIN-1A — Seller Commission, Financial Ledger & Settlement Audit

**Date:** 2026-12-30  
**Workspace:** `D:\ecommerce-platform\backend`  
**Scope:** Modules 7 & 8 of the Multi-Vendor E-Commerce Marketplace requirements (read-only audit)  
**Code / Migration / Config Changes:** **None** (strictly read-only; no hardcoded commission or statutory rates; no actual payouts or external transactions; no Git commits/pushes)

**Related Documents:**
- [SPA-4A Seller Finance Architecture](../../docs/architecture/seller_finance_architecture.md)
- [SPA-4A Finance Policy Questions](../../docs/architecture/finance_policy_questions.md)
- [INV-1B GST Invoice Policy Decision Matrix](gst_invoice_policy_matrix.md)
- [INV-1B Implementation Readiness Report](gst_invoice_readiness.md)
- [FIN-1A Financial Implementation Roadmap](financial_implementation_roadmap.md)

---

## 1. Executive Summary

> **Key Audit Finding:** A substantial, hardened **evidence foundation** already exists in `backend/seller_finance/` (**13 immutable models**, **4 migrations**, **11 PostgreSQL integrity triggers**, **20 OpenAPI-registered read-only endpoints**, and **18 `finance.*` RBAC permissions**). **Do NOT rebuild or duplicate it.** However, **all money-moving, commission-calculation, settlement-release, payout-approval, and statutory-deduction workflows remain intentionally unimplemented or fail-closed** pending management and tax/legal policy sign-off.

*(Documentation drift noted: `api_index.md` still describes SPA-4B–4E as "zero APIs exist yet," predating the `seller_finance` read-only APIs now present in `schema.yml`.)*

### High-Level Status Matrix

| Capability | Status | Existing Location / Evidence |
| --- | --- | --- |
| Immutable double-entry ledger schema & PostgreSQL balance trigger | **Implemented (gated)** | `seller_finance/models.py`, `migrations/0002_financial_guards.py` (`fin_posting_balanced`); posting disabled by `SELLER_FINANCE_INTERNAL_POSTING_ENABLED=False` |
| Commission rule header, versioned draft terms & order-line snapshot | **Partially Implemented** | `CommissionRule`, `CommissionRuleVersion`, `CommissionSnapshot` — **no `category` FK, no publishing/activation, no calculator, no auto-binding** |
| Vendor onboarding flat commission field | **Partially Implemented (disconnected)** | `vendors.Vendor.commission_rate` (resolved from `VENDOR_DEFAULT_COMMISSION_RATE`, not linked to `seller_finance`) |
| Category-wise & overlapping-rule commission calculation | **Missing** | No category FK, no rule precedence/stacking engine |
| Gateway fees, shipping/RTO deductions, refund reversals | **Missing** | No fee/deduction calculation or automated ledger posting |
| TCS / TDS statutory deductions | **Missing (policy-blocked)** | Zero calculation/fields (`orders/models.py:274` explicitly defers TCS/TDS) |
| Balance buckets (`PENDING`/`AVAILABLE`/`ON_HOLD`/`SETTLED`) | **Partially Implemented** | `LedgerBalanceClassification` + `project_balances()` (always `payable_available=False`) |
| Settlement batch drafts & entry de-duplication | **Partially Implemented** | `SellerSettlement` (`DRAFT`/`IN_REVIEW`/`CANCELLED` only), `SettlementItem` (`fin2_allocation_guard`), `SettlementStatusHistory` |
| Delivery & return-window settlement eligibility | **Missing (policy-blocked)** | `orders/return_eligibility.py` relies on static `settings.RETURN_ITEM_POLICIES`; not wired into `seller_finance` |
| Payout drafts, single attempt key & UTR observation | **Partially Implemented** | `PayoutRequest` (`status="DRAFT"` hardcoded in serializer), `PayoutAttempt`, `PayoutReconciliation` (observation only — **no transfer proof or ledger posting**) |
| Payout bank ownership guard | **Partially Implemented** | `fin2_payout_bank_guard()` verifies `bank_account -> kyc -> vendor` ownership — **does NOT check `bank_account.state == 'VERIFIED'` or non-expired KYC** |
| Super Admin payout approval / maker-checker / bank execution | **Missing** | No `APPROVED`/`PROCESSING`/`PAID`/`FAILED` lifecycle, no dual control, no payout rail adapter |
| Seller earnings, statements & CSV/PDF exports | **Partially Implemented** | 20 read-only APIs incl. JSON/CSV/PDF ledger statements (`statement_exports.py`, `payable_available=False`); **no payable earnings statement or payout advice PDF** |
| GST commission invoices, refund postings & payout alerts | **Missing / Intentionally Blocked** | `PAYOUT_RELEASED` blocked in `notifications/events.py:122` & `providers.py`; zero links to `orders.Invoice` or `payments.RefundReconciliation` |

---

## 2. Detailed Audit of Existing `seller_finance` Architecture

### 2.1 Models & Migrations (`0001`–`0004`)
All 13 models inherit `ImmutableFinanceRecord` (`save()` rejects updates; `delete()` raises `ValidationError`), backed by PostgreSQL triggers calling `public.fin_immutable()` on `UPDATE`/`DELETE`/`TRUNCATE`:

| Migration | Models & Guards Added |
| --- | --- |
| `0001_initial` | `CommissionRule`, `CommissionRuleVersion`, `CommissionSnapshot`, `LedgerAccount`, `FinancialTransaction`, `LedgerEntry` |
| `0002_financial_guards` | `fin_immutable`, `fin_snapshot_guard` (verifies `OrderItem`/`VendorSubOrder`/`Order`/`MARKETPLACE`/currency/`placed_at`), `fin_header_guard` (only `sealed: false→true` update permitted), `fin_line_guard` (blocks inserts into sealed txn; enforces scope), `fin_posting_balanced` (**deferred constraint trigger** enforcing `sealed=true`, `>=2` distinct accounts, `>=1` seller leg, `SUM(DEBIT - CREDIT) == 0`) |
| `0003_balance_settlement_payout` | `LedgerBalanceClassification`, `SellerSettlement`, `SettlementItem`, `SettlementStatusHistory`, `PayoutRequest`, `PayoutAttempt`, `PayoutReconciliation` |
| `0004_settlement_payout_guards` | `fin2_classification_guard` (credit-normal seller accounts only), `fin2_settlement_guard` (`DRAFT→IN_REVIEW/CANCELLED`, `IN_REVIEW→CANCELLED` only), `fin2_settlement_history` (auto-append with `clock_timestamp()`), `fin2_history_guard` (`pg_trigger_depth() >= 2`), `fin2_allocation_guard` (**`read committed` + `pg_advisory_xact_lock(hashtextextended(...))` prevents double-claiming any `LedgerEntry` across non-cancelled settlements**), `fin2_payout_bank_guard` (checks `VendorBankAccount -> VendorKYC -> Vendor` ownership) |

### 2.2 Registered REST APIs (20 Read-Only Operations — `schema.yml`)
All routes sit under `/api/v1/vendor/finance/` (`10` ops, active `OWNER` only) and `/api/v1/admin/finance/` (`10` ops, unaffiliated RBAC only — superusers denied):
- **Journal:** `transactions/`, `transactions/<transaction_id>/` (`finance.journal.read` / `finance.ledger.view`)
- **Balances:** `balances/` (`finance.balance.read` / `finance.balance.view`)
- **Settlements:** `settlements/`, `settlements/<record_id>/` (`finance.settlement.read` / `finance.settlement.view`)
- **Payouts:** `payouts/`, `payouts/<record_id>/` (`finance.payout.read` / `finance.payout.view` — omits private bank identifiers & raw UTR)
- **Statements:** `statements/`, `statements/csv/`, `statements/pdf/` (`finance.statement.read` + `download` / `finance.statement.view` + `export`; UTC date range ≤366 days, max 2,000 entries, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`)
- **Zero write endpoints** exist on `seller_finance` (all mutations are internal commands in `services.py` and `workflows.py`).

### 2.3 Security & RBAC Permissions (18 `finance.*` Codes)
Defined in `authorization/management/commands/seed_rbac.py` and excluded from automatic role grants:
`journal.read`, `ledger.view`, `balance.read`, `balance.view`, `balance.classify`, `settlement.read`, `settlement.view`, `settlement.prepare`, `settlement.review`, `payout.read`, `payout.view`, `payout.prepare`, `payout.evidence.record`, `statement.read`, `statement.view`, `statement.download`, `statement.export`, `rule.manage`.

---

## 3. Domain-by-Domain Gap Analysis

### 3.1 Category-Wise & Vendor-Wise Commission Calculation
- **Current state:** `CommissionRule` has `code`, optional `vendor`, and `currency` — **no `category`, `product`, `variant`, or `offer` FK** and no priority/precedence column. `CommissionRuleVersion` stores draft percentage (0–100, 6 decimal places) and/or `fixed_minor`, `basis_code`, `fixed_unit_code`, and `agreement_reference`, with no `APPROVED`/`PUBLISHED` status or maker-checker.
- **Disconnection:** `vendors.Vendor.commission_rate` is a separate mandatory onboarding percentage (no category support, no link to `CommissionSnapshot` or `CommissionRuleVersion`).
- **Missing:** Rule resolution engine (precedence, stacking, tie-break, fallback/fail-closed behavior), placement-time auto-capture of `CommissionSnapshot` (currently manual admin command `record_commission_snapshot()`), and approved calculation basis (`C01`–`C06`).

### 3.2 Gateway Fees, Shipping Deductions, Refunds & TCS/TDS
- **Payment gateway fees:** No model or posting rule for Razorpay fees, fee GST, or pass-through/absorption (`C09`).
- **Shipping & RTO deductions:** `Order` / `VendorSubOrder` snapshot customer shipping charges and discounts; **no freight actuals, shipping shortfall, packaging, insurance, or reverse-logistics deduction ledger** (`C08`).
- **Refund reversals:** `payments.Refund` and `RefundReconciliation` exist independently; **no automatic reversal entries** in `seller_finance` (`F03`–`F07`) and no commission-reversal formula.
- **TCS / TDS:** **Not implemented anywhere.** Explicitly deferred in `orders/models.py:274`; no hardcoded statutory rates exist (`T02`).

### 3.3 Delivery & Return-Window Dependencies for Settlement Eligibility
- **Existing inputs:**
  - `shipping.Shipment` records `status=DELIVERED`, `delivered_at`, and `ShipmentEvent.carrier_verified` (`event_source="CARRIER_API"`).
  - `orders/return_eligibility.py` evaluates `ShipmentItem` delivered qty minus active/approved `ReturnItem` qty against static `settings.RETURN_ITEM_POLICIES[order_item_id]`.
- **Missing:** No settlement eligibility evaluator combining (a) verified capture / COD remittance, (b) `carrier_verified` delivery evidence, (c) expired return window with zero open returns/inspections/refunds/disputes, and (d) vendor suspension / KYC expiry / litigation holds (`S01`–`S03`).

### 3.4 Super Admin Payout Approval, Bank Verification & UTR Recording
- **Current state:**
  - `PayoutRequest` stores a draft record linked to `vendors.VendorBankAccount` + `intent_id` + `idempotency_key` (`PayoutRow.get_status()` hardcodes `"DRAFT"`).
  - `PayoutAttempt` reserves one `submission_key` UUID (never dispatched).
  - `PayoutReconciliation` records an immutable `utr` regex observation (`^[A-Z0-9][A-Z0-9-]{0,63}$`) with **zero state transition, zero ledger posting, and zero balance deduction**.
- **Confirmed Security Gap (`FIN-GAP-01` — Medium/Before Payout Execution):** `fin2_payout_bank_guard()` in `migrations/0004_settlement_payout_guards.py` validates that `bank_account` belongs to `vendor`, **but does NOT verify `VendorBankAccount.state = 'VERIFIED'`, non-expired approved KYC, or non-suspended vendor** at `PayoutRequest` creation time.
- **Missing:** Payout lifecycle (`DRAFT → PENDING_APPROVAL → APPROVED → SUBMITTED → SETTLED/FAILED/REVERSED`), dual-control/maker-checker thresholds, cooling period on bank account changes (`P05`), balance reservation locking to prevent over-withdrawal across concurrent `PayoutRequest`s, provider adapter (RazorpayX / bank NEFT / manual batch), and bank-return reversal handling (`P06`–`P08`).

### 3.5 Seller Earnings, Statements & CSV/PDF Exports
- **Implemented:**
  - `project_balances()` aggregates sealed `LedgerEntry` rows by `(entity_code, currency, account)` and mapped `BalanceBucket`, explicitly returning `payable_available=False`.
  - `statement()` returns sealed entries + per-entity debit/credit totals for ≤366 UTC days and ≤2,000 entries.
  - `statement_csv()` and `statement_pdf()` (ReportLab A4 landscape) export the exact same projection with clear non-payable warning label.
- **Missing:**
  - True **payable earnings** summary (gross sales, commission, gateway fee, shipping/RTO deductions, refunds, TCS/TDS, holdbacks, net payable) once posting policies are approved.
  - **CSV formula-injection neutralization** audit/hardening for future user-supplied text fields (safe today because only normalized codes/UUIDs/decimals are exported).
  - **Payout advice / settlement statement PDF** with UTR, bank last-4, GST/fee references, period-end rollover, and **private stored immutable artifact** with checksum & download audit logging.
  - Pagination/streaming or async export for sellers exceeding 2,000 entries per period.

### 3.6 Cross-Module Integrations (GST Invoices, Refunds, Notifications)
| Module | Current State | Required Integration (After Policy Approval) |
| --- | --- | --- |
| **GST Invoices (`orders.invoice_*`)** | Completely decoupled; draft seller invoices only (`INV-1B` open) | Reference platform commission/fee GST tax invoice IDs alongside seller ledger deductions; reconcile seller invoice totals against gross entitlement (`T01`, `T05`) |
| **Refunds (`payments.RefundReconciliation`)** | Decoupled; verified `PROVIDER_READ`/`PROCESSED` evidence exists | Idempotent listener/collector converting verified refunds into balanced reversal `FinancialTransaction`s + hold release/clawback rules (`F03`–`F07`) |
| **Notifications (`notifications.AlertKind.PAYOUT_RELEASED`)** | Enum exists; **intentionally blocked** in `events.py:122` and omitted from `providers.SUBJECTS` | Wire `PAYOUT_RELEASED` strictly to a confirmed terminal payout-settlement event (with verified bank/provider proof, **never** from `PayoutRequest` or unverified `PayoutReconciliation`) |
| **Vendor Preferences (`vendors.notification_preference_services`)** | `REFUND_UPDATE`, `SETTLEMENT_UPDATE`, `PAYOUT_UPDATE` marked `status="planned"`, `financial_module_not_implemented` | Flip availability and connect `evaluate_notification_preference()` once respective verified events exist |

---

## 4. Unresolved Business Policies & Statutory Approvals

All items remain **OPEN** — see [SPA-4A Finance Policy Questions](../../docs/architecture/finance_policy_questions.md) and [INV-1B Decision Matrix](gst_invoice_policy_matrix.md):

1. **Commercial Terms (`C01`–`C11`):** Commission type & basis (tax-incl. vs tax-excl., shipping/COD inclusion), category/vendor/offer precedence & stacking, coupon funding impact on commission, freight/RTO bearer, gateway fee pass-through, rounding/residual rules, seller agreement consent & cutover.
2. **Liability & Refunds (`F01`–`F11`):** Gross entitlement trigger, refund bearer matrix, commission reversibility on partial returns, late/extra capture recovery isolation, post-payout shortage offsets/caps, chargeback/dispute bearer, marketplace COD eligibility, chart of accounts & clearing entity.
3. **Settlement & Reporting (`S01`–`S08`):** Release delay & trigger event, return-window interaction, suspension/KYC-expiry/litigation holds, settlement cadence/timezone/cutoffs, partial settlement deductions, dual-control limits, statement format/retention, dispute SLA.
4. **Statutory / Tax (`T01`–`T05`, `INV-P01`–`P12`):** Supplier/issuer mapping, **TCS/TDS applicability, authority, base, rates, thresholds, exemptions & rounding**, credit/debit notes, FY numbering, IRP/e-invoicing, historical evidence retention.
5. **Beneficiaries & Payouts (`P01`–`P09`):** Manual vs scheduled payouts, min/max/daily limits & reserves, approver thresholds & maker-checker, bank verification/cooling period on change, payout provider rails, terminal success/failure proof, bank returns/reversals, access & retention.

---

## 5. Compliance Statement

- Read-only audit: **zero** application source files modified, **zero** migrations created, **zero** hardcoded commission/statutory rates, **zero** actual payouts/external calls, **zero** Git commits/pushes.
- Existing `payments`, `orders`, `orders.invoice_*`, `notifications`, and `seller_finance` remain completely untouched.
