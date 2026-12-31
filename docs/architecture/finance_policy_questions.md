# SPA-4A · Seller finance policy decisions

**Purpose.** Management should resolve the questions below before authorizing each dependent stage of the [seller finance architecture](seller_finance_architecture.md). Every question is open. Suggested reviewers and sequencing are recommendations. Existing vendor configuration, example percentages, frontend labels and gateway behavior do not establish approved policy.

For each decision record the ID, answer, accountable owner, independent approver, agreement or legal reference, effective timestamp and timezone, affected vendors and currencies, exceptions, prior-order treatment, worked example, approval date and review date. An unanswered question must block the affected calculation or action. Record an explicit decision for an inapplicable item.

## Before SPA-4B · Commercial terms

Suggested reviewers include commercial leadership, finance, operations and legal.

| ID | Decision requested |
|---|---|
| C01 | Is commission percentage-based, fixed, combined or another contractual method? What signed terms and currency apply? Does a fixed charge apply per unit, line, seller order or purchase? |
| C02 | Which exact base applies, including selling price versus list price, tax-exclusive versus tax-inclusive value, item discounts, shipping, shipping tax and COD fees? |
| C03 | Are category-specific rules required? Which category and hierarchy apply at placement, including reassignment and missing history? |
| C04 | Are vendor-specific agreements or exceptions permitted? Who authorizes them and when do they expire? |
| C05 | Are product, variant or offer rules allowed? How do overlapping rules interact? Specify precedence, stacking, ties and missing-rule behavior. |
| C06 | Which event fixes the contractual terms? Confirm the placement snapshot requirement, version boundaries and how corrections or historical orders without evidence should be handled. |
| C07 | Who funds each coupon, bundled offer and free-shipping discount? How are platform reimbursements allocated, recognized and reversed? How does funding affect the commission base? |
| C08 | Who receives customer shipping charges and who bears actual freight, shortfalls, packaging, insurance, RTO, reverse logistics and split-warehouse costs? |
| C09 | Which platform, gateway, service or payout fees may be passed through? Are there caps, minimums, waivers or exemptions? Which party bears taxes on those services? |
| C10 | Which rounding, currency precision and remainder allocation rules apply to discounts, tax, fixed fees, split deliveries and partial reversals? |
| C11 | Who approves rates and changes? Which seller agreement version, notice, consent and effective-date evidence is required? |

## Before 17B integration and SPA-4C · Liability and refunds

Suggested reviewers include finance, payments operations, risk, customer support and tax specialists.

| ID | Decision requested |
|---|---|
| F01 | What event establishes the seller's gross entitlement? What constitutes net earnings? Which amounts are liabilities, recoveries, withholding or informational disclosures? |
| F02 | What orders, currencies and cutover date are covered? Who certifies opening balances, missing snapshots, prior refunds and disputed transactions? |
| F03 | Which cancellation and return scenarios authorize full or partial refunds? Who approves the amount, quantity, shipping, tax, coupon and goodwill components? |
| F04 | Which party bears each processed refund component? What amount is held while unresolved, and how do concurrent return, refund and dispute holds overlap? |
| F05 | When is commission reversible, in full, proportionally or otherwise? How are fixed charges, fee taxes, partial returns, residual pennies and non-reversible fees handled? |
| F06 | What is the authorized process for late, duplicate and excess capture recovery? Who owns exceptions and verifies that no seller debit results from non-winning capture recovery? |
| F07 | What evidence is required for missing, conflicting or unknown refund results? Who may close an exception or authorize a genuinely new refund request? |
| F08 | How should shortages after release or payout be recovered? Are future offsets permitted, with what caps, notice, repayment process, write-off and appeal controls? |
| F09 | Who bears payment disputes, chargebacks, fraud losses and provider fees? What evidence opens a hold, wins a reversal or establishes a final loss? |
| F10 | Is marketplace COD permitted? What customer verification, limits, courier collection, remittance, discrepancy handling and independent evidence precede eligibility? |
| F11 | Which accounting entity owns customer funds and seller payables? Which chart of accounts, clearing accounts and reconciliation owners are approved? Who signs off manual adjustments? |

## Before SPA-4D · Settlement and reporting

Suggested reviewers include treasury, accounting, operations, risk and legal.

| ID | Decision requested |
|---|---|
| S01 | What release period applies and which event starts it? Is verified bank remittance required in addition to payment and delivery evidence? |
| S02 | How does the return window interact with release? What happens with missing policy, no expiry, extensions, partial delivery, open inspection or unresolved refund? |
| S03 | Which funds may be held for suspension, KYC expiry, litigation, dispute or risk reserve? Can unaffected items settle, who may release holds, and what appeal process applies? |
| S04 | What settlement frequency, timezone, cutoff, holiday calendar and late-event policy apply? Are off-cycle or partial settlements permitted? |
| S05 | Which deductions are permitted at release? How should shipping, coupons, taxes and negative amounts be allocated across warehouses, partial settlements and cycles? |
| S06 | Who generates, reviews and approves batches? Which limits require additional review? What stops release if source data or provider reconciliation is incomplete? |
| S07 | Which fields, formats, retention, signatures, versions, correction notices and download rights are required for settlement statements? What access remains after suspension or closure? |
| S08 | Who owns settlement disputes, correction approvals, reconciliation frequency, exception aging and close-of-period adjustments? |

## Before authoritative tax postings or statements

Obtain written determinations from qualified tax and legal reviewers for each applicable jurisdiction and effective period.

| ID | Decision requested |
|---|---|
| T01 | Who is the supplier, invoice issuer and recipient for products, shipping, commission and platform services? What registrations, place-of-supply evidence and GST treatments apply separately? |
| T02 | Do TCS, TDS or other statutory deductions apply? Identify the approved authority, party, base, rates, thresholds, exemptions, aggregation scope, timing and rounding for each. |
| T03 | What credit notes, debit notes, invoice references and adjustments are required for partial refunds, cancellations, fee reversals and closed tax periods? |
| T04 | Define the financial year, tax reporting periods, legal numbering, electronic document requirements, statement or certificate format, remittance evidence and retention obligations. |
| T05 | Which historical rule snapshots and seller tax evidence must be preserved? Who approves changes, resolves missing registrations and reconciles tax reports to accounts? |

## Before SPA-4E · Beneficiaries and payouts

Suggested reviewers include treasury, banking operations, security, risk, compliance and procurement.

| ID | Decision requested |
|---|---|
| P01 | Are payouts seller-requested, automatic, scheduled or mixed? Which users can request them, with what step-up authentication and notification requirements? |
| P02 | What minimum, maximum, daily or cycle limits, withdrawal increments, reserve requirements, fees and supported currencies apply? |
| P03 | Who may approve or reject payouts? Which thresholds require more reviewers? Which duties and vendor affiliations must remain separate? |
| P04 | What constitutes acceptable KYC, bank ownership and name-match evidence? Is a cancelled cheque required? Which verification provider and receipt controls are approved? |
| P05 | Who approves a bank change? What reverification, notice, cooling period, beneficiary versioning and treatment of pending requests or in-flight transfers apply? |
| P06 | Which payout provider, bank rails and platform funding account are preferred? Require documented support for idempotency, authenticated callbacks, beneficiary matching, lookup, reconciliation files, transaction references and UTR where applicable. |
| P07 | What proves final success, terminal failure or non-submission? Who can authorize retry after reconciliation, and what escalation applies when the provider cannot resolve a timeout? |
| P08 | How are bank returns, reversals, wrong-beneficiary disputes, late success after an apparent failure and reconciliation differences handled? |
| P09 | Who can access historical payout references, masked details and audit exports? What redaction, access logging, retention and incident response rules apply? |

## Evidence requested for sign-off

Request signed worked examples that show customer payment, seller allocation, expected postings, closing buckets, statement output and exception ownership.

- A multi-seller purchase with two warehouses, product tax, shipping and differently funded discounts.
- A partial return before release, another after payout and the remaining commission rounding difference.
- A failed or unknown refund, duplicate payment capture and disputed customer payment.
- A suspended seller with active holds, an expiring KYC revision and a bank change during payout review.
- Two concurrent withdrawal requests, a timed-out submission, duplicate callbacks, eventual success and a later bank return.
- A period-end credit adjustment and separate currencies without implicit conversion.

Do not include live credentials, beneficiary numbers, private documents or raw provider payloads in the decision register.
