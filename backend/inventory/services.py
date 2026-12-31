"""Transaction-safe service layer for the inventory module.

All stock counters, physical stock movements, and reservation lifecycle
transitions pass through this module using row-level database locking and
strict lock ordering:

    Product (when creating inventory) -> Inventory (ordered by pk) -> StockReservation (ordered by pk)
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from catalog.models import Product, ProductVariant
from catalog.services import (
    load_category_visibility_map,
    validate_catalog_item_visibility,
)
from inventory.models import Inventory, StockMovement, StockReservation


DEFAULT_RESERVATION_TTL_MINUTES = 15

INBOUND_MOVEMENT_TYPES = frozenset(
    {
        StockMovement.MovementType.STOCK_IN,
        StockMovement.MovementType.RETURN,
    }
)

OUTBOUND_MOVEMENT_TYPES = frozenset(
    {
        StockMovement.MovementType.STOCK_OUT,
        StockMovement.MovementType.DAMAGE,
        StockMovement.MovementType.ORDER_FULFILLMENT,
    }
)


# Domain Exceptions


# Inventory Error
class InventoryError(ValidationError):
    """Base domain exception for inventory errors."""


# Inventory Not Found Error
class InventoryNotFoundError(InventoryError):
    """Raised when a requested inventory record or reservation cannot be found."""


# Duplicate Inventory Error
class DuplicateInventoryError(InventoryError):
    """Raised when creating a duplicate product-level or variant-level inventory record."""


# Insufficient Stock Error
class InsufficientStockError(InventoryError):
    """Raised when available or physical stock is insufficient for an operation."""


# Invalid Inventory Input Error
class InvalidInventoryInputError(InventoryError):
    """Raised when caller inputs violate inventory rules or constraints."""


# Invalid Reservation State Error
class InvalidReservationStateError(InventoryError):
    """Raised on an invalid stock reservation lifecycle state transition."""


# Internal Helpers


# Extract ID
def _extract_id(obj_or_id, name: str = "id") -> UUID:
    """Extract and validate a UUID primary key from a model instance or UUID string."""
    raw = obj_or_id.pk if hasattr(obj_or_id, "pk") else obj_or_id
    if raw is None or raw == "":
        raise InvalidInventoryInputError(f"{name} is required.")
    if isinstance(raw, UUID):
        return raw
    try:
        return UUID(str(raw))
    except (ValueError, TypeError) as exc:
        raise InvalidInventoryInputError(f"Invalid UUID for {name}.") from exc


# Validate Non Negative Int
def _validate_non_negative_int(value, field_name: str) -> int:
    """Ensure value is a non-boolean integer >= 0."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidInventoryInputError(f"{field_name} must be an integer.")
    if value < 0:
        raise InvalidInventoryInputError(f"{field_name} cannot be negative.")
    return value


# Validate Positive Int
def _validate_positive_int(value, field_name: str) -> int:
    """Ensure value is a non-boolean integer > 0."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidInventoryInputError(f"{field_name} must be an integer.")
    if value <= 0:
        raise InvalidInventoryInputError(f"{field_name} must be greater than zero.")
    return value


def _normalize_text(value: str | None) -> str:
    """Strip surrounding whitespace from optional text inputs."""
    return (value or "").strip()


# Validate Catalog Visibility
def _validate_catalog_visibility(
    product: Product,
    variant: ProductVariant | None = None,
    *,
    category_map: dict[UUID, tuple[bool, UUID | None]] | None = None,
) -> tuple[bool, str | None]:
    """Validate catalog visibility via shared Catalog service while preserving domain errors."""
    if variant is not None and variant.product_id != product.pk:
        raise InvalidInventoryInputError(
            "Selected variant does not belong to the specified product."
        )
    return validate_catalog_item_visibility(
        product,
        variant,
        category_map=category_map,
    )


# Evaluate Inventory Availability
def _evaluate_inventory_availability(
    *,
    inventory: Inventory | None,
    product_id: UUID,
    variant_id: UUID | None,
    effective_reserved: int,
    effective_available: int,
    catalog_visible: bool,
    inactive_reason: str | None,
    requested_quantity: int,
) -> dict:
    """Authoritative stock status and fulfillment availability calculation."""
    if inventory is None:
        return {
            "inventory_id": None,
            "product_id": product_id,
            "variant_id": variant_id,
            "is_active": False,
            "catalog_active": catalog_visible,
            "track_inventory": False,
            "quantity": 0,
            "reserved_quantity": 0,
            "available_quantity": 0,
            "low_stock_threshold": 0,
            "stock_status": Inventory.StockStatus.INACTIVE,
            "is_in_stock": False,
            "is_out_of_stock": False,
            "is_low_stock": False,
            "is_available": False,
            "requested_quantity": requested_quantity,
            "can_fulfill": False,
            "inactive_reason": (
                inactive_reason
                if not catalog_visible and inactive_reason
                else "Inventory is not configured for this item."
            ),
        }

    effective_inactive_reason = inactive_reason
    if not inventory.is_active and effective_inactive_reason is None:
        effective_inactive_reason = "Inventory record is inactive."

    if not inventory.is_active or not catalog_visible:
        stock_status = Inventory.StockStatus.INACTIVE
        is_in_stock = False
        is_out_of_stock = False
        is_low_stock = False
        is_available = False
        can_fulfill = False
    elif not inventory.track_inventory:
        stock_status = Inventory.StockStatus.UNTRACKED
        is_in_stock = True
        is_out_of_stock = False
        is_low_stock = False
        is_available = True
        can_fulfill = True
    else:
        is_out_of_stock = effective_available == 0
        is_low_stock = (
            inventory.low_stock_threshold > 0
            and 0 < effective_available <= inventory.low_stock_threshold
        )
        is_in_stock = effective_available > 0
        is_available = is_in_stock
        can_fulfill = effective_available >= requested_quantity
        if is_out_of_stock:
            stock_status = Inventory.StockStatus.OUT_OF_STOCK
        elif is_low_stock:
            stock_status = Inventory.StockStatus.LOW_STOCK
        else:
            stock_status = Inventory.StockStatus.IN_STOCK

    return {
        "inventory_id": inventory.pk,
        "product_id": inventory.product_id,
        "variant_id": inventory.variant_id,
        "is_active": inventory.is_active,
        "catalog_active": catalog_visible,
        "track_inventory": inventory.track_inventory,
        "quantity": inventory.quantity,
        "reserved_quantity": effective_reserved,
        "available_quantity": effective_available,
        "low_stock_threshold": inventory.low_stock_threshold,
        "stock_status": stock_status,
        "is_in_stock": is_in_stock,
        "is_out_of_stock": is_out_of_stock,
        "is_low_stock": is_low_stock,
        "is_available": is_available,
        "requested_quantity": requested_quantity,
        "can_fulfill": can_fulfill,
        "inactive_reason": effective_inactive_reason,
    }


# Lock Inventory
def _lock_inventory(inventory_or_id, *, allow_marketplace: bool = False) -> Inventory:
    """Lock only the Inventory row with SELECT FOR UPDATE OF self.

    Uses ``of=("self",)`` because ``select_related("product__brand", "variant")``
    produces SQL LEFT OUTER JOINs that PostgreSQL forbids under bare ``FOR UPDATE``.
    Legacy callers keep ``allow_marketplace=False`` so marketplace inventory rows
    cannot be mutated by direct ID through single-vendor services or APIs.
    """
    inventory_id = _extract_id(inventory_or_id, "inventory")
    qs = Inventory.objects.select_for_update(of=("self",)).select_related(
        "product", "product__brand", "product__category", "variant"
    )
    if not allow_marketplace:
        qs = qs.filter(offer__isnull=True, warehouse__isnull=True)
    try:
        return qs.get(pk=inventory_id)
    except Inventory.DoesNotExist as exc:
        raise InventoryNotFoundError("Inventory record not found.") from exc


# Lock Inventory By Target
def _lock_inventory_by_target(product, variant=None) -> Inventory:
    """Lock a legacy Inventory row strictly matching product and optional variant without parent fallback."""
    product_id = _extract_id(product, "product")
    qs = Inventory.objects.select_for_update(of=("self",)).select_related(
        "product", "product__brand", "product__category", "variant"
    ).filter(offer__isnull=True, warehouse__isnull=True)
    if variant is not None:
        variant_id = _extract_id(variant, "variant")
        qs = qs.filter(product_id=product_id, variant_id=variant_id)
    else:
        qs = qs.filter(product_id=product_id, variant__isnull=True)

    inventory = qs.first()
    if inventory is None:
        raise InventoryNotFoundError("Inventory record not found for target product/variant.")
    return inventory


# Lock Reservation With Inventory
def _lock_reservation_with_inventory(reservation_or_id) -> tuple[Inventory, StockReservation]:
    """Lock Inventory first and then StockReservation to preserve strict lock hierarchy."""
    reservation_id = _extract_id(reservation_or_id, "reservation")
    ref = (
        StockReservation.objects.filter(pk=reservation_id)
        .values("id", "inventory_id")
        .first()
    )
    if ref is None:
        raise InventoryNotFoundError("Stock reservation not found.")

    locked_inventory = _lock_inventory(ref["inventory_id"], allow_marketplace=True)
    try:
        locked_reservation = StockReservation.objects.select_for_update(of=("self",)).get(
            pk=reservation_id,
            inventory_id=locked_inventory.pk,
        )
    except StockReservation.DoesNotExist as exc:
        raise InventoryNotFoundError("Stock reservation not found.") from exc

    return locked_inventory, locked_reservation


# Expire Due Reservations Locked
def _expire_due_reservations_locked(
    locked_inventory: Inventory,
    *,
    now: datetime | None = None,
) -> list[StockReservation]:
    """Expire all due ACTIVE reservations for an already-locked Inventory row.

    Does not generate StockMovement records because reservation expiration
    only frees reserved holds without altering physical stock quantity.
    """
    current_time = now or timezone.now()
    due_reservations = list(
        StockReservation.objects.select_for_update(of=("self",))
        .filter(
            inventory=locked_inventory,
            status=StockReservation.Status.ACTIVE,
            expires_at__lte=current_time,
        )
        .order_by("pk")
    )
    if not due_reservations:
        return []

    released_qty = sum(res.quantity for res in due_reservations)
    if released_qty > locked_inventory.reserved_quantity:
        raise InvalidReservationStateError(
            "Inventory reserved quantity is inconsistent with active due reservations."
        )

    due_ids = [res.pk for res in due_reservations]

    StockReservation.objects.filter(pk__in=due_ids).update(
        status=StockReservation.Status.EXPIRED,
        updated_at=current_time,
    )
    for res in due_reservations:
        res.status = StockReservation.Status.EXPIRED
        res.updated_at = current_time

    locked_inventory.reserved_quantity -= released_qty
    locked_inventory.save(update_fields=["reserved_quantity", "updated_at"])
    return due_reservations


# Record Stock Movement
def _record_stock_movement(
    *,
    inventory: Inventory,
    movement_type: str,
    quantity: int,
    previous_quantity: int,
    new_quantity: int,
    reference_type: str = "",
    reference_id: str = "",
    reason: str = "",
    changed_by=None,
) -> StockMovement:
    """Validate and insert an append-only StockMovement ledger entry."""
    movement = StockMovement(
        inventory=inventory,
        movement_type=movement_type,
        quantity=quantity,
        previous_quantity=previous_quantity,
        new_quantity=new_quantity,
        reference_type=_normalize_text(reference_type),
        reference_id=_normalize_text(reference_id),
        reason=_normalize_text(reason),
        changed_by=changed_by if getattr(changed_by, "pk", None) else None,
    )
    movement.full_clean()
    movement.save()
    return movement


# Inventory Configuration & Lookup Services


# Create Inventory
@transaction.atomic
def create_inventory(
    *,
    product,
    variant=None,
    initial_quantity: int = 0,
    low_stock_threshold: int = 0,
    track_inventory: bool = True,
    is_active: bool = True,
    reason: str = "Initial stock configuration",
    reference_type: str = "INITIAL_SETUP",
    reference_id: str = "",
    changed_by=None,
) -> Inventory:
    """Create a product-level or variant-level inventory record transactionally.

    If ``initial_quantity > 0``, records an ``INITIAL_STOCK`` movement inside
    the same transaction.
    """
    qty = _validate_non_negative_int(initial_quantity, "initial_quantity")
    threshold = _validate_non_negative_int(low_stock_threshold, "low_stock_threshold")

    product_id = _extract_id(product, "product")
    try:
        locked_product = Product.objects.select_for_update(of=("self",)).get(pk=product_id)
    except Product.DoesNotExist as exc:
        raise InventoryNotFoundError("Product not found.") from exc

    resolved_variant = None
    if variant is not None:
        variant_id = _extract_id(variant, "variant")
        try:
            resolved_variant = ProductVariant.objects.get(pk=variant_id)
        except ProductVariant.DoesNotExist as exc:
            raise InventoryNotFoundError("Product variant not found.") from exc

        if resolved_variant.product_id != locked_product.pk:
            raise InvalidInventoryInputError(
                "Variant must belong to the specified product."
            )

    existing_qs = Inventory.objects.filter(product=locked_product, offer__isnull=True, warehouse__isnull=True)
    if resolved_variant is not None:
        existing_qs = existing_qs.filter(variant=resolved_variant)
    else:
        existing_qs = existing_qs.filter(variant__isnull=True)

    if existing_qs.exists():
        raise DuplicateInventoryError(
            "An inventory record already exists for this product/variant target."
        )

    inventory = Inventory(
        product=locked_product,
        variant=resolved_variant,
        quantity=qty,
        reserved_quantity=0,
        low_stock_threshold=threshold,
        track_inventory=bool(track_inventory),
        is_active=bool(is_active),
    )
    inventory.full_clean()

    try:
        with transaction.atomic():
            inventory.save()
    except IntegrityError as exc:
        raise DuplicateInventoryError(
            "An inventory record already exists for this product/variant target."
        ) from exc

    if qty > 0:
        _record_stock_movement(
            inventory=inventory,
            movement_type=StockMovement.MovementType.INITIAL_STOCK,
            quantity=qty,
            previous_quantity=0,
            new_quantity=qty,
            reference_type=reference_type,
            reference_id=reference_id,
            reason=reason or "Initial stock configuration",
            changed_by=changed_by,
        )

    return inventory


# Resolve Inventory
def resolve_inventory(*, product, variant=None, active_only: bool = False) -> Inventory:
    """Resolve exact product-level or variant-level inventory without parent fallback."""
    product_id = _extract_id(product, "product")
    qs = Inventory.objects.filter(offer__isnull=True, warehouse__isnull=True).select_related(
        "product", "product__brand", "product__category", "variant"
    )
    if variant is not None:
        variant_id = _extract_id(variant, "variant")
        qs = qs.filter(product_id=product_id, variant_id=variant_id)
    else:
        qs = qs.filter(product_id=product_id, variant__isnull=True)

    if active_only:
        qs = qs.filter(is_active=True)

    inventory = qs.first()
    if inventory is None:
        raise InventoryNotFoundError(
            "Inventory record not found for the requested product/variant."
        )
    return inventory


# Get Stock Availability
def get_stock_availability(
    *,
    product,
    variant=None,
    requested_quantity: int = 1,
    now: datetime | None = None,
) -> dict:
    """Read-only availability lookup accounting for active catalog flags and unexpired holds.

    Does not perform any DB writes, making it safe for public GET endpoints.
    Never falls back to parent product inventory when ``variant`` is supplied.
    """
    req_qty = _validate_positive_int(requested_quantity, "requested_quantity")
    inventory = resolve_inventory(product=product, variant=variant, active_only=False)
    current_time = now or timezone.now()

    expired_sum = (
        StockReservation.objects.filter(
            inventory=inventory,
            status=StockReservation.Status.ACTIVE,
            expires_at__lte=current_time,
        ).aggregate(total=Sum("quantity"))["total"]
        or 0
    )

    effective_reserved = max(0, inventory.reserved_quantity - expired_sum)
    effective_available = max(0, inventory.quantity - effective_reserved)

    catalog_visible, inactive_reason = _validate_catalog_visibility(
        inventory.product, inventory.variant
    )
    return _evaluate_inventory_availability(
        inventory=inventory,
        product_id=inventory.product_id,
        variant_id=inventory.variant_id,
        effective_reserved=effective_reserved,
        effective_available=effective_available,
        catalog_visible=catalog_visible,
        inactive_reason=inactive_reason,
        requested_quantity=req_qty,
    )


# Get Bulk Stock Availability
def get_bulk_stock_availability(
    *,
    targets: list[dict],
    category_map: dict[UUID, tuple[bool, UUID | None]] | None = None,
    now: datetime | None = None,
) -> dict[tuple[UUID, UUID | None], dict]:
    """Read-only batched availability lookup across multiple products and variants.

    Reuses the exact availability calculation and expired-reservation semantics of
    ``get_stock_availability()`` in O(1) Inventory/StockReservation queries, without
    mutating database rows or reserving stock. Missing inventory records yield
    an inactive unconfigured availability entry (``inventory_id=None``) rather
    than raising ``InventoryNotFoundError``.
    """
    if not targets:
        return {}

    current_time = now or timezone.now()
    normalized_targets: list[tuple[UUID, UUID | None, Product | None, ProductVariant | None, int]] = []
    missing_product_ids: set[UUID] = set()
    missing_variant_ids: set[UUID] = set()
    simple_product_ids: set[UUID] = set()
    variant_ids: set[UUID] = set()

    for entry in targets:
        product_ref = entry["product"]
        variant_ref = entry.get("variant")
        req_qty = _validate_positive_int(
            entry.get("requested_quantity", 1),
            "requested_quantity",
        )
        product_id = _extract_id(product_ref, "product")
        variant_id = _extract_id(variant_ref, "variant") if variant_ref is not None else None

        product_obj = product_ref if isinstance(product_ref, Product) else None
        variant_obj = variant_ref if isinstance(variant_ref, ProductVariant) else None
        if product_obj is None:
            missing_product_ids.add(product_id)
        if variant_id is not None and variant_obj is None:
            missing_variant_ids.add(variant_id)

        if variant_id is None:
            simple_product_ids.add(product_id)
        else:
            variant_ids.add(variant_id)

        normalized_targets.append(
            (product_id, variant_id, product_obj, variant_obj, req_qty)
        )

    loaded_products = (
        Product.objects.select_related("brand", "category").in_bulk(missing_product_ids)
        if missing_product_ids
        else {}
    )
    loaded_variants = (
        ProductVariant.objects.in_bulk(missing_variant_ids)
        if missing_variant_ids
        else {}
    )
    resolved_category_map = (
        category_map if category_map is not None else load_category_visibility_map()
    )

    query_filter = Q()
    if simple_product_ids:
        query_filter |= Q(product_id__in=simple_product_ids, variant__isnull=True)
    if variant_ids:
        query_filter |= Q(variant_id__in=variant_ids)

    inv_qs = (
        Inventory.objects.filter(query_filter, offer__isnull=True, warehouse__isnull=True)
        if query_filter
        else Inventory.objects.none()
    )
    matched_invs: dict[tuple[UUID, UUID | None], Inventory] = {}
    target_keys = {(pid, vid) for pid, vid, _, _, _ in normalized_targets}
    for inv in inv_qs:
        key = (inv.product_id, inv.variant_id)
        if key in target_keys and (inv.variant_id is None or inv.variant_id in variant_ids):
            matched_invs[key] = inv

    inv_ids = [inv.pk for inv in matched_invs.values()]
    expired_map: dict[UUID, int] = {}
    if inv_ids:
        rows = (
            StockReservation.objects.filter(
                inventory_id__in=inv_ids,
                status=StockReservation.Status.ACTIVE,
                expires_at__lte=current_time,
            )
            .values("inventory_id")
            .annotate(expired_total=Sum("quantity"))
        )
        for row in rows:
            expired_map[row["inventory_id"]] = int(row["expired_total"] or 0)

    results: dict[tuple[UUID, UUID | None], dict] = {}
    for product_id, variant_id, product_obj, variant_obj, req_qty in normalized_targets:
        resolved_product = product_obj or loaded_products.get(product_id)
        resolved_variant = (
            (variant_obj or loaded_variants.get(variant_id))
            if variant_id is not None
            else None
        )

        if resolved_product is None:
            catalog_visible, inactive_reason = False, "Product not found."
        elif variant_id is not None and resolved_variant is None:
            catalog_visible, inactive_reason = False, "Product variant not found."
        else:
            catalog_visible, inactive_reason = validate_catalog_item_visibility(
                resolved_product,
                resolved_variant,
                category_map=resolved_category_map,
            )

        inv = matched_invs.get((product_id, variant_id))
        if inv is not None:
            expired_qty = expired_map.get(inv.pk, 0)
            effective_reserved = max(0, int(inv.reserved_quantity) - expired_qty)
            effective_available = max(0, int(inv.quantity) - effective_reserved)
        else:
            effective_reserved = 0
            effective_available = 0

        results[(product_id, variant_id)] = _evaluate_inventory_availability(
            inventory=inv,
            product_id=product_id,
            variant_id=variant_id,
            effective_reserved=effective_reserved,
            effective_available=effective_available,
            catalog_visible=catalog_visible,
            inactive_reason=inactive_reason,
            requested_quantity=req_qty,
        )

    return results


# Update Inventory Configuration
@transaction.atomic
def update_inventory_configuration(
    *,
    inventory,
    low_stock_threshold: int | None = None,
    track_inventory: bool | None = None,
    is_active: bool | None = None,
    allow_marketplace: bool = False,
) -> Inventory:
    """Safely update inventory configuration fields without allowing counter edits.

    Inline-expires any due reservations before evaluating active-reservation
    guards on disabling tracking or deactivating inventory.
    """
    locked_inventory = _lock_inventory(inventory, allow_marketplace=allow_marketplace)
    _expire_due_reservations_locked(locked_inventory)

    update_fields: list[str] = []

    if low_stock_threshold is not None:
        locked_inventory.low_stock_threshold = _validate_non_negative_int(
            low_stock_threshold, "low_stock_threshold"
        )
        update_fields.append("low_stock_threshold")

    if track_inventory is not None:
        if not isinstance(track_inventory, bool):
            raise InvalidInventoryInputError("track_inventory must be a boolean.")
        if not track_inventory and (
            locked_inventory.reserved_quantity > 0
            or StockReservation.objects.filter(
                inventory=locked_inventory,
                status=StockReservation.Status.ACTIVE,
            ).exists()
        ):
            raise InvalidReservationStateError(
                "Cannot disable inventory tracking while active stock reservations exist."
            )
        locked_inventory.track_inventory = track_inventory
        update_fields.append("track_inventory")

    if is_active is not None:
        if not isinstance(is_active, bool):
            raise InvalidInventoryInputError("is_active must be a boolean.")
        if not is_active and (
            locked_inventory.reserved_quantity > 0
            or StockReservation.objects.filter(
                inventory=locked_inventory,
                status=StockReservation.Status.ACTIVE,
            ).exists()
        ):
            raise InvalidReservationStateError(
                "Cannot deactivate inventory while active stock reservations exist."
            )
        locked_inventory.is_active = is_active
        update_fields.append("is_active")

    if not update_fields:
        return locked_inventory

    locked_inventory.full_clean()
    update_fields.append("updated_at")
    locked_inventory.save(update_fields=update_fields)
    return locked_inventory


# Physical Stock Operations (Every Change Writes a StockMovement)


# Add Stock
@transaction.atomic
def add_stock(
    *,
    inventory,
    quantity: int,
    movement_type: str = StockMovement.MovementType.STOCK_IN,
    reason: str = "",
    reference_type: str = "",
    reference_id: str = "",
    changed_by=None,
    allow_marketplace: bool = False,
) -> tuple[Inventory, StockMovement]:
    """Increase physical stock quantity and create an append-only StockMovement."""
    qty = _validate_positive_int(quantity, "quantity")
    if movement_type not in INBOUND_MOVEMENT_TYPES:
        raise InvalidInventoryInputError(
            f"Unsupported inbound movement type '{movement_type}'."
        )

    locked_inventory = _lock_inventory(inventory, allow_marketplace=allow_marketplace)
    prev_qty = locked_inventory.quantity
    new_qty = prev_qty + qty

    locked_inventory.quantity = new_qty
    locked_inventory.full_clean()
    locked_inventory.save(update_fields=["quantity", "updated_at"])

    movement = _record_stock_movement(
        inventory=locked_inventory,
        movement_type=movement_type,
        quantity=qty,
        previous_quantity=prev_qty,
        new_quantity=new_qty,
        reference_type=reference_type,
        reference_id=reference_id,
        reason=reason,
        changed_by=changed_by,
    )
    return locked_inventory, movement


# Remove Stock
@transaction.atomic
def remove_stock(
    *,
    inventory,
    quantity: int,
    movement_type: str = StockMovement.MovementType.STOCK_OUT,
    reason: str = "",
    reference_type: str = "",
    reference_id: str = "",
    changed_by=None,
    allow_marketplace: bool = False,
) -> tuple[Inventory, StockMovement]:
    """Decrease physical stock safely without encroaching on active reservations."""
    qty = _validate_positive_int(quantity, "quantity")
    if movement_type not in OUTBOUND_MOVEMENT_TYPES:
        raise InvalidInventoryInputError(
            f"Unsupported outbound movement type '{movement_type}'."
        )

    cleaned_reason = _normalize_text(reason)
    if movement_type == StockMovement.MovementType.DAMAGE and not cleaned_reason:
        raise InvalidInventoryInputError(
            "A meaningful reason is required for damaged stock operations."
        )

    locked_inventory = _lock_inventory(inventory, allow_marketplace=allow_marketplace)
    _expire_due_reservations_locked(locked_inventory)

    prev_qty = locked_inventory.quantity
    if qty > locked_inventory.available_quantity:
        raise InsufficientStockError(
            "Insufficient unreserved stock available for stock out."
        )

    new_qty = prev_qty - qty
    locked_inventory.quantity = new_qty
    locked_inventory.full_clean()
    locked_inventory.save(update_fields=["quantity", "updated_at"])

    movement = _record_stock_movement(
        inventory=locked_inventory,
        movement_type=movement_type,
        quantity=qty,
        previous_quantity=prev_qty,
        new_quantity=new_qty,
        reference_type=reference_type,
        reference_id=reference_id,
        reason=cleaned_reason,
        changed_by=changed_by,
    )
    return locked_inventory, movement


# Audited Stock Quantity Adjustment
@transaction.atomic
def adjust_stock(
    *,
    inventory,
    new_quantity: int,
    reason: str,
    reference_type: str = "MANUAL_ADJUSTMENT",
    reference_id: str = "",
    changed_by=None,
    allow_marketplace: bool = False,
) -> tuple[Inventory, StockMovement]:
    """Reconcile on-hand stock to ``new_quantity`` with mandatory reason and ledger entry."""
    target_qty = _validate_non_negative_int(new_quantity, "new_quantity")
    cleaned_reason = _normalize_text(reason)
    if not cleaned_reason:
        raise InvalidInventoryInputError(
            "A meaningful reason is required for manual stock adjustments."
        )

    locked_inventory = _lock_inventory(inventory, allow_marketplace=allow_marketplace)
    _expire_due_reservations_locked(locked_inventory)

    prev_qty = locked_inventory.quantity
    if target_qty == prev_qty:
        raise InvalidInventoryInputError(
            "New quantity matches current quantity; no adjustment is needed."
        )

    if target_qty < locked_inventory.reserved_quantity:
        raise InsufficientStockError(
            "Cannot adjust physical stock below currently reserved quantity."
        )

    delta = abs(target_qty - prev_qty)
    locked_inventory.quantity = target_qty
    locked_inventory.full_clean()
    locked_inventory.save(update_fields=["quantity", "updated_at"])

    movement = _record_stock_movement(
        inventory=locked_inventory,
        movement_type=StockMovement.MovementType.ADJUSTMENT,
        quantity=delta,
        previous_quantity=prev_qty,
        new_quantity=target_qty,
        reference_type=reference_type,
        reference_id=reference_id,
        reason=cleaned_reason,
        changed_by=changed_by,
    )
    return locked_inventory, movement


# Record Damaged Stock
@transaction.atomic
def record_damaged_stock(
    *,
    inventory,
    quantity: int,
    reason: str,
    reference_type: str = "DAMAGE_REPORT",
    reference_id: str = "",
    changed_by=None,
    allow_marketplace: bool = False,
) -> tuple[Inventory, StockMovement]:
    """Write off damaged stock using the DAMAGE movement type."""
    return remove_stock(
        inventory=inventory,
        quantity=quantity,
        movement_type=StockMovement.MovementType.DAMAGE,
        reason=reason,
        reference_type=reference_type,
        reference_id=reference_id,
        changed_by=changed_by,
        allow_marketplace=allow_marketplace,
    )


# Restock Returned Items
@transaction.atomic
def restock_returned_items(
    *,
    inventory,
    quantity: int,
    reason: str = "Customer return restock",
    reference_type: str = "RETURN",
    reference_id: str = "",
    changed_by=None,
    allow_marketplace: bool = False,
) -> tuple[Inventory, StockMovement]:
    """Return sellable items back into stock using the RETURN movement type."""
    return add_stock(
        inventory=inventory,
        quantity=quantity,
        movement_type=StockMovement.MovementType.RETURN,
        reason=reason,
        reference_type=reference_type,
        reference_id=reference_id,
        changed_by=changed_by,
        allow_marketplace=allow_marketplace,
    )


# Stock Reservation Lifecycle Services


# Reserve Stock
@transaction.atomic
def reserve_stock(
    *,
    quantity: int,
    reference_type: str,
    reference_id: str,
    inventory=None,
    product=None,
    variant=None,
    expires_at: datetime | None = None,
    ttl_seconds: int | None = None,
    idempotency_key: str | None = None,
    now: datetime | None = None,
    allow_marketplace: bool = False,
) -> StockReservation:
    """Create a temporary ACTIVE reservation against available stock.

    Uses ``SELECT FOR UPDATE`` on the target ``Inventory`` row, expires any due
    reservations first, prevents overselling, and does NOT create a physical
    ``StockMovement`` record.
    """
    qty = _validate_positive_int(quantity, "quantity")
    ref_type = _normalize_text(reference_type)
    ref_id = _normalize_text(reference_id)
    if not ref_type or not ref_id:
        raise InvalidInventoryInputError(
            "reference_type and reference_id are required for stock reservations."
        )

    cleaned_key = _normalize_text(idempotency_key) or None
    current_time = now or timezone.now()

    # Reject conflicting expiry inputs so reservation TTLs remain unambiguous.
    # Target Inventory rows are locked via SELECT FOR UPDATE inside this atomic block.
    if expires_at is not None and ttl_seconds is not None:
        raise InvalidInventoryInputError(
            "Specify either expires_at or ttl_seconds, not both."
        )

    if expires_at is not None:
        resolved_expiry = expires_at
    elif ttl_seconds is not None:
        valid_ttl = _validate_positive_int(ttl_seconds, "ttl_seconds")
        resolved_expiry = current_time + timedelta(seconds=valid_ttl)
    else:
        resolved_expiry = current_time + timedelta(minutes=DEFAULT_RESERVATION_TTL_MINUTES)

    if resolved_expiry <= current_time:
        raise InvalidInventoryInputError("expires_at must be a future timestamp.")

    if inventory is not None:
        locked_inventory = _lock_inventory(inventory, allow_marketplace=allow_marketplace)
    elif product is not None:
        locked_inventory = _lock_inventory_by_target(product, variant=variant)
    else:
        raise InvalidInventoryInputError("Either inventory or product must be provided.")

    if cleaned_key is not None:
        existing = (
            StockReservation.objects.select_for_update(of=("self",))
            .filter(idempotency_key=cleaned_key)
            .first()
        )
        if existing is not None:
            if existing.inventory_id != locked_inventory.pk:
                raise InvalidInventoryInputError(
                    "Idempotency key is already associated with a different inventory record."
                )
            if (
                existing.quantity != qty
                or existing.reference_type != ref_type
                or existing.reference_id != ref_id
            ):
                raise InvalidInventoryInputError(
                    "Idempotency key already exists with different reservation parameters."
                )
            if existing.status == StockReservation.Status.CONSUMED:
                raise InvalidReservationStateError(
                    "Reservation for this idempotency key has already been consumed."
                )
            if existing.status == StockReservation.Status.RELEASED:
                raise InvalidReservationStateError(
                    "Reservation for this idempotency key has already been released."
                )
            if existing.status == StockReservation.Status.EXPIRED or (
                existing.status == StockReservation.Status.ACTIVE
                and existing.expires_at <= current_time
            ):
                raise InvalidReservationStateError(
                    "Reservation for this idempotency key has expired and cannot be reused."
                )
            return existing

    _expire_due_reservations_locked(locked_inventory, now=current_time)

    catalog_visible, inactive_reason = _validate_catalog_visibility(
        locked_inventory.product, locked_inventory.variant
    )
    if not locked_inventory.is_active:
        raise InvalidInventoryInputError("Cannot reserve stock on an inactive inventory record.")
    if not catalog_visible:
        raise InvalidInventoryInputError(
            inactive_reason or "Cannot reserve stock for an inactive catalog item."
        )

    if not locked_inventory.track_inventory:
        raise InvalidInventoryInputError(
            "Cannot create a stock reservation when inventory tracking is disabled."
        )

    if qty > locked_inventory.available_quantity:
        raise InsufficientStockError(
            "Insufficient available stock to fulfill this reservation request."
        )

    locked_inventory.reserved_quantity += qty
    locked_inventory.full_clean()
    locked_inventory.save(update_fields=["reserved_quantity", "updated_at"])

    reservation = StockReservation(
        inventory=locked_inventory,
        quantity=qty,
        reference_type=ref_type,
        reference_id=ref_id,
        idempotency_key=cleaned_key,
        status=StockReservation.Status.ACTIVE,
        expires_at=resolved_expiry,
    )
    try:
        reservation.full_clean()
        with transaction.atomic():
            reservation.save()
    except IntegrityError as exc:
        raise InvalidInventoryInputError(
            "Idempotency key is already associated with another reservation request."
        ) from exc
    except ValidationError as exc:
        if (
            not isinstance(exc, InventoryError)
            and hasattr(exc, "message_dict")
            and "idempotency_key" in exc.message_dict
        ):
            raise InvalidInventoryInputError(
                "Idempotency key is already associated with another reservation request."
            ) from exc
        raise
    return reservation


# Idempotent Reservation Release
@transaction.atomic
def release_reservation(*, reservation) -> StockReservation:
    """Release an ACTIVE reservation back into available stock without creating StockMovement."""
    locked_inventory, locked_reservation = _lock_reservation_with_inventory(reservation)

    if locked_reservation.status == StockReservation.Status.RELEASED:
        return locked_reservation

    if locked_reservation.status != StockReservation.Status.ACTIVE:
        raise InvalidReservationStateError(
            f"Cannot release a reservation with status '{locked_reservation.status}'."
        )

    if locked_reservation.quantity > locked_inventory.reserved_quantity:
        raise InvalidReservationStateError(
            "Inventory reserved quantity is inconsistent with reservation magnitude."
        )

    locked_inventory.reserved_quantity -= locked_reservation.quantity
    locked_inventory.full_clean()
    locked_inventory.save(update_fields=["reserved_quantity", "updated_at"])

    locked_reservation.status = StockReservation.Status.RELEASED
    locked_reservation.full_clean()
    locked_reservation.save(update_fields=["status", "updated_at"])
    return locked_reservation


# Atomic Stock Consumption on Payment Confirmation
@transaction.atomic
def consume_reservation(
    *,
    reservation,
    reference_type: str | None = None,
    reference_id: str | None = None,
    reason: str = "Order fulfillment from stock reservation",
    changed_by=None,
    now: datetime | None = None,
) -> tuple[StockReservation, Inventory, StockMovement | None]:
    """Consume an unexpired ACTIVE reservation, deducting stock and recording ORDER_FULFILLMENT.

    Idempotent when called again on an already ``CONSUMED`` reservation.
    If the reservation is still ``ACTIVE`` past ``expires_at``, raises
    ``InvalidReservationStateError`` cleanly so the transaction rolls back atomically.
    """
    current_time = now or timezone.now()
    locked_inventory, locked_reservation = _lock_reservation_with_inventory(reservation)
    reservation_tag = f"[res:{locked_reservation.pk}]"

    if locked_reservation.status == StockReservation.Status.CONSUMED:
        existing_movement = (
            StockMovement.objects.filter(
                inventory=locked_inventory,
                movement_type=StockMovement.MovementType.ORDER_FULFILLMENT,
                reason__contains=reservation_tag,
            )
            .order_by("-created_at")
            .first()
        )
        if existing_movement is None:
            existing_movement = (
                StockMovement.objects.filter(
                    inventory=locked_inventory,
                    movement_type=StockMovement.MovementType.ORDER_FULFILLMENT,
                    reference_id=reference_id or locked_reservation.reference_id,
                )
                .order_by("-created_at")
                .first()
            )
        return locked_reservation, locked_inventory, existing_movement

    if locked_reservation.status != StockReservation.Status.ACTIVE:
        raise InvalidReservationStateError(
            f"Cannot consume a reservation with status '{locked_reservation.status}'."
        )

    if locked_reservation.expires_at <= current_time:
        raise InvalidReservationStateError(
            "Cannot consume an expired stock reservation."
        )

    if locked_reservation.quantity > locked_inventory.quantity:
        raise InsufficientStockError(
            "Physical inventory quantity is insufficient to consume reservation."
        )
    if locked_reservation.quantity > locked_inventory.reserved_quantity:
        raise InvalidReservationStateError(
            "Inventory reserved quantity is inconsistent with reservation magnitude."
        )

    prev_qty = locked_inventory.quantity
    new_qty = prev_qty - locked_reservation.quantity

    locked_inventory.quantity = new_qty
    locked_inventory.reserved_quantity -= locked_reservation.quantity
    locked_inventory.full_clean()
    locked_inventory.save(update_fields=["quantity", "reserved_quantity", "updated_at"])

    locked_reservation.status = StockReservation.Status.CONSUMED
    locked_reservation.full_clean()
    locked_reservation.save(update_fields=["status", "updated_at"])

    base_reason = _normalize_text(reason) or "Order fulfillment from stock reservation"
    max_base_len = 255 - len(reservation_tag) - 1
    if len(base_reason) > max_base_len:
        base_reason = base_reason[:max_base_len].rstrip()
    tagged_reason = f"{base_reason} {reservation_tag}"

    movement = _record_stock_movement(
        inventory=locked_inventory,
        movement_type=StockMovement.MovementType.ORDER_FULFILLMENT,
        quantity=locked_reservation.quantity,
        previous_quantity=prev_qty,
        new_quantity=new_qty,
        reference_type=reference_type or locked_reservation.reference_type,
        reference_id=reference_id or locked_reservation.reference_id,
        reason=tagged_reason,
        changed_by=changed_by,
    )
    return locked_reservation, locked_inventory, movement


# Expire Reservation
@transaction.atomic
def expire_reservation(*, reservation, now: datetime | None = None) -> StockReservation:
    """Expire a single due ACTIVE reservation safely."""
    current_time = now or timezone.now()
    locked_inventory, locked_reservation = _lock_reservation_with_inventory(reservation)

    if locked_reservation.status == StockReservation.Status.EXPIRED:
        return locked_reservation

    if locked_reservation.status != StockReservation.Status.ACTIVE:
        raise InvalidReservationStateError(
            f"Cannot expire a reservation with status '{locked_reservation.status}'."
        )

    if locked_reservation.expires_at > current_time:
        raise InvalidReservationStateError(
            "Reservation has not reached its expiration timestamp yet."
        )

    if locked_reservation.quantity > locked_inventory.reserved_quantity:
        raise InvalidReservationStateError(
            "Inventory reserved quantity is inconsistent with reservation magnitude."
        )

    locked_inventory.reserved_quantity -= locked_reservation.quantity
    locked_inventory.full_clean()
    locked_inventory.save(update_fields=["reserved_quantity", "updated_at"])

    locked_reservation.status = StockReservation.Status.EXPIRED
    locked_reservation.full_clean()
    locked_reservation.save(update_fields=["status", "updated_at"])
    return locked_reservation


# Expired Stock Hold Cleanup
def expire_due_reservations(*, now: datetime | None = None, limit: int | None = None) -> dict:
    """Batch-expire all due ACTIVE reservations in deterministic Inventory PK order.

    Acquires row locks per Inventory inside separate short atomic transactions so
    no long-held global lock spans multiple SKUs.
    """
    if limit is not None:
        _validate_positive_int(limit, "limit")

    current_time = now or timezone.now()
    inv_id_qs = (
        StockReservation.objects.filter(
            status=StockReservation.Status.ACTIVE,
            expires_at__lte=current_time,
        )
        .values_list("inventory_id", flat=True)
        .distinct()
        .order_by("inventory_id")
    )
    if limit is not None:
        inv_id_qs = inv_id_qs[:limit]

    inventory_ids = list(inv_id_qs)
    expired_count = 0
    released_quantity = 0
    processed_inventories = 0

    for inv_id in inventory_ids:
        with transaction.atomic():
            locked_inventory = _lock_inventory(inv_id, allow_marketplace=True)
            expired = _expire_due_reservations_locked(locked_inventory, now=current_time)
            if expired:
                processed_inventories += 1
                expired_count += len(expired)
                released_quantity += sum(res.quantity for res in expired)

    return {
        "expired_count": expired_count,
        "released_quantity": released_quantity,
        "inventories_updated": processed_inventories,
        "executed_at": current_time,
    }
