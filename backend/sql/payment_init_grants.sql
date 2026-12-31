-- ============================================================================
-- MindManthan MV-1F.12A — Marketplace Payment Initialization Least-Privilege Grants
-- STATUS: REVIEW ONLY — DO NOT EXECUTE AGAINST ecom_db OR PERMANENT ecom_audit
-- ============================================================================
-- Requires payments.0001_initial, orders.0002_marketplace_orders,
-- orders.0003_converted_session_integrity, checkout.0001_marketplace_checkout,
-- and inventory.0003_vendor_offer_inventory.
--
-- IMPORTANT SECURITY NOTES:
-- 1. Table grants do NOT provide row-level customer or tenant isolation;
--    application services MUST enforce customer=actor / order_scope='MARKETPLACE'.
-- 2. MV-1F.12A grants initialization & gateway-order-creation privileges ONLY.
--    Explicitly NO payment capture, NO orders_order.payment_status UPDATE,
--    NO order/suborder confirmation, NO inventory consumption, NO refund writes,
--    NO DELETE, NO TRUNCATE, and NO DDL.
-- 3. Connection routing: initiate_marketplace_online_payment() runs Stage A and
--    Stage C in short atomic transactions under marketplace_payment_init, with
--    Stage B HTTP strictly outside transactions.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Marketplace Payment Initialization Role (marketplace_payment_init)
-- ----------------------------------------------------------------------------
GRANT SELECT, INSERT ON public.payments_payment TO marketplace_payment_init;
GRANT UPDATE (
    gateway_receipt,
    gateway_order_id,
    gateway_order_state,
    reconciliation_required,
    reconciliation_reason,
    updated_at
) ON public.payments_payment TO marketplace_payment_init;

-- Read-only eligibility & row-lock checks (SELECT FOR UPDATE requires UPDATE on a
-- locked column only where PostgreSQL enforces it; prefer dedicated read-lock
-- review before deployment).
GRANT SELECT ON
    public.payments_paymentattempt,
    public.payments_refund
TO marketplace_payment_init;
GRANT SELECT (
    id, customer_id, order_scope, checkout_session_id, status, payment_status,
    payment_method, payment_expires_at, currency, grand_total
) ON public.orders_order TO marketplace_payment_init;
GRANT SELECT (id, status) ON public.checkout_marketplacecheckoutsession TO marketplace_payment_init;
GRANT SELECT (id, order_id, vendor_id, warehouse_id, status)
    ON public.orders_vendorsuborder TO marketplace_payment_init;
GRANT SELECT (id, order_id, suborder_id, offer_id, stock_reservation_id, quantity)
    ON public.orders_orderitem TO marketplace_payment_init;
GRANT SELECT (id, offer_id, warehouse_id, track_inventory, is_active)
    ON public.inventory_inventory TO marketplace_payment_init;
GRANT SELECT (id, inventory_id, quantity, status, expires_at, reference_type, reference_id)
    ON public.inventory_stockreservation TO marketplace_payment_init;
GRANT SELECT (id, is_active, status, is_superuser, locked_until, created_at)
    ON public.accounts_user TO marketplace_payment_init;
GRANT SELECT (id, user_id, vendor_id, role, revoked_at)
    ON public.vendors_vendormembership TO marketplace_payment_init;

-- Explicitly NO UPDATE/DELETE on orders_*, inventory_*, checkout_*, payments_refund,
-- payments_paymentattempt, payments_paymentwebhookevent, or django_migrations.
