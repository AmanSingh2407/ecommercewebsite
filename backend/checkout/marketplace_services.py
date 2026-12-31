"""Marketplace Checkout business services and 15-minute stock reservation lifecycle (MV-1F.10A).

Canonical lock order (aligned with cart, warehouses, vendors, catalog, inventory):
    Cart -> MarketplaceCheckoutSession -> Warehouse/Vendor advisory locks (sorted by vendor_id)
    -> Warehouse rows (sorted by pk) -> Inventory rows (sorted by pk) -> StockReservation rows (sorted by pk)

Key boundaries:
- Read-only ``initialize`` and ``preview`` perform zero locks, DB writes, or reservations.
- Explicit ``warehouse_id`` per offer line (no automatic allocation or split fulfillment).
- Destination-based shipping quotes per (vendor, warehouse) fulfillment group (no origin-aware shipping claimed).
- Unsupported coupon requests are rejected explicitly (zero fabricated discounts).
- No order creation, payment initiation, or reservation consumption in this phase.
- Keeps ``is_customer_purchasable=False`` and ``MARKETPLACE_CHECKOUT_ENABLED=False``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import json
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import Address, User
from cart import marketplace_services as mkt_cart
from cart import services as cart_svc
from cart.models import Cart, CartItem
from catalog.customer_catalog import evaluate_customer_offer_eligibility
from catalog.models import TaxRate
from catalog.offer_pricing import resolve_offer_price
from catalog.offer_services import _lock_vendor
from catalog.pricing import ZERO, get_store_pricing_settings, quantize_money
from inventory import services as inv_svc
from inventory.models import Inventory, StockReservation
from inventory.offer_inventory import resolve_offer_availability
from payments import services as payment_svc
from shipping import services as shipping_svc
from warehouses.models import Warehouse, WarehouseState

from . import quotations
from .models import (
    MarketplaceCheckoutFulfillmentGroup,
    MarketplaceCheckoutItem,
    MarketplaceCheckoutSession,
    MarketplaceCheckoutStatus,
    MarketplacePaymentMethod,
    TERMINAL_CHECKOUT_STATUSES,
)

CHECKOUT_RESERVATION_TTL_SECONDS = 900  # 15 minutes (approved requirement)
CHECKOUT_REFERENCE_TYPE = "marketplace_checkout"


# Marketplace Checkout Error
class MarketplaceCheckoutError(Exception):
    def __init__(self, message: str, *, code: str = "checkout_error"):
        super().__init__(message)
        self.code = code


# UUID
def _uuid(value, name: str) -> UUID:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value).strip())
    except (ValueError, AttributeError, TypeError) as exc:
        raise MarketplaceCheckoutError(f"Invalid {name}.", code="invalid_identifier") from exc


# Canonical Default
def _canonical_default(val):
    if isinstance(val, Decimal):
        return f"{val:.2f}"
    if isinstance(val, UUID):
        return str(val)
    if isinstance(val, datetime):
        return val.isoformat()
    raise TypeError(f"Unsupported fingerprint type: {type(val)!r}")


def _sha256(obj) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=_canonical_default, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


# Address Snapshot
def _address_snapshot(address: Address) -> dict:
    return {
        "source_address_id": address.pk,
        "address_type": address.address_type,
        "full_name": address.full_name,
        "phone": address.phone,
        "address_line_1": address.address_line_1,
        "address_line_2": address.address_line_2,
        "landmark": address.landmark,
        "city": address.city,
        "state": address.state,
        "postal_code": address.postal_code,
        "country": address.country,
    }


# Require Customer
def _require_customer(user):
    if not isinstance(user, User) or not user.pk:
        raise MarketplaceCheckoutError("Authentication required.", code="authentication_required")
    try:
        cart_svc.validate_active_customer(user)
    except cart_svc.CartError as exc:
        raise MarketplaceCheckoutError("Active customer account required.", code="inactive_customer") from exc


# Load Addresses
def _load_addresses(user, shipping_address_id, billing_address_id):
    bill_id = shipping_address_id if billing_address_id is None else billing_address_id
    if any(type(pk) is not int or not 0 < pk < 2**63 for pk in (shipping_address_id, bill_id)):
        raise MarketplaceCheckoutError("Address unavailable.", code="invalid_address")
    ids = {shipping_address_id, bill_id}
    found = Address.objects.filter(user=user).in_bulk(ids)
    if found.keys() != ids:
        raise MarketplaceCheckoutError("Address unavailable.", code="invalid_address")
    return found[shipping_address_id], found[bill_id]


# Validate Coupon Absent
def _validate_coupon_absent(coupon_code):
    if coupon_code is not None and str(coupon_code).strip() != "":
        raise MarketplaceCheckoutError(
            "Coupon codes are not supported until the promotions engine is implemented.",
            code="coupons_unsupported",
        )


# Validate Payment Method
def _validate_payment_method(payment_method: str, *, currency: str, grand_total: Decimal | None = None) -> bool:
    if payment_method == MarketplacePaymentMethod.COD:
        if not shipping_svc.is_cod_enabled():
            raise MarketplaceCheckoutError("Cash on Delivery is unavailable.", code="payment_unavailable")
        return True
    if payment_method == MarketplacePaymentMethod.ONLINE:
        try:
            payment_svc.online_gateway(currency, grand_total)
        except Exception as exc:
            raise MarketplaceCheckoutError("Online payment is unavailable.", code="payment_unavailable") from exc
        return False
    raise MarketplaceCheckoutError("Unsupported payment method.", code="invalid_payment_method")


# Compute Cart Fingerprint
def _compute_cart_fingerprint(cart_id, line_plans: list[dict], currency: str) -> str:
    payload = [
        str(cart_id) if cart_id else None,
        currency,
        sorted(
            [
                [
                    p["cart_item_id"],
                    str(p["offer"].pk),
                    str(p["offer"].product_id),
                    str(p["offer"].variant_id) if p["offer"].variant_id else None,
                    p["quantity"],
                    p["resolved"].unit_final_price,
                    p["resolved"].currency,
                ]
                for p in line_plans
            ],
            key=lambda row: row[0],
        ),
    ]
    return _sha256(payload)


# Compute Request Fingerprint
def _compute_request_fingerprint(
    customer_id,
    cart_fp: str,
    shipping_snap: dict,
    billing_snap: dict,
    groups: list[dict],
    payment_method: str,
    totals: dict,
) -> str:
    payload = [
        customer_id,
        cart_fp,
        shipping_snap,
        billing_snap,
        payment_method,
        sorted(
            [
                [
                    str(g["vendor_id"]),
                    str(g["warehouse_id"]),
                    str(g["shipping_method_id"]),
                    g["grand_total"],
                ]
                for g in groups
            ],
            key=lambda row: (row[0], row[1]),
        ),
        totals,
    ]
    return _sha256(payload)


# Normalize Allocations
def _normalize_allocations(allocations) -> dict[UUID, UUID]:
    """Strictly parse {offer_id: warehouse_id}, rejecting duplicates, non-dicts, or invalid UUIDs."""
    if not isinstance(allocations, dict) or not allocations:
        raise MarketplaceCheckoutError(
            "Explicit warehouse allocations per offer are required.", code="allocation_required",
        )
    norm: dict[UUID, UUID] = {}
    for raw_oid, raw_wid in allocations.items():
        oid = _uuid(raw_oid, "offer_id")
        if oid in norm:
            raise MarketplaceCheckoutError(
                f"Duplicate allocation entry for offer {oid}.", code="invalid_allocation",
            )
        norm[oid] = _uuid(raw_wid, "warehouse_id")
    return norm


# Normalize Shipping Methods
def _normalize_shipping_methods(shipping_methods) -> dict[tuple[UUID, UUID], UUID]:
    """Strictly parse {(vendor_id, warehouse_id): shipping_method_id}, rejecting duplicates or bad keys."""
    if not isinstance(shipping_methods, dict) or not shipping_methods:
        raise MarketplaceCheckoutError(
            "Shipping method selection per fulfillment group is required.", code="shipping_required",
        )
    norm: dict[tuple[UUID, UUID], UUID] = {}
    for raw_key, raw_mid in shipping_methods.items():
        if not isinstance(raw_key, (tuple, list)) or len(raw_key) != 2:
            raise MarketplaceCheckoutError(
                "Fulfillment group key must be a (vendor_id, warehouse_id) pair.",
                code="invalid_shipping_selection",
            )
        group_key = (_uuid(raw_key[0], "vendor_id"), _uuid(raw_key[1], "warehouse_id"))
        if group_key in norm:
            raise MarketplaceCheckoutError(
                "Duplicate shipping method entry for fulfillment group.",
                code="invalid_shipping_selection",
            )
        norm[group_key] = _uuid(raw_mid, "shipping_method_id")
    return norm


# Require Trusted Allocation Policy
def _require_trusted_allocation_policy():
    from shipping.marketplace_services import SUPPORTED_ALLOCATION_POLICIES

    policy = getattr(settings, "MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY", "").strip().lower()
    if not getattr(settings, "MARKETPLACE_SHIPPING_ENABLED", False) or policy not in SUPPORTED_ALLOCATION_POLICIES:
        raise MarketplaceCheckoutError(
            "Trusted server-side warehouse allocation policy is not yet configured.",
            code="allocation_policy_unavailable",
        )


# Shipping Methods For Groups
def _shipping_methods_for_groups(selections, groups):
    vendor_ids = {vendor_id for vendor_id, _ in groups}
    if vendor_ids - selections.keys():
        raise MarketplaceCheckoutError("Shipping method required for each vendor.", code="shipping_required")
    if selections.keys() - vendor_ids:
        raise MarketplaceCheckoutError("Shipping selection contains an unrelated vendor.", code="invalid_shipping_selection")
    return {(vendor_id, warehouse_id): selections[vendor_id] for vendor_id, warehouse_id in groups}


# Resolve Trusted Fulfillment Allocations
def resolve_trusted_fulfillment_allocations(
    *, user, shipping_methods=None, destination_address=None, currency=None, is_cod: bool = False, as_of=None,
):
    """Delegate to the configurable server-side warehouse allocation boundary.

    Fails closed (``allocation_policy_unavailable``) whenever
    ``MARKETPLACE_SHIPPING_ENABLED`` is False or ``MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY``
    is unset/unapproved. Never accepts client-supplied ``warehouse_id``.
    """
    _require_customer(user)
    _require_trusted_allocation_policy()
    if destination_address is None or currency is None:
        raise MarketplaceCheckoutError(
            "Trusted destination address and currency are required for warehouse allocation.",
            code="allocation_policy_unavailable",
        )
    from shipping import marketplace_services as mkt_ship

    try:
        return mkt_ship.resolve_trusted_allocations_for_cart(
            user=user,
            destination_address=destination_address,
            currency=currency,
            is_cod=is_cod,
            as_of=as_of,
        )
    except mkt_ship.MarketplaceShippingError as exc:
        raise MarketplaceCheckoutError(str(exc), code=exc.code) from exc


# Issue Marketplace Quotation
def issue_marketplace_quotation(*, user, request_fingerprint: str) -> tuple[str, datetime]:
    """Issue a signed, time-limited quotation attestation bound to the customer and digest."""
    return quotations.issue(user, request_fingerprint)


# Verify Marketplace Quotation
def verify_marketplace_quotation(*, user, token: str, expected_fingerprint: str | None = None, replay: bool = False) -> str:
    """Verify quotation authenticity, customer binding, TTL, and optional exact fingerprint match."""
    digest = quotations.verify(user, token, replay=replay)
    if expected_fingerprint is not None:
        quotations.reconfirm(user, token, expected_fingerprint)
    return digest


# Plan Checkout
def _plan_checkout(
    *,
    user,
    shipping_address_id,
    billing_address_id,
    allocations: dict,
    shipping_methods: dict,
    payment_method: str,
    coupon_code=None,
    now: datetime,
    shipping_methods_by_vendor=None,
    lock_cart=True,
) -> dict:
    """Build deterministic server-authoritative fulfillment groups, quotes, and totals (read-only)."""
    _require_customer(user)
    _validate_coupon_absent(coupon_code)

    ship_addr, bill_addr = _load_addresses(user, shipping_address_id, billing_address_id)
    store_settings = get_store_pricing_settings()
    currency = store_settings["currency"]

    is_cod = _validate_payment_method(payment_method, currency=currency)
    if shipping_methods_by_vendor is not None:
        allocations = resolve_trusted_fulfillment_allocations(
            user=user, destination_address=ship_addr, currency=currency, is_cod=is_cod, as_of=now,
        )
    norm_alloc = _normalize_allocations(allocations)

    cart = Cart.objects.filter(user=user, status=Cart.Status.ACTIVE).first()
    if cart is None:
        raise MarketplaceCheckoutError("Marketplace cart is empty.", code="empty_cart")
    try:
        if lock_cart:
            mkt_summary = mkt_cart.validate_marketplace_cart(user=user, as_of=now)
        else:
            mkt_summary = mkt_cart.get_marketplace_cart_summary(user=user, as_of=now)
            if mkt_summary["has_unavailable_items"]:
                raise MarketplaceCheckoutError("Marketplace cart is not ready for checkout.", code="unavailable_items")
    except cart_svc.CartValidationError as exc:
        raise MarketplaceCheckoutError("Marketplace cart is not ready for checkout.", code=getattr(exc, "error_code", "invalid_cart")) from exc

    cart_items = list(
        CartItem.objects.filter(cart=cart, offer__isnull=False)
        .select_related("offer", "product", "variant")
        .order_by("created_at", "id")
    )
    if not cart_items:
        raise MarketplaceCheckoutError("Marketplace cart is empty.", code="empty_cart")

    # Enforce explicit (offer -> warehouse) allocations; never auto-split silently.
    required_offer_ids = {ci.offer_id for ci in cart_items}
    missing_offers = required_offer_ids - set(norm_alloc.keys())
    if missing_offers:
        raise MarketplaceCheckoutError(
            "Missing explicit warehouse allocation for one or more cart offers.",
            code="allocation_required",
        )
    extra_offers = set(norm_alloc.keys()) - required_offer_ids
    if extra_offers:
        raise MarketplaceCheckoutError(
            "Allocation contains unknown or unrelated offer identifiers.",
            code="invalid_allocation",
        )

    line_plans: list[dict] = []
    groups_map: dict[tuple[UUID, UUID], list[dict]] = {}
    for ci in cart_items:
        oid = ci.offer_id
        if oid not in norm_alloc:
            raise MarketplaceCheckoutError(
                f"Missing explicit warehouse allocation for offer {oid}.", code="allocation_required",
            )
        wid = norm_alloc[oid]
        offer = ci.offer
        warehouse = Warehouse.objects.filter(pk=wid).first()
        if warehouse is None or warehouse.vendor_id != offer.vendor_id:
            raise MarketplaceCheckoutError("Selected warehouse does not belong to offer vendor.", code="invalid_warehouse")
        if warehouse.state != WarehouseState.ACTIVE or not warehouse.pickup:
            raise MarketplaceCheckoutError("Selected warehouse must be ACTIVE and pickup-enabled.", code="warehouse_unavailable")

        elig = evaluate_customer_offer_eligibility(offer_id=oid, currency=currency, quantity=ci.quantity, as_of=now)
        if not elig.is_eligible:
            raise MarketplaceCheckoutError("One or more offers are no longer eligible.", code="offer_ineligible")

        resolved = resolve_offer_price(offer_id=oid, currency=currency, quantity=ci.quantity, as_of=now)
        avail = resolve_offer_availability(offer_id=oid, warehouse_id=wid, requested_quantity=ci.quantity, now=now)
        if not avail.can_fulfill_from_single_warehouse:
            raise MarketplaceCheckoutError(
                "Insufficient tracked stock in the selected warehouse.", code="insufficient_stock",
            )
        hsn = ""
        if resolved.tax_rate_id:
            hsn = TaxRate.objects.filter(pk=resolved.tax_rate_id).values_list("hsn_sac_code", flat=True).first() or ""

        plan = {
            "cart_item_id": str(ci.pk),
            "offer": offer,
            "warehouse": warehouse,
            "product": ci.product,
            "variant": ci.variant,
            "quantity": ci.quantity,
            "resolved": resolved,
            "hsn_sac_code": hsn,
            "line_mrp": quantize_money(resolved.mrp * Decimal(ci.quantity)),
        }
        line_plans.append(plan)
        groups_map.setdefault((offer.vendor_id, wid), []).append(plan)

    required_group_keys = set(groups_map.keys())
    if shipping_methods_by_vendor is not None:
        shipping_methods = _shipping_methods_for_groups(shipping_methods_by_vendor, required_group_keys)
    norm_ship = _normalize_shipping_methods(shipping_methods)
    missing_groups = required_group_keys - set(norm_ship.keys())
    if missing_groups:
        raise MarketplaceCheckoutError(
            "Shipping method required for each fulfillment group.", code="shipping_required",
        )
    extra_groups = set(norm_ship.keys()) - required_group_keys
    if extra_groups:
        raise MarketplaceCheckoutError(
            "Shipping methods contain unknown or unrelated fulfillment groups.",
            code="invalid_shipping_selection",
        )

    groups: list[dict] = []
    tot_mrp = tot_sub = tot_tax = tot_disc = ZERO
    tot_ship = tot_ship_disc = tot_ship_tax = tot_cod = tot_cod_tax = ZERO

    for (vid, wid), g_lines in sorted(groups_map.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
        method_id = norm_ship[(vid, wid)]
        g_mrp = sum((l["line_mrp"] for l in g_lines), ZERO)
        g_sub = sum((l["resolved"].line_base_price for l in g_lines), ZERO)
        g_tax = sum((l["resolved"].line_tax_amount for l in g_lines), ZERO)
        g_disc = max(ZERO, quantize_money(g_mrp - g_sub - g_tax))

        try:
            quote = shipping_svc.calculate_shipping_quote(
                shipping_method=method_id,
                address=ship_addr,
                eligible_subtotal=g_sub,
                currency=currency,
                is_cod=is_cod,
                include_tax_context=True,
            )
        except Exception as exc:
            raise MarketplaceCheckoutError("Shipping quote unavailable for destination.", code="shipping_unavailable") from exc

        # Store shipping and COD charges net of tax (matching orders.services.calculate_order_totals).
        g_ship_tax = quote["shipping_tax_amount"]
        g_cod_tax = quote["cod_tax_amount"]
        g_ship = quote["shipping_charge"] - (g_ship_tax if quote["is_tax_inclusive"] else ZERO)
        g_cod = quote["cod_fee"] - (g_cod_tax if quote["is_tax_inclusive"] else ZERO)
        g_grand = quantize_money(g_sub + g_tax + g_ship + g_ship_tax + g_cod + g_cod_tax)

        groups.append({
            "vendor_id": vid,
            "warehouse_id": wid,
            "shipping_method_id": quote["shipping_method_id"],
            "shipping_method_code": quote["shipping_method_code"],
            "shipping_method_name": quote["shipping_method_name"],
            "carrier_name": quote.get("carrier_name", ""),
            "estimated_min_days": quote["estimated_min_days"],
            "estimated_max_days": quote["estimated_max_days"],
            "mrp_total": g_mrp,
            "subtotal": g_sub,
            "tax_total": g_tax,
            "discount_total": g_disc,
            "shipping_charge": g_ship,
            "shipping_discount": quote["shipping_discount"],
            "shipping_tax": g_ship_tax,
            "cod_fee": g_cod,
            "cod_tax": g_cod_tax,
            "grand_total": g_grand,
            "lines": g_lines,
        })

        tot_mrp += g_mrp
        tot_sub += g_sub
        tot_tax += g_tax
        tot_disc += g_disc
        tot_ship += g_ship
        tot_ship_disc += quote["shipping_discount"]
        tot_ship_tax += g_ship_tax
        tot_cod += g_cod
        tot_cod_tax += g_cod_tax

    grand_total = quantize_money(tot_sub + tot_tax + tot_ship + tot_ship_tax + tot_cod + tot_cod_tax)
    if not is_cod:
        _validate_payment_method(payment_method, currency=currency, grand_total=grand_total)

    totals = {
        "mrp_total": tot_mrp,
        "subtotal": tot_sub,
        "tax_total": tot_tax,
        "discount_total": max(ZERO, quantize_money(tot_mrp - tot_sub - tot_tax)),
        "coupon_discount_total": ZERO,
        "shipping_charge": tot_ship,
        "shipping_discount": tot_ship_disc,
        "shipping_tax": tot_ship_tax,
        "cod_fee": tot_cod,
        "cod_tax": tot_cod_tax,
        "grand_total": grand_total,
    }
    ship_snap = _address_snapshot(ship_addr)
    bill_snap = _address_snapshot(bill_addr)
    cart_fp = _compute_cart_fingerprint(cart.pk, line_plans, currency)
    req_fp = _compute_request_fingerprint(
        user.pk, cart_fp, ship_snap, bill_snap, groups, payment_method, totals,
    )
    return {
        "cart": cart,
        "currency": currency,
        "payment_method": payment_method,
        "shipping_address_snapshot": ship_snap,
        "billing_address_snapshot": bill_snap,
        "cart_fingerprint": cart_fp,
        "request_fingerprint": req_fp,
        "groups": groups,
        "line_plans": line_plans,
        "totals": totals,
        "summary": mkt_summary,
    }


# ---------------------------------------------------------------------------
# Public Read-Only Services
# ---------------------------------------------------------------------------


# Initialize Marketplace Checkout
def initialize_marketplace_checkout(*, user, as_of: datetime | None = None) -> dict:
    """Read-only checkout initialization (zero locks, writes, or reservations)."""
    _require_customer(user)
    now = as_of or timezone.now()
    summary = mkt_cart.get_marketplace_cart_summary(user=user, as_of=now)
    addresses = list(
        Address.objects.filter(user=user)
        .order_by("-is_default", "pk")
        .values("id", "address_type", "city", "state", "postal_code", "country", "is_default")
    )
    cod = shipping_svc.is_cod_enabled()
    online = payment_svc.online_available(summary["currency"])
    reason = None
    if not summary["items"]:
        reason = "empty_cart"
    elif summary["has_unavailable_items"]:
        reason = "unavailable_items"
    elif not addresses:
        reason = "address_required"
    elif not (cod or online):
        reason = "payment_unavailable"
    return {
        "cart": summary,
        "addresses": addresses,
        "checkout_eligible": reason is None,
        "reason": reason,
        "payment_capabilities": [
            {"method": MarketplacePaymentMethod.COD, "enabled": cod},
            {"method": MarketplacePaymentMethod.ONLINE, "enabled": online},
        ],
        "allocation_policy_available": bool(
            getattr(settings, "MARKETPLACE_SHIPPING_ENABLED", False)
            and getattr(settings, "MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY", "").strip()
        ),
        "shipping_origin_supported": False,
        "is_customer_purchasable": False,
    }


# Read-Only Checkout Preview (No Locks or Reservations)
def preview_marketplace_checkout(
    *,
    user,
    shipping_address_id,
    allocations: dict | None = None,
    shipping_methods: dict | None = None,
    payment_method: str,
    billing_address_id=None,
    coupon_code=None,
    as_of: datetime | None = None,
    include_quotation: bool = False,
    shipping_methods_by_vendor=None,
) -> dict:
    """Read-only live preview (zero persisted sessions, locks, or stock holds)."""
    now = as_of or timezone.now()
    plan = _plan_checkout(
        user=user,
        shipping_address_id=shipping_address_id,
        billing_address_id=billing_address_id,
        allocations=allocations,
        shipping_methods=shipping_methods,
        payment_method=payment_method,
        coupon_code=coupon_code,
        now=now,
        shipping_methods_by_vendor=shipping_methods_by_vendor,
        lock_cart=False,
    )
    payload = {
        "currency": plan["currency"],
        "payment_method": plan["payment_method"],
        "cart_fingerprint": plan["cart_fingerprint"],
        "request_fingerprint": plan["request_fingerprint"],
        "fulfillment_groups": [
            {k: v for k, v in g.items() if k not in ("warehouse_id", "lines")}
            | {"item_count": len(g["lines"])}
            for g in plan["groups"]
        ],
        "totals": plan["totals"],
        "shipping_origin_supported": False,
        "is_customer_purchasable": False,
    }
    if include_quotation:
        token, q_exp = issue_marketplace_quotation(user=user, request_fingerprint=plan["request_fingerprint"])
        payload["quotation_token"] = token
        payload["quotation_expires_at"] = q_exp
    return payload


# ---------------------------------------------------------------------------
# Persisted Session & 15-Minute Reservation Lifecycle
# ---------------------------------------------------------------------------


# Serialize Session
def _serialize_session(session: MarketplaceCheckoutSession) -> dict:
    return {
        "id": session.pk,
        "customer_id": session.customer_id,
        "cart_id": session.cart_id,
        "status": session.status,
        "expires_at": session.expires_at,
        "currency": session.currency,
        "payment_method": session.payment_method,
        "cart_fingerprint": session.cart_fingerprint,
        "request_fingerprint": session.request_fingerprint,
        "mrp_total": session.mrp_total,
        "subtotal": session.subtotal,
        "tax_total": session.tax_total,
        "discount_total": session.discount_total,
        "coupon_discount_total": session.coupon_discount_total,
        "shipping_charge": session.shipping_charge,
        "shipping_discount": session.shipping_discount,
        "shipping_tax": session.shipping_tax,
        "cod_fee": session.cod_fee,
        "cod_tax": session.cod_tax,
        "grand_total": session.grand_total,
        "is_customer_purchasable": False,
    }


# Create Marketplace Checkout Session
def create_marketplace_checkout_session(
    *,
    user,
    idempotency_key: str,
    shipping_address_id,
    allocations: dict,
    shipping_methods: dict,
    payment_method: str,
    billing_address_id=None,
    coupon_code=None,
    as_of: datetime | None = None,
) -> dict:
    """Create an OPEN checkout session idempotently without holding stock."""
    _require_customer(user)
    idem = (idempotency_key or "").strip() if isinstance(idempotency_key, str) else ""
    if not idem or len(idem) > 128:
        raise MarketplaceCheckoutError("Valid idempotency_key is required.", code="invalid_idempotency_key")
    now = as_of or timezone.now()

    plan = _plan_checkout(
        user=user,
        shipping_address_id=shipping_address_id,
        billing_address_id=billing_address_id,
        allocations=allocations,
        shipping_methods=shipping_methods,
        payment_method=payment_method,
        coupon_code=coupon_code,
        now=now,
    )
    with transaction.atomic():
        Cart.objects.select_for_update().get(pk=plan["cart"].pk)
        existing = (
            MarketplaceCheckoutSession.objects.select_for_update()
            .filter(customer=user, idempotency_key=idem)
            .first()
        )
        if existing is not None:
            if existing.request_fingerprint != plan["request_fingerprint"]:
                raise MarketplaceCheckoutError(
                    "Idempotency key already used with different checkout parameters.",
                    code="idempotency_conflict",
                )
            return _serialize_session(existing)
        try:
            session = MarketplaceCheckoutSession.objects.create(
                customer=user,
                cart=plan["cart"],
                idempotency_key=idem,
                request_fingerprint=plan["request_fingerprint"],
                cart_fingerprint=plan["cart_fingerprint"],
                status=MarketplaceCheckoutStatus.OPEN,
                currency=plan["currency"],
                payment_method=plan["payment_method"],
                shipping_address_snapshot=plan["shipping_address_snapshot"],
                billing_address_snapshot=plan["billing_address_snapshot"],
                **plan["totals"],
            )
        except IntegrityError as exc:
            raise MarketplaceCheckoutError("Checkout session conflict.", code="checkout_conflict") from exc
        return _serialize_session(session)


# Reserve Marketplace Checkout
@transaction.atomic
def reserve_marketplace_checkout(
    *,
    user,
    idempotency_key: str,
    shipping_address_id,
    allocations: dict | None = None,
    shipping_methods: dict | None = None,
    payment_method: str,
    billing_address_id=None,
    expected_cart_fingerprint: str | None = None,
    expected_request_fingerprint: str | None = None,
    coupon_code=None,
    as_of: datetime | None = None,
    shipping_methods_by_vendor=None,
) -> dict:
    """Atomically reserve 15-minute stock holds and freeze financial/address snapshots.

    On any reservation failure the entire transaction rolls back (zero partial holds).
    """
    _require_customer(user)
    idem = (idempotency_key or "").strip() if isinstance(idempotency_key, str) else ""
    if not idem or len(idem) > 128:
        raise MarketplaceCheckoutError("Valid idempotency_key is required.", code="invalid_idempotency_key")
    now = as_of or timezone.now()

    # Acquire locks in a consistent order (Cart -> Session -> sorted vendor/warehouse/inventory)
    # to reduce deadlock risk during concurrent marketplace checkout requests.
    # Any failure rolls back the entire transaction so no partial stock holds remain.
    cart = Cart.objects.select_for_update().filter(user=user, status=Cart.Status.ACTIVE).first()
    if cart is None:
        raise MarketplaceCheckoutError("Marketplace cart is empty.", code="empty_cart")

    existing = (
        MarketplaceCheckoutSession.objects.select_for_update()
        .filter(customer=user, idempotency_key=idem)
        .first()
    )
    if existing is not None:
        if existing.status in TERMINAL_CHECKOUT_STATUSES:
            raise MarketplaceCheckoutError(
                "Terminal checkout session cannot be reactivated.", code="session_terminal",
            )
        if existing.status == MarketplaceCheckoutStatus.RESERVED:
            _validate_coupon_absent(coupon_code)
            if expected_request_fingerprint and existing.request_fingerprint != expected_request_fingerprint:
                raise MarketplaceCheckoutError(
                    "Idempotency key already used with different checkout parameters.",
                    code="idempotency_conflict",
                )
            bill_id = shipping_address_id if billing_address_id is None else billing_address_id
            existing_groups = list(
                MarketplaceCheckoutFulfillmentGroup.objects.filter(session=existing)
                .values_list("vendor_id", "warehouse_id", "shipping_method_id")
            )
            existing_items = dict(
                MarketplaceCheckoutItem.objects.filter(session=existing)
                .select_related("group")
                .values_list("offer_id", "group__warehouse_id")
            )
            existing_ship_map = {(vid, wid): mid for vid, wid, mid in existing_groups}
            if shipping_methods_by_vendor is not None:
                # A replay compares with its frozen groups: its own holds may have exhausted live stock.
                _require_trusted_allocation_policy()
                try:
                    shipping_methods = _shipping_methods_for_groups(shipping_methods_by_vendor, existing_ship_map)
                except MarketplaceCheckoutError as exc:
                    raise MarketplaceCheckoutError(
                        "Idempotency key already used with different checkout parameters.",
                        code="idempotency_conflict",
                    ) from exc
                allocations = existing_items
            norm_alloc = _normalize_allocations(allocations)
            norm_ship = _normalize_shipping_methods(shipping_methods)
            if (
                existing.payment_method != payment_method
                or existing.shipping_address_snapshot.get("source_address_id") != shipping_address_id
                or existing.billing_address_snapshot.get("source_address_id") != bill_id
                or existing_items != norm_alloc
                or existing_ship_map != norm_ship
            ):
                raise MarketplaceCheckoutError(
                    "Idempotency key already used with different checkout parameters.",
                    code="idempotency_conflict",
                )
            if existing.expires_at is not None and existing.expires_at <= now:
                raise MarketplaceCheckoutError("Checkout session has expired.", code="session_expired")
            result = _serialize_session(existing)
            if shipping_methods_by_vendor is not None:
                result["reused"] = True
            return result

    # Check live plan and fingerprints while cart is locked.
    plan = _plan_checkout(
        user=user,
        shipping_address_id=shipping_address_id,
        billing_address_id=billing_address_id,
        allocations=allocations,
        shipping_methods=shipping_methods,
        payment_method=payment_method,
        coupon_code=coupon_code,
        now=now,
        shipping_methods_by_vendor=shipping_methods_by_vendor,
    )
    if existing is not None and existing.request_fingerprint != plan["request_fingerprint"]:
        raise MarketplaceCheckoutError(
            "Idempotency key already used with different checkout parameters.",
            code="idempotency_conflict",
        )
    if expected_cart_fingerprint and plan["cart_fingerprint"] != expected_cart_fingerprint:
        raise MarketplaceCheckoutError("Cart changed; please reconfirm checkout.", code="reconfirmation_required")
    if expected_request_fingerprint and plan["request_fingerprint"] != expected_request_fingerprint:
        raise MarketplaceCheckoutError("Checkout quote changed; please reconfirm.", code="reconfirmation_required")

    # Block a second RESERVED session for the same cart.
    if MarketplaceCheckoutSession.objects.filter(
        cart=cart, status=MarketplaceCheckoutStatus.RESERVED,
    ).exclude(pk=existing.pk if existing else None).exists():
        raise MarketplaceCheckoutError(
            "Another reserved checkout session already holds stock for this cart.",
            code="cart_already_reserved",
        )

    # Canonical lock order: vendor/warehouse advisory locks (sorted by vendor_id) -> warehouses -> inventories.
    vendor_ids = sorted({g["vendor_id"] for g in plan["groups"]}, key=str)
    for vid in vendor_ids:
        _lock_vendor(vid)
    wh_ids = sorted({g["warehouse_id"] for g in plan["groups"]}, key=str)
    list(Warehouse.objects.select_for_update().filter(pk__in=wh_ids).order_by("pk"))

    inv_map: dict[tuple[UUID, UUID], Inventory] = {}
    for line in plan["line_plans"]:
        inv_key = (line["offer"].pk, line["warehouse"].pk)
        if inv_key not in inv_map:
            inv_row = (
                Inventory.objects.filter(offer_id=inv_key[0], warehouse_id=inv_key[1])
                .values_list("pk", flat=True)
                .first()
            )
            if inv_row is None:
                raise MarketplaceCheckoutError("Offer inventory not found for warehouse.", code="inventory_not_found")
            inv_map[inv_key] = inv_row
    locked_invs = {
        inv.pk: inv
        for inv in Inventory.objects.select_for_update(of=("self",))
        .filter(pk__in=sorted(inv_map.values(), key=str))
        .order_by("pk")
    }

    if existing is None:
        session = MarketplaceCheckoutSession.objects.create(
            customer=user,
            cart=cart,
            idempotency_key=idem,
            request_fingerprint=plan["request_fingerprint"],
            cart_fingerprint=plan["cart_fingerprint"],
            status=MarketplaceCheckoutStatus.OPEN,
            currency=plan["currency"],
            payment_method=plan["payment_method"],
            shipping_address_snapshot=plan["shipping_address_snapshot"],
            billing_address_snapshot=plan["billing_address_snapshot"],
            **plan["totals"],
        )
    else:
        session = existing
        for field, val in plan["totals"].items():
            setattr(session, field, val)
        session.cart_fingerprint = plan["cart_fingerprint"]
        session.request_fingerprint = plan["request_fingerprint"]
        session.shipping_address_snapshot = plan["shipping_address_snapshot"]
        session.billing_address_snapshot = plan["billing_address_snapshot"]
        session.save()

    expiry_candidates: list[datetime] = []
    for g in plan["groups"]:
        group = MarketplaceCheckoutFulfillmentGroup.objects.create(
            session=session,
            vendor_id=g["vendor_id"],
            warehouse_id=g["warehouse_id"],
            shipping_method_id=g["shipping_method_id"],
            shipping_method_code=g["shipping_method_code"],
            shipping_method_name=g["shipping_method_name"],
            carrier_name=g["carrier_name"],
            estimated_min_days=g["estimated_min_days"],
            estimated_max_days=g["estimated_max_days"],
            mrp_total=g["mrp_total"],
            subtotal=g["subtotal"],
            tax_total=g["tax_total"],
            discount_total=g["discount_total"],
            shipping_charge=g["shipping_charge"],
            shipping_discount=g["shipping_discount"],
            shipping_tax=g["shipping_tax"],
            cod_fee=g["cod_fee"],
            cod_tax=g["cod_tax"],
            grand_total=g["grand_total"],
        )
        for line in g["lines"]:
            offer = line["offer"]
            wh = line["warehouse"]
            inv = locked_invs[inv_map[(offer.pk, wh.pk)]]
            res_key = f"mc:{session.pk}:{offer.pk}:{wh.pk}"
            try:
                reservation = inv_svc.reserve_stock(
                    inventory=inv.pk,
                    quantity=line["quantity"],
                    reference_type=CHECKOUT_REFERENCE_TYPE,
                    reference_id=str(session.pk),
                    ttl_seconds=CHECKOUT_RESERVATION_TTL_SECONDS,
                    idempotency_key=res_key,
                    now=now,
                    allow_marketplace=True,
                )
            except inv_svc.InsufficientStockError as exc:
                raise MarketplaceCheckoutError(
                    "Insufficient stock in selected warehouse.", code="insufficient_stock",
                ) from exc
            except inv_svc.InventoryError as exc:
                raise MarketplaceCheckoutError(str(exc), code="reservation_failed") from exc

            expiry_candidates.append(reservation.expires_at)
            r = line["resolved"]
            MarketplaceCheckoutItem.objects.create(
                session=session,
                group=group,
                offer=offer,
                product=line["product"],
                variant=line["variant"],
                stock_reservation=reservation,
                seller_sku=offer.seller_sku,
                product_name=line["product"].name,
                product_sku=line["product"].sku,
                variant_sku=line["variant"].sku if line["variant"] else "",
                variant_attributes=line["variant"].attributes if line["variant"] else {},
                quantity=line["quantity"],
                unit_mrp=r.mrp,
                unit_selling_price=r.unit_selling_price,
                unit_base_price=r.unit_base_price,
                unit_tax_amount=r.unit_tax_amount,
                tax_percentage=r.tax_percentage,
                tax_rate_code=r.tax_rate_code or "",
                hsn_sac_code=line["hsn_sac_code"],
                is_tax_inclusive=r.is_tax_inclusive,
                line_subtotal=r.line_base_price,
                line_tax=r.line_tax_amount,
                line_discount=r.line_discount_amount,
                line_total=r.line_final_price,
            )

    session.expires_at = min(expiry_candidates) if expiry_candidates else (now + timedelta(seconds=CHECKOUT_RESERVATION_TTL_SECONDS))
    session.status = MarketplaceCheckoutStatus.RESERVED
    session.save(update_fields=["status", "expires_at", "updated_at"])
    return _serialize_session(session)


# Get Marketplace Checkout Session
def get_marketplace_checkout_session(*, user, session_id) -> dict:
    """Strictly customer-scoped read-only retrieval of a persisted checkout session."""
    _require_customer(user)
    sid = _uuid(session_id, "session_id")
    session = MarketplaceCheckoutSession.objects.filter(pk=sid, customer=user).first()
    if session is None:
        raise MarketplaceCheckoutError("Checkout session not found.", code="session_not_found")
    return _serialize_session(session)


# Is Reservation Valid Readonly
def _is_reservation_valid_readonly(session: MarketplaceCheckoutSession, *, now: datetime, items: list[MarketplaceCheckoutItem] | None = None) -> bool:
    """Server-derived reservation validity without mutating DB state on GET."""
    if session.status != MarketplaceCheckoutStatus.RESERVED:
        return False
    if session.expires_at is None or session.expires_at <= now:
        return False
    if items is None:
        return not MarketplaceCheckoutItem.objects.filter(
            session=session,
            stock_reservation__isnull=False,
        ).exclude(stock_reservation__status=StockReservation.Status.ACTIVE).exists()
    return all(
        item.stock_reservation is None or item.stock_reservation.status == StockReservation.Status.ACTIVE
        for item in items
    )


# Serialize Session Summary
def _serialize_session_summary(session: MarketplaceCheckoutSession, *, now: datetime) -> dict:
    return {
        "id": session.pk,
        "status": session.status,
        "is_reservation_valid": _is_reservation_valid_readonly(session, now=now),
        "currency": session.currency,
        "payment_method": session.payment_method,
        "created_at": session.created_at,
        "expires_at": session.expires_at,
        "grand_total": session.grand_total,
        "is_customer_purchasable": False,
    }


# Serialize Session Detail
def _serialize_session_detail(session: MarketplaceCheckoutSession, *, now: datetime) -> dict:
    """Customer-safe detail payload (zero warehouse IDs/addresses, inventory IDs, or reservation IDs)."""
    groups = list(
        MarketplaceCheckoutFulfillmentGroup.objects.filter(session=session)
        .select_related("vendor")
        .order_by("vendor_id", "id")
    )
    items = list(
        MarketplaceCheckoutItem.objects.filter(session=session)
        .select_related("stock_reservation")
        .order_by("group_id", "id")
    )
    items_by_group: dict[UUID, list[dict]] = {}
    for item in items:
        items_by_group.setdefault(item.group_id, []).append({
            "id": item.pk,
            "offer_id": item.offer_id,
            "product_id": item.product_id,
            "variant_id": item.variant_id,
            "seller_sku": item.seller_sku,
            "product_name": item.product_name,
            "product_sku": item.product_sku,
            "variant_sku": item.variant_sku,
            "variant_attributes": item.variant_attributes,
            "quantity": item.quantity,
            "unit_mrp": item.unit_mrp,
            "unit_selling_price": item.unit_selling_price,
            "unit_base_price": item.unit_base_price,
            "unit_tax_amount": item.unit_tax_amount,
            "tax_percentage": item.tax_percentage,
            "tax_rate_code": item.tax_rate_code,
            "hsn_sac_code": item.hsn_sac_code,
            "is_tax_inclusive": item.is_tax_inclusive,
            "line_subtotal": item.line_subtotal,
            "line_tax": item.line_tax,
            "line_discount": item.line_discount,
            "line_total": item.line_total,
        })

    serialized_groups = [
        {
            "id": g.pk,
            "vendor_id": g.vendor_id,
            "vendor_store_name": g.vendor.store_name,
            "vendor_slug": g.vendor.slug,
            "shipping_method_code": g.shipping_method_code,
            "shipping_method_name": g.shipping_method_name,
            "carrier_name": g.carrier_name,
            "estimated_min_days": g.estimated_min_days,
            "estimated_max_days": g.estimated_max_days,
            "mrp_total": g.mrp_total,
            "subtotal": g.subtotal,
            "tax_total": g.tax_total,
            "discount_total": g.discount_total,
            "shipping_charge": g.shipping_charge,
            "shipping_discount": g.shipping_discount,
            "shipping_tax": g.shipping_tax,
            "cod_fee": g.cod_fee,
            "cod_tax": g.cod_tax,
            "grand_total": g.grand_total,
            "items": items_by_group.get(g.pk, []),
        }
        for g in groups
    ]
    return {
        "id": session.pk,
        "status": session.status,
        "is_reservation_valid": _is_reservation_valid_readonly(session, now=now, items=items),
        "currency": session.currency,
        "payment_method": session.payment_method,
        "created_at": session.created_at,
        "expires_at": session.expires_at,
        "shipping_address_snapshot": session.shipping_address_snapshot,
        "billing_address_snapshot": session.billing_address_snapshot,
        "mrp_total": session.mrp_total,
        "subtotal": session.subtotal,
        "tax_total": session.tax_total,
        "discount_total": session.discount_total,
        "coupon_discount_total": session.coupon_discount_total,
        "shipping_charge": session.shipping_charge,
        "shipping_discount": session.shipping_discount,
        "shipping_tax": session.shipping_tax,
        "cod_fee": session.cod_fee,
        "cod_tax": session.cod_tax,
        "grand_total": session.grand_total,
        "fulfillment_groups": serialized_groups,
        "is_customer_purchasable": False,
    }


# List Marketplace Checkout Sessions
def list_marketplace_checkout_sessions(*, user, page: int = 1, page_size: int = 20, as_of: datetime | None = None) -> dict:
    """Customer-scoped, deterministically paginated read-only checkout session history."""
    _require_customer(user)
    if type(page) is not int or page < 1:
        raise MarketplaceCheckoutError("Invalid page number.", code="invalid_pagination")
    if type(page_size) is not int or not (1 <= page_size <= 50):
        raise MarketplaceCheckoutError("page_size must be between 1 and 50.", code="invalid_pagination")
    now = as_of or timezone.now()
    qs = MarketplaceCheckoutSession.objects.filter(customer=user).order_by("-created_at", "-id")
    total = qs.count()
    offset = (page - 1) * page_size
    rows = list(qs[offset : offset + page_size])
    return {
        "count": total,
        "page": page,
        "page_size": page_size,
        "results": [_serialize_session_summary(s, now=now) for s in rows],
    }


# Get Marketplace Checkout Session Detail
def get_marketplace_checkout_session_detail(*, user, session_id, as_of: datetime | None = None) -> dict:
    """Strictly customer-scoped read-only detail payload (cross-customer returns session_not_found)."""
    _require_customer(user)
    sid = _uuid(session_id, "session_id")
    session = MarketplaceCheckoutSession.objects.filter(pk=sid, customer=user).first()
    if session is None:
        raise MarketplaceCheckoutError("Checkout session not found.", code="session_not_found")
    now = as_of or timezone.now()
    return _serialize_session_detail(session, now=now)


# Atomic Checkout Cancellation & Hold Release
@transaction.atomic
def cancel_marketplace_checkout(*, user, session_id) -> dict:
    """Idempotently cancel an OPEN or RESERVED checkout session and release all active holds."""
    _require_customer(user)
    sid = _uuid(session_id, "session_id")
    session = MarketplaceCheckoutSession.objects.select_for_update().filter(pk=sid, customer=user).first()
    if session is None:
        raise MarketplaceCheckoutError("Checkout session not found.", code="session_not_found")
    if session.status == MarketplaceCheckoutStatus.CANCELLED:
        return _serialize_session(session)
    if session.status == MarketplaceCheckoutStatus.CONVERTED:
        raise MarketplaceCheckoutError("Converted checkout session cannot be cancelled.", code="session_converted")
    if session.status == MarketplaceCheckoutStatus.EXPIRED:
        raise MarketplaceCheckoutError("Expired checkout session cannot be cancelled.", code="session_expired")

    res_ids = list(
        MarketplaceCheckoutItem.objects.filter(session=session, stock_reservation__isnull=False)
        .order_by("stock_reservation__inventory_id", "stock_reservation_id")
        .values_list("stock_reservation_id", flat=True)
    )
    for rid in res_ids:
        res = StockReservation.objects.select_related("inventory").filter(pk=rid).first()
        if res is not None and res.status == StockReservation.Status.ACTIVE:
            inv_svc.release_reservation(reservation=res.pk)

    session.status = MarketplaceCheckoutStatus.CANCELLED
    session.save(update_fields=["status", "updated_at"])
    return _serialize_session(session)


# Expire Marketplace Checkout
@transaction.atomic
def expire_marketplace_checkout(*, session_id, now: datetime | None = None) -> dict:
    """Idempotently expire a RESERVED checkout session and reconcile/expire its holds."""
    current_time = now or timezone.now()
    sid = _uuid(session_id, "session_id")
    session = MarketplaceCheckoutSession.objects.select_for_update().filter(pk=sid).first()
    if session is None:
        raise MarketplaceCheckoutError("Checkout session not found.", code="session_not_found")
    if session.status == MarketplaceCheckoutStatus.EXPIRED:
        return _serialize_session(session)
    if session.status in (MarketplaceCheckoutStatus.CONVERTED, MarketplaceCheckoutStatus.CANCELLED):
        return _serialize_session(session)

    res_ids = list(
        MarketplaceCheckoutItem.objects.filter(session=session, stock_reservation__isnull=False)
        .order_by("stock_reservation__inventory_id", "stock_reservation_id")
        .values_list("stock_reservation_id", flat=True)
    )
    has_expired_hold = False
    for rid in res_ids:
        res = StockReservation.objects.filter(pk=rid).first()
        if res is None:
            continue
        if res.status == StockReservation.Status.EXPIRED:
            has_expired_hold = True
        elif res.status == StockReservation.Status.ACTIVE:
            if res.expires_at <= current_time:
                inv_svc.expire_reservation(reservation=res.pk, now=current_time)
                has_expired_hold = True
            elif session.expires_at is not None and session.expires_at <= current_time:
                inv_svc.release_reservation(reservation=res.pk)
                has_expired_hold = True

    if has_expired_hold or (session.expires_at is not None and session.expires_at <= current_time):
        session.status = MarketplaceCheckoutStatus.EXPIRED
        session.save(update_fields=["status", "updated_at"])
    return _serialize_session(session)


# Expired Checkout Session & Hold Cleanup
def expire_due_marketplace_checkouts(*, now: datetime | None = None, limit: int = 100) -> dict:
    """Batch-expire RESERVED sessions past deadline or holding already-expired reservations."""
    current_time = now or timezone.now()
    due_ids = list(
        MarketplaceCheckoutSession.objects.filter(status=MarketplaceCheckoutStatus.RESERVED)
        .filter(
            Q(expires_at__lte=current_time)
            | Q(items__stock_reservation__status=StockReservation.Status.EXPIRED)
        )
        .distinct()
        .order_by("expires_at", "id")
        .values_list("pk", flat=True)[:limit]
    )
    expired_count = 0
    for sid in due_ids:
        result = expire_marketplace_checkout(session_id=sid, now=current_time)
        if result["status"] == MarketplaceCheckoutStatus.EXPIRED:
            expired_count += 1
    return {"checked_count": len(due_ids), "expired_count": expired_count, "executed_at": current_time}
