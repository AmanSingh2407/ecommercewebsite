# MindManthan functional API testing report

The workspace and Docker are on different revisions. Customer and catalog mutations were tested on disposable PostgreSQL. The matrix records exactly which operations ran and which still need evidence. Marketplace checkout se delivery aur returns tak ka full workflow abhi verify nahi hua.

## Coverage

**40 of 544 registered operations executed (7.35%).** The retained evidence contains 81 HTTP requests, including 14 expected anonymous, role or ownership denials.

| Operation outcome | Count |
| --- | ---: |
| PASS | 38 |
| FAIL | 0 |
| EXPECTED_DENIAL only | 0 |
| FEATURE_GATED | 1 |
| POLICY_BLOCKED | 1 |
| NOT_DEPLOYED and unexecuted | 20 |
| NOT_TESTED | 484 |

Confirmed backend bugs from the executed cases — 0. See the [operation matrix](api_test_case_matrix.md) for HTTP status, response fields, registered handlers and deployment status.

Coverage denominator mein unique registered DRF method/path pairs under `/api/v1/` hain. Repeated requests for the same operation count once. Expected guard responses count as executed coverage. Swagger, schema, and Django Admin HTML are readiness checks outside the denominator. Supplemental in-process tests are tracked separately.

## Phase 0 — Environment readiness

| Check | Workspace | Running Docker |
| --- | --- | --- |
| Local Django applications | 21 | 20 |
| Models in local apps | 88 | 85 |
| Registered API operations | 544 | 524 |
| Generated OpenAPI operations | 535 | 515 |
| Application RBAC permissions | 127 unique permission codes in seed | 123 stored in the application RBAC table |
| Migration inventory | 81 on disk | 75 applied, 0 shown pending against the deployed code |
| Django system checks | No issues | No issues |
| PostgreSQL | Fresh PostgreSQL 18 migrated for isolated tests | `pg_isready` accepting connections and Django `SELECT 1` succeeded |

The 9-operation difference between each resolver count and its OpenAPI count is why the discovery denominator differs from the previously reported schema baseline. API parity is missing 20 workspace operations. All other registered method/path pairs overlapped. This comparison checks registration, and shared paths can still have implementation differences.

The published development HTTP port answered `GET /api/docs/` and `GET /api/schema/` with 200. Docker marked `ecom_backend` and `ecom_db` healthy. `ecom_nginx` was running, with no health status shown. A separate PostgreSQL container was visible and was left outside the audit. The development database contained six accounts in aggregate, five active and one inactive. The active accounts included one Django superuser and one other staff account. Application RBAC had 17 roles and one assignment. Django's built-in permission table had 368 rows, and is separate from application RBAC.

Docker and workspace both had public marketplace catalog, cart, checkout, orders, shipping, fulfillment, payments, promotions, invoices, GST, returns, reviews, and review moderation flags off. Online payment and refund flags were off. Payment verification was enabled. Docker Razorpay mode was test and credentials and webhook secret were absent. Vendor sensitive writes, vendor crypto, development auth, antivirus scanner and the audit alias were off. Seller commission policy was absent in both workspace and Docker. Docker's public catalog lists each reported zero visible categories, brands, products, attributes and variants. Synthetic catalog records were created only in the isolated cluster. Production settings and existing account credentials were outside these checks.

Six workspace migrations are absent from Docker's applied set.

- `accounts.0003_profile_picture_asset`
- `media_assets.0001_initial`
- `media_assets.0002_postgresql_integrity`
- `orders.0008_review_images_and_return_media`
- `vendors.0008_store_media_assets`
- `vendors.0009_document_bank_media_assets`

## Functional evidence and remaining work

| Phase | Result |
| --- | --- |
| 1 · Authentication | Customer registration, duplicate validation, email OTP generation and verification, wrong/expired/replayed OTP, valid and invalid login, JWT refresh, profile, logout and reset cases are in the matrix. Email delivery used Django's local memory sink and expiry was simulated by advancing the service clock. The isolated HTTP suite used a fast test password hasher. PostgreSQL was real and the tests used Django's JWT endpoints. Real email, SMS, Google login and live login OTP delivery remain open. |
| 2 · RBAC | Customer and Django superuser read checks for role and permission listings, customer effective permissions, and anonymous denials were exercised. Marketplace Admin and Seller OWNER/STAFF role workflows remain open. |
| 3 · Seller onboarding | Seller registration checks cover anonymous denial, protected commission input rejection, and missing-policy behavior. No vendor was created under the policy guard. Seller activation needs an approved commission policy and sanctioned KYC and bank verification fixtures. |
| 4 · Categories and brands | Parent and child creation, public listings/details, update, duplicate slug rejection, cycle rejection, deletion guard and deletion verified. Brand create/list/detail/update/delete verified. |
| 5 · Products | Docker public product, attribute and variant lists returned paginated responses. Marketplace product list returned the configured gate response. Master product creation, detail, update, duplicate SKU rejection, paginated search and deletion passed in isolation. Variant and attribute writes, images, tax/pricing and vendor offers/moderation remain open. |
| 6 · Inventory and warehouse | Docker availability validation rejected missing product ID. Warehouse approval, stock adjustments, reservations, overselling and vendor isolation remain open. |
| 7 · Cart and wishlist | Marketplace cart flag off. Multi-seller cart and wishlist lifecycle remain open. |
| 8 · Shipping configuration | Shipping module index responded. Pincode, rates, quotation and COD eligibility remain open. |
| 9 · Checkout | Address book tested independently. Checkout flag off. Shipping choice, price/tax calculations, discounts and reservation expiration remain open. |
| 10 · Orders | Order flag off. Parent order, suborders, snapshots, cancellation and duplicate conversion remain open. |
| 11 · Payments | Payment flag off and Docker sandbox credentials absent. COD, online verification, webhook behavior, reconciliation, and refunds remain open. There were zero financial transactions. |
| 12 · Shipping and delivery | Fulfillment flag off. AWB, tracking and delivery remain open. |
| 13 · Returns and refunds | Returns and refunds flags off. Eligibility, evidence, inspection and sandbox refund remain open. |
| 14 · Reviews and promotions | Promotions module index responded. Marketplace reviews, moderation and promotions flags off. Verified purchase review, coupon redemption and checkout integration remain open. |
| 15 · Seller Panel | Public store configuration read verified. Seller analytics, customer history, notification preferences, invoices and media workflows remain open. |
| 16 · Admin and Super Admin | Django superuser authorization reads and category/brand management exercised. Marketplace Admin operations across commerce and platform configuration remain open. |
| 17 · Integrity | Isolated database assertions cover unique customer email, verified account state, profile and password persistence, refresh blacklist, seller policy guard, retained category parent relation on invalid reparenting, category, brand and master product deletion, and owner-scoped address persistence/deletion. Concurrent inventory, atomic order conversion, and end-to-end idempotency remain open. |

Supplemental Django tests exercised registration and security cases in process. Nine registration tests passed in the first run. Twenty existing authentication and RBAC security cases passed during a separate run that also surfaced a harness expectation error. These supplemental tests do not add to HTTP coverage. Initial HTTP harness attempts also caught missing reset confirmation and an invalid address type in the test inputs. The corrected lifecycle, address and catalog runs are the coverage evidence.

No completed workflow from seller onboarding through fulfillment or refund can be inferred from these results. The single tested marketplace flag response proves the public catalog gate. Other disabled flags were observed from configuration.

## Deployment approval gate

The existing Docker deployment was left in its current state. For a deployment update, first take a PostgreSQL backup and verify restore into a separate database. Build a candidate image from the intended workspace snapshot, with startup migrations disabled during preview. Run system checks, review the six-migration plan and compare sensitive permission state before seeding. Rehearse migrations and RBAC synchronization on the restored copy, then compare route parity, permissions and smoke results. After explicit approval for the persistent development deployment, apply the reviewed migrations once, run the approved RBAC synchronization, start the candidate image and recheck service health, schema and representative API flows. Keep the current image and the tested database restore as rollback options. No volume deletion is needed.

For the next functional run, approved feature flags in isolated settings and approved commission policy are required. KYC, bank, payment and carrier workflows also need authorized sandbox prerequisites. The [bug log](confirmed_backend_bugs.md) records expected guard behavior and the [Swagger guide](swagger_testing_guide.md) has repeatable requests.
