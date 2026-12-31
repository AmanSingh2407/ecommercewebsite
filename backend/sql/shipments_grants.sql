-- ============================================================================
-- MindManthan MV-1F.13B — Marketplace Shipments Least-Privilege Grants
-- STATUS: REVIEW ONLY — DO NOT EXECUTE AGAINST ecom_db OR PERMANENT ecom_audit
-- ============================================================================
-- Requires shipping.0002_marketplace_shipments, orders.0002_marketplace_orders,
-- and payments tables.
--
-- IMPORTANT SECURITY NOTES:
-- 1. Table-level grants do NOT enforce vendor or customer tenant isolation;
--    services MUST enforce customer=user, vendor_id=membership.vendor_id, and
--    explicit shipping.shipment.* admin permissions (no superuser bypass).
-- 2. All MV-1F.13B triggers (ship_shipment_guard, ship_item_guard,
--    ship_event_guard) MUST remain enabled with PUBLIC EXECUTE revoked.
-- 3. Inventory balances, StockReservation lineage, Payment status, and refunds
--    MUST NOT be granted to the shipment fulfillment role.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Role: marketplace_shipment_runtime (vendor/admin shipment operations)
-- ----------------------------------------------------------------------------
GRANT SELECT, INSERT ON public.shipping_shipment TO marketplace_shipment_runtime;
GRANT UPDATE (
    status,
    carrier_code,
    awb_number,
    tracking_verified,
    tracking_source,
    tracking_snapshot,
    ready_at,
    picked_up_at,
    shipped_at,
    delivered_at,
    rto_initiated_at,
    rto_delivered_at,
    cancelled_at,
    cancellation_reason,
    updated_at
) ON public.shipping_shipment TO marketplace_shipment_runtime;

GRANT SELECT, INSERT ON public.shipping_shipmentitem TO marketplace_shipment_runtime;
GRANT SELECT, INSERT ON public.shipping_shipmentevent TO marketplace_shipment_runtime;

-- Read-only order, payment, and consumed reservation verification.
GRANT SELECT (id, order_scope, customer_id, status, payment_method, payment_status, currency, grand_total)
    ON public.orders_order TO marketplace_shipment_runtime;
GRANT SELECT (
    id, order_id, vendor_id, warehouse_id, status, shipped_at, delivered_at,
    shipping_method_code, shipping_method_name, carrier_name,
    estimated_min_days, estimated_max_days
) ON public.orders_vendorsuborder TO marketplace_shipment_runtime;
GRANT SELECT (id, order_id, suborder_id, offer_id, quantity, stock_reservation_id)
    ON public.orders_orderitem TO marketplace_shipment_runtime;
GRANT SELECT (id, order_id, status, currency, captured_amount, reconciliation_required)
    ON public.payments_payment TO marketplace_shipment_runtime;
GRANT SELECT (id, inventory_id, quantity, status)
    ON public.inventory_stockreservation TO marketplace_shipment_runtime;
GRANT SELECT (id, offer_id, warehouse_id)
    ON public.inventory_inventory TO marketplace_shipment_runtime;
GRANT SELECT (id, status)
    ON public.vendors_vendor TO marketplace_shipment_runtime;

-- Authorized suborder and parent lifecycle aggregation updates + append-only histories.
GRANT UPDATE (status, confirmed_at, delivered_at, updated_at)
    ON public.orders_order TO marketplace_shipment_runtime;
GRANT UPDATE (status, shipped_at, delivered_at, updated_at)
    ON public.orders_vendorsuborder TO marketplace_shipment_runtime;
GRANT INSERT ON public.orders_orderstatushistory TO marketplace_shipment_runtime;
GRANT INSERT ON public.orders_vendorsuborderstatushistory TO marketplace_shipment_runtime;

-- Explicitly DENIED:
--   - UPDATE on payments_payment (payment status mutation forbidden)
--   - INSERT/UPDATE on inventory_inventory or inventory_stockreservation
--   - INSERT/UPDATE on payments_refund
--   - UPDATE/DELETE on shipping_shipmentitem, shipping_shipmentevent
--   - DELETE, TRUNCATE, DDL on any table
--
-- Connection routing:
--   - Shipment creation/tracking/cancellation use marketplace_shipment_runtime.
--   - Customer read-only tracking endpoints (MV-1F.13C) should use a separate
--     SELECT-only role scoped at the service layer by customer_id.
--
-- MV-1F.13C API Access Notes:
--   - Customer/vendor list filters join public.orders_order (customer_id,
--     order_number) and public.orders_vendorsuborder (vendor_id, warehouse_id).
--   - Admin list endpoints filter by vendor_id / warehouse_id / order_number.
--   - All API filtering executes AFTER tenant scoping; grants alone do NOT
--     provide row-level customer or vendor isolation.
--   - Order detail fulfillment summaries are read-only SELECT aggregations over
--     shipping_shipment / shipping_shipmentitem / orders_orderitem.
--   - No additional write, DELETE, TRUNCATE, DDL, payment, or inventory grants
--     are introduced by MV-1F.13C.
GRANT SELECT (id, order_number)
    ON public.orders_order TO marketplace_shipment_runtime;
GRANT SELECT (id, store_name, slug)
    ON public.vendors_vendor TO marketplace_shipment_runtime;
