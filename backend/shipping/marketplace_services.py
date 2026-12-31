"""Trusted server-side warehouse allocation & origin-aware shipping foundation (MV-1F.13A).

Reuses existing ``ShippingZone``, ``ShippingZoneRule``, ``ShippingMethod``,
``ShippingRate``, ``Warehouse``, ``Inventory``, and ``shipping.services`` without
duplicating shipping models or creating unnecessary migrations.

Important policy boundaries (pending final company approval):
- Existing ``ShippingZoneRule`` / ``ShippingRate`` are destination-based only (no
  pickup-origin columns or carrier APIs exist yet). Functions explicitly report
  ``origin_serviceability_verified=False`` and fail closed when ``require_origin_rule=True``.
- ``MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY`` defaults to ``""`` (fail closed).
  Only the conservative ``"single_eligible_only"`` strategy is implemented:
  selects automatically ONLY when exactly one active pickup warehouse for the
  exact vendor/offer can fulfill the entire requested quantity without splitting.
  Multiple eligible warehouses fail closed (``allocation_ambiguous``).
- Never accepts client-supplied ``warehouse_id`` values, never splits one line
  across warehouses, never sums stock across warehouses, and never exposes
  private warehouse addresses/coordinates/inventory IDs to customers.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from cart.models import Cart, CartItem
from catalog.models import VendorOffer
from inventory.models import Inventory, StockReservation
from shipping import services as shipping_svc
from vendors import activation_services as lifecycle
from warehouses.models import Warehouse, WarehouseState

SUPPORTED_ALLOCATION_POLICIES = frozenset({"single_eligible_only"})


# Marketplace Shipping Error
class MarketplaceShippingError(Exception):
    """Controlled domain error for warehouse allocation and marketplace shipping."""

    def __init__(self, message: str, *, code: str = "marketplace_shipping_error"):
        super().__init__(message)
        self.code = code


# Candidate Warehouse DTO
@dataclass(frozen=True, slots=True)
class CandidateWarehouseDTO:
    """Internal-only candidate warehouse record (NEVER serialize directly to customers)."""

    warehouse_id: UUID
    vendor_id: UUID
    inventory_id: UUID
    available_quantity: int
    is_default_pickup: bool
    origin_country: str
    origin_region: str
    origin_postal_code: str
    origin_serviceability_verified: bool
    eligible_methods: tuple[dict, ...]


# UUID
def _uuid(value, name: str) -> UUID:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value).strip())
    except (ValueError, AttributeError, TypeError) as exc:
        raise MarketplaceShippingError(f"Invalid {name}.", code="invalid_identifier") from exc


# Effective Available
def _effective_available(inv: Inventory, *, now: datetime) -> int:
    expired_held = (
        StockReservation.objects.filter(
            inventory_id=inv.pk,
            status=StockReservation.Status.ACTIVE,
            expires_at__lte=now,
        ).aggregate(total=Sum("quantity"))["total"]
        or 0
    )
    eff_reserved = max(0, int(inv.reserved_quantity) - int(expired_held))
    return max(0, int(inv.quantity) - eff_reserved)


# Discover Candidate Warehouses
def discover_candidate_warehouses(
    *,
    offer_id,
    quantity: int,
    destination_address,
    currency: str,
    eligible_subtotal: Decimal = Decimal("0.00"),
    is_cod: bool = False,
    now: datetime | None = None,
) -> tuple[CandidateWarehouseDTO, ...]:
    """Read-only discovery of active, pickup-enabled, vendor-owned warehouses for one offer.

    Strictly checks single-warehouse fulfillment (never sums stock across warehouses).
    """
    if type(quantity) is not int or quantity < 1:
        raise MarketplaceShippingError("Quantity must be a positive integer.", code="invalid_quantity")
    oid = _uuid(offer_id, "offer_id")
    current_time = now or timezone.now()

    offer = VendorOffer.objects.filter(pk=oid).only("id", "vendor_id").first()
    if offer is None:
        raise MarketplaceShippingError("Offer not found.", code="offer_not_found")
    if not lifecycle.can_vendor_sell(offer.vendor_id, as_of=current_time).can_sell:
        return ()

    # Reuses existing destination serviceability and available methods once per destination/currency.
    methods_info = shipping_svc.get_available_shipping_methods(
        eligible_subtotal=eligible_subtotal,
        address=destination_address,
        currency=currency,
        is_cod=is_cod,
    )
    if not methods_info["is_serviceable"] or not methods_info["methods"]:
        return ()

    safe_methods = tuple(
        {
            "shipping_method_id": m["shipping_method_id"],
            "shipping_method_code": m["shipping_method_code"],
            "shipping_method_name": m["shipping_method_name"],
            "shipping_charge": m["shipping_charge"],
            "shipping_tax_amount": m["shipping_tax_amount"],
            "shipping_discount": m["shipping_discount"],
            "cod_fee": m["cod_fee"],
            "cod_tax_amount": m["cod_tax_amount"],
            "cod_allowed": m["cod_allowed"],
            "estimated_min_days": m["estimated_min_days"],
            "estimated_max_days": m["estimated_max_days"],
            "is_serviceable": True,
            "free_shipping_applied": bool(m.get("free_shipping_applied", False)),
            "origin_serviceability_verified": False,
        }
        for m in methods_info["methods"]
    )

    warehouses = {
        w.pk: w
        for w in Warehouse.objects.filter(
            vendor_id=offer.vendor_id,
            state=WarehouseState.ACTIVE,
            pickup=True,
        ).only("id", "vendor_id", "default_pickup", "country", "region", "postal_code")
    }
    if not warehouses:
        return ()

    inventories = list(
        Inventory.objects.filter(
            offer_id=offer.pk,
            warehouse_id__in=warehouses.keys(),
            is_active=True,
            track_inventory=True,
        ).order_by("warehouse_id", "pk")
    )

    candidates: list[CandidateWarehouseDTO] = []
    for inv in inventories:
        wh = warehouses.get(inv.warehouse_id)
        if wh is None or wh.vendor_id != offer.vendor_id:
            continue
        avail = _effective_available(inv, now=current_time)
        if avail < quantity:
            continue
        candidates.append(
            CandidateWarehouseDTO(
                warehouse_id=wh.pk,
                vendor_id=offer.vendor_id,
                inventory_id=inv.pk,
                available_quantity=avail,
                is_default_pickup=wh.default_pickup,
                origin_country=wh.country,
                origin_region=wh.region,
                origin_postal_code=wh.postal_code,
                origin_serviceability_verified=False,
                eligible_methods=safe_methods,
            )
        )
    return tuple(candidates)


# Select Warehouse From Candidates
def select_warehouse_from_candidates(
    *,
    candidates: tuple[CandidateWarehouseDTO, ...] | list[CandidateWarehouseDTO],
    policy: str | None = None,
) -> CandidateWarehouseDTO:
    """Deterministic server-side warehouse selection boundary (fails closed by default)."""
    resolved = (
        getattr(settings, "MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY", "")
        if policy is None
        else policy
    )
    norm_policy = (resolved or "").strip().lower()
    if norm_policy not in SUPPORTED_ALLOCATION_POLICIES:
        raise MarketplaceShippingError(
            "Trusted server-side warehouse allocation policy is not yet configured.",
            code="allocation_policy_unavailable",
        )
    if not candidates:
        raise MarketplaceShippingError(
            "No eligible warehouse can fulfill the requested quantity.",
            code="insufficient_stock",
        )
    if len(candidates) > 1:
        raise MarketplaceShippingError(
            "Multiple eligible warehouses found; allocation priority policy is not approved.",
            code="allocation_ambiguous",
        )
    return candidates[0]


# Resolve Marketplace Origin Shipping Quote
def resolve_marketplace_origin_shipping_quote(
    *,
    warehouse_id,
    vendor_id,
    destination_address,
    eligible_subtotal: Decimal,
    currency: str,
    shipping_method_id,
    is_cod: bool = False,
    require_origin_rule: bool = False,
) -> dict:
    """Compute a shipping quote tied to a verified vendor warehouse + destination.

    Reports ``origin_serviceability_verified=False`` and fails closed when
    ``require_origin_rule=True`` because existing ``ShippingZoneRule`` /
    ``ShippingRate`` models do not contain origin-to-destination rules yet.
    """
    wid = _uuid(warehouse_id, "warehouse_id")
    vid = _uuid(vendor_id, "vendor_id")
    wh = Warehouse.objects.filter(pk=wid, vendor_id=vid, state=WarehouseState.ACTIVE, pickup=True).only("id").first()
    if wh is None:
        raise MarketplaceShippingError(
            "Selected warehouse is not active, pickup-enabled, and owned by vendor.",
            code="invalid_warehouse",
        )
    if require_origin_rule:
        raise MarketplaceShippingError(
            "Origin-aware shipping rules or carrier serviceability are not configured.",
            code="origin_shipping_unavailable",
        )
    quote = shipping_svc.calculate_shipping_quote(
        shipping_method=shipping_method_id,
        address=destination_address,
        eligible_subtotal=eligible_subtotal,
        currency=currency,
        is_cod=is_cod,
        include_tax_context=True,
    )
    return {
        **quote,
        "origin_serviceability_verified": False,
        "origin_pricing_mode": "destination_only_fallback",
    }


# Build Customer Safe Shipping Options
def build_customer_safe_shipping_options(
    *,
    offer_id,
    quantity: int,
    destination_address,
    currency: str,
    eligible_subtotal: Decimal = Decimal("0.00"),
    is_cod: bool = False,
    now: datetime | None = None,
) -> dict:
    """Return strictly customer-safe shipping options (ZERO warehouse IDs/addresses/stock balances)."""
    candidates = discover_candidate_warehouses(
        offer_id=offer_id,
        quantity=quantity,
        destination_address=destination_address,
        currency=currency,
        eligible_subtotal=eligible_subtotal,
        is_cod=is_cod,
        now=now,
    )
    if not candidates:
        return {
            "is_serviceable": False,
            "origin_serviceability_verified": False,
            "available_methods": [],
        }
    return {
        "vendor_id": candidates[0].vendor_id,
        "is_serviceable": True,
        "origin_serviceability_verified": False,
        "available_methods": list(candidates[0].eligible_methods),
    }


# Resolve Trusted Allocations For Cart
def resolve_trusted_allocations_for_cart(
    *,
    user,
    destination_address,
    currency: str,
    is_cod: bool = False,
    policy: str | None = None,
    as_of: datetime | None = None,
) -> dict[str, str]:
    """Derive deterministic server-side {offer_id: warehouse_id} allocations for the user's cart."""
    resolved = (
        getattr(settings, "MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY", "")
        if policy is None
        else policy
    )
    if (resolved or "").strip().lower() not in SUPPORTED_ALLOCATION_POLICIES:
        raise MarketplaceShippingError(
            "Trusted server-side warehouse allocation policy is not yet configured.",
            code="allocation_policy_unavailable",
        )
    cart = Cart.objects.filter(user=user, status=Cart.Status.ACTIVE).first()
    if cart is None:
        raise MarketplaceShippingError("Marketplace cart is empty.", code="empty_cart")
    cart_items = list(
        CartItem.objects.filter(cart=cart, offer__isnull=False)
        .select_related("offer")
        .order_by("created_at", "id")
    )
    if not cart_items:
        raise MarketplaceShippingError("Marketplace cart is empty.", code="empty_cart")

    allocations: dict[str, str] = {}
    for ci in cart_items:
        candidates = discover_candidate_warehouses(
            offer_id=ci.offer_id,
            quantity=ci.quantity,
            destination_address=destination_address,
            currency=currency,
            is_cod=is_cod,
            now=as_of,
        )
        chosen = select_warehouse_from_candidates(candidates=candidates, policy=resolved)
        allocations[str(ci.offer_id)] = str(chosen.warehouse_id)
    return allocations
