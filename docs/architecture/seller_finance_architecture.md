# SPA-4A · Seller finance architecture and gap audit

**Decision requested:** approve a policy and evidence model before authorizing financial writes. The current seller panel can show gross sales, processed purchase allocations and masked onboarding information. It cannot safely show earnings, withdrawable funds or payout success. Render missing finance features as unavailable, never as a zero balance.

This is a source audit and proposed design. Nothing below authorizes a transfer, sets a commercial term or certifies tax compliance. All phase names after SPA-4A are recommendations. See the [management decision register](finance_policy_questions.md).

## 1. What the backend actually records

| Financial event | Evidence today | Boundary |
|---|---|---|
| Customer collection | One `Payment` per order, many `PaymentAttempt` records, a winning captured attempt and webhook evidence [P, C, W] | Authorization alone, a browser callback and an extra capture do not qualify. |
| Gateway settlement into a platform bank account | Payment verification, gateway-order recovery and reconciliation exist [P, W, L] | No matched remittance batch, fee file and bank-credit ledger found. `is_settlement` identifies the accepted customer capture. It does not establish bank receipt. |
| Marketplace liability to seller | Immutable commercial snapshots and seller-attributed refund rows [O, R] | No booked seller entitlement, payable or balanced seller journal found. |
| Vendor settlement calculation | Delivery, inspection and payment evidence, plus purchase reporting [D, T, A] | No release decision, settlement items, approval, statement or closing balance found. |
| Vendor bank payout | Encrypted KYC beneficiary and local verification state [B, K] | No disbursement authorization, transfer attempt, provider reconciliation or payment to seller found. |

**Source key.** Paths are relative to `backend/`. Bracketed keys in the matrix and design refer to these files and symbols. Absence findings combine the domain sources with the repository-wide model, service, SQL, URL and schema search [X]. They describe this checkout, not a deployed database.

| Key | Source and finding |
|---|---|
| X | `config/urls.py`, `schema.yml`, `reports/views.py`, `payments/urls.py`, `payments/marketplace_urls.py`, `vendors/urls.py`, `vendors/admin_urls.py`. The tracked schema has 377 paths and 491 operation IDs. No seller finance namespace. `../README.md` keeps online checkout and refund execution disabled pending hardening. Reviewed `FRONTEND_INTEGRATION.md`, `../docs/architecture/cod_payment_settlement.md`, `../docs/architecture/online_payment_settlement.md`, `docs/frontend/seller_vendor_management_api.md`, `docs/frontend/admin_vendors_kyc_api.md` (historical audit also reviewed removed `vendors/MV-1F.6B.md` and `vendors/MV-1F.6E.md`) and `docs/frontend/seller_order_management_api.md`, `docs/frontend/seller_customer_management_api.md` and `docs/frontend/seller_analytics_api.md`. No approved commission schedule, disbursement rules or statutory specification was located. |
| P | `payments/models.py` lines 202, 300, 387 and `CODCollection`, `payments/services.py`, `payments/settlement.py` functions `_lookup`, `_allocate`, `reconcile_online_payment`, `payments/access.py`. Legacy order scope, recorded COD, verification and remittance reconciliation are distinct from marketplace collection. |
| C | `payments/marketplace_services.py` functions `initialize_marketplace_payment`, `_begin_gateway_order`, `_finish_gateway_order`, `_allocate_marketplace`, `_apply_marketplace_verification`, `reconcile_marketplace_payment`, `authorize_marketplace_cod`. `orders/marketplace_services.py` functions `_confirm_marketplace_online_capture`, `expire_marketplace_order`, `transition_vendor_suborder`. The winning attempt, payment status, order confirmation and inventory consumption are coordinated. |
| W | `payments/gateways/base.py`, `payments/gateways/razorpay.py`, `payments/gateway_orders.py`, `payments/webhooks.py` functions `ingest`, `_claim`, `process_next_event`. The collection adapter supports order creation, payment reads, signature checks and refunds. Events are authenticated, leased and reconciled against provider evidence. No seller transfer contract found. |
| L | `payments/refunds.py` lines 25–60 and `execute`, `_observe`, `reconcile`, `observe_event`, `payments/refund_api.py`, `payments/webhooks.py` lines 158–222. The ordinary refund service enforces LEGACY scope. Marketplace capture events have dedicated handling. Refund events still call the existing refund observer. |
| R | `payments/models.py` lines 533–770, `payments/migrations/0002_marketplace_refunds.py` functions `rf_guard`, `rf_line`, `rf_balance`, `rf_dispatch`, `rf_observe`, `rf_history`, `rf_funding`, `rf_protect`, `payments/tests_marketplace_refunds.py`. MV-1F.17A provides storage, constraints and evidence transitions. Its focused SimpleTestCase checks are not proof of deployed trigger behavior or live execution. |
| O | `checkout/marketplace_services.py` reservation and session functions, `orders/models.py` classes `Order`, `VendorSubOrder`, `OrderItem` and their history, `orders/marketplace_services.py` conversion, `orders/marketplace_serializers.py` classes `_SubOrderFinancials`, `VendorSubOrderSummarySerializer`. One parent can span several sellers and warehouses. No saved commission assessment on the order lines. |
| D | `warehouses/models.py` class `Warehouse`, `shipping/models.py` classes `Shipment`, `ShipmentItem`, `ShipmentEvent`, `shipping/fulfillment_services.py` functions `_compute_suborder_fulfillment`, `record_shipment_event`, `inventory/offer_inventory.py` reservation and consumption helpers. Logistics timestamps and stock movements are evidence, not payable amounts. |
| T | `orders/return_models.py` classes `ReturnRequest`, `ReturnItem`, `ReturnInspection`, `ReturnStatusHistory`, `orders/return_services.py` functions `create_return_request`, `get_return_financial_context`, `orders/return_access.py` function `locked`, `orders/return_inspection_services.py` recording and finalization, `orders/return_eligibility.py` functions `historical_policy`, `quantities`. An inspection records accepted units. Financial context supplies references without a refund quote. |
| A | `orders/vendor_customer_services.py` functions `active_vendor_id`, `marketplace_suborders`, `processed_allocations` and `_PURCHASE`, `reports/vendor_analytics_services.py` functions `sales`, `return_metrics`, `top_products`, `reports/vendor_analytics_views.py`. Sales use seller confirmation time. Refund activity uses processing time. |
| V | `vendors/models.py` lines 87–139, `vendors/services.py` function `resolve_trusted_commission_rate`, `vendors/views.py` registration, `vendors/serializers.py`, `vendors/activation_services.py` lines 242–294, `config/settings.py` setting `VENDOR_DEFAULT_COMMISSION_RATE`. Trusted registration configuration, a nullable vendor percentage and activation checks exist. The Vendor model explicitly calls for a placement-time snapshot. |
| F | `catalog/models.py` classes `VendorOffer`, `VendorOfferPrice` and `validate_iso_4217_currency`, `catalog/offer_services.py`, `store/models.py`, `promotions/services.py`, `orders/marketplace_services.py` lines 170 and 524. Offer identity, pricing, store currency and funding inputs exist. Conversion rejects a nonzero checkout coupon total and creates zero suborder coupon totals on that path. |
| I | `orders/models.py` classes `Invoice`, `InvoiceItem`, `InvoiceNumberSequence`, `orders/invoice_services.py` functions `resolve_invoice_tax_context`, `calculate_tax_breakdown`, `prepare_invoice`, `next_invoice_number`, `issue_invoice` and `orders/migrations/0005_invoice_draft_guards.py`. Draft calculation and reconciliation exist. Legal numbering and issuance fail closed. |
| B | `vendors/models.py` lines 230–256, 360, 428–456, `vendors/kyc_services.py`, `vendors/bank_services.py` functions `add_bank_account`, `update_bank_account`, `get_masked_bank_account`, `submit_bank_account_verification`, `approve_bank_account`, `reject_bank_account`, `vendors/pg_repositories.py` class `PostgreSQLBankAccountRepository`, `vendors/owner_services.py` function `_bank_revision`. |
| K | `vendors/security.py`, `core/security/envelope.py`, `core/security/blind_index.py`, `vendors/rbac.py`, `vendors/serializers.py` lines 270–282, `vendors/views.py` lines 691–728, `vendors/admin_urls.py` lines 29–31. Masked access, sensitive-field authorization and verification boundaries. |
| S | `accounts/authentication.py`, `orders/marketplace_permissions.py`, `orders/marketplace_views.py` classes `_MarketplaceOrderBaseView`, `_VendorOrderView`, `authorization/services.py`, `authorization/management/commands/seed_rbac.py`. Static seed contains 16 role definitions and 108 permission definitions including the expanded shipping block. Counts do not verify live grants. |
| Q | `sql/orders_grants.sql`, `sql/payment_init_grants.sql`, `sql/payment_finalization_grants.sql`, `sql/invoices_grants.sql`, `sql/returns_grants.sql`. Separate initialization and finalization roles and column-limited grants provide precedents. No dedicated seller journal or payout provisioning found. |

### Current money path

1. Checkout reserves stock and order conversion preserves seller, warehouse, item, tax and shipping snapshots [O, D]. A parent order amount belongs to the complete basket. Use each seller suborder only once. Joining lines, shipments and allocations directly can multiply amounts.
2. Online collection stores intent before external work. Provider reads verify identity, amount, currency and capture. Allocation checks the payment deadline against the order and the current time. An expired hold, competing winner or failed finalization requires review. The inner savepoint protects confirmation and stock changes while capture evidence can survive [C]. Treat unresolved captures as exceptions. Marketplace COD authorization fails closed pending policy. Legacy recorded cash is not seller remittance evidence [P].
3. Sales reporting counts confirmed, processing, packed, shipped and delivered seller suborders with a confirmation timestamp and parent PAID, PARTIALLY_REFUNDED or REFUNDED. It retains refunded sales in gross. Distinct purchase counts deduplicate warehouse splits. `grand_total = subtotal + tax_total + shipping_charge + shipping_tax + cod_fee + cod_tax - coupon_discount_total`. Do not subtract an already reflected discount again [A, O]. A financial event must be booked from immutable source evidence, never inferred solely from a current dashboard filter.
4. Merchant refunds reserve against the relevant capture. Successful customer refunds and seller responsibility are different facts. Reporting sums processed attributable allocations. It does not assign economic liability [R, A].

## 2. Seller panel gap matrix

All existing API paths below are relative to `/api/v1/`. A dash means no matching seller finance surface was found [X]. Partial means a reusable input or limited operation exists. Blocked means a business or legal decision prevents specifying the financial result. Phase labels refer to section 12.

| Feature | Existing model | Existing service | Existing API | Current status | Missing functionality | Dependencies | Recommended phase |
|---|---|---|---|---|---|---|---|
| Seller earnings | VendorSubOrder [O] | sales [A] | vendor/analytics/summary/ | PARTIALLY_IMPLEMENTED | Recognized seller entitlement | Approved rights and event | B–C |
| Gross sales | VendorSubOrder [O] | sales [A] | vendor/analytics/sales/ | IMPLEMENTED | None for gross reporting | SPA-2 qualification | Existing |
| Net earnings | OrderItem, RefundAllocation [O,R] | processed_allocations [A] | — | BLOCKED_BY_POLICY | Signed accruals and reversals | Funding, fees, tax | B–C |
| Available balance | — [X] | — | — | MISSING | Released spendable liability | Journal, approvals | D |
| Pending balance | — [X] | — | — | MISSING | Unreleased seller credits | Recognition event | C |
| Held balance | ReturnRequest [T] | historical_policy [T] | vendor/returns/ | PARTIALLY_IMPLEMENTED | Hold amounts and release evidence | Risk and return policy | C–D |
| Commission | Vendor.commission_rate [V] | trusted registration rate [V] | vendors/register/ | PARTIALLY_IMPLEMENTED | Rule versions, snapshot, posting, reversals | Base and conflict policy | B–C |
| Platform fees | — [X] | — | — | BLOCKED_BY_POLICY | Fee schedule and attribution | Seller agreement | B–C |
| Shipping adjustments | Shipment, VendorSubOrder [D,O] | fulfillment and snapshots | vendor/orders/ | PARTIALLY_IMPLEMENTED | Actual cost, liable party, corrections | Freight and RTO policy | B–C |
| Refund deductions | RefundAllocation [R] | processed_allocations [A] | vendor/analytics/returns/ | PARTIALLY_IMPLEMENTED | Seller impact and recovery | 17B, liability rules | C |
| Tax deductions | Invoice, InvoiceItem [I] | draft tax breakdown | vendor/invoices/ | BLOCKED_BY_POLICY | Withholding, credits, certificates | Qualified review | B–D |
| Transaction history | PaymentAttempt [P] | customer collection only | — | MISSING | Seller journal view | Posting engine | C |
| Settlement history | — [X] | — | — | MISSING | Approved seller batches and lines | Eligibility and holds | D |
| Payout requests | — [X] | — | — | MISSING | Authorization and atomic reservation | Available funds, bank controls | E |
| Payout history | — [X] | — | — | MISSING | Seller-safe transfer timeline | Transfer evidence | E |
| Bank account details | VendorBankAccount [B] | masked_bank_account [K] | vendors/kyc/bank-account/ | IMPLEMENTED | Separate payout designation if needed | Existing owner and masking rules | Existing, E |
| Bank verification | BankState [B] | submit_bank_account_verification [B] | vendors/kyc/bank-account/status/ and submit-verification/ | PARTIALLY_IMPLEMENTED | Approved external evidence, provider enabled workflow | Verification approval | Before E |
| Payout status | — [X] | — | — | MISSING | Verified terminal outcomes | Reconciliation contract | E |
| Settlement statements | Invoice [I] | draft invoice only | — | MISSING | Versioned settlement artifact | Approved settlement and template | D |

## 3. Recommended ownership and model relationships

Start with **one new Django application, `seller_finance`**, organized into commission, journal, settlement and payout modules. Separate apps would add migration dependencies before these boundaries need independent deployment. Keep seller finance out of the existing customer `payments/settlement.py`. Payments owns captures, refunds and provider observations. Orders owns commercial, return and invoice snapshots. Vendors owns KYC and beneficiary data. Seller finance owns the payable journal, financial approvals and disbursement evidence. Reporting reads projections.

Use one-way foreign keys from finance to existing domain records. First depend on the approved vendor and order schemas, then payment 0002, returns, shipment and invoice dependencies as needed. Introduce journal roots before settlement and payout links. Add optional links in later migrations rather than reciprocal app dependencies. A composition service can coordinate workflows. For asynchronously consumed sources, persist a domain event in the same business transaction, then process through a deduplicating finance inbox. No financial truth should depend on a best-effort signal or a cross-database audit write.

```mermaid
erDiagram
    Vendor ||--o{ VendorSubOrder : owns
    VendorSubOrder ||--o{ OrderItem : contains
    OrderItem ||--o{ CommissionSnapshot : assessed
    CommissionRuleVersion ||--o{ CommissionSnapshot : governs
    Vendor ||--o{ LedgerAccount : scopes
    FinancialTransaction ||--|{ LedgerEntry : balances
    LedgerAccount ||--o{ LedgerEntry : receives
    OrderItem ||--o{ Entitlement : traced
    Entitlement ||--o{ SettlementHold : restricts
    Entitlement ||--o{ SettlementItem : consumed
    SellerSettlement ||--|{ SettlementItem : lists
    SettlementItem }o--|| LedgerEntry : references
    RefundAllocation ||--o{ FinancialTransaction : adjusts
    VendorBankAccount ||--o{ PayoutRequest : pins
    PayoutRequest ||--o{ PayoutAttempt : authorizes
    PayoutAttempt ||--o{ PayoutReconciliation : observes
```

The diagram shows principal relationships. Some journal accounts are platform accounts. A transaction may have another source instead of a refund. Use a suborder component for shipping without an item. At every source boundary verify seller, order, currency and amount lineage.

### Commission decisions and snapshots [V, F, O, R]

- Existing registration resolves a trusted percentage, rejects client changes and fails closed when unavailable. Activation requires a configured valid rate. The permitted numeric range is data validation, not a commercial recommendation. Do not infer the fee base, a retroactive rate or a binding default from examples.
- Introduce `CommissionRule` as a stable identity and append-only `CommissionRuleVersion` records for approved terms. Retain effective start and exclusive end, applicability dimensions, method, fixed currency and unit, percentage, governed basis, rounding, tax treatment, priority if approved, agreement, maker, checker and decision time. Versions plus decision events can serve as `CommissionRuleHistory`. Avoid a second copy of the same history.
- Support vendor, product, purchase-time category and other approved combinations. Overlapping identical scopes need exclusion or explicit supersession. Cross-scope precedence, stacking, ties and no-match behavior need approval. Quarantine ambiguity. Never silently choose a rate, current category or zero fee.
- At **order placement**, persist a `CommissionSnapshot` per applicable line or separately priced component in the conversion transaction. Freeze rule version, timestamp, historical selectors, quantity, item base and selling price, tax inclusion, gross and tax values, funded discounts, eligible shipping, currency, amount, rounding delta and calculation version. Introduce a recorded category decision if category pricing is approved. Existing snapshots cannot establish every historical category.
- Business must select the eligible basis. Candidate inputs include tax-exclusive line subtotal, tax-inclusive line total, seller-funded reductions, platform subsidy and separately approved shipping. Decide whether fixed amounts apply per unit, line, order or seller order. Only after selection calculate percentage against that basis or the agreed fixed amount. For a single order-wide fee allocate once across splits with a documented remainder rule. Existing nonzero coupon conversion is blocked [F].
- Recognize charges only at the approved economic event. `CommissionAdjustment` can be a typed journal correction referencing the original snapshot and adjustment source. Reverse eligible original portions cumulatively, cap at the original assessment and allocate residual rounding once. Do not reprice a return under today's rule. Retain waived, nonreversible and disputed components separately.
- Historical launch requires signed source evidence or audited opening entries. Missing historical terms must stay unresolved. Never backfill by copying the current vendor rate.

## 4. Double-entry journal and balance contract

**Proposal.** Use a balanced journal per currency. A `LedgerAccount` identifies the legal entity, seller where applicable, currency, purpose and normal side. A vendor/currency control row serializes changes and records operational restrictions. It can serve as `SellerFinancialAccount` without a second authoritative balance. `FinancialTransaction` records immutable event type, business source, external event identity, effective and recorded times, policy version, actor or worker, reason, correlation, request fingerprint and reversal reference. `LedgerEntry` records account, side, positive amount, sequence and source allocation. An `Entitlement` identifies a recognized item or non-item component and original journal credit for partial release tracking. It never replaces journal balances.

Maintain `SellerBalanceProjection` only as a rebuildable read model with journal checkpoint. A withdrawal must use authoritative entries or a synchronous projection reconciled under the same transaction lock. Reject spending from lagging or inconsistent projections. Keep corrections visible at their actual recording time and relate them to the applicable economic period.

**Illustrative postings.** Accounting must approve the chart, legal entity, recognition timing and counterparties. Seller payable buckets have a credit normal balance. Every move occurs once within one currency. External cash and clearing controls require independent reconciliation.

| Event | Debit | Credit | Condition |
|---|---|---|---|
| Recognized seller entitlement | Approved purchase clearing | Seller pending | Verified source and approved allocation only |
| Commission or platform fee | Seller payable in affected bucket | Commission or fee account | Original assessment and approved incidence |
| Withholding | Seller payable | Applicable statutory payable | Approved tax decision |
| Freight charge or reimbursement | Seller payable or freight clearing | Freight clearing or seller payable | One approved direction per source |
| Coupon subsidy or seller adjustment | Funding clearing or seller payable | Seller payable or adjustment clearing | Only the incremental component absent from original accrual |
| Return or dispute hold | Pending or available | Held | Reclassify affected funds only once |
| Hold cleared | Held | Pending or approved available | Re-evaluate other holds and eligibility |
| Settlement release | Pending or cleared held amount | Available | Approved unconsumed slice |
| Processed seller-funded refund | Affected payable or seller receivable | Refund clearing | Only confirmed liable amount |
| Commission reversal | Commission reversal account | Seller payable or receivable reduction | Original assessment, approved policy |
| Payout authorization | Available | Payout reserved | Atomic reservation |
| Verified disbursement | Payout reserved | Payout clearing | One successful obligation |
| Bank reconciliation | Payout clearing | Bank control | Match independent cash evidence without debiting seller again |
| Rejection or proven failure | Payout reserved | Available or held | No unresolved transfer, restrictions rechecked |
| Correction | Approved reversal and replacement legs | Corresponding offset legs | Independent approval and original source link |

If a platform accounting system already records cash, integrate through agreed clearing accounts and reconciliation exports. Do not book the same cash movement in both systems as independent income.

### Metric dictionary

| Panel metric | Authoritative source and meaning |
|---|---|
| Gross sales | SPA-3 qualifying suborder totals before refunds, grouped by currency [A]. This is an operational metric. |
| Gross seller entitlement | Sum of recognized seller rights before separately posted deductions. Use contract allocations, including approved tax, freight and subsidy ownership. It may differ from gross sales. |
| Commission and platform fees | Separate assessed journal charges less linked reversals. Show taxes on services distinctly. |
| Seller-funded discounts | Original line funding snapshots and approved funding entries. Show embedded reductions separately so they are never charged twice. |
| Confirmed refund adjustments | Seller-attributed posted share of processed allocations, separate from commission or tax credits. |
| Net seller earnings | Recognized entitlement plus approved incremental credits less applicable charges, seller-borne refunds and other approved economic deductions, net of reversals. Define withholding presentation separately. Exclude bucket transfers and payouts. |
| Pending | Credit balance on recognized amounts awaiting eligibility. No withdrawal. |
| Held | Credit balance restricted by active return, dispute, risk or compliance holds. Multiple reasons may restrict the same funds. |
| Available | Released unrestricted payable remaining after reservations and approved recoveries. A spending freeze can still preclude withdrawal. |
| Reserved payout | Payable committed to an open payout including an uncertain submission. Excluded from available. |
| Paid out | Cumulative or period verified disbursements less separately evidenced returned transfers, with gross and returns visible. A flow, not current funds. |
| Negative balance | Outstanding seller receivable or approved deficit after liability is exhausted. Display separately. Do not manufacture a negative withdrawal or automatically offset another currency. |

For each vendor and currency reconcile opening net liability plus new seller credits minus economic debits and verified disbursements plus returned funds to closing net liability. Closing net liability equals pending + held + available + payout reserved minus recoverable deficit. Reclassifications net to zero. Reconcile projection, account control totals and source coverage before publication. Distinguish period earnings from as-of balances.

## 5. Settlement, holds and statements

**Proposal.** Use `SellerSettlement` per vendor, currency and unique cycle/run identity with cutoff, eligibility policy, start and end, journal checkpoints and approval metadata. `SettlementItem` allocates a positive quantity or amount from an entitlement to a batch and references the journal movement. Separate approved deductions and corrections by journal line type. A `SettlementAdjustment` link is needed only when the journal cannot express its business allocation. Keep append-only `SettlementStatusHistory` with actor, timestamp and reason. `SettlementHold` and its events record source, amount, protected component, original bucket and resolution evidence.

1. Capture confirmation may create pending rights if policy allows. Never directly unlock a captured payment. A verified delivery event must be traced through ShipmentItem to the purchased unit. Aggregate eligible delivered quantities once. Exclude cancelled shipments, RTO and unresolved discrepancies. A parent or shipment status alone is insufficient [C, D].
2. Resolve each line's historical return decision, version and deadline [T]. Missing policy blocks automatic release. A null deadline may mean no expiry and needs an explicit release rule. Evaluate open requests, accepted quantities, unprocessed refund obligations, disputes, KYC, suspension and reconciliation. A return hold is a restriction, not a second expense. Track overlapping holds at slice level and release only once all reasons clear.
3. At the approved cutoff, form candidate slices by seller, currency, suborder, item, fulfillment quantity and component. Reserve slice capacity while batching. Explicitly allocate any one-time shipping, tax or fixed discount once. Two warehouses on the same parent can become eligible independently. A partial return should quarantine the affected quantity and approved linked components, preserving the unaffected remainder when policy allows.
4. Proposed states are DRAFT → REVIEW → APPROVED → POSTED → RECONCILED. Before posting, recheck authoritative eligibility and source versions under locks. Block stale batches, duplicate cutoffs, unsynchronized events and inconsistent amounts. Require a different approver. Atomically append releases and mark consumed rights. A cancelled draft frees its claims. Correct a posted batch through linked compensating entries and a superseding statement.
5. Reconcile opening and closing balances by bucket, period sales, holds, releases, refunds, commission, taxes, recoveries, payouts and exceptions to the journal. Freeze line references and period boundaries. Generate a versioned private statement from the frozen result with digest, generation timestamp, currency and revision. Serve through an owner-authorized download or short-lived scoped token. Retain superseded versions. A settlement statement is separate from a legal invoice [I].

Enforce a single consumption identity per economic slice. For fractional release, serialize claims on the entitlement row and check aggregate reserved plus posted quantity and amount against the original eligible remainder. A unique batch-and-line pair alone permits double settlement across batches.

## 6. Payout workflow

**Proposal.** `PayoutRequest` is the seller obligation with amount, currency, destination version, request key and fingerprint, approval state and original reservation. `PayoutAttempt` is an immutable dispatch intent with provider account scope, unique submission key, authorized revision and payload digest. `PayoutReconciliation` holds normalized observations, verified identity, status, timestamps, amount, currency, bank reference and UTR when applicable. `PayoutStatusHistory` records every transition. Use a durable outbox and authenticated deduplicated inbox. No provider has been selected.

| Transition | Required controls and financial effect |
|---|---|
| Request → RESERVED / REVIEW | Reauthenticate for sensitive action as approved. Resolve OWNER, vendor, KYC and destination server-side. Validate exact positive minor units, approved limits, currency and available funds. Reserve and persist the request atomically. Matching replay returns the original. Different payload with the same key conflicts. |
| Review → APPROVED or REJECTED | Independent review. Record actor and reason. Rejection before dispatch releases the reservation once subject to holds. Approval never changes the amount or bank. |
| APPROVED → SUBMITTING | Recheck live restrictions, entitlement coverage and pinned beneficiary. Atomically persist intent, stable provider key and outbox. Commit before network access. A stale worker lease does not prove non-submission. |
| SUBMITTING → PENDING or UNKNOWN | Acknowledgment, timeout, ambiguous error or missing callback is insufficient proof of failure. Keep funds reserved. Verify by provider lookup and independent reconciliation. No fresh transfer while uncertain. |
| Verified SUCCESS | Match provider account, request identity, amount, currency, beneficiary and transfer ID. Post reservation consumption exactly once. Persist safe reference or UTR when available. Track cash matching separately. |
| Verified FAILED | Require authoritative terminal evidence of no movement. Reverse reservation once to available or held. A new submission needs fresh authorization and reservation linked to the failed request. |
| Late conflict, bank return or dispute | Freeze automation, open an exception, preserve both observations. On proven returned money post a separate compensating credit or hold. Never rewrite successful history. |

Accept inbound events only after authenticity and replay validation. A webhook is a trigger to verify. Deduplicate both provider event ID and financial effect, since different messages can report the same transfer. Poll unresolved requests and reconcile provider batches against bank records. Track unmatched amounts, aging and responsible reviewers. If reliable idempotency or lookup is unavailable, block automated resubmission and require independent proof.

## 7. Bank and KYC controls

**Existing [B, K, V].** VendorBankAccount is one-to-one with a VendorKYC revision, which establishes ownership. The holder, number and IFSC/routing value are encrypted separately. A blind index supports duplicate checks. The security layer uses context-bound versioned AES-GCM envelopes and key-management abstractions. There is no separate bank-name column on this record. CANCELLED_CHEQUE is a KYC document type, not proof of an approved beneficiary. Keep document references and verification evidence private.

Bank state is PENDING, VERIFIED or FAILED with a decision time and opaque evidence reference. Add or edit is restricted to draft KYC and pending bank state. The owner API resolves the latest revision. Activation checks approved, non-expired KYC and verified banking among other requirements. The latest draft may differ from the approved revision. Submission currently fails closed with external verification disabled, including when no approved provider exists. Service approval requires permission and external evidence. The reviewed admin bank routes expose read, status and rejection. Do not infer a working approval integration from the enum.

**Recommendation.** Reuse the approved revision and designate an immutable beneficiary version with verification receipt, effective interval, revocation and approved provider token if one becomes available. Add a separate version link only if KYC revisions cannot preserve these facts. Pin it to the request, approval and every attempt. Require independent verification, step-up authentication, change notification, explicit approval and any approved cooling period. A changed destination freezes unsent requests until cancellation and fresh authorization. Never redirect in-flight funds. Preserve the original version and masked display for past transactions.

Return only `holder_masked`, `account_number_masked`, `ifsc_masked`, state, verification timestamp and a safe eligibility indicator. Omit bank name until verified provenance exists. Use existing audited masking services. Do not expose raw account values, evidence objects, blind indexes, provider tokens or keys. Isolate any future destination-resolution worker from customer-facing APIs. Keep operational audit records local to the financial commit and deliver redacted copies through a reliable outbox.

## 8. MV-1F.17A audit and MV-1F.17B dependency

**Confirmed [R, L, C, W, T].** A Refund links to a payment and capture. The marketplace guard validates online funding, currency, amount and source identity. Requests reserve capture capacity. The winning capture must fund RETURN, ORDER_CANCELLATION and PARTIAL_CANCELLATION. EXTRA_CAPTURE, LATE_CAPTURE and PAYMENT_RECONCILIATION recover non-winning captures. These latter recoveries must never generate negative seller sales, seller refund debits or commission reversals.

- `rf_guard` locks payment and funding evidence, restricts transitions and protects capacity using outstanding reservations and processed amounts. The winning payment's refunded projection is not another debit. Unknown or disputed evidence must not be treated as freed money.
- `rf_line` checks seller and return lineage, original totals, shipping, tax, coupon and accepted quantity bounds, uses a suborder advisory lock and requires READ COMMITTED. Deferred `rf_balance` checks that applicable allocations sum to the request. Recovery sources cannot acquire seller allocations.
- RefundAttempt is one dispatch intent per refund authorization. `rf_dispatch` advances the approved request. `rf_observe` checks observations and updates the refund. Final evidence is constrained to verified provider reads. History and immutable evidence use triggers. The migration includes guarded reversal and revokes public function access. These protections do not establish complete runtime grants, workers or production readiness.
- The legacy service rejects marketplace scope. The trigger updating Refund is not a complete customer Payment/Order projection or a seller journal. SPA-3 reads existing allocations. No second refund ledger is warranted.

**Resume 17B before SPA-4D**, ideally before seller adjustment postings in C. B can design and test non-monetary snapshots independently after approval. Require the following before releasing real entitlements.

1. Implement scoped marketplace eligibility, cancellation evidence, inspected quantities, allocation rules for full and partial cases, locking, review and dispatch using 17A. A refund source supported by the schema does not authorize a new paid cancellation workflow.
2. Route marketplace refund notifications and reconciliation explicitly. Validate gateway identity, currency and amount. Reconcile winning capture totals, Payment and Order projections, ambiguous outcomes and stale attempts. Require runtime-role provisioning and PostgreSQL integration tests.
3. Publish durable reservation, release and processed-allocation events with source versions. Open a hold for exposed amounts. A refund request, acceptance, approval, submission or pending observation cannot debit earnings. Rejection or proven failure releases only the associated restriction. Unknown retains it.
4. For each processed purchase allocation, calculate the approved seller share once. Use a unique posting key by allocation and effect across worker, webhook, statement and manual recovery. Reverse commission and tax separately against original components. Statements reference those entries and never debit again.
5. Before release, adjust the pending or held amount. After settlement use a linked correction. After payout create a separately reviewed deficit or receivable for the uncovered share. Only authorized same-currency recoveries may reduce future funds. Preserve prior payouts, communicate changes and escalate unrecoverable deficits.

## 9. Tax and statutory compatibility

**Existing [I, O, F].** Product price, tax inclusion, rate code, HSN/SAC, line tax and suborder shipping components are historical inputs. Invoice services require explicit tax context and provide draft breakdowns. A warehouse location alone cannot be used to infer the full supplier context. An invoice download is not evidence of statutory issuance.

**Approval required.** Have qualified finance and tax reviewers specify supplier and recipient identities, jurisdictions, registrations, place of supply, time of supply, product GST versus GST on platform services, TCS and TDS applicability, bases, thresholds, rounding, exemptions, effective dates and filing ownership. No rate or legal conclusion is inferred here. Separate seller sale documents from platform fee invoices. Decide how cancellations, credits and partial reversals affect each document and tax period.

Persist versioned determinations with calculation inputs, effective rule, component amounts, legal document references, reporting period, financial year and correction lineage. Preserve original invoice links for credit notes. Reconcile tax payable and remittance accounts to statements and certificates by entity and period. Separate accrued, withheld and remitted amounts. Restrict identifiers and exports. Block authoritative deductions or legal document issuance until the applicable decisions and controls are approved.

## 10. Proposed event flow

The existing verified collection path ends at confirmed order and stock consumption. Every subsequent monetary step depends on approved policy and controls. Placement snapshots are captured before the financial recognition event.

```mermaid
flowchart TD
    A[Customer payment] --> B{Verified winning capture in time?}
    B -->|No or extra| X[Exception review or capture recovery]
    B -->|Yes| C[Confirm order and consume stock]
    C --> D[Recognize approved seller entitlement]
    D --> E[Apply frozen commission and fee terms]
    E --> F[Pending seller balance]
    F --> G[Verified delivery by quantity]
    G --> H[Evaluate return window and risk holds]
    H --> I{Eligible and approved?}
    I -->|No| J[Keep pending or held]
    J --> H
    I -->|Yes| K[Post settlement release to available]
    K --> L[Reserve payout and review destination]
    L --> M[Commit dispatch intent then submit transfer]
    M --> N{Verified outcome?}
    N -->|Unknown or pending| O[Keep reservation and reconcile]
    O --> N
    N -->|Failed| P[Restore available or held once]
    N -->|Success| Q[Consume reservation and match bank evidence]
    F --> R[Eligible cancellation or return review]
    K --> R
    R --> S[Hold affected slice pending refund decision]
    S -->|Processed allocation| T[Apply seller share and approved reversals]
    Q -->|Later refund| U[Reviewed recovery or deficit]
    H -->|Suspension or dispute| J
```

Unpaid cancellation or expiry creates no seller credit. Full returns use all eligible units. Partial returns use only linked units and allocated costs. A dispute or suspension blocks release and new dispatch, but cannot unwind a submitted transfer by assumption. Continue reconciliation under the original identity and require audited resolution before unfreezing.

## 11. API contracts, administrative controls and storage safety

### Seller REST proposal

**Every operation below is PROPOSED / UNAVAILABLE.** Prefix `/api/v1/vendor/finance/`. Follow [S, K, X]. All require AccountJWTAuthentication, current active OWNER membership and server-derived vendor scope. Require ACTIVE business for withdrawals. Default deny other access unless a separate legally reviewed historical-read policy is approved. No STAFF or superuser bypass. Permission names below are proposed narrow capabilities, not seeded grants. Reject client vendor, destination, status and amount overrides outside the explicit request. Mask foreign UUIDs as 404. Use private no-store, scoped throttles and audited downloads.

Collection convention `L` means optional inclusive date_from/date_to, currency, page and page_size (default 20, maximum 50), stable event time descending then UUID, and `count, page, page_size, results`. Use the stated date basis, ISO timestamps, opaque IDs and decimal strings. Non-list calls are unpaginated. Use the existing error_code/detail envelope for validation, authentication, denial, missing resources, conflicts, throttling and unavailable dependencies. A missing balance source returns unavailable rather than a synthetic zero.

| Method and suffix | Purpose and permission | Inputs and filters | Success fields | Depends on |
|---|---|---|---|---|
| GET summary/ | Balance cards, `finance.balance.read` | Optional currency, earnings range only | as_of, checkpoint, per-currency gross_entitlement, net_earnings, pending, held, available, reserved, deficit, paid_out, withdrawal_enabled | C–E, reconciled journal |
| GET transactions/ | Seller statement of movements, `finance.journal.read` | L by posted_at, type, bucket, suborder_id | id, posted_at, type, currency, signed_amount, bucket, safe_source, reversal_of | C, seller legs only |
| GET earnings/ | Explain accruals, `finance.earnings.read` | L by effective_at, suborder_id | id, effective_at, suborder_id, item_id, currency, entitlement, deductions, credits, net | B–C |
| GET commissions/ | Explain fees, `finance.commission.read` | L by effective_at, suborder_id, kind | id, rule_version, basis, method, rate_or_fixed, currency, charge, reversal, tax | B–C |
| GET settlements/ | Batch history, `finance.settlement.read` | L by cutoff, status | id, period_start, cutoff, status, currency, released, statement_ready | D |
| GET settlements/{id}/ | Reconcile batch, `finance.settlement.read` | Owned ID, page controls for lines | Header, opening, closing, adjustments, paged source references and amounts | D |
| GET settlements/{id}/statement/ | Download, `finance.statement.download` | Owned ID and optional revision | Private PDF, filename, digest and revision headers | D, frozen artifact |
| GET payouts/ | Withdrawal history, `finance.payout.read` | L by requested_at, status | id, requested_at, amount, currency, status, destination_mask, completed_at | E |
| POST payouts/ | Reserve funds, `finance.payout.request` | Required Idempotency-Key, amount and currency only, approved step-up context | 201 request id, reserved_amount, currency, status, requested_at, destination_mask. Matching replay returns existing request. Changed body conflicts. | E, verification and controls |
| GET payouts/{id}/ | Trace outcome, `finance.payout.read` | Owned ID | List fields, safe timeline, verified reference or UTR if permitted, reconciliation_state | E |
| GET bank-account/ | Read pinned eligibility, `finance.bank.read` | No filters | masked holder, account and IFSC, state, verified_at, eligible, safe blocker | E, reuse [B,K] or omit alias if existing view suffices |

Keep provider attempt identities, internal offsets, private documents, other sellers and administrative notes out of seller responses. Preserve KYC as the only onboarding edit workflow.

### Administrative proposal

Use a separate `/api/v1/admin/finance/` namespace. These are proposed operations and permission codes. Use GET for reads and explicit POST commands with reason, source version and idempotency for state changes.

| Operation | Proposed independent permissions |
|---|---|
| Rule draft, publish and retire | `finance.rule.manage`, `finance.rule.approve` |
| Monitor journal and exceptions | `finance.ledger.view`, `finance.reconciliation.view` |
| Generate, review, approve and post settlements | `finance.settlement.generate`, `finance.settlement.review`, `finance.settlement.approve`, restricted posting worker |
| Review, approve or reject withdrawals | `finance.payout.review`, `finance.payout.approve`, `finance.payout.reject` |
| Investigate, reconcile and authorize retry | `finance.reconciliation.resolve`, `finance.payout.retry_approve` |
| Propose and approve corrections | `finance.adjustment.propose`, `finance.adjustment.approve` |
| Verify bank and authorize destination change | Review existing `vendors.verify_bank` and `vendors.reveal_bank` requirements [K], separate `finance.destination.approve` |
| Read audit and export | `finance.audit.view`, `finance.audit.export` |

Verify vendor permission provisioning separately. Service constants do not establish grants. Seed [S] excludes payments and several marketplace prefixes from broad role mappings. **Explicitly exclude any new finance namespace before registering codes**, preserve disabled grants and check owner/admin/manager mappings. Do not infer authority from a role description. Reject self-approval, affected vendor affiliations, implicit superuser access and stale permissions at execution. Separate policy maker, approver, posting worker, transfer worker, reconciler and auditor. Record approved amount, destination version and actor chain. No general balance-edit operation.

### PostgreSQL invariants and concurrency [Q, R, C, O, T]

1. Use protected foreign keys, seller/currency composite references or checked triggers for cross-table lineage. Reject mismatched order, item, payment, refund, vendor and beneficiary. Use exact supported decimal scale and positive integer minor units for journal entries with checked conversions. No float arithmetic or silent FX.
2. Post complete journals in one transaction through a restricted interface. Lock the header before line mutation. Require distinct legs, nonempty posting, equal debits and credits per currency, matching accounts and immutable source identity. Enforce at commit with deferred constraint triggers on headers and lines, including header-only inserts. Reject changes to posted headers, new legs on posted journals, UPDATE, DELETE and TRUNCATE by runtime roles. Correct by linked reversal and replacement. Limit cumulative partial reversals to original effect.
3. Enforce a non-null unique business effect identity across workers, for example source domain, source UUID, seller allocation, effect kind and authorized revision. Distinguish intake key, economic effect key and provider reference. Reject mismatched replay fingerprints. Prevent duplicate active settlement claims and payout reservations. Scope provider IDs by provider, account and environment. Keep retries from minting another economic effect.
4. **Respect existing lock paths.** Checkout conversion orders cart/session and order locks before vendor advisory, warehouse, inventory and reservation work. Payment finalization serializes Order → Payment → applicable PaymentAttempt → sorted VendorSubOrder → inventory → reservations. Shipping locks order, payment and suborder before shipment work. Return review locks ReturnRequest before sorted ReturnItem. Refund triggers may acquire Payment, PaymentAttempt, Refund and suborder advisory locks implicitly. Do not infer a universal order by concatenating these paths.
5. For 17B, resolve IDs without locks, then revalidate in READ COMMITTED. For a combined refund authorization acquire Order → Payment → funding PaymentAttempt → relevant VendorSubOrder rows → ReturnRequest and ReturnItem if needed → Refund headers, each set in stable UUID order. Create allocations in stable suborder and item order under the header, honoring `rf_line` advisory locks. Insert attempt or reconciliation evidence only after parent locks. RefundAttempt and RefundAllocation are immutable evidence. Never start from a child and then lock the payment. A return handler already holding a request must emit work for a fresh transaction instead of reaching back for Order. Validate the complete trigger and advisory lock graph under concurrency before adoption.
6. Separate source changes from finance consumption. Use transactional outbox or durable source scanning with checkpoints and replay. A release or dispatch must fail closed on missing events, stale versions or unresolved source holds. Use a shared per-seller eligibility fence for changes that can block withdrawal. Require writers to advance the fence atomically before commitment and release workers to check current versions under that same lock. Enforce the same order for all participants. Never acquire source locks after taking finance locks.
7. On finance-only paths lock vendor eligibility and pinned bank revision first as required, then sorted seller/currency controls, entitlement slices and claims, settlement or payout root, attempt, journal and projection. Serialize concurrent withdrawals on the same control row. Recompute available, reserve and enqueue atomically. If a source must be locked, take it in its native transaction order before finance or split the work. No provider calls inside locks. Bounded retries apply to rolled-back local transactions with the original identity, never to uncertain network effects.
8. Separate schema owner, scoped reader, posting executor, approver, reconciliation and provider worker roles. Grant only necessary columns or vetted functions, revoke PUBLIC execution, fix search paths, deny privilege escalation and isolate tenant reads. Restrict direct table access including maintenance jobs. Verify role grants independently of Django checks. Keep immutable evidence and a redacted audit stream. Reconcile journal, settlement slices, open reservations, provider results and bank evidence by currency.
9. Additive migrations only after approval. Validate existing data, stage roles and triggers, run shadow reconciliation and test concurrency on disposable infrastructure in a future phase. Before postings, roll back empty structures only with explicit guards. After postings, disable new work, preserve history, drain or reconcile in-flight attempts and forward-fix. Refuse destructive rollback with financial evidence, following 17A's guarded reversal.

## 12. Decisions, roadmap and acceptance gates

No rate, commission basis, precedence, release date, automatic debit, payout threshold, provider or statutory rule is approved by this audit. Record explicit decisions in the [policy checklist](finance_policy_questions.md), including the treatment of already placed orders.

| Proposed stage | Deliverable and gate |
|---|---|
| Before B | Management, finance, risk and tax sign-off on the applicable decisions. Confirm existing registration terms, agreement history, role provisioning, reporting definitions and opening evidence. |
| SPA-4B | Commission policy versions and immutable order-placement snapshots. Test ambiguity, funding, split allocation and rounding. No spendable balance. |
| MV-1F.17B | Resume before C's live adjustment integration and strictly before D. Verify marketplace authorization, allocations, outcome recovery, projection consistency and duplicate protection. |
| SPA-4C | Balanced journal and seller entitlement projections in shadow mode. Prove replay, reversal limits, concurrent holds, tenant separation and opening reconciliation. |
| SPA-4D | Eligibility, settlements, independent approval and frozen statements. Simulate partial returns, suspension, late refunds, chargebacks and simultaneous releases. Prove no double consumption or premature release. |
| SPA-4E | After verification provider, bank-change, funding, risk and disbursement approvals, design and test payout operations in isolation. Prove simultaneous requests, duplicate events, unknown outcomes, returned transfers and cash reconciliation before considering any live authorization. |

**Audit boundary.** Repository inspection and document consistency checks only. No runtime verification of roles, deployed triggers, account balances, provider support or statutory readiness. No application, migration, API or environment change is part of SPA-4A.
