# FE-1F.1 — Gift Card Policy & Regulatory Decision Matrix

**Date:** 2026-12-30  
**Status:** **ALL STATUTORY, LEGAL & BUSINESS DECISIONS OPEN** (Zero policies assumed approved)  
**Companion Document:** [`gift_card_architecture.md`](gift_card_architecture.md)

---

## Classification Key
- **Legal / Regulatory:** Requires written Indian fintech/RBI counsel opinion.
- **GST / Statutory:** Requires written CA / GST advisor sign-off.
- **Management / Finance:** Requires business, finance, or risk approval.
- **Technical:** Architecture decision implemented safely behind feature gates.

---

## Decision Matrix

| ID | Policy Question | Classification | Options | Recommended Option | Key Risks / Notes | Approval Status |
| --- | --- | --- | --- | --- | --- | --- |
| **GC-P01** | **GST Voucher Classification (SPV vs MPV)** — Is GST triggered at gift card issuance or at redemption? | GST / Statutory | A: Multi-Purpose Voucher (tax at redemption)<br>B: Single-Purpose Voucher (tax at issuance) | **Option A (MPV)** for multi-rate marketplace catalog | Misclassification creates severe GST demand/interest exposure; affects invoice timing & seller GST attribution | **OPEN** |
| **GC-P02** | **RBI PPI Authorization Model** — Because third-party sellers accept the card, can platform self-issue or must it partner with an RBI-licensed PPI issuer? | Legal / Regulatory | A: Partner with licensed PPI issuer/bank<br>B: Closed-loop legal restructuring (platform buys & resells)<br>C: Apply for RBI PPI license | **Do NOT launch** until counsel approves **A** or **B** | Self-issuing stored value redeemable across independent third-party sellers risks violating RBI PPI Master Directions | **OPEN (Hard Launch Blocker)** |
| **GC-P03** | **Validity, Expiry, Dormancy & Breakage** — How long are cards valid, are notices sent, and when is unused value recognized? | Legal / Management / Finance | A: Minimum 12 months validity + renewal on request<br>B: 24–36 months<br>C: Never expire | **Option A or B** (confirm RBI/Consumer Protection minimum & `Ind AS 115` breakage policy) | Premature expiry causes regulatory/customer complaints; unapproved breakage distorts revenue | **OPEN** |
| **GC-P04** | **Order Refund Allocation & Cash-Out Prohibition** — When a split-tender order is refunded, what goes back to Gift Card vs gateway? What if the card has expired? | Management / Finance / Legal | A: Proportional split<br>B: Gift-card-first restoration (reissue extension if expired)<br>C: Online-gateway-first restoration | **Option B (no cash-out)** — restore gift-card portion to originating card (extend/reissue if expired); refund online portion to `ORIGINAL_GATEWAY` | Cash refunds of gift-card value create AML/money-laundering exposure | **OPEN** |
| **GC-P05** | **Purchase, Balance & Redemption Limits (AML/Fraud)** — Min/max denomination, daily/monthly velocity, max wallet balance per account? | Risk / Legal / Management | Configurable effective-dated limits table (no hardcoded caps) | Server-enforced config limits + strict velocity checks | High unverified balances attract chargeback/carding fraud | **OPEN** |
| **GC-P06** | **Ownership Transfer & Reloadability** — Can a claimed card be transferred to another user or reloaded? | Management / Legal | A: Non-transferable, non-reloadable (single load)<br>B: Reloadable wallet | **Option A** for MVP (claimable once, non-reloadable, non-transferable) | Reloadable wallets materially raise RBI PPI & fraud compliance burden | **OPEN** |
| **GC-P07** | **Chargeback & Fraud Loss Absorption** — Who absorbs loss if a buyer spends a gift card bought with a stolen card? | Finance / Risk | A: Platform absorbs (`fraud_loss_receivable`)<br>B: Hold/claw back vendor settlement | **Option A** — freeze card immediately; never claw back fulfilled honest vendors without explicit contract clause | Protects seller trust and keeps marketplace payout accounting deterministic | **OPEN** |
| **GC-P08** | **Redemption Security (Code Only vs Code + PIN) & Stacking** — Is a 6-digit PIN required? Can multiple gift cards or Gift Card + Coupon apply on one checkout? | Technical / Management | A: 128-bit code + optional 6-digit PIN; 1 card per order initially<br>B: Code only + multi-card stacking | **Option A** (multi-card stacking adds lock-ordering & refund complexity; coupon stacking waits on `INV-P05a`) | Keep coupon & gift card accounting strictly separated even if combined later | **OPEN** |
| **GC-P09** | **Platform Commission & Settlement Timing on Gift-Card Orders** — Confirm sellers receive full net proceeds on Gift Card orders from `gift_card_liability`. | Finance / Management | A: Full normal net settlement (tender-agnostic)<br>B: Separate fee for gift card tender | **Option A** (tender-agnostic seller settlement) | Aligns with `FIN-1A` double-entry model and avoids altering vendor contracts | **OPEN** |
| **GC-P10** | **Promotional / Goodwill Issuance Controls** — Who can issue zero-payment promotional/replacement cards, and under what approval threshold? | Management / Finance | A: Dual-control maker-checker required for all admin issuances<br>B: Single admin up to threshold | **Option A** (dual control with reason + audit trail + separate expense account) | Prevents insider embezzlement via unlimited free liability creation | **OPEN** |
| **GC-P11** | **Public / Corporate / B2B Bulk Gift Card Sales** — Out of scope for MVP or separate GST invoicing flow? | Management / GST | A: Exclude B2B bulk from MVP<br>B: Support corporate bulk invoices | **Option A** for MVP | B2B bulk sales carry distinct KYC, GSTIN, and discount accounting rules | **OPEN** |
| **GC-T01** | **Code Hashing & Key Separation** — Reuse `core/security/blind_index.py` with dedicated `IndexPurpose.GIFT_CARD_CODE = 0x03` and distinct key env var. | Technical | Dedicated HMAC blind index + `last4` display mask (zero plaintext storage) | **Recommended** | Protects against DB read compromise; supports rotation without re-issuing cards | **Ready for Technical Sign-Off** |
| **GC-T02** | **Feature Gate & Safe Rollout** — Keep `MARKETPLACE_GIFT_CARDS_ENABLED = False` and `GIFT_CARD_LIVE_REDEMPTION_ENABLED = False`. | Technical | Independent fail-closed flags defaulting `False` | **Recommended** | Allows offline schema/test progress with zero live financial risk | **Ready for Technical Sign-Off** |

---

## Sign-Off Checklist (Required Before Phase FE-1F.4 / Any Live Launch)
- [ ] Written RBI / PPI legal opinion (`GC-P02`)
- [ ] Written GST SPV/MPV opinion (`GC-P01`, aligned with `INV-P05a`)
- [ ] Approved expiry, breakage & accounting treatment (`GC-P03`)
- [ ] Approved refund restoration & no-cash-out policy (`GC-P04`)
- [ ] Approved AML/velocity/denomination limits & fraud loss owner (`GC-P05`, `GC-P07`)
- [ ] Approved dual-control admin issuance policy (`GC-P10`)
- [ ] Approved notification provider credentials (`COM-1`) for recipient delivery

---

## FE-1F Phase 4 Blocker Status (2026-12-30)
- **Completed Offline Foundations:** `OrderTenderAllocation` model + `gift_cards.0002_tender_allocation`, `gift_cards/integration.py` (checkout tender summary, row-locked checkout reservation, release on cancel/expiry/failure, idempotent purchase webhook activation handler, late-capture reconciliation guard, capped idempotent refund restoration).
- **Explicitly Blocked Pending Written Sign-Off:**
  - Live `checkout/` → `payments/` split-tender HTTP wiring (`payments.models.Payment.clean()` currently enforces `Payment.amount == Order.grand_total`; split-tender activation awaits `GC-P01`, `GC-P02`, and `GC-P09`).
  - Live mixed-payment refund execution (`restore_order_gift_card_refund` fails closed with `refund_policy_unresolved` pending `GC-P04`).
  - Platform `gift_card_liability` journal postings in `seller_finance` (pending `FIN-4` and `GC-P01`–`GC-P03`).
