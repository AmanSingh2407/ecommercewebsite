-- ============================================================================
-- MindManthan MV-1F.10B — Marketplace Checkout Least-Privilege Grants
-- STATUS: REVIEW ONLY — DO NOT EXECUTE AGAINST ecom_db OR PERMANENT ecom_audit
-- ============================================================================
-- Requires checkout.0001_marketplace_checkout, cart.0003_marketplace_cart_wishlist,
-- catalog.0007..0010, inventory.0003_vendor_offer_inventory, shipping.0001_initial,
-- vendors.0004_document_review_trigger, and warehouses.0003_manager_review_corrections.
--
-- IMPORTANT SECURITY NOTES:
-- 1. Table grants do NOT provide row-level customer/tenant isolation; application
--    services MUST enforce customer=request.user on every query and mutation.
-- 2. Customers NEVER receive direct inventory mutation privileges; reservation
--    creation/release executes strictly inside checkout service transactions under
--    a dedicated backend connection role (marketplace_checkout_runtime).
-- 3. Snapshot immutability triggers (mco_session_guard, mco_group_guard,
--    mco_item_guard) MUST remain enabled and owned by ecom_schema_owner with
--    PUBLIC EXECUTE revoked.
-- 4. Before production rollout, schedule expire_due_marketplace_checkouts() under
--    the separate internal role (marketplace_checkout_expiry_worker).
-- ============================================================================

-- ----------------------------------------------------------------------------
-- A. Marketplace Checkout Backend Runtime Role (marketplace_checkout_runtime)
-- ----------------------------------------------------------------------------
-- Checkout session tables: NO DELETE, NO TRUNCATE, NO DDL.
-- Session updates cover lifecycle transitions and OPEN->RESERVED snapshot refresh
-- (mco_session_guard strictly blocks modifying any financial/address/fingerprint
-- column once status leaves OPEN).
GRANT SELECT, INSERT ON public.checkout_marketplacecheckoutsession TO marketplace_checkout_runtime;
GRANT UPDATE (
    status,
    expires_at,
    mrp_total,
    subtotal,
    tax_total,
    discount_total,
    coupon_discount_total,
    shipping_charge,
    shipping_discount,
    shipping_tax,
    cod_fee,
    cod_tax,
    grand_total,
    cart_fingerprint,
    request_fingerprint,
    shipping_address_snapshot,
    billing_address_snapshot,
    updated_at
) ON public.checkout_marketplacecheckoutsession TO marketplace_checkout_runtime;

-- Groups and items are INSERT-only after creation (mco_group_guard/mco_item_guard block
-- UPDATE/DELETE once session leaves OPEN).
GRANT SELECT, INSERT ON public.checkout_marketplacecheckoutfulfillmentgroup TO marketplace_checkout_runtime;
GRANT SELECT, INSERT ON public.checkout_marketplacecheckoutitem TO marketplace_checkout_runtime;

-- Controlled stock reservation execution (NO DELETE, NO physical StockMovement writes).
GRANT SELECT (
    id, product_id, variant_id, offer_id, warehouse_id,
    quantity, reserved_quantity, track_inventory, is_active, updated_at
) ON public.inventory_inventory TO marketplace_checkout_runtime;
GRANT UPDATE (reserved_quantity, updated_at) ON public.inventory_inventory TO marketplace_checkout_runtime;
GRANT SELECT, INSERT ON public.inventory_stockreservation TO marketplace_checkout_runtime;
GRANT UPDATE (status, updated_at) ON public.inventory_stockreservation TO marketplace_checkout_runtime;

-- Read-only cart, customer address, catalog, pricing, shipping, vendor & warehouse lookups.
GRANT SELECT ON
    public.cart_cart,
    public.cart_cartitem,
    public.accounts_address,
    public.catalog_product,
    public.catalog_productvariant,
    public.catalog_brand,
    public.catalog_category,
    public.catalog_taxrate,
    public.catalog_vendoroffer,
    public.catalog_vendorofferreview,
    public.catalog_vendorofferevent,
    public.catalog_vendorofferprice,
    public.catalog_vendorofferbulkpricetier,
    public.shipping_shippingzone,
    public.shipping_shippingzonerule,
    public.shipping_shippingmethod,
    public.shipping_shippingrate,
    public.store_storeconfig
TO marketplace_checkout_runtime;

GRANT SELECT (id, store_name, slug, status) ON public.vendors_vendor TO marketplace_checkout_runtime;
GRANT SELECT (id, vendor_id, user_id, role, revoked_at)
    ON public.vendors_vendormembership TO marketplace_checkout_runtime;
GRANT SELECT (id, effective_at) ON public.vendors_selleragreement TO marketplace_checkout_runtime;
GRANT SELECT (id, membership_id, agreement_id)
    ON public.vendors_selleragreementacceptance TO marketplace_checkout_runtime;
GRANT SELECT (id, vendor_id, state, identity_check, revision, valid_until)
    ON public.vendors_vendorkyc TO marketplace_checkout_runtime;
GRANT SELECT (id, kyc_id, kind, state) ON public.vendors_vendordocument TO marketplace_checkout_runtime;
GRANT SELECT (id, kyc_id, state) ON public.vendors_vendorbankaccount TO marketplace_checkout_runtime;
GRANT SELECT (id, vendor_id, state, pickup, returns) ON public.warehouses_warehouse TO marketplace_checkout_runtime;
GRANT SELECT (id, is_active, status, is_superuser, locked_until, created_at)
    ON public.accounts_user TO marketplace_checkout_runtime;

-- Explicitly NO UPDATE/DELETE on cart_*, catalog_*, vendors_*, warehouses_*, shipping_*,
-- inventory_stockmovement, or django_migrations.
-- Explicitly NO privilege to set status='CONVERTED' or consume reservations in MV-1F.10B.

-- ----------------------------------------------------------------------------
-- B. Internal Scheduled Expiry Worker Role (marketplace_checkout_expiry_worker)
-- ----------------------------------------------------------------------------
-- Executes expire_due_marketplace_checkouts() & inv_svc.expire_due_reservations()
-- even when public marketplace feature flags are disabled.
GRANT SELECT ON public.checkout_marketplacecheckoutsession TO marketplace_checkout_expiry_worker;
GRANT UPDATE (status, updated_at)
    ON public.checkout_marketplacecheckoutsession TO marketplace_checkout_expiry_worker;
GRANT SELECT (id, session_id, stock_reservation_id)
    ON public.checkout_marketplacecheckoutitem TO marketplace_checkout_expiry_worker;
GRANT SELECT (id, inventory_id, quantity, status, expires_at)
    ON public.inventory_stockreservation TO marketplace_checkout_expiry_worker;
GRANT UPDATE (status, updated_at)
    ON public.inventory_stockreservation TO marketplace_checkout_expiry_worker;
GRANT SELECT (id, reserved_quantity, updated_at)
    ON public.inventory_inventory TO marketplace_checkout_expiry_worker;
GRANT UPDATE (reserved_quantity, updated_at)
    ON public.inventory_inventory TO marketplace_checkout_expiry_worker;
