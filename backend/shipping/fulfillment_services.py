"""Marketplace Shipment creation, tracking & fulfillment services (MV-1F.13B).

Canonical lock order (extending orders / payments / inventory):
    Order -> Payment -> VendorSubOrder -> Shipment (sorted)
    -> OrderItem (sorted) -> ShipmentItem -> ShipmentEvent

Key invariants:
- No inventory deduction, reservation creation, or automatic restocking happens here.
  Inventory was already consumed during verified online payment finalization.
- Partial shipments are strictly bounded per OrderItem across all non-CANCELLED
  shipments (RTO allocations are NOT automatically released for reshipment).
- COD authorization remains fail-closed. Unpaid ONLINE orders and orders with
  unresolved payment reconciliation cannot enter fulfillment.
- Customer delivery confirmation (``DELIVERED``) fails closed unless provided by
  a trusted ``CARRIER_API`` event with ``carrier_verified=True`` (Shiprocket intake is disabled by default).
- Tracking updates entered manually are always marked ``tracking_verified=False``.
- Vendor operational mutations require active ``OWNER`` membership and an active
  (non-suspended) vendor; administrative access requires explicit granular
  ``shipping.shipment.*`` permissions with no superuser bypass.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import re
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from accounts.models import User
from authorization.services import has_permission
from cart import services as cart_svc
from inventory.models import StockReservation
from orders import marketplace_services as mkt_ord
from orders.models import (
    Order,
    OrderAddress,
    OrderItem,
    OrderScope,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    VendorSubOrder,
)
from payments.models import Payment, PaymentStatus as LedgerPaymentStatus
from shipping.models import (
    CourierShipmentLink,
    Shipment,
    ShipmentEvent,
    ShipmentEventSource,
    ShipmentItem,
    ShipmentStatus,
)
from vendors.models import MembershipRole, Vendor, VendorMembership, VendorStatus
from vendors.services import get_current_vendor_membership
from warehouses.models import Warehouse, WarehouseState

PERM_SHIPMENT_VIEW = "shipping.shipment.view"
PERM_SHIPMENT_MANAGE = "shipping.shipment.manage"
PERM_SHIPMENT_TRACK = "shipping.shipment.track"
PERM_SHIPMENT_CANCEL = "shipping.shipment.cancel"

_CARRIER_CODE_RE = re.compile(r"\A[a-z0-9][a-z0-9_.-]{0,63}\Z")
_AWB_RE = re.compile(r"\A[A-Z0-9][A-Z0-9-]{2,99}\Z")
_ALLOWED_META_KEYS = frozenset({
    "scan_code",
    "facility_code",
    "attempt_number",
    "note",
    "ignored_delayed_status",
})

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    ShipmentStatus.CREATED: frozenset({ShipmentStatus.READY_TO_SHIP, ShipmentStatus.CANCELLED}),
    ShipmentStatus.READY_TO_SHIP: frozenset({ShipmentStatus.PICKED_UP, ShipmentStatus.CANCELLED}),
    ShipmentStatus.PICKED_UP: frozenset({ShipmentStatus.IN_TRANSIT}),
    ShipmentStatus.IN_TRANSIT: frozenset({
        ShipmentStatus.OUT_FOR_DELIVERY,
        ShipmentStatus.FAILED_ATTEMPT,
        ShipmentStatus.RTO_INITIATED,
    }),
    ShipmentStatus.OUT_FOR_DELIVERY: frozenset({
        ShipmentStatus.DELIVERED,
        ShipmentStatus.FAILED_ATTEMPT,
        ShipmentStatus.RTO_INITIATED,
    }),
    ShipmentStatus.FAILED_ATTEMPT: frozenset({
        ShipmentStatus.OUT_FOR_DELIVERY,
        ShipmentStatus.IN_TRANSIT,
        ShipmentStatus.RTO_INITIATED,
    }),
    ShipmentStatus.RTO_INITIATED: frozenset({ShipmentStatus.RTO_DELIVERED}),
    ShipmentStatus.DELIVERED: frozenset(),
    ShipmentStatus.RTO_DELIVERED: frozenset(),
    ShipmentStatus.CANCELLED: frozenset(),
}

TERMINAL_SHIPMENT_STATUSES = frozenset({
    ShipmentStatus.DELIVERED,
    ShipmentStatus.RTO_DELIVERED,
    ShipmentStatus.CANCELLED,
})
PRE_DISPATCH_STATUSES = frozenset({
    ShipmentStatus.CREATED,
    ShipmentStatus.READY_TO_SHIP,
})
_STATUS_RANK = {
    ShipmentStatus.CREATED: 0,
    ShipmentStatus.READY_TO_SHIP: 1,
    ShipmentStatus.PICKED_UP: 2,
    ShipmentStatus.IN_TRANSIT: 3,
    ShipmentStatus.OUT_FOR_DELIVERY: 4,
    ShipmentStatus.FAILED_ATTEMPT: 4,
    ShipmentStatus.DELIVERED: 5,
    ShipmentStatus.RTO_INITIATED: 5,
    ShipmentStatus.RTO_DELIVERED: 6,
    ShipmentStatus.CANCELLED: 99,
}
_PACKED_STATUSES = frozenset({
    ShipmentStatus.READY_TO_SHIP,
    ShipmentStatus.PICKED_UP,
    ShipmentStatus.IN_TRANSIT,
    ShipmentStatus.OUT_FOR_DELIVERY,
    ShipmentStatus.DELIVERED,
})
_SHIPPED_STATUSES = frozenset({
    ShipmentStatus.PICKED_UP,
    ShipmentStatus.IN_TRANSIT,
    ShipmentStatus.OUT_FOR_DELIVERY,
    ShipmentStatus.DELIVERED,
})
_RTO_STATUSES = frozenset({
    ShipmentStatus.RTO_INITIATED,
    ShipmentStatus.RTO_DELIVERED,
})
_FULFILLABLE_ORDER_STATUSES = frozenset({
    OrderStatus.CONFIRMED,
    OrderStatus.PROCESSING,
    OrderStatus.PACKED,
    OrderStatus.SHIPPED,
})


# Shipment Error
class ShipmentError(Exception):
    """Safe domain error for marketplace shipment and tracking operations."""

    def __init__(self, message: str, *, code: str = "shipment_error"):
        super().__init__(message)
        self.code = code


# UUID
def _uuid(value, name: str) -> UUID:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value).strip())
    except (ValueError, AttributeError, TypeError) as exc:
        raise ShipmentError(f"Invalid {name}.", code="invalid_identifier") from exc


# Require Customer
def _require_customer(user) -> User:
    if not isinstance(user, User) or not user.is_authenticated or not user.pk:
        raise ShipmentError("Authentication required.", code="authentication_required")
    db_user = User.objects.filter(pk=user.pk).first()
    if db_user is None:
        raise ShipmentError("Authentication required.", code="authentication_required")
    try:
        cart_svc.validate_active_customer(db_user)
    except cart_svc.CartError as exc:
        raise ShipmentError("Active customer account required.", code="inactive_customer") from exc
    return db_user


# Require Admin Perm
def _require_admin_perm(actor, perm_code: str) -> User:
    db_actor = _require_customer(actor)
    if db_actor.is_superuser:
        raise ShipmentError("Superuser bypass is not allowed for shipment operations.", code="access_denied")
    if VendorMembership.objects.filter(user_id=db_actor.pk, revoked_at__isnull=True).exists():
        raise ShipmentError("Vendor-affiliated accounts cannot use admin shipment operations.", code="access_denied")
    if not has_permission(db_actor, perm_code):
        raise ShipmentError("Missing required shipment permission.", code="access_denied")
    return db_actor


# Require Vendor Owner
def _require_vendor_owner(actor, *, vendor_id: UUID | None = None, require_active_vendor: bool = True) -> tuple[User, VendorMembership]:
    db_actor = _require_customer(actor)
    membership = get_current_vendor_membership(user=db_actor)
    if membership is None or membership.role != MembershipRole.OWNER:
        raise ShipmentError("Active vendor owner membership required.", code="owner_required")
    if vendor_id is not None and membership.vendor_id != vendor_id:
        raise ShipmentError("Shipment or suborder not found.", code="not_found")
    if require_active_vendor:
        v_status = Vendor.objects.filter(pk=membership.vendor_id).values_list("status", flat=True).first()
        if v_status != VendorStatus.ACTIVE:
            raise ShipmentError(
                "Suspended or inactive vendor cannot perform shipment mutations.",
                code="vendor_not_active",
            )
    return db_actor, membership


# Normalize Tracking
def _normalize_tracking(carrier_code: str, awb_number: str) -> tuple[str, str]:
    cc = (carrier_code or "").strip().lower()
    awb = (awb_number or "").strip().upper()
    if bool(cc) != bool(awb):
        raise ShipmentError("carrier_code and awb_number must be provided together.", code="invalid_tracking")
    if cc and not _CARRIER_CODE_RE.match(cc):
        raise ShipmentError("Invalid carrier_code format.", code="invalid_tracking")
    if awb and not _AWB_RE.match(awb):
        raise ShipmentError("Invalid awb_number format.", code="invalid_tracking")
    return cc, awb


# Sanitize Metadata
def _sanitize_metadata(metadata: dict | None) -> dict:
    if metadata is None:
        return {}
    if not isinstance(metadata, dict):
        raise ShipmentError("Event metadata must be a JSON object.", code="invalid_metadata")
    clean: dict = {}
    for k, v in metadata.items():
        if k not in _ALLOWED_META_KEYS:
            raise ShipmentError(f"Unsupported event metadata key: {k}.", code="invalid_metadata")
        if isinstance(v, (str, int, bool)) or v is None:
            clean[k] = v[:160] if isinstance(v, str) else v
        else:
            raise ShipmentError(f"Unsupported metadata value type for {k}.", code="invalid_metadata")
    return clean


# Request Fingerprint
def _request_fingerprint(suborder_id: UUID, norm_items: list[tuple[UUID, int]], carrier_code: str, awb_number: str) -> str:
    payload = [
        str(suborder_id),
        sorted([str(oid), qty] for oid, qty in norm_items),
        carrier_code,
        awb_number,
    ]
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# Validate Fulfillment Eligibility Locked
def _validate_fulfillment_eligibility_locked(order: Order, payment: Payment | None, suborder: VendorSubOrder) -> None:
    if order.order_scope != OrderScope.MARKETPLACE:
        raise ShipmentError("Legacy orders cannot use marketplace shipments.", code="legacy_order")
    if suborder.order_id != order.pk:
        raise ShipmentError("Suborder does not belong to order.", code="invalid_suborder")
    if order.status not in _FULFILLABLE_ORDER_STATUSES or suborder.status not in _FULFILLABLE_ORDER_STATUSES:
        raise ShipmentError("Order and suborder must be confirmed before fulfillment.", code="order_not_fulfillable")
    if order.payment_method == PaymentMethod.COD:
        raise ShipmentError(
            "Marketplace COD authorization policy is not yet approved for fulfillment.",
            code="cod_not_authorized",
        )
    if order.payment_method != PaymentMethod.ONLINE or order.payment_status != PaymentStatus.PAID:
        raise ShipmentError("Verified online payment is required before fulfillment.", code="payment_required")
    if (
        payment is None
        or payment.status != LedgerPaymentStatus.CAPTURED
        or payment.captured_amount != order.grand_total
        or payment.currency != order.currency
    ):
        raise ShipmentError("Captured payment ledger record is required.", code="payment_required")
    if payment.reconciliation_required:
        raise ShipmentError(
            "Payment requires reconciliation before fulfillment can proceed.",
            code="payment_reconciliation_required",
        )


# Validate Dispatch Origin
def _validate_dispatch_origin(suborder: VendorSubOrder) -> None:
    # Warehouse changes must not silently reroute an existing suborder.
    origin = Warehouse.objects.select_for_update(of=("self",)).filter(
        pk=suborder.warehouse_id, vendor_id=suborder.vendor_id, state=WarehouseState.ACTIVE, pickup=True,
    ).values("contact_name", "contact_phone", "address_line1", "city", "region", "postal_code", "country").first()
    if not origin or any(not value or (isinstance(value, str) and not value.strip()) for value in origin.values()):
        raise ShipmentError("Validated pickup warehouse is required.", code="invalid_pickup_warehouse")
    destination = OrderAddress.objects.filter(
        order_id=suborder.order_id, address_type=OrderAddress.AddressType.SHIPPING,
    ).values("address_line_1", "city", "state", "postal_code", "country").first()
    if not destination or any(not value.strip() for value in destination.values()):
        raise ShipmentError("A complete shipping address snapshot is required.", code="missing_shipping_address")


# Compute Suborder Fulfillment
def _compute_suborder_fulfillment(suborder: VendorSubOrder) -> dict:
    order_items = list(OrderItem.objects.filter(suborder=suborder).values_list("id", "quantity"))
    ordered_qty = sum(qty for _, qty in order_items)
    rows = (
        ShipmentItem.objects.filter(shipment__suborder=suborder)
        .exclude(shipment__status=ShipmentStatus.CANCELLED)
        .values_list("shipment__status", "quantity")
    )
    allocated = packed = shipped = delivered = rto = 0
    for st, qty in rows:
        allocated += qty
        if st in _PACKED_STATUSES:
            packed += qty
        if st in _SHIPPED_STATUSES:
            shipped += qty
        if st == ShipmentStatus.DELIVERED:
            delivered += qty
        if st in _RTO_STATUSES:
            rto += qty

    if ordered_qty > 0 and delivered == ordered_qty:
        derived = OrderStatus.DELIVERED
    elif ordered_qty > 0 and shipped == ordered_qty:
        derived = OrderStatus.SHIPPED
    elif ordered_qty > 0 and packed == ordered_qty:
        derived = OrderStatus.PACKED
    elif allocated > 0:
        derived = OrderStatus.PROCESSING
    else:
        derived = suborder.status if suborder.status in _FULFILLABLE_ORDER_STATUSES else OrderStatus.CONFIRMED

    return {
        "ordered_qty": ordered_qty,
        "allocated_qty": allocated,
        "remaining_qty": max(0, ordered_qty - allocated),
        "packed_qty": packed,
        "shipped_qty": shipped,
        "delivered_qty": delivered,
        "rto_qty": rto,
        "derived_suborder_status": derived,
        "is_partially_allocated": 0 < allocated < ordered_qty,
        "is_partially_packed": 0 < packed < ordered_qty,
        "is_partially_shipped": 0 < shipped < ordered_qty,
        "is_partially_delivered": 0 < delivered < ordered_qty,
        "has_rto": rto > 0,
    }


# Aggregate Locked
def _aggregate_locked(order: Order, payment: Payment | None, suborder: VendorSubOrder, *, actor=None, reason: str, now: datetime) -> dict:
    metrics = _compute_suborder_fulfillment(suborder)
    derived = metrics["derived_suborder_status"]
    if derived != suborder.status:
        # Never regress suborder backward on pre-dispatch cancel once already in fulfillment.
        progress = {
            OrderStatus.CONFIRMED: 1,
            OrderStatus.PROCESSING: 2,
            OrderStatus.PACKED: 3,
            OrderStatus.SHIPPED: 4,
            OrderStatus.DELIVERED: 5,
        }
        cur_rank = progress.get(suborder.status, 0)
        new_rank = progress.get(derived, 0)
        if new_rank > cur_rank:
            applied = mkt_ord._apply_verified_suborder_fulfillment_status(
                order=order,
                suborder=suborder,
                target_status=derived,
                actor=actor,
                reason=reason,
                now=now,
            )
            return {**metrics, **applied}
    return {
        **metrics,
        "suborder_id": suborder.pk,
        "previous_suborder_status": suborder.status,
        "suborder_status": suborder.status,
        "suborder_changed": False,
    }


# Lock Shipment Hierarchy
def _lock_shipment_hierarchy(shipment_id: UUID, *, actor=None, admin_mode: bool = False, perm_code: str = PERM_SHIPMENT_MANAGE, require_active_vendor: bool = True):
    """Lock hierarchy in canonical order: Order -> Payment -> VendorSubOrder -> Shipment."""
    if admin_mode:
        db_actor = _require_admin_perm(actor, perm_code)
        ref = Shipment.objects.filter(pk=shipment_id).values_list("suborder__order_id", "suborder_id", "suborder__vendor_id").first()
    elif actor is not None:
        db_actor, membership = _require_vendor_owner(actor, require_active_vendor=require_active_vendor)
        ref = (
            Shipment.objects.filter(pk=shipment_id, suborder__vendor_id=membership.vendor_id)
            .values_list("suborder__order_id", "suborder_id", "suborder__vendor_id")
            .first()
        )
    else:
        db_actor = None
        ref = Shipment.objects.filter(pk=shipment_id).values_list("suborder__order_id", "suborder_id", "suborder__vendor_id").first()
    if ref is None:
        raise ShipmentError("Shipment not found.", code="not_found")
    order_id, suborder_id, _ = ref
    order = Order.objects.select_for_update().get(pk=order_id, order_scope=OrderScope.MARKETPLACE)
    payment = Payment.objects.select_for_update().filter(order=order).first()
    suborder = VendorSubOrder.objects.select_for_update().get(pk=suborder_id)
    shipment = Shipment.objects.select_for_update().get(pk=shipment_id)
    return db_actor, order, payment, suborder, shipment


# ---------------------------------------------------------------------------
# Creation & Mutation Services
# ---------------------------------------------------------------------------


# Partial Shipment Creation & Over-Shipment Protection
@transaction.atomic
def create_shipment(
    *,
    suborder_id,
    items: list[dict] | list[tuple],
    idempotency_key: str,
    actor,
    admin_mode: bool = False,
    carrier_code: str = "",
    awb_number: str = "",
    now: datetime | None = None,
) -> tuple[Shipment, bool]:
    """Atomically create a partial or full Shipment with deterministic OrderItem row locks."""
    sid = _uuid(suborder_id, "suborder_id")
    if not isinstance(idempotency_key, str) or not (1 <= len(idempotency_key.strip()) <= 128):
        raise ShipmentError("Valid idempotency_key is required.", code="invalid_idempotency_key")
    idem = idempotency_key.strip()
    cc, awb = _normalize_tracking(carrier_code, awb_number)
    current_time = now or timezone.now()

    if not items or not isinstance(items, (list, tuple)):
        raise ShipmentError("At least one shipment item is required.", code="empty_items")
    seen_items: dict[UUID, int] = {}
    for entry in items:
        if isinstance(entry, dict):
            raw_oid = entry.get("order_item_id")
            qty = entry.get("quantity")
        elif isinstance(entry, (tuple, list)) and len(entry) == 2:
            raw_oid, qty = entry
        else:
            raise ShipmentError("Invalid item entry.", code="invalid_items")
        oid = _uuid(raw_oid, "order_item_id")
        if type(qty) is not int or qty < 1:
            raise ShipmentError("Item quantity must be a positive integer.", code="invalid_quantity")
        if oid in seen_items:
            raise ShipmentError("Duplicate order_item_id in shipment request.", code="duplicate_item")
        seen_items[oid] = qty
    norm_items = sorted(seen_items.items(), key=lambda pair: str(pair[0]))
    req_fp = _request_fingerprint(sid, norm_items, cc, awb)

    if admin_mode:
        db_actor = _require_admin_perm(actor, PERM_SHIPMENT_MANAGE)
        sub_ref = VendorSubOrder.objects.filter(pk=sid).values_list("order_id", "vendor_id").first()
    else:
        db_actor, membership = _require_vendor_owner(actor, require_active_vendor=True)
        sub_ref = (
            VendorSubOrder.objects.filter(pk=sid, vendor_id=membership.vendor_id)
            .values_list("order_id", "vendor_id")
            .first()
        )
    if sub_ref is None:
        raise ShipmentError("Vendor suborder not found.", code="not_found")

    # Canonical lock order: Order -> Payment -> VendorSubOrder -> OrderItem (sorted).
    order = Order.objects.select_for_update().get(pk=sub_ref[0], order_scope=OrderScope.MARKETPLACE)
    payment = Payment.objects.select_for_update().filter(order=order).first()
    suborder = VendorSubOrder.objects.select_for_update().get(pk=sid)

    existing = Shipment.objects.select_for_update().filter(suborder=suborder, idempotency_key=idem).first()
    if existing is not None:
        if existing.request_fingerprint != req_fp:
            raise ShipmentError(
                "Idempotency key already used with different shipment parameters.",
                code="idempotency_conflict",
            )
        return existing, False

    _validate_fulfillment_eligibility_locked(order, payment, suborder)
    _validate_dispatch_origin(suborder)

    locked_items = {
        oi.pk: oi
        for oi in OrderItem.objects.select_for_update()
        .filter(pk__in=[oid for oid, _ in norm_items])
        .order_by("pk")
    }
    for oid, qty in norm_items:
        oi = locked_items.get(oid)
        if oi is None or oi.suborder_id != suborder.pk or oi.order_id != order.pk:
            raise ShipmentError("Order item does not belong to suborder.", code="invalid_order_item")
        if oi.stock_reservation_id is None:
            raise ShipmentError("Order item is missing stock reservation lineage.", code="missing_reservation")
        res = (
            StockReservation.objects.select_related("inventory")
            .filter(pk=oi.stock_reservation_id)
            .first()
        )
        if (
            res is None
            or res.status != StockReservation.Status.CONSUMED
            or res.quantity != oi.quantity
            or res.inventory.offer_id != oi.offer_id
            or res.inventory.warehouse_id != suborder.warehouse_id
        ):
            raise ShipmentError(
                "Consumed stock reservation matching order item and warehouse is required.",
                code="reservation_not_consumed",
            )
        already = (
            ShipmentItem.objects.filter(order_item_id=oid)
            .exclude(shipment__status=ShipmentStatus.CANCELLED)
            .aggregate(total=Sum("quantity"))["total"]
            or 0
        )
        if already + qty > oi.quantity:
            raise ShipmentError(
                "Shipment quantity exceeds remaining unallocated order item quantity.",
                code="over_shipment",
            )

    try:
        shipment = Shipment.objects.create(
            suborder=suborder,
            warehouse_id=suborder.warehouse_id,
            idempotency_key=idem,
            request_fingerprint=req_fp,
            status=ShipmentStatus.CREATED,
            carrier_code=cc,
            awb_number=awb,
            tracking_verified=False,
            tracking_source=ShipmentEventSource.MANUAL if cc else "",
            shipping_snapshot={
                "shipping_method_code": suborder.shipping_method_code,
                "shipping_method_name": suborder.shipping_method_name,
                "carrier_name": suborder.carrier_name,
                "estimated_min_days": suborder.estimated_min_days,
                "estimated_max_days": suborder.estimated_max_days,
            },
        )
        for oid, qty in norm_items:
            ShipmentItem.objects.create(shipment=shipment, order_item_id=oid, quantity=qty)
        ShipmentEvent.objects.create(
            shipment=shipment,
            previous_status=None,
            new_status=ShipmentStatus.CREATED,
            event_source=ShipmentEventSource.INTERNAL,
            carrier_verified=False,
            occurred_at=current_time,
            actor=db_actor,
            reason="Shipment created",
        )
    except (IntegrityError, ValidationError) as exc:
        raise ShipmentError("Shipment creation conflict (duplicate tracking or constraint violation).", code="shipment_conflict") from exc

    _aggregate_locked(order, payment, suborder, actor=db_actor, reason="Shipment created", now=current_time)
    return shipment, True


# Assign Shipment Tracking
@transaction.atomic
def assign_shipment_tracking(
    *,
    shipment_id,
    carrier_code: str,
    awb_number: str,
    actor,
    admin_mode: bool = False,
    now: datetime | None = None,
) -> Shipment:
    """Assign manual provider-neutral carrier_code & AWB before dispatch (never carrier-verified)."""
    sid = _uuid(shipment_id, "shipment_id")
    cc, awb = _normalize_tracking(carrier_code, awb_number)
    if not cc or not awb:
        raise ShipmentError("Both carrier_code and awb_number are required.", code="invalid_tracking")
    current_time = now or timezone.now()
    db_actor, _, _, _, shipment = _lock_shipment_hierarchy(
        sid, actor=actor, admin_mode=admin_mode, perm_code=PERM_SHIPMENT_TRACK,
    )
    if CourierShipmentLink.objects.filter(shipment=shipment).exists():
        if (shipment.carrier_code, shipment.awb_number) == (cc, awb):
            return shipment
        raise ShipmentError("Tracking identity is bound to a courier record.", code="tracking_locked")
    if shipment.status not in PRE_DISPATCH_STATUSES:
        raise ShipmentError("Tracking identity cannot be modified after dispatch.", code="tracking_locked")
    try:
        shipment.carrier_code = cc
        shipment.awb_number = awb
        shipment.tracking_verified = False
        shipment.tracking_source = ShipmentEventSource.MANUAL
        shipment.tracking_snapshot = {
            "carrier_code": cc,
            "awb_number": awb,
            "carrier_verified": False,
            "updated_at": current_time.isoformat(),
        }
        shipment.save(update_fields=[
            "carrier_code", "awb_number", "tracking_verified", "tracking_source", "tracking_snapshot",
        ])
        ShipmentEvent.objects.create(
            shipment=shipment,
            previous_status=shipment.status,
            new_status=shipment.status,
            event_source=ShipmentEventSource.MANUAL,
            carrier_verified=False,
            occurred_at=current_time,
            actor=db_actor,
            reason="Manual tracking assigned (unverified)",
        )
    except (IntegrityError, ValidationError) as exc:
        raise ShipmentError("AWB number is already assigned under this carrier.", code="duplicate_tracking_number") from exc
    return shipment


# Record Shipment Event
@transaction.atomic
def record_shipment_event(
    *,
    shipment_id,
    new_status: str,
    event_source: str,
    occurred_at: datetime,
    actor=None,
    provider_event_id: str = "",
    reason: str = "",
    location: str = "",
    metadata: dict | None = None,
    carrier_verified: bool = False,
    admin_mode: bool = False,
    require_actor: bool = True,
    now: datetime | None = None,
) -> tuple[Shipment, ShipmentEvent, bool, dict]:
    """Append a tracking event and advance Shipment state deterministically (fail-closed on delivery)."""
    sid = _uuid(shipment_id, "shipment_id")
    if new_status not in ShipmentStatus.values:
        raise ShipmentError("Invalid shipment status.", code="invalid_status")
    if event_source not in ShipmentEventSource.values:
        raise ShipmentError("Invalid event source.", code="invalid_event_source")
    if carrier_verified and event_source != ShipmentEventSource.CARRIER_API:
        raise ShipmentError("Only authenticated CARRIER_API events may set carrier_verified.", code="untrusted_evidence")
    # Fail closed on DELIVERED transitions: only authenticated CARRIER_API events
    # with carrier_verified=True can confirm customer delivery.
    if new_status == ShipmentStatus.DELIVERED and not (
        event_source == ShipmentEventSource.CARRIER_API and carrier_verified
    ):
        raise ShipmentError(
            "Customer delivery confirmation requires a trusted carrier-verified evidence source.",
            code="delivery_evidence_required",
        )
    if require_actor and actor is None:
        raise ShipmentError("Authorized actor is required.", code="authentication_required")
    prov_id = (provider_event_id or "").strip()
    if len(prov_id) > 128:
        raise ShipmentError("provider_event_id exceeds maximum length.", code="invalid_event_id")
    clean_reason = (reason or "").strip()[:255]
    clean_location = (location or "").strip()[:160]
    clean_meta = _sanitize_metadata(metadata)
    current_time = now or timezone.now()

    perm = PERM_SHIPMENT_CANCEL if new_status == ShipmentStatus.CANCELLED else PERM_SHIPMENT_TRACK
    db_actor, order, payment, suborder, shipment = _lock_shipment_hierarchy(
        sid, actor=actor, admin_mode=admin_mode, perm_code=perm,
    )

    if prov_id:
        existing_evt = ShipmentEvent.objects.filter(shipment=shipment, provider_event_id=prov_id).first()
        if existing_evt is not None:
            return shipment, existing_evt, False, _compute_suborder_fulfillment(suborder)

    cur = shipment.status
    if cur in TERMINAL_SHIPMENT_STATUSES:
        if new_status == cur:
            raise ShipmentError("Shipment is already in terminal state.", code="terminal_state")
        raise ShipmentError("Cannot transition out of a terminal shipment state.", code="terminal_state")

    if new_status == cur:
        evt = ShipmentEvent.objects.create(
            shipment=shipment,
            previous_status=cur,
            new_status=cur,
            event_source=event_source,
            provider_event_id=prov_id,
            carrier_verified=carrier_verified,
            occurred_at=occurred_at,
            actor=db_actor,
            reason=clean_reason,
            location=clean_location,
            metadata=clean_meta,
        )
        return shipment, evt, True, _compute_suborder_fulfillment(suborder)

    allowed = ALLOWED_TRANSITIONS.get(cur, frozenset())
    if new_status not in allowed:
        # Delayed event strictly behind current progression: log without regressing state.
        if (
            new_status != ShipmentStatus.CANCELLED
            and _STATUS_RANK[new_status] < _STATUS_RANK[cur]
            and cur not in PRE_DISPATCH_STATUSES
        ):
            delayed_meta = {**clean_meta, "ignored_delayed_status": new_status}
            evt = ShipmentEvent.objects.create(
                shipment=shipment,
                previous_status=cur,
                new_status=cur,
                event_source=event_source,
                provider_event_id=prov_id,
                carrier_verified=carrier_verified,
                occurred_at=occurred_at,
                actor=db_actor,
                reason=clean_reason or "Delayed event ignored (state preserved)",
                location=clean_location,
                metadata=delayed_meta,
            )
            return shipment, evt, True, _compute_suborder_fulfillment(suborder)
        raise ShipmentError(
            f"Invalid shipment transition from {cur} to {new_status}.",
            code="invalid_transition",
        )

    if new_status != ShipmentStatus.CANCELLED:
        _validate_fulfillment_eligibility_locked(order, payment, suborder)
    elif not clean_reason:
        raise ShipmentError("Cancellation reason is required.", code="reason_required")

    if new_status in (ShipmentStatus.READY_TO_SHIP, ShipmentStatus.PICKED_UP):
        _validate_dispatch_origin(suborder)
        if not shipment.items.exists():
            raise ShipmentError("A shipment with allocated items is required.", code="empty_items")
    if new_status == ShipmentStatus.PICKED_UP and not all(_normalize_tracking(shipment.carrier_code, shipment.awb_number)):
        raise ShipmentError("Tracking must be assigned before dispatch.", code="tracking_required")

    update_fields = ["status", "tracking_snapshot"]
    if carrier_verified:
        shipment.tracking_verified = True
        shipment.tracking_source = ShipmentEventSource.CARRIER_API
        update_fields.extend(["tracking_verified", "tracking_source"])
    shipment.status = new_status
    if new_status == ShipmentStatus.READY_TO_SHIP and shipment.ready_at is None:
        shipment.ready_at = current_time
        update_fields.append("ready_at")
    elif new_status == ShipmentStatus.PICKED_UP:
        if shipment.picked_up_at is None:
            shipment.picked_up_at = occurred_at
            update_fields.append("picked_up_at")
        if shipment.shipped_at is None:
            shipment.shipped_at = occurred_at
            update_fields.append("shipped_at")
    elif new_status == ShipmentStatus.DELIVERED and shipment.delivered_at is None:
        shipment.delivered_at = occurred_at
        update_fields.append("delivered_at")
    elif new_status == ShipmentStatus.RTO_INITIATED and shipment.rto_initiated_at is None:
        shipment.rto_initiated_at = occurred_at
        update_fields.append("rto_initiated_at")
    elif new_status == ShipmentStatus.RTO_DELIVERED and shipment.rto_delivered_at is None:
        shipment.rto_delivered_at = occurred_at
        update_fields.append("rto_delivered_at")
    elif new_status == ShipmentStatus.CANCELLED:
        shipment.cancelled_at = current_time
        shipment.cancellation_reason = clean_reason
        update_fields.extend(["cancelled_at", "cancellation_reason"])

    shipment.tracking_snapshot = {
        **(shipment.tracking_snapshot or {}),
        "last_status": new_status,
        "last_location": clean_location,
        "last_event_at": occurred_at.isoformat(),
        "carrier_verified": bool(shipment.tracking_verified or carrier_verified),
    }
    shipment.save(update_fields=update_fields)
    evt = ShipmentEvent.objects.create(
        shipment=shipment,
        previous_status=cur,
        new_status=new_status,
        event_source=event_source,
        provider_event_id=prov_id,
        carrier_verified=carrier_verified,
        occurred_at=occurred_at,
        actor=db_actor,
        reason=clean_reason,
        location=clean_location,
        metadata=clean_meta,
    )
    summary = _aggregate_locked(
        order, payment, suborder, actor=db_actor, reason=clean_reason or f"Shipment {new_status}", now=current_time,
    )
    return shipment, evt, True, summary


# Transition Shipment
def transition_shipment(
    *,
    shipment_id,
    target_status: str,
    actor,
    reason: str = "",
    location: str = "",
    event_source: str = ShipmentEventSource.INTERNAL,
    admin_mode: bool = False,
    now: datetime | None = None,
) -> tuple[Shipment, dict]:
    """Authorized shipment lifecycle transition helper."""
    ts = now or timezone.now()
    shipment, _, _, summary = record_shipment_event(
        shipment_id=shipment_id,
        new_status=target_status,
        event_source=event_source,
        occurred_at=ts,
        actor=actor,
        reason=reason,
        location=location,
        carrier_verified=False,
        admin_mode=admin_mode,
        now=ts,
    )
    return shipment, summary


# Mark Shipment Ready
def mark_shipment_ready(
    *,
    shipment_id,
    actor,
    admin_mode: bool = False,
    reason: str = "Packed and ready to ship",
    now: datetime | None = None,
) -> tuple[Shipment, dict]:
    return transition_shipment(
        shipment_id=shipment_id,
        target_status=ShipmentStatus.READY_TO_SHIP,
        actor=actor,
        reason=reason,
        event_source=ShipmentEventSource.INTERNAL,
        admin_mode=admin_mode,
        now=now,
    )


# Cancel Shipment
@transaction.atomic
def cancel_shipment(
    *,
    shipment_id,
    reason: str,
    actor,
    admin_mode: bool = False,
    now: datetime | None = None,
) -> tuple[Shipment, dict]:
    """Idempotently cancel a pre-dispatch shipment without mutating inventory or payment records."""
    if not isinstance(reason, str) or not reason.strip():
        raise ShipmentError("Cancellation reason is required.", code="reason_required")
    sid = _uuid(shipment_id, "shipment_id")
    _, _, _, suborder, shipment = _lock_shipment_hierarchy(
        sid,
        actor=actor,
        admin_mode=admin_mode,
        perm_code=PERM_SHIPMENT_CANCEL,
    )
    if shipment.status == ShipmentStatus.CANCELLED:
        return shipment, _compute_suborder_fulfillment(suborder)
    return transition_shipment(
        shipment_id=sid,
        target_status=ShipmentStatus.CANCELLED,
        actor=actor,
        reason=reason.strip(),
        event_source=ShipmentEventSource.INTERNAL,
        admin_mode=admin_mode,
        now=now,
    )


# Aggregate Suborder Fulfillment Status
@transaction.atomic
def aggregate_suborder_fulfillment_status(
    *,
    suborder_id,
    actor=None,
    reason: str = "Aggregated from shipments",
    now: datetime | None = None,
) -> dict:
    """Recompute and apply VendorSubOrder + parent Order fulfillment status safely."""
    sid = _uuid(suborder_id, "suborder_id")
    current_time = now or timezone.now()
    sub_ref = VendorSubOrder.objects.filter(pk=sid).values_list("order_id", flat=True).first()
    if sub_ref is None:
        raise ShipmentError("Vendor suborder not found.", code="not_found")
    order = Order.objects.select_for_update().get(pk=sub_ref, order_scope=OrderScope.MARKETPLACE)
    payment = Payment.objects.select_for_update().filter(order=order).first()
    suborder = VendorSubOrder.objects.select_for_update().get(pk=sid)
    return _aggregate_locked(order, payment, suborder, actor=actor, reason=reason, now=current_time)


# ---------------------------------------------------------------------------
# Scoped Read Services (Vendor OWNER, Customer, Unaffiliated Admin)
# ---------------------------------------------------------------------------


# Get Shipment
def get_shipment(*, actor, shipment_id, mode: str = "vendor") -> Shipment:
    sid = _uuid(shipment_id, "shipment_id")
    if mode == "admin":
        _require_admin_perm(actor, PERM_SHIPMENT_VIEW)
        shp = Shipment.objects.filter(pk=sid).select_related("suborder").first()
    elif mode == "vendor":
        _, membership = _require_vendor_owner(actor, require_active_vendor=False)
        shp = Shipment.objects.filter(pk=sid, suborder__vendor_id=membership.vendor_id).select_related("suborder").first()
    elif mode == "customer":
        customer = _require_customer(actor)
        shp = (
            Shipment.objects.filter(pk=sid, suborder__order__customer_id=customer.pk, suborder__order__order_scope=OrderScope.MARKETPLACE)
            .select_related("suborder")
            .first()
        )
    else:
        raise ShipmentError("Invalid access mode.", code="invalid_mode")
    if shp is None:
        raise ShipmentError("Shipment not found.", code="not_found")
    return shp


# Paginate
def _paginate(qs, page: int, page_size: int) -> dict:
    if type(page) is not int or page < 1 or type(page_size) is not int or not (1 <= page_size <= 50):
        raise ShipmentError("Invalid pagination parameters.", code="invalid_pagination")
    total = qs.count()
    offset = (page - 1) * page_size
    return {"count": total, "page": page, "page_size": page_size, "results": list(qs[offset : offset + page_size])}


# List Vendor Shipments
def list_vendor_shipments(*, actor, suborder_id=None, status: str | None = None, page: int = 1, page_size: int = 20) -> dict:
    _, membership = _require_vendor_owner(actor, require_active_vendor=False)
    qs = Shipment.objects.filter(suborder__vendor_id=membership.vendor_id)
    if suborder_id is not None:
        qs = qs.filter(suborder_id=_uuid(suborder_id, "suborder_id"))
    if status is not None:
        if status not in ShipmentStatus.values:
            raise ShipmentError("Invalid status filter.", code="invalid_status")
        qs = qs.filter(status=status)
    return _paginate(qs.order_by("-created_at", "-id"), page, page_size)


# List Customer Shipments
def list_customer_shipments(*, user, order_id=None, status: str | None = None, page: int = 1, page_size: int = 20) -> dict:
    customer = _require_customer(user)
    qs = Shipment.objects.filter(
        suborder__order__customer_id=customer.pk,
        suborder__order__order_scope=OrderScope.MARKETPLACE,
    )
    if order_id is not None:
        qs = qs.filter(suborder__order_id=_uuid(order_id, "order_id"))
    if status is not None:
        if status not in ShipmentStatus.values:
            raise ShipmentError("Invalid status filter.", code="invalid_status")
        qs = qs.filter(status=status)
    return _paginate(qs.order_by("-created_at", "-id"), page, page_size)


# List Admin Shipments
def list_admin_shipments(
    *,
    actor,
    vendor_id=None,
    suborder_id=None,
    order_id=None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    _require_admin_perm(actor, PERM_SHIPMENT_VIEW)
    qs = Shipment.objects.all()
    if vendor_id is not None:
        qs = qs.filter(suborder__vendor_id=_uuid(vendor_id, "vendor_id"))
    if suborder_id is not None:
        qs = qs.filter(suborder_id=_uuid(suborder_id, "suborder_id"))
    if order_id is not None:
        qs = qs.filter(suborder__order_id=_uuid(order_id, "order_id"))
    if status is not None:
        if status not in ShipmentStatus.values:
            raise ShipmentError("Invalid status filter.", code="invalid_status")
        qs = qs.filter(status=status)
    return _paginate(qs.order_by("-created_at", "-id"), page, page_size)


# Get Shipment Tracking History
def get_shipment_tracking_history(*, actor, shipment_id, mode: str = "vendor") -> list[dict]:
    shp = get_shipment(actor=actor, shipment_id=shipment_id, mode=mode)
    events = ShipmentEvent.objects.filter(shipment=shp).order_by("occurred_at", "recorded_at", "id")
    return [
        {
            "id": e.pk,
            "previous_status": e.previous_status,
            "new_status": e.new_status,
            "event_source": e.event_source,
            "carrier_verified": e.carrier_verified,
            "occurred_at": e.occurred_at,
            "recorded_at": e.recorded_at,
            "reason": e.reason,
            "location": e.location,
            "metadata": e.metadata,
        }
        for e in events
    ]
