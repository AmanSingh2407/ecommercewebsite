-- ============================================================================
-- MindManthan MV-1F.9B — Marketplace Cart & Wishlist Least-Privilege Grants
-- STATUS: REVIEW ONLY — DO NOT EXECUTE AGAINST ecom_db OR PERMANENT ecom_audit
-- ============================================================================
-- Requires cart.0003_marketplace_cart_wishlist, catalog.0007..0010, and
-- inventory.0003_vendor_offer_inventory applied first.
-- Table grants do NOT replace application-layer customer ownership checks.
-- ============================================================================

-- Customer/guest cart & wishlist runtime service role (marketplace_cart_runtime)
GRANT SELECT, INSERT, UPDATE ON public.cart_cart TO marketplace_cart_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.cart_cartitem TO marketplace_cart_runtime;
GRANT SELECT, INSERT, UPDATE ON public.cart_wishlist TO marketplace_cart_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.cart_wishlistitem TO marketplace_cart_runtime;

-- Strictly read-only catalog/offer/pricing/availability lookups (zero writes!).
GRANT SELECT ON
    public.catalog_product,
    public.catalog_productvariant,
    public.catalog_brand,
    public.catalog_category,
    public.catalog_taxrate,
    public.store_storeconfig,
    public.catalog_vendoroffer,
    public.catalog_vendorofferreview,
    public.catalog_vendorofferevent,
    public.catalog_vendorofferprice,
    public.catalog_vendorofferbulkpricetier
TO marketplace_cart_runtime;
GRANT SELECT (id, store_name, slug, status) ON public.vendors_vendor TO marketplace_cart_runtime;
GRANT SELECT (id, vendor_id, user_id, role, revoked_at)
    ON public.vendors_vendormembership TO marketplace_cart_runtime;
GRANT SELECT (id, is_active, status, is_superuser, locked_until, created_at)
    ON public.accounts_user TO marketplace_cart_runtime;
GRANT SELECT (id, effective_at) ON public.vendors_selleragreement TO marketplace_cart_runtime;
GRANT SELECT (id, membership_id, agreement_id)
    ON public.vendors_selleragreementacceptance TO marketplace_cart_runtime;
GRANT SELECT (id, vendor_id, state, identity_check, revision, valid_until)
    ON public.vendors_vendorkyc TO marketplace_cart_runtime;
GRANT SELECT (id, kyc_id, kind, state) ON public.vendors_vendordocument TO marketplace_cart_runtime;
GRANT SELECT (id, kyc_id, state) ON public.vendors_vendorbankaccount TO marketplace_cart_runtime;
GRANT SELECT (id, vendor_id, state, pickup, returns)
    ON public.warehouses_warehouse TO marketplace_cart_runtime;
GRANT SELECT (id, offer_id, warehouse_id, quantity, reserved_quantity, track_inventory, is_active)
    ON public.inventory_inventory TO marketplace_cart_runtime;
GRANT SELECT (inventory_id, quantity, status, expires_at)
    ON public.inventory_stockreservation TO marketplace_cart_runtime;
-- Explicitly NO INSERT/UPDATE/DELETE on inventory_*, catalog_*, vendors_*, or warehouses_*.
