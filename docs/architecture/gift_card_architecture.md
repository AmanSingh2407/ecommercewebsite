# FE-1F.1 — Platform-Issued Gift Card Architecture & Implementation Readiness

**Date:** 2026-12-30  
**Status:** Architecture & Policy Readiness Analysis **Only** (No code changes, no migrations, no approved policies)  
**Scope:** Platform-issued digital Gift Cards (stored-value tender / payment instrument) for the MindManthan multi-vendor marketplace.

---

## 1. Fundamental Architectural Distinction: Gift Cards ≠ Coupons

| Dimension | Promotional Coupon (`promotions.Coupon`) | Platform-Issued Gift Card (`gift_cards.GiftCard`) |
| --- | --- | --- |
| Economic Nature | **Price reduction / marketing expense** | **Prepaid financial liability / payment tender** |
| Revenue & Balance Sheet | Reduces net merchandise revenue (`coupon_discount_total`) | Creates deferred liability (`gift_card_liability`) upon verified payment capture; **reduces liability, not revenue**, when redeemed |
| Tax Impact | Discount valuation affects taxable value (pending `INV-P05a`) | Redeeming a voucher settles **full invoice value**; GST applies on underlying supply / voucher classification per advisor sign-off |
| Seller Settlement | Seller-funded coupon lowers seller payout; platform-funded is reimbursed | **Sellers are paid full order net proceeds** regardless of whether buyer paid via Razorpay, UPI, or platform Gift Card! Platform settles internally from `gift_card_liability` |
| Partial / Repeated Use | Single-use/limit rules on full cart eligibility | **Stored value:** supports partial redemption across multiple orders, split tender with online payment, and persistent remaining balance |

> **Architectural Rule:** Gift cards **MUST** live in a dedicated Django application (proposed: `gift_cards`) integrated with `payments`, `checkout`, `orders`, and `seller_finance` — **never** inside `promotions.Coupon` and **never** deducted from `coupon_discount_total` or `subtotal`.

---

## 2. Existing Infrastructure Inspected & Reusable

| Existing Module | Verified Primitives to Reuse | Key Gap / Integration Constraint |
| --- | --- | --- |
| `core/security/blind_index.py` | Versioned 36-byte HMAC-SHA256 blind index layout (`[1B ver][1B purpose][2B key_ver][32B HMAC]`) with key rotation | Extend `IndexPurpose` with `GIFT_CARD_CODE = 0x03` + distinct purpose key (`gift_card_lookup`) separate from `pan_lookup` / `bank_lookup` |
| `core/security/envelope.py` | AES-256-GCM envelope encryption (`EncryptionContext` AAD) | Optional if one-time plaintext return is required only at issuance (prefer **never storing plaintext code or PIN**; store HMAC blind index + last-4 display mask only) |
| `payments/models.py` | `Payment`, `PaymentStatus`, `GatewayMode`, `Refund`, `RefundStatus`, `RefundChannel` (`ORIGINAL_GATEWAY`, `MANUAL`) | Gift card purchase must be a verified `ONLINE` payment (`CAPTURED`); COD gift card purchase must be **prohibited** to prevent uncollected-value activation |
| `checkout/models.py` | `MarketplaceCheckoutSession` (`status`, `expires_at`, `mco_grand_total_balanced`) | Currently `MarketplacePaymentMethod` only allows `COD` and `ONLINE`; **does not** yet represent tender splits (`gift_card_applied_total` + `payable_online_total`) |
| `orders/models.py` | `Order`, `VendorSubOrder`, `OrderItem`, `PaymentMethod` | `grand_total` must remain the **full order value** for invoicing & seller settlement; tender allocation belongs on a separate `OrderTender` / `GiftCardRedemption` record |
| `seller_finance/models.py` | `ImmutableFinanceRecord`, `LedgerAccount`, `FinancialTransaction`, `LedgerEntry`, `BalanceBucket`, `fin_immutable()` trigger | `FinancialTransaction.vendor` is currently non-null FK — platform-level gift card liability journal entries require either nullable `vendor` or a dedicated immutable `gift_cards.GiftCardLedgerEntry` synced to `seller_finance` when `FIN-4` is approved |
| `authorization` & `vendors` | Unaffiliated non-superuser RBAC (`_require_admin_perm` pattern) | Reuse for `gift_cards.card.view`, `gift_cards.card.manage`, `gift_cards.liability.view`, `gift_cards.reversal.approve` (no auto-grants, no superuser bypass) |
| `notifications` | Provider-gated event dispatch (`COM_NOTIFICATION_DELIVERY_ENABLED=False`) | Delivery of recipient emails/SMS remains gated behind approved provider setup |

---

## 3. Proposed Data Model Architecture (`gift_cards` App)

> *Schema below is design-only — zero migrations created in FE-1F.1.*

### 3.1 `GiftCardProduct` (Denomination / Program Config)
- `id` (UUID PK), `code` (unique slug), `name`, `currency` (ISO 4217, e.g., `INR`), `voucher_type` (`UNKNOWN_PENDING_POLICY` | `SPV` | `MPV`), `allow_custom_amount`, `min_amount_minor`, `max_amount_minor`, `preset_amounts_minor` (JSON list), `expiry_months` (nullable pending `GC-P03`), `is_active`, `is_purchasable` (default `False` until policy sign-off).

### 3.2 `GiftCardPurchaseOrder` (Dedicated Non-Vendor Purchase Flow)
- Strictly separate from marketplace `VendorSubOrder`s (platform is principal issuer — no seller shipping, no warehouse, no stock reservation!).
- `id` (UUID), `purchase_number` (`GCP-...`), `purchaser` (FK `User`), `product` (FK `GiftCardProduct`), `currency`, `face_value_minor` (BigInteger > 0), `payment` (OneToOne FK `payments.Payment`, `PROTECT`), `status` (`PENDING_PAYMENT` → `ACTIVATED` | `FAILED` | `EXPIRED` | `CANCELLED` | `REFUNDED`), `recipient_email` (encrypted/nullable if gifted), `delivery_mode` (`SELF` | `GIFT`), `idempotency_key` (unique per purchaser), `request_fingerprint` (SHA-256), `expires_at` (payment deadline).
- **Zero activation without authoritative `Payment.status == CAPTURED` verified by server/webhook/reconciliation!**

### 3.3 `GiftCard` (Stored-Value Instrument)
- `id` (UUID PK), `serial_number` (opaque public reference, e.g., `GC-2026-8F4A91`), `currency` (ISO 4217), `initial_amount_minor`, `available_balance_minor` (CHECK `>= 0 AND <= initial_amount_minor`), `reserved_balance_minor` (CHECK `>= 0`), `issued_balance_invariant` (**CHECK `available_balance_minor + reserved_balance_minor <= initial_amount_minor`** — plus exact ledger reconciliation check!), `status`:
  - `PENDING_ACTIVATION` → `ACTIVE` → (`DEPLETED` | `EXPIRED` | `CANCELLED` | `FROZEN` | `REFUNDED`)
- **Code Security (never store plaintext code or PIN!):**
  - `code_blind_index` (36-byte `BinaryField`, unique per key version or `code_lookup_digest` — see §4)
  - `code_key_version` (uint16)
  - `code_last4` (`CharField(4)` for safe masked display: `XXXX-XXXX-XXXX-7K2M`)
  - `pin_hash` (optional salted Argon2/PBKDF2 hash via Django password hasher if PIN is mandated by `GC-P08`)
- `purchase_order` (OneToOne FK, nullable only for admin-issued goodwill/replacement cards with maker-checker approval)
- `original_purchaser` (FK `User`, `PROTECT`)
- `claimed_by` (nullable FK `User`, `PROTECT` — once claimed/bound to an account, **only** `claimed_by` can redeem it!)
- `issued_at`, `activated_at`, `expires_at` (nullable pending `GC-P03`), `frozen_reason`.

### 3.4 `GiftCardLedgerEntry` (Append-Only Double-Entry/Signed Balance Ledger)
- Inherits immutability pattern from `seller_finance.ImmutableFinanceRecord` + PostgreSQL `BEFORE UPDATE OR DELETE` trigger raising `ERRCODE 23514`.
- Fields: `id` (UUID), `gift_card` (FK `PROTECT`), `entry_type`:
  - `ISSUE_ACTIVATE` (`+initial_amount_minor`)
  - `RESERVE` (`-amount` from `available`, `+amount` to `reserved`)
  - `RESERVE_RELEASE` (`+amount` to `available`, `-amount` from `reserved`)
  - `RESERVE_EXPIRE` (`+amount` to `available`, `-amount` from `reserved`)
  - `REDEEM_CAPTURE` (`-amount` from `reserved`, final debit)
  - `REFUND_RESTORE` (`+amount` to `available` on eligible order refund)
  - `CANCEL_REVERSAL` (`-amount` from `available` on card purchase cancellation/chargeback)
  - `EXPIRY_WRITE_OFF` (`-amount` from `available` on expiry/breakage)
  - `ADMIN_FREEZE_ADJUST` (reserved for dual-control dispute resolution only)
- `currency`, `amount_minor` (`> 0`), `available_delta_minor`, `reserved_delta_minor`, `available_after_minor`, `reserved_after_minor`, `sequence` (monotonic unique per `gift_card`), `source_domain`, `source_id`, `idempotency_key` (unique constraint `(gift_card, entry_type, source_domain, source_id)`), `actor`, `reason`, `recorded_at`.
- **Reconciliation Invariant:** `SUM(available_delta_minor) == GiftCard.available_balance_minor` and `SUM(reserved_delta_minor) == GiftCard.reserved_balance_minor`.

### 3.5 `GiftCardReservation` (Checkout Hold Lifecycle)
- Mirrors `inventory.StockReservation` and `checkout.MarketplaceCheckoutSession`'s 15-minute hold lifecycle:
  - `id` (UUID), `gift_card` (FK `PROTECT`), `customer` (FK `User`, `PROTECT`), `checkout_session` (FK `PROTECT`), `order` (nullable FK `orders.Order`, `PROTECT`), `amount_minor` (`> 0`), `currency`, `status` (`RESERVED` | `CONSUMED` | `RELEASED` | `EXPIRED`), `idempotency_key`, `expires_at`, `consumed_at`, `released_at`.
  - Unique constraint: `(checkout_session, gift_card)` while active (`status='RESERVED'`).

### 3.6 `OrderTenderAllocation` (Split-Tender Bridge)
- Tracks exact payment-method mix on a parent `Order` **without altering `Order.grand_total` or `VendorSubOrder.grand_total`**:
  - `order` (FK `orders.Order`, `PROTECT`), `tender_type` (`GIFT_CARD` | `ONLINE` | `COD`), `currency`, `amount_minor`, `gift_card_reservation` (nullable OneToOne FK), `payment` (nullable FK `payments.Payment`).
  - Invariant: `SUM(OrderTenderAllocation.amount_minor) == Order.grand_total_minor`.

---

## 4. Secure Code Generation, Storage & Ownership

- **Entropy:** Generate 128-bit CSPRNG codes using Python `secrets` encoded in unambiguous Crockford Base32 (e.g., 20–24 chars displayed grouped `XXXX-XXXX-XXXX-XXXX-XXXX`, removing `I`, `L`, `O`, `U` to prevent typos).
- **Optional PIN:** 6-digit numeric CSPRNG PIN hashed with Django's Argon2/PBKDF2 hasher (`check_password`) when required by `GC-P08`.
- **Blind Index Storage:** Reuse `core/security/blind_index.py` with new purpose `IndexPurpose.GIFT_CARD_CODE = 0x03` and dedicated secret `GIFT_CARD_BLIND_INDEX_KEYS` (never reuse `BLIND_INDEX_KEYS` for PAN/bank or `SECRET_KEY`). During key rotation, compute candidate digests across active + retired key versions for lookups while storing the active version digest.
- **Anti-Brute-Force & Enumeration Protection:**
  - Strict IP + user rate throttling (`gift_card_lookup`: e.g., `5/minute`, `15/hour`; temporary lockout on repeated misses).
  - Return identical masked `404 gift_card_unavailable` for nonexistent, wrong-PIN, frozen, or another customer's already-claimed card.
  - **One-time display:** Plaintext code returned once inside verified purchase confirmation (or encrypted recipient email once `COM_NOTIFICATION_DELIVERY_ENABLED` + approved provider are live). Never log plaintext codes or PINs.
- **Ownership / Claiming:**
  - Bearer cards cannot be redeemed anonymously at checkout. Once claimed via authenticated `POST /api/v1/gift-cards/claim/`, `claimed_by` is permanently bound (unless transferred under an approved policy `GC-P06`).
  - Only `claimed_by` can view full balance history or reserve/redeem the card.

---

## 5. Purchase, Activation, Redemption & Concurrency Flow

### 5.1 Purchase & Verified Activation (Prevents Duplicate Activation)
```mermaid
sequenceDiagram
    participant C as Customer
    participant GC as GiftCardPurchaseService
    participant PG as Razorpay Gateway
    participant L as GiftCardLedger

    C->>GC: POST /gift-cards/purchase/ (Idempotency-Key)
    GC->>GC: Create GiftCardPurchaseOrder (PENDING_PAYMENT) + Payment (ONLINE)
    GC->>PG: Create gateway order (server-calculated face_value)
    PG-->>C: Checkout URL / gateway_order_id
    PG->>GC: Verified webhook / callback (payment captured)
    GC->>GC: SELECT FOR UPDATE on PurchaseOrder + Payment
    GC->>GC: Assert Payment.status == CAPTURED & amount/currency exact
    GC->>GC: If status == ACTIVATED -> idempotent return (no double issue!)
    GC->>L: Insert GiftCard (ACTIVE) + ISSUE_ACTIVATE ledger entry
    GC->>GC: Mark PurchaseOrder ACTIVATED atomically
```
- **Duplicate Activation Guard:** OneToOne `GiftCard.purchase_order` unique constraint + `SELECT ... FOR UPDATE` on `GiftCardPurchaseOrder` + unique ledger constraint `(gift_card, 'ISSUE_ACTIVATE', 'gift_card_purchase', purchase_order_id)`.
- **COD Prohibited:** Gift cards can only be purchased via verified online capture (`ONLINE`).

### 5.2 Atomic Partial Redemption, Split Tender & Double-Spend Prevention
1. Always acquire row locks in **deterministic ascending `gift_card.id` order** (eliminates deadlocks when applying multiple gift cards if stacking is ever enabled!).
2. Revalidate inside `transaction.atomic()` after `SELECT ... FOR UPDATE`:
   - `status == ACTIVE`
   - `claimed_by_id == customer.pk`
   - `currency == checkout_session.currency` (zero silent FX!)
   - `expires_at IS NULL OR expires_at > timezone.now()`
   - `available_balance_minor >= requested_amount_minor`
   - `requested_amount_minor <= remaining_checkout_payable_minor`
3. Deduct `available_balance_minor`, add to `reserved_balance_minor`, insert `GiftCardReservation(status=RESERVED, expires_at=checkout_session.expires_at)`, and append immutable `RESERVE` ledger entry.
4. **Full Gift Card Cover (`remaining_online_payable == 0`):** On order confirmation, convert reservation `RESERVED → CONSUMED`, append `REDEEM_CAPTURE`, confirm parent order + vendor suborders atomically (consuming stock holds exactly once).
5. **Split Tender (`gift_card_applied > 0` AND `remaining_online_payable > 0`):**
   - Online `Payment` is initiated **only** for `remaining_online_payable`.
   - On verified online capture, atomically: (a) verify gift card reservation is still `RESERVED` (not expired!), (b) consume gift card reservation (`REDEEM_CAPTURE`), (c) consume stock reservations, (d) confirm parent order and vendor suborders.
   - **Critical Edge Case (Online Capture After Reservation Expiry):** If gateway capture arrives after the 15-minute checkout/gift-card hold expired, do **not** auto-debit an already-released card balance! Route to reconciliation (`reconciliation_required=True`) — same safeguard as Phase 4E `P4D-DEF-01`!

### 5.3 Cancellation, Expiry, Refunds & Chargebacks
- **Checkout Cancelled / Expired:** Release `GiftCardReservation` (`RELEASED` / `EXPIRED`), append `RESERVE_RELEASE` / `RESERVE_EXPIRE`, immediately restoring `available_balance_minor`.
- **Order Refund (Full or Partial):** Per `GC-P04`, refund the **gift-card-funded portion back to the originating Gift Card** (`REFUND_RESTORE` ledger entry — or replacement card if expired/cancelled per policy), and the online-gateway-funded portion back to `ORIGINAL_GATEWAY` — **never** refund gift card tender to cash/bank without explicit anti-money-laundering & RBI approval!
- **Chargeback / Payment Reversal on Gift Card Purchase:**
  - Freeze card immediately (`status=FROZEN`) and alert admins.
  - If unspent balance covers reversal, append `CANCEL_REVERSAL` and mark `CANCELLED`.
  - If partially/fully spent, record shortfall against `fraud_loss_receivable` and escalate to manual review — **never** retroactively alter settled vendor payouts or let balance go negative!
- **Expiry / Breakage:** Scheduled job checks `expires_at <= now` and `available_balance_minor > 0`, posts `EXPIRY_WRITE_OFF` only after approved breakage accounting policy (`GC-P03`).

---

## 6. Seller Settlement & Marketplace Order Integration

- **Order & SubOrder Amounts Remain Gross:** `Order.grand_total` and `VendorSubOrder.grand_total` reflect the full merchandise + shipping + tax value.
- **Double-Entry Flow (INR example — ₹1,000 order: ₹700 Gift Card + ₹300 Razorpay; 10% commission = ₹100):**
  1. **On Gift Card Purchase (₹700 captured):**
     - `DR` Platform Gateway Clearing `₹700`
     - `CR` Platform Gift Card Liability `₹700`
  2. **On Marketplace Order Confirmation (split tender):**
     - `DR` Platform Gift Card Liability `₹700`
     - `DR` Platform Gateway Clearing `₹300`
     - `CR` Seller Payable Clearing `₹900` *(net of ₹100 commission, before statutory deductions/TDS/TCS)*
     - `CR` Platform Commission Revenue `₹100`
- **Multi-Vendor Partial Refund:** Allocate refund tender priority deterministically per approved policy `GC-P04` (e.g., proportional split vs online-first vs gift-card-first) stored immutably on the refund record.
- **Zero Impact on Vendors:** Vendors never see buyer gift card codes or personal ownership details — only authoritative order/suborder amounts and settlement statements.

---

## 7. Proposed Customer & Admin REST APIs

### 7.1 Customer APIs (`/api/v1/gift-cards/` — Feature-Gated)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/products/` | Public / Auth | List purchasable gift card denominations |
| `POST` | `/purchase/` | Customer JWT | Create `GiftCardPurchaseOrder` + online `Payment` (`Idempotency-Key` required) |
| `GET` | `/purchases/` | Customer JWT | List own gift card purchase orders |
| `GET` | `/purchases/{id}/` | Customer JWT | Purchase status & one-time activation claim status |
| `POST` | `/claim/` | Customer JWT | Bind bearer gift card code (+ optional PIN) to own account (throttled) |
| `GET` | `/me/` | Customer JWT | List own claimed gift cards (masked `last4`, status, balance, expiry) |
| `GET` | `/me/{card_id}/transactions/` | Customer JWT | Paginated immutable balance history for own claimed card |
| `POST` | `/check-balance/` | Customer JWT | Rate-limited balance lookup (or masked `404` on mismatch) |

*(Checkout reservation endpoints attach to `/api/v1/checkout/marketplace/{session_id}/gift-cards/` in Phase GC-4 once policy-approved.)*

### 7.2 Admin APIs (`/api/v1/admin/gift-cards/` — Unaffiliated Non-Superuser RBAC)
| Method | Path | Permission | Purpose |
| --- | --- | --- | --- |
| `GET` | `/products/` · `POST` · `PATCH` | `gift_cards.product.manage` | Manage denomination configs (activation gated) |
| `GET` | `/` | `gift_cards.card.view` | Search/filter cards (never returns plaintext codes/PINs) |
| `GET` | `/{card_id}/` | `gift_cards.card.view` | Card metadata, balance, masked code, ledger entries |
| `GET` | `/liability-summary/` | `gift_cards.liability.view` | Per-currency outstanding liability, reserved, redeemed, expired totals |
| `POST` | `/{card_id}/freeze/` | `gift_cards.card.manage` | Freeze card immediately (fraud/chargeback) with required reason |
| `POST` | `/{card_id}/unfreeze/` | `gift_cards.card.manage` | Unfreeze card (maker-checker if fraud-frozen) |
| `POST` | `/issue/` | `gift_cards.reversal.approve` | Manual goodwill/replacement issuance with dual-control reference |

---

## 8. Regulatory & GST Considerations (India — Requires Legal/Tax Sign-Off)

1. **GST Voucher Classification (CGST Act §12(4) / §13(4) — Time of Supply):**
   - **Single-Purpose Voucher (SPV):** Supply is identifiable at issuance → GST applies **at issuance**.
   - **Multi-Purpose Voucher (MPV):** Multi-vendor marketplace offers goods/services across multiple GST rates → typically treated as MPV (GST applies **at redemption** when underlying goods/services are supplied). *Requires formal CA/GST counsel sign-off — see `GC-P01`.*
2. **RBI Prepaid Payment Instruments (PPI) Master Directions:**
   - **Closed-System PPI:** Issued by a single entity solely for goods/services from **that entity** (exempt from RBI authorization).
   - **Open / Semi-Closed PPI:** Accepted across **multiple independent third-party merchants (multi-vendor marketplace sellers!)** — may require RBI PPI authorization or a licensed PPI partner bank/issuer! **CRITICAL LEGAL BLOCKER (`GC-P02`)** — do not launch multi-vendor gift cards without written fintech/RBI legal opinion!
3. **Expiry, Forfeiture & Consumer Protection:**
   - Minimum validity periods, customer notice prior to expiry, dormancy/breakage revenue recognition (`Ind AS 115`), and refundability rules must be approved (`GC-P03`).
4. **AML / Velocity / KYC Caps:**
   - Daily/monthly purchase caps, maximum balance per card/user, self-purchase vs gifting velocity limits, and chargeback monitoring (`GC-P05`, `GC-P07`).

---

## 9. Offline-Safe vs. Policy-Gated Boundary

| Safe Offline Implementation (No Real Money) | Strictly Policy-Gated (Blocked Pending Sign-Off) |
| --- | --- |
| `gift_cards` models, immutable DB triggers & constraints (`GC-2`) | Live gift card purchase activation (`MARKETPLACE_GIFT_CARDS_ENABLED=False`) |
| `IndexPurpose.GIFT_CARD_CODE` blind-index support + CSPRNG generator | Multi-vendor redemption & split-tender checkout (`GC-P01`, `GC-P02`, `GC-P04`) |
| Atomic reservation/release/expiry services tested on disposable PG 16 | Breakage/expiry write-offs & accounting postings (`GC-P03`) |
| Customer/admin read & freeze APIs (feature-gated `False`) | Seller settlement liability clearing journal postings (`FIN-4` + `GC-P02`) |
| OpenAPI, Postman, admin RBAC permission definitions | Cash-out, card-to-card transfer, or refund-to-bank |

---

## 10. Phased Implementation Roadmap

| Phase | Deliverable | Prerequisites |
| --- | --- | --- |
| **FE-1F.1** *(Current)* | Architecture & Policy Readiness Docs | None (Read-only complete) |
| **FE-1F.2** *(Offline Schema & Security)* | `gift_cards` app, `IndexPurpose.GIFT_CARD_CODE`, CSPRNG generator, immutable models & PostgreSQL triggers, unit/concurrency tests on PG 16 | Technical review only (feature flags `False`) |
| **FE-1F.3** *(Purchase & Claim APIs)* | Non-vendor `GiftCardPurchaseOrder`, Razorpay TEST-mode activation hook, claim/balance/history/admin freeze APIs (feature-gated `False`) | `GC-P05`, `GC-P07`, `GC-P08` approved for dev config |
| **FE-1F.4** *(Split-Tender Checkout & Refunds)* | `OrderTenderAllocation`, checkout reservation/expiry, split-tender capture, refund restoration | **`GC-P01`–`GC-P04`** & **`INV-P05a`** signed off |
| **FE-1F.5** *(Finance Ledger & Go-Live)* | Liability clearing journals in `seller_finance`, breakage reporting, RBI/PPI compliance verification, recipient notifications | **`GC-P02` RBI/legal clearance**, `FIN-4`, `COM-1` provider creds |
