# Runtime dependencies

All marketplace switches below were false on the inspected image. Gates are cumulative where specified. A dash means no general rollout gate identified. Endpoint policies, ownership, eligibility and service availability still apply.

Key | Required settings | Consumer
---|---|---
C | MARKETPLACE_PUBLIC_CATALOG_ENABLED | Public catalog and stores
O | C plus MARKETPLACE_CART_ENABLED, MARKETPLACE_CHECKOUT_ENABLED, MARKETPLACE_ORDERS_ENABLED | Seller orders, customers, analytics
F | O plus MARKETPLACE_PAYMENTS_ENABLED, MARKETPLACE_SHIPPING_ENABLED, MARKETPLACE_FULFILLMENT_ENABLED | Seller shipments
P | F plus MARKETPLACE_PROMOTIONS_ENABLED | Seller coupons
R | MARKETPLACE_RETURNS_ENABLED | Seller returns and additional return analytics gate
V | MARKETPLACE_REVIEWS_ENABLED | Review access
M | MARKETPLACE_REVIEW_MODERATION_ENABLED | Moderation writes in addition to V
I | O plus MARKETPLACE_GST_ENABLED and MARKETPLACE_INVOICES_ENABLED | Seller draft invoices
Refund | PAYMENTS_REFUNDS_ENABLED | Refund execution, also subject to workflow and provider constraints
Sensitive prerequisites | VENDOR_CRYPTO_ENABLED and VENDOR_SENSITIVE_WRITES_ENABLED both off | Check encrypted writes, document and bank requirements by action. Registration separately needs VENDOR_DEFAULT_COMMISSION_RATE.

PAYMENTS_ONLINE_ENABLED is off. PAYMENTS_VERIFICATION_ENABLED is on. Verification alone cannot enable online payment. COD remains conditional on checkout eligibility. AV_SCANNER_ENABLED is off. Private storage, scanner, quota and approved policy are required for applicable uploads. No working media infrastructure has been established. Admin marketplace payment reads, admin return handling, shipment administration and coupon administration have independent access checks. Do not enable switches from a browser.

[Deployment comparison](styla_api_integration_status.md)
