# Phase 4J — Payment Concurrency Stability and Genuine Webhook Readiness

**Final status: BLOCKED for genuine Test Mode webhook delivery.** Tasks 1 and 2 are complete. The legacy race passed all 30 targeted trials and passed again in the full 140-test regression run. The earlier failure was not reproduced. Three private webhook checks passed. The operator approved Task 3, but its required access was unavailable.

Tasks 1 and 2 cover isolated concurrency testing and private webhook readiness. Task 3 requires explicit approval before public exposure or Razorpay Dashboard changes. Phase 4I’s 17 synthetic passes and 139 regression passes with one skip are retained as prior results.

## Legacy concurrency investigation

The Phase 4I first run failed at `TrustedSettlementTests.test_callback_races_worker` when `future.result()` propagated `PaymentError` with code `payment_unavailable` from the legacy callback. The exception wrapper converts a Django `DatabaseError` to that code and masks the original database exception. The Phase 4I full rerun passed. The exact PostgreSQL error for the first execution was not retained. [Phase 4I evidence](payment_defect_fix_report.md) · [Exception wrapper](../../backend/payments/services.py) · [Original race test](../../backend/payments/test_settlement.py)

Phase 4J runs 30 instances of the unchanged test method. Each instance uses the same two-thread barrier, separate Django database connections and full paid-once assertions. Each fixture is recreated and cleaned up by Django’s `TransactionTestCase`. PostgreSQL 16.16 is disposable, the workspace source is mounted read-only, and the network namespace has no external egress. The run records UTC start/end timestamps and results by trial and enables PostgreSQL lock-wait logging. There are no reruns within a trial, added sleeps, altered assertions, or application edits.

**Targeted batch: 30 passed, 0 failed, 0 skipped in 60.286 seconds.** Trials 01–10, 11–20 and 21–30 each passed 10 of 10. The measured window was 2026-12-30 00:36:23–00:37:23 IST. PostgreSQL logged no deadlock, lock timeout, or serialization failure matching this run’s diagnostic filter. A preliminary runner invocation stopped before executing any trials because it omitted Django’s required system-check database argument. The 30-trial run corrected that harness argument.

The historical exception places the failure on a database operation in legacy callback settlement. The test’s barrier passed far enough for the historical callback to enter `_apply`; a broken barrier would have raised a different exception. The missing original PostgreSQL diagnostic and the clean targeted batch leave the exact cause unconfirmed. The source review found the callback locks the customer before the order and payment, while the worker claims and locks the inbox event before the order and payment. These are observed lock paths. They do not establish a deadlock without a wait graph or a reproduction. [Legacy settlement and lock acquisition](../../backend/payments/settlement.py) · [Webhook lease acquisition](../../backend/payments/webhooks.py)

**Regression context replay: 139 passed, one expected audit-connection skip, zero failures in 272.029 seconds.** The same legacy race passed in its original suite context, bringing the Phase 4J total to 31 successful executions. Both runs used PostgreSQL lock logging. No new application defect was confirmed, and the original cause cannot be assigned specifically to locking, timing or another database failure on the available evidence. The diagnostic, signing and regression test databases were destroyed. Docker listed no remaining Phase 4J containers or networks. No application source, persistent settings or Git history changed.

## Webhook receiver and signing configuration

The existing ingress is `POST /api/v1/payments/webhooks/razorpay/`, with the trailing slash. It accepts bounded `application/json` and authenticates the exact request bytes with `X-Razorpay-Signature`, using a distinct HMAC-SHA256 signing secret. It checks the account, Test Mode and `X-Razorpay-Event-Id`. The database stores a digest and normalized evidence. A matching repeated event ID and digest returns HTTP 200 and a changed body with the same ID returns HTTP 409. The worker independently looks up provider facts outside its lease transaction and routes to the legacy or marketplace settlement service by the local order scope. HTTP 200 confirms receipt. Read the inbox result and settlement rows to verify payment effects. [Route](../../backend/payments/urls.py) · [Ingress](../../backend/payments/views.py) · [Worker and signing](../../backend/payments/webhooks.py) · [Razorpay validation](https://razorpay.com/docs/webhooks/validate-test)

| Isolated setting | Required value or source |
|---|---|
| `RAZORPAY_MODE` | `test` |
| `RAZORPAY_ACCOUNT_ID` | Exact account ID for the approved Test Mode account, in `acc_…` form. Must match signed event account ID. |
| `RAZORPAY_WEBHOOK_SECRET` | Fresh random secret used for this temporary endpoint and injected into only the disposable receiver. Use a value distinct from `SECRET_KEY` and the Razorpay API key secret. |
| `RAZORPAY_PREVIOUS_WEBHOOK_SECRET` | Empty for a new temporary endpoint. Retain an old secret only if an authorized rotation requires verification of older deliveries. |
| Worker and checkout | `PAYMENTS_VERIFICATION_ENABLED=True`, `PAYMENTS_DEFAULT_GATEWAY=razorpay` and the approved matching Test Mode API key pair. Enable online initiation and the marketplace fixture flags only in the disposable checkout environment. Keep refunds disabled. |

Read-only checks found no Razorpay account ID or current/previous webhook secret in either backend env file. `zrok2`, `zrok`, `ngrok` and `cloudflared` were unavailable on PATH. An authenticated Dashboard session and a public endpoint have not been established for this phase.

**Private webhook checks: 3 passed in 11.805 seconds.** The synthetic PostgreSQL tests verified the current and previous test secrets, unauthorized and malformed payload rejection, duplicate and conflicting event IDs, worker routing to marketplace settlement, and convergence of the callback/webhook race on one settlement and fulfillment movement. These were test-secret and synthetic provider observations, with no public listener or genuine deliveries.

## Temporary HTTPS route after approval

Use an authenticated **zrok2 temporary public share** pointed at an isolated Nginx sidecar on `127.0.0.1:18081`. Razorpay currently documents zrok for localhost and lists `ngrok.io` among blocked domains. The Phase 3 Cloudflare quick-tunnel attempt did not produce a publicly resolvable hostname. [Razorpay localhost guidance](https://razorpay.com/docs/webhooks/validate-test) · [zrok HTTP sharing](https://netfoundry.io/docs/zrok/how-tos/shares/share-http-proxy/) · [Phase 3 tunnel evidence](razorpay_webhook_hardening_verification.md)

```powershell
zrok2 share public --headless http://127.0.0.1:18081
```

Publish only the sidecar to host loopback. The proxy must forward only the exact webhook path and POST method, preserving the raw body and both Razorpay headers. Deny all other paths and methods at the proxy. Cap request bodies at 256 KiB, rate-limit bursts, keep request bodies and headers out of logs, and leave web app, checkout launcher and PostgreSQL outside the tunnel. Use synthetic fixture identities. Provider TLS termination occurs at the tunnel frontend. Use an organization-approved zrok environment that meets its metadata and retention requirements. [Phase 3 proxy configuration and internal preflight](razorpay_webhook_hardening_verification.md) · [zrok public frontend visibility](https://github.com/openziti/zrok/blob/main/website/docs/concepts/personalized-frontend.md)

Before Dashboard registration, check public DNS and HTTPS from outside the listener. Expect unsigned POST to the exact path to return 401 with the signing configuration loaded, GET on that path to return 405, and `/api/docs/`, `/api/schema/`, `/admin/`, account and checkout paths to be denied. Verify no host port exposes the disposable database. Stop the share if the preflight fails.

## Exact Dashboard steps after approval

1. Open the designated Razorpay account and switch the Dashboard to **Test Mode**. Go to **Accounts & Settings → Website and app settings → Webhooks → + Add New Webhook**.
2. Enter `https://<temporary-share-host>/api/v1/payments/webhooks/razorpay/`. Enter the fresh secret already provisioned to the disposable receiver and the approved alert email if required.
3. Under **Active Events**, select `payment.authorized`, `payment.captured`, `payment.failed` and `order.paid`. Leave unrelated events unselected. Click **Create Webhook** and confirm that this exact temporary URL is enabled in Test Mode. Complete any Dashboard confirmation in the authorized session. [Razorpay Dashboard steps](https://razorpay.com/docs/webhooks/setup-edit-payments)
4. Create one fresh payable synthetic marketplace order and complete official Razorpay Test Mode Checkout. Record sanitized event IDs and HTTP responses. In the disposable browser harness, hold the genuine callback in memory until the inbox records and the worker processes a signed capture, then submit it to the customer verification endpoint. Use `python manage.py process_payment_events --limit 20` in the disposable backend while the reservation is valid. Verify capture amount, INR, provider order/payment IDs, order and vendor suborder confirmation, one settlement record and one stock consumption. The callback must return the same settlement without a second fulfillment movement. If Razorpay provides a repeat delivery, compare event IDs before claiming inbox deduplication. A repeat with a new ID can verify settlement idempotency. Keep any local replay of authentic bytes clearly identified separately from provider redelivery. [Razorpay event delivery and retries](https://razorpay.com/docs/webhooks)
5. Delete the exact temporary Dashboard webhook in Test Mode, stop the share and remove its isolated containers, database and temporary secrets. Confirm the endpoint is gone and save only redacted evidence. [Razorpay webhook removal](https://razorpay.com/docs/webhooks/setup-edit-payments#delete-a-webhook)

## Task 3 access check and cleanup

The operator approved temporary exposure of the single webhook route, one temporary Test Mode registration and one disposable payment. The approval required stopping if approved zrok access or authenticated Test Mode Dashboard access was unavailable.

- **Approved zrok environment unavailable.** Neither `zrok2` nor `zrok` resolved on PATH. The checked local installation and environment locations had no agent or environment file, and the checked process environment variables disclosed no configured access. No alternate provider was used.
- **Authenticated Dashboard access unavailable to this session.** There was no connected Razorpay Dashboard or browser tool and no active browser debugging endpoint in the checked Chrome or Edge profiles. This does not establish whether the operator is signed in locally. The checked backend configuration still did not supply a Razorpay account ID or webhook secret.
- **Genuine evidence and cleanup.** Execution stopped before provisioning a stack, starting a tunnel, registering a webhook or creating another payment. No genuine webhook delivery, signature verification or payment settlement was observed in Task 3. Read-only Docker checks returned no Phase 4J containers, networks or volumes. There was no Task 3 tunnel or Dashboard entry to remove. No credentials, signing secrets or payment payloads were logged, and no application source, production configuration or Git history changed.

To unblock Task 3, make an approved zrok environment and authenticated access to the designated Razorpay Test Mode Dashboard available through an authorized channel.
