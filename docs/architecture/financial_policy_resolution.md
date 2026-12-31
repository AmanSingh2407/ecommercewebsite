# FIN-1B — Seller Financial Policy Resolution & FIN-2A Scope

**Date:** 2026-12-30  
**Workspace:** `D:\ecommerce-platform\backend`  
**Mode:** Read-only policy & architecture resolution. Zero code changes, zero migrations, zero invented rates/periods, zero deployments, zero Git commits/pushes.  
**Builds On:** [FIN-1A Audit](financial_architecture_audit.md) · [FIN-1A Roadmap](financial_implementation_roadmap.md) · [INV-1B Readiness](gst_invoice_readiness.md) · [FE-1F Gift Card Architecture](gift_card_architecture.md)

---

## 1. Classification Matrix (Modules 7 & 8 — Existing vs. Ready vs. Blocked)

| Area | 1. Already Implemented (Reuse) | 2. Policy-Independent (Ready Now — `FIN-2A`) | 3. Requires Management / Statutory Approval | 4. External Integration Dependency |
| --- | --- | --- | --- | --- |
| **Security & Guards** | 13 immutable models, 11 PG triggers, `fin_posting_balanced`, `fin2_allocation_guard`, 18 non-auto-granted `finance.*` perms | **Fix `FIN-GAP-01`**: tighten `fin2_payout_bank_guard()` to require `VendorBankAccount.state='VERIFIED'`, non-expired approved KYC, and active vendor; CSV formula-injection defense helper in `statement_exports.py`; run & verify existing `seller_finance` PG 16 tests | Bank-change cooling period duration (`P05`); dual-control approver thresholds (`P03`) | — |
| **Commission Rules** | `CommissionRule`, `CommissionRuleVersion`, `CommissionSnapshot`, disconnected `Vendor.commission_rate` | Design-only review of optional `category`/`product`/`offer` FK + precedence columns (**do not migrate rates**) | Commission basis (tax-incl./excl., shipping/COD), category vs vendor precedence, coupon funding effect, cutover consent (`C01`–`C11`) | — |
| **Ledger Postings** | `LedgerAccount`, `FinancialTransaction`, `LedgerEntry` (`SELLER_FINANCE_INTERNAL_POSTING_ENABLED=False`) | Verify `fin_posting_balanced` concurrency & replay behavior on PG 16 | Chart of accounts, entity codes, gross entitlement trigger, gateway/shipping/RTO fee bearer, rounding (`F01`–`F11`, `C08`–`C09`) | Verified payment/remittance feeds |
| **Return-Window Eligibility** | `SellerSettlement` (`DRAFT`/`IN_REVIEW`/`CANCELLED`), `SettlementItem`, `orders/return_eligibility.py`, `shipping.Shipment.carrier_verified` | — | Release delay, return-window rule, partial settlement rules, suspension/KYC-expiry holds, cadence/timezone (`S01`–`S08`) | Carrier delivery verification API (`Shiprocket`/courier webhooks) |
| **Payout Approval & Reconciliation** | `PayoutRequest` (`DRAFT`), `PayoutAttempt`, `PayoutReconciliation` (UTR observation only) | Confirm `DRAFT`/UTR never marks `SETTLED` or triggers alerts; verify `FIN-GAP-01` negative SQL cases | Approval workflow, maker-checker thresholds, min/max/daily limits, failure/bank-return rules (`P01`–`P09`) | Payout rail adapter (RazorpayX / bank NEFT) + terminal proof webhook/polling |
| **Refund Deductions** | `payments.Refund`, `RefundReconciliation` (`PROVIDER_READ`/`PROCESSED`) | — | Refund bearer matrix, commission reversibility on partial returns, post-payout shortage offsets (`F03`–`F07`) | Payment gateway refund webhook/reconciliation |
| **Gift Card Financial Liability** | `gift_cards` Phases 1–4 (`GiftCard`, `GiftCardTransaction`, `OrderTenderAllocation`) | — | Platform `gift_card_liability` clearing entity, tender-agnostic seller settlement confirmation (`GC-P02`, `GC-P09`, `GC-P03` breakage) | RBI PPI partner/legal clearance (`GC-P02`) |
| **GST, TCS & TDS** | `orders.Invoice` draft foundation (`INV-1B` open) | — | **TCS/TDS applicability, authority, base, rates, thresholds, exemptions & rounding (`T01`–`T05`, `INV-P01`–`P12`, `GC-P01`)** | IRP / e-invoicing & GST filing exports (if applicable) |
| **Statements & Alerts** | 20 read-only `seller_finance` APIs, JSON/CSV/PDF (`payable_available=False`), `AlertKind.PAYOUT_RELEASED` (blocked) | Fix stale `api_index.md` note; verify OpenAPI/Postman parity for all 20 existing `seller_finance` ops | Statement retention & dispute SLA (`S07`–`S08`); payout advice fields | `COM-1` email/SMS/WhatsApp provider credentials; private object storage for archived PDFs |

---

## 2. Implementation Sequence (Post-`FIN-1B`)

1. **`FIN-2A` (Policy-Independent Hardening — Ready Immediately)** *(no rates, no payouts, posting remains `False`)*
2. **`FIN-3` (Commission Engine & Auto-Snapshots)** — blocked until **`C01`–`C11`** signed
3. **`FIN-4` (Automatic Ledger Postings, Fees, Refunds & TCS/TDS Config)** — blocked until **`F01`–`F11`**, **`T01`–`T05`**, **`INV-P05a/b/c`** signed
4. **`FIN-5` (Return-Window Settlement Eligibility & Release Lifecycle)** — blocked until **`S01`–`S08`** signed + carrier delivery proof
5. **`FIN-6` (Payout Approval, Maker-Checker, Bank Rails & Reconciliation)** — blocked until **`P01`–`P09`** signed + payout sandbox creds
6. **`FIN-7` (Gift Card Liability Clearing, GST Fee Invoices & `PAYOUT_RELEASED` Alerts)** — blocked until **`GC-P01`–`GC-P03`**, **`GC-P09`**, **`INV-P01`–`P12`**, **`COM-1`** creds

---

## 3. Unresolved Policy Questions Requiring Written Sign-Off

| Owner | Policy IDs | Decisions Needed (Do NOT Hardcode) |
| --- | --- | --- |
| **Management / Commercial** | `C01`–`C11` | Commission basis, category/vendor/offer precedence & stacking, coupon-funding effect, freight/RTO & gateway fee bearer, rounding, agreement cutover |
| **Finance / Risk** | `F01`–`F11`, `S01`–`S08`, `P01`–`P09` | Chart of accounts, gross entitlement trigger, refund bearer & commission reversal, clawback/offset caps, settlement delay/return-window/cadence, holds, payout limits, maker-checker thresholds, bank-change cooling period, bank-return handling |
| **CA / Tax / Statutory** | `T01`–`T05`, `INV-P01`–`P12`, `GC-P01` | Supplier mapping, **TCS/TDS applicability, base, rates, thresholds, exemptions & rounding**, credit/debit notes, FY numbering, GST SPV vs MPV voucher classification |
| **Legal / Regulatory** | `GC-P02`, `GC-P03`, `GC-P04` | RBI PPI model for multi-vendor gift cards, expiry/breakage (`Ind AS 115`), no-cash-out refund restoration |

---

## 4. Exact Scope for `FIN-2A` (Next Safe Implementation Phase)

**Strict boundary:** Zero commission/tax/TCS/TDS rates, zero automatic ledger postings, zero payout execution, `SELLER_FINANCE_INTERNAL_POSTING_ENABLED` remains **`False`**.

1. **Tighten `fin2_payout_bank_guard()` (`FIN-GAP-01`):** Add additive migration `seller_finance/migrations/0005_harden_payout_bank_guard.py` verifying at `PayoutRequest` insert that:
   - `vendors_vendorbankaccount.state = 'VERIFIED'`
   - Linked `vendors_vendorkyc` belongs to `NEW.vendor_id`, is `APPROVED`, and is not expired (`valid_until IS NULL OR valid_until > clock_timestamp()`)
   - Linked `vendors_vendor.status = 'ACTIVE'`
2. **CSV Formula-Injection Defense (`seller_finance/statement_exports.py`):** Add a pure helper neutralizing leading `=`, `+`, `-`, `@`, `\t`, `\r` in text cells (without altering numeric amount columns or existing output shape).
3. **PostgreSQL 16 Verification:** Run existing `seller_finance.tests_postgres` + `seller_finance.tests_fin2_postgres` plus new negative tests for `FIN-GAP-01` (unverified bank, expired/unapproved KYC, suspended vendor, cross-vendor bank) and CSV neutralization.
4. **Documentation Drift & Parity Check:** Update `api_index.md` to accurately reflect the existing **20 read-only `seller_finance` operations** (`payable_available=False`) and confirm OpenAPI parity (zero new endpoints, schema stays `488/619`).

> **Note:** Check existing `vendors_vendorbankaccount` / `vendors_vendorkyc` column names (`state`, `valid_until`, etc.) before writing migration `0005`.
