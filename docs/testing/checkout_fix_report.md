# Marketplace checkout Phase 4A — Defect correction

## Root cause

The marketplace preview and reserve POST handlers stopped after an incomplete call to trusted warehouse allocation. They supplied customer and shipping selections, but the resolver also requires a customer-owned destination and the store currency. Neither handler invoked its business operation or returned a serialized success response. The reserve handler verified the quotation without using its fingerprint in the reservation decision. [Preview handler](../../backend/checkout/marketplace_views.py#L254) · [Reserve handler](../../backend/checkout/marketplace_views.py#L283)

## Files changed

| File | Change |
| --- | --- |
| [checkout/marketplace_views.py](../../backend/checkout/marketplace_views.py) | Maps validated inputs to the checkout services, issues a signed quotation in preview, and passes the verified request fingerprint into reservation. Returns the existing preview and snapshot serializers. |
| [checkout/marketplace_services.py](../../backend/checkout/marketplace_services.py) | Resolves customer-owned shipping and billing addresses and the configured store currency before allocation. Uses the existing warehouse policy and maps each validated vendor shipping selection to the trusted fulfillment groups. Replay uses the existing reservation's group and stock snapshot, with the policy and request checks still in force. The preview uses the read-only cart summary. |
| [checkout/tests_marketplace_api.py](../../backend/checkout/tests_marketplace_api.py) | Adds eight PostgreSQL regression tests using isolated seller and customer fixtures, the existing allocation policy, and no payment provider calls. |

## Before and after

| Operation | Before | Intended behavior with the fix |
| --- | --- | --- |
| POST /api/v1/checkout/marketplace/preview/ | A valid request reached the allocation guard without its required context. No success response was implemented. | A valid request can return HTTP 200 with signed quotation, totals and fulfillment groups. It uses the customer's saved address and the store's configured currency. Preview uses read-only queries without session or stock writes. |
| POST /api/v1/checkout/marketplace/reserve/ | The handler checked the quotation and called incomplete allocation. It never requested a stock hold or serialized a session. | A valid signed request can return HTTP 201 with an owned, serialized RESERVED session. An eligible identical retry returns HTTP 200 with the same snapshot and no new stock hold, even when that session holds the final available unit. |
| Reservation integrity | Existing transaction and locks were present in the service but unreachable through the handler. | The existing cart lock, sorted warehouse and stock locks, rollback behavior, and signed fingerprint comparison govern reservation. No inventory is consumed. |
| Invalid inputs and policy | Feature and auth checks existed. | The feature and permission checks remain. Unauthorized addresses and client-supplied warehouse or currency fields are rejected. A missing or unsupported allocation policy fails closed. An ambiguous warehouse choice is an HTTP 409 conflict. |

Customer request and success serializer fields are unchanged. The work adds no configuration values, migrations or payment calls. The existing PostgreSQL test fixture supplies synthetic onboarding data only within the test scope.

## Verification

- Django system check completed with zero issues. All three changed Python modules parsed and all eight new tests were discovered.
- Docker verification was blocked before execution. Automatic approval review could not refresh its revoked authentication token and instructed the user to sign out and sign back in. No disposable PostgreSQL run was attempted through another path.
- **PostgreSQL regression results are unverified.** The tests below were discovered and were not executed.

| Regression case | Assertions |
| --- | --- |
| Successful preview | Uses the owned destination and configured USD test currency, emits a signed quote, and writes no session or hold. Captured SQL must contain no FOR UPDATE. |
| Successful reservation and replay | HTTP 201 with full snapshot, an ACTIVE hold, then HTTP 200 on replay even at zero free stock. A changed input with the same key returns 409. |
| Destination and client input | Another customer's address returns 404. Injected currency or warehouse fields return 400. Allocation is not called. |
| Policy and auth | Anonymous returns 401. Missing allocation policy returns 503. |
| Insufficient stock | HTTP 409 after stock disappears between quote and reserve, with zero sessions and holds. |
| Transaction rollback | An injected failed item write rolls back session, group, hold, and stock movement. A clean retry can reserve. |
| Concurrent last-unit reserve | Two customers finish planning before competing for stock. One must win, one must receive 409, and only one unit may be held. |
| Expiry and release | Expiry restores available stock without consuming on-hand units. Repeated expiry creates no duplicate movements. |

## Remaining blockers

Restore Docker approval access and run `checkout.tests_marketplace_api.MarketplaceCheckoutAPITests` with the latest workspace app packages and migrations in a disposable PostgreSQL environment. The normal Django SQLite test configuration skips this suite. Separately approved commission and warehouse policies are still required for actual marketplace testing. Phase 4 gateway order creation remains outside this correction and actual webhook delivery remains deferred.
