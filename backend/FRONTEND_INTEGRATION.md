# MindManthan backend integration checkpoint

[Styla V2 reconciliation](../docs/frontend/styla_api_integration_status.md) supersedes older rollout and permission notes.

This is a development API snapshot. COD checkout and staff collections are available. New online orders, initiation and retry are disabled by default. Refund execution is Test Mode only and disabled by default. Placeholder module indexes, admin pages, the documentation UI and router roots are outside the generated business API inventory.

## Frontend development release

Start with the [Styla setup guide](../docs/frontend/styla_authentication_guide.md). The supported development flow is COD. **Online payments and refund execution are disabled pending financial hardening and testing.** Treat gateway workflows below as contract references. Do not submit gateway requests, run payment workers or send simulated provider webhooks against this checkpoint.

The API currently includes **515 unique operations across 398 paths** in `schema.yml` (**0 warnings**), including **121 unique seller-only operations** and **171 explicit admin/RBAC/platform operations**. Start from the master hub at [`docs/frontend/api_index.md`](../docs/frontend/api_index.md), which links [`docs/frontend/seller_panel_api_index.md`](../docs/frontend/seller_panel_api_index.md) (15 guides, 15 Postman collections), [`docs/frontend/super_admin_panel_api_index.md`](../docs/frontend/super_admin_panel_api_index.md) (6 guides, 7 Postman collections), and [`docs/architecture/confirmed_backend_gaps.md`](../docs/architecture/confirmed_backend_gaps.md). Use a private environment with `base_url` set to `http://127.0.0.1:8000`. Customer payment and refund reads are scoped to the signed-in shopper. Marketplace admin routes under `/api/v1/admin/` require unaffiliated granular RBAC permissions (`is_superuser=True` is denied `403`). Staff operations under `/api/v1/payments/admin/` require separate staff credentials and action permissions. Never place staff credentials in a storefront. Payment history may be empty until an order exists.

### Browser development

For Vite, merge this into the development server configuration. A same-origin proxy avoids browser CORS errors. Preserve paths and trailing slashes.

```js
server: {
  proxy: {
    "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
    "/media": { target: "http://127.0.0.1:8000", changeOrigin: true },
  },
}
```

Fetch /api/v1/store/public/ to bootstrap the storefront. Resolve relative /media/ paths against the backend origin or use the proxy above. Keep absolute media URLs intact. Do not prefix uploads with /api/v1/. Handle missing images. Never send bearer credentials to unrelated media hosts.

The login token pair uses access and refresh. Access lasts 15 minutes and refresh lasts seven days by default. On expiry send a single POST /api/v1/accounts/token/refresh/ with {"refresh":"<current refresh token>"}. Replace both tokens atomically because rotation blacklists the old refresh token. Retry the original request once. Clear the session if refresh fails. POST /api/v1/accounts/logout/ with the bearer and refresh body, then clear local credentials. Keep credentials and guest tokens out of URLs, analytics and logs.

### Pending capabilities

Paid cancellation orchestration, continued fulfillment after partial refunds, exceptional capture recovery, independent manual COD disbursement evidence, financial audit hardening, Exchanges/RMA, legal GST invoice issuance, checkout coupon redemption, seller finance modules (SPA-4B–4E), secure media uploads (SPA-9 avatars, SPA-6 logo/banner, SPA-5 review media, KYC docs), and notification delivery dispatch remain pending. Marketplace returns (read-only seller / customer / admin) and draft invoices now exist behind default-`False` feature flags (`MARKETPLACE_RETURNS_ENABLED`, `MARKETPLACE_INVOICES_ENABLED`, `MARKETPLACE_GST_ENABLED`). All marketplace rollout flags default to `False` in `config/settings.py`. Comprehensive regression and fresh deployment verification are separate release gates. Email, SMS and Google sign-in require additional configuration. Do not assume placeholder modules (`notifications`, `integrations`) provide business workflows.

## Optional native backend setup

Use Python 3.12+ compatible with the pinned dependencies and a dedicated PostgreSQL development database. On Windows, from the repository root:

```powershell
Set-Location backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.lock
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
```

Set SECRET_KEY to a fresh random signing secret, configure DB_NAME, DB_USER, DB_PASSWORD, DB_HOST and DB_PORT privately and check ALLOWED_HOSTS. Use a database role allowed to create the required schema and PostgreSQL extensions. Configure email delivery for account verification or obtain a verified development account. Google login needs the correct GOOGLE_CLIENT_ID. SMS-dependent flows require a real adapter outside explicitly enabled local development. Never share .env files.

Only on a dedicated development database approved for setup, inspect the migration plan before applying it:

```powershell
.\venv\Scripts\python.exe manage.py migrate --plan
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Apply the complete migration graph, including cart.0002_guest_cart and orders.0001_initial. Include payments.0001_initial. Admin flows need separately approved RBAC provisioning and explicit assignments. For a working checkout, prepare active catalog items, store-currency prices, available inventory, an owned address and matching active shipping zone, rule, COD method and rate.

For Docker, follow the root README and generate separate Docker, database and quotation secrets. The startup script migrates by default. Set RUN_MIGRATIONS=false when migrations are not authorized. Reuse the database password already configured for any existing volume. Never point a local frontend at production.

## Connect the frontend

- Backend origin is http://localhost:8000 with no trailing slash. API prefix is /api/v1/. Keep trailing slashes on routes.
- Swagger UI is /api/docs/, ReDoc is /api/redoc/ and OpenAPI is /api/schema/. The checked-in export is schema.yml.
- Prefer a same-origin dev proxy for /api/ and /media/. This backend has no configured cross-origin browser middleware. Preserve Authorization and X-Cart-Token through the proxy, including the response header. A cross-origin deployment needs a reviewed origin allowlist, preflight handling and exposure of X-Cart-Token.
- Import MindManthan_Full_API_Postman_Collection.json (retained — covers 163 Auth/Address/Cart/Wishlist/Catalog operations not in Seller/Admin modular collections) and MindManthan_Local.postman_environment.example.json. The smaller MindManthan_Auth_Postman_Collection.json (18 Auth operations not in modular collections) is also retained. For Seller & Super Admin panels, use the 22 modular collections under docs/frontend/. Duplicate the example as a private local environment. Keep values local, do not sync secrets or export them into source control. Use the ignored *.postman_environment.json suffix for local exports.
- Set email and password privately. Populate resource IDs and required form values before sending. Requests are editable examples. Select files for uploads and supply category-specific variant attributes. Send requests individually. Running entire folders can change or delete data.

## Customer workflow

1. Start a guest cart via POST /api/v1/cart/items/ without JWT or guest token. Retain the returned X-Cart-Token as a credential. Use it for subsequent guest requests.
2. POST /api/v1/accounts/login/ with verified email and password. Send Authorization: Bearer <access_token>. POST /api/v1/accounts/token/refresh/ with refresh and replace both tokens on rotation. Logout accepts refresh with the current bearer token.
3. POST /api/v1/cart/merge/ with both JWT and guest header. Review the merge result and discard the old guest token on success. JWT alone selects the customer cart. The collection has dedicated guest requests and captures the token on first add.
4. GET /api/v1/checkout/ for preliminary eligibility and saved addresses. Use POST /api/v1/shipping/available-methods/ with address_id and is_cod=true. Choose an eligible shipping_method_id. Optional POST /api/v1/shipping/quote/ accepts the same inputs plus shipping_method_id.
5. POST /api/v1/checkout/preview/ with shipping_address_id, optional billing_address_id, shipping_method_id and payment_method set to COD. Display the returned decimal strings and currency. No stock is reserved. Never submit calculated totals.
6. Keep the opaque `quotation_token` and `quotation_expires_at` from preview in memory. Show the customer the exact total and currency and obtain explicit confirmation. Never log the token or put it in a URL.
7. POST /api/v1/orders/ with the same selections, `quotation_token` and a unique `idempotency_key` in the JSON body. The server validates the signed quote against current data before creating a new order. Expect 201 for creation and 200 for replay. Reuse the same key and purchase inputs after a network failure. A successful placement clears the cart. A changed token alone does not change purchase intent.
8. On HTTP 409 with `code=checkout_reconfirmation_required` and `requires_reconfirmation=true`, fetch a fresh preview, display the updated amount and obtain explicit customer confirmation before resubmitting. Never silently retry at a changed price or drop the token. A separate `error_code=idempotency_conflict` means that key already belongs to different inputs.
9. GET /api/v1/orders/ or /api/v1/orders/{id}/ for status. Delivery and payment status are separate. Customer cancellation is limited to eligible pending orders. Staff operations use /api/v1/orders/admin/ with dynamic permissions.

Legacy COD requests may omit the token. They use current prices **without quotation reconfirmation protection**. Invalid or foreign tokens return 400. Missing signing configuration returns 503 for preview and token-bearing orders. Public online placement is disabled. New ONLINE orders always require a valid quotation.

Configure `CHECKOUT_QUOTE_TTL_SECONDS` (default 300) and inject a dedicated `CHECKOUT_QUOTE_SIGNING_KEY` generated from at least 32 cryptographically random bytes, URL-safe encoded, across all workers. Keep it separate from Django and payment secrets. Rotation invalidates outstanding tokens.

Handle validation errors, expired tokens, 403 permissions, 404 unavailable records, 409 conflicts, 429 throttling and 503 configuration or service failures. Do not automatically resubmit with a new order key on a timeout.

## Online payment contract reference (disabled)

Use a customer bearer JWT. Keep PAYMENTS_ONLINE_ENABLED=False until separately approved.
PAYMENTS_VERIFICATION_ENABLED controls verification and recovery independently.
The gateway supports Razorpay Test Mode only. Never ship a Key Secret or webhook secret to a client.

1. Read payment_capabilities from GET /api/v1/checkout/. Offer ONLINE only when enabled. Select shipping with is_cod=false and POST /api/v1/checkout/preview/ using payment_method ONLINE.
2. Show the signed preview total and currency. Obtain explicit confirmation of the quotation before submitting.
3. POST /api/v1/orders/ with the same selections, quotation_token and a purchase idempotency_key. Follow the reconfirmation procedure above on 409. The server creates the pending order, payment and inventory holds together. Keep the returned order id. Replaying the original purchase remains possible when initiation is disabled.
4. POST /api/v1/payments/initiate/ with {"order_id":"<order UUID>","idempotency_key":"start-001"}. Reuse the key for this operation after a transport failure. Never send totals. Example response follows.

~~~json
{
  "payment_id": "11111111-1111-4111-8111-111111111111",
  "order_id": "22222222-2222-4222-8222-222222222222",
  "gateway": "razorpay", "key_id": "<public Checkout Key ID>",
  "gateway_order_id": "order_Example", "amount_minor": 10000, "currency": "INR",
  "status": "PENDING", "expires_at": "2027-01-01T10:00:00Z"
}
~~~

5. Open Checkout with key=key_id, order_id=gateway_order_id, amount=amount_minor and the returned currency. Keep the local payment_id separate. Discard expired configurations.
6. POST /api/v1/payments/{payment_id}/verify/ with {"razorpay_order_id":"order_Example","razorpay_payment_id":"pay_Example","razorpay_signature":"<callback signature>"}. Keep callback values out of logs, analytics and URLs.
7. A successful callback or HTTP 200 alone cannot prove settlement. Display success only when the authoritative summary shows {"status":"CAPTURED","order_payment_status":"PAID"}. Read GET /api/v1/payments/{payment_id}/ after interruptions or use GET /api/v1/payments/?order_id=<order UUID>.
8. Show pending for PENDING or AUTHORIZED. Refresh with backoff. A FAILED attempt may leave the payment pending. Stop checkout after cancellation or expiry. Escalate uncertain or late payments for review. Never create another purchase automatically.
9. Only when retry_eligible is true, POST /api/v1/payments/{payment_id}/retry/ with {"idempotency_key":"retry-001"}. Persist the retry key for that submission. The server checks up to ten known failed attempts against the provider, reuses the original unpaid order and preserves its deadline. A 409 requires a fresh status check. Respect 429 and back off on 503.

### Route and permission reference

All paths below are relative to /api/v1/payments/. Admin calls require active staff or superuser access and the listed dynamic permissions with the payments. prefix. Use a local payment UUID for {id} and a local webhook event UUID for {event}. The existing POST webhooks/razorpay/ accepts only provider-signed raw requests.

| Method and path | Required access | Input or output |
|---|---|---|
| GET / and GET {id}/ | Owner | Paginated history or safe detail |
| POST initiate/ | Owner | Order UUID and key to Checkout configuration |
| POST {id}/verify/ | Owner | Callback fields to refreshed payment summary |
| POST {id}/retry/ | Owner | Key to revalidated Checkout configuration |
| GET admin/ | payment.view | Paginated ledger summary |
| GET admin/{id}/ | payment.view and transaction.view | Normalized attempt evidence |
| POST admin/{id}/reconcile/ | transaction.reconcile | gateway_payment_id for ONLINE or {} for COD |
| POST admin/{id}/recover/ | transaction.reconcile | gateway_order_id for uncertain creation, verified by provider lookup |
| GET admin/webhooks/ and GET admin/webhooks/{event}/ | webhook.view | Normalized events |
| POST admin/webhooks/{event}/retry/ | webhook.retry | Empty body, queues a supported dead letter |
| GET admin/{id}/cod/ | cod.view | Collection and remittance references |
| POST admin/{id}/cod/record/ | cod.record | Observed collection and stable key |
| POST admin/{id}/cod/verify/ | cod.verify | Empty body, independent full collection verification |
| POST admin/{id}/cod/reconcile/ | cod.reconcile | remittance_reference required for courier |
| POST admin/{id}/cod/dispute/ | cod.reconcile | Uppercase reason code |
| POST admin/{id}/cod/reject/ | cod.verify | Uppercase reason code |

Record only delivered COD observations. Example input is {"idempotency_key":"cash-001","collected_amount":"100.00","currency":"INR","collection_method":"CASH","collector_type":"STAFF"}. For COURIER include courier_name and courier_reference. Recording returns RECORDED or DISPUTED for a discrepancy. A different reviewer must verify before settlement. Reconciliation tracks remittance separately. No route accepts manual changes to a payment balance or paid status.

List queries accept page, page_size (20 by default, maximum 100), search, status and ordering. Payments support method, order_id, order number search and ordering by created_at, updated_at or amount. Admin payments also accept reconciliation_required. Events support event_type, event ID or type search and received_at ordering. Prefix ordering with a minus for descending order.

Use the full Postman collection with a private copy of the sanitized example. Populate identifiers from prior responses. Keep tokens, signatures and webhook bytes local and unsynced. The provider example requires an exact signed body and matching headers. Never run the whole collection automatically.

## Refunds

Use JWT authentication and local refund UUIDs. All routes below start with /api/v1/payments/.
Staff actions use the exact payments.refund.* permissions below. The order owner cannot act as financial staff on that order.

| Method and path | Access | Body |
|---|---|---|
| GET refunds/ | Own orders | |
| GET refunds/{id}/ | Own orders | |
| GET admin/refunds/ | payments.refund.view | |
| GET admin/refunds/{id}/ | payments.refund.view | |
| POST admin/refunds/ | payments.refund.request | Request below |
| POST admin/refunds/{id}/approve/ | payments.refund.approve | {} from another staff member |
| POST admin/refunds/{id}/reject/ | payments.refund.reject | {} while REQUESTED |
| POST admin/refunds/{id}/cancel/ | payments.refund.reject | {} while REQUESTED or APPROVED |
| POST admin/refunds/{id}/execute/ | payments.refund.execute | {} after approval |
| POST admin/refunds/{id}/reconcile/ | payments.refund.reconcile | {} or {"gateway_refund_id":"rfnd_Example"} |

List filters are order_id, status, search (order number), page, page_size and ordering (created_at or amount, optional minus prefix). Admin also accepts payment_id and reconciliation_required. Page size defaults to 20 and caps at 100.

Example staff request for an accepted capture

```json
{"payment_id":"11111111-1111-4111-8111-111111111111","amount":"10.00","currency":"INR","reason_code":"ADJUSTMENT","source_reference":"case-001","idempotency_key":"refund-001"}
```

Example HTTP 200 response

```json
{"id":"33333333-3333-4333-8333-333333333333","order_id":"22222222-2222-4222-8222-222222222222","amount":"10.00","currency":"INR","reason":"Payment adjustment","status":"REQUESTED","created_at":"2026-12-01T00:00:00Z","processed_at":null}
```

Reuse the key with the same staff identity, payment, capture, reason, source and amount for replay. Use one stable source per adjustment. Request a positive amount in the original currency with at most two decimal places. Omit attempt_id for the accepted capture. CANCELLATION requires a confirmed or cancelled order and RETURN requires delivery. Staff must verify the underlying approval separately. For DUPLICATE or LATE supply the exceptional capture UUID as attempt_id from attempts[].id on the admin payment detail. Manual COD disbursement is disabled.

REQUESTED reserves funds. REJECTED and CANCELLED release them. APPROVED permits execution with PAYMENTS_REFUNDS_ENABLED (default false) and verification enabled. PROCESSING records intent. PENDING awaits verification even if creation says processed. UNKNOWN retains funds. Reconcile stale PROCESSING after 15 minutes. Supply a known provider ID if missing, after matching the receipt. Never submit a replacement for an uncertain refund. Verified FAILED releases funds unless disputed. PROCESSED updates accepted settlement to PARTIALLY_REFUNDED or REFUNDED. Exceptional captures leave the accepted balance unchanged. Fulfillment, stock and order totals stay unchanged.

For 400 check the fields, 401 refresh authentication, 403 check staff permissions, separation of duties and feature flags, 404 check ownership and ID. On 409 (for example {"error_code":"idempotency_conflict","detail":"Payment operation unavailable."}) refresh and investigate. Back off on 429. After 503 or timeout read status and reconcile before taking further action. Never infer disbursement from HTTP success.

## Account & Seller Store Media (SPA-12F)

Account profile pictures (`/api/v1/accounts/profile-picture/` + `content/`) and seller storefront logo/banner routes (`/api/v1/vendor/store-profile/logo/` and `banner/` + `content/`, plus gated public storefront streams under `/api/v1/catalog/marketplace/stores/{slug}/logo/` and `banner/`) are documented in `docs/frontend/account_profile_picture_api.md`, `docs/frontend/seller_profile_picture_api.md`, and `docs/frontend/seller_store_profile_api.md`. Uploads fail closed with `503` while production storage, malware scanning, and media policy limits (`SPA-12A M01–M08`) remain unconfigured.

## Sensitive Documents, Review Images & Return Evidence (SPA-12G)

Additive `MediaAsset` integration for Vendor KYC (`VendorDocument.media_asset`), bank proof (`VendorBankAccount.evidence_media_asset`), policy-blocked warehouse document capabilities (`GET /api/v1/vendors/warehouses/{warehouse_id}/documents/`, `M11`), customer review images (`my-reviews/{review_id}/images/` + published-only public stream, `M04`), and return evidence (`ReturnEvidence.media_asset`, legacy-compatible) is documented in `docs/architecture/media_evidence_integration.md`, `docs/frontend/seller_warehouses_api.md`, and `docs/frontend/seller_reviews_api.md`. All original legal/evidence bytes are preserved untouched, and production uploads remain fail-closed (`503`).


## Seller finance journal (FIN-1)

| Method and path | Access |
| --- | --- |
| GET /api/v1/vendor/finance/transactions/ | Active vendor OWNER with finance.journal.read |
| GET /api/v1/vendor/finance/transactions/{transaction_id}/ | Same permission, scoped to the current seller |
| GET /api/v1/admin/finance/transactions/ | Active unaffiliated operator with finance.ledger.view |
| GET /api/v1/admin/finance/transactions/{transaction_id}/ | Same admin permission, full journal entries |

All routes require JWT and return private, non-cacheable responses. Grants are provisioned explicitly. List responses contain count, page, page_size and results, ordered by recorded_at descending and then UUID. Filters include currency, inclusive date_from/date_to on recorded_at, page and page_size (default 20, maximum 50). Only the admin list accepts vendor_id. Detail routes accept no query parameters. Foreign or unavailable journal IDs return 404.

Each entry has side and amount, where amount is an exact two-decimal string in the transaction currency. Seller detail exposes only entries on that seller's accounts. Admin detail includes the complete double-entry journal and source identity. An empty journal provides no evidence of an available balance. Keep earnings, withdrawable funds, official settlement statements and payout controls unavailable until those workflows are approved and implemented.


## Seller finance evidence (FIN-2)

Use GET under /api/v1/vendor/finance/ for the current seller and /api/v1/admin/finance/ for authorized administration. All routes require JWT and return private, non-cacheable responses. There is no Super Admin or Django superuser bypass. Unaffiliated administrative operators need explicit grants, and seller operations require an active OWNER membership with the corresponding seller grant.

| Suffix | Seller permission | Admin permission |
| --- | --- | --- |
| balances/ | finance.balance.read | finance.balance.view |
| settlements/ and settlements/{record_id}/ | finance.settlement.read | finance.settlement.view |
| payouts/ and payouts/{record_id}/ | finance.payout.read | finance.payout.view |
| statements/ | finance.statement.read | finance.statement.view |
| statements/csv/ and statements/pdf/ | finance.statement.read plus finance.statement.download | finance.statement.view plus finance.statement.export |

- **Balances** accept optional currency. Admin requests also require vendor_id. Results are separated by legal entity code and currency. Account balances are normal-side debit/credit differences from sealed seller ledger entries. Bucket totals exist only for explicitly classified accounts with recorded activity. An absent bucket or empty result means no recorded amount is available for display. An AVAILABLE or SETTLED bucket describes the recorded chart category. It does not confirm withdrawable funds or a completed payout.
- **Settlements and payouts** accept the journal list filters, including optional vendor_id for admin lists. Foreign or missing details return 404. Settlements show exact whole-entry claims and recorded DRAFT, IN_REVIEW or CANCELLED history. Payouts show DRAFT preparation evidence and flags for a prepared attempt and recorded UTR observation. Bank identifiers, UTR values, reviewer identities and internal reasons are omitted.
- **Statements** require currency, date_from and date_to, with inclusive UTC dates on journal recorded_at. Admin requests also require vendor_id. JSON, CSV and PDF use the same sealed seller entry selection. A request can cover up to 366 days and 2,000 entries. A longer or larger request returns 400 and must be split. Turnover totals are separated by entity, and no opening balance or payable earnings are inferred. Downloads use the format-specific URL and attachment response. CSV contains a STATEMENT metadata row followed by ENTRY rows.

Eligibility, actual settlement approval and release, payout approval and dispatch, and provider reconciliation remain disabled. These views expose recorded financial evidence only. Keep payout and approval controls unavailable.


## Support tickets and transactional alerts (COM-1)

Use the customer prefix /api/v1/support/tickets/, vendor prefix /api/v1/vendor/support/tickets/, or admin prefix /api/v1/admin/support/tickets/. All require JWT. Vendor context comes from the current OWNER membership. Customer and vendor tickets have distinct ownership. Foreign ticket and attachment IDs return 404.

| Method and suffix from the ticket prefix | Behavior |
| --- | --- |
| GET / | List tickets. Supports page, page_size, category and status. |
| POST / | Customer or vendor creates a ticket with category, subject and body. |
| GET /{ticket_id}/ | Read ticket status and summary. |
| GET /{ticket_id}/messages/ | Read the paginated thread from oldest to newest. |
| POST /{ticket_id}/messages/ | Append body to an open or in-progress ticket. Staff messages have admin_reply=true. |
| GET /{ticket_id}/attachments/ | List paginated attachment metadata. |
| POST /{ticket_id}/attachments/ | Customer or vendor uploads file as multipart. PDF, PNG and JPEG require private storage and a clean malware scan. |
| GET /{ticket_id}/attachments/{attachment_id}/download/ | Stream a private audited attachment. |
| POST /{ticket_id}/status/ | Admin sends target. The allowed path is OPEN ? IN_PROGRESS ? RESOLVED ? CLOSED. |

Categories are ORDER, PAYMENT, RETURN, PAYOUT, LISTING and OTHER. Admin routes use explicit support.ticket.view, support.ticket.reply, support.ticket.manage and support.attachment.view grants. Admin downloads also require media.private.view. Support grants are excluded from broad role seeding. Responses are private and non-cacheable.

The internal collect_business_alerts command accepts an aware ISO 8601 --start and --end for a completed window of up to seven days. Overlapping collection runs deduplicate by event and source. The collector reads authoritative order, shipment, return, refund, KYC, listing and stock evidence and has no external transport. It derives low-stock alerts from physical stock movements that cross the configured threshold and still have low available stock at collection time. Shipped alerts carry the scoped shipment tracking path. A refund requires matching processed provider evidence and a verified captured attempt. FIN-2 payout preparation and UTR observations cannot generate a payout release alert.

Email OTP and phone OTP verification continue on their existing paths. COM-1 adds request adapters for Resend, MSG91 SMS templates and WhatsApp Business templates, including ephemeral OTP payloads. External delivery stays disabled. Activation requires approved sender identities, templates, credentials, WhatsApp consent, trusted tracking origin, and a wired delivery worker with retry controls. No OTP values or contact details are stored in the business alert queue.

[MSG91 SMS flow](https://docs.msg91.com/sms/send-sms) ? [Resend email API](https://resend.com/docs/api-reference/emails/send-email) ? [WhatsApp Business API](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview)
