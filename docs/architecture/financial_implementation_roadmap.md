# FIN-1A — Seller Finance Implementation Roadmap

**Date:** 2026-12-30  
**Workspace:** `D:\ecommerce-platform\backend`  
**Prerequisite Audit:** [FIN-1A Financial Architecture Audit](financial_architecture_audit.md)  
**Policy Register:** [SPA-4A Finance Policy Questions](../../docs/architecture/finance_policy_questions.md) · [INV-1B Decision Matrix](gst_invoice_policy_matrix.md)

---

## 1. Core Architectural Principle

**Extend `backend/seller_finance/` — do NOT create a duplicate finance app.** Preserve its 13 immutable models, PostgreSQL deferred balance constraint (`fin_posting_balanced`), advisory-locked settlement claims (`fin2_allocation_guard`), existing 20 read-only REST APIs, and strict RBAC (`is_superuser=True` and vendor-affiliated admins denied).

Keep **all money-moving flags `False`** until their corresponding policy pack is signed off in writing with worked numerical examples.

---

## 2. Phased Roadmap

| Phase | Scope | Policy Gate | Key Deliverables & Reuse | Exit Criteria |
| --- | --- | --- | --- | --- |
| **FIN-1B** *(Next — Safe Ready Prep / Policy Pack)* | **Policy closure + doc drift fix + bank-guard review** (zero rate hardcoding, zero payouts) | **None** for doc/review/hardening; **blocks FIN-2+** until signed | (1) Resolve doc drift in `api_index.md` (reflect existing 20 read-only `seller_finance` APIs); (2) Produce worked sign-off workbook for `C01`–`C11`, `F01`–`F11`, `S01`–`S08`, `T02`, `P01`–`P09`; (3) Design fix for `FIN-GAP-01` (`fin2_payout_bank_guard` checking `VendorBankAccount.state='VERIFIED'` + approved non-expired KYC); (4) Design `CommissionRule` category/product/offer FK extension & precedence schema | Signed policy pack for `FIN-2` **or** explicit approval for safe offline `FIN-2A` hardening only |
| **FIN-2A** *(Safe Offline Hardening — No Statutory Assumptions)* | Harden existing `seller_finance` without activating posting or payouts | **No statutory rates required** | Tighten `fin2_payout_bank_guard` (verify `VERIFIED` bank + active KYC if approved); add PostgreSQL verification tests for `tests_postgres.py` & `tests_fin2_postgres.py`; add CSV formula-escaping defense helper for future text columns; add read-only OpenAPI/Postman parity check for all 20 `seller_finance` ops | All existing & new `seller_finance` PG 16 tests pass; `SELLER_FINANCE_INTERNAL_POSTING_ENABLED` stays `False` |
| **FIN-3** *(Commission Engine & Snapshots)* | Category/vendor/offer rule schema, approval/publish workflow, deterministic calculator, auto-snapshot at order placement | Requires **`C01`–`C11`** signed | Extend `CommissionRule` (optional `category`/`product`/`offer` scope, precedence, publish state, maker-checker); deterministic `Decimal` calculator with zero hardcoded rates; auto-record `CommissionSnapshot` on verified marketplace conversion; reconcile `vendors.Vendor.commission_rate` cutover | Exact match on signed multi-vendor, mixed-category, coupon-funded, inclusive/exclusive worked vectors on PG 16 |
| **FIN-4** *(Ledger Posting, Fees, Refunds & TCS/TDS)* | Approved chart of accounts, event-driven balanced journal postings | Requires **`F01`–`F11`**, **`T02`**, **`INV-P05a/b/c`** signed | Controlled internal posting handlers for: verified online capture (`payments`), verified COD remittance, commission accrual, gateway fees, shipping/RTO deductions, verified `RefundReconciliation` reversals, and policy-configured **TCS/TDS** (effective-dated config table, zero hardcoded rates); enable `SELLER_FINANCE_INTERNAL_POSTING_ENABLED` only in approved environment | Double-entry balance (`fin_posting_balanced`) verified across capture, partial return, late/extra capture, RTO, and multi-currency; zero double postings on replay |
| **FIN-5** *(Settlement Eligibility, Holds & Release)* | Delivery + return-window evaluator, holds, release lifecycle, payable earnings projection | Requires **`S01`–`S08`** signed | Evaluator reading `shipping.Shipment` (`carrier_verified=True`, `DELIVERED`), `orders.return_eligibility`, active return/dispute/refund holds, vendor status & KYC expiry; extend `SellerSettlement` lifecycle (`DRAFT → IN_REVIEW → APPROVED → RELEASED`) with dual-control & atomic bucket moves (`PENDING → AVAILABLE → ON_HOLD → SETTLED`); flip `payable_available=True` only for reconciled settled buckets | Concurrent settlement release, partial delivery, open return window, suspended vendor & KYC expiry tests pass on PG 16 |
| **FIN-6** *(Payout Approval, Bank Rails & UTR Settlement)* | Full payout workflow, balance reservation, provider adapter, terminal reconciliation | Requires **`P01`–`P09`** signed + provider sandbox credentials | Extend `PayoutRequest` lifecycle (`DRAFT → PENDING_APPROVAL → APPROVED → SUBMITTED → SETTLED/FAILED/REVERSED`) with atomic available-balance reservation (prevents concurrent over-withdrawal), maker-checker thresholds, bank-change cooling period, provider-neutral payout adapter (sandbox first), webhook/polling terminal verification, bank-return reversal postings, and **payout advice PDF** | Concurrent double-withdrawal blocked; timeout → `UNKNOWN` recovery verified; UTR alone never marks `SETTLED` without authoritative proof |
| **FIN-7** *(Cross-Module Integrations & Go-Live)* | Wire `PAYOUT_RELEASED` alerts, `VENDOR` preference categories, GST fee invoices, async exports | Requires **`FIN-4..6`**, **`INV-P01..P12`**, **`COM-1` provider creds** | Wire `notifications.events` `PAYOUT_RELEASED` strictly to terminal `SETTLED` payout evidence (+ add to `providers.SUBJECTS`); enable `REFUND_UPDATE`/`SETTLEMENT_UPDATE`/`PAYOUT_UPDATE` in `vendors.notification_preference_services`; link platform commission GST tax invoice IDs; add private stored archived statements (PDF checksum, audit log) + async >2,000-row exports | End-to-end PG 16 & sandbox verification, runbooks, finance reconciliation sign-off, rollback drills complete |

---

## 3. Recommended Next Implementation-Ready Phase

**Next Phase: `FIN-1B` (Safe Prep & Policy Sign-Off) — immediately followed by `FIN-2A` if offline hardening is desired before policy approval.**

Specifically, `FIN-1B` / `FIN-2A` require **zero unapproved commission percentages, zero statutory TCS/TDS rates, and zero live payouts**, and immediately deliver value by:
1. Fixing stale docs (`api_index.md` vs the 20 live read-only `seller_finance` APIs) and confirming Postman/OpenAPI parity.
2. Designing and verifying the `FIN-GAP-01` fix (`fin2_payout_bank_guard` enforcing `VERIFIED` bank + active KYC).
3. Verifying existing `seller_finance/tests_postgres.py` and `tests_fin2_postgres.py` on disposable PostgreSQL 16.16.
4. Presenting management and the tax advisor with one concise signed worked-example pack to unlock **FIN-3** (commission engine) and **FIN-4** (automated ledger postings).

---

## 4. Non-Negotiable Safeguards Across All Phases

1. **Zero hardcoded percentages or statutory rates** (commission, gateway fees, TCS, TDS, GST) — every rate must live in effective-dated, approved, auditable records.
2. **Payment & refund execution stays isolated** — `payments` records evidence; `seller_finance` consumes verified evidence idempotently without mutating gateway state.
3. **Never treat draft records or raw UTR strings as proof of money transfer.**
4. **Separate draft/read permissions from approve/release/payout execution permissions** with strict maker-checker and zero superuser/vendor-affiliated admin bypass.
5. **Real PostgreSQL 16 verification** required for every phase involving locks, triggers, uniqueness, concurrency, or rollbacks.
