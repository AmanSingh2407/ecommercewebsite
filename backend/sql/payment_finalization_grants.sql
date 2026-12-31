-- ============================================================================
-- MindManthan MV-1F.12B — Marketplace Payment Finalization Least-Privilege Grants
-- STATUS: REVIEW ONLY — DO NOT EXECUTE AGAINST ecom_db OR PERMANENT ecom_audit
-- ============================================================================
-- Requires payments.0001_initial, orders.0002_marketplace_orders,
-- orders.0003_converted_session_integrity, checkout.0001_marketplace_checkout,
-- and inventory.0003_vendor_offer_inventory.
--
-- IMPORTANT SECURITY NOTES:
-- 1. Table grants do NOT provide row-level customer/vendor isolation; application
--    services enforce exact ownership, scope, and payments.marketplace.* RBAC.
-- 2. Ordinary order lifecycle roles (marketplace_order_lifecycle) MUST remain
--    unable to mutate orders_order.payment_status or payments_* tables.
-- 3. Explicitly NO DELETE, NO TRUNCATE, and NO DDL.
-- 4. Connection routing: verify_marketplace_payment(), webhook processing, and
--    reconcile_marketplace_payment() execute external HTTP strictly outside DB
--    transactions, then run atomic finalization under marketplace_payment_finalizer.
-- ============================================================================

GRANT SELECT ON
    public.payments_payment,
    public.payments_paymentattempt,
    public.payments_paymentwebhookevent,
    public.payments_refund,
    public.orders_order,
    public.orders_vendorsuborder,
    public.orders_orderitem,
    public.inventory_inventory,
    public.inventory_stockreservation,
    public.checkout_marketplacecheckoutsession
TO marketplace_payment_finalizer;

GRANT UPDATE (
    status, captured_amount, captured_at, gateway_order_id, gateway_order_state,
    reconciliation_required, reconciliation_reason, last_reconciled_at, updated_at
) ON public.payments_payment TO marketplace_payment_finalizer;

GRANT INSERT ON public.payments_paymentattempt TO marketplace_payment_finalizer;
GRANT UPDATE (
    status, observed_amount_minor, observed_currency, signature_verified_at,
    gateway_verified_at, verification_source, authorized_at, captured_at,
    failed_at, is_settlement, reconciliation_required, updated_at
) ON public.payments_paymentattempt TO marketplace_payment_finalizer;

GRANT UPDATE (
    status, payment_id, attempt_id, processing_attempts, processing_started_at,
    next_retry_at, processed_at, error_code, updated_at
) ON public.payments_paymentwebhookevent TO marketplace_payment_finalizer;

-- Atomic order/suborder confirmation & payment_status='PAID'
GRANT UPDATE (status, payment_status, confirmed_at, payment_expires_at, updated_at)
    ON public.orders_order TO marketplace_payment_finalizer;
GRANT UPDATE (status, confirmed_at, updated_at)
    ON public.orders_vendorsuborder TO marketplace_payment_finalizer;
GRANT INSERT ON public.orders_orderstatushistory TO marketplace_payment_finalizer;
GRANT INSERT ON public.orders_vendorsuborderstatushistory TO marketplace_payment_finalizer;

-- Atomic exact reservation consumption & ORDER_FULFILLMENT ledger entry
GRANT UPDATE (quantity, reserved_quantity, updated_at)
    ON public.inventory_inventory TO marketplace_payment_finalizer;
GRANT UPDATE (status, updated_at)
    ON public.inventory_stockreservation TO marketplace_payment_finalizer;
GRANT INSERT ON public.inventory_stockmovement TO marketplace_payment_finalizer;

-- Audit entries & authorization lookups
GRANT INSERT ON public.django_admin_log TO marketplace_payment_finalizer;
GRANT SELECT (id, is_active, status, is_superuser, locked_until, created_at)
    ON public.accounts_user TO marketplace_payment_finalizer;
GRANT SELECT (id, user_id, vendor_id, role, revoked_at)
    ON public.vendors_vendormembership TO marketplace_payment_finalizer;

-- MV-1F.12C NOTE:
-- - Admin payment APIs (/api/v1/admin/payments/marketplace/) reuse SELECT grants
--   above for payments.marketplace.view and marketplace_payment_finalizer for
--   payments.marketplace.reconcile (independent of customer feature flags).
-- - Column grants alone do NOT enforce tenant isolation or specific target
--   status transitions; application services enforce ownership, scope, and RBAC.
