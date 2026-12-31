# Razorpay Phase 3 — Actual Test Mode webhook delivery verification

**Status: public tunnel approved, but public HTTPS validation is blocked by tunnel DNS. Dashboard setup and actual delivery are pending.** This report separates the isolated proxy preflight from actual Razorpay delivery. The previous phases established Test Mode API credential acceptance and synthetic webhook processing. This phase has zero actual Razorpay deliveries or payment mutations.

## Preflight and prerequisites

- Reviewed the [Phase 2 report](razorpay_webhook_core_verification.md), [ingress view](../../backend/payments/views.py), [event ingress and worker](../../backend/payments/webhooks.py), [event model](../../backend/payments/models.py#L387), [verification gateway](../../backend/payments/gateways/razorpay.py), and [marketplace finalizer](../../backend/payments/marketplace_services.py#L743).
- The existing Test Mode API key pair was present in the workspace secret file. Phase 1's successful HTTPS authentication is the provider acceptance evidence. No duplicate Razorpay authentication call was made in this preflight.
- The workspace lacks an actual Razorpay account ID and webhook secret. Authenticated Razorpay Dashboard access is unavailable in this session. The account ID and secret used for proxy preflight are disposable synthetic values. They do not represent a Razorpay account or a Dashboard registration.
- End-to-end settlement requires an authorized, existing Test Mode payment and the corresponding legitimate local order/payment snapshot in isolated PostgreSQL. Match the exact account, gateway mode, provider order ID, provider payment ID, receipt, integer minor-unit amount, currency, and order and payment state. A captured event also requires a provider order in PAID state with zero due and the exact amount paid. The local order must still be payable, with valid reservations if confirmation is expected. Historical, expired or already-settled fixtures may support receipt/reconciliation observations, with a different expected financial outcome. [Provider fetch and allocation checks](../../backend/payments/settlement.py#L64)
- If an authorized existing delivery or matched snapshot is unavailable, milestone verification requires a separate approval for isolated sandbox payment initiation. A signed unrelated event can be accepted into the inbox, then rejected for allocation by the worker. No manual payment-state edits or imported production data should be used as a substitute.

## Isolated HTTP preflight

The isolated stack reused the current backend image for dependencies and mounted the latest workspace app packages read-only. PostgreSQL started with an empty database on temporary storage. Django migrated that database, passed system checks and served the internal readiness route. The verification gateway accepted the injected Test Mode configuration locally. No provider HTTP calls were made. Online initiation, refunds and marketplace flags were off.

| HTTP request through the internal Nginx sidecar | Observed |
| --- | --- |
| GET Swagger | 404 |
| GET Django Admin | 404 |
| POST account login | 404 |
| GET webhook path | 405 |
| POST unsigned JSON | 401 |
| POST JSON with invalid signature | 401 |
| POST 262,145-byte body | 413 |
| Concurrent burst to webhook path | 429 observed; accepted-rate unsigned requests returned 401 |

There were no host-published ports. These are internal HTTP results. Razorpay delivery, public TLS, and Dashboard configuration were not exercised. Captured backend output was checked for the injected secret values, and Docker log storage was disabled.

## Proposed public exposure — approval required

Use a dedicated Nginx sidecar. Publish only its listener as `127.0.0.1:18081:8080` on the host, with Django and PostgreSQL unpublished. The external HTTPS endpoint terminates TLS on port 443 and forwards only through this listener. The Nginx preflight uses an exact path match and method allowlist, the original body, preserved signature and event ID, a 256 KiB limit, and a 5 requests/second limit with burst 10 and status 429. The limiter uses the immediate peer address, so traffic from a single tunnel agent shares the bucket. Keep access logs and body/header inspection off at the proxy and tunnel. Any retained operational evidence should contain redacted IDs, statuses and timings only. Use a dedicated production-like network with the narrow outbound HTTPS access required for worker reads from `api.razorpay.com` after approval.

```nginx
limit_req_zone $binary_remote_addr zone=razorpay:1m rate=5r/s;

server {
    listen 8080;
    access_log off;
    error_log /dev/null crit;
    client_max_body_size 256k;

    location = /api/v1/payments/webhooks/razorpay/ {
        if ($request_method != POST) { return 405; }
        limit_req zone=razorpay burst=10 nodelay;
        limit_req_status 429;
        proxy_set_header Host isolated-backend;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Razorpay-Signature $http_x_razorpay_signature;
        proxy_set_header X-Razorpay-Event-Id $http_x_razorpay_event_id;
        proxy_pass http://isolated-backend:8000;
    }

    location / { return 404; }
}
```

The zone declaration belongs in the Nginx `http` block. Allow `isolated-backend` in that Django instance's hosts. After explicit approval, an HTTPS tunnel could target this listener using `ngrok http 127.0.0.1:18081 --inspect=false` with cloud traffic inspection and payload retention also disabled. Recheck public 404s for Admin, Swagger, schema and authentication, 405 for non-POST on the webhook path, and 401 for unsigned JSON with complete signing configuration before asking the operator to save the endpoint. [ngrok CLI](https://ngrok.com/docs/gateway/agent/cli) · [Razorpay webhook endpoint requirements](https://razorpay.com/docs/webhooks)

## Required manual Razorpay Dashboard steps

1. In the Razorpay Dashboard for the account owning the verified test key, select **Test Mode** from the mode selector. Confirm the selected merchant in the upper-right account/profile area. Locate the **Account ID / Merchant ID** there. The webhook integration specifically requires the exact `acc_…` value in the signed event's `account_id`. Confirm it against trusted Razorpay account metadata or an existing authorized Test Mode event visible privately in the Dashboard. If the console only displays a different merchant identifier, obtain the exact webhook account ID from the account owner or Razorpay before proceeding.
2. Set a dedicated signing secret in a private configuration channel for the isolated backend. Enter that same value in the Dashboard webhook secret field. Use a secret distinct from the API key secret and Django `SECRET_KEY`. Leave the previous-secret setting blank for a fresh registration. Send only confirmation of completion in chat, with no credential values.
3. After public tunnel approval and a reachable HTTPS URL, open **Account & Settings → Webhooks** under **Website and app settings**, then **Add New Webhook**. Enter `https://<approved-tunnel-host>/api/v1/payments/webhooks/razorpay/` and the signing secret. Select only `payment.authorized`, `payment.failed`, `payment.captured`, and `order.paid` for this phase, then save the Test Mode endpoint. The backend also supports `refund.created`, `refund.processed` and `refund.failed`, which are outside Phase 3.
4. Confirm the webhook is active in Test Mode and whether an authorized existing Test Mode delivery is available for provider-side redelivery. A delivery retry must come from Razorpay for the actual-delivery proof. Keep any private event or matched fixture identifiers in the controlled test environment. [Razorpay Dashboard setup](https://razorpay.com/docs/webhooks/setup-edit-payments) · [Razorpay delivery and idempotency](https://razorpay.com/docs/webhooks/validate-test)

| Isolated setting | Required configuration for actual delivery |
| --- | --- |
| `RAZORPAY_MODE` | `test` |
| `RAZORPAY_ACCOUNT_ID` | Exact provider account ID from trusted Test Mode evidence |
| `RAZORPAY_WEBHOOK_SECRET` | Dedicated account webhook endpoint secret |
| `RAZORPAY_PREVIOUS_WEBHOOK_SECRET` | Blank unless approved rotation requires overlap |
| `PAYMENTS_DEFAULT_GATEWAY`, `PAYMENTS_VERIFICATION_ENABLED` | `razorpay`, `True` for worker GETs |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | Existing verified Test Mode pair injected privately |
| `PAYMENTS_ONLINE_ENABLED`, `PAYMENTS_REFUNDS_ENABLED` | `False` during Phase 3 |

## Actual delivery and reconciliation evidence

| Requested evidence | Status |
| --- | --- |
| Actual Razorpay Test Mode delivery and HTTP acknowledgement | Blocked by tunnel approval, account/secret configuration and manual Dashboard registration |
| Actual account/signature validation and replay deduplication | Pending a provider event and provider redelivery |
| PostgreSQL event persistence, worker job and state transition | Pending an authorized external delivery. No Phase 3 signed event was ingested in preflight. |
| Matching reconciliation against provider payment/order | Blocked by missing matched sandbox fixture in the disposable database |
| Unrelated payment denial, transaction integrity and retry under actual delivery | Pending actual external testing. Phase 2 contains isolated synthetic and fault-injection evidence. |

On resumption, record the redacted Dashboard delivery attempt and HTTP response, then inspect the event row for signature verification time, one stable identity/digest, and processing status. Use `python manage.py process_payment_events --limit 1` only after provider-read authorization for that isolated stack. Record matched attempt, provider verification, settlement count and any required retry. For a supported unrelated event, confirm no local order or stock is changed. A duplicate provider delivery should acknowledge the existing inbox row. Database counts and order-state evidence should be captured before cleanup.

## Marketplace finalizer — blocked

An actual marketplace fixture requires a legitimately eligible seller, approved `VENDOR_DEFAULT_COMMISSION_RATE`, operator-approved evidence and active shipping warehouse, a moderated sellable offer, positive tracked inventory, and eligible customer/address/shipping configuration. Marketplace shipping and an approved warehouse allocation policy apply to trusted selection where used. The customer workflow uses the public catalog, cart, checkout, orders and payments marketplace gates as appropriate. For new online initiation it additionally needs separate approval for `PAYMENTS_ONLINE_ENABLED=True` in the isolate.

The finalizer requires a pending marketplace parent with a converted checkout, pending suborders, and unexpired ACTIVE stock holds that match each item, offer, quantity and suborder warehouse. Payment, reservation consumption, and order confirmation are guarded by a transaction/savepoint. Capture observed after expiry or with mismatched evidence can leave reconciliation-required evidence without allocating settlement. Read-only worker processing can operate independently of customer-facing flags for an already valid fixture. The isolate has no authorized matched fixture, approved seller commission value, or approved payment initiation in this phase. [Marketplace prerequisites and finalization](../../backend/payments/marketplace_services.py#L117) · [Checkout allocation](../../backend/checkout/marketplace_services.py#L242) · [Commission configuration guard](../../backend/vendors/services.py#L191)

## Cleanup and recommended Phase 4

The isolated app, proxy, PostgreSQL container, and internal network were removed after preflight. Persistent backend, PostgreSQL and Nginx container IDs, start times, and restart counts matched before and after. No persistent database changes were made. No public tunnel or temporary Dashboard registration was created.

After actual Phase 3 delivery verification, obtain approval before disabling or deleting the temporary Dashboard webhook. Stop the tunnel, remove the disposable environment and confirm persistent deployment health and identity. Phase 4 should be an explicitly approved isolated marketplace sandbox checkout and settlement test with approved commission and seller fixtures. Keep refund execution in a separate authorized phase.

## Approved tunnel attempts

The approved configuration was launched twice. The isolated database migrated, Django passed checks, and the loopback proxy returned 404 for Admin, Swagger, schema, and login, 405 for webhook GET, 413 for an oversized body, and 503 for webhook JSON POST while the actual account ID and signing secret were unset. Payment initiation, refunds and marketplace flags stayed off.

Ngrok and its client credentials were unavailable on the host. Cloudflare Quick Tunnel registered an edge connection and assigned a hostname, but both host and container HTTPS probes failed DNS resolution. A direct DNS-over-HTTPS query to Cloudflare returned NXDOMAIN for the assigned hostname. Neither attempt produced a usable public URL. The temporary clients, proxies, backends, databases and networks were removed. No Dashboard registration or actual delivery took place.

To resume, provide access to an authenticated ngrok agent or an approved named HTTPS tunnel privately. After a reachable public URL passes the route checks, complete the Dashboard steps above. Keep the signing secret separate from the API key and provision it only into the isolated backend.
