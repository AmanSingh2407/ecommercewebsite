# BCA-4 · Application Restructuring Plan (`BCA-4B` – `BCA-4H`)

> Scoped, domain-driven roadmap following `BCA-4A`. Preserve all `21` app labels, `88` concrete model names/DB tables, historical migration imports, `535` OpenAPI operations, and security/transaction invariants at every step.

## `BCA-4B` — Catalog (Highest Priority)
- **Target oversized files:** `catalog/models.py` (1,601 LOC, 16 models), `catalog/views.py` (1,628 LOC), `catalog/serializers.py` (1,455 LOC), `catalog/tests.py` (3,202 LOC).
- **Proposed domain boundaries:**
  - `catalog/models/` → `taxonomy.py` (`Category`, `Brand`), `attributes.py`, `products.py` (`Product`, `ProductVariant`, `ProductImage`), `pricing.py` (`TaxRate`, `ProductPrice`), `offers.py` (`VendorOffer*`), re-exported verbatim in `catalog/models/__init__.py`.
  - `catalog/serializers/` & `catalog/views/` split along the same `taxonomy`, `products`, `pricing`, `offers` lines.
  - `catalog/tests/` split into `tests_products.py`, `tests_pricing.py`, `tests_attributes.py` (keeping existing `tests_offer_*.py`).
- **Verification:** `makemigrations --check --dry-run` (must show `No changes detected`), OpenAPI equality (`SCHEMA_IDENTICAL=True`), targeted PG16 catalog + offer tests.

## `BCA-4C` — Cart & Inventory
- **Targets:** `cart/services.py` (1,427 LOC — split into `cart_service.py`, `wishlist_service.py`, `summary_builders.py` for `_build_cart_summary_dict` 221 LOC & `_build_wishlist_dict` 197 LOC); `inventory/services.py` (1,261 LOC — separate `stock_operations.py`, `reservations.py`, `availability.py`).
- **Preserve:** `cart.serializers.StrictInputSerializer` (specialized `Mapping` + per-field error dict) and all atomic stock-reservation lock orders.

## `BCA-4D` — Checkout & Orders
- **Targets:** `checkout/marketplace_services.py` (1,166 LOC — extract `_plan_checkout` 209 LOC & `reserve_marketplace_checkout` 232 LOC); `orders/marketplace_services.py` (1,159 LOC — extract `convert_checkout_to_order` 286 LOC & capture confirmation); `orders/marketplace_views.py` (1,072 LOC — split into `customer_views.py`, `vendor_views.py`, `admin_views.py`).
- **Preserve:** All idempotency, snapshot immutability, GST/invoice, return, and `ReviewImage` triggers and transaction boundaries.

## `BCA-4E` — Payments & Shipping
- **Targets:** `shipping/models.py` (1,298 LOC — split `zones_rates.py` vs `shipments.py`), `shipping/fulfillment_views.py` (1,040 LOC — split by actor surface), `shipping/fulfillment_services.py` (943 LOC), `payments/marketplace_services.py` (827 LOC).
- **Preserve:** Razorpay signature verification, webhook lease/retry logic, exact reservation consumption, and idempotent refund safeguards.

## `BCA-4F` — Accounts, Vendors & Media
- **Targets:** `accounts/views.py` (983 LOC — split auth, profile, address, staff), `media_assets/processing.py:process_quarantined_asset` (336 LOC — extract claim/validate/sanitize/promote helpers), `vendors/kyc_services.py` (764 LOC).
- **Preserve:** `accounts.User` auth/JWT/OTP, `SensitiveSchemaOnly`, KMS/blind-index separation, dual-perm + reveal checks, `REVOKE EXECUTE FROM PUBLIC`, and fail-closed `503` media behavior.

## `BCA-4G` — Remaining Apps & Domain Test Organization
- Keep small/simple apps (`authorization`, `warehouses`, `store`, `reports`, `promotions`, `tenants`, `customers`, `content`, `notifications`, `integrations`) flat — do not over-engineer.
- Organize large test files only where maintainability clearly improves.

## `BCA-4H` — Consolidated Verification
- Run full `manage.py check`, `makemigrations --check --dry-run`, migration graph check, `SCHEMA_IDENTICAL=True` OpenAPI check (`411` paths / `535` ops / `130` seller ops / `0` warnings), all 22 modular Postman parity checks, and targeted PostgreSQL 16 verification suite before resuming `SPA-12H` / `SPA-4` / `SPA-13` / `SPA-14`.
