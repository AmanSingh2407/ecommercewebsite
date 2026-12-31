# Razorpay Phase 2 — Webhook security and processing

This phase uses synthetic events and short-lived test secrets. Provider reads are simulated. Actual Razorpay Test Mode delivery, Dashboard registration, public HTTPS routing, and live provider reconciliation are pending.

## Components inspected

- [URL mount](../../backend/config/urls.py) and [payments routes](../../backend/payments/urls.py) register `POST /api/v1/payments/webhooks/razorpay/`.
- [Ingress view](../../backend/payments/views.py) requires JSON, reads a bounded raw body, and passes the Razorpay signature and event ID headers to ingress. Its HTTP 200 is an acknowledgement of receipt or a duplicate, before settlement.
- [Webhook ingress and worker](../../backend/payments/webhooks.py) validate the signature over the original bytes, check account and mode, and store normalized evidence. The worker claims due events with a PostgreSQL row lock and lease, reads provider data outside the transaction, and then updates event and financial state inside a transaction.
- [Event model](../../backend/payments/models.py) stores the digest and normalized facts. Event identity is scoped to gateway, mode and event ID. The processed payment and attempt links are write-once.
- [Settlement](../../backend/payments/settlement.py) compares the provider payment ID and order ID to the requested payment and stored order. It checks related fields such as receipt, amount, currency, paid status and amount due before allocation. [Marketplace processing](../../backend/payments/marketplace_services.py) has a separate finalizer after the shared provider-read checks.
- [Gateway checkout signature validation](../../backend/payments/gateways/razorpay.py) uses the stored gateway order ID and payment ID with the Razorpay API key secret. Webhook signing uses its own secret and covers the raw body.
- [Worker management command](../../backend/payments/management/commands/process_payment_events.py) runs a bounded batch. The project Compose file has no dedicated service for this command.

## Verification results

**30 tests passed** in the final run. This comprised three loopback HTTP scenarios, one read-only SDK checkout-signature test, and 26 existing settlement tests. Django system checks passed and the disposable database, containers and network were removed.

An initial supplemental checkout-signature fixture enabled initiation inside its test process with the provider HTTP call mocked and external egress blocked. The final run replaced that fixture with the read-only gateway signature case. Initiation and refunds stayed off throughout the final run. The persistent development database and feature flags were untouched. No tunnel or Dashboard entry was created.

The existing backend image supplied Django 6.1.3 and installed dependencies. Current workspace Python packages were mounted read-only, including the workspace migrations. The test database was created fresh on disposable PostgreSQL. The app and database ran on an internal Docker network with no host-published ports. The backend received no existing Razorpay credentials. All provider reads used synthetic fixtures.

| Scenario | Observed outcome |
| --- | --- |
| Valid signature | POST returned 200. PostgreSQL held one RECEIVED event and no payment attempt before processing. |
| Invalid or missing signature | Both returned 401. The existing suite also rejected a change to the signed body bytes. |
| Signed event for another account | 403. |
| Signed malformed JSON or missing event ID | 400. Non-JSON media type returned 415. |
| Duplicate delivery | Identical event ID and body returned 200 with one inbox row, both before and after processing. Same ID with a different signed body returned 409. |
| Unsupported signed event | Returned 200, persisted as IGNORED and eligible for no worker claim. |
| Evidence minimization | Existing tests verified the stored normalized fields, excluding the synthetic email from the normalized data. |
| Successful processing | Running the real bounded management command marked the event PROCESSED, linked the expected payment and attempt, and confirmed the fixture order once. One settlement attempt and one confirmation entry existed, with the reservation consumed once. Re-delivery produced no new settlement. |
| Wrong provider order | A signed event encountered a simulated provider payment belonging to an unrelated gateway order. The event entered RETRY_PENDING without attaching a payment or attempt. The intended order stayed unconfirmed, the capture amount remained zero, and its reservation stayed ACTIVE. |
| Transaction rollback and retry | An injected IntegrityError on the final event write rolled back settlement, capture, and reservation changes. The event became RETRY_PENDING. After its retry became due, it reached PROCESSED on attempt two with exactly one settlement. |
| Additional worker cases | The existing suite covered inbox storage failure and size cap, timeout to dead letter, authorized retry, stale lease handling, pending provider visibility, amount and currency mismatches, duplicate callback-versus-worker race, and ingest-only refund observations. |

The transaction and unrelated-payment cases exercised the legacy settlement finalizer. The marketplace-specific finalizer was inspected and is still a separate functional test target. The simulated tests leave actual delivery, provider-side order state and API payload compatibility open.

## Exact configuration for external Test Mode delivery

Configure these settings on the isolated backend only.

| Setting | Required value or use |
| --- | --- |
| `RAZORPAY_MODE` | `test` |
| `RAZORPAY_ACCOUNT_ID` | The exact `acc_…` from the Test Mode merchant event |
| `RAZORPAY_WEBHOOK_SECRET` | A dedicated secret matching the value entered for the webhook in Razorpay. The application rejects reuse of the API key secret or Django `SECRET_KEY`. |
| `RAZORPAY_PREVIOUS_WEBHOOK_SECRET` | Leave blank unless handling retries during an approved signing-secret rotation. |
| `PAYMENTS_DEFAULT_GATEWAY` | `razorpay` for the worker |
| `PAYMENTS_VERIFICATION_ENABLED` | `True` for read-only provider verification |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | Use the existing test pair verified in Phase 1 for the worker. Ingress can authenticate and queue independently of those API credentials. |
| `RAZORPAY_CONNECT_TIMEOUT_SECONDS`, `RAZORPAY_READ_TIMEOUT_SECONDS` | Defaults `5` and `15` seconds. |
| `PAYMENTS_ONLINE_ENABLED`, `PAYMENTS_REFUNDS_ENABLED` | Keep `False` for initial delivery verification. |
| `MARKETPLACE_*_ENABLED` | Keep persistent flags unchanged. The isolated ingress was tested with the marketplace flags off. |

The application expects `Content-Type: application/json`, `X-Razorpay-Signature`, and `X-Razorpay-Event-Id`. Keep the raw request body and the two headers intact through the proxy. Default ingress cap is 262,144 bytes. Worker defaults are eight tries, 30-second starting backoff, 300-second lease, and batch size 50. [Django settings](../../backend/config/settings.py) · [Razorpay signature validation and delivery behavior](https://razorpay.com/docs/webhooks/validate-test)

### Webhook-only HTTPS route

1. Run a dedicated proxy sidecar on the same Docker network as the isolated backend. Name the backend `isolated-backend` on that network and include it in that Django instance's `ALLOWED_HOSTS`. Publish only the proxy as `127.0.0.1:18081:8080`. Use no host port mapping for the backend or PostgreSQL.
2. Use a dedicated Nginx server block like the following. This example uses the default Django payload cap.

```nginx
server {
    listen 8080 default_server;
    server_name _;
    access_log off;
    client_max_body_size 256k;

    location = /api/v1/payments/webhooks/razorpay/ {
        if ($request_method != POST) { return 405; }
        proxy_set_header Host isolated-backend;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Razorpay-Signature $http_x_razorpay_signature;
        proxy_set_header X-Razorpay-Event-Id $http_x_razorpay_event_id;
        proxy_pass http://isolated-backend:8000;
    }

    location / {
        return 404;
    }
}
```

3. Test the proxy locally first. Other paths such as `/admin/` and `/api/schema/` should return 404, GET on the exact webhook path should return 405, and a JSON POST without signing headers should reach Django and return 401 after the signing configuration is present. Start the authorized tunnel against the proxy listener only with `ngrok http 127.0.0.1:18081 --inspect=false`. Use the HTTPS hostname it assigns. Keep request body and header capture off in the tunnel's observability settings as well. These are setup instructions for the next phase. [ngrok CLI](https://ngrok.com/docs/gateway/agent/cli)
4. In the Razorpay Dashboard, switch to **Test Mode**, open **Account & Settings → Webhooks → Add New Webhook**, and enter `https://<tunnel-host>/api/v1/payments/webhooks/razorpay/`. Enter the dedicated signing secret and select `payment.authorized`, `payment.failed`, `payment.captured` and `order.paid` for payment lifecycle tests. Keep refund events out of the first external test. The code also recognizes `refund.created`, `refund.processed` and `refund.failed` for separate refund observation tests. Optionally configure an alert email. Save only when external registration is authorized. [Razorpay Payments webhook setup](https://razorpay.com/docs/webhooks/setup-edit-payments)
5. For the first authorized delivery, allow the isolated worker outbound HTTPS access to api.razorpay.com for provider reads. Observe the provider attempt, the HTTP acknowledgement, one stored event row, and worker processing with `python manage.py process_payment_events --limit 1` inside the isolated backend. An acknowledgement alone does not confirm settlement. Disable the test webhook and stop the tunnel at the end of the session.

## Recommended Phase 3

First exercise real Razorpay Test Mode delivery using the webhook-only HTTPS endpoint. Compare the provider's delivery status with the isolated inbox and worker results. Use an authorized, existing matched sandbox fixture where available. A new sandbox checkout and the marketplace finalizer should be tested separately once approved sandbox order fixtures and their seller, inventory and configuration prerequisites are in place. Keep refunds out of the initial delivery phase.


