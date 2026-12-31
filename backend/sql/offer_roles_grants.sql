-- ============================================================================
-- MindManthan MV-1F.7F — Least-Privilege Role Provisioning Template
-- STATUS: REVIEW ONLY — DO NOT EXECUTE AGAINST ecom_db OR PERMANENT ecom_audit
-- ============================================================================
-- Apply only in an approved environment AFTER catalog migrations 0007..0010
-- have been applied by ecom_schema_owner and AFTER roles exist with NOSUPERUSER
-- NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS.
-- ============================================================================

-- 1. Seller offer & pricing role (offer_writer)
GRANT SELECT ON
    public.catalog_product,
    public.catalog_productvariant,
    public.catalog_brand,
    public.catalog_category,
    public.catalog_taxrate,
    public.store_storeconfig,
    public.vendors_vendor,
    public.vendors_vendormembership,
    public.vendors_selleragreementacceptance
TO offer_writer;

GRANT SELECT (id, is_active, status, is_superuser, locked_until, created_at)
    ON public.accounts_user TO offer_writer;
GRANT SELECT (id, effective_at)
    ON public.vendors_selleragreement TO offer_writer;
GRANT SELECT (id, vendor_id, state, identity_check, revision, valid_until)
    ON public.vendors_vendorkyc TO offer_writer;
GRANT SELECT (id, kyc_id, kind, state)
    ON public.vendors_vendordocument TO offer_writer;
GRANT SELECT (id, kyc_id, state)
    ON public.vendors_vendorbankaccount TO offer_writer;
GRANT SELECT (id, vendor_id, state, pickup, returns)
    ON public.warehouses_warehouse TO offer_writer;

-- Offer identity & review history: no UPDATE/DELETE on offer or event; no UPDATE on review.
GRANT SELECT, INSERT ON
    public.catalog_vendoroffer,
    public.catalog_vendorofferreview
TO offer_writer;
GRANT SELECT ON public.catalog_vendorofferevent TO offer_writer;
GRANT EXECUTE ON FUNCTION public.catalog_seller_event(uuid, bigint, text, uuid) TO offer_writer;

-- Offer pricing: scoped writes on price and bulk tiers; append-only on price history.
GRANT SELECT, INSERT ON public.catalog_vendorofferprice TO offer_writer;
GRANT UPDATE (mrp, selling_price, tax_rate_id, is_tax_inclusive, effective_from, effective_until, is_active, updated_at)
    ON public.catalog_vendorofferprice TO offer_writer;
GRANT SELECT, INSERT ON public.catalog_vendorofferbulkpricetier TO offer_writer;
GRANT UPDATE (is_active, updated_at) ON public.catalog_vendorofferbulkpricetier TO offer_writer;
GRANT SELECT, INSERT ON public.catalog_vendorofferpricehistory TO offer_writer;
-- Explicitly NO UPDATE/DELETE on catalog_vendorofferpricehistory or catalog_vendorofferevent.
-- Explicitly NO EXECUTE on catalog_admin_event.

-- 2. Administrative offer review & moderation role (offer_reviewer)
GRANT SELECT (id, is_active, status, is_superuser, locked_until, created_at)
    ON public.accounts_user TO offer_reviewer;
GRANT SELECT (id, vendor_id, user_id, role, revoked_at)
    ON public.vendors_vendormembership TO offer_reviewer;
GRANT SELECT ON
    public.authorization_role,
    public.authorization_permission,
    public.authorization_rolepermission,
    public.authorization_userroleassignment,
    public.catalog_product,
    public.catalog_productvariant,
    public.catalog_brand,
    public.catalog_category,
    public.catalog_taxrate,
    public.store_storeconfig,
    public.vendors_vendor,
    public.vendors_selleragreementacceptance,
    public.catalog_vendoroffer,
    public.catalog_vendorofferreview,
    public.catalog_vendorofferevent,
    public.catalog_vendorofferprice,
    public.catalog_vendorofferbulkpricetier,
    public.catalog_vendorofferpricehistory
TO offer_reviewer;
GRANT SELECT (id, effective_at) ON public.vendors_selleragreement TO offer_reviewer;
GRANT SELECT (id, vendor_id, state, identity_check, revision, valid_until)
    ON public.vendors_vendorkyc TO offer_reviewer;
GRANT SELECT (id, kyc_id, kind, state) ON public.vendors_vendordocument TO offer_reviewer;
GRANT SELECT (id, kyc_id, state) ON public.vendors_vendorbankaccount TO offer_reviewer;
GRANT SELECT (id, vendor_id, state, pickup, returns) ON public.warehouses_warehouse TO offer_reviewer;

-- Column-scoped review decision updates + 4-argument admin event function ONLY.
GRANT UPDATE (status, reviewed_by_id, reviewed_at, rejection_reason, updated_at)
    ON public.catalog_vendorofferreview TO offer_reviewer;
GRANT EXECUTE ON FUNCTION public.catalog_admin_event(uuid, bigint, text, text) TO offer_reviewer;
-- Explicitly NO INSERT/UPDATE/DELETE on catalog_vendorofferevent or catalog_vendorofferpricehistory.
-- Explicitly NO UPDATE/DELETE on catalog_vendoroffer.
-- Explicitly NO EXECUTE on catalog_seller_event.

-- 3. Read-only customer catalog role (catalog_public_reader)
-- Zero INSERT/UPDATE/DELETE; zero KYC, bank, document, or private contact columns.
GRANT SELECT ON
    public.catalog_product,
    public.catalog_productvariant,
    public.catalog_productimage,
    public.catalog_brand,
    public.catalog_category,
    public.catalog_taxrate,
    public.store_storeconfig,
    public.catalog_vendoroffer,
    public.catalog_vendorofferreview,
    public.catalog_vendorofferevent,
    public.catalog_vendorofferprice,
    public.catalog_vendorofferbulkpricetier
TO catalog_public_reader;
GRANT SELECT (id, store_name, slug, status) ON public.vendors_vendor TO catalog_public_reader;
GRANT SELECT (id, vendor_id, user_id, role, revoked_at)
    ON public.vendors_vendormembership TO catalog_public_reader;
GRANT SELECT (id, is_active, status, is_superuser, locked_until, created_at)
    ON public.accounts_user TO catalog_public_reader;
GRANT SELECT (id, effective_at) ON public.vendors_selleragreement TO catalog_public_reader;
GRANT SELECT (id, membership_id, agreement_id)
    ON public.vendors_selleragreementacceptance TO catalog_public_reader;
GRANT SELECT (id, vendor_id, state, identity_check, revision, valid_until)
    ON public.vendors_vendorkyc TO catalog_public_reader;
GRANT SELECT (id, kyc_id, kind, state) ON public.vendors_vendordocument TO catalog_public_reader;
GRANT SELECT (id, kyc_id, state) ON public.vendors_vendorbankaccount TO catalog_public_reader;
GRANT SELECT (id, vendor_id, state, pickup, returns) ON public.warehouses_warehouse TO catalog_public_reader;
