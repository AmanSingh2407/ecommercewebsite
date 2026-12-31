"""Capture-scoped refund ledger. Only provider reads can finalize reversals."""
import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone
from orders.models import Order
from .gateway_orders import _outside_transaction
from .gateways.exceptions import GatewayError
from .gateways.registry import get_refund_gateway, get_verification_gateway
from .models import CODCollection, Payment, PaymentAttempt, Refund, RefundStatus as R
from .services import PaymentError, _actor, _atomic, _minor, _reference, _require, _validate_snapshot
from .settlement import _audit, _staff

REASONS = {"CANCELLATION": "Order cancellation", "RETURN": "Product return",
           "ADJUSTMENT": "Payment adjustment", "DUPLICATE": "Additional payment",
           "LATE": "Late payment"}
IN_FLIGHT = {R.PROCESSING, R.PENDING, R.UNKNOWN}
RESERVED = IN_FLIGHT | {R.REQUESTED, R.APPROVED, R.PROCESSED}
STALE = timedelta(minutes=15)


# Visible
def visible(actor, *, admin=False):
    rows = Refund.objects.select_related("payment__order", "attempt").filter(
        payment__order__order_scope=Order.Scope.LEGACY,
    )
    if admin:
        _staff(actor, "refund.view")
        return rows
    return rows.filter(payment__order__customer=_actor(actor))


# Scope
def _scope(payment_id, attempt_id, actor, action):
    if action != "system":
        _require(actor is not None, "forbidden")
        _staff(actor, "refund." + action, lock=True)
    # Lock order (Order -> Payment -> PaymentAttempt -> Refund) prevents deadlocks
    # and serializes concurrent refund reservations against the same capture.
    order_id = Payment.objects.values_list("order_id", flat=True).get(pk=payment_id)
    order = Order.objects.select_for_update().get(pk=order_id)
    _require(order.order_scope == Order.Scope.LEGACY, "marketplace_orders_unsupported")
    _require(actor is None or actor.pk != order.customer_id, "forbidden")
    payment = Payment.objects.select_for_update().get(pk=payment_id, order=order)
    _validate_snapshot(order, payment)
    if payment.method == "COD":
        collection = CODCollection.objects.select_for_update().get(payment=payment)
        _require(collection.status in ("VERIFIED", "RECONCILED") and collection.verified_at
                 and collection.verified_at == payment.captured_at and collection.verified_by_id
                 and collection.verified_by_id != collection.recorded_by_id
                 and collection.collected_amount == payment.captured_amount == payment.amount
                 and collection.currency == payment.currency, "collection_mismatch")
        raise PaymentError("manual_evidence_unavailable")
    _require(payment.method == "ONLINE" and payment.gateway_mode == "TEST" and payment.currency == "INR", "gateway_mismatch")
    attempts = PaymentAttempt.objects.select_for_update().filter(payment=payment)
    attempt = attempts.get(pk=attempt_id) if attempt_id else attempts.get(is_settlement=True)
    _require(attempt.status == "CAPTURED" and attempt.gateway_verified_at and attempt.captured_at
             and attempt.gateway_payment_id and attempt.gateway == payment.gateway
             and attempt.gateway_mode == payment.gateway_mode and attempt.observed_amount_minor
             and attempt.observed_currency == payment.currency, "unverified_capture")
    rows = list(Refund.objects.select_for_update().filter(payment=payment, attempt=attempt).order_by("pk"))
    for refund in rows:
        _require(refund.currency == payment.currency and refund.amount_minor == _minor(refund.amount)
                 and refund.gateway == payment.gateway and refund.gateway_mode == payment.gateway_mode,
                 "ledger_conflict")
    if attempt.is_settlement:
        processed = sum((r.amount for r in rows if r.status == R.PROCESSED), Decimal("0"))
        expected = "REFUNDED" if processed == payment.amount else "PARTIALLY_REFUNDED" if processed else "CAPTURED"
        _require(payment.status == expected and order.payment_status == ("PAID" if not processed else expected)
                 and payment.captured_amount == payment.amount and payment.refunded_amount == processed
                 and payment.amount_minor == attempt.observed_amount_minor, "ledger_conflict")
    else:
        _require(attempt.reconciliation_required, "capture_review_required")
    return order, payment, attempt, rows


# Balance
def _balance(attempt, rows):
    used = sum(r.amount_minor for r in rows if r.status in RESERVED or r.reconciliation_required)
    available = attempt.observed_amount_minor - used
    _require(available >= 0, "ledger_conflict")
    return Decimal(available).scaleb(-2)


# Refundable Balance
@_atomic
def refundable_balance(*, actor, payment_id, attempt_id=None):
    _, _, attempt, rows = _scope(payment_id, attempt_id, actor, "view")
    return _balance(attempt, rows)


# Eligible
def _eligible(order, attempt, reason):
    if attempt.is_settlement:
        _require(reason in ("CANCELLATION", "RETURN", "ADJUSTMENT"), "invalid_reason")
        if reason == "CANCELLATION":
            _require(order.status in ("CONFIRMED", "CANCELLED"), "cancellation_ineligible")
        if reason == "RETURN":
            _require(order.status == "DELIVERED", "return_ineligible")
    elif PaymentAttempt.objects.filter(payment=attempt.payment_id, is_settlement=True).exists():
        _require(reason == "DUPLICATE", "invalid_reason")
    else:
        _require(reason == "LATE" and (order.status in ("CANCELLED", "EXPIRED")
                 or (order.payment_expires_at and order.payment_expires_at <= timezone.now())), "invalid_reason")


# Validate Eligibility
@_atomic
def validate_eligibility(*, actor, payment_id, amount, currency, reason_code, attempt_id=None):
    """Advisory check for cancellation and return workflows. Only request_refund reserves."""
    order, payment, attempt, rows = _scope(payment_id, attempt_id, actor, "request")
    _require(_minor(amount) > 0 and currency == payment.currency, "invalid_amount")
    _eligible(order, attempt, reason_code)
    available = _balance(attempt, rows)
    _require(amount <= available, "insufficient_refundable_balance")
    return available


# Request Refund
@_atomic
def request_refund(*, actor, payment_id, amount, currency, reason_code, source_reference,
                   idempotency_key, attempt_id=None):
    order, payment, attempt, rows = _scope(payment_id, attempt_id, actor, "request")
    _require(isinstance(reason_code, str) and reason_code in REASONS, "invalid_reason")
    minor = _minor(amount)
    _require(minor > 0 and currency == payment.currency, "invalid_amount")
    key = _reference(idempotency_key, 128)
    ref = _reference(source_reference)
    digest = hashlib.sha256(json.dumps([str(actor.pk), str(payment.pk), str(attempt.pk), minor,
                                        currency, reason_code, ref], separators=(",", ":")).encode()).hexdigest()
    prior = Refund.objects.filter(payment=payment, idempotency_key=key).first()
    if prior:
        _require(prior.request_fingerprint == digest, "idempotency_conflict")
        return prior
    _eligible(order, attempt, reason_code)
    _require(not any(r.source_reference == ref and r.source_type == reason_code
                     and (r.status in RESERVED or r.reconciliation_required) for r in rows), "duplicate_source")
    _require(amount <= _balance(attempt, rows), "insufficient_refundable_balance")
    row = Refund.objects.create(payment=payment, attempt=attempt, refund_number="mmr_" + uuid4().hex,
        channel="ORIGINAL_GATEWAY", gateway=payment.gateway, gateway_mode=payment.gateway_mode,
        amount=amount, amount_minor=minor, currency=currency, reason_code=reason_code,
        reason=REASONS[reason_code], source_type=reason_code, source_reference=ref,
        idempotency_key=key, request_fingerprint=digest, requested_by=actor, requested_at=timezone.now())
    _audit(actor, row, "Refund requested")
    return row


# Locked
def _locked(refund_id, actor, action):
    link = Refund.objects.values("payment_id", "attempt_id").get(pk=refund_id)
    order, payment, attempt, rows = _scope(**link, actor=actor, action=action)
    row = next((r for r in rows if r.pk == refund_id or str(r.pk) == str(refund_id)), None)
    _require(row and row.channel == "ORIGINAL_GATEWAY" and row.currency == payment.currency
             and row.gateway == payment.gateway and row.gateway_mode == payment.gateway_mode, "refund_mismatch")
    return order, payment, attempt, rows, row


# Decide
@_atomic
def decide(*, actor, refund_id, action):
    _require(action in ("approve", "reject", "cancel"), "forbidden")
    order, _, attempt, rows, row = _locked(refund_id, actor, "reject" if action == "cancel" else action)
    target = {"approve": R.APPROVED, "reject": R.REJECTED, "cancel": R.CANCELLED}[action]
    if action == "approve":
        _require(row.requested_by_id and actor.pk != row.requested_by_id, "independent_verifier_required")
    if row.status == target:
        return row
    _require(row.status == R.REQUESTED or (action == "cancel" and row.status == R.APPROVED))
    _require(not row.gateway_refund_id and not row.reconciliation_required)
    if action == "approve":
        _eligible(order, attempt, row.reason_code)
        _balance(attempt, rows)
        row.approved_by, row.approved_at = actor, timezone.now()
    row.status = target
    row.save()
    _audit(actor, row, "Refund " + target)
    return row


def _approved(row):
    _require(row.approved_at and row.approved_by_id and row.requested_by_id
             and row.requested_by_id != row.approved_by_id, "independent_verifier_required")


# Begin
@_atomic
def _begin(actor, refund_id, gateway):
    order, payment, attempt, rows, row = _locked(refund_id, actor, "execute")
    _approved(row)
    if row.status in IN_FLIGHT or row.status in (R.PROCESSED, R.FAILED):
        return row, None
    _require(row.status == R.APPROVED and not row.gateway_refund_id and not row.reconciliation_required)
    _require((payment.gateway, payment.gateway_mode) == (gateway.name, gateway.mode), "gateway_mismatch")
    _eligible(order, attempt, row.reason_code)
    _balance(attempt, rows)
    _require(not any(r.status in IN_FLIGHT or r.reconciliation_required for r in rows), "refund_in_progress")
    row.status = R.PROCESSING
    row.save()
    _audit(actor, row, "Refund execution intent")
    return row, (attempt.gateway_payment_id, payment.gateway_order_id, attempt.observed_amount_minor,
                 sum(r.amount_minor for r in rows if r.status == R.PROCESSED))


# Uncertain
@_atomic
def _uncertain(refund_id, actor, *, stale=False):
    # Closing a committed intent must still work if the executor lost permissions.
    _, _, _, _, row = _locked(refund_id, None, "system")
    if row.status == R.PROCESSING and (not stale or row.updated_at <= timezone.now() - STALE):
        row.status, row.reconciliation_required = R.UNKNOWN, True
        row.save()
        _audit(actor, row, "Refund outcome unknown")
    return row


# Execute
def execute(*, actor, refund_id):
    _outside_transaction()
    _staff(actor, "refund.execute")
    gateway, reader = get_refund_gateway(), get_verification_gateway()
    # Commit the PROCESSING intent before calling the external gateway so network
    # timeouts leave an auditable UNKNOWN state rather than risking duplicate refunds.
    row, intent = _begin(actor, refund_id, gateway)
    if intent is None:
        return row
    payment_id, order_id, captured, processed = intent
    try:
        _require((reader.name, reader.mode) == (gateway.name, gateway.mode), "gateway_mismatch")
        original = reader.fetch_payment(payment_id)
        _require(original.payment_id == payment_id and original.order_id == order_id
                 and original.captured is True and original.status == "CAPTURED"
                 and original.amount_minor == captured and original.currency == row.currency
                 and type(original.refunded_minor) is int and original.refunded_minor == processed,
                 "provider_balance_mismatch")
        result = gateway.create_refund(payment_id, row.amount_minor, row.currency, row.refund_number)
        observed = _observe(row.pk, result, gateway, actor=actor, creation=True)
        if observed.reconciliation_required:
            raise GatewayError("refund_review_required")
        return observed
    except Exception:
        _uncertain(row.pk, actor)
        raise GatewayError("refund_review_required") from None


# Observe
@_atomic
def _observe(refund_id, result, gateway, *, actor=None, creation=False, event=None):
    _require(actor is not None or event is not None, "forbidden")
    action = "system" if event else ("execute" if creation else "reconcile")
    order, payment, attempt, rows, row = _locked(refund_id, actor, action)
    _approved(row)
    valid = ((gateway.name, gateway.mode) == (row.gateway, row.gateway_mode)
             and result.payment_id == attempt.gateway_payment_id and result.receipt == row.refund_number
             and result.currency == row.currency and type(result.amount_minor) is int
             and result.amount_minor == row.amount_minor and result.refund_id
             and row.gateway_refund_id in (None, result.refund_id)
             and result.status in (R.PENDING, R.PROCESSED, R.FAILED))
    if event:
        valid = (valid and event.gateway_refund_id == result.refund_id
                 and event.gateway_payment_id == result.payment_id
                 and event.event_data == {"amount_minor": result.amount_minor, "currency": result.currency})
    _require(row.status in IN_FLIGHT or row.status in (R.PROCESSED, R.FAILED), "refund_not_executed")
    disputed = bool(event and (
        (event.event_type == "refund.processed" and result.status == R.FAILED)
        or (event.event_type == "refund.failed" and result.status == R.PROCESSED)))
    if not valid or disputed or (row.status in (R.PROCESSED, R.FAILED) and not creation and result.status != row.status):
        row.reconciliation_required = True
        if row.status == R.PROCESSING:
            row.status = R.UNKNOWN
        row.save()
        _audit(actor, row, "Conflicting refund evidence")
        return row
    if row.status in (R.PROCESSED, R.FAILED):
        _audit(actor, row, "Refund status verified")
        return row
    _balance(attempt, rows)
    row.gateway_refund_id = result.refund_id
    row.status = R.PENDING if creation else result.status
    row.reconciliation_required = False
    if row.status == R.FAILED:
        row.failed_at = timezone.now()
    if row.status == R.PROCESSED:
        row.processed_at = timezone.now()
        if attempt.is_settlement:
            payment.refunded_amount += row.amount
            _require(payment.refunded_amount <= payment.captured_amount, "ledger_conflict")
            payment.status = ("REFUNDED" if payment.refunded_amount == payment.captured_amount
                              else "PARTIALLY_REFUNDED")
            order.payment_status = payment.status
            payment._save_financial_state()
            order._save_payment_status()
    row.save()
    _audit(actor, row, "Refund " + row.status)
    return row


# Reconcile
def reconcile(*, actor, refund_id, gateway_refund_id=None):
    _outside_transaction()
    row = _review_target(actor, refund_id)
    identifier = gateway_refund_id or row.gateway_refund_id
    if not identifier:
        return _uncertain(row.pk, actor, stale=True)
    _require(row.gateway_refund_id in (None, identifier), "refund_mismatch")
    gateway = get_verification_gateway()
    result = gateway.fetch_refund(identifier)
    _require(result.refund_id == identifier, "refund_mismatch")
    observed = _observe(row.pk, result, gateway, actor=actor)
    _require(not observed.reconciliation_required, "refund_review_required")
    return observed


# Review Target
@_atomic
def _review_target(actor, refund_id):
    _, _, _, _, row = _locked(refund_id, actor, "reconcile")
    _require(row.status in IN_FLIGHT or row.status in (R.PROCESSED, R.FAILED))
    _audit(actor, row, "Refund reconciliation requested")
    return row


# Observe Event
def observe_event(event, gateway, result):
    """Worker calls this under its event lease after an authoritative GET."""
    _require(event.status == "PROCESSING" and event.signature_verified_at
             and (event.gateway, event.gateway_mode) == (gateway.name, gateway.mode),
             "unverified_event")
    row = Refund.objects.filter(gateway=gateway.name, gateway_mode=gateway.mode,
                                gateway_refund_id=event.gateway_refund_id).first()
    if not row:
        row = Refund.objects.filter(gateway=gateway.name, gateway_mode=gateway.mode,
                                    refund_number=result.receipt).first()
    _require(row is not None, "unmatched_refund")
    return _observe(row.pk, result, gateway, event=event)
