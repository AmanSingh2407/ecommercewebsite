"""Marketplace Checkout-to-Order conversion and VendorSubOrder lifecycle services (MV-1F.11B).

Canonical lock order (aligned with cart, checkout, vendors, warehouses, inventory, orders):
    User -> Cart -> MarketplaceCheckoutSession -> Order -> Vendor advisory lock (sorted by vendor_id)
    -> Warehouse rows (sorted by pk) -> Inventory rows (sorted by pk)
    -> StockReservation rows (sorted by pk) -> VendorSubOrder rows (sorted by pk)

Conservative temporary policies (pending final business approval):
- Conversion revalidates vendor selling eligibility, offer operational eligibility,
  product/variant/category/brand visibility, and warehouse ACTIVE+pickup status
  while honoring immutable reserved commercial snapshots (zero silent repricing,
  zero extra unreserved stock required for quantities already held by the session).
- Cart is transitioned to ``Cart.Status.CONVERTED`` (retaining historical CartItem rows).
- No Payment record is initialized here (deferred to Marketplace Payments phase).
- Suborder confirmation/fulfillment transitions (CONFIRMED..DELIVERED) fail closed
  until authorized marketplace payment/COD capture and consumption workflows exist.
- Suspended vendors' existing obligations are never auto-cancelled; fulfillment
  access policy for suspended vendors remains pending approval.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import User
from authorization.services import has_permission
from cart import services as cart_svc
from cart.models import Cart, CartItem
from catalog.customer_catalog import evaluate_customer_offer_eligibility
from catalog.offer_pricing import resolve_offer_price
from catalog.offer_services import _lock_vendor
from catalog.pricing import ZERO, quantize_money
from checkout import marketplace_services as mco
from checkout.models import (
    MarketplaceCheckoutFulfillmentGroup,
    MarketplaceCheckoutItem,
    MarketplaceCheckoutSession,
    MarketplaceCheckoutStatus,
)
from inventory import services as inv_svc
from inventory.models import Inventory, StockReservation
from payments.models import Payment, PaymentStatus as LedgerPaymentStatus
from vendors.models import MembershipRole, Vendor, VendorMembership, VendorStatus
from vendors.services import get_current_vendor_membership
from warehouses.models import Warehouse, WarehouseState

from .models import (
    MARKETPLACE_SHIPPING_METHOD_CODE,
    MARKETPLACE_SHIPPING_METHOD_NAME,
    Order,
    OrderAddress,
    OrderItem,
    OrderScope,
    OrderStatus,
    OrderStatusHistory,
    PaymentMethod,
    PaymentStatus,
    VendorSubOrder,
    VendorSubOrderStatusHistory,
)

PERM_MARKETPLACE_VIEW = "orders.marketplace.view"
PERM_MARKETPLACE_CANCEL = "orders.marketplace.cancel"
PERM_SUBORDER_VIEW = "orders.suborder.view"
PERM_SUBORDER_MANAGE = "orders.suborder.manage"
PERM_SUBORDER_CANCEL = "orders.suborder.cancel"

_PROGRESS_ORDER = {
    OrderStatus.PENDING: 0,
    OrderStatus.CONFIRMED: 1,
    OrderStatus.PROCESSING: 2,
    OrderStatus.PACKED: 3,
    OrderStatus.SHIPPED: 4,
    OrderStatus.DELIVERED: 5,
}
_NEXT_STATUS = {
    OrderStatus.PENDING: OrderStatus.CONFIRMED,
    OrderStatus.CONFIRMED: OrderStatus.PROCESSING,
    OrderStatus.PROCESSING: OrderStatus.PACKED,
    OrderStatus.PACKED: OrderStatus.SHIPPED,
    OrderStatus.SHIPPED: OrderStatus.DELIVERED,
}
_TERMINAL_STATUSES = frozenset({
    OrderStatus.DELIVERED,
    OrderStatus.CANCELLED,
    OrderStatus.EXPIRED,
})
_UNPAID_PAYMENT_STATUSES = frozenset({
    PaymentStatus.UNPAID,
    PaymentStatus.PENDING,
    PaymentStatus.FAILED,
})


# Marketplace Order Error
class MarketplaceOrderError(Exception):
    """Safe domain error for marketplace order operations."""

    def __init__(self, message: str, *, code: str = "marketplace_order_error"):
        super().__init__(message)
        self.code = code


# UUID
def _uuid(value, name: str) -> UUID:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value).strip())
    except (ValueError, AttributeError, TypeError) as exc:
        raise MarketplaceOrderError(f"Invalid {name}.", code="invalid_identifier") from exc


# Require Customer
def _require_customer(user, *, lock: bool = False) -> User:
    # Re-fetch the customer row (optionally FOR UPDATE) so concurrent blocks/deactivations cannot place orders.
    if not isinstance(user, User) or not user.is_authenticated or not user.pk:
        raise MarketplaceOrderError("Authentication required.", code="authentication_required")
    qs = User.objects.select_for_update() if lock else User.objects
    db_user = qs.filter(pk=user.pk).first()
    if db_user is None:
        raise MarketplaceOrderError("Authentication required.", code="authentication_required")
    try:
        cart_svc.validate_active_customer(db_user)
    except cart_svc.CartError as exc:
        raise MarketplaceOrderError("Active customer account required.", code="inactive_customer") from exc
    return db_user


# Require Admin Perm
def _require_admin_perm(actor, perm_code: str) -> User:
    """Require unaffiliated active admin with explicit granular permission (no superuser bypass)."""
    db_actor = _require_customer(actor)
    if db_actor.is_superuser:
        raise MarketplaceOrderError("Superuser bypass is not allowed for marketplace orders.", code="access_denied")
    if VendorMembership.objects.filter(user_id=db_actor.pk, revoked_at__isnull=True).exists():
        raise MarketplaceOrderError("Vendor-affiliated accounts cannot use admin order operations.", code="access_denied")
    if not has_permission(db_actor, perm_code):
        raise MarketplaceOrderError("Missing required marketplace order permission.", code="access_denied")
    return db_actor


# Require Vendor Owner
def _require_vendor_owner(actor, *, vendor_id: UUID | None = None) -> tuple[User, VendorMembership]:
    db_actor = _require_customer(actor)
    membership = get_current_vendor_membership(user=db_actor)
    if membership is None or membership.role != MembershipRole.OWNER:
        raise MarketplaceOrderError("Active vendor owner membership required.", code="owner_required")
    if vendor_id is not None and membership.vendor_id != vendor_id:
        raise MarketplaceOrderError("Vendor suborder not found.", code="order_not_found")
    return db_actor, membership


def _conversion_fingerprint(customer_id, session_id: UUID, customer_note: str) -> str:
    payload = [customer_id, str(session_id), customer_note]
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# Reconcile Snapshots
def _reconcile_snapshots(
    session: MarketplaceCheckoutSession,
    groups: list[MarketplaceCheckoutFulfillmentGroup],
    items: list[MarketplaceCheckoutItem],
) -> None:
    if not groups or not items:
        raise MarketplaceOrderError("Checkout session has no fulfillment groups or items.", code="invalid_checkout_state")
    if session.coupon_discount_total != ZERO:
        raise MarketplaceOrderError("Coupons are not supported.", code="coupons_unsupported")

    items_by_group: dict[UUID, list[MarketplaceCheckoutItem]] = {}
    for ci in items:
        items_by_group.setdefault(ci.group_id, []).append(ci)

    sum_mrp = sum_sub = sum_tax = sum_disc = ZERO
    sum_ship = sum_ship_disc = sum_ship_tax = sum_cod = sum_cod_tax = sum_grand = ZERO
    seen_item_count = 0

    for g in groups:
        g_items = items_by_group.get(g.pk, [])
        if not g_items:
            raise MarketplaceOrderError("Fulfillment group has no items.", code="financial_mismatch")
        seen_item_count += len(g_items)

        g_mrp_calc = sum((quantize_money(i.unit_mrp * Decimal(i.quantity)) for i in g_items), ZERO)
        g_sub_calc = sum((i.line_subtotal for i in g_items), ZERO)
        g_tax_calc = sum((i.line_tax for i in g_items), ZERO)
        g_disc_calc = max(ZERO, quantize_money(g_mrp_calc - g_sub_calc - g_tax_calc))
        g_line_total_calc = sum((i.line_total for i in g_items), ZERO)

        if (
            g_sub_calc + g_tax_calc != g_line_total_calc
            or g_mrp_calc != g.mrp_total
            or g_sub_calc != g.subtotal
            or g_tax_calc != g.tax_total
            or g_disc_calc != g.discount_total
            or quantize_money(g_sub_calc + g_tax_calc + g.shipping_charge + g.shipping_tax + g.cod_fee + g.cod_tax) != g.grand_total
        ):
            raise MarketplaceOrderError("Item totals do not reconcile with fulfillment group.", code="financial_mismatch")

        sum_mrp += g.mrp_total
        sum_sub += g.subtotal
        sum_tax += g.tax_total
        sum_disc += g.discount_total
        sum_ship += g.shipping_charge
        sum_ship_disc += g.shipping_discount
        sum_ship_tax += g.shipping_tax
        sum_cod += g.cod_fee
        sum_cod_tax += g.cod_tax
        sum_grand += g.grand_total

    if seen_item_count != len(items):
        raise MarketplaceOrderError("Orphan checkout item detected.", code="financial_mismatch")

    if (
        sum_mrp != session.mrp_total
        or sum_sub != session.subtotal
        or sum_tax != session.tax_total
        or sum_disc != session.discount_total
        or sum_ship != session.shipping_charge
        or sum_ship_disc != session.shipping_discount
        or sum_ship_tax != session.shipping_tax
        or sum_cod != session.cod_fee
        or sum_cod_tax != session.cod_tax
        or sum_grand != session.grand_total
    ):
        raise MarketplaceOrderError("Fulfillment group totals do not reconcile with checkout session.", code="financial_mismatch")


# Address Kwargs
def _address_kwargs(snap: dict) -> dict:
    required = ("full_name", "phone", "address_line_1", "city", "state", "postal_code", "country")
    if not isinstance(snap, dict) or any(not snap.get(k) for k in required):
        raise MarketplaceOrderError("Checkout address snapshot is incomplete.", code="invalid_address_snapshot")
    return {
        "full_name": snap["full_name"],
        "phone": snap["phone"],
        "address_line_1": snap["address_line_1"],
        "address_line_2": snap.get("address_line_2") or "",
        "landmark": snap.get("landmark") or "",
        "city": snap["city"],
        "state": snap["state"],
        "postal_code": snap["postal_code"],
        "country": snap["country"],
    }


# Compute Parent Status
def _compute_parent_status(sub_statuses: list[str]) -> dict:
    counts = dict(Counter(sub_statuses))
    total = len(sub_statuses)
    if total == 0:
        return {
            "derived_status": OrderStatus.PENDING,
            "status_counts": counts,
            "has_active_suborders": False,
            "has_mixed_outcomes": False,
            "is_partially_cancelled": False,
            "is_fully_delivered": False,
        }

    delivered_n = counts.get(OrderStatus.DELIVERED, 0)
    cancelled_n = counts.get(OrderStatus.CANCELLED, 0)
    expired_n = counts.get(OrderStatus.EXPIRED, 0)
    active_statuses = [s for s in sub_statuses if s not in _TERMINAL_STATUSES]

    if cancelled_n == total:
        derived = OrderStatus.CANCELLED
    elif expired_n == total:
        derived = OrderStatus.EXPIRED
    elif delivered_n == total:
        derived = OrderStatus.DELIVERED
    elif not active_statuses:
        if delivered_n > 0:
            derived = OrderStatus.DELIVERED
        else:
            derived = OrderStatus.CANCELLED
    else:
        derived = min(active_statuses, key=lambda s: _PROGRESS_ORDER[s])

    has_mixed = len({s for s in sub_statuses if s in _TERMINAL_STATUSES}) > 1 or (
        bool(active_statuses) and (cancelled_n > 0 or expired_n > 0 or delivered_n > 0)
    )
    return {
        "derived_status": derived,
        "status_counts": counts,
        "has_active_suborders": bool(active_statuses),
        "has_mixed_outcomes": has_mixed,
        "is_partially_cancelled": cancelled_n > 0 and cancelled_n < total,
        "is_fully_delivered": delivered_n == total,
    }


# ---------------------------------------------------------------------------
# Atomic Checkout-to-Order Conversion
# ---------------------------------------------------------------------------


# Convert Checkout To Order
@transaction.atomic
def convert_checkout_to_order(
    *,
    user,
    checkout_session_id,
    idempotency_key: str,
    customer_note: str = "",
    as_of: datetime | None = None,
) -> tuple[Order, bool]:
    """Atomically convert a RESERVED checkout session into a parent Order and VendorSubOrders.

    Returns ``(order, created)``. Does not initialize Payment records, does not
    consume StockReservations, and never modifies reservation deadlines or references.
    """
    customer = _require_customer(user, lock=True)
    sid = _uuid(checkout_session_id, "checkout_session_id")
    if not isinstance(idempotency_key, str) or not (1 <= len(idempotency_key.strip()) <= 128):
        raise MarketplaceOrderError("Valid idempotency_key is required.", code="invalid_idempotency_key")
    if not isinstance(customer_note, str) or len(customer_note) > 2000:
        raise MarketplaceOrderError("Invalid customer_note.", code="invalid_input")
    idem = idempotency_key.strip()
    now = as_of or timezone.now()
    req_fp = _conversion_fingerprint(customer.pk, sid, customer_note)

    # Read immutable cart_id first so lock order stays Cart -> MarketplaceCheckoutSession -> Order.
    session_ref = (
        MarketplaceCheckoutSession.objects.filter(pk=sid, customer=customer)
        .values_list("cart_id", flat=True)
        .first()
    )
    if session_ref is None:
        raise MarketplaceOrderError("Checkout session not found.", code="session_not_found")

    # Lock cart -> session -> order in canonical order before checking expiry or
    # creating parent Order / VendorSubOrder snapshots and handing off reservations.
    cart = Cart.objects.select_for_update().get(pk=session_ref, user=customer)
    session = MarketplaceCheckoutSession.objects.select_for_update().get(pk=sid, customer=customer)

    # Idempotency checks precede cart-ACTIVE and expiry checks so valid retries always succeed.
    existing_for_session = Order.objects.select_for_update().filter(checkout_session=session).first()
    if existing_for_session is not None:
        if (
            existing_for_session.customer_id != customer.pk
            or existing_for_session.idempotency_key != idem
            or existing_for_session.request_fingerprint != req_fp
        ):
            raise MarketplaceOrderError(
                "Checkout session was already converted with different parameters.",
                code="idempotency_conflict",
            )
        return existing_for_session, False

    existing_for_key = Order.objects.select_for_update().filter(customer=customer, idempotency_key=idem).first()
    if existing_for_key is not None:
        raise MarketplaceOrderError(
            "Idempotency key already used for a different order.",
            code="idempotency_conflict",
        )

    if session.status == MarketplaceCheckoutStatus.CONVERTED:
        raise MarketplaceOrderError("Checkout session is already converted.", code="session_already_converted")
    if session.status != MarketplaceCheckoutStatus.RESERVED:
        raise MarketplaceOrderError(
            f"Checkout session in status '{session.status}' cannot be converted.",
            code="session_not_reserved",
        )
    if session.expires_at is None or session.expires_at <= now:
        raise MarketplaceOrderError("Checkout reservation has expired.", code="session_expired")

    if cart.status != Cart.Status.ACTIVE:
        raise MarketplaceOrderError("Source cart is no longer active.", code="cart_not_active")
    if CartItem.objects.filter(cart=cart, offer__isnull=True).exists():
        raise MarketplaceOrderError("Cart contains legacy items.", code="mixed_cart_scope")

    cart_items = list(
        CartItem.objects.filter(cart=cart, offer__isnull=False)
        .select_related("offer", "product", "variant")
        .order_by("created_at", "id")
    )
    if not cart_items:
        raise MarketplaceOrderError("Source cart is empty.", code="empty_cart")

    groups = list(
        MarketplaceCheckoutFulfillmentGroup.objects.filter(session=session)
        .order_by("vendor_id", "warehouse_id", "id")
    )
    checkout_items = list(
        MarketplaceCheckoutItem.objects.filter(session=session)
        .select_related("offer", "product", "variant", "group")
        .order_by("group_id", "id")
    )
    _reconcile_snapshots(session, groups, checkout_items)

    # Verify exact cart fingerprint without requiring extra unreserved stock.
    line_plans = []
    for ci in cart_items:
        elig = evaluate_customer_offer_eligibility(
            offer_id=ci.offer_id, currency=session.currency, quantity=ci.quantity, as_of=now,
        )
        if not elig.is_eligible:
            raise MarketplaceOrderError("One or more offers are no longer eligible.", code="offer_ineligible")
        resolved = resolve_offer_price(
            offer_id=ci.offer_id, currency=session.currency, quantity=ci.quantity, as_of=now,
        )
        line_plans.append({
            "cart_item_id": str(ci.pk),
            "offer": ci.offer,
            "quantity": ci.quantity,
            "resolved": resolved,
        })
    live_cart_fp = mco._compute_cart_fingerprint(cart.pk, line_plans, session.currency)
    if live_cart_fp != session.cart_fingerprint:
        raise MarketplaceOrderError(
            "Cart contents or pricing changed since checkout reservation.",
            code="cart_changed",
        )

    # Canonical lock order: vendor advisory locks -> warehouses -> inventories -> reservations.
    for vid in sorted({g.vendor_id for g in groups}, key=str):
        _lock_vendor(vid)
    wh_ids = sorted({g.warehouse_id for g in groups}, key=str)
    locked_whs = {
        w.pk: w for w in Warehouse.objects.select_for_update().filter(pk__in=wh_ids).order_by("pk")
    }
    for wid in wh_ids:
        wh = locked_whs.get(wid)
        if wh is None or wh.state != WarehouseState.ACTIVE or not wh.pickup:
            raise MarketplaceOrderError("Fulfillment warehouse is no longer eligible.", code="warehouse_unavailable")

    res_ids = sorted({i.stock_reservation_id for i in checkout_items if i.stock_reservation_id}, key=str)
    if len(res_ids) != len(checkout_items):
        raise MarketplaceOrderError("All marketplace checkout items require active reservations.", code="missing_reservation")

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
    if OrderItem.objects.filter(stock_reservation_id__in=res_ids).exists():
        raise MarketplaceOrderError("Reservation already attached to an order item.", code="reservation_already_used")

    for ci in checkout_items:
        hold = locked_res.get(ci.stock_reservation_id)
        inv = locked_invs.get(hold.inventory_id) if hold else None
        if (
            hold is None
            or inv is None
            or hold.status != StockReservation.Status.ACTIVE
            or hold.expires_at <= now
            or hold.reference_type != mco.CHECKOUT_REFERENCE_TYPE
            or hold.reference_id != str(session.pk)
            or hold.quantity != ci.quantity
            or inv.offer_id != ci.offer_id
            or inv.warehouse_id != ci.group.warehouse_id
            or not inv.is_active
            or not inv.track_inventory
        ):
            raise MarketplaceOrderError("Checkout stock reservation is invalid or expired.", code="invalid_reservation")

    ship_addr_kw = _address_kwargs(session.shipping_address_snapshot)
    bill_addr_kw = _address_kwargs(session.billing_address_snapshot)

    try:
        order = Order.objects.create(
            order_scope=OrderScope.MARKETPLACE,
            checkout_session=session,
            customer=customer,
            customer_email=customer.email,
            idempotency_key=idem,
            request_fingerprint=req_fp,
            customer_note=customer_note,
            status=OrderStatus.PENDING,
            payment_method=session.payment_method,
            payment_status=(
                PaymentStatus.UNPAID
                if session.payment_method == PaymentMethod.COD
                else PaymentStatus.PENDING
            ),
            placed_at=now,
            payment_expires_at=session.expires_at,
            currency=session.currency,
            mrp_total=session.mrp_total,
            subtotal=session.subtotal,
            discount_total=session.discount_total,
            tax_total=session.tax_total,
            shipping_charge=session.shipping_charge,
            shipping_discount=session.shipping_discount,
            shipping_tax=session.shipping_tax,
            cod_fee=session.cod_fee,
            cod_tax=session.cod_tax,
            grand_total=session.grand_total,
            shipping_method_code=MARKETPLACE_SHIPPING_METHOD_CODE,
            shipping_method_name=MARKETPLACE_SHIPPING_METHOD_NAME,
            carrier_name="",
            estimated_min_days=min(g.estimated_min_days for g in groups),
            estimated_max_days=max(g.estimated_max_days for g in groups),
            shipping_snapshot={"scope": "MARKETPLACE", "group_count": len(groups)},
        )

        OrderAddress.objects.create(
            order=order, address_type=OrderAddress.AddressType.SHIPPING, **ship_addr_kw,
        )
        if bill_addr_kw != ship_addr_kw:
            OrderAddress.objects.create(
                order=order, address_type=OrderAddress.AddressType.BILLING, **bill_addr_kw,
            )

        sub_by_group: dict[UUID, VendorSubOrder] = {}
        for g in groups:
            sub = VendorSubOrder.objects.create(
                order=order,
                vendor_id=g.vendor_id,
                warehouse_id=g.warehouse_id,
                fulfillment_group=g,
                status=OrderStatus.PENDING,
                currency=session.currency,
                mrp_total=g.mrp_total,
                subtotal=g.subtotal,
                tax_total=g.tax_total,
                discount_total=g.discount_total,
                coupon_discount_total=ZERO,
                shipping_charge=g.shipping_charge,
                shipping_discount=g.shipping_discount,
                shipping_tax=g.shipping_tax,
                cod_fee=g.cod_fee,
                cod_tax=g.cod_tax,
                grand_total=g.grand_total,
                shipping_method_id=g.shipping_method_id,
                shipping_method_code=g.shipping_method_code,
                shipping_method_name=g.shipping_method_name,
                carrier_name=g.carrier_name,
                estimated_min_days=g.estimated_min_days,
                estimated_max_days=g.estimated_max_days,
            )
            VendorSubOrderStatusHistory.objects.create(
                suborder=sub, new_status=OrderStatus.PENDING, changed_by=customer,
                reason="Converted from marketplace checkout",
            )
            sub_by_group[g.pk] = sub

        for ci in checkout_items:
            OrderItem.objects.create(
                order=order,
                suborder=sub_by_group[ci.group_id],
                offer_id=ci.offer_id,
                seller_sku=ci.seller_sku,
                product_id=ci.product_id,
                variant_id=ci.variant_id,
                stock_reservation_id=ci.stock_reservation_id,
                quantity=ci.quantity,
                product_name=ci.product_name,
                product_sku=ci.product_sku,
                variant_sku=ci.variant_sku,
                variant_attributes=ci.variant_attributes,
                unit_mrp=ci.unit_mrp,
                unit_selling_price=ci.unit_selling_price,
                unit_base_price=ci.unit_base_price,
                unit_tax_amount=ci.unit_tax_amount,
                tax_percentage=ci.tax_percentage,
                tax_rate_code=ci.tax_rate_code,
                hsn_sac_code=ci.hsn_sac_code,
                is_tax_inclusive=ci.is_tax_inclusive,
                line_subtotal=ci.line_subtotal,
                line_tax=ci.line_tax,
                line_discount=ci.line_discount,
                line_total=ci.line_total,
            )

        OrderStatusHistory.objects.create(
            order=order, new_status=OrderStatus.PENDING, changed_by=customer,
            reason="Converted from marketplace checkout",
        )

        session.status = MarketplaceCheckoutStatus.CONVERTED
        session.save(update_fields=["status", "updated_at"])

        cart.status = Cart.Status.CONVERTED
        cart.save(update_fields=["status", "updated_at"])
    except IntegrityError as exc:
        raise MarketplaceOrderError("Order conversion conflict.", code="conversion_conflict") from exc

    return order, True


# Confirm Marketplace Online Capture
def _confirm_marketplace_online_capture(order: Order, payment: Payment, winner) -> dict:
    """Internal atomic finalizer invoked strictly by verified marketplace payment settlement.

    Caller MUST already hold locks on ``Order -> Payment -> PaymentAttempt``.
    Acquires locks in strict order: ``VendorSubOrder (sorted) -> Inventory (sorted) -> StockReservation (sorted)``.
    Checks expiry after acquiring these locks so a lock wait cannot extend a reservation.
    Consumes each hold once with ``reference_type='order'`` on ``StockMovement`` while
    preserving ``StockReservation.reference_type='marketplace_checkout'``.
    Clears ``Order.payment_expires_at`` after confirmation (original deadline remains
    preserved on ``Payment.expires_at`` and ``MarketplaceCheckoutSession.expires_at``).
    """
    from django.db import connection as db_conn

    if not db_conn.in_atomic_block:
        raise MarketplaceOrderError("Transaction required for capture confirmation.", code="transaction_required")
    if (
        order.order_scope != OrderScope.MARKETPLACE
        or order.status != OrderStatus.PENDING
        or order.payment_method != PaymentMethod.ONLINE
        or order.payment_status != PaymentStatus.PENDING
        or payment.order_id != order.pk
        or payment.status != LedgerPaymentStatus.CAPTURED
        or not winner.is_settlement
        or winner.payment_id != payment.pk
        or payment.captured_amount != order.grand_total
        or payment.currency != order.currency
        or not payment.expires_at
        or order.payment_expires_at != payment.expires_at
    ):
        raise MarketplaceOrderError("Verified marketplace capture required.", code="invalid_capture_state")

    suborders = list(VendorSubOrder.objects.select_for_update().filter(order=order).order_by("pk"))
    if not suborders or any(s.status != OrderStatus.PENDING for s in suborders):
        raise MarketplaceOrderError("All suborders must be PENDING to confirm capture.", code="suborder_not_pending")
    sub_map = {s.pk: s for s in suborders}

    items = list(OrderItem.objects.filter(order=order).order_by("pk"))
    if not items:
        raise MarketplaceOrderError("Order has no items.", code="invalid_order_snapshot")
    res_ids = sorted({i.stock_reservation_id for i in items if i.stock_reservation_id}, key=str)
    if len(res_ids) != len(items):
        raise MarketplaceOrderError("Missing required stock reservation.", code="missing_reservation")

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

    confirmed_at = timezone.now()
    if payment.expires_at <= confirmed_at:
        raise MarketplaceOrderError("Marketplace payment deadline has expired.", code="payment_expired")

    for item in items:
        sub = sub_map.get(item.suborder_id)
        hold = locked_res.get(item.stock_reservation_id)
        inv = locked_invs.get(hold.inventory_id) if hold else None
        if (
            sub is None
            or hold is None
            or inv is None
            or hold.status != StockReservation.Status.ACTIVE
            or hold.expires_at <= confirmed_at
            or hold.quantity != item.quantity
            or hold.reference_type != mco.CHECKOUT_REFERENCE_TYPE
            or hold.reference_id != str(order.checkout_session_id)
            or inv.offer_id != item.offer_id
            or inv.warehouse_id != sub.warehouse_id
            or not inv.is_active
            or not inv.track_inventory
        ):
            raise MarketplaceOrderError("Marketplace reservation unavailable for consumption.", code="invalid_reservation")

    for item in sorted(items, key=lambda row: (str(locked_res[row.stock_reservation_id].inventory_id), str(row.stock_reservation_id))):
        hold = locked_res[item.stock_reservation_id]
        inv_svc.consume_reservation(
            reservation=hold.pk,
            reference_type="order",
            reference_id=str(order.pk),
            reason=f"Marketplace order confirmation: {order.order_number}",
            changed_by=None,
            now=confirmed_at,
        )

    for sub in suborders:
        prev = sub.status
        sub.status = OrderStatus.CONFIRMED
        sub.confirmed_at = confirmed_at
        sub.save(update_fields=["status", "confirmed_at", "updated_at"])
        VendorSubOrderStatusHistory.objects.create(
            suborder=sub,
            previous_status=prev,
            new_status=OrderStatus.CONFIRMED,
            changed_by=None,
            reason="Verified marketplace online payment",
        )

    prev_order_status = order.status
    order.status = OrderStatus.CONFIRMED
    order.confirmed_at = confirmed_at
    order.payment_expires_at = None
    order.save(update_fields=["status", "confirmed_at", "payment_expires_at", "updated_at"])
    order.payment_status = PaymentStatus.PAID
    order._save_payment_status()
    OrderStatusHistory.objects.create(
        order=order,
        previous_status=prev_order_status,
        new_status=OrderStatus.CONFIRMED,
        changed_by=None,
        reason="Verified marketplace online payment",
    )
    return {"confirmed_suborders": len(suborders), "consumed_items": len(items)}


# ---------------------------------------------------------------------------
# Dedicated Marketplace Stock Coordination (no legacy Inventory resolution)
# ---------------------------------------------------------------------------


# Coordinate Marketplace Stock
def _coordinate_marketplace_stock(
    order: Order,
    suborders: list[VendorSubOrder],
    action: str,
    *,
    now: datetime,
) -> dict:
    """Release or expire holds for the specified suborders using exact Offer/Warehouse parity."""
    if action == "consume":
        raise MarketplaceOrderError(
            "Marketplace inventory consumption requires authorized payment/COD capture.",
            code="consumption_not_enabled",
        )
    sub_map = {s.pk: s for s in suborders}
    items = list(
        OrderItem.objects.filter(order=order, suborder_id__in=sub_map.keys())
        .order_by("stock_reservation__inventory_id", "stock_reservation_id")
    )
    released = expired = skipped = 0
    for item in items:
        if item.stock_reservation_id is None:
            raise MarketplaceOrderError("Marketplace order item missing stock reservation.", code="missing_reservation")
        sub = sub_map[item.suborder_id]
        inv, hold = inv_svc._lock_reservation_with_inventory(item.stock_reservation_id)
        if (
            hold.reference_type != mco.CHECKOUT_REFERENCE_TYPE
            or hold.reference_id != str(order.checkout_session_id)
            or hold.quantity != item.quantity
            or inv.offer_id != item.offer_id
            or inv.warehouse_id != sub.warehouse_id
        ):
            raise MarketplaceOrderError("Reservation does not match marketplace order item.", code="invalid_reservation")
        if hold.status == StockReservation.Status.CONSUMED:
            raise MarketplaceOrderError("Cannot release or expire consumed stock reservation.", code="reservation_consumed")
        if hold.status == StockReservation.Status.ACTIVE:
            if action == "expire" and hold.expires_at <= now:
                inv_svc.expire_reservation(reservation=hold.pk, now=now)
                expired += 1
            else:
                inv_svc.release_reservation(reservation=hold.pk)
                released += 1
        else:
            skipped += 1
    return {"released": released, "expired": expired, "already_closed": skipped}


# ---------------------------------------------------------------------------
# Read Services (Customer, Vendor OWNER, Unaffiliated Admin)
# ---------------------------------------------------------------------------


# List Customer Marketplace Orders
def list_customer_marketplace_orders(*, user, page: int = 1, page_size: int = 20) -> dict:
    customer = _require_customer(user)
    if type(page) is not int or page < 1 or type(page_size) is not int or not (1 <= page_size <= 50):
        raise MarketplaceOrderError("Invalid pagination parameters.", code="invalid_pagination")
    qs = Order.objects.filter(customer=customer, order_scope=OrderScope.MARKETPLACE).order_by("-placed_at", "-id")
    total = qs.count()
    offset = (page - 1) * page_size
    return {"count": total, "page": page, "page_size": page_size, "results": list(qs[offset : offset + page_size])}


# Get Marketplace Order
def get_marketplace_order(*, user, order_id, admin_mode: bool = False) -> Order:
    oid = _uuid(order_id, "order_id")
    if admin_mode:
        _require_admin_perm(user, PERM_MARKETPLACE_VIEW)
        order = Order.objects.filter(pk=oid, order_scope=OrderScope.MARKETPLACE).first()
    else:
        customer = _require_customer(user)
        order = Order.objects.filter(pk=oid, customer=customer, order_scope=OrderScope.MARKETPLACE).first()
    if order is None:
        raise MarketplaceOrderError("Marketplace order not found.", code="order_not_found")
    return order


# List Admin Marketplace Orders
def list_admin_marketplace_orders(
    *,
    actor,
    status: str | None = None,
    payment_status: str | None = None,
    order_number: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    _require_admin_perm(actor, PERM_MARKETPLACE_VIEW)
    if type(page) is not int or page < 1 or type(page_size) is not int or not (1 <= page_size <= 50):
        raise MarketplaceOrderError("Invalid pagination parameters.", code="invalid_pagination")
    qs = Order.objects.filter(order_scope=OrderScope.MARKETPLACE).order_by("-placed_at", "-id")
    if status is not None:
        if status not in OrderStatus.values:
            raise MarketplaceOrderError("Invalid status filter.", code="invalid_status")
        qs = qs.filter(status=status)
    if payment_status is not None:
        if payment_status not in PaymentStatus.values:
            raise MarketplaceOrderError("Invalid payment_status filter.", code="invalid_status")
        qs = qs.filter(payment_status=payment_status)
    if order_number:
        qs = qs.filter(order_number__icontains=order_number.strip())
    total = qs.count()
    offset = (page - 1) * page_size
    return {"count": total, "page": page, "page_size": page_size, "results": list(qs[offset : offset + page_size])}


# List Vendor Suborders
def list_vendor_suborders(*, actor, vendor_id=None, status: str | None = None, page: int = 1, page_size: int = 20, admin_mode: bool = False) -> dict:
    if type(page) is not int or page < 1 or type(page_size) is not int or not (1 <= page_size <= 50):
        raise MarketplaceOrderError("Invalid pagination parameters.", code="invalid_pagination")
    if admin_mode:
        _require_admin_perm(actor, PERM_SUBORDER_VIEW)
        qs = VendorSubOrder.objects.all()
        if vendor_id is not None:
            qs = qs.filter(vendor_id=_uuid(vendor_id, "vendor_id"))
    else:
        _, membership = _require_vendor_owner(actor, vendor_id=_uuid(vendor_id, "vendor_id") if vendor_id is not None else None)
        qs = VendorSubOrder.objects.filter(vendor_id=membership.vendor_id)
    if status is not None:
        if status not in OrderStatus.values:
            raise MarketplaceOrderError("Invalid suborder status filter.", code="invalid_status")
        qs = qs.filter(status=status)
    qs = qs.order_by("-created_at", "-id")
    total = qs.count()
    offset = (page - 1) * page_size
    return {"count": total, "page": page, "page_size": page_size, "results": list(qs[offset : offset + page_size])}


# Get Vendor Suborder
def get_vendor_suborder(*, actor, suborder_id, admin_mode: bool = False) -> VendorSubOrder:
    sid = _uuid(suborder_id, "suborder_id")
    if admin_mode:
        _require_admin_perm(actor, PERM_SUBORDER_VIEW)
        sub = VendorSubOrder.objects.filter(pk=sid).first()
    else:
        _, membership = _require_vendor_owner(actor)
        sub = VendorSubOrder.objects.filter(pk=sid, vendor_id=membership.vendor_id).first()
    if sub is None:
        raise MarketplaceOrderError("Vendor suborder not found.", code="order_not_found")
    return sub


# ---------------------------------------------------------------------------
# Parent Status Aggregation & Suborder Lifecycle Foundations
# ---------------------------------------------------------------------------


# Aggregate Parent Order Status
@transaction.atomic
def aggregate_parent_order_status(*, order_id, actor=None, reason: str = "Aggregated from suborders", now: datetime | None = None) -> dict:
    """Deterministically recompute parent Order status from all VendorSubOrders."""
    oid = _uuid(order_id, "order_id")
    current_time = now or timezone.now()
    order = Order.objects.select_for_update().filter(pk=oid, order_scope=OrderScope.MARKETPLACE).first()
    if order is None:
        raise MarketplaceOrderError("Marketplace order not found.", code="order_not_found")
    sub_statuses = list(
        VendorSubOrder.objects.select_for_update()
        .filter(order=order)
        .order_by("pk")
        .values_list("status", flat=True)
    )
    summary = _compute_parent_status(sub_statuses)
    prev = order.status
    derived = summary["derived_status"]
    changed = False
    if prev not in _TERMINAL_STATUSES and derived != prev:
        order.status = derived
        update_fields = ["status", "updated_at"]
        if derived == OrderStatus.CANCELLED:
            order.cancelled_at = current_time
            order.cancellation_reason = reason
            order.payment_expires_at = None
            update_fields.extend(["cancelled_at", "cancellation_reason", "payment_expires_at"])
        elif derived == OrderStatus.EXPIRED:
            order.payment_expires_at = None
            update_fields.append("payment_expires_at")
        elif derived == OrderStatus.DELIVERED:
            order.delivered_at = current_time
            update_fields.append("delivered_at")
        elif derived == OrderStatus.CONFIRMED:
            order.confirmed_at = current_time
            update_fields.append("confirmed_at")
        order.save(update_fields=update_fields)
        OrderStatusHistory.objects.create(
            order=order, previous_status=prev, new_status=derived,
            changed_by=actor, reason=reason,
        )
        changed = True
    return {"order_id": order.pk, "previous_status": prev, "changed": changed, **summary}


# Apply Verified Suborder Fulfillment Status
def _apply_verified_suborder_fulfillment_status(
    *,
    order: Order,
    suborder: VendorSubOrder,
    target_status: str,
    actor=None,
    reason: str = "Updated from shipment fulfillment",
    now: datetime | None = None,
) -> dict:
    """Internal atomic updater invoked strictly by ``shipping.fulfillment_services``.

    Caller MUST already hold row locks on ``Order -> Payment -> VendorSubOrder``.
    Never mutates ``Order.payment_status`` or financial totals, and appends
    ``VendorSubOrderStatusHistory`` / ``OrderStatusHistory`` only on actual change.
    """
    from django.db import connection as db_conn

    if not db_conn.in_atomic_block:
        raise MarketplaceOrderError("Transaction required for fulfillment status update.", code="transaction_required")
    if target_status not in (
        OrderStatus.CONFIRMED,
        OrderStatus.PROCESSING,
        OrderStatus.PACKED,
        OrderStatus.SHIPPED,
        OrderStatus.DELIVERED,
    ):
        raise MarketplaceOrderError("Invalid fulfillment status target.", code="invalid_status")
    if order.order_scope != OrderScope.MARKETPLACE or suborder.order_id != order.pk:
        raise MarketplaceOrderError("Suborder does not belong to marketplace order.", code="invalid_suborder")
    current_time = now or timezone.now()
    prev = suborder.status
    sub_changed = False
    if prev not in _TERMINAL_STATUSES and target_status != prev:
        suborder.status = target_status
        update_fields = ["status", "updated_at"]
        if target_status == OrderStatus.SHIPPED and suborder.shipped_at is None:
            suborder.shipped_at = current_time
            update_fields.append("shipped_at")
        elif target_status == OrderStatus.DELIVERED and suborder.delivered_at is None:
            suborder.delivered_at = current_time
            update_fields.append("delivered_at")
        suborder.save(update_fields=update_fields)
        VendorSubOrderStatusHistory.objects.create(
            suborder=suborder,
            previous_status=prev,
            new_status=target_status,
            changed_by=actor,
            reason=reason,
        )
        sub_changed = True
    parent_agg = aggregate_parent_order_status(
        order_id=order.pk, actor=actor, reason=reason, now=current_time,
    )
    return {
        "suborder_id": suborder.pk,
        "previous_suborder_status": prev,
        "suborder_status": suborder.status,
        "suborder_changed": sub_changed,
        "parent": parent_agg,
    }


# Blocking Payments
def blocking_payments():
    """Shared by seller action hints and the locked cancellation check."""
    return Payment.objects.filter(
        Q(captured_amount__gt=0) | Q(reconciliation_required=True)
        | Q(gateway_order_state__in=("CREATING", "CREATED", "UNKNOWN"))
        | ~Q(status__in=(LedgerPaymentStatus.PENDING, LedgerPaymentStatus.FAILED,
                         LedgerPaymentStatus.CANCELLED, LedgerPaymentStatus.EXPIRED))
        | Q(attempts__status__in=("AUTHORIZED", "CAPTURED", "UNKNOWN"))
        | Q(refunds__isnull=False)
    )


# Check No Blocking Payment
def _check_no_blocking_payment(order: Order) -> None:
    if order.payment_status not in _UNPAID_PAYMENT_STATUSES:
        raise MarketplaceOrderError("Paid or settled marketplace orders cannot be cancelled or expired.", code="payment_protected")
    pay = Payment.objects.select_for_update().filter(order=order).first()
    if pay is not None and blocking_payments().filter(pk=pay.pk).exists():
        raise MarketplaceOrderError("Order payment state requires reconciliation review.", code="payment_reconciliation_required")


# Transition Vendor Suborder
@transaction.atomic
def transition_vendor_suborder(
    *,
    suborder_id,
    target_status: str,
    actor,
    reason: str = "",
    admin_mode: bool = False,
    now: datetime | None = None,
) -> tuple[VendorSubOrder, dict]:
    """Controlled lifecycle transition foundation for VendorSubOrders.

    CONFIRMED..DELIVERED fail closed until authorized marketplace payment/COD
    capture and inventory consumption workflows exist.
    """
    if target_status not in OrderStatus.values:
        raise MarketplaceOrderError("Invalid target status.", code="invalid_status")
    sid = _uuid(suborder_id, "suborder_id")
    current_time = now or timezone.now()

    if admin_mode:
        perm = PERM_SUBORDER_CANCEL if target_status == OrderStatus.CANCELLED else PERM_SUBORDER_MANAGE
        db_actor = _require_admin_perm(actor, perm)
        sub_ref = VendorSubOrder.objects.filter(pk=sid).values_list("order_id", flat=True).first()
    else:
        db_actor, membership = _require_vendor_owner(actor)
        sub_ref = VendorSubOrder.objects.filter(pk=sid, vendor_id=membership.vendor_id).values_list("order_id", flat=True).first()
    if sub_ref is None:
        raise MarketplaceOrderError("Vendor suborder not found.", code="order_not_found")

    if not admin_mode and not Vendor.objects.filter(pk=membership.vendor_id, status=VendorStatus.ACTIVE).exists():
        raise MarketplaceOrderError("Active vendor required.", code="vendor_inactive")
    if target_status in (
        OrderStatus.CONFIRMED, OrderStatus.PROCESSING, OrderStatus.PACKED,
        OrderStatus.SHIPPED, OrderStatus.DELIVERED,
    ):
        raise MarketplaceOrderError(
            "Marketplace fulfillment transitions require authorized payment/COD capture and stock consumption.",
            code="fulfillment_not_enabled",
        )
    order = Order.objects.select_for_update().get(pk=sub_ref, order_scope=OrderScope.MARKETPLACE)
    # Canonical lock order: Order -> Payment -> VendorSubOrder -> Inventory -> StockReservation.
    _check_no_blocking_payment(order)
    sub = VendorSubOrder.objects.select_for_update().get(pk=sid)

    if sub.status == target_status and target_status == OrderStatus.CANCELLED:
        return sub, aggregate_parent_order_status(order_id=order.pk, actor=db_actor, now=current_time)
    if target_status != OrderStatus.CANCELLED:
        raise MarketplaceOrderError("Unsupported suborder transition.", code="invalid_transition")
    if not isinstance(reason, str) or not reason.strip():
        raise MarketplaceOrderError("Cancellation reason is required.", code="reason_required")
    if sub.status != OrderStatus.PENDING:
        raise MarketplaceOrderError("Only pending unpaid suborders can be cancelled here.", code="invalid_transition")

    _coordinate_marketplace_stock(order, [sub], "release", now=current_time)
    prev = sub.status
    sub.status = OrderStatus.CANCELLED
    sub.cancelled_at = current_time
    sub.cancellation_reason = reason.strip()
    sub.save(update_fields=["status", "cancelled_at", "cancellation_reason", "updated_at"])
    VendorSubOrderStatusHistory.objects.create(
        suborder=sub, previous_status=prev, new_status=OrderStatus.CANCELLED,
        changed_by=db_actor, reason=reason.strip(),
    )
    agg = aggregate_parent_order_status(
        order_id=order.pk, actor=db_actor, reason=reason.strip(), now=current_time,
    )
    return sub, agg


# Cancel Unpaid Marketplace Order
@transaction.atomic
def cancel_unpaid_marketplace_order(
    *,
    order_id,
    actor,
    reason: str,
    admin_mode: bool = False,
    now: datetime | None = None,
) -> tuple[Order, dict]:
    """Idempotently cancel an unpaid PENDING marketplace order and release remaining holds."""
    if not isinstance(reason, str) or not reason.strip():
        raise MarketplaceOrderError("Cancellation reason is required.", code="reason_required")
    oid = _uuid(order_id, "order_id")
    current_time = now or timezone.now()

    if admin_mode:
        db_actor = _require_admin_perm(actor, PERM_MARKETPLACE_CANCEL)
        order = Order.objects.select_for_update().filter(pk=oid, order_scope=OrderScope.MARKETPLACE).first()
    else:
        db_actor = _require_customer(actor)
        order = Order.objects.select_for_update().filter(
            pk=oid, customer=db_actor, order_scope=OrderScope.MARKETPLACE,
        ).first()
    if order is None:
        raise MarketplaceOrderError("Marketplace order not found.", code="order_not_found")
    if order.status == OrderStatus.CANCELLED:
        return order, aggregate_parent_order_status(order_id=order.pk, actor=db_actor, now=current_time)
    if order.status != OrderStatus.PENDING:
        raise MarketplaceOrderError("Only pending unpaid marketplace orders can be cancelled.", code="invalid_transition")
    _check_no_blocking_payment(order)

    subs = list(VendorSubOrder.objects.select_for_update().filter(order=order).order_by("pk"))
    pending_subs = [s for s in subs if s.status == OrderStatus.PENDING]
    if not pending_subs:
        raise MarketplaceOrderError("No cancellable suborders remain.", code="invalid_transition")

    _coordinate_marketplace_stock(order, pending_subs, "release", now=current_time)
    cleaned_reason = reason.strip()
    for sub in pending_subs:
        prev = sub.status
        sub.status = OrderStatus.CANCELLED
        sub.cancelled_at = current_time
        sub.cancellation_reason = cleaned_reason
        sub.save(update_fields=["status", "cancelled_at", "cancellation_reason", "updated_at"])
        VendorSubOrderStatusHistory.objects.create(
            suborder=sub, previous_status=prev, new_status=OrderStatus.CANCELLED,
            changed_by=db_actor, reason=cleaned_reason,
        )
    agg = aggregate_parent_order_status(
        order_id=order.pk, actor=db_actor, reason=cleaned_reason, now=current_time,
    )
    order.refresh_from_db()
    return order, agg


# Expire Marketplace Order
@transaction.atomic
def expire_marketplace_order(*, order_id, now: datetime | None = None) -> tuple[Order, dict]:
    """Internal expiry service — callable even when marketplace feature gates are False."""
    oid = _uuid(order_id, "order_id")
    current_time = now or timezone.now()
    order = Order.objects.select_for_update().filter(pk=oid, order_scope=OrderScope.MARKETPLACE).first()
    if order is None:
        raise MarketplaceOrderError("Marketplace order not found.", code="order_not_found")
    if order.status in _TERMINAL_STATUSES:
        return order, aggregate_parent_order_status(order_id=order.pk, now=current_time)
    if order.status != OrderStatus.PENDING or order.payment_expires_at is None or order.payment_expires_at > current_time:
        raise MarketplaceOrderError("Order is not due for expiration.", code="not_due_for_expiration")
    _check_no_blocking_payment(order)

    subs = list(VendorSubOrder.objects.select_for_update().filter(order=order).order_by("pk"))
    pending_subs = [s for s in subs if s.status == OrderStatus.PENDING]
    stock_report = _coordinate_marketplace_stock(order, pending_subs, "expire", now=current_time)
    for sub in pending_subs:
        prev = sub.status
        sub.status = OrderStatus.EXPIRED
        sub.save(update_fields=["status", "updated_at"])
        VendorSubOrderStatusHistory.objects.create(
            suborder=sub, previous_status=prev, new_status=OrderStatus.EXPIRED,
            changed_by=None, reason="Reservation deadline passed",
        )
    agg = aggregate_parent_order_status(
        order_id=order.pk, actor=None, reason="Reservation deadline passed", now=current_time,
    )
    agg["stock"] = stock_report
    order.refresh_from_db()
    return order, agg


# Expire Due Marketplace Orders
def expire_due_marketplace_orders(*, now: datetime | None = None, limit: int = 100) -> dict:
    """Batch-expire due unpaid PENDING marketplace orders (independent of public feature flags)."""
    if type(limit) is not int or limit < 1:
        raise MarketplaceOrderError("Invalid batch limit.", code="invalid_limit")
    current_time = now or timezone.now()
    due_ids = list(
        Order.objects.filter(
            order_scope=OrderScope.MARKETPLACE,
            status=OrderStatus.PENDING,
            payment_expires_at__lte=current_time,
            payment_status__in=_UNPAID_PAYMENT_STATUSES,
        )
        .filter(
            Q(payment__isnull=True)
            | Q(payment__reconciliation_required=False, payment__captured_amount=0)
        )
        .order_by("payment_expires_at", "pk")
        .values_list("pk", flat=True)[:limit]
    )
    expired_count = 0
    for oid in due_ids:
        order, _ = expire_marketplace_order(order_id=oid, now=current_time)
        if order.status == OrderStatus.EXPIRED:
            expired_count += 1
    return {"checked_count": len(due_ids), "expired_count": expired_count, "executed_at": current_time}
