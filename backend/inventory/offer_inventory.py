"""Vendor-offer & warehouse-scoped inventory and reservation services (MV-1F.8A).

Reuses existing ``Inventory``, ``StockMovement``, ``StockReservation``, and
mutation/reservation functions in ``inventory.services`` without duplicating
inventory models or ledger calculations.

Conservative temporary policy boundaries (pending final business approval):
- Marketplace inventory requires ``track_inventory=True``.
- Reservation creation requires an explicit ``warehouse_id`` (no auto-splitting).
- Aggregate offer availability is reported separately from single-warehouse
  fulfillable availability (never implies cross-warehouse single-shipment fulfillment).
- Historical reservation release and expiry remain permitted even after a vendor
  or warehouse becomes inactive.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from authorization.services import has_permission
from catalog.models import OfferReviewStatus as State, VendorOffer, VendorOfferEvent
from catalog.offer_services import _lock_vendor, _operational_offers
from vendors import activation_services as lifecycle
from vendors.models import MembershipRole, VendorMembership
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorValidationError,
    _require_active_owner,
    _require_eligible_user,
    get_current_vendor_membership,
)
from warehouses.models import Warehouse, WarehouseState

from . import services as inv_svc
from .models import Inventory, StockMovement, StockReservation

PERM_VIEW_OFFER_INVENTORY = "inventory.offer.view"
PERM_MANAGE_OFFER_INVENTORY = "inventory.offer.manage"
PERM_RESERVE_OFFER_STOCK = "inventory.offer.reserve"


# Offer Inventory DTO
@dataclass(frozen=True, slots=True)
class OfferInventoryDTO:
    id: UUID
    offer_id: UUID
    vendor_id: UUID
    warehouse_id: UUID
    product_id: UUID
    variant_id: UUID | None
    quantity: int
    reserved_quantity: int
    available_quantity: int
    low_stock_threshold: int
    track_inventory: bool
    is_active: bool
    stock_status: str


# Warehouse Stock DTO
@dataclass(frozen=True, slots=True)
class WarehouseStockDTO:
    inventory_id: UUID
    warehouse_id: UUID
    warehouse_state: str
    pickup: bool
    is_active: bool
    track_inventory: bool
    quantity: int
    reserved_quantity: int
    effective_reserved: int
    available_quantity: int
    is_eligible_for_reservation: bool
    can_fulfill_requested: bool


# Offer Availability DTO
@dataclass(frozen=True, slots=True)
class OfferAvailabilityDTO:
    offer_id: UUID
    requested_quantity: int
    warehouses: tuple[WarehouseStockDTO, ...]
    total_physical_quantity: int
    total_reserved_quantity: int
    total_available_quantity: int
    max_single_warehouse_available: int
    can_fulfill_from_single_warehouse: bool


# As UUID
def _as_uuid(value, name: str = "id") -> UUID:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (ValueError, TypeError) as exc:
        raise VendorValidationError(f"Invalid {name}.", code="INVALID_IDENTIFIER") from exc


# Authorize Inventory Actor
def _authorize_inventory_actor(*, actor, vendor_id: UUID, perm_code: str):
    """Allow active OWNER of the exact vendor, or unaffiliated admin with explicit permission."""
    member = get_current_vendor_membership(user=actor)
    if member is not None:
        if member.vendor_id != vendor_id:
            raise VendorNotFoundError("Offer inventory not found.", code="OFFER_NOT_FOUND")
        if member.role != MembershipRole.OWNER:
            raise VendorPermissionError("Active vendor owner required.", code="OWNER_REQUIRED")
        db_user, _ = _require_active_owner(actor=actor, vendor_id=vendor_id)
        return db_user, False
    db_actor = _require_eligible_user(actor)
    if VendorMembership.objects.filter(user_id=db_actor.pk, vendor_id=vendor_id).exists():
        raise VendorPermissionError("Conflicted membership cannot access offer inventory.", code="ACCESS_DENIED")
    if db_actor.is_superuser or not has_permission(db_actor, perm_code):
        raise VendorPermissionError("Actor lacks required offer inventory permission.", code="ACCESS_DENIED")
    return db_actor, True


# Resolve Offer And Vendor
def _resolve_offer_and_vendor(offer_id) -> tuple[VendorOffer, UUID]:
    oid = _as_uuid(offer_id, "offer_id")
    offer = _operational_offers().select_related("product", "variant").filter(pk=oid).first()
    if offer is None:
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
    return offer, offer.vendor_id


# Load Offer Inventory Locked
def _load_offer_inventory_locked(inventory_id, *, offer_id: UUID, vendor_id: UUID) -> Inventory:
    iid = _as_uuid(inventory_id, "inventory_id")
    inv = (
        Inventory.objects.select_for_update(of=("self",))
        .select_related("offer", "warehouse", "product", "variant")
        .filter(pk=iid, offer_id=offer_id, offer__vendor_id=vendor_id, warehouse__isnull=False)
        .first()
    )
    if inv is None:
        raise VendorNotFoundError("Offer inventory not found.", code="INVENTORY_NOT_FOUND")
    return inv


# To DTO
def _to_dto(inv: Inventory, *, vendor_id: UUID) -> OfferInventoryDTO:
    return OfferInventoryDTO(
        id=inv.pk,
        offer_id=inv.offer_id,
        vendor_id=vendor_id,
        warehouse_id=inv.warehouse_id,
        product_id=inv.product_id,
        variant_id=inv.variant_id,
        quantity=inv.quantity,
        reserved_quantity=inv.reserved_quantity,
        available_quantity=inv.available_quantity,
        low_stock_threshold=inv.low_stock_threshold,
        track_inventory=inv.track_inventory,
        is_active=inv.is_active,
        stock_status=inv.stock_status,
    )


# Check Offer Reservation Eligibility
def _check_offer_reservation_eligibility(offer: VendorOffer, warehouse: Warehouse, *, now: datetime) -> None:
    if warehouse.vendor_id != offer.vendor_id:
        raise VendorConflictError("Warehouse does not belong to offer vendor.", code="WAREHOUSE_VENDOR_MISMATCH")
    if warehouse.state != WarehouseState.ACTIVE or not warehouse.pickup:
        raise VendorConflictError("Warehouse must be ACTIVE and pickup-enabled.", code="WAREHOUSE_NOT_ELIGIBLE")
    latest_status = offer.reviews.order_by("-revision").values_list("status", flat=True).first()
    if latest_status != State.APPROVED:
        raise VendorConflictError("Offer must be APPROVED to reserve stock.", code="OFFER_NOT_APPROVED")
    if getattr(offer, "seller_event", None) == VendorOfferEvent.Action.DEACTIVATE:
        raise VendorConflictError("Offer is deactivated by seller.", code="OFFER_SELLER_DISABLED")
    if getattr(offer, "admin_event", None) == VendorOfferEvent.Action.SUSPEND:
        raise VendorConflictError("Offer is administratively suspended.", code="OFFER_ADMIN_SUSPENDED")
    if not lifecycle.can_vendor_sell(offer.vendor_id, as_of=now).can_sell:
        raise VendorConflictError("Vendor is not eligible to sell.", code="VENDOR_NOT_ELIGIBLE")


# Create Offer Inventory
def create_offer_inventory(
    *,
    actor,
    offer_id,
    warehouse_id,
    initial_quantity: int = 0,
    low_stock_threshold: int = 0,
    track_inventory: bool = True,
    is_active: bool = True,
    reason: str = "Initial offer warehouse stock",
) -> OfferInventoryDTO:
    """Create a tracked marketplace Inventory record scoped to (offer, warehouse)."""
    if track_inventory is not True:
        raise VendorValidationError(
            "Marketplace inventory must have track_inventory=True under current policy.",
            code="TRACKING_REQUIRED",
        )
    offer, vendor_id = _resolve_offer_and_vendor(offer_id)
    wid = _as_uuid(warehouse_id, "warehouse_id")
    try:
        with transaction.atomic():
            _lock_vendor(vendor_id)
            db_actor, _ = _authorize_inventory_actor(
                actor=actor, vendor_id=vendor_id, perm_code=PERM_MANAGE_OFFER_INVENTORY,
            )
            warehouse = Warehouse.objects.select_for_update().filter(pk=wid).first()
            if warehouse is None or warehouse.vendor_id != vendor_id:
                raise VendorNotFoundError("Warehouse not found.", code="WAREHOUSE_NOT_FOUND")
            if warehouse.state == WarehouseState.REJECTED:
                raise VendorConflictError("Cannot assign inventory to a rejected warehouse.", code="WAREHOUSE_REJECTED")
            if Inventory.objects.filter(offer_id=offer.pk, warehouse_id=wid).exists():
                raise VendorConflictError(
                    "Inventory already exists for this offer and warehouse.",
                    code="DUPLICATE_OFFER_INVENTORY",
                )
            qty = inv_svc._validate_non_negative_int(initial_quantity, "initial_quantity")
            threshold = inv_svc._validate_non_negative_int(low_stock_threshold, "low_stock_threshold")
            inv = Inventory(
                offer=offer,
                warehouse=warehouse,
                product_id=offer.product_id,
                variant_id=offer.variant_id,
                quantity=qty,
                reserved_quantity=0,
                low_stock_threshold=threshold,
                track_inventory=True,
                is_active=bool(is_active),
            )
            inv.full_clean()
            inv.save()
            if qty > 0:
                inv_svc._record_stock_movement(
                    inventory=inv,
                    movement_type=StockMovement.MovementType.INITIAL_STOCK,
                    quantity=qty,
                    previous_quantity=0,
                    new_quantity=qty,
                    reference_type="offer_inventory_init",
                    reference_id=str(offer.pk),
                    reason=reason,
                    changed_by=db_actor,
                )
            return _to_dto(inv, vendor_id=vendor_id)
    except ValidationError as exc:
        if isinstance(exc, VendorConflictError | VendorNotFoundError | VendorPermissionError | VendorValidationError):
            raise
        raise VendorValidationError(str(exc), code="INVALID_INVENTORY") from exc
    except IntegrityError as exc:
        raise VendorConflictError("Offer inventory could not be created.", code="INVENTORY_CONFLICT") from exc


# List Offer Inventory
def list_offer_inventory(*, actor, offer_id) -> tuple[OfferInventoryDTO, ...]:
    offer, vendor_id = _resolve_offer_and_vendor(offer_id)
    _authorize_inventory_actor(actor=actor, vendor_id=vendor_id, perm_code=PERM_VIEW_OFFER_INVENTORY)
    qs = Inventory.objects.filter(offer_id=offer.pk, warehouse__isnull=False).order_by("warehouse_id", "id")
    return tuple(_to_dto(row, vendor_id=vendor_id) for row in qs)


# Get Offer Inventory
def get_offer_inventory(*, actor, offer_id, inventory_id=None, warehouse_id=None) -> OfferInventoryDTO:
    offer, vendor_id = _resolve_offer_and_vendor(offer_id)
    _authorize_inventory_actor(actor=actor, vendor_id=vendor_id, perm_code=PERM_VIEW_OFFER_INVENTORY)
    qs = Inventory.objects.filter(offer_id=offer.pk, warehouse__isnull=False)
    if inventory_id is not None:
        qs = qs.filter(pk=_as_uuid(inventory_id, "inventory_id"))
    elif warehouse_id is not None:
        qs = qs.filter(warehouse_id=_as_uuid(warehouse_id, "warehouse_id"))
    else:
        raise VendorValidationError("Provide inventory_id or warehouse_id.", code="IDENTIFIER_REQUIRED")
    inv = qs.first()
    if inv is None:
        raise VendorNotFoundError("Offer inventory not found.", code="INVENTORY_NOT_FOUND")
    return _to_dto(inv, vendor_id=vendor_id)


# Update Offer Inventory Config
def update_offer_inventory_config(
    *,
    actor,
    offer_id,
    inventory_id,
    low_stock_threshold=None,
    track_inventory=None,
    is_active=None,
) -> OfferInventoryDTO:
    if track_inventory is False:
        raise VendorValidationError(
            "Marketplace inventory tracking cannot be disabled under current policy.",
            code="TRACKING_REQUIRED",
        )
    offer, vendor_id = _resolve_offer_and_vendor(offer_id)
    try:
        with transaction.atomic():
            _lock_vendor(vendor_id)
            _authorize_inventory_actor(actor=actor, vendor_id=vendor_id, perm_code=PERM_MANAGE_OFFER_INVENTORY)
            inv = _load_offer_inventory_locked(inventory_id, offer_id=offer.pk, vendor_id=vendor_id)
            updated = inv_svc.update_inventory_configuration(
                inventory=inv.pk,
                low_stock_threshold=low_stock_threshold,
                track_inventory=track_inventory,
                is_active=is_active,
                allow_marketplace=True,
            )
            return _to_dto(updated, vendor_id=vendor_id)
    except inv_svc.InventoryError as exc:
        raise VendorValidationError(str(exc), code="INVALID_INVENTORY_UPDATE") from exc


# Mutate Offer Stock
def _mutate_offer_stock(fn, *, actor, offer_id, inventory_id, **kwargs) -> tuple[OfferInventoryDTO, StockMovement]:
    offer, vendor_id = _resolve_offer_and_vendor(offer_id)
    try:
        with transaction.atomic():
            _lock_vendor(vendor_id)
            db_actor, _ = _authorize_inventory_actor(
                actor=actor, vendor_id=vendor_id, perm_code=PERM_MANAGE_OFFER_INVENTORY,
            )
            inv = _load_offer_inventory_locked(inventory_id, offer_id=offer.pk, vendor_id=vendor_id)
            updated_inv, movement = fn(inventory=inv.pk, changed_by=db_actor, allow_marketplace=True, **kwargs)
            return _to_dto(updated_inv, vendor_id=vendor_id), movement
    except inv_svc.InsufficientStockError as exc:
        raise VendorConflictError(str(exc), code="INSUFFICIENT_STOCK") from exc
    except inv_svc.InventoryError as exc:
        raise VendorValidationError(str(exc), code="INVALID_STOCK_MUTATION") from exc


# Add Offer Stock
def add_offer_stock(*, actor, offer_id, inventory_id, quantity: int, reference_type="", reference_id="", reason=""):
    return _mutate_offer_stock(
        inv_svc.add_stock,
        actor=actor, offer_id=offer_id, inventory_id=inventory_id,
        quantity=quantity, reference_type=reference_type, reference_id=reference_id, reason=reason,
    )


# Remove Offer Stock
def remove_offer_stock(*, actor, offer_id, inventory_id, quantity: int, reference_type="", reference_id="", reason=""):
    return _mutate_offer_stock(
        inv_svc.remove_stock,
        actor=actor, offer_id=offer_id, inventory_id=inventory_id,
        quantity=quantity, reference_type=reference_type, reference_id=reference_id, reason=reason,
    )


# Adjust Offer Stock
def adjust_offer_stock(*, actor, offer_id, inventory_id, new_quantity: int, reason: str, reference_type="", reference_id=""):
    return _mutate_offer_stock(
        inv_svc.adjust_stock,
        actor=actor, offer_id=offer_id, inventory_id=inventory_id,
        new_quantity=new_quantity, reason=reason, reference_type=reference_type, reference_id=reference_id,
    )


# Record Offer Damaged Stock
def record_offer_damaged_stock(*, actor, offer_id, inventory_id, quantity: int, reason: str, reference_type="", reference_id=""):
    return _mutate_offer_stock(
        inv_svc.record_damaged_stock,
        actor=actor, offer_id=offer_id, inventory_id=inventory_id,
        quantity=quantity, reason=reason, reference_type=reference_type, reference_id=reference_id,
    )


# Get Bulk Offer Availability
def get_bulk_offer_availability(
    *,
    offer_ids,
    requested_quantity: int = 1,
    now: datetime | None = None,
) -> dict[UUID, OfferAvailabilityDTO]:
    """Batched read-only offer availability (O(1) queries; never mixes legacy or other vendors)."""
    req_qty = inv_svc._validate_positive_int(requested_quantity, "requested_quantity")
    ids = list(dict.fromkeys(_as_uuid(oid, "offer_id") for oid in offer_ids))
    if not ids:
        return {}
    current_time = now or timezone.now()

    rows = list(
        Inventory.objects.filter(offer_id__in=ids, warehouse__isnull=False)
        .select_related("warehouse")
        .order_by("offer_id", "warehouse_id", "id")
    )
    inv_ids = [r.pk for r in rows]
    expired_by_inv: dict[UUID, int] = {}
    if inv_ids:
        for inv_id, total in (
            StockReservation.objects.filter(
                inventory_id__in=inv_ids,
                status=StockReservation.Status.ACTIVE,
                expires_at__lte=current_time,
            )
            .values("inventory_id")
            .annotate(total=Sum("quantity"))
            .values_list("inventory_id", "total")
        ):
            expired_by_inv[inv_id] = total or 0

    by_offer: dict[UUID, list[WarehouseStockDTO]] = {oid: [] for oid in ids}
    for inv in rows:
        wh = inv.warehouse
        eff_res = max(0, inv.reserved_quantity - expired_by_inv.get(inv.pk, 0))
        eff_avail = max(0, inv.quantity - eff_res)
        eligible = bool(
            inv.is_active
            and inv.track_inventory
            and wh.state == WarehouseState.ACTIVE
            and wh.pickup
        )
        by_offer[inv.offer_id].append(
            WarehouseStockDTO(
                inventory_id=inv.pk,
                warehouse_id=wh.pk,
                warehouse_state=wh.state,
                pickup=wh.pickup,
                is_active=inv.is_active,
                track_inventory=inv.track_inventory,
                quantity=inv.quantity,
                reserved_quantity=inv.reserved_quantity,
                effective_reserved=eff_res,
                available_quantity=eff_avail,
                is_eligible_for_reservation=eligible,
                can_fulfill_requested=eligible and eff_avail >= req_qty,
            )
        )

    result: dict[UUID, OfferAvailabilityDTO] = {}
    for oid in ids:
        wh_list = by_offer[oid]
        eligible_rows = [w for w in wh_list if w.is_eligible_for_reservation]
        total_phys = sum(w.quantity for w in eligible_rows)
        total_res = sum(w.effective_reserved for w in eligible_rows)
        total_avail = sum(w.available_quantity for w in eligible_rows)
        max_single = max((w.available_quantity for w in eligible_rows), default=0)
        result[oid] = OfferAvailabilityDTO(
            offer_id=oid,
            requested_quantity=req_qty,
            warehouses=tuple(wh_list),
            total_physical_quantity=total_phys,
            total_reserved_quantity=total_res,
            total_available_quantity=total_avail,
            max_single_warehouse_available=max_single,
            can_fulfill_from_single_warehouse=max_single >= req_qty,
        )
    return result


# Read-Only Offer & Warehouse Stock Availability
def resolve_offer_availability(
    *,
    offer_id,
    requested_quantity: int = 1,
    warehouse_id=None,
    now: datetime | None = None,
) -> OfferAvailabilityDTO:
    """Resolve availability strictly for one VendorOffer (optionally filtered to one warehouse)."""
    oid = _as_uuid(offer_id, "offer_id")
    dto = get_bulk_offer_availability(offer_ids=[oid], requested_quantity=requested_quantity, now=now)[oid]
    if warehouse_id is None:
        return dto
    wid = _as_uuid(warehouse_id, "warehouse_id")
    filtered = tuple(w for w in dto.warehouses if w.warehouse_id == wid)
    eligible = [w for w in filtered if w.is_eligible_for_reservation]
    max_single = max((w.available_quantity for w in eligible), default=0)
    return OfferAvailabilityDTO(
        offer_id=oid,
        requested_quantity=dto.requested_quantity,
        warehouses=filtered,
        total_physical_quantity=sum(w.quantity for w in eligible),
        total_reserved_quantity=sum(w.effective_reserved for w in eligible),
        total_available_quantity=sum(w.available_quantity for w in eligible),
        max_single_warehouse_available=max_single,
        can_fulfill_from_single_warehouse=max_single >= dto.requested_quantity,
    )


# Reserve Offer Stock
def reserve_offer_stock(
    *,
    actor,
    offer_id,
    warehouse_id,
    quantity: int,
    reference_type: str,
    reference_id: str,
    expires_at: datetime | None = None,
    ttl_seconds: int | None = None,
    idempotency_key: str | None = None,
    now: datetime | None = None,
) -> StockReservation:
    """Reserve stock strictly against an explicit (VendorOffer, Warehouse) pair."""
    current_time = now or timezone.now()
    offer, vendor_id = _resolve_offer_and_vendor(offer_id)
    wid = _as_uuid(warehouse_id, "warehouse_id")
    try:
        with transaction.atomic():
            _lock_vendor(vendor_id)
            _authorize_inventory_actor(actor=actor, vendor_id=vendor_id, perm_code=PERM_RESERVE_OFFER_STOCK)
            warehouse = Warehouse.objects.select_for_update().filter(pk=wid).first()
            if warehouse is None or warehouse.vendor_id != vendor_id:
                raise VendorNotFoundError("Warehouse not found.", code="WAREHOUSE_NOT_FOUND")
            _check_offer_reservation_eligibility(offer, warehouse, now=current_time)
            inv = (
                Inventory.objects.select_for_update(of=("self",))
                .filter(offer_id=offer.pk, warehouse_id=wid)
                .first()
            )
            if inv is None:
                raise VendorNotFoundError("Offer inventory not found for warehouse.", code="INVENTORY_NOT_FOUND")
            if not inv.track_inventory:
                raise VendorConflictError(
                    "Marketplace reservations require tracked inventory.",
                    code="TRACKING_REQUIRED",
                )
            return inv_svc.reserve_stock(
                inventory=inv.pk,
                quantity=quantity,
                reference_type=reference_type,
                reference_id=reference_id,
                expires_at=expires_at,
                ttl_seconds=ttl_seconds,
                idempotency_key=idempotency_key,
                now=current_time,
                allow_marketplace=True,
            )
    except inv_svc.InsufficientStockError as exc:
        raise VendorConflictError(str(exc), code="INSUFFICIENT_STOCK") from exc
    except inv_svc.InvalidReservationStateError as exc:
        raise VendorConflictError(str(exc), code="INVALID_RESERVATION_STATE") from exc
    except inv_svc.InventoryError as exc:
        raise VendorValidationError(str(exc), code="INVALID_RESERVATION") from exc


# Get Offer Reservation With Perm
def _get_offer_reservation_with_perm(*, actor, offer_id, reservation_id, perm_code: str) -> StockReservation:
    offer, vendor_id = _resolve_offer_and_vendor(offer_id)
    _authorize_inventory_actor(actor=actor, vendor_id=vendor_id, perm_code=perm_code)
    rid = _as_uuid(reservation_id, "reservation_id")
    res = (
        StockReservation.objects.select_related("inventory")
        .filter(pk=rid, inventory__offer_id=offer.pk, inventory__warehouse__isnull=False)
        .first()
    )
    if res is None:
        raise VendorNotFoundError("Reservation not found.", code="RESERVATION_NOT_FOUND")
    return res


# Get Offer Reservation
def get_offer_reservation(*, actor, offer_id, reservation_id) -> StockReservation:
    return _get_offer_reservation_with_perm(
        actor=actor, offer_id=offer_id, reservation_id=reservation_id, perm_code=PERM_VIEW_OFFER_INVENTORY,
    )


# Release Offer Reservation
def release_offer_reservation(*, actor, offer_id, reservation_id) -> StockReservation:
    """Release an existing reservation (allowed even if vendor/warehouse became inactive)."""
    res = _get_offer_reservation_with_perm(
        actor=actor, offer_id=offer_id, reservation_id=reservation_id, perm_code=PERM_RESERVE_OFFER_STOCK,
    )
    try:
        return inv_svc.release_reservation(reservation=res.pk)
    except inv_svc.InventoryError as exc:
        raise VendorConflictError(str(exc), code="INVALID_RESERVATION_STATE") from exc


# Consume Offer Reservation
def consume_offer_reservation(*, actor, offer_id, reservation_id) -> StockReservation:
    """Consume an active reservation into ORDER_FULFILLMENT stock movement."""
    offer, vendor_id = _resolve_offer_and_vendor(offer_id)
    db_actor, _ = _authorize_inventory_actor(
        actor=actor, vendor_id=vendor_id, perm_code=PERM_RESERVE_OFFER_STOCK,
    )
    res = (
        StockReservation.objects.select_related("inventory")
        .filter(pk=_as_uuid(reservation_id, "reservation_id"), inventory__offer_id=offer.pk)
        .first()
    )
    if res is None:
        raise VendorNotFoundError("Reservation not found.", code="RESERVATION_NOT_FOUND")
    try:
        return inv_svc.consume_reservation(reservation=res.pk, changed_by=db_actor)
    except inv_svc.InventoryError as exc:
        raise VendorConflictError(str(exc), code="INVALID_RESERVATION_STATE") from exc


# Expire Offer Reservation
def expire_offer_reservation(*, actor, offer_id, reservation_id, now: datetime | None = None) -> StockReservation:
    """Expire a due reservation (allowed even if vendor/warehouse became inactive)."""
    res = _get_offer_reservation_with_perm(
        actor=actor, offer_id=offer_id, reservation_id=reservation_id, perm_code=PERM_RESERVE_OFFER_STOCK,
    )
    try:
        return inv_svc.expire_reservation(reservation=res.pk, now=now)
    except inv_svc.InventoryError as exc:
        raise VendorConflictError(str(exc), code="INVALID_RESERVATION_STATE") from exc
