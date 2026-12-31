# MV-1F.7A | Shared catalog and seller offer ownership

## Decision and boundary

The user approved **Option B**, shared masters with seller offers, during this phase. The roadmap's decision table left the choice open. The company PDF requires seller-specific listings and moderation but does not prescribe a master-record strategy. See pages 1–4 (seller onboarding, discovery and variants), 5–6 (child orders, seller economics, fulfilment, returns and moderation), 7–9 (lifecycle, data isolation and panels), and 10–12 (acceptance and flows).

Read both D:/ecommerce-platform-audits/COMPANY_REQUIREMENTS_GAP_ANALYSIS.md and MULTI_VENDOR_IMPLEMENTATION_ROADMAP.md. Relevant groups are M01–M02, M04–M09, M12, M14 and M15, especially roadmap phases 0 and 1B. This phase supplies the identity and review foundation only. No AGENTS.md was found in the applicable workspace paths.

|Concern|A · seller-owned products|B · shared master, selected|
|---|---|---|
|Same item sold twice|Separate products, variants, galleries and usually separate pages|One catalog page and target with distinct seller identities|
|SKU and pricing|Product owner scopes SKU and price, global URL identity still needs coordination|Keep global master identifiers. Seller SKU belongs to offer. Future seller prices key by offer and currency|
|Stock|Ownership inherited from product, validate site against owner|Allocate by offer and warehouse, enforce matching vendor before accepting stock|
|Reviews|Separate buyer ratings per seller product|Master-level aggregation is possible. Verified purchase must retain actual offer and seller. Rating policy remains open|
|Cart and order|Product can imply seller while current, order still needs immutable snapshots|Customer must select an offer. Child order item snapshots seller, seller SKU, offer, master, currency and amounts|
|Fees, returns and settlement|Per-owner attribution from frozen child lines|Same child accounting, independently reverse quantities and commissions against purchased offer. Never infer seller from shared master|

## Source changes

|File|Change|
|---|---|
|catalog/models.py|Added review states, latest status projection, VendorOffer and VendorOfferReview|
|catalog/offer_services.py|New private commands and scoped owner query. No routes|
|catalog/migrations/0007_vendor_offers.py|New forward migration with PostgreSQL guards and protected reverse|
|catalog/views.py|Handle protected product deletion with the existing 409 response. Variant deletion message covers downstream references|
|catalog/tests_vendor_offers.py|New PostgreSQL service, constraint, concurrency, compatibility and migration tests|
|tests/test_structure.py|Extended the exact expected model set with both models|
|catalog/MV-1F.7A.md|New completion report|

No existing migration, API registration, environment file, provider, permanent grant or RLS policy was changed.

## Structure before and after

Previously Product was the only merchandising identity and ProductVariant provided optional combinations. Both remain shared. Classification, brand, option validation, images, customer identifiers and legacy price targets remain intact. The migration adds two empty tables. No product obtains an inferred seller.

```mermaid
erDiagram
    Category ||--o{ Product : classifies
    Brand o|--o{ Product : brands
    Product ||--o{ ProductVariant : defines
    Product ||--o{ ProductPrice : legacy_price
    ProductVariant o|--o{ ProductPrice : optional_target
    Vendor ||--o{ VendorOffer : owns
    Product ||--o{ VendorOffer : identifies
    ProductVariant o|--o{ VendorOffer : refines
    VendorOffer ||--o{ VendorOfferReview : submissions
    User ||--o{ VendorOfferReview : submits
    User o|--o{ VendorOfferReview : decides
```

Both tables inherit the existing UUID id, created_at and updated_at conventions from core/models.py:27. VendorOffer.vendor is required and permanent. Product is required and variant is optional for product-level targets. seller_sku is a trimmed uppercase seller-local identifier up to 100 characters, with the existing catalog normalization convention. All relationships use PROTECT. Only the offer holds vendor_id. A change of seller or target requires another identity. Destructive edits and offer deletion are blocked in PostgreSQL.

VendorOfferReview.offer identifies the owned record. revision starts at one and increases for each submission. submitted_by and submitted_at identify the submission. reviewed_by, reviewed_at and rejection_reason describe the decision. A draft has no review rows. Query with with_review_status() to project the latest state using an indexed correlated subquery. A new submission does not overwrite a previous review.

|State|Database representation|Allowed action|
|---|---|---|
|DRAFT|No submission|Eligible owner submits|
|PENDING_REVIEW|One open revision without reviewer, timestamp or reason|Separate authorized reviewer decides|
|APPROVED|Reviewer and time at or after submission, no reason|Immutable history. No automatic publication|
|REJECTED|Reviewer and time plus non-whitespace reason|Immutable history. Resubmission creates another revision|

Suspension is already a vendor restriction. No independent offer suspension, archive, publication or automatic availability field was invented. Existing Product.is_active controls the legacy catalog. The offer table is private by construction in this phase. History records identity and decisions, not snapshots of mutable shared descriptions or future commercial terms. Version those payloads before enabling public edits.

## PostgreSQL verification and integrity

Dependencies are catalog 0006, vendors 0004 and the swappable user model. The existing cat_var_uniq_prod_id key supports offer_variant_product_fk. A variant from another product fails even through raw SQL. The master SKU constraints remain global **within each existing table**, product slug remains globally unique and combinations remain unique per product (catalog/models.py:541–549,688–690,719–726). No barcode field exists. Preserve URLs and global search indexes. Seller SKU uniqueness is independent of the two master namespaces.

The PostgreSQL 16.16 catalog reported two primary keys, seven validated foreign keys including the pair constraint, three explicit checks and two non-partial unique constraints. Ten indexes were present, including the two primary keys, four FK lookup indexes for product, variant and actor identities, and these four business indexes.

|Key|Query or invariant|
|---|---|
|offer_vendor_sku_uniq|Vendor plus seller SKU, also supports vendor prefix scans|
|offer_review_revision_uniq|Offer plus revision, also supports reverse latest lookup|
|offer_one_pending|Partial unique per offer where pending|
|offer_pending_queue|Pending submitted_at and id for stable queue order|

offer_sku_canonical, offer_review_revision_pos and offer_review_metadata enforce legal values. Both offer_identity_guard and offer_review_guard were enabled. The latter checks submission membership, sequence, transition, immutable fields and any current or former reviewer affiliation. Final decisions cannot be changed or deleted. The partial unique index and revision key provide concurrency protection independently of the application locks. No redundant single-column vendor or offer index was added. Existing GIN, trigram, tax, price, category and image constraints and extensions remain unchanged.

## Authorization and future integration

The catalog has no separate permissions.py. Existing catalog/views.py:492–540 handles shared product permissions, including a legacy superuser bypass. Do not grant shared catalog write permissions to sellers. vendors/rbac.py governs sensitive access. The offer commands reuse active-owner checks and vendors/activation_services.py:160 for reviewer permissions, including denial of conflicted membership and superuser bypass. The **catalog.offer.review** code needs explicit provisioning before use. No roles were seeded.

owner_offers scopes by authenticated owner. create_draft derives ownership from that membership and validates the variant. A private draft can exist before activation. submit_offer requires can_vendor_sell() once per submission, after warehouse and vendor locks in lifecycle order. decide_offer checks the requested offer, vendor and review together and locks the review row. Decisions never take a client reviewer ID. Only these internal services were added. No seller or review endpoints were implemented.

For deployment, separate trusted seller and reviewer service identities. Both need scoped reads on offers and review history, membership and account reads, and authorization and eligibility projections appropriate to their functions. Seller service needs INSERT on offers and pending submissions only. Reviewer service needs UPDATE only on status, reviewed_by_id, reviewed_at, rejection_reason and updated_at. PostgreSQL row locking needs a suitable UPDATE privilege on the locked relation. Grant neither service DELETE, TRUNCATE, ownership, DDL or trigger bypass. Shared master deletion checks also require visibility of dependent offer IDs. Ensure invoice and history actors remain protected.

The database validates relationships and state, but SQL credentials do not authenticate end users. The six disposable privilege probes tested denied operations, not end-to-end production row policies. No deployed tenant or seller RLS is claimed. Require trusted actor context and independently verified row policies or equally restricted service access before exposing private offers. Do not let clients run arbitrary SQL or use an unrestricted ORM manager. PostgreSQL-specific guards are skipped on SQLite and write commands require PostgreSQL.

## Remaining single-vendor boundaries

|Area and source|Existing assumption and required future connection|
|---|---|
|Catalog services, serializers and views|catalog/services.py:20 validates master attributes. catalog/serializers.py:686,1103,1224 and catalog/views.py:852 use master activity, classification and pricing. No offer is serialized, even after approval. Add private proposal moderation for master content before seller-authored material can go live.|
|Pricing and discovery|catalog/pricing.py:459–513 upserts by product, optional variant and currency. Current search and price ranges are global. Never treat an existing ProductPrice as a seller commitment. Define separate offer price and selected-offer rules.|
|Warehouses and stock|warehouses/models.py:36,64–67 is seller-scoped, inventory/models.py:105,166 and reservations at 679 remain product/variant based. Require seller-consistent site allocation, movement and hold keys.|
|Cart, wishlist and checkout|cart/models.py:147,176,247,267 and cart/services.py:218,379 lack offer selection. checkout/services.py:99 quotes one subtotal. Preserve historical lines and obtain explicit offer selection on migration.|
|Orders, shipping and payments|orders/models.py:97,227–241 and orders/services.py:161,203 use one delivery and product SKU snapshots. shipping/services.py:871 lacks seller origin. payments/models.py:200 and payments/settlement.py:139 concern order capture. No child attribution, commission, returns or payout implementation here.|
|Store and configuration|store/models.py:149,259 mode is a flag. config/settings.py:152 controls an independent audit alias. Neither establishes seller scope. Existing role and account checks remain necessary.|

Future public selection must combine reviewed content, explicit publication, master/variant/category visibility, current vendor eligibility, an effective offer price and site stock. Offer status alone never suffices. Build a batched eligibility projection per distinct seller and as-of instant with parity tests against vendors/activation_services.py:666. Never call the single-vendor service once per result. Recheck at write boundaries. HOLD and SUSPENDED block new sales while preserving existing fulfilment and refunds. CLOSED also blocks fulfilment but preserves return/refund handling. Existing legacy sales routes are unchanged and do not yet enforce the offer gate.

## Rollout and rollback

1. Apply 0007 only after approved deployment review. In this task only an isolated database was migrated. Existing products, variants, prices, inventory, carts, orders and URL identifiers remain untouched. No legacy table receives a nullable owner. All new offers already require a vendor.
2. Prepare an externally approved mapping of legacy product UUID, optional variant UUID, seller UUID and seller SKU with provenance. Validate seller, variant pair, duplicates and authoritative price and site sources. Report unmapped or disputed rows separately. No live database was queried, so the affected population is unknown. Never synthesize sellers, rates, review decisions or historical attribution.
3. Rehearse mapping, reconcile counts, add downstream offer constraints only after approval and explicitly switch customer reads. Preserve historical references. Roll back application code first if necessary. The reverse migration locks both tables and refuses schema removal when offers exist. With empty tables, reverse to catalog 0006 and verify legacy integrity. With data, retain tables and prepare an approved forward correction.

## Executed verification

Docker reported PostgreSQL 16.16. A new localhost-only container with temporary storage and ephemeral credentials hosted a separate database. Disposable settings inherited the existing isolated runner and pointed both aliases at that database. No application database was migrated. Test counts below are Django process results.

|Command or check|Result|Exit|
|---|---|---|
|manage.py migrate --plan and migrate --noinput|Baseline applied, then only catalog 0007 planned and applied|0 each|
|Initial regression run|354 run, 353 passed, existing cart migration test required ownership of cart_cart|1|
|Focused initial offer suite|10 passed before adding further integration checks|0|
|Final manage.py test catalog.tests_vendor_offers.OfferMigrationTests cart.test_guest.GuestMigrationTests --noinput|2 passed in 2.868s under isolated builder. Verified empty reverse, pre-existing price, variant and product preservation, reapply, populated reverse refusal and cart compatibility|0|
|Final manage.py test catalog.tests catalog.tests_postgres catalog.tests_vendor_offers.VendorOfferTests catalog.tests_vendor_offers.OfferEligibilityTests vendors warehouses inventory cart.tests cart.tests_postgres cart.test_guest.GuestTests orders shipping tests.test_structure --noinput|365 passed in 137.861s under non-owner fixtures with separate admin and audit connections|0|
|manage.py check|No issues|0|
|manage.py makemigrations --check --dry-run|No changes|0|
|Final manage.py migrate --plan|No pending operations|0|
|PostgreSQL constraint, index and trigger inspection|14 validated constraints, 10 indexes, two enabled triggers|0|
|Temporary seller and reviewer column privilege probes|Six denied operations, temporary roles rolled back|0|

**367 distinct tests passed** across the two final runs, including 13 new tests. Earlier runs are excluded from that sum. The DDL tests ran separately instead of elevating the application test role. No previous test assertion was removed. The exact architecture assertion now includes both additional models.

The concurrency test races two database connections on the same seller SKU. One wins and the other reports offer_vendor_sku_uniq. Review status for multiple rows used one SQL query. The resubmission unit path substitutes a positive eligibility result. A separate integration test exercises actual activation, submission and suspension with the existing synthetic bank and identity fixtures. No live provider verification was performed.

## Decisions still required

Define who curates master content, how new master proposals and edits are versioned, whether an old approval remains published during re-review, whether a seller can market multiple SKUs for one target, and how to handle product-level offers when variants exist. Only seller-local SKU uniqueness is imposed. Confirm SKU retirement, barcode ownership, delegated seller staff, listing suspension, ranking, offer pricing, allocation, review aggregation and historical mapping before activation.

Recommended next phase after approval is to specify moderated master proposals, versioned commercial content, publication and offer-aware visibility with a bounded eligibility query. No subsequent phase was started.
