-- ============================================================================
-- MindManthan MV-1F.11A — Marketplace Orders Least-Privilege Grants
-- STATUS: REVIEW ONLY — DO NOT EXECUTE AGAINST ecom_db OR PERMANENT ecom_audit
-- ============================================================================
-- Requires orders.0002_marketplace_orders and checkout.0001_marketplace_checkout.
--
-- IMPORTANT SECURITY NOTES:
-- 1. Table grants do NOT provide row-level customer or vendor tenant isolation;
--    services MUST enforce customer=request.user / vendor_id=membership.vendor_id.
-- 2. marketplace_checkout_runtime MUST NOT receive order conversion rights or
--    UPDATE(status) to 'CONVERTED' on checkout_marketplacecheckoutsession.
-- 3. All MV-1F.11A triggers (ord_parent_marketplace_guard, ord_suborder_guard,
--    ord_suborder_history_guard, ord_item_marketplace_guard,
--    ord_address_marketplace_guard, ord_history_marketplace_guard) MUST remain
--    enabled with PUBLIC EXECUTE revoked.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- A. Marketplace Order Conversion Role (marketplace_order_converter)
-- ----------------------------------------------------------------------------
-- Parent Order creation & controlled checkout session transition to CONVERTED.
GRANT SELECT, INSERT ON public.orders_order TO marketplace_order_converter;
GRANT SELECT, INSERT ON public.orders_vendorsuborder TO marketplace_order_converter;
GRANT SELECT, INSERT ON public.orders_vendorsuborderstatushistory TO marketplace_order_converter;
GRANT SELECT, INSERT ON public.orders_orderitem TO marketplace_order_converter;
GRANT SELECT, INSERT ON public.orders_orderaddress TO marketplace_order_converter;
GRANT SELECT, INSERT ON public.orders_orderstatushistory TO marketplace_order_converter;

-- Read-only checkout & inventory snapshots for conversion verification.
GRANT SELECT ON
    public.checkout_marketplacecheckoutsession,
    public.checkout_marketplacecheckoutfulfillmentgroup,
    public.checkout_marketplacecheckoutitem,
    public.cart_cart,
    public.cart_cartitem
TO marketplace_order_converter;
GRANT UPDATE (status, updated_at)
    ON public.checkout_marketplacecheckoutsession TO marketplace_order_converter;
GRANT UPDATE (status, updated_at)
    ON public.cart_cart TO marketplace_order_converter;
GRANT SELECT (id, inventory_id, quantity, status, expires_at, reference_type, reference_id)
    ON public.inventory_stockreservation TO marketplace_order_converter;
GRANT SELECT (id, offer_id, warehouse_id, quantity, reserved_quantity, track_inventory, is_active)
    ON public.inventory_inventory TO marketplace_order_converter;
GRANT SELECT (id, vendor_id, product_id, variant_id)
    ON public.catalog_vendoroffer TO marketplace_order_converter;
GRANT SELECT (id, vendor_id, state)
    ON public.warehouses_warehouse TO marketplace_order_converter;

-- Explicitly NO UPDATE/DELETE on orders_orderitem, orders_orderaddress,
-- orders_orderstatushistory, orders_vendorsuborderstatushistory, or django_migrations.
-- Explicitly NO TRUNCATE or DDL.

-- ----------------------------------------------------------------------------
-- B. Future Marketplace Order Lifecycle Role (marketplace_order_lifecycle)
-- ----------------------------------------------------------------------------
GRANT SELECT ON
    public.orders_order,
    public.orders_vendorsuborder,
    public.orders_vendorsuborderstatushistory,
    public.orders_orderitem,
    public.orders_orderaddress,
    public.orders_orderstatushistory
TO marketplace_order_lifecycle;
GRANT UPDATE (
    status, confirmed_at, cancelled_at, delivered_at,
    cancellation_reason, payment_expires_at, updated_at
) ON public.orders_order TO marketplace_order_lifecycle;
GRANT UPDATE (
    status, confirmed_at, shipped_at, delivered_at,
    cancelled_at, cancellation_reason, updated_at
) ON public.orders_vendorsuborder TO marketplace_order_lifecycle;
GRANT INSERT ON public.orders_orderstatushistory TO marketplace_order_lifecycle;
GRANT INSERT ON public.orders_vendorsuborderstatushistory TO marketplace_order_lifecycle;

-- Explicitly NO DELETE, NO financial snapshot UPDATE, and NO payment_status UPDATE
-- (payment_status remains restricted to payments role/service).
--
-- MV-1F.11C NOTE:
-- - orders.0003_converted_session_integrity adds deferred constraint trigger
--   mco_session_converted_order_chk on checkout_marketplacecheckoutsession:
--   setting status='CONVERTED' without a matching MARKETPLACE Order, SubOrders,
--   and OrderItems fails at COMMIT (SQLSTATE 23514).
-- - API read queries require SELECT only; application services enforce customer
--   ownership, vendor OWNER membership, and admin orders.marketplace.* /
--   orders.suborder.* permissions (grants alone do NOT enforce tenant isolation).
-- - Connection routing: convert_checkout_to_order() uses marketplace_order_converter;
--   lifecycle/cancel/expiry use marketplace_order_lifecycle; payment checks require
--   read-only SELECT on payments_payment / payments_paymentattempt / payments_refund.
GRANT SELECT (id, order_id, status, captured_amount, reconciliation_required, gateway_order_state)
    ON public.payments_payment TO marketplace_order_lifecycle;
GRANT SELECT (id, payment_id, status)
    ON public.payments_paymentattempt TO marketplace_order_lifecycle;
GRANT SELECT (id, payment_id)
    ON public.payments_refund TO marketplace_order_lifecycle;
