"""Marketplace parent-order Payment initialization & Razorpay TEST gateway foundation (MV-1F.12A).

Canonical lock order:
    User -> Order -> Payment -> VendorSubOrder (sorted by pk)
    -> Inventory (sorted by pk) -> StockReservation (sorted by pk)

Scope boundaries (MV-1F.12A):
- One logical ``Payment`` per marketplace parent ``Order`` (never per vendor/warehouse).
- No payment capture, verification, webhook finalization, stock consumption, or
  order/suborder confirmation (deferred to MV-1F.12B).
- No new REST APIs (deferred to MV-1F.12C).
- Razorpay TEST mode and INR only (PhonePe not implemented; LIVE mode rejected).
- Partially cancelled, cancelled, expired, or reconciliation-flagged orders fail closed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from accounts.models import User
from authorization.services import has_permission
from cart.services import CartError, validate_active_customer
from checkout.marketplace_services import CHECKOUT_REFERENCE_TYPE
from checkout.models import MarketplaceCheckoutStatus
from inventory.models import Inventory, StockReservation
from inventory.services import InventoryError
from orders import marketplace_services as mkt_orders
from orders.models import (
    Order,
    OrderItem,
    OrderScope,
    OrderStatus,
    PaymentMethod,
    PaymentStatus as OrderPaymentStatus,
    VendorSubOrder,
)
from vendors.models import VendorMembership

from .gateway_orders import _outside_transaction, _unknown
from .gateways.base import GatewayOrder, OrderIntent
from .gateways.exceptions import GatewayError
from .gateways.registry import get_gateway, get_verification_gateway
from .models import (
    AttemptStatus as A,
    GatewayOrderState,
    Payment,
    PaymentAttempt,
    PaymentStatus,
    VerificationSource as Source,
)
from .services import PaymentError, _atomic, _minor, _require, _validate_snapshot
from .settlement import _attempt, _audit, _fetch, _identity, _matches, _review

PERM_MKT_PAYMENT_VIEW = "payments.marketplace.view"
PERM_MKT_PAYMENT_RECONCILE = "payments.marketplace.reconcile"
STALE_CREATION_AGE = timedelta(minutes=5)


# Gateway Creation Intent
@dataclass(frozen=True, slots=True)
class _GatewayCreationIntent:
    order_id: UUID
    payment_id: UUID
    intent: OrderIntent


# UUID
def _uuid(value, code: str = "invalid_identifier") -> UUID:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value).strip())
    except (ValueError, AttributeError, TypeError) as exc:
        raise PaymentError(code) from exc


# Require Gates
def _require_gates() -> None:
    enabled = bool(
        getattr(settings, "MARKETPLACE_PUBLIC_CATALOG_ENABLED", False)
        and getattr(settings, "MARKETPLACE_CART_ENABLED", False)
        and getattr(settings, "MARKETPLACE_CHECKOUT_ENABLED", False)
        and getattr(settings, "MARKETPLACE_ORDERS_ENABLED", False)
        and getattr(settings, "MARKETPLACE_PAYMENTS_ENABLED", False)
    )
    _require(enabled, "marketplace_payments_disabled")


# Require Customer
def _require_customer(user, *, lock: bool = False) -> User:
    _require(isinstance(user, User) and user.is_authenticated and user.pk, "forbidden")
    qs = User.objects.select_for_update() if lock else User.objects
    db_user = qs.filter(pk=user.pk).first()
    _require(db_user is not None, "forbidden")
    try:
        validate_active_customer(db_user)
    except CartError:
        raise PaymentError("forbidden") from None
    return db_user


# Require Admin Perm
def _require_admin_perm(actor, perm_code: str) -> User:
    """Require unaffiliated active admin with explicit permission (no superuser bypass)."""
    db_actor = _require_customer(actor)
    _require(not db_actor.is_superuser, "forbidden")
    _require(
        not VendorMembership.objects.filter(user_id=db_actor.pk, revoked_at__isnull=True).exists(),
        "forbidden",
    )
    _require(has_permission(db_actor, perm_code), "forbidden")
    return db_actor


# Validate Marketplace Order And Holds
def _validate_marketplace_order_and_holds(
    order: Order,
    *,
    now: datetime | None = None,
    payment: Payment | None = None,
) -> None:
    """Verify parent order, session, all suborders, items, and ACTIVE unexpired holds.

    Locks in strict order: VendorSubOrder (sorted) -> Inventory (sorted) -> StockReservation (sorted).
    When ``now`` is omitted, captures a fresh ``timezone.now()`` strictly after all row locks
    are acquired so lock waits or slow external gateway responses cannot reuse a stale clock.
    """
    _require(order.order_scope == OrderScope.MARKETPLACE, "legacy_order_not_supported")
    _require(order.status == OrderStatus.PENDING, "order_not_payable")
    expected_ps = OrderPaymentStatus.UNPAID if order.payment_method == PaymentMethod.COD else OrderPaymentStatus.PENDING
    _require(order.payment_status == expected_ps, "order_not_payable")
    _require(order.payment_expires_at is not None, "payment_expired")
    _require(order.checkout_session_id is not None, "invalid_order_snapshot")
    _require(order.checkout_session.status == MarketplaceCheckoutStatus.CONVERTED, "invalid_checkout_state")

    suborders = list(VendorSubOrder.objects.select_for_update().filter(order=order).order_by("pk"))
    _require(bool(suborders), "invalid_order_snapshot")
    # Fail closed on partially cancelled, cancelled, expired, or non-PENDING suborders.
    if any(s.status == OrderStatus.CANCELLED for s in suborders):
        raise PaymentError("partially_cancelled_order")
    if any(s.status != OrderStatus.PENDING for s in suborders):
        raise PaymentError("order_not_payable")

    sub_map = {s.pk: s for s in suborders}
    items = list(OrderItem.objects.filter(order=order).order_by("pk"))
    _require(bool(items), "invalid_order_snapshot")
    res_ids = sorted({i.stock_reservation_id for i in items if i.stock_reservation_id}, key=str)
    _require(len(res_ids) == len(items), "reservation_unavailable")

    inv_ids = sorted(
        set(StockReservation.objects.filter(pk__in=res_ids).values_list("inventory_id", flat=True)),
        key=str,
    )
    locked_invs = {
        inv.pk: inv
        for inv in Inventory.objects.select_for_update(of=("self",)).filter(pk__in=inv_ids).order_by("pk")
    }
    locked_res = {
        r.pk: r
        for r in StockReservation.objects.select_for_update(of=("self",)).filter(pk__in=res_ids).order_by("pk")
    }

    # Evaluate deadline strictly after row locks are held.
    check_time = timezone.now() if now is None else now
    _require(order.payment_expires_at > check_time, "payment_expired")
    if payment is not None and payment.method == PaymentMethod.ONLINE:
        _require(payment.expires_at is not None and payment.expires_at > check_time, "payment_expired")

    for item in items:
        sub = sub_map.get(item.suborder_id)
        hold = locked_res.get(item.stock_reservation_id)
        inv = locked_invs.get(hold.inventory_id) if hold else None
        if (
            sub is None
            or hold is None
            or inv is None
            or hold.status != StockReservation.Status.ACTIVE
            or hold.expires_at <= check_time
            or hold.quantity != item.quantity
            or hold.reference_type != CHECKOUT_REFERENCE_TYPE
            or hold.reference_id != str(order.checkout_session_id)
            or inv.offer_id != item.offer_id
            or inv.warehouse_id != sub.warehouse_id
            or not inv.is_active
            or not inv.track_inventory
        ):
            raise PaymentError("reservation_unavailable")


# Validate Marketplace Payment Eligibility
@_atomic
def validate_marketplace_payment_eligibility(*, order_id, actor, now: datetime | None = None) -> Order:
    """Validate that a customer-owned marketplace Order is eligible for payment initialization."""
    customer = _require_customer(actor)
    oid = _uuid(order_id)
    current_time = now or timezone.now()
    order = (
        Order.objects.select_for_update(of=("self",))
        .select_related("checkout_session")
        .filter(pk=oid, customer=customer, order_scope=OrderScope.MARKETPLACE)
        .first()
    )
    _require(order is not None, "payment_unavailable")
    pay = Payment.objects.select_for_update().filter(order=order).first()
    if pay is not None:
        _validate_snapshot(order, pay)
        _require(pay.captured_amount == 0 and pay.status == PaymentStatus.PENDING, "payment_ineligible")
        _require(not pay.reconciliation_required, "gateway_review_required")
        _require(not pay.refunds.exists(), "payment_ineligible")
        _require(
            pay.gateway_order_state != GatewayOrderState.UNKNOWN,
            "gateway_review_required",
        )
    _validate_marketplace_order_and_holds(order, now=current_time)
    return order


# Get Or Create Payment Locked
def _get_or_create_payment_locked(order: Order, *, gateway=None) -> Payment:
    """Create or return the single logical Payment for an already-locked marketplace Order.

    Unlike legacy ``_initialize_payment``, permits the initial PENDING ``OrderStatusHistory``
    created during marketplace order conversion.
    """
    existing = Payment.objects.select_for_update().filter(order=order).first()
    if existing is not None:
        _validate_snapshot(order, existing)
        return existing

    minor = _minor(order.grand_total)
    if order.payment_method == PaymentMethod.ONLINE:
        _require(gateway is not None, "online_disabled")
        _require(order.currency in gateway.currencies, "unsupported_currency")
        _require(minor > 0, "invalid_amount")
        gateway.validate(OrderIntent(minor, order.currency, "preview"))
        payment = Payment(
            order=order,
            method=PaymentMethod.ONLINE,
            gateway=gateway.name,
            gateway_mode=gateway.mode,
            status=PaymentStatus.PENDING,
            currency=order.currency,
            amount=order.grand_total,
            amount_minor=minor,
            gateway_order_state=GatewayOrderState.NOT_STARTED,
            expires_at=order.payment_expires_at,
        )
    elif order.payment_method == PaymentMethod.COD:
        # pay_method_config requires COD Payment.expires_at=NULL; deadline lives on Order.payment_expires_at.
        payment = Payment(
            order=order,
            method=PaymentMethod.COD,
            status=PaymentStatus.PENDING,
            currency=order.currency,
            amount=order.grand_total,
            amount_minor=minor,
            gateway_order_state=GatewayOrderState.NOT_REQUIRED,
            expires_at=None,
        )
    else:
        raise PaymentError("invalid_payment_method")

    try:
        with transaction.atomic():
            payment._save_financial_state()
    except IntegrityError:
        existing = Payment.objects.select_for_update().filter(order=order).first()
        _require(existing is not None, "payment_conflict")
        _validate_snapshot(order, existing)
        return existing
    return payment


# Initialize Marketplace Payment
@_atomic
def initialize_marketplace_payment(
    *,
    order_id,
    actor,
    require_gates: bool = True,
    now: datetime | None = None,
) -> tuple[Payment, bool]:
    """Initialize (or idempotently return) the single parent-order Payment record.

    Does NOT create a gateway order, capture payment, confirm the order, or consume stock.
    """
    if require_gates:
        _require_gates()
    customer = _require_customer(actor, lock=True)
    oid = _uuid(order_id)
    current_time = now or timezone.now()
    order = (
        Order.objects.select_for_update(of=("self",))
        .select_related("checkout_session")
        .filter(pk=oid, customer=customer, order_scope=OrderScope.MARKETPLACE)
        .first()
    )
    _require(order is not None, "payment_unavailable")

    existing = Payment.objects.select_for_update().filter(order=order).first()
    if existing is not None:
        _validate_snapshot(order, existing)
        _require(existing.captured_amount == 0 and existing.status == PaymentStatus.PENDING, "payment_ineligible")
        _require(not existing.reconciliation_required, "gateway_review_required")
        _require(existing.gateway_order_state != GatewayOrderState.UNKNOWN, "gateway_review_required")
        _validate_marketplace_order_and_holds(order, now=current_time)
        return existing, False

    gateway = get_gateway() if order.payment_method == PaymentMethod.ONLINE else None
    _validate_marketplace_order_and_holds(order, now=current_time)
    payment = _get_or_create_payment_locked(order, gateway=gateway)
    return payment, True


# Get Marketplace Payment
def get_marketplace_payment(*, order_id, actor, admin_mode: bool = False) -> dict:
    """Strictly read-only payment projection (zero secrets, zero mutation)."""
    oid = _uuid(order_id)
    if admin_mode:
        _require_admin_perm(actor, PERM_MKT_PAYMENT_VIEW)
        order = Order.objects.filter(pk=oid, order_scope=OrderScope.MARKETPLACE).first()
    else:
        customer = _require_customer(actor)
        order = Order.objects.filter(pk=oid, customer=customer, order_scope=OrderScope.MARKETPLACE).first()
    _require(order is not None, "payment_unavailable")
    payment = Payment.objects.filter(order=order).first()
    _require(payment is not None, "payment_unavailable")
    _validate_snapshot(order, payment)
    expose_gateway_order = admin_mode or not (
        payment.reconciliation_required
        or payment.gateway_order_state == GatewayOrderState.UNKNOWN
        or order.status in (OrderStatus.CANCELLED, OrderStatus.EXPIRED)
        or (
            payment.method == PaymentMethod.ONLINE
            and payment.expires_at is not None
            and payment.expires_at <= timezone.now()
        )
    )
    return {
        "id": payment.pk,
        "order_id": order.pk,
        "method": payment.method,
        "status": payment.status,
        "gateway": payment.gateway,
        "gateway_mode": payment.gateway_mode,
        "gateway_order_state": payment.gateway_order_state,
        "gateway_order_id": payment.gateway_order_id if expose_gateway_order else None,
        "amount": payment.amount,
        "amount_minor": payment.amount_minor,
        "currency": payment.currency,
        "expires_at": payment.expires_at,
        "reconciliation_required": payment.reconciliation_required,
        "is_payment_ready": False,
    }


# Begin Gateway Order
@_atomic
def _begin_gateway_order(order_id: UUID, actor, gateway, *, now: datetime):
    customer = _require_customer(actor, lock=True)
    order = (
        Order.objects.select_for_update(of=("self",))
        .select_related("checkout_session")
        .filter(pk=order_id, customer=customer, order_scope=OrderScope.MARKETPLACE)
        .first()
    )
    _require(order is not None, "payment_unavailable")
    _require(order.payment_method == PaymentMethod.ONLINE, "online_required")

    payment = Payment.objects.select_for_update().filter(order=order).first()
    if payment is None:
        _validate_marketplace_order_and_holds(order, now=now)
        payment = _get_or_create_payment_locked(order, gateway=gateway)
    else:
        _validate_snapshot(order, payment)
        _require(payment.gateway == gateway.name and payment.gateway_mode == gateway.mode, "gateway_mismatch")
        _require(payment.captured_amount == 0 and payment.status == PaymentStatus.PENDING, "payment_ineligible")
        _require(not payment.reconciliation_required, "gateway_review_required")
        _require(not payment.refunds.exists(), "payment_ineligible")
        _require(not payment.attempts.exclude(status="FAILED", reconciliation_required=False).exists(), "payment_ineligible")
        _validate_marketplace_order_and_holds(order, now=now)

    state = payment.gateway_order_state
    receipt = "mm_" + payment.pk.hex
    intent = OrderIntent(payment.amount_minor, payment.currency, receipt)
    gateway.validate(intent)
    _require(payment.gateway_receipt in (None, receipt), "receipt_mismatch")

    if state == GatewayOrderState.CREATED:
        _require(gateway.valid_order_id(payment.gateway_order_id) and payment.gateway_receipt == receipt, "gateway_mismatch")
        return payment, payment.gateway_order_id
    if state == GatewayOrderState.CREATING:
        if payment.updated_at <= now - STALE_CREATION_AGE:
            _unknown(payment, "GATEWAY_CREATION_STALE")
            return payment, None
        raise PaymentError("gateway_in_progress")
    _require(state == GatewayOrderState.NOT_STARTED and not payment.gateway_order_id, "gateway_review_required")

    payment.gateway_receipt = receipt
    payment.gateway_order_state = GatewayOrderState.CREATING
    payment._save_financial_state()
    return payment, _GatewayCreationIntent(order.pk, payment.pk, intent)


# Mark Creation Failure
@_atomic
def _mark_creation_failure(creation: _GatewayCreationIntent, *, refused: bool = False) -> None:
    Order.objects.select_for_update().get(pk=creation.order_id)
    payment = Payment.objects.select_for_update().get(pk=creation.payment_id, order_id=creation.order_id)
    if (
        payment.gateway_order_state != GatewayOrderState.CREATING
        or payment.gateway_order_id
        or payment.gateway_receipt != creation.intent.receipt
    ):
        return
    if refused:
        payment.gateway_order_state = GatewayOrderState.FAILED
        payment._save_financial_state()
    else:
        _unknown(payment, "GATEWAY_CREATION_UNCERTAIN")


# Finish Gateway Order
@_atomic
def _finish_gateway_order(creation: _GatewayCreationIntent, gateway, result, *, now: datetime | None = None) -> dict:
    order = (
        Order.objects.select_for_update(of=("self",))
        .select_related("checkout_session")
        .get(pk=creation.order_id)
    )
    payment = Payment.objects.select_for_update().get(pk=creation.payment_id, order=order)
    _require(
        payment.gateway_order_state == GatewayOrderState.CREATING
        and not payment.gateway_order_id
        and payment.gateway_receipt == creation.intent.receipt,
        "gateway_conflict",
    )
    _require(
        isinstance(result, GatewayOrder)
        and result.status == "CREATED"
        and gateway.valid_order_id(result.order_id)
        and type(result.amount_minor) is int
        and OrderIntent(result.amount_minor, result.currency, result.receipt) == creation.intent,
        "gateway_mismatch",
    )
    # Persist external gateway order identity FIRST so it is never lost if local eligibility drifted.
    payment.gateway_order_id = result.order_id
    payment.gateway_order_state = GatewayOrderState.CREATED
    eligibility_error = None
    try:
        _validate_snapshot(order, payment)
        _validate_marketplace_order_and_holds(order, now=now, payment=payment)
    except PaymentError as exc:
        eligibility_error = exc.code
        payment.reconciliation_required = True
        payment.reconciliation_reason = "ELIGIBILITY_CHANGED_DURING_CREATE"
    payment._save_financial_state()
    if eligibility_error is not None:
        return {"_blocked": True, "code": eligibility_error}
    return {
        "payment_id": payment.pk,
        "order_id": order.pk,
        "gateway": payment.gateway,
        "gateway_mode": payment.gateway_mode,
        "gateway_order_id": payment.gateway_order_id,
        "amount_minor": payment.amount_minor,
        "currency": payment.currency,
        "expires_at": payment.expires_at,
        "status": payment.status,
        "reused": False,
    }


# Three-Stage Marketplace Online Payment Initialization
def initiate_marketplace_online_payment(
    *,
    order_id,
    actor,
    require_gates: bool = True,
    now: datetime | None = None,
) -> dict:
    """Three-stage outside-transaction Razorpay TEST gateway order creation for marketplace Orders."""
    _outside_transaction()
    if require_gates:
        _require_gates()
    oid = _uuid(order_id)
    begin_time = timezone.now() if now is None else now
    gateway = get_gateway()

    # Stage A: short atomic transaction persists CREATING + deterministic receipt.
    payment, action = _begin_gateway_order(oid, actor, gateway, now=begin_time)
    if action is None:
        raise PaymentError("gateway_review_required")
    if isinstance(action, str):
        return {
            "payment_id": payment.pk,
            "order_id": payment.order_id,
            "gateway": payment.gateway,
            "gateway_mode": payment.gateway_mode,
            "gateway_order_id": action,
            "amount_minor": payment.amount_minor,
            "currency": payment.currency,
            "expires_at": payment.expires_at,
            "status": payment.status,
            "reused": True,
        }

    # Stage B: external HTTP strictly outside DB transactions.
    creation: _GatewayCreationIntent = action
    try:
        _outside_transaction()
        result = gateway.create_order(creation.intent)
    except GatewayError as exc:
        _mark_creation_failure(creation, refused=(exc.code == "gateway_authentication"))
        raise
    except Exception:
        _mark_creation_failure(creation, refused=False)
        raise GatewayError("gateway_unavailable") from None

    # Stage C: short atomic transaction persists gateway_order_id and rechecks eligibility
    # using a fresh post-gateway, post-lock timestamp (never the stale Stage A timestamp).
    try:
        outcome = _finish_gateway_order(creation, gateway, result, now=None)
    except PaymentError:
        _mark_creation_failure(creation, refused=False)
        raise
    if outcome.get("_blocked"):
        # Retain persisted gateway_order_id + reconciliation_required=True and fail closed.
        raise PaymentError(outcome["code"])
    return outcome


# Mark Stale Marketplace Gateway Creation
def mark_stale_marketplace_gateway_creation(*, now: datetime | None = None, limit: int = 100) -> dict:
    """Internal cleanup callable even when all marketplace feature flags are False."""
    _require(type(limit) is int and limit >= 1, "invalid_limit")
    current_time = now or timezone.now()
    cutoff = current_time - STALE_CREATION_AGE
    stale_ids = list(
        Payment.objects.filter(
            order__order_scope=OrderScope.MARKETPLACE,
            method=PaymentMethod.ONLINE,
            gateway_order_state=GatewayOrderState.CREATING,
            gateway_order_id__isnull=True,
            updated_at__lte=cutoff,
        )
        .order_by("updated_at", "pk")
        .values_list("pk", flat=True)[:limit]
    )
    marked = 0
    for pid in stale_ids:
        with transaction.atomic():
            pay = Payment.objects.select_for_update().filter(
                pk=pid,
                gateway_order_state=GatewayOrderState.CREATING,
                gateway_order_id__isnull=True,
            ).first()
            if pay is not None and pay.updated_at <= cutoff:
                _unknown(pay, "GATEWAY_CREATION_STALE")
                marked += 1
    return {"checked_count": len(stale_ids), "marked_unknown_count": marked, "executed_at": current_time}


# ---------------------------------------------------------------------------
# Verification, Webhooks, Atomic Capture Finalization & Reconciliation (MV-1F.12B)
# ---------------------------------------------------------------------------


# Lookup Marketplace Locked
def _lookup_marketplace_locked(order_id, gateway, source, actor=None) -> tuple[Order, Payment]:
    orders_qs = Order.objects.select_for_update().filter(order_scope=OrderScope.MARKETPLACE)
    if source == Source.CALLBACK:
        orders_qs = orders_qs.filter(customer=_require_customer(actor, lock=True))
    elif source == Source.RECONCILIATION:
        reviewer = _require_admin_perm(actor, PERM_MKT_PAYMENT_RECONCILE)
        orders_qs = orders_qs.exclude(customer=reviewer)
    else:
        _require(source == Source.WEBHOOK and actor is None, "forbidden")

    order = orders_qs.filter(pk=_uuid(order_id)).first()
    _require(order is not None, "payment_unavailable")
    payment = (
        Payment.objects.select_for_update()
        .filter(order=order, gateway=gateway.name, gateway_mode=gateway.mode, method=PaymentMethod.ONLINE)
        .first()
    )
    _require(payment is not None and payment.gateway_mode == "TEST", "payment_unavailable")
    _validate_snapshot(order, payment)
    return order, payment


# Record Unverified Marketplace Attempt
@_atomic
def _record_unverified_marketplace_attempt(snapshot: Payment, gateway, payment_id: str, source: str, actor=None, now: datetime | None = None) -> None:
    current_time = now or timezone.now()
    _, payment = _lookup_marketplace_locked(snapshot.order_id, gateway, source, actor=actor)
    _require(payment.pk == snapshot.pk and payment.gateway_order_id == snapshot.gateway_order_id, "gateway_mismatch")
    row = _identity(payment, payment_id)
    if row._state.adding:
        row.status = A.UNKNOWN
        if source == Source.CALLBACK:
            row.signature_verified_at = current_time
        row._save_financial_state()
        _audit(actor, row, "Marketplace provider lookup pending")


# Allocate Marketplace
def _allocate_marketplace(order: Order, payment: Payment, row: PaymentAttempt, now: datetime) -> PaymentAttempt:
    """Persist verified CAPTURED evidence first; consume stock & confirm inside an inner savepoint."""
    row.reconciliation_required = True
    row._save_financial_state()
    if payment.attempts.filter(is_settlement=True).exists() or payment.status == PaymentStatus.CAPTURED:
        return _review(payment, row, "EXTRA_CAPTURE")
    if (
        order.status != OrderStatus.PENDING
        or payment.status in (PaymentStatus.CANCELLED, PaymentStatus.EXPIRED)
        or not payment.expires_at
        or now >= payment.expires_at
    ):
        return _review(payment, row, "LATE_CAPTURE")
    if (
        order.payment_status != OrderPaymentStatus.PENDING
        or payment.status not in (PaymentStatus.PENDING, PaymentStatus.AUTHORIZED)
        or payment.expires_at != order.payment_expires_at
        or payment.reconciliation_required
        or payment.refunds.exists()
        or payment.captured_amount
        or payment.refunded_amount
    ):
        return _review(payment, row, "SETTLEMENT_CONFLICT")
    try:
        with transaction.atomic():
            row.is_settlement = True
            row.reconciliation_required = False
            row._save_financial_state()
            payment.status = PaymentStatus.CAPTURED
            payment.captured_amount = payment.amount
            payment.captured_at = now
            payment._save_financial_state()
            mkt_orders._confirm_marketplace_online_capture(order, payment, row)
    except (ValidationError, mkt_orders.MarketplaceOrderError, InventoryError):
        # Inner savepoint rolled back stock/order/payment capture; outer tx retains CAPTURED attempt!
        row.refresh_from_db()
        payment.refresh_from_db()
        return _review(payment, row, "FULFILLMENT_REVIEW")
    return row


# Apply Marketplace Verification
@_atomic
def _apply_marketplace_verification(
    snapshot: Payment,
    gateway,
    observed,
    remote,
    source: str,
    *,
    actor=None,
    now: datetime | None = None,
) -> PaymentAttempt:
    order, payment = _lookup_marketplace_locked(snapshot.order_id, gateway, source, actor=actor)
    _require(
        payment.pk == snapshot.pk
        and payment.gateway_order_state == GatewayOrderState.CREATED
        and payment.gateway_order_id == observed.order_id == snapshot.gateway_order_id
        and payment.gateway_receipt == snapshot.gateway_receipt,
        "gateway_mismatch",
    )
    current_time = now or timezone.now()
    row = _attempt(payment, observed, source, current_time)
    _audit(actor, row, "Marketplace verification via " + source)
    if source == Source.RECONCILIATION:
        payment.last_reconciled_at = current_time
        payment._save_financial_state()

    captured = observed.status == A.CAPTURED and observed.captured is True
    if captured and row.status != A.CAPTURED:
        row.status = A.CAPTURED
        row.captured_at = current_time

    if (
        not _matches(payment, remote)
        or type(observed.amount_minor) is not int
        or observed.amount_minor != payment.amount_minor
        or observed.currency != payment.currency
        or (row.observed_amount_minor, row.observed_currency) != (observed.amount_minor, observed.currency)
    ):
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
        if (
            remote.status != "PAID"
            or type(remote.amount_paid) is not int
            or remote.amount_paid != payment.amount_minor
            or type(remote.amount_due) is not int
            or remote.amount_due != 0
        ):
            return _review(payment, row, "PROVIDER_ORDER_CONFLICT")
        if row.is_settlement or (not row._state.adding and row.reconciliation_required):
            row._save_financial_state()
            return row
        return _allocate_marketplace(order, payment, row, current_time)

    if observed.captured is not False or observed.status not in (A.CREATED, A.AUTHORIZED, A.FAILED):
        return _review(payment, row, "STATUS_CONFLICT")
    if row.status == A.CAPTURED:
        row._save_financial_state()
        return row  # Delayed failure/authorized event must never downgrade a capture.
    if observed.status == A.AUTHORIZED:
        row.status = A.AUTHORIZED
        row.authorized_at = row.authorized_at or current_time
        if (
            payment.status == PaymentStatus.PENDING
            and order.status == OrderStatus.PENDING
            and payment.expires_at
            and payment.expires_at > current_time
            and not payment.reconciliation_required
        ):
            payment.status = PaymentStatus.AUTHORIZED
            payment._save_financial_state()
    elif observed.status == A.FAILED and row.status != A.AUTHORIZED:
        row.status = A.FAILED
        row.failed_at = row.failed_at or current_time
    row._save_financial_state()
    return row


# Marketplace Payment Signature & Provider Verification
def verify_marketplace_payment(
    *,
    order_id,
    actor,
    reported_order_id: str,
    payment_id: str,
    signature: str,
    require_gates: bool = True,
    now: datetime | None = None,
) -> PaymentAttempt:
    """Customer callback verification. Never trusts frontend success claims alone."""
    _outside_transaction()
    if require_gates:
        _require_gates()
    gateway = get_verification_gateway()
    customer = _require_customer(actor)
    oid = _uuid(order_id)
    order = Order.objects.filter(pk=oid, customer=customer, order_scope=OrderScope.MARKETPLACE).first()
    _require(order is not None, "payment_unavailable")
    snapshot = (
        Payment.objects.filter(
            order=order, gateway=gateway.name, gateway_mode=gateway.mode, method=PaymentMethod.ONLINE,
        ).first()
    )
    _require(snapshot is not None and snapshot.gateway_mode == "TEST", "payment_unavailable")
    _require(
        gateway.verify_signature(
            stored_order_id=snapshot.gateway_order_id,
            reported_order_id=reported_order_id,
            payment_id=payment_id,
            signature=signature,
        ),
        "invalid_signature",
    )
    try:
        observed, remote = _fetch(gateway, snapshot, payment_id)
    except GatewayError:
        _record_unverified_marketplace_attempt(snapshot, gateway, payment_id, Source.CALLBACK, actor=customer, now=now)
        raise
    return _apply_marketplace_verification(snapshot, gateway, observed, remote, Source.CALLBACK, actor=customer, now=now)


# Process Marketplace Payment Event
def process_marketplace_payment_event(
    *,
    payment: Payment,
    gateway,
    observed,
    remote,
    now: datetime | None = None,
) -> PaymentAttempt:
    """Webhook-processor entry point (independent of customer-facing feature gates)."""
    return _apply_marketplace_verification(payment, gateway, observed, remote, Source.WEBHOOK, actor=None, now=now)


# Reconcile Marketplace Payment
def reconcile_marketplace_payment(
    *,
    order_id,
    actor,
    payment_id: str | None = None,
    gateway_order_id: str | None = None,
    now: datetime | None = None,
):
    """Admin-only reconciliation (no superuser bypass, independent of public feature gates).

    - Supply ``gateway_order_id`` to recover an ``UNKNOWN`` gateway creation without a new POST.
    - Supply ``payment_id`` to fetch & verify authoritative provider capture evidence.
    """
    _outside_transaction()
    reviewer = _require_admin_perm(actor, PERM_MKT_PAYMENT_RECONCILE)
    gateway = get_verification_gateway()
    oid = _uuid(order_id)
    order = Order.objects.filter(pk=oid, order_scope=OrderScope.MARKETPLACE).exclude(customer=reviewer).first()
    _require(order is not None, "payment_unavailable")
    snapshot = (
        Payment.objects.filter(
            order=order, gateway=gateway.name, gateway_mode=gateway.mode, method=PaymentMethod.ONLINE,
        ).first()
    )
    _require(snapshot is not None, "payment_unavailable")

    if gateway_order_id is not None:
        _require(payment_id is None, "invalid_identifier")
        _require(snapshot.gateway_order_state == GatewayOrderState.UNKNOWN and snapshot.gateway_receipt, "recovery_unavailable")
        remote = gateway.fetch_order(gateway_order_id)
        with transaction.atomic():
            _, pay_locked = _lookup_marketplace_locked(oid, gateway, Source.RECONCILIATION, actor=reviewer)
            _require(
                pay_locked.pk == snapshot.pk
                and pay_locked.gateway_order_state == GatewayOrderState.UNKNOWN
                and not pay_locked.gateway_order_id
                and pay_locked.gateway_receipt == "mm_" + pay_locked.pk.hex
                and remote.order_id == gateway_order_id
                and remote.receipt == pay_locked.gateway_receipt
                and remote.amount_minor == pay_locked.amount_minor
                and remote.currency == pay_locked.currency,
                "recovery_mismatch",
            )
            pay_locked.gateway_order_id = remote.order_id
            pay_locked.gateway_order_state = GatewayOrderState.CREATED
            if pay_locked.reconciliation_reason in ("GATEWAY_CREATION_UNCERTAIN", "GATEWAY_CREATION_STALE"):
                pay_locked.reconciliation_required = False
                pay_locked.reconciliation_reason = ""
            pay_locked.last_reconciled_at = now or timezone.now()
            pay_locked._save_financial_state()
            _audit(reviewer, pay_locked, "Recovered marketplace provider order")
            return pay_locked

    _require(bool(payment_id), "invalid_identifier")
    observed, remote = _fetch(gateway, snapshot, payment_id)
    return _apply_marketplace_verification(snapshot, gateway, observed, remote, Source.RECONCILIATION, actor=reviewer, now=now)


# Authorize Marketplace COD
def authorize_marketplace_cod(*, order_id, actor, authorization_evidence=None, now: datetime | None = None):
    """Fail-closed COD authorization boundary pending approved OTP/limit/risk policy.

    Never consumes inventory, confirms orders, or marks COD orders PAID.
    Validates ``Order.payment_expires_at`` (COD ``Payment.expires_at`` is NULL per DB check).
    """
    customer = _require_customer(actor)
    oid = _uuid(order_id)
    current_time = now or timezone.now()
    order = Order.objects.filter(
        pk=oid, customer=customer, order_scope=OrderScope.MARKETPLACE, payment_method=PaymentMethod.COD,
    ).first()
    _require(order is not None, "payment_unavailable")
    _require(order.payment_expires_at is not None and order.payment_expires_at > current_time, "payment_expired")
    raise PaymentError("cod_policy_not_approved")
