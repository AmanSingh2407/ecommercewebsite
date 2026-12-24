# Test Mode settlement and webhook recovery

## Activation boundaries

Customer checkout remains COD only. Keep PAYMENTS_ONLINE_ENABLED=False.
PAYMENTS_VERIFICATION_ENABLED defaults to True so existing obligations can still be checked
when initiation is off. Set it to False for an explicit read shutdown. The separate
verification client only permits HTTP GET while in Test Mode. No capture,
refund or payment creation is available through that client.

The POST endpoint /api/v1/payments/webhooks/razorpay/ requires application/json,
X-Razorpay-Signature and X-Razorpay-Event-Id. Configure a separate Test Mode webhook
secret and the expected RAZORPAY_ACCOUNT_ID privately before registering it. Use the
previous webhook secret only during the provider retry window. Do not share webhook
secrets across modes or with API credentials. PAYMENTS_WEBHOOK_MAX_BYTES defaults to 262144 (256 KiB).
Apply an equivalent reverse-proxy size limit and rate limiting without logging request
bodies or signatures. Successful acknowledgment only means receipt was recorded.

## Processing

Signed payment.authorized, payment.failed, payment.captured and order.paid notifications
are stored as normalized evidence. refund.created, refund.processed and refund.failed keep
the provider refund and payment IDs, amount, currency and digest in the same leased queue.
The worker fetches a refund by ID and checks the local execution intent, receipt,
capture, amount and currency before settlement. Staff with payments.webhook.retry
can requeue a historical IGNORED / REFUND_DEFERRED event individually through
the webhook retry endpoint. Review the local refund first. Unmatched events
go through bounded retries and dead-letter review. No replay creates a refund. Other signed events are recorded as IGNORED.
Repeated IDs with identical bytes are acknowledged. Conflicting payloads return 409.
No raw payload or instrument details are retained. The signature covers the exact body.
Event IDs do not authorize settlement.

After separate approval for provider reads, the process_payment_events management command
can be scheduled by an authorized operator. No worker is installed or scheduled automatically.
It claims up to 50 events by default, one short transaction per claim. Each processing lease
lasts five minutes. Verification calls run outside transactions. The worker checks the
lease again under lock and commits settlement and event completion together.
PAYMENTS_WEBHOOK_LEASE_SECONDS defaults to 300. PAYMENTS_WEBHOOK_BACKOFF_SECONDS defaults
to 30 and doubles per retry up to one day. PAYMENTS_WEBHOOK_MAX_TRIES defaults to 8,
after which a failed attempt reaches DEAD_LETTER.
Monitor overdue RECEIVED, PROCESSING, RETRY_PENDING, DEAD_LETTER and REVIEW_REQUIRED records.
A worker crash leaves a reclaimable lease. Database errors must be investigated before retry.

## Trusted operations

- verify_payment accepts order, actor, reported_order_id, payment_id and signature.
  It checks the customer and the stored provider order ID before fetching provider evidence.
  The owner-only POST /api/v1/payments/{id}/verify/ delegates to this service.
- reconcile_online_payment accepts order, actor and payment_id. It requires
  payments.transaction.reconcile and reuses the same capture rules.
- recover_gateway_order accepts order, actor and gateway_order_id with the same permission.
  It checks a known provider ID against a committed UNKNOWN intent, receipt, amount and
  currency. It never creates another provider order. Verify the payment separately.
- reconcile_batch accepts actor, optional after (the last local payment UUID) and limit.
  It requires staff with payments.transaction.reconcile. It returns payment UUID and status
  pairs. PAYMENTS_RECONCILIATION_BATCH_SIZE defaults to 50 and limits both the scan and
  the default event worker batch. Scan existing Test Mode online payments in UUID order.
  Continue after the final UUID until an empty page. For known orders, provider payment
  IDs come from Fetch Payments for an Order. Each is fetched individually for verification.
  Stale CREATING entries older than five minutes are held as UNKNOWN. Investigate
  PROVIDER_ID_REQUIRED manually using the stored receipt before calling recover_gateway_order.
  Review ledger conflicts and exceptional captures without forcing financial corrections.
- event_status requires payments.webhook.view. requeue_event requires payments.webhook.retry.
  Both accept actor and the local event UUID as event_id. Requeue preserves attempt count
  and grants one additional try. Existing grants are unchanged.

Only a matching, unrefunded capture and fully paid provider order can settle. The
transaction locks the order, payment and attempt before coordinating inventory and
reservations. It records one winner, payment capture, order confirmation, paid status
and inventory consumption. Authorization does not confirm the order. A delayed failure
cannot downgrade an accepted capture. A second actual capture, late receipt, mismatch
or unavailable stock requires review. Never replay a quarantined receipt to force
fulfillment. No automatic refunds or manual paid override are provided.

A failed lookup after authenticated ingress can create an UNKNOWN attempt without claiming
a verified amount. The first verification source and timestamps are write-once. Signed events retain a
payload digest and links to the payment and attempt. Actor-driven operations use Django
LogEntry. Privileged bulk SQL and log retention remain outside application-level guards.
