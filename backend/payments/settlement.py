"""Trusted Test Mode verification. Only provider reads can authorize an allocation."""
from datetime import timedelta
from hashlib import sha256

from django.conf import settings

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from orders import services as orders
from orders.models import Order, OrderStatus as S, PaymentMethod, PaymentStatus as O
from .gateway_orders import _outside_transaction, _unknown
from .gateways.exceptions import GatewayError
from .gateways.registry import get_verification_gateway
from .models import (AttemptStatus as A, GatewayOrderState as G, Payment, PaymentAttempt,
                     PaymentStatus as P, VerificationSource as Source)
from .services import PaymentError, _actor, _atomic, _require, _validate_snapshot


# Audit
def _audit(actor, obj, action):
    if actor is not None:
        LogEntry.objects.create(user_id=actor.pk, content_type=ContentType.objects.get_for_model(obj),
                                object_id=str(obj.pk), object_repr="Online payment",
                                action_flag=CHANGE, change_message=action)


def _staff(actor, permission, *, lock=False):
    user = _actor(actor, permission, lock=lock)
    _require(user.is_staff or user.is_superuser, "forbidden")
    return user


# Lookup
def _lookup(order, actor, gateway, source, *, lock=False):
    orders_qs, payments = Order.objects.all(), Payment.objects.all()
    if source == Source.CALLBACK:
        orders_qs = orders_qs.filter(customer=_actor(actor, lock=lock))
    elif source == Source.RECONCILIATION:
        reviewer = _staff(actor, "transaction.reconcile", lock=lock)
        orders_qs = orders_qs.exclude(customer=reviewer)
    else:
        _require(source == Source.WEBHOOK and actor is None, "forbidden")
    if lock:
        orders_qs = orders_qs.select_for_update()
        payments = payments.select_for_update()
    current = orders_qs.filter(pk=getattr(order, "pk", order), order_scope=Order.Scope.LEGACY).first()
    _require(current is not None, "payment_unavailable")
    payment = payments.filter(order=current, gateway=gateway.name, gateway_mode=gateway.mode,
                              method=PaymentMethod.ONLINE).first()
    _require(payment is not None and payment.gateway_mode == "TEST", "payment_unavailable")
    _validate_snapshot(current, payment)
    return current, payment


def _matches(payment, remote):
    return (remote.order_id == payment.gateway_order_id and remote.receipt == payment.gateway_receipt
            and remote.currency == payment.currency and type(remote.amount_minor) is int
            and remote.amount_minor == payment.amount_minor)


# Fetch
def _fetch(gateway, payment, payment_id):
    _outside_transaction()
    _require(payment.gateway_order_state == G.CREATED and payment.gateway_order_id, "gateway_order_missing")
    observed = gateway.fetch_payment(payment_id)
    _require(observed.payment_id == payment_id and observed.order_id == payment.gateway_order_id,
             "gateway_payment_mismatch")
    remote = gateway.fetch_order(payment.gateway_order_id)
    return observed, remote


# Identity
def _identity(payment, payment_id):
    attempts = PaymentAttempt.objects.filter(payment=payment)
    row = attempts.select_for_update().filter(gateway_payment_id=payment_id).first()
    if row is None:
        digest = sha256(f"{payment.pk}:{payment_id}".encode()).hexdigest()
        row = PaymentAttempt(payment=payment, gateway=payment.gateway, gateway_mode=payment.gateway_mode,
                             gateway_payment_id=payment_id, idempotency_key="provider:" + digest,
                             request_fingerprint=digest, amount=payment.amount, currency=payment.currency,
                             amount_minor=payment.amount_minor,
                             attempt_number=(attempts.aggregate(n=Max("attempt_number"))["n"] or 0) + 1)
    _require(row.gateway == payment.gateway and row.gateway_mode == payment.gateway_mode,
             "gateway_mismatch")
    return row


# Unverified
@_atomic
def _unverified(snapshot, gateway, payment_id, source, actor=None):
    """An authenticated identifier survived a failed lookup. Do not invent financial facts."""
    _, payment = _lookup(snapshot.order_id, actor, gateway, source, lock=True)
    _require(payment.pk == snapshot.pk and payment.gateway_order_id == snapshot.gateway_order_id)
    row = _identity(payment, payment_id)
    if row._state.adding:
        row.status = A.UNKNOWN
        if source == Source.CALLBACK:
            row.signature_verified_at = timezone.now()
        row._save_financial_state()
        _audit(actor, row, "Provider lookup pending")


# Attempt
def _attempt(payment, observed, source, now):
    row = _identity(payment, observed.payment_id)
    if source == Source.CALLBACK and not row.signature_verified_at:
        row.signature_verified_at = now
    if not row.gateway_verified_at:
        row.gateway_verified_at, row.verification_source = now, source
    if row.observed_amount_minor is None:
        row.observed_amount_minor, row.observed_currency = observed.amount_minor, observed.currency
    return row


# Review
def _review(payment, row, reason):
    row.reconciliation_required = True
    row._save_financial_state()
    payment.reconciliation_required = True
    if not payment.reconciliation_reason:
        payment.reconciliation_reason = reason
    payment._save_financial_state()
    return row


# Allocate
def _allocate(order, payment, row, now):
    # Persist the actual capture first. An unavailable reservation must not erase evidence.
    row.reconciliation_required = True
    row._save_financial_state()
    if payment.attempts.filter(is_settlement=True).exists() or payment.status == P.CAPTURED:
        return _review(payment, row, "EXTRA_CAPTURE")
    if (order.status != S.PENDING or payment.status in (P.CANCELLED, P.EXPIRED)
            or not payment.expires_at or now >= payment.expires_at):
        return _review(payment, row, "LATE_CAPTURE")
    if (order.payment_status != O.PENDING or payment.status not in (P.PENDING, P.AUTHORIZED)
            or payment.expires_at != order.payment_expires_at or payment.reconciliation_required
            or payment.refunds.exists() or payment.captured_amount or payment.refunded_amount):
        return _review(payment, row, "SETTLEMENT_CONFLICT")
    try:
        with transaction.atomic():
            row.is_settlement, row.reconciliation_required = True, False
            row._save_financial_state()
            payment.status, payment.captured_amount, payment.captured_at = P.CAPTURED, payment.amount, now
            payment._save_financial_state()
            orders._confirm_online_capture(order, payment, row)
    except ValidationError:
        row.refresh_from_db()
        payment.refresh_from_db()
        return _review(payment, row, "FULFILLMENT_REVIEW")
    return row


# Apply
@_atomic
def _apply(snapshot, gateway, observed, remote, source, actor=None):
    order, payment = _lookup(snapshot.order_id, actor, gateway, source, lock=True)
    _require(payment.pk == snapshot.pk and payment.gateway_order_state == G.CREATED
             and payment.gateway_order_id == observed.order_id == snapshot.gateway_order_id
             and payment.gateway_receipt == snapshot.gateway_receipt, "gateway_mismatch")
    now = timezone.now()
    row = _attempt(payment, observed, source, now)
    _audit(actor, row, "Provider verification via " + source)
    if source == Source.RECONCILIATION:
        payment.last_reconciled_at = now
        payment._save_financial_state()
    captured = observed.status == A.CAPTURED and observed.captured is True
    if captured and row.status != A.CAPTURED:
        row.status, row.captured_at = A.CAPTURED, now
    if (not _matches(payment, remote) or observed.amount_minor != payment.amount_minor
            or observed.currency != payment.currency or type(observed.amount_minor) is not int
            or (row.observed_amount_minor, row.observed_currency) != (observed.amount_minor, observed.currency)):
        return _review(payment, row, "GATEWAY_AMOUNT_MISMATCH")
    if observed.status == A.UNKNOWN and row.status in (A.CREATED, A.UNKNOWN):
        row.status = A.UNKNOWN
    if row.status == A.CAPTURED and type(observed.refunded_minor) is int and observed.refunded_minor > 0:
        processed = sum(row.refunds.filter(status="PROCESSED").values_list("amount_minor", flat=True))
        if processed == observed.refunded_minor and observed.status in ("REFUNDED", "CAPTURED"):
            row._save_financial_state()
            return row
    if observed.status == "REFUNDED" or type(observed.refunded_minor) is not int or observed.refunded_minor != 0:
        return _review(payment, row, "REFUND_REVIEW")
    if captured:
        if (remote.status != "PAID" or type(remote.amount_paid) is not int
                or remote.amount_paid != payment.amount_minor or type(remote.amount_due) is not int
                or remote.amount_due != 0):
            return _review(payment, row, "PROVIDER_ORDER_CONFLICT")
        if row.is_settlement or (not row._state.adding and row.reconciliation_required):
            # Never allocate an exceptional receipt by replaying it.
            row._save_financial_state()
            return row
        return _allocate(order, payment, row, now)
    if observed.captured is not False or observed.status not in (A.CREATED, A.AUTHORIZED, A.FAILED):
        return _review(payment, row, "STATUS_CONFLICT")
    if row.status == A.CAPTURED:
        row._save_financial_state()
        return row  # A delayed fetch must never downgrade a capture.
    if observed.status == A.AUTHORIZED:
        row.status, row.authorized_at = A.AUTHORIZED, row.authorized_at or now
        if (payment.status == P.PENDING and order.status == S.PENDING and payment.expires_at
                and payment.expires_at > now and not payment.reconciliation_required):
            payment.status = P.AUTHORIZED
            payment._save_financial_state()
    elif observed.status == A.FAILED and row.status != A.AUTHORIZED:
        row.status, row.failed_at = A.FAILED, row.failed_at or now
    row._save_financial_state()
    return row


# Legacy Payment Verification & Atomic Settlement
def verify_payment(*, order, actor, reported_order_id, payment_id, signature):
    """Internal customer callback. A signature alone is never sufficient."""
    _outside_transaction()
    gateway = get_verification_gateway()
    _, payment = _lookup(order, actor, gateway, Source.CALLBACK)
    _require(gateway.verify_signature(stored_order_id=payment.gateway_order_id,
             reported_order_id=reported_order_id, payment_id=payment_id, signature=signature),
             "invalid_signature")
    try:
        observed, remote = _fetch(gateway, payment, payment_id)
    except GatewayError:
        _unverified(payment, gateway, payment_id, Source.CALLBACK, actor)
        raise
    return _apply(payment, gateway, observed, remote, Source.CALLBACK, actor)


# Reconcile Online Payment
def reconcile_online_payment(*, order, actor, payment_id):
    """Permissioned recovery after missed notifications. No manual paid override."""
    _outside_transaction()
    gateway = get_verification_gateway()
    _, payment = _lookup(order, actor, gateway, Source.RECONCILIATION)
    observed, remote = _fetch(gateway, payment, payment_id)
    return _apply(payment, gateway, observed, remote, Source.RECONCILIATION, actor)


# Recover Gateway Order
def recover_gateway_order(*, order, actor, gateway_order_id):
    """Associate a known provider order after an uncertain create. Never issue another POST."""
    _outside_transaction()
    gateway = get_verification_gateway()
    _, snapshot = _lookup(order, actor, gateway, Source.RECONCILIATION)
    _require(snapshot.gateway_order_state == G.UNKNOWN and snapshot.gateway_receipt, "recovery_unavailable")
    remote = gateway.fetch_order(gateway_order_id)
    return _recover(order, actor, gateway, snapshot, gateway_order_id, remote)


# Recover
@_atomic
def _recover(order, actor, gateway, snapshot, gateway_order_id, remote):
    _, payment = _lookup(order, actor, gateway, Source.RECONCILIATION, lock=True)
    _require(payment.pk == snapshot.pk and payment.gateway_order_state == G.UNKNOWN
             and not payment.gateway_order_id and payment.gateway_receipt == "mm_" + payment.pk.hex
             and remote.order_id == gateway_order_id and remote.receipt == payment.gateway_receipt
             and remote.amount_minor == payment.amount_minor and remote.currency == payment.currency,
             "recovery_mismatch")
    payment.gateway_order_id, payment.gateway_order_state = remote.order_id, G.CREATED
    if payment.reconciliation_reason in ("GATEWAY_CREATION_UNCERTAIN", "GATEWAY_CREATION_STALE"):
        payment.reconciliation_required, payment.reconciliation_reason = False, ""
    payment.last_reconciled_at = timezone.now()
    payment._save_financial_state()
    _audit(actor, payment, "Recovered provider order")
    return payment.pk


# Inspect
@_atomic
def _inspect(order, actor, gateway):
    current, payment = _lookup(order, actor, gateway, Source.RECONCILIATION, lock=True)
    if payment.gateway_order_state == G.CREATING:
        if payment.updated_at > timezone.now() - timedelta(minutes=5):
            return "IN_PROGRESS", None
        _unknown(payment, "GATEWAY_CREATION_STALE")
        _audit(actor, payment, "Stale creation held for reconciliation")
    if payment.gateway_order_state == G.UNKNOWN:
        return "PROVIDER_ID_REQUIRED", None
    if payment.gateway_order_state != G.CREATED:
        return "NO_PROVIDER_ORDER", None
    attempts = list(payment.attempts.select_for_update().order_by("attempt_number"))
    winner = next((a for a in attempts if a.is_settlement), None)
    reversed_status = (payment.status in (P.PARTIALLY_REFUNDED, P.REFUNDED)
                       and current.payment_status == payment.status and winner is not None
                       and sum(winner.refunds.filter(status="PROCESSED").values_list("amount_minor", flat=True))
                       == payment.refunded_amount * 100)
    accepted = (winner is not None and winner.status == A.CAPTURED
                and winner.observed_amount_minor == payment.amount_minor
                and winner.observed_currency == payment.currency
                and payment.captured_amount == payment.amount
                and (reversed_status or (payment.status == P.CAPTURED and current.payment_status == O.PAID))
                and current.status in (S.CONFIRMED, S.PROCESSING, S.PACKED, S.SHIPPED, S.DELIVERED))
    inconsistent = (winner is not None or payment.status == P.CAPTURED
                    or current.payment_status == O.PAID or payment.captured_amount > 0
                    or current.status in (S.CONFIRMED, S.PROCESSING, S.PACKED, S.SHIPPED, S.DELIVERED))
    if inconsistent and not accepted:
        payment.reconciliation_required = True
        payment.reconciliation_reason = payment.reconciliation_reason or "LEDGER_CONFLICT"
        payment._save_financial_state()
        _audit(actor, payment, "Settlement inconsistency held for review")
        return "LEDGER_CONFLICT", None
    return "LOOKUP", payment.gateway_order_id


# Reconcile Batch
def reconcile_batch(*, actor, after=None, limit=None):
    """Bounded keyset scan of existing obligations. No capture, creation or forced allocation."""
    _outside_transaction()
    user = _staff(actor, "transaction.reconcile")
    gateway = get_verification_gateway()
    maximum = settings.PAYMENTS_RECONCILIATION_BATCH_SIZE
    limit = maximum if limit is None else limit
    _require(type(limit) is int and 1 <= limit <= maximum, "invalid_limit")
    rows = Payment.objects.filter(method=PaymentMethod.ONLINE, gateway=gateway.name,
                                  gateway_mode=gateway.mode).exclude(order__customer=user)
    if after is not None:
        rows = rows.filter(pk__gt=after)
    page = list(rows.order_by("pk").values_list("pk", "order_id")[:limit])
    results = []
    for pk, order_id in page:
        try:
            status, provider_id = _inspect(order_id, user, gateway)
            if provider_id:
                ids = gateway.list_payment_ids(provider_id)
                status = "NO_ATTEMPTS"
                review = False
                for identifier in ids:
                    attempt = reconcile_online_payment(order=order_id, actor=user, payment_id=identifier)
                    review |= attempt.reconciliation_required
                    status = "VERIFIED"
                if review or Payment.objects.filter(pk=pk, reconciliation_required=True).exists():
                    status = "REVIEW_REQUIRED"
        except GatewayError:
            status = "PROVIDER_UNAVAILABLE"
        except PaymentError as exc:
            if exc.code == "forbidden":
                raise
            status = "REVIEW_REQUIRED"
        results.append((pk, status))
    return results
