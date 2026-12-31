# Gift Card Checkout, Payment & Refund Integration Guide (FE-1F Phase 4)

> **Status:** Policy-independent backend foundations implemented in `gift_cards/integration.py` and `OrderTenderAllocation` (`gift_cards/migrations/0002_tender_allocation.py`).  
> **Live Execution:** **Disabled by default** (`GIFT_CARDS_ENABLED=False`, `GIFT_CARD_LIVE_PURCHASE_ENABLED=False`, `GIFT_CARD_LIVE_REDEMPTION_ENABLED=False`).  
> **No OpenAPI Contract Changes:** Existing schema remains **`488` paths / `619` unique operations** (`0` warnings). Live checkout redemption routes will be exposed only after `GC-P01`–`GC-P04` sign-off.

---

## 1. Fundamental Tender Principle

- Gift cards are a **payment tender / prepaid liability**, **never** a discount coupon.
- `MarketplaceCheckoutSession.grand_total`, `Order.grand_total`, `VendorSubOrder.grand_total`, `tax_total`, and `coupon_discount_total` are **never** altered by gift card usage.
- Exact payment splits are stored separately in **`gift_cards.OrderTenderAllocation`** (`GIFT_CARD` + `ONLINE` / `COD`), preserving full taxable product values and tender-agnostic seller settlement amounts.

---

## 2. Backend Foundation Functions (`gift_cards/integration.py`)

| Function | Purpose | Policy Gate |
| --- | --- | --- |
| `compute_checkout_tender_summary(session)` | Returns `order_grand_total_minor`, `reserved_gift_card_minor`, `remaining_online_payable_minor`, `tax_basis_unchanged=True`, `is_coupon=False` | Read-only |
| `reserve_gift_card_for_checkout(...)` | Locks `MarketplaceCheckoutSession` → `GiftCard`; enforces ownership, expiry, `<= remaining_payable`, idempotency | `GIFT_CARD_LIVE_REDEMPTION_ENABLED` |
| `release_checkout_gift_card_reservations(...)` | Releases all active holds for a session on cancel, expiry, or failed online payment | Always safe |
| `handle_gift_card_purchase_payment_event(...)` | Idempotent callback/webhook activation (`CAPTURED` → activate once; `FAILED`/`EXPIRED`/`CANCELLED` → terminal without activation) | Linked `ONLINE` payment required |
| `consume_checkout_gift_card_for_order(...)` | Atomically consumes holds, persists `OrderTenderAllocation`, routes late capture after hold release to `reconciliation_required=True` | Live checkout wiring pending `GC-P01`–`GC-P04` |
| `restore_order_gift_card_refund(...)` | Idempotent refund restoration capped at `amount_minor` | Blocked (`refund_policy_unresolved`) pending `GC-P04` |

---

## 3. Consistent Deadlock-Free Lock Ordering

All Phase 4 integration services lock rows strictly in this order:
1. `MarketplaceCheckoutSession` / `Order`
2. `Payment`
3. `GiftCard` *(sorted ascending by primary key)*
4. `GiftCardReservation` / `OrderTenderAllocation`

---

## 4. Seller Settlement & Remaining Policy Blockers

Before enabling live checkout/payment execution or posting journal entries into `seller_finance`:
- **`GC-P01` (GST SPV vs MPV):** Confirm tax point at issuance vs redemption.
- **`GC-P02` (RBI PPI):** Obtain written fintech/RBI legal opinion for multi-vendor third-party redemption.
- **`GC-P03` (Expiry & Breakage):** Approve minimum validity, expiry notices, and `Ind AS 115` write-off rules.
- **`GC-P04` (Mixed-Payment Refunds):** Approve tender refund priority, expiry restoration, and no-cash-out rules.
- **`FIN-4` (Platform Liability Ledger):** Extend `seller_finance.FinancialTransaction` to post platform-level `gift_card_liability` clearing entries without altering vendor payouts.
