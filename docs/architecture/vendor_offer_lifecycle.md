# MV-1F.7B.1 | Vendor Offer Lifecycle Operations

## Root cause

MV-1F.7B implemented seller discovery, offer drafting, review submission, resubmission after rejection, and read-only projections on top of `catalog/migrations/0007_vendor_offers.py`. That schema froze every column of `VendorOffer`, allowed only `PENDING_REVIEW` -> `APPROVED`/`REJECTED` transitions on `VendorOfferReview`, and had no append-only operational event log. Consequently, `withdraw_vendor_offer`, `deactivate_vendor_offer`, and `reactivate_vendor_offer` returned `UNSUPPORTED_OFFER_CHANGE`, and there was no independent administrative offer suspension hold separate from vendor-level suspension.

MV-1F.7B.1 adds the minimal append-only operational lifecycle layer (`VendorOfferEvent`, `WITHDRAWN` review status, narrow `SECURITY DEFINER` PostgreSQL commands, and lifecycle guards) while keeping `VendorOffer` identity completely immutable and preserving all prior `0007` review protections.

---

## Existing Codex implementation audit

The interrupted Codex session left the following MV-1F.7B.1 artifacts in the workspace:

- **Modified tracked files:** `backend/catalog/models.py`, `backend/tests/test_structure.py`
- **New/modified untracked files:** `backend/catalog/migrations/0008_offer_lifecycle.py`, `backend/catalog/offer_services.py`, `backend/catalog/tests_offer_services.py`, `backend/catalog/tests_offer_lifecycle.py`, `backend/mv7l_isolated.py`
- **Leftover container from interrupted session:** `mv7l_pg_963` (`postgres:16`, localhost `127.0.0.1:62349`). Left untouched during verification; all verification below ran on a brand-new ephemeral `--tmpfs` PostgreSQL 16.16 container (`mv1f7b1-ephem-pg-*`) that was automatically removed on exit.

### Audit findings

1. **Valid and preserved:**
   - `catalog/migrations/0007_vendor_offers.py` was untouched.
   - `offer_review_guard` split cleanly into `offer_review_guard` (`BEFORE INSERT OR DELETE`) and `offer_decision_guard` (`BEFORE UPDATE ... WHEN (NEW.status IS DISTINCT FROM 'WITHDRAWN')`) so existing decision/immutability rules run verbatim.
   - `offer_withdraw_guard` enforces `OLD.status = 'PENDING_REVIEW'`, verifies `(to_jsonb(NEW) - 'status' - 'updated_at')` equals `OLD`, and requires a matching `WITHDRAW` row in `catalog_vendorofferevent`.
   - `catalog_guard_offer_event()` acquires `FOR UPDATE` locks on `catalog_vendoroffer` and the latest `catalog_vendorofferreview`, assigns `sequence` monotonically and server timestamps via `clock_timestamp()`, validates active account state, prevents conflicted vendor members from issuing `SUSPEND`/`LIFT`, enforces active `OWNER` for seller actions, enforces state alternation, and revalidates vendor `ACTIVE` status plus master product/brand/variant/recursive category-ancestry visibility on `REACTIVATE`.
   - `catalog/offer_services.py` keeps `VendorOffer` identity immutable (`update_vendor_offer` rejects all changes with `UNSUPPORTED_OFFER_CHANGE` after scoping checks), uses canonical warehouse-then-vendor advisory lock ordering, isolates cross-vendor reads (`OFFER_NOT_FOUND`), and keeps `SUSPEND`/`LIFT` independent of seller `DEACTIVATE`/`REACTIVATE` intent.
   - `tests/test_structure.py` already includes `VendorOfferEvent` in `EXPECTED_CATALOG_MODELS`.
   - `catalog/tests_offer_services.py` and `catalog/tests_offer_lifecycle.py` cover lifecycle transitions, revalidation, holds, scope/immutability, triggers, rollback, races, migration round-trip, and restricted DB roles.

2. **Confirmed defects fixed during resume:**
   - **`catalog/migrations/0008_offer_lifecycle.py` — `NULL` action validation:** `IF kind NOT IN (...)` evaluated to `NULL` (falsy) when `kind IS NULL`, falling through to `INSERT` and raising `23502` instead of `23514`. Fixed to `IF kind IS NULL OR kind NOT IN (...)` in both `catalog_seller_event` and `catalog_admin_event`.
   - **`catalog/migrations/0008_offer_lifecycle.py` — explicit function revokes:** Added `REVOKE ALL ON FUNCTION public.catalog_guard_withdrawal() FROM PUBLIC;` and `REVOKE ALL ON FUNCTION public.catalog_guard_offer_event() FROM PUBLIC;` so trigger function ACLs do not rely solely on database-level default privilege settings.
   - **`catalog/models.py` — Python defense-in-depth on `VendorOfferEvent`:** Added `save()` (rejecting updates when `not self._state.adding`) and `delete()` (always raising `ValidationError`) for parity with `VendorOffer.save()`.

3. **Minor non-blocking observations (documented, not altered):**
   - `catalog_offer_identity_guard()` and `catalog_offer_review_guard()` from `0007` retain default `PUBLIC` `EXECUTE` on a fresh database without Step 7B's global `ALTER DEFAULT PRIVILEGES FOR ROLE ecom_schema_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;` (left unchanged because `0007` must not be modified).
   - `catalog_guard_offer_event()` checks `is_active AND status='active'` in SQL, whereas the service layer enforces full `account_can_authenticate` / `locked_until` and `can_vendor_sell()` eligibility.
   - `catalog_seller_event` / `catalog_admin_event` rely on PostgreSQL `EXECUTE` grants plus service-layer RBAC (`catalog.offer.suspend`) rather than querying RBAC tables inside the trigger.
   - No `reason` column exists on `VendorOfferEvent` for administrative suspension reasons (do not invent unapproved schema fields).

---

## Files modified

| File | Scope |
|---|---|
| `backend/catalog/models.py` | Added `OfferReviewStatus.WITHDRAWN`, updated `offer_review_metadata` check constraint, added `VendorOfferEvent` model (plus `save()`/`delete()` immutability guards added during resume) |
| `backend/catalog/migrations/0008_offer_lifecycle.py` | New migration creating `catalog_vendorofferevent`, updating `offer_review_metadata`, installing withdrawal/event triggers and `SECURITY DEFINER` command functions (hardened `kind IS NULL` checks and explicit trigger function `REVOKE ALL ... FROM PUBLIC` during resume) |
| `backend/catalog/offer_services.py` | Added `SUSPEND_OFFER`, `_operational_offers()`, withdrawal/deactivation/reactivation/suspension commands, `available_actions` updates, `WITHDRAWN` resubmission support, and `OFFER_SUSPENDED` submit/reactivate checks |
| `backend/catalog/tests_offer_services.py` | Updated `PENDING_REVIEW` `available_actions` expectation to `("withdraw",)` and `DRAFT` refusal checks |
| `backend/catalog/tests_offer_lifecycle.py` | 11 new PostgreSQL lifecycle, migration, trigger, concurrency, and restricted-role tests |
| `backend/tests/test_structure.py` | Added `VendorOfferEvent` to `EXPECTED_CATALOG_MODELS` |

No existing migration (`0001`–`0007`), REST route, serializer, pricing, inventory, cart, checkout, order, settlement, permanent DB grant, `ecom_db`, `ecom_audit`, or application container was modified.

---

## Schema changes (`catalog.0008_offer_lifecycle`)

- **Model / table added:** `VendorOfferEvent` (`catalog_vendorofferevent`)
  - Fields: `id` (UUID PK), `offer` (FK `PROTECT` -> `VendorOffer`, `db_index=False`), `sequence` (`PositiveBigIntegerField`), `action` (`WITHDRAW`, `DEACTIVATE`, `REACTIVATE`, `SUSPEND`, `LIFT`), `actor` (FK `PROTECT` -> `AUTH_USER_MODEL`), `withdrawal` (nullable `OneToOneField` `PROTECT` -> `VendorOfferReview`), `created_at`, `updated_at`.
  - Constraints: `offer_event_sequence` (`UNIQUE (offer, sequence)`), `offer_event_action` (`WITHDRAW` requires `withdrawal IS NOT NULL`; all other actions require `withdrawal IS NULL`), `catalog_vendorofferevent_sequence_check`, unique `withdrawal_id`, PK, 3 FKs.
- **Model / constraint updated:** `VendorOfferReview`
  - Added `WITHDRAWN` choice to `status`.
  - Replaced `offer_review_metadata` so `WITHDRAWN` requires `reviewed_by IS NULL`, `reviewed_at IS NULL`, `rejection_reason IS NULL` (same metadata rules as `PENDING_REVIEW`).
- **Triggers (all enabled `'O'`):**
  - `catalog_vendoroffer`: `offer_identity_guard` (`catalog_offer_identity_guard`, from `0007`)
  - `catalog_vendorofferreview`: `offer_review_guard` (`BEFORE INSERT OR DELETE`), `offer_decision_guard` (`BEFORE UPDATE WHEN status IS DISTINCT FROM 'WITHDRAWN'`), `offer_withdraw_guard` (`BEFORE UPDATE WHEN status = 'WITHDRAWN'`)
  - `catalog_vendorofferevent`: `offer_event_guard` (`BEFORE INSERT OR UPDATE OR DELETE`)
- **Functions:**
  - `catalog_seller_event(uuid, bigint, text, uuid)` — `SECURITY DEFINER`, `search_path=pg_catalog, pg_temp`, `PUBLIC` execute revoked.
  - `catalog_admin_event(uuid, bigint, text)` — `SECURITY DEFINER`, `search_path=pg_catalog, pg_temp`, `PUBLIC` execute revoked.
  - `catalog_guard_withdrawal()` — `SECURITY INVOKER`, `search_path=pg_catalog, pg_temp`, `PUBLIC` execute revoked.
  - `catalog_guard_offer_event()` — `SECURITY INVOKER`, `search_path=pg_catalog, pg_temp`, `PUBLIC` execute revoked.
- **Protected rollback:** `rollback()` locks `catalog_vendorofferreview` and `catalog_vendorofferevent` in `ACCESS EXCLUSIVE MODE` and raises `RuntimeError("Cannot reverse catalog 0008 with lifecycle history. Retain schema and roll back code.")` if any `VendorOfferEvent` or `WITHDRAWN` review row exists.

Verified PostgreSQL 16.16 catalog totals across `catalog_vendoroffer`, `catalog_vendorofferreview`, and `catalog_vendorofferevent`: **22 validated constraints**, **14 indexes**, **5 enabled triggers**.

---

## Lifecycle transition matrix

| Current state | Flags | Command | Result | Guards / requirements |
|---|---|---|---|---|
| No offer | — | `create_vendor_offer` | `DRAFT` | Eligible active `OWNER`, visible master target, unique normalized `seller_sku` |
| `DRAFT` | not suspended | `submit_vendor_offer` | `PENDING_REVIEW` (rev 1) | Eligible active `OWNER`, visible target, `admin_suspended=False` |
| `PENDING_REVIEW` | any | `withdraw_vendor_offer` | `WITHDRAWN` (+ `WITHDRAW` event) | Active `OWNER`, atomic event insert + review status update |
| `PENDING_REVIEW` | any | `decide_offer` | `APPROVED` or `REJECTED` | Independent reviewer with `catalog.offer.review` (no vendor conflict), non-blank reason on `REJECTED` |
| `WITHDRAWN` | not suspended | `resubmit_vendor_offer` | `PENDING_REVIEW` (rev N+1) | Eligible active `OWNER`, visible target, prior `WITHDRAWN` row preserved |
| `REJECTED` | not suspended | `resubmit_vendor_offer` | `PENDING_REVIEW` (rev N+1) | Eligible active `OWNER`, visible target, prior `REJECTED` row preserved |
| `APPROVED` | `seller_disabled=False` | `deactivate_vendor_offer` | `APPROVED`, `seller_disabled=True` (+ `DEACTIVATE` event) | Active `OWNER`; allowed even while `admin_suspended=True` |
| `APPROVED` | `seller_disabled=True` | `reactivate_vendor_offer` | `APPROVED`, `seller_disabled=False` (+ `REACTIVATE` event) | Active `OWNER`, `admin_suspended=False`, `can_vendor_sell=True`, vendor `ACTIVE`, master/brand/variant/category ancestry all active |
| Any | `admin_suspended=False` | `set_offer_suspension(suspended=True)` | `admin_suspended=True` (+ `SUSPEND` event) | Independent admin with `catalog.offer.suspend`; preserves seller intent |
| Any | `admin_suspended=True` | `set_offer_suspension(suspended=False)` | `admin_suspended=False` (+ `LIFT` event) | Independent admin with `catalog.offer.suspend`; never clears `seller_disabled` |
| Any | any | `update_vendor_offer` | Unchanged (`UNSUPPORTED_OFFER_CHANGE`) | `VendorOffer` identity is permanent |
| `DRAFT` / `APPROVED` / `REJECTED` / `WITHDRAWN` | any | `withdraw_vendor_offer` | Unchanged (`NO_PENDING_REVIEW`) | Only `PENDING_REVIEW` can be withdrawn |
| `APPROVED` | any | `submit_vendor_offer` / `resubmit_vendor_offer` | Unchanged (`INVALID_OFFER_TRANSITION`) | Cannot overwrite approval |
| `WITHDRAWN` / `REJECTED` | any | `submit_vendor_offer` | Unchanged (`INVALID_OFFER_TRANSITION`) | Must use `resubmit_vendor_offer` |
| `DRAFT` | any | `resubmit_vendor_offer` | Unchanged (`INVALID_OFFER_TRANSITION`) | Must use `submit_vendor_offer` |

---

## Permission matrix

| Principal | Read / discover | Create / submit / resubmit | Withdraw / deactivate / reactivate | Review / suspend / lift |
|---|---|---|---|---|
| Active `OWNER` | Visible masters and own offers | When eligible and not suspended | Own offers only (reactivate requires eligible + not suspended + visible target) | Never own vendor (service + DB trigger) |
| Vendor `STAFF` | Denied | Denied | Denied | Never own vendor |
| Other vendor `OWNER` | Own scope only (`OFFER_NOT_FOUND` on cross-vendor) | Own scope only | Own scope only | Requires explicit separate permission and zero membership conflict |
| Unaffiliated admin with `catalog.offer.review` | — | Denied | Denied | `decide_offer` only |
| Unaffiliated admin with `catalog.offer.suspend` | — | Denied | Denied | `set_offer_suspension` only |
| Wildcard superuser | No seller bypass | No seller bypass | No seller bypass | Rejected by `_require_admin_perm` |

### Disposable PostgreSQL role verification

- **`offer_writer` (non-superuser, non-owner, no bypassrls):** `SELECT` on catalog master tables (`product`, `variant`, `brand`, `category`), `vendors_vendor`, `vendors_vendormembership`, `vendors_selleragreementacceptance`, column-level `SELECT` on `accounts_user` (`id, is_active, status, is_superuser, locked_until, created_at`), `vendors_selleragreement` (`id, effective_at`), `vendors_vendorkyc` (`id, vendor_id, state, identity_check, revision, valid_until`), `vendors_vendordocument` (`id, kyc_id, kind, state`), `vendors_vendorbankaccount` (`id, kyc_id, state`), `warehouses_warehouse` (`id, vendor_id, state, pickup, returns`); `SELECT, INSERT` on `catalog_vendoroffer` and `catalog_vendorofferreview`; `SELECT` on `catalog_vendorofferevent`; `EXECUTE` on `catalog_seller_event`. Zero ciphertext columns, zero `UPDATE`/`DELETE` on offer/review/event, zero `EXECUTE` on `catalog_admin_event`.
- **`offer_reviewer` (non-superuser, non-owner, no bypassrls):** `SELECT` on `catalog_vendoroffer`, `catalog_vendorofferreview`, `catalog_vendorofferevent`, authorization tables, and column-level `SELECT` on `accounts_user` and `vendors_vendormembership`; column-level `UPDATE` on `catalog_vendorofferreview` (`status, reviewed_by_id, reviewed_at, rejection_reason, updated_at`); `EXECUTE` on `catalog_admin_event`. Zero `INSERT`/`UPDATE`/`DELETE` on `catalog_vendorofferevent`, zero `UPDATE` on `catalog_vendoroffer`, zero `EXECUTE` on `catalog_seller_event`.

---

## Security verification

Executed on fresh disposable **PostgreSQL 16.16** (`mv1f7b1-ephem-pg-650bdd85`, localhost-only `--tmpfs`, removed in `finally`):

- **Function ACL verification:**
  - `catalog_seller_event`: `prosecdef=True`, `search_path=pg_catalog, pg_temp`, `PUBLIC=False`, `offer_writer=True`, `offer_reviewer=False`
  - `catalog_admin_event`: `prosecdef=True`, `search_path=pg_catalog, pg_temp`, `PUBLIC=False`, `offer_writer=False`, `offer_reviewer=True`
  - `catalog_guard_offer_event`: `prosecdef=False`, `search_path=pg_catalog, pg_temp`, `PUBLIC=False`, `offer_writer=False`, `offer_reviewer=False`
  - `catalog_guard_withdrawal`: `prosecdef=False`, `search_path=pg_catalog, pg_temp`, `PUBLIC=False`, `offer_writer=False`, `offer_reviewer=False`
- **`NULL` kind rejection (`23514`):**
  - `catalog_seller_event(NULL, NULL, NULL, NULL)` -> `23514` (`Invalid seller event`)
  - `catalog_admin_event(NULL, NULL, NULL)` -> `23514` (`Invalid administrator event`)
- **Direct SQL denials (`42501`):**
  - `offer_writer` (6/6 denied): direct `INSERT`/`UPDATE`/`DELETE` on `catalog_vendorofferevent`, `UPDATE` on `catalog_vendorofferreview`, `UPDATE` on `catalog_vendoroffer`, `EXECUTE` on `catalog_admin_event`.
  - `offer_reviewer` (6/6 denied): direct `INSERT`/`UPDATE`/`DELETE` on `catalog_vendorofferevent`, `UPDATE` on `catalog_vendoroffer`, `INSERT` on `catalog_vendoroffer`, `EXECUTE` on `catalog_seller_event`.
- **In-suite security checks:** trigger protections (`UPDATE`/`DELETE` on `catalog_vendorofferevent`, unbacked `WITHDRAWN`, `UPDATE` on `WITHDRAWN`/`catalog_vendoroffer`), cross-vendor isolation, staff denial, self-suspension denial even with `catalog.offer.suspend`, withdrawal rollback atomicity, concurrent deactivate/deactivate and reactivate/reactivate races, and concurrent decision-vs-withdrawal race.

---

## Actual test results and exit codes

All results below are from the final clean run (`run_mv1f7b1_pg_tests.py`, container `mv1f7b1-ephem-pg-650bdd85`, PostgreSQL 16.16):

| Step | Scope | Result | Exit |
|---|---|---|---:|
| `MIGRATE_PLAN_BEFORE` | Full clean database plan | Planned cleanly | 0 |
| `MIGRATE_FORWARD` | Full migrate including `catalog.0007_vendor_offers` & `catalog.0008_offer_lifecycle` | All applied | 0 |
| `CATALOG_AND_SQL_SECURITY_PROBES` | 22 constraints, 14 indexes, 5 triggers, 6 function ACLs, 2 `NULL`-kind `23514` checks, 12 `42501` denial probes | All passed | 0 |
| `REGRESSION_AND_LIFECYCLE_TESTS` | `catalog.tests`, `catalog.tests_postgres`, `catalog.tests_vendor_offers.{VendorOfferTests,OfferEligibilityTests}`, `catalog.tests_offer_services`, `catalog.tests_offer_lifecycle.LifecycleTests`, `vendors`, `warehouses`, `inventory`, `cart.tests`, `cart.tests_postgres`, `cart.test_guest.GuestTests`, `orders`, `shipping`, `tests.test_structure` | **388 passed** in 208.533s (0 failures, 0 errors, 0 skipped) | 0 |
| `MIGRATION_TESTS_BUILDER` | `OfferMigrationTests`, `LifecycleMigrationTests`, `GuestMigrationTests` (forward, empty rollback, data preservation, reapply, populated rollback refusal) | **3 passed** in 8.560s (0 failures, 0 errors, 0 skipped) | 0 |
| `CHECK` | `manage.py check` | `System check identified no issues (0 silenced).` | 0 |
| `MAKEMIGRATIONS_CHECK` | `manage.py makemigrations --check --dry-run` | `No changes detected` | 0 |
| `MIGRATE_PLAN_AFTER` | `manage.py migrate --plan` | `No planned migration operations.` | 0 |

**Total distinct passing PostgreSQL tests: 391** (380 baseline + 11 new MV-1F.7B.1 tests).

*Earlier run note:* Run 1 failed only on test runner column-name typos (`vendors_selleragreementacceptance.vendor_id`, `vendors_vendorkyc.expires_at`, `warehouses_warehouse.supports_pickup`). Run 2 placed `MIGRATION_TESTS_BUILDER` before `REGRESSION_AND_LIFECYCLE_TESTS`, so DDL rollback/reapply cleared table grants for `fixtures`. Run 3 ran `REGRESSION_AND_LIFECYCLE_TESTS` first and showed 386/388 passing, with the remaining 2 errors due to overly narrow `offer_writer` column grants on `vendors_vendor` and `catalog_product`. Run 4 aligned `offer_writer` read grants to MV-1F.7B and passed 100% (`391/391`, exit `0`).

---

## Remaining blockers

- **Permissions seeding & deployment grants:** `catalog.offer.review` and `catalog.offer.suspend` must be explicitly seeded into approved RBAC roles before deployment. Separate `offer_writer` and `offer_reviewer` database roles and `EXECUTE` grants on `catalog_seller_event` / `catalog_admin_event` must be provisioned only through approved deployment migrations/scripts (not applied to `ecom_db` or permanent `ecom_audit`).
- **Global default function ACL in production:** Retain MV-1D.2-B.1 Step 7B's `ALTER DEFAULT PRIVILEGES FOR ROLE ecom_schema_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;` so `0007`'s trigger functions remain non-executable by `PUBLIC`.
- **Unresolved product/policy decisions (unchanged):** suspension reason storage/schema, seller proposals for new master products, versioned editable commercial offer content, seller staff delegation, publication/unpublication rules, multiple SKUs per target, seller pricing, offer-scoped inventory/warehouse allocation, cart/checkout offer selection, and child order/commission/settlement attribution.
- **Leftover Codex container:** `mv7l_pg_963` remains running on `127.0.0.1:62349` from the interrupted session; remove when convenient.

Stopped after MV-1F.7B.1. No MV-1F.7C work was started.
