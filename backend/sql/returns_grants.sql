-- Marketplace Returns Customer & Reviewer Least-Privilege Role Grants
-- REVIEW ONLY, after orders.0006. Never apply to permanent databases here.
-- Separate non-owner connections by operation. No BYPASSRLS or inherited
-- broad grants. Tenant scoping remains mandatory in the services.
-- Assumes separately reviewed identity, membership, RBAC, shipment, warehouse
-- and order snapshot reads. Customer creation also locks its account row.
-- Review upstream SELECT FOR UPDATE / FOR SHARE rights before routing calls.
-- No financial, inventory, invoice, payment or storage credentials are granted.

GRANT SELECT ON public.orders_returnreason, public.orders_returnrequest,
    public.orders_returnitem, public.orders_returnstatushistory
    TO return_reader, return_customer, return_reviewer, return_pickup, return_inspector;

GRANT SELECT ON public.orders_reverseshipment
    TO return_reader, return_customer, return_pickup, return_inspector;
GRANT SELECT ON public.orders_returninspection TO return_inspector;
GRANT SELECT ON public.orders_returnrequest, public.orders_returnitem,
    public.orders_returnevidence TO return_evidence_reader, return_evidence_writer;

GRANT INSERT ON public.orders_returnrequest, public.orders_returnitem TO return_customer;
GRANT UPDATE (status, changed_by_id, cancelled_at, updated_at)
    ON public.orders_returnrequest TO return_customer;
GRANT UPDATE (status, changed_by_id, reviewer_id, approved_at, rejected_at,
              rejection_reason, updated_at) ON public.orders_returnrequest TO return_reviewer;
GRANT UPDATE (approved_quantity) ON public.orders_returnitem TO return_reviewer;

GRANT INSERT ON public.orders_reverseshipment TO return_pickup;
GRANT UPDATE (status, tracking_number, picked_up_at, received_at, failed_at, failure_reason, updated_at)
    ON public.orders_reverseshipment TO return_pickup;
GRANT UPDATE (status, changed_by_id, updated_at) ON public.orders_returnrequest
    TO return_pickup, return_inspector;
GRANT INSERT ON public.orders_returninspection TO return_inspector;
GRANT INSERT ON public.orders_returnevidence TO return_evidence_writer;

-- PostgreSQL locking reads require UPDATE privilege on at least one column.
-- 0006 rejects standalone timestamp updates and changes to inspected lines.
GRANT UPDATE (updated_at) ON public.orders_returnrequest TO return_evidence_writer;
GRANT UPDATE (updated_at) ON public.orders_returnitem TO return_inspector;

-- Invoker-rights trigger ret_history inserts during request transitions.
-- ret_keep rejects direct inserts. History must stay append-only.
GRANT INSERT ON public.orders_returnstatushistory
    TO return_customer, return_reviewer, return_pickup, return_inspector;
-- Request checks read pickup attempts and final inspections when applicable.
GRANT SELECT ON public.orders_reverseshipment TO return_reviewer;
-- The evidence upload and download roles must never be routed to vendor endpoints.
