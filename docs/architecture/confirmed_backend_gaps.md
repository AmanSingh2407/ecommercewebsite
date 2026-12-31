# Styla confirmed gaps

[Page decisions](../frontend/styla_page_wise_api_mapping.md) / [Runtime comparison](../frontend/styla_api_integration_status.md)

## Existing operations

Seller customer list, detail and purchase history use /api/v1/vendor/customers/. Statistics use /api/v1/vendor/analytics/customers/. Seller store profile, notification preferences, dashboard summary, sales, orders, return analytics, inventory and shipments exist. Admin catalog master CRUD and shipping configuration are separate from offer moderation and fulfillment.

## Finance boundary

Requirement | Result | UI decision
---|---|---
Marketplace transactions | IMPLEMENTED_AND_VERIFIED at route level | GET /api/v1/admin/payments/marketplace/ requires payments.marketplace.view. Detail and attempts concern customer payments. Reconciliation needs payments.marketplace.reconcile.
Commission configuration | PARTIALLY_IMPLEMENTED | Read commission_rate from vendor directory or detail. Client rate changes are unsupported.
Commission ledger | GENUINELY_MISSING | No transaction history, product or category allocation, adjustments or deduction breakdown.
Earnings and ledger | GENUINELY_MISSING | No net income, available, pending or settled balance. Sales reports measure activity by currency.
Settlement | GENUINELY_MISSING | No batch creation, seller history, status or reconciliation.
Payout processing | GENUINELY_MISSING | No transfer initiation, payment reference, UTR or transfer history. Bank onboarding verifies beneficiary information only.
Refunds | IMPLEMENTED_FEATURE_GATED | Legacy requests, decisions, execution and reconciliation have independent permissions. Execution is disabled. Never display success on return approval.
Legal invoices | POLICY_BLOCKED | Use clearly marked drafts only.

## Other gaps

No dedicated global customer administration, combined dashboard, traffic attribution, conversion reports, general export jobs, platform campaign banners, support queue or general disputes. COD disputes do not cover marketplace disputes. There is no generic seller master editor, unrestricted settings API, seller return decision workflow or complete exchange flow. Warehouse document policy and media quotas remain unresolved. Private storage, scanning, encryption and provider configuration require independent verification. Never simulate missing financial values with zeroes.
