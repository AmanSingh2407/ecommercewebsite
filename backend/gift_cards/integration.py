"""Policy-independent marketplace integration foundations for Gift Cards (FE-1F Phase 4).

Key guarantees:
- Gift cards are strictly a **payment tender**, NEVER a discount coupon.
  ``MarketplaceCheckoutSession.grand_total``, ``Order.grand_total``,
  ``VendorSubOrder.grand_total``, and taxable values are never reduced.
- Consistent lock ordering prevents deadlocks:
  1. ``MarketplaceCheckoutSession`` / ``Order``
  2. ``Payment``
  3. ``GiftCard`` (ascending ``id`` order)
  4. ``GiftCardReservation`` / ``OrderTenderAllocation``
- Zero unapproved ``seller_finance`` journal postings.
- Live financial execution remains fail-closed behind ``GIFT_CARD_LIVE_*`` flags
  and policy gates (``GC-P01``–``GC-P11``).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from checkout.models import MarketplaceCheckoutSession, MarketplaceCheckoutStatus
from gift_cards import services as gc
from gift_cards.models import (
    GiftCard,
    GiftCardPurchase,
    GiftCardPurchaseStatus,
    GiftCardReservation,
    GiftCardReservationStatus,
    OrderTenderAllocation,
    OrderTenderType,
)
from orders.models import Order
from payments.models import Payment, PaymentStatus as GatewayPaymentStatus


def _to_minor(amount: Decimal) -> int:
    return int((Decimal(str(amount)) * Decimal("100")).to_integral_exact())


# Compute Checkout Tender Summary
def compute_checkout_tender_summary(
    session: MarketplaceCheckoutSession,
    *,
    as_of: datetime | None = None,
) -> dict:
    """Compute exact remaining payable online amount without altering taxable totals."""
    ts = as_of or timezone.now()
    grand_total_minor = _to_minor(session.grand_total)
    reserved_minor = (
        GiftCardReservation.objects.filter(
            checkout_session_id=session.pk,
            status=GiftCardReservationStatus.RESERVED,
            expires_at__gt=ts,
        ).aggregate(s=Sum("amount_minor"))["s"]
        or 0
    )
    remaining_minor = max(0, grand_total_minor - reserved_minor)
    return {
        "checkout_session_id": session.pk,
        "currency": session.currency,
        "order_grand_total_minor": grand_total_minor,
        "reserved_gift_card_minor": reserved_minor,
        "remaining_online_payable_minor": remaining_minor,
        "tax_basis_unchanged": True,
        "is_coupon": False,
    }


# Atomic Gift Card Hold Linked to Checkout Session
def reserve_gift_card_for_checkout(
    *,
    session_id: UUID,
    card_id: UUID,
    customer,
    requested_amount_minor: int,
    idempotency_key: str,
    require_live_gate: bool = True,
    now: datetime | None = None,
) -> dict:
    """Atomically reserve gift card balance against an owned RESERVED checkout session."""
    if require_live_gate and not getattr(settings, "GIFT_CARD_LIVE_REDEMPTION_ENABLED", False):
        raise gc.GiftCardError(
            "Gift card checkout redemption is disabled pending policy approval.",
            code="gift_card_redemption_disabled",
        )
    ts = now or timezone.now()
    clean_amt = gc._validate_positive_minor(requested_amount_minor)

    with transaction.atomic():
        session = (
            MarketplaceCheckoutSession.objects.select_for_update()
            .filter(pk=session_id)
            .first()
        )
        if session is None or session.customer_id != customer.pk:
            raise gc.GiftCardError("Checkout session not found.", code="checkout_not_found")
        if session.status != MarketplaceCheckoutStatus.RESERVED:
            raise gc.GiftCardError(
                f"Checkout session is not reserved (status: {session.status}).",
                code="checkout_not_reserved",
            )
        if session.expires_at is None or session.expires_at <= ts:
            raise gc.GiftCardError("Checkout session has expired.", code="checkout_expired")

        # Lock card after session for consistent deadlock-free ordering.
        GiftCard.objects.select_for_update().filter(pk=card_id).first()

        # Recompute idempotency first before enforcing remaining payable cap.
        existing = GiftCardReservation.objects.filter(
            gift_card_id=card_id,
            idempotency_key=(idempotency_key or "").strip(),
        ).first()
        if existing is not None:
            if (
                existing.checkout_session_id != session.pk
                or existing.amount_minor != clean_amt
                or existing.customer_id != customer.pk
            ):
                raise gc.GiftCardError("Idempotency key conflict.", code="idempotency_conflict")
            return {
                "reservation": existing,
                "reused": True,
                "tender_summary": compute_checkout_tender_summary(session, as_of=ts),
            }

        summary = compute_checkout_tender_summary(session, as_of=ts)
        if clean_amt > summary["remaining_online_payable_minor"]:
            raise gc.GiftCardError(
                "Requested gift card amount exceeds remaining checkout payable balance.",
                code="exceeds_payable_amount",
            )

        reservation, reused = gc.reserve_gift_card_balance(
            card_id=card_id,
            customer=customer,
            amount_minor=clean_amt,
            idempotency_key=idempotency_key,
            expires_at=session.expires_at,
            checkout_session=session,
            currency=session.currency,
            require_live_gate=False,
            now=ts,
        )
        return {
            "reservation": reservation,
            "reused": reused,
            "tender_summary": compute_checkout_tender_summary(session, as_of=ts),
        }


# Release Checkout Gift Card Reservations
def release_checkout_gift_card_reservations(
    *,
    session_id: UUID,
    reason: str = "Checkout cancelled.",
    expired: bool = False,
    actor=None,
    now: datetime | None = None,
) -> dict:
    """Release all active gift card reservations for a checkout session (cancel/expire/fail)."""
    ts = now or timezone.now()
    with transaction.atomic():
        active = list(
            GiftCardReservation.objects.filter(
                checkout_session_id=session_id,
                status=GiftCardReservationStatus.RESERVED,
            )
            .order_by("gift_card_id", "id")
            .values_list("pk", "gift_card_id")
        )
        card_ids = sorted({cid for _, cid in active})
        if card_ids:
            # Lock cards in deterministic ascending PK order.
            list(GiftCard.objects.select_for_update().filter(pk__in=card_ids).order_by("pk"))

        released_count = 0
        for res_id, _ in active:
            gc.release_gift_card_reservation(
                reservation_id=res_id,
                reason=reason,
                expired=expired,
                actor=actor,
                now=ts,
            )
            released_count += 1
    return {"checkout_session_id": session_id, "released_count": released_count, "expired": expired}


# Handle Gift Card Purchase Payment Event
def handle_gift_card_purchase_payment_event(
    *,
    purchase_id: UUID,
    payment_id: UUID,
    actor=None,
    key_ring=None,
    now: datetime | None = None,
) -> dict:
    """Idempotent webhook/callback handler foundation for gift card purchases.

    - ``CAPTURED`` -> activates card once (duplicate events return ``already_activated=True``).
    - ``FAILED`` / ``EXPIRED`` / ``CANCELLED`` -> transitions purchase cleanly; NEVER activates.
    """
    ts = now or timezone.now()
    with transaction.atomic():
        purchase = GiftCardPurchase.objects.select_for_update().filter(pk=purchase_id).first()
        if purchase is None:
            raise gc.GiftCardError("Gift card purchase not found.", code="purchase_not_found")
        payment = Payment.objects.select_for_update().filter(pk=payment_id).first()
        if payment is None or payment.method != "ONLINE":
            raise gc.GiftCardError("Valid online payment record required.", code="payment_not_verified")
        if payment.currency != purchase.currency or payment.amount_minor != purchase.amount_minor:
            raise gc.GiftCardError("Payment amount/currency mismatch.", code="payment_mismatch")

        if purchase.payment_id is None:
            purchase.payment = payment
            purchase.save(update_fields=["payment", "updated_at"])
        elif purchase.payment_id != payment.pk:
            raise gc.GiftCardError("Purchase is already linked to a different payment.", code="payment_mismatch")

        if payment.status == GatewayPaymentStatus.CAPTURED:
            card, plaintext_code, already = gc.activate_gift_card_from_purchase(
                purchase_id=purchase.pk,
                actor=actor,
                key_ring=key_ring,
                now=ts,
            )
            return {
                "outcome": "ALREADY_ACTIVATED" if already else "ACTIVATED",
                "purchase_status": GiftCardPurchaseStatus.ACTIVATED,
                "card": card,
                "one_time_code": plaintext_code,
            }

        terminal_map = {
            GatewayPaymentStatus.FAILED: GiftCardPurchaseStatus.FAILED,
            GatewayPaymentStatus.EXPIRED: GiftCardPurchaseStatus.EXPIRED,
            GatewayPaymentStatus.CANCELLED: GiftCardPurchaseStatus.CANCELLED,
        }
        if payment.status in terminal_map and purchase.status == GiftCardPurchaseStatus.PENDING_PAYMENT:
            new_status = terminal_map[payment.status]
            purchase.status = new_status
            if new_status in (GiftCardPurchaseStatus.CANCELLED, GiftCardPurchaseStatus.EXPIRED):
                purchase.cancelled_at = ts
                purchase.save(update_fields=["status", "cancelled_at", "updated_at"])
            else:
                purchase.save(update_fields=["status", "updated_at"])
            return {
                "outcome": new_status,
                "purchase_status": new_status,
                "card": None,
                "one_time_code": None,
            }

        return {
            "outcome": "NO_OP",
            "purchase_status": purchase.status,
            "card": None,
            "one_time_code": None,
        }


# Consume Checkout Gift Card For Order
def consume_checkout_gift_card_for_order(
    *,
    session_id: UUID,
    order_id: UUID,
    online_payment_id: UUID | None = None,
    actor=None,
    now: datetime | None = None,
) -> dict:
    """Consume checkout gift card holds and persist OrderTenderAllocation evidence.

    If any hold already expired/released before order confirmation (late capture
    edge case), aborts without debiting released funds and returns
    ``reconciliation_required=True``.
    """
    ts = now or timezone.now()
    with transaction.atomic():
        order = Order.objects.select_for_update().filter(pk=order_id).first()
        if order is None:
            raise gc.GiftCardError("Order not found.", code="order_not_found")
        if order.checkout_session_id is not None and order.checkout_session_id != session_id:
            raise gc.GiftCardError("Checkout session does not match order.", code="session_mismatch")

        payment = None
        if online_payment_id is not None:
            payment = Payment.objects.select_for_update().filter(pk=online_payment_id).first()
            if payment is None or payment.order_id != order.pk:
                raise gc.GiftCardError("Online payment does not match order.", code="payment_mismatch")

        reservations = list(
            GiftCardReservation.objects.filter(checkout_session_id=session_id)
            .order_by("gift_card_id", "id")
        )
        if not reservations:
            return {
                "reconciliation_required": False,
                "allocations": [],
                "gift_card_total_minor": 0,
                "online_total_minor": 0,
            }

        # Check for expired/released holds (late online capture protection).
        for res in reservations:
            if res.status in (GiftCardReservationStatus.EXPIRED, GiftCardReservationStatus.RELEASED):
                return {
                    "reconciliation_required": True,
                    "reason": "gift_card_reservation_no_longer_held",
                    "allocations": [],
                    "gift_card_total_minor": 0,
                    "online_total_minor": 0,
                }
            if res.status == GiftCardReservationStatus.RESERVED and res.expires_at <= ts:
                return {
                    "reconciliation_required": True,
                    "reason": "gift_card_reservation_expired",
                    "allocations": [],
                    "gift_card_total_minor": 0,
                    "online_total_minor": 0,
                }

        card_ids = sorted({r.gift_card_id for r in reservations})
        list(GiftCard.objects.select_for_update().filter(pk__in=card_ids).order_by("pk"))

        order_total_minor = _to_minor(order.grand_total)
        gc_total_minor = sum(r.amount_minor for r in reservations)
        if gc_total_minor > order_total_minor:
            raise gc.GiftCardError("Gift card holds exceed order grand total.", code="exceeds_payable_amount")

        online_expected_minor = order_total_minor - gc_total_minor
        if online_expected_minor > 0:
            if payment is None or payment.status != GatewayPaymentStatus.CAPTURED:
                raise gc.GiftCardError(
                    "Remaining payable balance requires verified CAPTURED online payment.",
                    code="payment_not_verified",
                )
            if payment.currency != order.currency or _to_minor(payment.captured_amount) != online_expected_minor:
                raise gc.GiftCardError(
                    "Captured online payment does not match remaining order payable amount.",
                    code="payment_mismatch",
                )

        allocations = []
        for res in reservations:
            consumed = gc.consume_gift_card_reservation(
                reservation_id=res.pk,
                order=order,
                actor=actor,
                now=ts,
            )
            alloc, _ = OrderTenderAllocation.objects.get_or_create(
                order=order,
                idempotency_key=f"gc-res:{consumed.pk}",
                defaults={
                    "tender_type": OrderTenderType.GIFT_CARD,
                    "currency": consumed.currency,
                    "amount_minor": consumed.amount_minor,
                    "gift_card_reservation": consumed,
                },
            )
            allocations.append(alloc)

        if online_expected_minor > 0 and payment is not None:
            onl_alloc, _ = OrderTenderAllocation.objects.get_or_create(
                order=order,
                idempotency_key=f"pay:{payment.pk}",
                defaults={
                    "tender_type": OrderTenderType.ONLINE,
                    "currency": payment.currency,
                    "amount_minor": online_expected_minor,
                    "payment": payment,
                },
            )
            allocations.append(onl_alloc)

        return {
            "reconciliation_required": False,
            "allocations": allocations,
            "gift_card_total_minor": gc_total_minor,
            "online_total_minor": online_expected_minor,
            "tax_basis_unchanged": True,
        }


# Refund Balance Restoration to Original Gift Card
def restore_order_gift_card_refund(
    *,
    tender_allocation_id: UUID,
    amount_minor: int,
    refund_ref: str,
    actor=None,
    reason: str = "Order refund restoration.",
    require_policy_gate: bool = True,
    now: datetime | None = None,
) -> dict:
    """Idempotent gift-card refund restoration foundation (gated pending GC-P04)."""
    if require_policy_gate:
        raise gc.GiftCardError(
            "Mixed-payment refund allocation and expiry restoration remain blocked pending GC-P04 approval.",
            code="refund_policy_unresolved",
        )
    clean_amt = gc._validate_positive_minor(amount_minor)
    clean_ref = (refund_ref or "").strip()
    if not clean_ref:
        raise gc.GiftCardError("refund_ref is required.", code="invalid_request")
    ts = now or timezone.now()

    with transaction.atomic():
        alloc = (
            OrderTenderAllocation.objects.select_for_update(of=("self",))
            .select_related("gift_card_reservation")
            .filter(pk=tender_allocation_id)
            .first()
        )
        if alloc is None or alloc.tender_type != OrderTenderType.GIFT_CARD or alloc.gift_card_reservation is None:
            raise gc.GiftCardError("Gift card tender allocation not found.", code="allocation_not_found")

        # Idempotent check before cap check.
        card_id = alloc.gift_card_reservation.gift_card_id
        from gift_cards.models import GiftCardTransaction, GiftCardTransactionType

        if GiftCardTransaction.objects.filter(
            gift_card_id=card_id,
            tx_type=GiftCardTransactionType.REFUND_RESTORE,
            source_domain="order_tender_refund",
            source_id=f"{alloc.pk}:{clean_ref}",
        ).exists():
            return {"allocation": alloc, "reused": True}

        if alloc.refunded_minor + clean_amt > alloc.amount_minor:
            raise gc.GiftCardError(
                "Refund exceeds allocated gift card tender amount.",
                code="refund_exceeds_allocation",
            )

        card = gc.restore_gift_card_balance(
            card_id=card_id,
            amount_minor=clean_amt,
            source_domain="order_tender_refund",
            source_id=f"{alloc.pk}:{clean_ref}",
            actor=actor,
            reason=reason,
            now=ts,
        )
        alloc.refunded_minor += clean_amt
        alloc.save(update_fields=["refunded_minor", "updated_at"])
        return {"allocation": alloc, "card": card, "reused": False}
