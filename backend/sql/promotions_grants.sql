-- ============================================================================
-- MindManthan MV-1F.14A — Marketplace Promotions & Coupons Least-Privilege Grants
-- STATUS: REVIEW ONLY — DO NOT EXECUTE AGAINST ecom_db OR PERMANENT ecom_audit
-- ============================================================================
-- Requires promotions.0001_initial.
--
-- IMPORTANT SECURITY NOTES:
-- 1. Table grants do NOT enforce vendor or customer tenant isolation;
--    services MUST enforce vendor_id=membership.vendor_id, customer=user, and
--    explicit promotions.marketplace.* permissions (no superuser bypass).
-- 2. All MV-1F.14A triggers (promo_coupon_guard, promo_redemption_guard,
--    promo_allocation_guard) MUST remain enabled with PUBLIC EXECUTE revoked.
-- 3. Payment, inventory, order financial snapshots, refunds, and settlements
--    MUST NOT be granted to the promotions role.
-- ============================================================================

GRANT SELECT, INSERT, UPDATE ON public.promotions_coupon TO marketplace_promotions_runtime;
GRANT SELECT, INSERT, DELETE ON public.promotions_coupon_target_products TO marketplace_promotions_runtime;
GRANT SELECT, INSERT, DELETE ON public.promotions_coupon_target_categories TO marketplace_promotions_runtime;

GRANT SELECT, INSERT ON public.promotions_couponredemption TO marketplace_promotions_runtime;
GRANT UPDATE (status, order_id, expires_at, redeemed_at, released_at, release_reason, updated_at)
    ON public.promotions_couponredemption TO marketplace_promotions_runtime;

GRANT SELECT, INSERT ON public.promotions_coupondiscountallocation TO marketplace_promotions_runtime;

-- Read-only catalog/vendor/checkout verification for eligibility evaluation.
GRANT SELECT (id, vendor_id, product_id)
    ON public.catalog_vendoroffer TO marketplace_promotions_runtime;
GRANT SELECT (id, category_id)
    ON public.catalog_product TO marketplace_promotions_runtime;
GRANT SELECT (id, status)
    ON public.vendors_vendor TO marketplace_promotions_runtime;
GRANT SELECT (id, customer_id, currency, status, expires_at)
    ON public.checkout_marketplacecheckoutsession TO marketplace_promotions_runtime;

-- Explicitly DENIED:
--   - UPDATE/DELETE on promotions_coupondiscountallocation
--   - DELETE on promotions_coupon, promotions_couponredemption
--   - Any mutation on payments_*, inventory_*, orders_*
--   - TRUNCATE or DDL on any table
--
-- Connection routing:
--   - Coupon admin/vendor configuration and redemption reservation/expiry use
--     marketplace_promotions_runtime.
--   - Read-only cart coupon previews should use a SELECT-only role.
