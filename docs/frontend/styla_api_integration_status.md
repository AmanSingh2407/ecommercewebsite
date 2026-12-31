# Styla reconciliation / 28 December 2026

[Page map](styla_page_wise_api_mapping.md) / [Quick reference](styla_api_endpoints_quick_reference.md) / [Seller](styla_seller_api_endpoints.md) / [Admin](styla_super_admin_api_endpoints.md) / [Setup](styla_authentication_guide.md) / [Gates](styla_feature_flag_matrix.md) / [Gaps](../architecture/confirmed_backend_gaps.md)

The nine-page PDF describes prior workflow progress. The available Next.js checkout has neither panel tree. FRONTEND_VERIFICATION_REQUIRED applies to all proposed bindings.

## Workspace

21 local Django apps, 88 concrete models, 411 paths, 535 method/path pairs and 535 unique operation IDs. Seller-only includes vendor and vendors (130). Explicit admin includes admin, authorization, accounts/staff, tenants, store/profile, store/config, orders/admin and payments/admin (171). Public store, catalog, general inventory, shipping configuration and other shared routes sit outside those counts. The page guides include 152 related operations beyond those 301.

## Docker

Backend image sha256:14786df72216ecf59f099aee3b4ce19a890b31b94614260481896f79abe2b69a. Live schema has 515 operations and no Docker-only pairs. Anonymous GET /api/v1/admin/payments/marketplace/ through localhost:8000 returned 401. The old HTML 404 report is superseded.

### Missing from Docker

- `DELETE /api/v1/accounts/profile-picture/`
- `DELETE /api/v1/catalog/marketplace/my-reviews/{review_id}/images/{image_id}/`
- `DELETE /api/v1/vendor/store-profile/banner/`
- `DELETE /api/v1/vendor/store-profile/logo/`
- `GET /api/v1/accounts/profile-picture/`
- `GET /api/v1/accounts/profile-picture/content/`
- `GET /api/v1/catalog/marketplace/my-reviews/{review_id}/images/`
- `GET /api/v1/catalog/marketplace/my-reviews/{review_id}/images/{image_id}/content/`
- `GET /api/v1/catalog/marketplace/products/{product_id}/reviews/{review_id}/images/{image_id}/content/`
- `GET /api/v1/catalog/marketplace/stores/{slug}/banner/`
- `GET /api/v1/catalog/marketplace/stores/{slug}/logo/`
- `GET /api/v1/vendor/store-profile/banner/`
- `GET /api/v1/vendor/store-profile/banner/content/`
- `GET /api/v1/vendor/store-profile/logo/`
- `GET /api/v1/vendor/store-profile/logo/content/`
- `GET /api/v1/vendors/warehouses/{warehouse_id}/documents/`
- `POST /api/v1/accounts/profile-picture/`
- `POST /api/v1/catalog/marketplace/my-reviews/{review_id}/images/`
- `POST /api/v1/vendor/store-profile/banner/`
- `POST /api/v1/vendor/store-profile/logo/`

### Contract differences relative to Docker

Descriptions, examples and tags are ignored. New definitions support the missing routes above. Existing clients should tolerate older media objects and absent blocker fields.

- `schemas.ProfilePictureError.properties.blockers added`
- `schemas.ProfilePictureError.required changed`
- `schemas.ProfilePictureStatus.properties.asset_id added`
- `schemas.ProfilePictureStatus.properties.availability_status added`
- `schemas.ProfilePictureStatus.properties.byte_size added`
- `schemas.ProfilePictureStatus.properties.content_type added`
- `schemas.ProfilePictureStatus.properties.height added`
- `schemas.ProfilePictureStatus.properties.max_height added`
- `schemas.ProfilePictureStatus.properties.max_pixels added`
- `schemas.ProfilePictureStatus.properties.max_width added`
- `schemas.ProfilePictureStatus.properties.processing_status added`
- `schemas.ProfilePictureStatus.properties.replace_enabled added`
- `schemas.ProfilePictureStatus.properties.width added`
- `schemas.ProfilePictureStatus.required changed`
- `schemas.ProfilePictureUpload added`
- `schemas.PublicStoreMediaItem added`
- `schemas.PublicVendorStoreProfile.properties.banner added`
- `schemas.PublicVendorStoreProfile.properties.logo added`
- `schemas.PublicVendorStoreProfile.required changed`
- `schemas.ReviewImage added`
- `schemas.ReviewImageUpload added`
- `schemas.StoreMediaSlot added`
- `schemas.StoreMediaUpload added`
- `schemas.StoreProfileError.properties.blockers added`
- `schemas.StoreProfileError.required changed`
- `schemas.StoreProfileMedia.properties.banner added`
- `schemas.StoreProfileMedia.properties.logo added`
- `schemas.StoreProfileMedia.properties.unavailable_reason.nullable added`
- `schemas.StoreProfileMedia.required changed`

Direct operation metadata differences on shared paths

- `GET /api/v1/catalog/marketplace/stores/{slug}/ / description`
- `GET /api/v1/vendor/store-profile/ / description`

### Migration state

Docker's own migration graph reports zero pending. Six workspace migrations are absent from deployed database records. No migration was applied.

- `accounts.0003_profile_picture_asset`
- `media_assets.0001_initial`
- `media_assets.0002_postgresql_integrity`
- `orders.0008_review_images_and_return_media`
- `vendors.0008_store_media_assets`
- `vendors.0009_document_bank_media_assets`

### Permissions

Workspace defines 127 distinct seed codes. Runtime has 123 definitions. Missing runtime codes

- `media.asset.manage`
- `media.asset.view`
- `media.cleanup.run`
- `media.private.view`

Vendor members and vendor history require additional codes absent from both lists. No individual user grants were checked or modified.

## Verification

Django check and temporary spectacular --validate --fail-on-warn each exited 0. Docker inspection and anonymous HTTP probe exited 0. The tracked and generated schemas have identical operations and structural contracts excluding descriptive metadata. The archive contains the freshly validated schema.

The validator checks resolver dispatch for 535 pairs, unique IDs, JSON parsing, paths, required writable fields, documented query names, ZIP CRC and relative links. The full collection contains 543 templates for 535 operations, including guest/authenticated cart and distinct checkout/order variants. The account collection covers 23 operations. The 22 module collections are alternative imports. Use private variables and eligible synthetic fixtures. Do not batch-run mutations. Static verification cannot establish successful writes, cross-field business validation, authenticated responses or frontend behavior.

## Next steps

1. Confirm the panel checkout and exercise scoped reads using approved test identities.
2. Plan a reviewed deployment covering migration and permission differences. Resolve missing vendor codes and private media prerequisites.
3. Prioritize admin customer and reporting workflows. Obtain finance and invoice approvals before implementing ledger, balances, settlements or payouts.
