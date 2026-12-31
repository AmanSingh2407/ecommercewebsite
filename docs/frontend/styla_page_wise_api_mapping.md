# Styla page decisions

All nine pages of the 28 December report were reviewed. Count the 35 seller and 40 admin requirements once each. Repeated PDF rows and subfeatures are folded into these rows. Report paths are proposed targets. The available Next.js app contains storefront routes only. The PDF describes prior integration work but no panel code or session was available for verification.

[Operation finder](styla_api_endpoints_quick_reference.md) / [Deployment](styla_api_integration_status.md) / [Limits](../architecture/confirmed_backend_gaps.md)

Read the primary classification together with the operation gates. Use the seller offer workflow for a shared master product. Only a separately authorized catalog operator can create or edit the master. The seller controls its offer, seller SKU, prices, stock and submission. Use product_id, variant_id and offer_id for their respective resources.

## Seller

Page from PDF | Requirement | Primary classification | Integration decision | Operation group
---|---|---|---|---
`app/seller/dashboard/page.js` | Dashboard | IMPLEMENTED_FEATURE_GATED | Summary totals and trends by currency. No traffic, conversion or net income. | [Contracts](styla_seller_api_endpoints.md#dashboard)
`app/seller/settings/page.js` | Registration and login | FRONTEND_VERIFICATION_REQUIRED | Use accounts register and login, then vendor registration. Keep account and vendor IDs separate. | [Contracts](styla_seller_api_endpoints.md#settings)
`app/seller/settings/page.js` | Vendor onboarding | PARTIALLY_IMPLEMENTED | Progress, eligibility, agreements, bank verification and members. Registration needs configured default commission. | [Contracts](styla_seller_api_endpoints.md#settings)
`app/seller/settings/page.js` | KYC verification | INFRASTRUCTURE_BLOCKED | Draft, submit, resubmit, document and status APIs exist. Upload requires trusted storage and scanning. | [Contracts](styla_seller_api_endpoints.md#settings)
`app/seller/products/page.js` | Product listing | FRONTEND_VERIFICATION_REQUIRED | List own offers with server filters. Do not substitute the public catalog. | [Contracts](styla_seller_api_endpoints.md#products)
`app/seller/products/add/page.js` | Add product or offer | PARTIALLY_IMPLEMENTED | Select master product and variant IDs, create an offer, add prices and submit. No seller master creation or generic product upload. | [Contracts](styla_seller_api_endpoints.md#productsadd)
`app/seller/products/[id]/page.js` | Product details | FRONTEND_VERIFICATION_REQUIRED | Load offer ID and master separately. | [Contracts](styla_seller_api_endpoints.md#productsid)
`app/seller/products/[id]/page.js` | Product and offer editing | PARTIALLY_IMPLEMENTED | Edit permitted offer and pricing fields. Approval does not automatically publish. | [Contracts](styla_seller_api_endpoints.md#productsid)
`app/seller/products/add/page.js` | Categories and variants | PARTIALLY_IMPLEMENTED | Use master variants and public category reads. Taxonomy writes require separate admin privileges. | [Contracts](styla_seller_api_endpoints.md#productsadd)
`app/seller/inventory/page.js` | Inventory management | FRONTEND_VERIFICATION_REQUIRED | Offer stock, availability, movements and reservations. Respect reservation limits. | [Contracts](styla_seller_api_endpoints.md#inventory)
`app/seller/inventory/page.js` | Warehouse management | PARTIALLY_IMPLEMENTED | Warehouse CRUD and pickup or return defaults. Document capability is policy blocked. | [Contracts](styla_seller_api_endpoints.md#inventory)
`app/seller/orders/page.js` | Order listing | IMPLEMENTED_FEATURE_GATED | Seller suborders only. Bind suborder_id. | [Contracts](styla_seller_api_endpoints.md#orders)
`app/seller/orders/[id]/page.js` | Order details | IMPLEMENTED_FEATURE_GATED | Use suborder detail and items, never parent order IDs. | [Contracts](styla_seller_api_endpoints.md#ordersid)
`app/seller/orders/[id]/page.js` | Order status and history | IMPLEMENTED_FEATURE_GATED | Read history and allowed_actions. Cancel only eligible unpaid pending suborders. Use shipments for fulfillment. | [Contracts](styla_seller_api_endpoints.md#ordersid)
`app/seller/returns/page.js` | Return management | IMPLEMENTED_FEATURE_GATED | List, detail, items, history and tracking. Seller decisions and exchanges unavailable. | [Contracts](styla_seller_api_endpoints.md#returns)
`app/seller/reviews/page.js` | Ratings and reviews | IMPLEMENTED_FEATURE_GATED | Published reviews, summary and filters. Images have separate rollout requirements. | [Contracts](styla_seller_api_endpoints.md#reviews)
`app/seller/reviews/page.js` | Seller replies | IMPLEMENTED_FEATURE_GATED | POST creates and PATCH revises. Never imply publication to buyers. | [Contracts](styla_seller_api_endpoints.md#reviews)
`app/seller/analytics/page.js` | Sales analytics | IMPLEMENTED_FEATURE_GATED | Sales and top products. Group currencies separately. | [Contracts](styla_seller_api_endpoints.md#analytics)
`app/seller/analytics/page.js` | Order analytics | IMPLEMENTED_FEATURE_GATED | Order activity over selected period. Exclude unsupported traffic metrics. | [Contracts](styla_seller_api_endpoints.md#analytics)
`app/seller/analytics/page.js` | Return analytics | IMPLEMENTED_FEATURE_GATED | Requires both orders and returns gates. | [Contracts](styla_seller_api_endpoints.md#analytics)
`app/seller/store/page.js` | Store profile | FRONTEND_VERIFICATION_REQUIRED | Owner reads and patches store-profile. Public slug reads have different visibility. | [Contracts](styla_seller_api_endpoints.md#store)
`app/seller/settings/page.js` | Seller settings | PARTIALLY_IMPLEMENTED | Use account profile, vendor me, store profile and preference allowlists. No generic settings write. | [Contracts](styla_seller_api_endpoints.md#settings)
`app/seller/settings/page.js` | Notification preferences | FRONTEND_VERIFICATION_REQUIRED | Persist supported category and channel pairs. Saving a preference does not guarantee delivery. | [Contracts](styla_seller_api_endpoints.md#settings)
`app/seller/customers/page.js` | Seller customers | IMPLEMENTED_FEATURE_GATED | Customer list and detail exist. Use the returned seller-scoped opaque key. | [Contracts](styla_seller_api_endpoints.md#customers)
`app/seller/customers/page.js` | Purchase history | IMPLEMENTED_FEATURE_GATED | Open customer orders and navigate by seller suborder. | [Contracts](styla_seller_api_endpoints.md#customers)
`app/seller/analytics/page.js` | Customer statistics | IMPLEMENTED_FEATURE_GATED | Customer analytics includes new and repeat buyers. Detail statistics remain seller scoped. | [Contracts](styla_seller_api_endpoints.md#analytics)
`app/seller/shipping/page.js` | Shipping and fulfillment | IMPLEMENTED_FEATURE_GATED | Create shipments, assign tracking, ready, transition and cancel when allowed. Carrier delivery proof remains separate. | [Contracts](styla_seller_api_endpoints.md#shipping)
`File unconfirmed` | Discounts and coupons | IMPLEMENTED_FEATURE_GATED | Vendor funded coupons, summary and usage within supported scope. | [Contracts](styla_seller_api_endpoints.md#coupons)
`app/seller/settings/page.js` | Profile picture | IMPLEMENTED_NOT_DEPLOYED | Vendor capability read exists. Account upload, delete and stream routes absent in Docker. | [Contracts](styla_seller_api_endpoints.md#settings)
`app/seller/store/page.js` | Logo and banner | IMPLEMENTED_NOT_DEPLOYED | Slots, uploads, removals and content delivery require newer image and storage. | [Contracts](styla_seller_api_endpoints.md#store)
`app/seller/earnings/page.js` | Earnings | GENUINELY_MISSING | No ledger, deductions, available or pending balances. | Unavailable
`app/seller/earnings/page.js` | Commission | PARTIALLY_IMPLEMENTED | Read configured rate where returned. No calculation or transaction breakdown. | [Contracts](styla_seller_api_endpoints.md#settings)
`app/seller/payouts/page.js` | Settlements | GENUINELY_MISSING | No settlement batches, history or reconciliation. | Unavailable
`app/seller/payouts/page.js` | Payouts | GENUINELY_MISSING | No transfer history, payout state or UTR. | Unavailable
`File unconfirmed` | Invoices | PARTIALLY_IMPLEMENTED | Gated draft PDF and items. Legal issuance unavailable. | [Contracts](styla_seller_api_endpoints.md#invoices)

## Admin

Page from PDF | Requirement | Primary classification | Integration decision | Operation group
---|---|---|---|---
`app/admin/dashboard/page.js` | Dashboard | GENUINELY_MISSING | No consolidated KPI endpoint. PDF also suggests app/admin/page.js. | Unavailable
`app/admin/dashboard/page.js` | Platform analytics | GENUINELY_MISSING | No platform sales series, traffic attribution, visits or conversion. | Unavailable
`app/admin/tenants/page.js` | Tenant management | FRONTEND_VERIFICATION_REQUIRED | Create and list tenants. Use app/admin/tenants/[id]/page.js for detail, updates and domains. Domain operations are in the tenant detail group. | [Contracts](styla_super_admin_api_endpoints.md#tenants)
`app/admin/tenants/[id]/settings/page.js` | Tenant settings | FRONTEND_VERIFICATION_REQUIRED | Use settings serializer for configured branding, currency and modules. Respect tenant scope. | [Contracts](styla_super_admin_api_endpoints.md#tenantsidsettings)
`app/admin/vendors/page.js` | Vendor management | FRONTEND_VERIFICATION_REQUIRED | Directory, search and status filters exist. | [Contracts](styla_super_admin_api_endpoints.md#vendors)
`app/admin/vendors/[id]/page.js` | Vendor details | PERMISSION_BLOCKED | Profile and progress exist. History and members require unseeded permissions. | [Contracts](styla_super_admin_api_endpoints.md#vendorsid)
`app/admin/vendors/[id]/page.js` | Vendor KYC | PARTIALLY_IMPLEMENTED | Review workflow, sensitive fields and document actions have distinct grants and evidence prerequisites. | [Contracts](styla_super_admin_api_endpoints.md#vendorsid)
`app/admin/vendors/page.js` | Activation and suspension | FRONTEND_VERIFICATION_REQUIRED | Call activate, suspend or reactivate only after eligibility checks. | [Contracts](styla_super_admin_api_endpoints.md#vendors)
`app/admin/customers/page.js` | Customer management | GENUINELY_MISSING | No global customer search, list or lifecycle API. Staff accounts have separate scope. | Unavailable
`app/admin/customers/[id]/page.js` | Customer details | GENUINELY_MISSING | No global customer profile or customer-specific admin purchase history. | Unavailable
`app/admin/permissions/page.js` | Roles and permissions | FRONTEND_VERIFICATION_REQUIRED | Roles, permission list, assignments and effective permissions. | [Contracts](styla_super_admin_api_endpoints.md#permissions)
`File unconfirmed` | Staff management | FRONTEND_VERIFICATION_REQUIRED | Staff list, create, detail, patch and deactivate. | [Contracts](styla_super_admin_api_endpoints.md#staff)
`app/admin/products/page.js` | Product management | FRONTEND_VERIFICATION_REQUIRED | Separate catalog master CRUD, images, variants and pricing exist. PDF describes only offer moderation wired. | [Contracts](styla_super_admin_api_endpoints.md#products)
`app/admin/products/page.js` | Offer moderation | FRONTEND_VERIFICATION_REQUIRED | Pending queue, history, approve, reject, suspend and unsuspend. | [Contracts](styla_super_admin_api_endpoints.md#products)
`app/admin/products/page.js` | Category management | FRONTEND_VERIFICATION_REQUIRED | Catalog categories, attributes, options and configuration. | [Contracts](styla_super_admin_api_endpoints.md#products)
`app/admin/products/page.js` | Brand management | FRONTEND_VERIFICATION_REQUIRED | Catalog brand CRUD with category management grant. | [Contracts](styla_super_admin_api_endpoints.md#products)
`app/admin/inventory/page.js` | Inventory management | FRONTEND_VERIFICATION_REQUIRED | Admin offer inventory and separate legacy stock. Reservations are read-only. | [Contracts](styla_super_admin_api_endpoints.md#inventory)
`app/admin/vendors/[id]/page.js` | Warehouse management | PARTIALLY_IMPLEMENTED | Vendor warehouse inspection and decisions. No general admin CRUD replacement. | [Contracts](styla_super_admin_api_endpoints.md#vendorsid)
`File unconfirmed` | Orders | FRONTEND_VERIFICATION_REQUIRED | Marketplace parents and suborders have separate lists. Legacy orders have separate IDs. | [Contracts](styla_super_admin_api_endpoints.md#orders)
`app/admin/orders/[id]/page.js` | Order details | FRONTEND_VERIFICATION_REQUIRED | Parent and suborder details, suborder history, transitions and cancellations. | [Contracts](styla_super_admin_api_endpoints.md#ordersid)
`File unconfirmed` | Payments | FRONTEND_VERIFICATION_REQUIRED | Marketplace customer transactions and attempts. Online execution disabled. | [Contracts](styla_super_admin_api_endpoints.md#payments)
`File unconfirmed` | Payment reconciliation | FRONTEND_VERIFICATION_REQUIRED | Explicit reconciliation grant. Separate COD and legacy flows. | [Contracts](styla_super_admin_api_endpoints.md#payments)
`app/admin/shipping/page.js` | Shipping | FRONTEND_VERIFICATION_REQUIRED | Marketplace shipments and configuration use different permissions. | [Contracts](styla_super_admin_api_endpoints.md#shipping)
`app/admin/shipping/methods/page.js` | Shipping methods | FRONTEND_VERIFICATION_REQUIRED | Methods and activation lifecycle. | [Contracts](styla_super_admin_api_endpoints.md#shippingmethods)
`app/admin/shipping/zones/page.js` | Shipping zones | FRONTEND_VERIFICATION_REQUIRED | Zones and separate app/admin/shipping/zone-rules/page.js rule editor. | [Contracts](styla_super_admin_api_endpoints.md#shippingzones)
`File unconfirmed` | Shipping rates | FRONTEND_VERIFICATION_REQUIRED | Rate CRUD subset and activation actions. | [Contracts](styla_super_admin_api_endpoints.md#shippingrates)
`app/admin/coupons/page.js` | Coupons and promotions | PARTIALLY_IMPLEMENTED | Create, update, activate, deactivate and monitor redemptions. Customer preview is separate. No unrestricted reset. | [Contracts](styla_super_admin_api_endpoints.md#coupons)
`app/admin/banners/page.js` | Banners | GENUINELY_MISSING | No platform campaign banner CRUD. Tenant logo and seller branding have other scopes. | Unavailable
`app/admin/reviews/page.js` | Reviews and moderation | IMPLEMENTED_FEATURE_GATED | Review queue and reasoned approve, reject, hide and restore actions. | [Contracts](styla_super_admin_api_endpoints.md#reviews)
`app/admin/support/page.js` | Support tickets | GENUINELY_MISSING | No ticket queue or status workflow. | Unavailable
`app/admin/disputes/page.js` | Disputes | GENUINELY_MISSING | No general dispute resolution. COD dispute recording is narrower. | Unavailable
`app/admin/returns/page.js` | Returns | PARTIALLY_IMPLEMENTED | Review, approve, reject, reverse pickups, inspection and evidence. No complete exchange flow. | [Contracts](styla_super_admin_api_endpoints.md#returns)
`File unconfirmed` | Refunds | IMPLEMENTED_FEATURE_GATED | Legacy requests and decisions exist. Execution gated. Return approval alone does not transfer funds. | [Contracts](styla_super_admin_api_endpoints.md#refunds)
`app/admin/invoices/page.js` | Invoices | PARTIALLY_IMPLEMENTED | Prepare and download draft PDFs. No authorized legal issuance. | [Contracts](styla_super_admin_api_endpoints.md#invoices)
`app/admin/reports/page.js` | Reports and exports | GENUINELY_MISSING | No consolidated reporting or export jobs. RBAC definitions alone do not provide routes. | Unavailable
`app/admin/commissions/page.js` | Commission management | PARTIALLY_IMPLEMENTED | Use vendor records only where commission_rate is returned. No rate editor or transaction history. | [Contracts](styla_super_admin_api_endpoints.md#vendors)
`app/admin/commissions/page.js` | Financial ledger | GENUINELY_MISSING | No journal, adjustments, deduction breakdown or seller liabilities. | Unavailable
`app/admin/payouts/page.js` | Settlements | GENUINELY_MISSING | No settlement processing or reconciliation. | Unavailable
`app/admin/payouts/page.js` | Payout management | GENUINELY_MISSING | Keep placeholder unavailable. No transfers, UTR or payout processing. | Unavailable
`File unconfirmed` | Platform settings | PARTIALLY_IMPLEMENTED | Store profile and configuration plus tenant settings. No universal runtime flag editor. | [Contracts](styla_super_admin_api_endpoints.md#settings)

## Additional PDF decisions

Use [tenant detail](styla_super_admin_api_endpoints.md#tenantsid) for domains and [zone rules](styla_super_admin_api_endpoints.md#shippingzone-rules) for zone matching. The commission page consumes vendor data. Keep unavailable controls hidden. Support and disputes have no general workflow. Visitor attribution and conversion data are GENUINELY_MISSING. Exchange handling and legal invoice issuance are POLICY_BLOCKED. Seller review media uploads are outside seller scope. Customer media requires a newer deployment, approved quota and secure storage.
