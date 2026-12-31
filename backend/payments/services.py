"""Gateway-independent COD ledger. Only Orders opens or closes a payment.

Lock order: actor (writes), order, payment, collection. Orders locks inventory
and reservations afterwards. A new, uncommitted order has no competing readers.
"""
import json
import re
from decimal import Decimal, DecimalException
from functools import wraps
from hashlib import sha256
from uuid import uuid4

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.utils import timezone

from accounts.models import User
from authorization.services import has_permission
from cart.services import validate_active_customer
from catalog.models import validate_iso_4217_currency
from orders.models import Order, OrderStatus as S, PaymentMethod, PaymentStatus as O

from .gateways.base import OrderIntent
from .gateways.exceptions import GatewayError
from .gateways.registry import get_gateway, get_verification_gateway
from .models import CODCollection, CollectionStatus as C, GatewayOrderState as G, Payment, PaymentStatus as P


# Payment Error
class PaymentError(ValidationError):
    """Safe domain code. Never propagate raw evidence or database diagnostics."""

    def __init__(self, code):
        super().__init__("Payment operation unavailable.", code=code)


def _require(condition, code="payment_conflict"):
    if not condition:
        raise PaymentError(code)


# Atomic
def _atomic(operation):
    @wraps(operation)
    def run(*args, **kwargs):
        try:
            with transaction.atomic():
                return operation(*args, **kwargs)
        except PaymentError:
            raise
        except (ValidationError, IntegrityError, DecimalException, ObjectDoesNotExist):
            raise PaymentError("payment_conflict") from None
        except DatabaseError:
            raise PaymentError("payment_unavailable") from None
    return run


# Actor
def _actor(actor, permission=None, *, lock=False):
    _require(isinstance(actor, User) and actor.pk, "forbidden")
    users = User.objects.select_for_update() if lock else User.objects
    user = users.filter(pk=actor.pk).first()
    try:
        validate_active_customer(user)
    except ValidationError:
        raise PaymentError("forbidden") from None
    if permission:
        _require(has_permission(user, "payments." + permission), "forbidden")
    return user


# Minor
def _minor(amount):
    _require(isinstance(amount, Decimal) and amount.is_finite() and 0 <= amount < 10**16
             and amount.as_tuple().exponent >= -2, "invalid_amount")
    # Match the existing two-decimal ISO currency policy without rounding.
    if not amount:
        return 0
    numerator, denominator = amount.as_integer_ratio()
    units, remainder = divmod(numerator * 100, denominator)
    _require(not remainder, "invalid_amount")
    return units


# Payment-to-Order Snapshot Integrity Check
def _validate_snapshot(order, payment):
    _require(payment.order_id == order.pk and payment.method == order.payment_method
             and payment.currency == order.currency == validate_iso_4217_currency(order.currency)
             and payment.amount == order.grand_total and payment.amount_minor == _minor(order.grand_total)
             and 0 <= payment.refunded_amount <= payment.captured_amount <= payment.amount,
             "payment_mismatch")


# Validate
def _validate(order, payment):
    _validate_snapshot(order, payment)
    if payment.method == PaymentMethod.ONLINE:
        _require(payment.gateway_mode == "TEST", "gateway_mismatch")
        if payment.status in (P.PARTIALLY_REFUNDED, P.REFUNDED):
            _require(order.payment_status == payment.status and payment.refunded_amount > 0
                     and payment.captured_amount == payment.amount, "settlement_mismatch")
        elif payment.status == P.CAPTURED:
            _require(order.payment_status == O.PAID and payment.captured_amount == payment.amount
                     and payment.attempts.filter(is_settlement=True).exists(), "settlement_mismatch")
        else:
            _require(order.payment_status == O.PENDING and not payment.captured_amount, "payment_mismatch")
        return
    _require(payment.method == PaymentMethod.COD, "online_disabled")
    if payment.status == P.CAPTURED:
        _require(order.payment_status == O.PAID and order.status == S.DELIVERED
                 and payment.captured_amount == payment.amount and payment.captured_at is not None
                 and not payment.refunded_amount, "settlement_mismatch")
    else:
        expected = {S.CANCELLED: P.CANCELLED, S.EXPIRED: P.EXPIRED}.get(order.status, P.PENDING)
        _require(payment.status == expected and order.payment_status == O.UNPAID
                 and not payment.captured_amount and not payment.refunded_amount
                 and payment.captured_at is None, "payment_mismatch")


# Require Online Quotation
def require_online_quotation(token):
    _require(token is not None, "quotation_required")
    get_gateway()


# Online Gateway
def online_gateway(currency, amount=None):
    """Local readiness only. Require working verification configuration before initiation."""
    gateway = get_gateway()
    get_verification_gateway()
    if currency not in gateway.currencies:
        raise GatewayError("unsupported_currency")
    if amount is not None:
        gateway.validate(OrderIntent(_minor(amount), currency, "preview"))
    return gateway


# Online Available
def online_available(currency):
    try:
        online_gateway(currency)
    except GatewayError:
        return False
    return True


# Initialize Payment
def _initialize_payment(*, order):
    """Private placement hook, after order insert and before initial history. Never backfill."""
    _require(connection.in_atomic_block, "transaction_required")
    current = Order.objects.select_for_update().get(pk=order.pk)
    _require(current.order_scope == Order.Scope.LEGACY, "marketplace_orders_unsupported")
    online = current.payment_method == PaymentMethod.ONLINE
    existing = Payment.objects.select_for_update().filter(order=current).first()
    if existing:
        _validate(current, existing)
        return existing
    _require(current.status == S.PENDING and current.payment_status == (O.PENDING if online else O.UNPAID)
             and not current.status_history.exists(), "historical_review_required")
    payment = Payment(order=current, method=current.payment_method, amount=current.grand_total,
                      amount_minor=_minor(current.grand_total), currency=current.currency)
    if online:
        gateway = online_gateway(current.currency, current.grand_total)
        _require(current.payment_expires_at and current.payment_expires_at > timezone.now(), "payment_expired")
        payment.gateway, payment.gateway_mode = gateway.name, gateway.mode
        payment.gateway_order_state = G.NOT_STARTED
        payment.expires_at = current.payment_expires_at
    _validate(current, payment)
    payment._save_financial_state()
    return payment


# Sync Transition
def _sync_transition(*, order, target, now):
    """Orders has locked the order and authorized the transition, before stock work."""
    _require(connection.in_atomic_block, "transaction_required")
    _require(order.order_scope == Order.Scope.LEGACY, "marketplace_orders_unsupported")
    payment = Payment.objects.select_for_update().filter(order=order).first()
    if payment is None:
        # Preserve legacy unpaid fulfillment/expiry. Never infer a historical settlement.
        _require(order.payment_status in (O.UNPAID, O.PENDING, O.FAILED), "historical_review_required")
        return
    if payment.method == PaymentMethod.ONLINE:
        # Closing a local order cannot cancel a provider request already in flight.
        _validate_snapshot(order, payment)
        if target in (S.PROCESSING, S.PACKED, S.SHIPPED, S.DELIVERED):
            _require(not payment.refunds.filter(attempt__is_settlement=True,
                     status__in=["APPROVED", "PROCESSING", "PENDING", "UNKNOWN"]).exists(),
                     "refund_in_progress")
            _require(payment.gateway_mode == "TEST" and order.payment_status == O.PAID and payment.status == P.CAPTURED
                     and payment.captured_amount == payment.amount and not payment.refunded_amount
                     and not payment.reconciliation_required and payment.attempts.filter(
                         is_settlement=True, status="CAPTURED", reconciliation_required=False,
                         observed_amount_minor=payment.amount_minor, observed_currency=payment.currency,
                     ).exists(), "settlement_review_required")
            return
        _require(target in (S.CANCELLED, S.EXPIRED) and order.status == S.PENDING
                 and order.payment_status == O.PENDING and payment.status in (P.PENDING, P.AUTHORIZED)
                 and payment.expires_at == order.payment_expires_at and not payment.captured_amount
                 and not payment.attempts.filter(is_settlement=True).exists() and not payment.refunds.exists()
                 and payment.gateway_mode == "TEST", "settlement_review_required")
        if payment.gateway_order_state in (G.CREATING, G.UNKNOWN, G.CREATED):
            if payment.gateway_order_state == G.CREATING:
                payment.gateway_order_state = G.UNKNOWN
            payment.reconciliation_required = True
            payment.reconciliation_reason = "GATEWAY_ORDER_CLOSED_LOCALLY"
        payment.status = P.EXPIRED if target == S.EXPIRED else P.CANCELLED
        if target == S.CANCELLED:
            payment.cancelled_at = now
        payment._save_financial_state()
        return
    _validate(order, payment)
    _require(payment.status == P.PENDING and not payment.reconciliation_required
             and not CODCollection.objects.select_for_update().filter(payment=payment).exists()
             and not payment.attempts.exists() and not payment.refunds.exists(), "settlement_review_required")
    if target in (S.CANCELLED, S.EXPIRED):
        if target == S.EXPIRED:
            _require(order.status == S.PENDING and order.payment_expires_at and now >= order.payment_expires_at)
            payment.status = P.EXPIRED
        else:
            _require(order.status in (S.PENDING, S.CONFIRMED))
            payment.status, payment.cancelled_at = P.CANCELLED, now
        payment._save_financial_state()


# Locked
def _locked(order):
    current = Order.objects.select_for_update().get(pk=getattr(order, "pk", order))
    _require(current.order_scope == Order.Scope.LEGACY, "marketplace_orders_unsupported")
    payment = Payment.objects.select_for_update().filter(order=current).first()
    _require(payment is not None, "historical_review_required")
    _validate(current, payment)
    evidence = CODCollection.objects.select_for_update().filter(payment=payment).first()
    return current, payment, evidence


# Get Payment
@_atomic
def get_payment(*, order, actor):
    """Customer or authorized reader. Never return gateway identifiers or collection evidence."""
    user = _actor(actor)
    orders = Order.objects.filter(order_scope=Order.Scope.LEGACY)
    if not has_permission(user, "payments.payment.view"):
        orders = orders.filter(customer=user)
    current = orders.select_for_update().filter(pk=getattr(order, "pk", order)).first()
    _require(current is not None, "payment_unavailable")
    payment = Payment.objects.filter(order=current).first()
    _require(payment is not None, "historical_review_required")
    _validate(current, payment)
    return dict(id=payment.pk, order_id=current.pk, method=payment.method, amount=payment.amount,
                currency=payment.currency, status=payment.status)


# Get Transaction
@_atomic
def get_transaction(*, order, actor):
    _actor(actor, "transaction.view")
    _, payment, _ = _locked(order)
    return dict(id=payment.pk, status=payment.status, currency=payment.currency,
                amount=payment.amount, captured_amount=payment.captured_amount,
                refunded_amount=payment.refunded_amount, captured_at=payment.captured_at,
                reconciliation_required=payment.reconciliation_required)


# Get COD Collection
@_atomic
def get_cod_collection(*, order, actor):
    _actor(actor, "cod.view")
    _, _, row = _locked(order)
    _require(row is not None, "collection_missing")
    return dict(id=row.pk, status=row.status, currency=row.currency, expected_amount=row.expected_amount,
                collected_amount=row.collected_amount, collected_at=row.collected_at,
                verified_at=row.verified_at, reconciled_at=row.reconciled_at,
                collection_number=row.collection_number, collection_method=row.collection_method,
                collector_type=row.collector_type, courier_name=row.courier_name,
                courier_reference=row.courier_reference, remittance_reference=row.remittance_reference,
                discrepancy_reason=row.discrepancy_reason)


# Audit
def _audit(row, user, action):
    # Existing transaction-bound Django audit trail. Do not log amounts or references.
    LogEntry.objects.create(user_id=user.pk, content_type=ContentType.objects.get_for_model(CODCollection),
                            object_id=str(row.pk), object_repr="COD collection", action_flag=CHANGE,
                            change_message=action)


def _reference(value, limit=100):
    _require(isinstance(value, str) and len(value) <= limit
             and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]*", value), "invalid_reference")
    return value


# COD
def _cod(order, actor, action):
    user = _actor(actor, "cod." + action, lock=True)
    current, payment, row = _locked(order)
    _require(payment.method == PaymentMethod.COD, "cod_required")
    _require(user.pk != current.customer_id, "forbidden")
    _require(current.status == S.DELIVERED and current.delivered_at, "delivery_required")
    _require(not payment.attempts.exists() and not payment.refunds.exists(), "settlement_review_required")
    if action != "record":
        _require(row is not None, "collection_missing")
        _require(row.expected_amount == payment.amount and row.currency == payment.currency,
                 "collection_mismatch")
    return user, current, payment, row


# Record COD Collection
@_atomic
def record_cod_collection(*, order, actor, idempotency_key, collected_amount, currency,
                          collection_method, collector_type, courier_name="", courier_reference=None):
    """Trusted observed evidence only. The expected amount always comes from the order."""
    user, current, payment, row = _cod(order, actor, "record")
    key = _reference(idempotency_key, 128)
    observed = _minor(collected_amount)
    _require(currency == payment.currency, "currency_mismatch")
    _require(collection_method in ("CASH", "DIGITAL"), "invalid_method")
    if collector_type == "COURIER":
        _require(isinstance(courier_name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .&_-]{0,99}",
                                                               courier_name), "invalid_courier")
        courier_name = " ".join(courier_name.split()).upper()
        courier_reference = _reference(courier_reference)
    else:
        _require(collector_type == "STAFF" and courier_name == "" and courier_reference is None,
                 "invalid_collector")
    payload = [str(current.pk), observed, currency, collection_method, collector_type,
               courier_name, courier_reference]
    digest = sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()
    if row:
        _require(row.recorded_by_id == user.pk and row.idempotency_key == key
                 and row.request_fingerprint == digest, "collection_conflict")
        return row, False
    _require(payment.status == P.PENDING and not payment.reconciliation_required)
    _require(not CODCollection.objects.filter(recorded_by=user, idempotency_key=key).exists(),
             "collection_conflict")
    row = CODCollection(payment=payment, collection_number="COD-" + uuid4().hex,
                        expected_amount=payment.amount, collected_amount=collected_amount,
                        currency=payment.currency, collection_method=collection_method,
                        collector_type=collector_type, courier_name=courier_name,
                        courier_reference=courier_reference, recorded_by=user, collected_at=timezone.now(),
                        idempotency_key=key, request_fingerprint=digest)
    if observed != payment.amount_minor:
        row.status = C.DISPUTED
        row.discrepancy_reason = "SHORT_COLLECTION" if observed < payment.amount_minor else "EXCESS_COLLECTION"
        payment.reconciliation_required = True
        payment.reconciliation_reason = row.discrepancy_reason
        payment._save_financial_state()
    row._save_financial_state()
    _audit(row, user, "COD " + row.status)
    return row, True

def _complete(row, user, action):
    row._save_financial_state()
    _audit(row, user, action)
    return row


# Verify COD Collection
@_atomic
def verify_cod_collection(*, order, actor):
    user, current, payment, row = _cod(order, actor, "verify")
    _require(row.recorded_by_id != user.pk, "independent_verifier_required")
    _require(row.collected_amount == payment.amount, "collection_mismatch")
    if row.status in (C.VERIFIED, C.RECONCILED):
        _require(row.verified_by_id == user.pk)
        _accepted(payment, row)
        return row
    _require(row.status == C.RECORDED and payment.status == P.PENDING
             and not payment.reconciliation_required)
    now = timezone.now()
    row.status, row.verified_by, row.verified_at = C.VERIFIED, user, now
    payment.status, payment.captured_amount, payment.captured_at = P.CAPTURED, payment.amount, now
    payment.reconciliation_required = True
    payment.reconciliation_reason = "COD_REMITTANCE_PENDING"
    current.payment_status = O.PAID
    _validate(current, payment)
    payment._save_financial_state()
    current._save_payment_status()
    return _complete(row, user, "COD VERIFIED")


# Accepted
def _accepted(payment, row):
    _require(payment.status == P.CAPTURED and row.status in (C.VERIFIED, C.RECONCILED)
             and row.verified_by_id and row.recorded_by_id != row.verified_by_id
             and row.verified_at == payment.captured_at and row.collected_amount == payment.amount
             and row.expected_amount == payment.amount and row.currency == payment.currency,
             "settlement_mismatch")


# Reconcile COD Collection
@_atomic
def reconcile_cod_collection(*, order, actor, remittance_reference=None):
    user, _, payment, row = _cod(order, actor, "reconcile")
    _require(user.pk != row.recorded_by_id, "independent_verifier_required")
    _accepted(payment, row)
    if row.collector_type == "COURIER" or remittance_reference is not None:
        _reference(remittance_reference)
    if row.status == C.RECONCILED:
        _require(row.remittance_reference == remittance_reference and not payment.reconciliation_required)
        return row
    _require(payment.reconciliation_reason == "COD_REMITTANCE_PENDING" and payment.reconciliation_required)
    row.status, row.reconciled_at = C.RECONCILED, timezone.now()
    row.remittance_reference = remittance_reference
    payment.last_reconciled_at = row.reconciled_at
    payment.reconciliation_required, payment.reconciliation_reason = False, ""
    payment._save_financial_state()
    return _complete(row, user, "COD RECONCILED")


# Exception
def _exception(order, actor, reason, target):
    user, _, payment, row = _cod(order, actor, "verify" if target == C.REJECTED else "reconcile")
    _require(user.pk != row.recorded_by_id, "independent_verifier_required")
    _require(isinstance(reason, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{1,79}", reason),
             "invalid_reason_code")
    if row.status == target:
        _require(row.discrepancy_reason == reason)
        return row
    if target == C.REJECTED:
        _require(row.status == C.RECORDED and payment.status == P.PENDING)
    else:
        _require(row.status in (C.RECORDED, C.VERIFIED, C.RECONCILED))
        if row.status != C.RECORDED:
            _accepted(payment, row)
    # Never reverse a capture or overwrite its original verification/remittance.
    row.status, row.discrepancy_reason = target, reason
    payment.reconciliation_required = True
    payment.reconciliation_reason = "COD_" + target
    payment._save_financial_state()
    return _complete(row, user, "COD " + target)


# Dispute COD Collection
@_atomic
def dispute_cod_collection(*, order, actor, reason):
    return _exception(order, actor, reason, C.DISPUTED)


# Reject COD Collection
@_atomic
def reject_cod_collection(*, order, actor, reason):
    return _exception(order, actor, reason, C.REJECTED)


# Reconcile Payment
@_atomic
def reconcile_payment(*, order, actor):
    """Cross-check the ledger without repairing balances or accepting evidence."""
    _actor(actor, "transaction.reconcile")
    current, payment, row = _locked(order)
    _require(payment.method == PaymentMethod.COD, "use_online_reconciliation")
    _require(not payment.attempts.exists() and not payment.refunds.exists(), "settlement_review_required")
    if row:
        _require(current.status == S.DELIVERED and row.expected_amount == payment.amount
                 and row.currency == payment.currency, "collection_mismatch")
        if row.status in (C.VERIFIED, C.RECONCILED):
            _accepted(payment, row)
            _require(payment.last_reconciled_at == row.reconciled_at
                     and payment.reconciliation_required == (row.status == C.VERIFIED))
        elif row.status in (C.DISPUTED, C.REJECTED):
            _require(payment.reconciliation_required and row.discrepancy_reason, "settlement_review_required")
            if payment.status == P.CAPTURED:
                _require(row.status == C.DISPUTED and row.collected_amount == payment.amount
                         and row.verified_at == payment.captured_at and row.verified_by_id
                         and row.verified_by_id != row.recorded_by_id, "settlement_mismatch")
            else:
                _require(not row.verified_at and not row.reconciled_at, "settlement_mismatch")
        else:
            _require(row.status == C.RECORDED and payment.status == P.PENDING
                     and row.collected_amount == payment.amount)
    else:
        _require(payment.status != P.CAPTURED, "collection_missing")
    return dict(payment_status=payment.status, collection_status=row.status if row else None,
                reconciliation_required=payment.reconciliation_required)
