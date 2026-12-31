-- ============================================================================
-- MindManthan MV-1F.8B — Offer Inventory Least-Privilege Role Provisioning
-- STATUS: REVIEW ONLY — DO NOT EXECUTE AGAINST ecom_db OR PERMANENT ecom_audit
-- ============================================================================
-- IMPORTANT SECURITY LIMITATION:
-- Table/column grants below do NOT provide PostgreSQL row-level tenant
-- isolation. Application-layer ownership checks (IsActiveVendorOwnerForInventory,
-- OfferInventoryAdminPermission, inventory.offer_inventory) remain mandatory
-- until approved PostgreSQL RLS policies and per-role connection routing are
-- provisioned and verified.
-- ============================================================================

-- 1. Authorized vendor offer-inventory service role (offer_inventory_writer)
GRANT SELECT, INSERT ON public.inventory_inventory TO offer_inventory_writer;
GRANT UPDATE (quantity, reserved_quantity, low_stock_threshold, track_inventory, is_active, updated_at)
    ON public.inventory_inventory TO offer_inventory_writer;
-- Append-only ledger: zero UPDATE or DELETE.
GRANT SELECT, INSERT ON public.inventory_stockmovement TO offer_inventory_writer;
-- Read-only reservation visibility for vendor APIs (no reservation mutation).
GRANT SELECT ON public.inventory_stockreservation TO offer_inventory_writer;
-- Non-sensitive warehouse metadata only (no encrypted contact/address columns).
GRANT SELECT (id, vendor_id, state, pickup, returns)
    ON public.warehouses_warehouse TO offer_inventory_writer;
GRANT SELECT (id, vendor_id, product_id, variant_id)
    ON public.catalog_vendoroffer TO offer_inventory_writer;
GRANT SELECT (id, vendor_id, user_id, role, revoked_at)
    ON public.vendors_vendormembership TO offer_inventory_writer;
GRANT SELECT (id, is_active, status, is_superuser, locked_until, created_at)
    ON public.accounts_user TO offer_inventory_writer;

-- 2. Administrative offer-inventory role (offer_inventory_admin)
GRANT SELECT ON public.inventory_inventory TO offer_inventory_admin;
GRANT UPDATE (quantity, reserved_quantity, low_stock_threshold, track_inventory, is_active, updated_at)
    ON public.inventory_inventory TO offer_inventory_admin;
-- Append-only ledger: zero UPDATE or DELETE.
GRANT SELECT, INSERT ON public.inventory_stockmovement TO offer_inventory_admin;
GRANT SELECT ON public.inventory_stockreservation TO offer_inventory_admin;
GRANT SELECT (id, vendor_id, state, pickup, returns)
    ON public.warehouses_warehouse TO offer_inventory_admin;
GRANT SELECT (id, vendor_id, product_id, variant_id)
    ON public.catalog_vendoroffer TO offer_inventory_admin;
GRANT SELECT (id, vendor_id, user_id, role, revoked_at)
    ON public.vendors_vendormembership TO offer_inventory_admin;
GRANT SELECT (id, is_active, status, is_superuser, locked_until, created_at)
    ON public.accounts_user TO offer_inventory_admin;
GRANT SELECT ON
    public.authorization_role,
    public.authorization_permission,
    public.authorization_rolepermission,
    public.authorization_userroleassignment
TO offer_inventory_admin;

-- 3. Internal reservation workflow role (offer_reservation_service)
-- NOT exposed to customer-facing or ordinary vendor API routes.
GRANT SELECT ON public.inventory_inventory TO offer_reservation_service;
GRANT UPDATE (quantity, reserved_quantity, updated_at)
    ON public.inventory_inventory TO offer_reservation_service;
GRANT SELECT, INSERT ON public.inventory_stockmovement TO offer_reservation_service;
GRANT SELECT, INSERT ON public.inventory_stockreservation TO offer_reservation_service;
GRANT UPDATE (status, updated_at)
    ON public.inventory_stockreservation TO offer_reservation_service;
GRANT SELECT (id, vendor_id, state, pickup, returns)
    ON public.warehouses_warehouse TO offer_reservation_service;
GRANT SELECT (id, vendor_id, product_id, variant_id)
    ON public.catalog_vendoroffer TO offer_reservation_service;
GRANT SELECT ON
    public.catalog_vendorofferreview,
    public.catalog_vendorofferevent
TO offer_reservation_service;

-- 4. Read-only customer catalog availability additions (catalog_public_reader)
-- Zero writes; zero access to inventory_stockmovement or warehouse addresses/contacts.
GRANT SELECT (id, offer_id, warehouse_id, quantity, reserved_quantity, track_inventory, is_active)
    ON public.inventory_inventory TO catalog_public_reader;
GRANT SELECT (inventory_id, quantity, status, expires_at)
    ON public.inventory_stockreservation TO catalog_public_reader;
GRANT SELECT (id, vendor_id, state, pickup, returns)
    ON public.warehouses_warehouse TO catalog_public_reader;
