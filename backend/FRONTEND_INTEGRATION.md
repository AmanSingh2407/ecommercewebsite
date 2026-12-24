# MindManthan backend integration checkpoint

This is a development API snapshot. COD checkout and staff collections are available. New online orders, initiation and retry are disabled by default. Refund execution is Test Mode only and disabled by default. Placeholder module indexes, admin pages, the documentation UI and router roots are outside the generated business API inventory.

## Frontend development release

Start with the [Docker setup and initial data instructions](../README.md). The supported development flow is COD. **Online payments and refund execution are disabled pending financial hardening and testing.** Treat gateway workflows below as contract references. Do not submit gateway requests, run payment workers or send simulated provider webhooks against this checkpoint.

The API includes 231 operations across 146 paths, including 29 payment operations. The 240 Postman entries include variants. Use the full collection and a private environment with base_url set to http://127.0.0.1:8000. Customer payment and refund reads are scoped to the signed-in shopper. Staff operations under /api/v1/payments/admin/ require separate staff credentials and action permissions. Never place staff credentials in a storefront. Payment history may be empty until an order exists.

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

Paid cancellation orchestration, continued fulfillment after partial refunds, exceptional capture recovery, independent manual COD disbursement evidence, financial audit hardening, Returns, Exchange and RMA are pending. Comprehensive regression and fresh deployment verification are separate release gates. Email, SMS and Google sign-in require additional configuration. Do not assume placeholder modules provide business workflows.

## Optional native backend setup

Use Python 3.12+ compatible with the pinned dependencies and a dedicated PostgreSQL development database. On Windows, from the repository root:

```powershell
Set-Location backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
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
- Import MindManthan_Full_API_Postman_Collection.json and MindManthan_Local.postman_environment.example.json. The smaller Auth collection is optional. Duplicate the example as a private local environment. Keep values local, do not sync secrets or export them into source control. Use the ignored *.postman_environment.json suffix for local exports.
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
