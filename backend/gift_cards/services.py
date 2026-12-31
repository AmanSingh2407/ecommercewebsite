"""Atomic, row-locked domain services for Gift Card Phase 1 foundation (FE-1F).

All monetary math uses exact integer minor units (e.g., paise). Plaintext gift
card codes and PINs are NEVER stored or logged. Live purchase and redemption
execution remain fail-closed behind ``GIFT_CARD_LIVE_PURCHASE_ENABLED`` and
``GIFT_CARD_LIVE_REDEMPTION_ENABLED`` (both default ``False``).
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max, Sum
from django.utils import timezone

from catalog.models import validate_iso_4217_currency
from gift_cards.codes import (
    GiftCardCodeError,
    compute_code_blind_index,
    compute_code_lookup_candidates,
    extract_code_last4,
    generate_gift_card_code,
    hash_gift_card_pin,
    normalize_gift_card_code,
)
from gift_cards.models import (
    GiftCard,
    GiftCardDeliveryMode,
    GiftCardPurchase,
    GiftCardPurchaseStatus,
    GiftCardReservation,
    GiftCardReservationStatus,
    GiftCardStatus,
    GiftCardTransaction,
    GiftCardTransactionType,
    MAX_MINOR,
)
from payments.models import Payment, PaymentStatus as GatewayPaymentStatus

_NON_SUSPENDABLE = frozenset({
    GiftCardStatus.EXPIRED,
    GiftCardStatus.CANCELLED,
    GiftCardStatus.REFUNDED,
})


# Gift Card Error
class GiftCardError(Exception):
    """Safe domain error for gift card lifecycle and ledger operations."""

    def __init__(self, message: str, *, code: str = "gift_card_error"):
        super().__init__(message)
        self.message = message
        self.code = code


# Validate Currency
def _validate_currency(raw: str) -> str:
    try:
        return validate_iso_4217_currency(raw)
    except ValidationError as exc:
        raise GiftCardError("Invalid ISO 4217 currency code.", code="invalid_currency") from exc


# Validate Positive Minor
def _validate_positive_minor(value: int, field_name: str = "amount_minor") -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise GiftCardError(f"{field_name} must be an integer.", code="invalid_amount")
    if value <= 0 or value > MAX_MINOR:
        raise GiftCardError(f"{field_name} must be between 1 and {MAX_MINOR}.", code="invalid_amount")
    return value


def _purchase_fingerprint(purchaser_id: int, currency: str, amount_minor: int, delivery_mode: str, recipient_email: str) -> str:
    raw = f"{purchaser_id}|{currency}|{amount_minor}|{delivery_mode}|{recipient_email.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# Append Tx
def _append_tx(
    *,
    card: GiftCard,
    tx_type: str,
    amount_minor: int,
    available_delta: int,
    reserved_delta: int,
    source_domain: str,
    source_id: str,
    actor=None,
    reason: str = "",
) -> GiftCardTransaction:
    last_seq = (
        GiftCardTransaction.objects.filter(gift_card_id=card.pk)
        .aggregate(m=Max("sequence"))["m"]
        or 0
    )
    return GiftCardTransaction.objects.create(
        gift_card=card,
        sequence=last_seq + 1,
        tx_type=tx_type,
        currency=card.currency,
        amount_minor=amount_minor,
        available_delta_minor=available_delta,
        reserved_delta_minor=reserved_delta,
        available_after_minor=card.available_balance_minor,
        reserved_after_minor=card.reserved_balance_minor,
        source_domain=source_domain,
        source_id=str(source_id),
        actor=actor,
        reason=(reason or "").strip()[:500],
    )


# Issue Card With Unique Code
def _issue_card_with_unique_code(
    *,
    currency: str,
    amount_minor: int,
    purchase: GiftCardPurchase | None,
    original_purchaser=None,
    claimed_by=None,
    pin: str | None = None,
    expires_at: datetime | None = None,
    key_ring=None,
    actor=None,
    source_domain: str,
    source_id: str,
    now: datetime,
) -> tuple[GiftCard, str]:
    pin_hash = ""
    if pin:
        try:
            pin_hash = hash_gift_card_pin(pin)
        except GiftCardCodeError as exc:
            raise GiftCardError(str(exc), code="invalid_pin") from exc

    for _ in range(5):
        plaintext_code = generate_gift_card_code()
        norm_code = normalize_gift_card_code(plaintext_code)
        blind_index, key_version = compute_code_blind_index(norm_code, key_ring=key_ring)
        last4 = extract_code_last4(norm_code)
        try:
            with transaction.atomic():
                card = GiftCard.objects.create(
                    code_blind_index=blind_index,
                    code_key_version=key_version,
                    code_last4=last4,
                    pin_hash=pin_hash,
                    currency=currency,
                    initial_amount_minor=amount_minor,
                    available_balance_minor=amount_minor,
                    reserved_balance_minor=0,
                    status=GiftCardStatus.ACTIVE,
                    purchase=purchase,
                    original_purchaser=original_purchaser,
                    claimed_by=claimed_by,
                    claimed_at=now if claimed_by is not None else None,
                    activated_at=now,
                    expires_at=expires_at,
                )
                _append_tx(
                    card=card,
                    tx_type=GiftCardTransactionType.ISSUE_ACTIVATE,
                    amount_minor=amount_minor,
                    available_delta=amount_minor,
                    reserved_delta=0,
                    source_domain=source_domain,
                    source_id=source_id,
                    actor=actor,
                    reason="Gift card issued and activated.",
                )
            return card, plaintext_code
        except IntegrityError:
            if purchase is not None and GiftCard.objects.filter(purchase_id=purchase.pk).exists():
                raise GiftCardError("Gift card already issued for this purchase.", code="duplicate_activation")
            continue
    raise GiftCardError("Failed to generate a unique gift card code.", code="code_generation_failed")


# Lookup Gift Card By Code
def lookup_gift_card_by_code(code: str, *, key_ring=None) -> GiftCard | None:
    """Rotation-safe blind-index lookup across active and retired key versions."""
    try:
        candidates = compute_code_lookup_candidates(code, key_ring=key_ring)
    except GiftCardCodeError as exc:
        raise GiftCardError("Invalid gift card code format.", code="invalid_code") from exc
    return GiftCard.objects.filter(code_blind_index__in=candidates).first()


# Create Gift Card Purchase
def create_gift_card_purchase(
    *,
    purchaser,
    currency: str,
    amount_minor: int,
    idempotency_key: str,
    delivery_mode: str = GiftCardDeliveryMode.SELF,
    recipient_email: str = "",
    expires_at: datetime | None = None,
    require_live_gate: bool = True,
) -> tuple[GiftCardPurchase, bool]:
    """Create an idempotent non-vendor GiftCardPurchase in PENDING_PAYMENT state."""
    if require_live_gate and not getattr(settings, "GIFT_CARD_LIVE_PURCHASE_ENABLED", False):
        raise GiftCardError(
            "Gift card purchases are disabled pending policy approval.",
            code="gift_card_purchase_disabled",
        )
    norm_curr = _validate_currency(currency)
    clean_amt = _validate_positive_minor(amount_minor)
    clean_idem = (idempotency_key or "").strip()
    if not clean_idem:
        raise GiftCardError("idempotency_key is required.", code="invalid_request")
    if delivery_mode not in GiftCardDeliveryMode.values:
        raise GiftCardError("Invalid delivery_mode.", code="invalid_request")
    clean_email = (recipient_email or "").strip().lower()
    if delivery_mode == GiftCardDeliveryMode.GIFT and not clean_email:
        raise GiftCardError("recipient_email is required for gift delivery.", code="invalid_request")

    fp = _purchase_fingerprint(purchaser.pk, norm_curr, clean_amt, delivery_mode, clean_email)
    deadline = expires_at or (timezone.now() + timedelta(minutes=15))

    with transaction.atomic():
        # Lock existing purchase by (purchaser, idempotency_key) so retries replay safely
        # and conflicting payloads return idempotency_conflict instead of double-charging.
        existing = (
            GiftCardPurchase.objects.select_for_update()
            .filter(purchaser_id=purchaser.pk, idempotency_key=clean_idem)
            .first()
        )
        if existing is not None:
            if existing.request_fingerprint != fp:
                raise GiftCardError(
                    "Idempotency key already used with different purchase parameters.",
                    code="idempotency_conflict",
                )
            return existing, True
        purchase = GiftCardPurchase.objects.create(
            purchaser=purchaser,
            currency=norm_curr,
            amount_minor=clean_amt,
            delivery_mode=delivery_mode,
            recipient_email=clean_email,
            status=GiftCardPurchaseStatus.PENDING_PAYMENT,
            idempotency_key=clean_idem,
            request_fingerprint=fp,
            expires_at=deadline,
        )
        return purchase, False


# Activate Gift Card From Purchase
def activate_gift_card_from_purchase(
    *,
    purchase_id: UUID,
    actor=None,
    expires_at: datetime | None = None,
    pin: str | None = None,
    key_ring=None,
    now: datetime | None = None,
) -> tuple[GiftCard, str | None, bool]:
    """Activate a gift card once its linked ONLINE payment is verified CAPTURED.

    Returns ``(gift_card, one_time_plaintext_code_or_None, already_activated)``.
    Prevents duplicate activation via row locks + OneToOne constraint + ledger idempotency.
    """
    ts = now or timezone.now()
    with transaction.atomic():
        purchase = (
            GiftCardPurchase.objects.select_for_update()
            .filter(pk=purchase_id)
            .first()
        )
        if purchase is None:
            raise GiftCardError("Gift card purchase not found.", code="purchase_not_found")

        if purchase.status == GiftCardPurchaseStatus.ACTIVATED:
            existing_card = GiftCard.objects.filter(purchase_id=purchase.pk).first()
            if existing_card is None:
                raise GiftCardError("Activated purchase is missing its gift card.", code="inconsistent_state")
            return existing_card, None, True

        if purchase.status != GiftCardPurchaseStatus.PENDING_PAYMENT:
            raise GiftCardError(
                f"Cannot activate purchase in status '{purchase.status}'.",
                code="invalid_status_transition",
            )

        if purchase.payment_id is None:
            raise GiftCardError(
                "Verified online payment is required before gift card activation.",
                code="payment_not_verified",
            )
        payment = Payment.objects.select_for_update().filter(pk=purchase.payment_id).first()
        if (
            payment is None
            or payment.method != "ONLINE"
            or payment.status != GatewayPaymentStatus.CAPTURED
        ):
            raise GiftCardError(
                "Linked online payment must be CAPTURED before activation.",
                code="payment_not_verified",
            )
        if payment.currency != purchase.currency or payment.amount_minor != purchase.amount_minor:
            raise GiftCardError(
                "Payment currency or amount does not match gift card purchase.",
                code="payment_mismatch",
            )

        claimed_by = purchase.purchaser if purchase.delivery_mode == GiftCardDeliveryMode.SELF else None
        card, plaintext_code = _issue_card_with_unique_code(
            currency=purchase.currency,
            amount_minor=purchase.amount_minor,
            purchase=purchase,
            original_purchaser=purchase.purchaser,
            claimed_by=claimed_by,
            pin=pin,
            expires_at=expires_at,
            key_ring=key_ring,
            actor=actor,
            source_domain="gift_card_purchase",
            source_id=str(purchase.pk),
            now=ts,
        )
        purchase.status = GiftCardPurchaseStatus.ACTIVATED
        purchase.activated_at = ts
        purchase.save(update_fields=["status", "activated_at", "updated_at"])
        return card, plaintext_code, False


# Issue Gift Card Internal
def issue_gift_card_internal(
    *,
    currency: str,
    amount_minor: int,
    source_id: str,
    actor=None,
    original_purchaser=None,
    claimed_by=None,
    pin: str | None = None,
    expires_at: datetime | None = None,
    key_ring=None,
    now: datetime | None = None,
) -> tuple[GiftCard, str]:
    """Policy-independent internal issuance helper for controlled tests / approved goodwill."""
    norm_curr = _validate_currency(currency)
    clean_amt = _validate_positive_minor(amount_minor)
    ts = now or timezone.now()
    return _issue_card_with_unique_code(
        currency=norm_curr,
        amount_minor=clean_amt,
        purchase=None,
        original_purchaser=original_purchaser,
        claimed_by=claimed_by,
        pin=pin,
        expires_at=expires_at,
        key_ring=key_ring,
        actor=actor,
        source_domain="internal_issue",
        source_id=str(source_id),
        now=ts,
    )


# Suspend Gift Card
def suspend_gift_card(*, card_id: UUID, reason: str, actor=None, now: datetime | None = None) -> GiftCard:
    clean_reason = (reason or "").strip()
    if len(clean_reason) < 5:
        raise GiftCardError("A suspension reason of at least 5 characters is required.", code="invalid_request")
    ts = now or timezone.now()
    with transaction.atomic():
        card = GiftCard.objects.select_for_update().filter(pk=card_id).first()
        if card is None:
            raise GiftCardError("Gift card not found.", code="card_not_found")
        if card.status == GiftCardStatus.SUSPENDED:
            raise GiftCardError("Gift card is already suspended.", code="invalid_status_transition")
        if card.status in _NON_SUSPENDABLE:
            raise GiftCardError(
                f"Cannot suspend gift card in status '{card.status}'.",
                code="invalid_status_transition",
            )
        card.status = GiftCardStatus.SUSPENDED
        card.suspended_at = ts
        card.suspension_reason = clean_reason[:500]
        card.save(update_fields=["status", "suspended_at", "suspension_reason", "updated_at"])
        return card


# Reactivate Gift Card
def reactivate_gift_card(*, card_id: UUID, now: datetime | None = None) -> GiftCard:
    ts = now or timezone.now()
    with transaction.atomic():
        card = GiftCard.objects.select_for_update().filter(pk=card_id).first()
        if card is None:
            raise GiftCardError("Gift card not found.", code="card_not_found")
        if card.status != GiftCardStatus.SUSPENDED:
            raise GiftCardError("Only suspended gift cards can be reactivated.", code="invalid_status_transition")
        if card.expires_at is not None and card.expires_at <= ts:
            raise GiftCardError("Expired gift card cannot be reactivated.", code="card_expired")
        if card.available_balance_minor == 0 and card.reserved_balance_minor == 0:
            card.status = GiftCardStatus.DEPLETED
        else:
            card.status = GiftCardStatus.ACTIVE
            if card.activated_at is None:
                card.activated_at = ts
        card.suspended_at = None
        card.suspension_reason = ""
        card.save(update_fields=["status", "activated_at", "suspended_at", "suspension_reason", "updated_at"])
        return card


# Expire Due Gift Cards
def expire_due_gift_cards(*, now: datetime | None = None, limit: int = 100, write_off_balance: bool = False) -> dict:
    """Expire due gift cards. Breakage write-off defaults False pending GC-P03."""
    ts = now or timezone.now()
    due_ids = list(
        GiftCard.objects.filter(
            status__in=(GiftCardStatus.ACTIVE, GiftCardStatus.DEPLETED),
            expires_at__isnull=False,
            expires_at__lte=ts,
        )
        .order_by("expires_at", "id")
        .values_list("pk", flat=True)[:limit]
    )
    expired_count = 0
    for cid in due_ids:
        with transaction.atomic():
            card = (
                GiftCard.objects.select_for_update()
                .filter(
                    pk=cid,
                    status__in=(GiftCardStatus.ACTIVE, GiftCardStatus.DEPLETED),
                    expires_at__lte=ts,
                )
                .first()
            )
            if card is None:
                continue
            if card.reserved_balance_minor > 0:
                # Never expire while an active checkout reservation holds balance.
                continue
            if write_off_balance and card.available_balance_minor > 0:
                amt = card.available_balance_minor
                card.available_balance_minor = 0
                _append_tx(
                    card=card,
                    tx_type=GiftCardTransactionType.EXPIRY_WRITE_OFF,
                    amount_minor=amt,
                    available_delta=-amt,
                    reserved_delta=0,
                    source_domain="gift_card_expiry",
                    source_id=str(card.pk),
                    reason="Balance written off upon gift card expiry.",
                )
            card.status = GiftCardStatus.EXPIRED
            card.save(update_fields=["status", "available_balance_minor", "updated_at"])
            expired_count += 1
    return {"checked_count": len(due_ids), "expired_count": expired_count, "executed_at": ts}


# Reserve Gift Card Balance
def reserve_gift_card_balance(
    *,
    card_id: UUID,
    customer,
    amount_minor: int,
    idempotency_key: str,
    expires_at: datetime | None = None,
    checkout_session=None,
    external_ref: str = "",
    currency: str | None = None,
    require_live_gate: bool = True,
    now: datetime | None = None,
) -> tuple[GiftCardReservation, bool]:
    """Atomically reserve partial or full gift card balance with row-level locking."""
    if require_live_gate and not getattr(settings, "GIFT_CARD_LIVE_REDEMPTION_ENABLED", False):
        raise GiftCardError(
            "Gift card redemption is disabled pending policy approval.",
            code="gift_card_redemption_disabled",
        )
    clean_amt = _validate_positive_minor(amount_minor)
    clean_idem = (idempotency_key or "").strip()
    if not clean_idem:
        raise GiftCardError("idempotency_key is required.", code="invalid_request")
    ts = now or timezone.now()
    hold_until = expires_at or (ts + timedelta(minutes=15))
    if hold_until <= ts:
        raise GiftCardError("Reservation expiry must be in the future.", code="invalid_request")

    with transaction.atomic():
        card = GiftCard.objects.select_for_update().filter(pk=card_id).first()
        if card is None:
            raise GiftCardError("Gift card not found.", code="card_not_found")

        existing = GiftCardReservation.objects.filter(
            gift_card_id=card.pk, idempotency_key=clean_idem,
        ).first()
        if existing is not None:
            if existing.amount_minor != clean_amt or existing.customer_id != customer.pk:
                raise GiftCardError("Idempotency key conflict.", code="idempotency_conflict")
            return existing, True

        if card.status != GiftCardStatus.ACTIVE:
            raise GiftCardError(f"Gift card is not active (status: {card.status}).", code="card_not_active")
        if card.expires_at is not None and card.expires_at <= ts:
            raise GiftCardError("Gift card has expired.", code="card_expired")
        if card.claimed_by_id is not None and card.claimed_by_id != customer.pk:
            raise GiftCardError("Gift card belongs to another account.", code="ownership_denied")
        if currency is not None and _validate_currency(currency) != card.currency:
            raise GiftCardError("Currency does not match gift card currency.", code="currency_mismatch")
        if card.available_balance_minor < clean_amt:
            raise GiftCardError("Insufficient gift card balance.", code="insufficient_balance")

        card.available_balance_minor -= clean_amt
        card.reserved_balance_minor += clean_amt
        card.save(update_fields=["available_balance_minor", "reserved_balance_minor", "updated_at"])

        reservation = GiftCardReservation.objects.create(
            gift_card=card,
            customer=customer,
            checkout_session=checkout_session,
            external_ref=(external_ref or "").strip()[:128],
            currency=card.currency,
            amount_minor=clean_amt,
            status=GiftCardReservationStatus.RESERVED,
            idempotency_key=clean_idem,
            expires_at=hold_until,
        )
        _append_tx(
            card=card,
            tx_type=GiftCardTransactionType.RESERVE,
            amount_minor=clean_amt,
            available_delta=-clean_amt,
            reserved_delta=clean_amt,
            source_domain="gift_card_reservation",
            source_id=str(reservation.pk),
            actor=customer,
            reason="Reserved balance for checkout.",
        )
        return reservation, False


# Consume Gift Card Reservation
def consume_gift_card_reservation(
    *,
    reservation_id: UUID,
    order=None,
    actor=None,
    now: datetime | None = None,
) -> GiftCardReservation:
    """Atomically finalize a RESERVED hold into a permanent REDEEM_CAPTURE debit."""
    ts = now or timezone.now()
    with transaction.atomic():
        res_stub = GiftCardReservation.objects.filter(pk=reservation_id).values("gift_card_id").first()
        if res_stub is None:
            raise GiftCardError("Reservation not found.", code="reservation_not_found")
        card = GiftCard.objects.select_for_update().filter(pk=res_stub["gift_card_id"]).first()
        res = GiftCardReservation.objects.select_for_update().filter(pk=reservation_id).first()
        if res.status == GiftCardReservationStatus.CONSUMED:
            return res
        if res.status != GiftCardReservationStatus.RESERVED:
            raise GiftCardError(
                f"Reservation cannot be consumed from status '{res.status}'.",
                code="invalid_status_transition",
            )
        if res.expires_at <= ts:
            raise GiftCardError("Reservation has expired.", code="reservation_expired")
        if card.reserved_balance_minor < res.amount_minor:
            raise GiftCardError("Reserved balance invariant violated.", code="inconsistent_state")

        card.reserved_balance_minor -= res.amount_minor
        if card.available_balance_minor == 0 and card.reserved_balance_minor == 0:
            card.status = GiftCardStatus.DEPLETED
        card.save(update_fields=["reserved_balance_minor", "status", "updated_at"])

        res.status = GiftCardReservationStatus.CONSUMED
        res.consumed_at = ts
        if order is not None:
            res.order = order
        res.save(update_fields=["status", "consumed_at", "order", "updated_at"])

        _append_tx(
            card=card,
            tx_type=GiftCardTransactionType.REDEEM_CAPTURE,
            amount_minor=res.amount_minor,
            available_delta=0,
            reserved_delta=-res.amount_minor,
            source_domain="gift_card_reservation",
            source_id=str(res.pk),
            actor=actor,
            reason="Redeemed balance captured for confirmed order.",
        )
        return res


# Release Gift Card Reservation
def release_gift_card_reservation(
    *,
    reservation_id: UUID,
    reason: str = "Released",
    expired: bool = False,
    actor=None,
    now: datetime | None = None,
) -> GiftCardReservation:
    """Release a RESERVED hold back to available balance (cancel, failure, or expiry)."""
    ts = now or timezone.now()
    with transaction.atomic():
        res_stub = GiftCardReservation.objects.filter(pk=reservation_id).values("gift_card_id").first()
        if res_stub is None:
            raise GiftCardError("Reservation not found.", code="reservation_not_found")
        card = GiftCard.objects.select_for_update().filter(pk=res_stub["gift_card_id"]).first()
        res = GiftCardReservation.objects.select_for_update().filter(pk=reservation_id).first()
        target_status = GiftCardReservationStatus.EXPIRED if expired else GiftCardReservationStatus.RELEASED
        if res.status in (GiftCardReservationStatus.RELEASED, GiftCardReservationStatus.EXPIRED):
            return res
        if res.status != GiftCardReservationStatus.RESERVED:
            raise GiftCardError(
                f"Cannot release reservation in status '{res.status}'.",
                code="invalid_status_transition",
            )
        card.reserved_balance_minor -= res.amount_minor
        card.available_balance_minor += res.amount_minor
        card.save(update_fields=["reserved_balance_minor", "available_balance_minor", "updated_at"])

        res.status = target_status
        res.released_at = ts
        res.release_reason = (reason or "Released").strip()[:255]
        res.save(update_fields=["status", "released_at", "release_reason", "updated_at"])

        tx_type = (
            GiftCardTransactionType.RESERVE_EXPIRE
            if expired
            else GiftCardTransactionType.RESERVE_RELEASE
        )
        _append_tx(
            card=card,
            tx_type=tx_type,
            amount_minor=res.amount_minor,
            available_delta=res.amount_minor,
            reserved_delta=-res.amount_minor,
            source_domain="gift_card_reservation",
            source_id=str(res.pk),
            actor=actor,
            reason=res.release_reason,
        )
        return res


# Expire Gift Card Reservations
def expire_gift_card_reservations(*, now: datetime | None = None, limit: int = 100) -> dict:
    ts = now or timezone.now()
    due_ids = list(
        GiftCardReservation.objects.filter(
            status=GiftCardReservationStatus.RESERVED,
            expires_at__lte=ts,
        )
        .order_by("expires_at", "id")
        .values_list("pk", flat=True)[:limit]
    )
    expired = 0
    for rid in due_ids:
        release_gift_card_reservation(
            reservation_id=rid,
            reason="Checkout reservation expired.",
            expired=True,
            now=ts,
        )
        expired += 1
    return {"checked_count": len(due_ids), "expired_count": expired, "executed_at": ts}


# Restore Gift Card Balance
def restore_gift_card_balance(
    *,
    card_id: UUID,
    amount_minor: int,
    source_domain: str,
    source_id: str,
    actor=None,
    reason: str = "Order refund restoration.",
    now: datetime | None = None,
) -> GiftCard:
    """Restore balance to a gift card from an eligible refund without exceeding initial amount."""
    clean_amt = _validate_positive_minor(amount_minor)
    ts = now or timezone.now()
    with transaction.atomic():
        card = GiftCard.objects.select_for_update().filter(pk=card_id).first()
        if card is None:
            raise GiftCardError("Gift card not found.", code="card_not_found")
        if GiftCardTransaction.objects.filter(
            gift_card_id=card.pk,
            tx_type=GiftCardTransactionType.REFUND_RESTORE,
            source_domain=source_domain,
            source_id=str(source_id),
        ).exists():
            return card
        if card.available_balance_minor + card.reserved_balance_minor + clean_amt > card.initial_amount_minor:
            raise GiftCardError(
                "Refund restoration would exceed original gift card initial amount.",
                code="balance_cap_exceeded",
            )
        card.available_balance_minor += clean_amt
        if card.status == GiftCardStatus.DEPLETED and (card.expires_at is None or card.expires_at > ts):
            card.status = GiftCardStatus.ACTIVE
        card.save(update_fields=["available_balance_minor", "status", "updated_at"])

        _append_tx(
            card=card,
            tx_type=GiftCardTransactionType.REFUND_RESTORE,
            amount_minor=clean_amt,
            available_delta=clean_amt,
            reserved_delta=0,
            source_domain=source_domain,
            source_id=str(source_id),
            actor=actor,
            reason=reason,
        )
        return card


# Reconcile Gift Card Balance
def reconcile_gift_card_balance(card_id: UUID) -> dict:
    """Verify card balances and sequence continuity strictly against immutable ledger."""
    card = GiftCard.objects.filter(pk=card_id).first()
    if card is None:
        raise GiftCardError("Gift card not found.", code="card_not_found")
    agg = GiftCardTransaction.objects.filter(gift_card_id=card.pk).aggregate(
        avail_sum=Sum("available_delta_minor"),
        res_sum=Sum("reserved_delta_minor"),
    )
    ledger_avail = agg["avail_sum"] or 0
    ledger_res = agg["res_sum"] or 0
    seqs = list(
        GiftCardTransaction.objects.filter(gift_card_id=card.pk)
        .order_by("sequence")
        .values_list("sequence", flat=True)
    )
    seq_contiguous = seqs == list(range(1, len(seqs) + 1))
    balanced = (
        ledger_avail == card.available_balance_minor
        and ledger_res == card.reserved_balance_minor
        and (card.available_balance_minor + card.reserved_balance_minor <= card.initial_amount_minor)
        and seq_contiguous
    )
    return {
        "card_id": card.pk,
        "currency": card.currency,
        "initial_amount_minor": card.initial_amount_minor,
        "card_available_minor": card.available_balance_minor,
        "card_reserved_minor": card.reserved_balance_minor,
        "ledger_available_minor": ledger_avail,
        "ledger_reserved_minor": ledger_res,
        "transaction_count": len(seqs),
        "sequence_contiguous": seq_contiguous,
        "balanced": balanced,
    }
