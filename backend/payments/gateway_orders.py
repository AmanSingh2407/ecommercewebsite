"""Owner-only checkout preparation and safe provider order reuse."""
from dataclasses import dataclass
from datetime import timedelta

from django.db import connection
from django.utils import timezone

from orders.models import Order, OrderStatus, PaymentMethod, PaymentStatus as OrderPayment
from .gateways.base import GatewayOrder, OrderIntent
from .gateways.exceptions import GatewayError
from .gateways.registry import get_gateway, get_verification_gateway
from .models import GatewayOrderState as State, Payment, PaymentStatus
from .services import PaymentError, _actor, _atomic, _reference, _require, _validate_snapshot


MAX_RETRY_ATTEMPTS = 10


# Creation
@dataclass(frozen=True)
class _Creation:
    order_id: object
    payment_id: object
    intent: OrderIntent


def _outside_transaction():
    _require(not connection.in_atomic_block and connection.get_autocommit(), "transaction_active")


# Eligible
def _eligible(order, actor, gateway, *, retry=False):
    user = _actor(actor, lock=True)
    current = Order.objects.select_for_update().filter(
        pk=getattr(order, "pk", order), customer=user, order_scope=Order.Scope.LEGACY,
    ).first()
    _require(current is not None, "payment_unavailable")
    payment = Payment.objects.select_for_update().filter(order=current).first()
    _require(payment is not None, "payment_unavailable")
    _validate_snapshot(current, payment)
    _require(payment.method == PaymentMethod.ONLINE and payment.gateway == gateway.name
             and payment.gateway_mode == gateway.mode and payment.amount_minor > 0,
             "gateway_mismatch")
    _require(current.status == OrderStatus.PENDING and current.payment_status == OrderPayment.PENDING
             and payment.status == PaymentStatus.PENDING and not payment.captured_amount
             and payment.expires_at == current.payment_expires_at and payment.expires_at
             and payment.expires_at > timezone.now() and not payment.reconciliation_required
             and not payment.refunds.exists(), "payment_ineligible")
    _require(current.items.exists() and not current.items.filter(stock_reservation__isnull=False).exclude(
        stock_reservation__status="ACTIVE", stock_reservation__expires_at=payment.expires_at
    ).exists(), "reservation_unavailable")
    if retry:
        _require(payment.gateway_order_state == State.CREATED
                 and 0 < payment.attempts.count() <= MAX_RETRY_ATTEMPTS
                 and not payment.attempts.exclude(status="FAILED", reconciliation_required=False).exists(),
                 "retry_ineligible")
    else:
        _require(not payment.attempts.exists(), "payment_ineligible")
    intent = OrderIntent(payment.amount_minor, payment.currency, "mm_" + payment.pk.hex)
    gateway.validate(intent)
    _require(payment.gateway_receipt in (None, intent.receipt), "receipt_mismatch")
    return payment, _Creation(current.pk, payment.pk, intent)


# Begin
@_atomic
def _begin(order, actor, gateway):
    payment, creation = _eligible(order, actor, gateway)
    state = payment.gateway_order_state
    if state == State.CREATED:
        _require(gateway.valid_order_id(payment.gateway_order_id)
                 and payment.gateway_receipt == creation.intent.receipt, "gateway_mismatch")
        return payment.gateway_order_id
    if state == State.CREATING:
        # A lost worker must never turn an in-flight request into a new POST.
        if payment.updated_at <= timezone.now() - timedelta(minutes=5):
            _unknown(payment, "GATEWAY_CREATION_STALE")
            return None
        raise PaymentError("gateway_in_progress")
    _require(state == State.NOT_STARTED and not payment.gateway_order_id, "gateway_review_required")
    payment.gateway_receipt = creation.intent.receipt
    payment.gateway_order_state = State.CREATING
    payment._save_financial_state()
    return creation


# Finish
@_atomic
def _finish(creation, actor, gateway, result):
    payment, fresh = _eligible(creation.order_id, actor, gateway)
    _require(fresh == creation and payment.gateway_receipt == creation.intent.receipt
             and payment.gateway_order_state == State.CREATING and not payment.gateway_order_id,
             "gateway_conflict")
    _require(isinstance(result, GatewayOrder) and result.status == "CREATED"
             and gateway.valid_order_id(result.order_id) and type(result.amount_minor) is int
             and OrderIntent(result.amount_minor, result.currency, result.receipt) == creation.intent,
             "gateway_mismatch")
    payment.gateway_order_id = result.order_id
    payment.gateway_order_state = State.CREATED
    payment._save_financial_state()
    return result.order_id


# Unknown
def _unknown(payment, reason):
    payment.gateway_order_state = State.UNKNOWN
    payment.reconciliation_required = True
    payment.reconciliation_reason = reason
    payment._save_financial_state()


# Failure
@_atomic
def _failure(creation, *, refused=False):
    # Independent of the caller's current privileges. Only close our own committed intent.
    Order.objects.select_for_update().get(pk=creation.order_id)
    payment = Payment.objects.select_for_update().get(pk=creation.payment_id, order_id=creation.order_id)
    if (payment.gateway_order_state != State.CREATING or payment.gateway_order_id
            or payment.gateway_receipt != creation.intent.receipt):
        return
    if refused:
        payment.gateway_order_state = State.FAILED
        payment._save_financial_state()
    else:
        _unknown(payment, "GATEWAY_CREATION_UNCERTAIN")


# Create Gateway Order
def create_gateway_order(*, order, actor):
    """Return the stored provider ID. Call outside ATOMIC_REQUESTS and any manual transaction."""
    _outside_transaction()
    gateway = get_gateway()
    creation = _begin(order, actor, gateway)
    _require(creation is not None, "gateway_review_required")
    if isinstance(creation, str):
        return creation
    try:
        _outside_transaction()
        result = gateway.create_order(creation.intent)
    except GatewayError as exc:
        _failure(creation, refused=exc.code == "gateway_authentication")
        raise
    except Exception:
        _failure(creation)
        raise GatewayError("gateway_unavailable") from None
    try:
        return _finish(creation, actor, gateway, result)
    except PaymentError:
        _failure(creation)
        raise
    except Exception:
        _failure(creation)
        raise GatewayError("gateway_review_required") from None


# Verify Checkout Signature
@_atomic
def verify_checkout_signature(*, order, actor, reported_order_id, payment_id, signature):
    """Local authenticity check only. Never change order, attempt or payment balances."""
    gateway = get_gateway()
    payment, _ = _eligible(order, actor, gateway)
    _require(payment.gateway_order_state == State.CREATED and payment.gateway_order_id,
             "gateway_order_missing")
    return gateway.verify_signature(stored_order_id=payment.gateway_order_id,
                                    reported_order_id=reported_order_id,
                                    payment_id=payment_id, signature=signature)


# Checkout Snapshot
@_atomic
def _checkout_snapshot(order, actor, gateway, retry, key, *, bind=False):
    from hashlib import sha256
    from django.contrib.admin.models import CHANGE, LogEntry
    from django.contrib.contenttypes.models import ContentType

    payment, creation = _eligible(order, actor, gateway, retry=retry)
    _require(payment.gateway_order_state != State.UNKNOWN, "gateway_review_required")
    if retry or not bind:
        _require(payment.gateway_order_state == State.CREATED and gateway.valid_order_id(payment.gateway_order_id)
                 and payment.gateway_receipt == creation.intent.receipt, "gateway_conflict")
    if bind:
        # The actor lock serializes concurrent key bindings. The payment's single
        # durable provider identity remains authoritative even if audit logs expire.
        digest = sha256(("retry:" if retry else "initiate:").encode() + key.encode()).hexdigest()
        lookup = dict(user_id=actor.pk, content_type=ContentType.objects.get_for_model(Payment),
                      change_message="Checkout intent " + digest)
        previous = LogEntry.objects.filter(**lookup).first()
        if previous:
            _require(previous.object_id == str(payment.pk), "idempotency_conflict")
        else:
            LogEntry.objects.create(**lookup, object_id=str(payment.pk), object_repr="Online checkout",
                                    action_flag=CHANGE)
    return payment


# Checkout Configuration
def checkout_configuration(*, order, actor, idempotency_key, retry=False):
    """A retry can reopen only an existing, unpaid order with known failed attempts."""
    _outside_transaction()
    key = _reference(idempotency_key, 128)
    gateway = get_gateway()
    reader = get_verification_gateway()
    initial = _checkout_snapshot(order, actor, gateway, retry, key, bind=True)
    if retry:
        provider_id = initial.gateway_order_id
        remote = reader.fetch_order(provider_id)
        remote_ids = set(reader.list_payment_ids(provider_id))
        local_ids = set(initial.attempts.values_list("gateway_payment_id", flat=True))
        _require(remote.order_id == provider_id and remote.receipt == initial.gateway_receipt
                 and remote.amount_minor == initial.amount_minor and remote.currency == initial.currency
                 and remote.status in ("CREATED", "ATTEMPTED")
                 and type(remote.amount_paid) is int and remote.amount_paid == 0
                 and type(remote.amount_due) is int
                 and remote.amount_due == initial.amount_minor and remote_ids == local_ids
                 and 0 < len(remote_ids) <= MAX_RETRY_ATTEMPTS, "retry_ineligible")
        for identifier in remote_ids:
            evidence = reader.fetch_payment(identifier)
            _require(evidence.payment_id == identifier and evidence.order_id == provider_id
                     and evidence.currency == initial.currency and evidence.amount_minor == initial.amount_minor
                     and evidence.status == "FAILED" and evidence.captured is False
                     and type(evidence.refunded_minor) is int and evidence.refunded_minor == 0, "retry_ineligible")
    else:
        provider_id = create_gateway_order(order=order, actor=actor)
    current = _checkout_snapshot(order, actor, gateway, retry, key)
    _require(current.pk == initial.pk and current.gateway_order_id == provider_id, "gateway_conflict")
    if retry:
        _require(set(current.attempts.values_list("gateway_payment_id", flat=True)) == remote_ids,
                 "retry_ineligible")
    return dict(payment_id=current.pk, order_id=current.order_id, gateway=current.gateway,
                key_id=gateway.public_key_id(), gateway_order_id=current.gateway_order_id,
                amount_minor=current.amount_minor, currency=current.currency, status=current.status,
                expires_at=current.expires_at)
