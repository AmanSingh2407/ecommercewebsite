# Payments and COD settlement

Phase 4E-D adds internal Django services only. There is no payment processing endpoint.
Use authenticated server-side actors and independently observed collection evidence.
Never pass a customer-supplied amount to the collection service.

## Financial states

| Operation | Required state | Result |
| --- | --- | --- |
| New COD order | Pending order, immutable snapshot | One PENDING payment, UNPAID order |
| Confirm, process, pack, ship, deliver | Existing Orders transition checks, no settlement | Payment stays PENDING and order stays UNPAID |
| Cancel | Eligible unpaid pending or confirmed order, no collection or review | CANCELLED payment, UNPAID order |
| Expire | Due pending order, no collection or review | EXPIRED payment, UNPAID order |
| Record | Delivered order, full matching amount and currency | RECORDED evidence, no capture |
| Record short or excess cash | Delivered order, matching currency | DISPUTED evidence, pending payment flagged for review |
| Verify | RECORDED, exact amount and currency, independent verifier | VERIFIED evidence, CAPTURED payment, PAID order, remittance pending |
| Reconcile | VERIFIED, full capture and courier remittance reference where applicable | RECONCILED evidence, review cleared, no additional capture |
| Reject | RECORDED, independent reviewer and reason code | REJECTED, unpaid, review required |
| Dispute | RECORDED, VERIFIED or RECONCILED, independent reviewer and reason code | DISPUTED, review required, any prior capture and remittance preserved |

All other state changes are refused. A verified or disputed receipt cannot be replaced.
Wrong-currency observations are rejected because the existing collection model requires
the payment currency. Preserve the original receipt outside the ledger for manual review.
There is no partial settlement, automatic reversal, refund, or disputed-evidence correction here.
Settlement and cancellation must never be used to resolve each other.

## Service contract

All arguments are keyword-only. Pass an order instance or UUID and an authenticated user
instance as actor. Use Orders for creation, cancellation and expiry. Never call private
hooks or ORM writes from a view. Catch PaymentError by code without logging payloads.

| Function | Inputs in addition to order and actor | Authority |
| --- | --- | --- |
| get_payment | None | Owner or payments.payment.view |
| get_transaction | None | payments.transaction.view |
| get_cod_collection | None | payments.cod.view |
| record_cod_collection | idempotency_key, collected_amount (Decimal), currency, collection_method, collector_type, courier_name="", courier_reference=None | payments.cod.record |
| verify_cod_collection | None | payments.cod.verify |
| reconcile_cod_collection | remittance_reference=None | payments.cod.reconcile |
| dispute_cod_collection | reason | payments.cod.reconcile |
| reject_cod_collection | reason | payments.cod.verify |
| reconcile_payment | None | payments.transaction.reconcile |

Reads return restricted dictionaries. Recording returns (collection, created).
Other COD commands return the evidence row for trusted internal use only. Do not serialize
it directly. reconcile_payment checks the order, balances and evidence under locks and
returns a summary. It never repairs totals. payments.webhook.view is reserved for later work.

The payment permissions are excluded from automatic seeding of role grants. Existing
superuser behavior still applies. The buyer cannot act on their own COD evidence.
The recorder cannot verify, reconcile, reject or dispute it. The verifier may reconcile.
Use a normalized uppercase reason code without personal information. STAFF recording
identifies the authenticated staff recorder and uses the generated collection number.
COURIER requires a name and reference, and a remittance reference for reconciliation.
References are identifiers only. No bank details, secrets or personal data belong in them.

## Integrity and concurrency

Order placement runs inside the existing atomic checkout transaction. Payment creation
reads the inserted order and converts its supported two-decimal amount exactly to minor
units. A placement replay returns the original order before running the creation hook.
An order's COD reservation deadline governs pending expiration. COD payments have no
independent payment deadline. Only the Orders service coordinates stock and reservation
changes.

For existing records, COD writes lock the actor, order, payment and collection in that
order. Order lifecycle writes lock order, payment and any collection before stock and
reservation rows. New orders are uncommitted during stock reservation and payment insert.
Recording uses a recorder-scoped idempotency key and a normalized request fingerprint.
An identical retry returns the original evidence, even after a status change.
Verification and reconciliation use locked state and immutable evidence for replay.
Conflicting evidence is refused. A courier reference is unique within the courier.
Remittance references may identify a batch.

Recorder and verifier foreign keys and timestamps live on the collection. Django admin
LogEntry records each actual COD change, its actor, timestamp and collection ID in the
same transaction. Log entries are not tamper-proof and may be removed by retention or
actor deletion. Dedicated immutable reconciler and dispute actor fields would require
a separate schema decision. Model save guards cannot prevent privileged bulk updates
or raw SQL. Restrict direct database writes.

## Historical orders

Existing orders without a payment remain readable and replayable. Eligible unpaid
legacy lifecycle transitions retain their stock behavior. Settlement operations fail
closed for missing payments. Never create a payment on replay, read or transition.

Before any separately approved backfill, inventory orders with payment__isnull=True
by method, lifecycle, currency and payment status in a read-only report. Compare the
immutable snapshots with order history, stock reservations and independent financial
evidence. Quarantine paid, online, ambiguous and inconsistent records. Obtain approval
for a dry run and reviewed mapping of each eligible COD row. In a later controlled job
lock each order, recheck absence, enforce the one-to-one constraint, audit every change,
and reconcile counts and balances. Never infer collection from delivery or replay stock
operations. No backfill job is included here.
