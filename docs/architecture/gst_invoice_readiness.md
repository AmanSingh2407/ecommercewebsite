# INV-1B — GST Invoice Implementation Readiness Report

**Date:** 2026-12-30  
**Workspace:** `D:\ecommerce-platform\backend`  
**Status:** **POLICY ANALYSIS COMPLETE — AWAITING MANAGEMENT & TAX ADVISOR APPROVAL**  
**Source / Migration / Config Changes:** **None** (no application edits, no migrations, no legal issuance or numbering activation, no production config changes, no Git commits/pushes)

**Companion Documents:**
- [INV-1A Architecture Audit](gst_invoice_architecture.md)
- [INV-1A Policy Questions](gst_invoice_policy_questions.md)
- [INV-1B GST Invoice Policy Decision Matrix](gst_invoice_policy_matrix.md)
- [SPA-4A Finance Policy Questions](../../docs/architecture/finance_policy_questions.md)

---

## 1. Executive Readiness Summary

| Area | Current State | Readiness |
| --- | --- | --- |
| Existing Data Foundation | `Invoice`, `InvoiceItem`, `InvoiceNumberSequence` (`orders.0004_gst_invoices_coupon_fields`) | **RETAIN & EXTEND** (no duplicate module) |
| Database Immutability & Draft Gate | `inv_invoice_guard()`, `inv_item_guard()`, `inv_draft_only()` (`0004`, `0005`) | **ACTIVE & FAIL-CLOSED** (blocks legal `ISSUED`, header updates, and all sequence writes) |
| Admin Draft Preparation | `prepare_invoice()` (advisory-locked, idempotent, requires `INVOICE_DRAFT_CONTEXTS`) | **READY FOR OFFLINE HARDENING** (non-statutory `DRAFT-<uuid>` only) |
| Draft PDF Rendering | `render_draft()` (ReportLab A4, Roboto, watermarked `"DRAFT — NOT A TAX INVOICE"`) | **READY FOR OFFLINE TESTING** |
| Legal Numbering & Issuance | `next_invoice_number()`, `issue_invoice()` | **BLOCKED / FAIL-CLOSED** (`invoice_issuance_disabled`) |
| Payment Module Coupling | Zero calls to invoice services from `payments/`, `shipping/`, or `orders/marketplace_services.py` | **INDEPENDENT & PRESERVED** |
| Customer Issued-PDF Downloads | Customer queries exclude drafts; download endpoint serves drafts only | **BLOCKED** (awaits legal issuance + private storage approval) |
| Adjustments / Credit & Debit Notes | `CANCELLED` choice exists; header updates blocked; no credit/debit-note model | **BLOCKED** (awaits INV-P09 approval) |

**Bottom Line:** Offline hardening and verification of existing non-statutory draft preparation, PDF previews, PostgreSQL trigger tests, and documentation alignment can proceed **immediately** without statutory sign-off. Legal invoice numbering, legal issuance, IRP/e-invoice integration, coupon-enabled invoicing, customer legal PDF delivery, and credit/debit notes remain **strictly gated** pending signed approval of `INV-P01` through `INV-P12` and `SPA-4A T02`.

---

## 2. Proposed Seller-Wise Invoice Lifecycle (`ONLINE` vs `COD`)

Payment settlement, fulfillment, and tax-document generation remain **decoupled** systems. Each event below is proposed for approval under `INV-P06` and does not imply automatic wiring today.

```mermaid
flowchart LR
    A["Order & Suborder Snapshot (Immutable)"] --> B["1. Prepare Non-Statutory Draft (DRAFT-<uuid>)"]
    B --> C["2. Validate & Seal Tax/Party Context"]
    C --> D["3. Issue Legal Invoice (GATED: INV-P01..P08)"]
    D --> E["4. Render & Store Private Legal PDF (GATED: INV-P11)"]
    E --> F["5. Post-Issue Adjustments: Cancel / CN / DN (GATED: INV-P09)"]
```

| Lifecycle Stage | `ONLINE` Marketplace Suborder | `COD` Marketplace Suborder | Current Code Behavior |
| --- | --- | --- | --- |
| **Order Placed (`PENDING`)** | Payment uncaptured; reservation `ACTIVE`. **No legal issuance.** Draft optional only for internal preview. | Payment `UNPAID`; COD authorization policy currently fail-closed (`cod_policy_not_approved`). **No legal issuance.** | No invoice created automatically. |
| **Payment Captured / Authorized** | Verified Razorpay capture transitions parent & suborders to `CONFIRMED` / `PAID`. Input evidence for eligibility — *subject to INV-P06 on whether issuance occurs at capture, dispatch, or delivery.* | Not applicable at placement; COD collection occurs at delivery and remittance occurs later (distinct events). | `payments` does **not** invoke invoice services. |
| **Pre-Dispatch / Ready to Ship** | Proposed candidate point to prepare/refresh non-statutory draft or validate sealed context (tax advisor to confirm statutory timing). | Proposed candidate point once COD order policy & fulfillment approval are active (supply evidence vs collection timing requires INV-P06). | Draft prep is manual admin-only via `POST /api/v1/admin/invoices/prepare/`. |
| **Dispatched / Shipped** | Physical movement evidence; **must verify statutory issuance deadline** against CGST s.31 under INV-P06. | Same — dispatch often triggers goods tax invoice timing independently of cash collection (*confirm with tax advisor*). | `shipping` does **not** invoke invoice services. |
| **Delivered / COD Collected** | Final fulfillment evidence; late-issued invoices or missed deadlines must escalate to finance review. | Cash collected ≠ remitted; record COD evidence independently from invoice state. Failed delivery / RTO must follow INV-P09. | No auto-trigger; COD collection ledger separate. |
| **Post-Issue Exceptions** | Late/extra capture, duplicate payment, partial return, or refund handled via reconciliation + linked credit/debit note (*INV-P09*), **never** mutating issued invoice. | Failed delivery (RTO), cash discrepancy, or post-delivery return handled via cancellation/credit note (*INV-P09*) independent of remittance. | `inv_invoice_guard()` and `inv_draft_only()` block mutation of existing headers. |

> **Policy Guardrail:** A payment webhook, browser checkout callback, or gateway `order_id` alone **never** authorizes legal invoice issuance.

---

## 3. Authoritative Data Sources & Precedence

| Domain Field | Current Draft Source | Proposed Authoritative Source (Pending Approval) | Key Gaps Before Legal Issuance |
| --- | --- | --- | --- |
| **Seller / Issuer Registration** | `settings.INVOICE_DRAFT_CONTEXTS[suborder_id]` (`supplier_legal_name`, `supplier_gstin_masked`, `supplier_is_gst_registered`, `supplier_state`) | Effective-dated, independently verified seller tax-profile & authority-to-issue record (`vendors`), bound by registration ID + verification timestamp + evidence ref | Full GSTIN, registered legal address, state/UT code, registration status (active/suspended/composition/unregistered/exempt), and authority-to-issue record missing from DB workflow |
| **Customer / Recipient** | `OrderAddress` (`BILLING`, falling back to `SHIPPING` if absent); `buyer_gstin` always `""` | Approved billing & business identity snapshot captured at checkout; B2B requires validated legal name, address, state code, and GSTIN; ship-to stored separately | No B2B GSTIN collection/verification; no strict rule distinguishing billing fallback vs separate recipient; `buyer_gstin` omitted from read serializer |
| **Place of Supply** | Case-insensitive string compare of `supplier_state` vs `place_of_supply_state` + `is_union_territory` bool | Versioned jurisdiction decision table using normalized state/UT codes, supply type, bill-to/ship-to evidence, and explicit exceptions (SEZ/cross-border blocked until approved) | State-name string matching insufficient; warehouse location alone cannot establish place of supply |
| **HSN / SAC & UQC** | Catalog `TaxRate` HSN/SAC propagated through checkout → `OrderItem` → `InvoiceItem` (blank permitted) | Approved, effective-dated catalog tax classification owned by Catalog/Tax; persist classification version & UQC snapshot at order placement | Blank codes permitted; goods vs services flag, UQC, and classification provenance not enforced |
| **Tax Rates & Components** | `OrderItem.line_tax` override passed into `calculate_tax_breakdown()`; `cess=0.00`; unregistered labeled `EXEMPT` | Effective-dated tax rule snapshots frozen in `OrderItem` / evidence table (never recomputed from live catalog at invoice time); explicit registration vs exemption separation | `InvoiceItem` omits `is_tax_inclusive`, `tax_rate_code`, and rule-version ref; shipping/COD taxes remain aggregate totals without component split |
| **Discounts, Coupons & Charges** | Product discounts & net shipping/COD stored as distinct fields; nonzero coupon blocks `prepare_invoice()` (`coupon_tax_policy_unresolved`) | Checkout-time, policy-versioned allocation preserving funding source (`seller` vs `platform`) separately across lines | Coupon allocation policy unresolved; double-subtraction guard and shipping/COD supplier attribution pending INV-P05a/b |

---

## 4. Discount Allocation, Shipping Charge & Rounding Policies (Blueprint)

*All statutory choices below require written sign-off under `INV-P05a`, `INV-P05b`, and `INV-P05c`. Zero GST rates or thresholds are hardcoded.*

1. **Discount Separation & Coupon Block:**
   - Keep **product discounts**, **seller-funded coupons**, **platform-funded coupons**, and **shipping discounts** distinct on checkout, order, and invoice snapshots.
   - Maintain the current fail-closed guard (`coupon_tax_policy_unresolved`) in `prepare_invoice()` until `INV-P05a` approves funding and pre-/post-tax base treatment.
   - *Technical allocation option (if pro-rata approved):* Allocate once at checkout across frozen eligible line bases using largest fractional remainder with deterministic source-item tie-break, bounded by per-line capacity. Never re-allocate at invoice time.
2. **Shipping & COD Charge Treatment (`INV-P05b`):**
   - Explicitly attribute each charge (`shipping_charge`, `shipping_discount`, `shipping_tax`, `cod_fee`, `cod_tax`) to its legal supplier (seller vs platform vs third-party) and payer.
   - Preserve the existing checkout invariant where net shipping/COD base excludes already-extracted included tax — **never** subtract `shipping_discount` a second time.
   - Do **not** assume shipping inherits the merchandise GST rate without tax advisor confirmation (e.g., mixed-rate suborders / composite vs separate supply rules).
3. **Decimal Precision & Rounding (`INV-P05c`):**
   - Use Python `Decimal` exclusively via existing `catalog.pricing.quantize_money` (`CENT_QUANT`, zero floats).
   - Freeze `is_tax_inclusive`, base, tax, and rule version at checkout/order placement so historical invoices never drift when catalog rates change.
   - Tax advisor must sign off **line-first vs document-first** tax/component rounding, exact residual recipient (e.g., CGST/SGST remainder rule), cess precision, and zero-tolerance reconciliation (`header == sum(lines) + charges`, `sum(vendor docs + platform docs) == parent order`).

---

## 5. Financial-Year Invoice Numbering & Concurrency Requirements

### Existing Schema & Guard Constraints (Source-Verified)
- `InvoiceNumberSequence` (`backend/orders/models.py:636`): unique key `inv_seq_uniq_scope` on `(vendor, supplier_registration_ref, financial_year)`, with `prefix` and `last_number` (`inv_seq_identity_present`).
- `Invoice.invoice_number`: globally `unique=True`, currently `DRAFT-<uuid4().hex.upper()>`.
- **`inv_invoice_guard()` (`orders.0004`):** raises `23514` if **any** column other than `status`, `issue_date`, `is_legal_tax_invoice`, or `updated_at` changes on `UPDATE` — meaning **`invoice_number` is immutable from INSERT!**
- **`inv_draft_only()` (`orders.0005`):** blocks ALL `UPDATE`s on `orders_invoice`, ALL non-`DRAFT` inserts, and ALL `INSERT`/`UPDATE`/`DELETE` on `orders_invoicenumbersequence`.
- `prepare_invoice()` uses `pg_advisory_xact_lock(sid.int >> 65)` to serialize draft creation per suborder, **not** legal sequence allocation.

### Required Design Before Legal Activation (`INV-P07`)
1. **Separate Draft Reference vs Legal Number:** Decide whether to (a) add a separate nullable write-once `legal_invoice_number` column bound at issuance, or (b) issue a new sealed row referencing/superseding the draft. Do **not** blindly weaken `inv_invoice_guard()`.
2. **Scope & Uniqueness:** Verify whether approved numbering is unique per `(issuer_registration, document_type, series, financial_year)` rather than globally unique across all vendors/registrations.
3. **FY Boundary & Timezone:** Derive `financial_year` strictly from the approved legal `issue_date` in the approved statutory timezone (e.g., IST April 1 boundary — confirm with tax advisor), not draft preparation date.
4. **Concurrency & Rollback Protocol:**
   - One authorized issuing role/path locks (or atomically inserts + `SELECT ... FOR UPDATE`) the sequence row for the approved scope.
   - Recheck idempotency key, sealed source totals, and effective registration inside the same transaction.
   - External IRP submission (if applicable under `INV-P08`) must happen **outside** long-lived sequence locks using a durable pending/unknown intent state so timeouts never allocate a second number.
   - Define policy for rolled-back transactions, gaps, voided numbers, manual/imported series, and concurrent April 1 rollover.
5. **Mandatory PostgreSQL Verification:** Parallel first-use creation, concurrent same-order replay, concurrent distinct-order allocation, forced rollback, FY rollover, and IRP timeout recovery tests.

---

## 6. Cancellation, Return, Refund & Credit/Debit-Note Relationships

*Pending approval under `INV-P09`. Original issued invoices remain strictly immutable; money movement (`payments.Refund`) remains decoupled from tax documents.*

| Business Event | Before Legal Issuance (`DRAFT` only) | After Legal Issuance (`ISSUED`) | Payment / Refund Independence |
| --- | --- | --- | --- |
| **Order / Suborder Cancelled (Full)** | Mark/supersede draft via approved pre-issue flow (requires controlled relaxation of draft-only update guard) — **no legal number consumed** | Retain original `ISSUED` invoice intact; evaluate statutory **cancellation** (within permitted portal/policy window) **or linked full Credit Note** | Refund initiated/tracked separately in `payments` |
| **Partial Cancellation / Qty Change** | Supersede draft with new revision prepared from updated eligible snapshot; keep revision history | Retain original `ISSUED` invoice; issue **line-linked Credit Note** capped to remaining eligible qty/value/tax | Partial refund amount reconciled against CN without assuming 1:1 |
| **Customer Return (Approved & Inspected)** | N/A if not yet issued | Issue **Credit Note** referencing original invoice, exact `OrderItem`/`InvoiceItem` lines, tax components, and approved shipping/coupon reversal rule | Refund executed independently after inspection policy |
| **Failed Delivery / RTO (COD or Prepaid)** | Do not issue if unissued; close/supersede draft | Follow approved `INV-P09` rule (statutory cancellation vs Credit Note depending on window & goods movement) | Prepaid refund independent; COD logs no collection |
| **Price Increase / Underbilling** | Re-prepare draft | Issue **Debit Note** referencing original invoice & line(s) | Separate customer charge/adjustment outside refund flow |
| **Goodwill / Fee Waiver / Late Capture Recovery** | N/A | Financial-only adjustment (no GST credit note unless consideration/tax legitimately reduced — confirm with tax advisor) | Tracked in finance ledger / payment reconciliation |

**Key Integrity Guardrails:** Cumulative Credit Notes per original invoice line must be DB-capped at `<= original qty` and `<= original taxable/tax/total`; no Credit Note creation may mutate `Payment` or `StockReservation`.

---

## 7. Safe Offline Work vs Legally Gated Work

### A. Can Proceed NOW (Zero Statutory Decisions Assumed)
| Task ID | Workstream | Preserves Payment / Security Boundaries? |
| --- | --- | --- |
| **OFF-1** | Add PostgreSQL end-to-end tests for existing `prepare_invoice()` (concurrent repeat prep, advisory lock idempotency, `inv_invoice_guard`/`inv_item_guard`/`inv_draft_only` negative SQL tests, aggregate mismatch rejection, coupon block rejection) | Yes — tests existing draft-only gate |
| **OFF-2** | Fix draft-only documentation drift flagged in INV-1A: remove advertised `format` query param from `seller_invoices_api.md` and `admin_returns_invoices_reviews_promotions_api.md` (runtime rejects query params on download) | Yes — docs only |
| **OFF-3** | Harden draft PDF tests (`render_draft()`): watermark present, escaping of special chars, multi-page repeated headers, `Cache-Control: private, no-store`, `409 draft_unavailable` on non-draft | Yes — draft only |
| **OFF-4** | Add missing PostgreSQL DB-level aggregate completeness check design note (prevent inserting extra unlinked `InvoiceItem` into an existing `DRAFT`) — *design first; migration only on separate approval* | Yes — tightens draft integrity |
| **OFF-5** | Review `backend/sql/invoices_grants.sql` least-privilege grants against actual joined queries and RBAC lookups | Yes — review only |
| **OFF-6** | Minimize list-endpoint PII projection design (avoid full addresses in list responses) & draft download audit event design | Yes — design/approval first |
| **OFF-7** | Build isolated synthetic fixture vectors (intra-state, inter-state, UT, inclusive, exclusive, split-vendor, zero-coupon) for draft reconciliation tests — **no approved statutory rates hardcoded** | Yes — synthetic test fixtures only |

### B. Strictly Blocked (Wait for Signed Approvals)
| Gated Workstream | Blocking Decisions |
| --- | --- |
| Legal invoice numbering activation & `inv_sequence_disabled` removal | `INV-P07` (+ `INV-P01`, `INV-P02`, `INV-P06`) |
| Enabling `issue_invoice()` & relaxing `inv_draft_only()` for `ISSUED` | `INV-P01` through `INV-P08`, `INV-P10`, `INV-P12` |
| Automatic event wiring (payment capture / dispatch / delivery → invoice) | `INV-P06` |
| Enabling coupons in `prepare_invoice()` / invoice valuation | `INV-P05a`, `INV-P05b`, `INV-P05c` |
| Seller tax-profile verification / authority-to-issue workflow & external GST lookup | `INV-P02` |
| B2B recipient GSTIN capture, validation & serializer exposure | `INV-P03`, `INV-P10` |
| IRP / e-invoice / IRN / QR / digital signature integration | `INV-P08`, `INV-P11` |
| Private stored legal PDF artifacts & customer legal-PDF download route | `INV-P10`, `INV-P11` |
| Cancellation, Credit Note, Debit Note & partial adjustment lifecycle | `INV-P09` |
| TCS / TDS display or statement deductions | `SPA-4A T02` |

---

## 8. Recommended Next Sequence & Gate Check

1. **Management & Tax Advisor Review:** Sign off the Concise Approval Checklist in [gst_invoice_policy_matrix.md](gst_invoice_policy_matrix.md) with effective dates and worked numerical examples (including multi-vendor, mixed-rate, inclusive/exclusive, coupons, partial returns, and April 1 rollover).
2. **Optional Safe Parallel Phase (`INV-2A` — Draft Hardening Only):** If approved, execute `OFF-1` through `OFF-7` on disposable PostgreSQL while keeping `MARKETPLACE_INVOICES_ENABLED=False`, `MARKETPLACE_GST_ENABLED=False`, `issue_invoice()` disabled, and `inv_draft_only()` intact.
3. **Separate Legal Issuance Phase (`INV-3`):** Only after all Blocking Decisions in Section 7B are signed off in writing.

---

## 9. Compliance & Verification Statement

- **Application source files modified:** None.
- **Database migrations created or applied:** None.
- **Feature flags / production configs changed:** None.
- **Legal issuance or numbering enabled:** No (`inv_draft_only()` and `invoice_issuance_disabled` remain untouched).
- **Hardcoded GST rates or assumed statutory rules:** None.
- **Existing payment module functionality:** Unchanged and decoupled.
- **Git commits / pushes:** None.

## INV-1C offline review notes

- **OFF-4.** The current line trigger rejects order items from other suborders, and uniqueness prevents repeated order items. Direct writes can still leave incomplete coverage or inconsistent header totals. A deferred constraint trigger on header and line inserts could require exact source-line coverage and reconcile header aggregates at commit. Pair it with the existing suborder lock and test direct inserts, rollback, concurrency and existing drafts before approving a migration.
- **OFF-5.** The reader's order and suborder column grants cover the current scoped joins and related projections. The preparer also needs snapshot reads, invoice inserts, and ID lookups on referenced models for Django validation, including the vendor. Both roles need the applicable account and membership reads. Vendor owner checks also read vendor status. Admin RBAC reads join permission, role-permission, role and assignment records. Validate these privileges with separate non-owner roles on disposable PostgreSQL before deployment.
- **OFF-6.** For an approved API revision, use a list serializer and matching query projection that omit buyer name and billing and shipping addresses. Keep details under the existing scoped lookup. A download audit event could record actor, access mode, invoice ID, timestamp, request ID and outcome after successful rendering. Approve audit storage, retention and failure behavior before wiring it in.
