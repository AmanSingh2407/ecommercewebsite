-- Draft Invoice Read & Prepare Least-Privilege Role Grants
-- REVIEW ONLY. Route reads and preparation to distinct non-owner connections.
-- Requires existing identity, vendor membership/status and RBAC read access.
-- No sequence privileges. Tenant isolation is enforced by the scoped services.
GRANT SELECT ON public.orders_invoice, public.orders_invoiceitem
    TO invoice_reader, invoice_preparer;
GRANT SELECT (id, order_number, customer_id, order_scope) ON public.orders_order TO invoice_reader;
GRANT SELECT (id, suborder_number, order_id, vendor_id) ON public.orders_vendorsuborder TO invoice_reader;
GRANT SELECT ON public.orders_order, public.orders_vendorsuborder,
    public.orders_orderitem, public.orders_orderaddress TO invoice_preparer;
GRANT INSERT ON public.orders_invoice, public.orders_invoiceitem TO invoice_preparer;
