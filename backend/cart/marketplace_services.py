"""Marketplace VendorOffer-based Cart & Wishlist business services (MV-1F.9A).

Reuses existing ``Cart``, ``CartItem``, ``Wishlist``, ``WishlistItem``,
customer/guest ownership helpers, ``catalog.offer_pricing.resolve_offer_price``,
``catalog.customer_catalog.evaluate_customer_offer_eligibility``, and
``inventory.offer_inventory.get_bulk_offer_availability``.

Key guarantees:
- Strictly separates legacy (``offer=NULL``) and marketplace (``offer!=NULL``) carts.
- Server-authoritative live pricing in ``StoreConfig`` default currency (no hardcoded currency, no FX).
- ``added_unit_price`` / ``added_currency`` are informational only (captured on initial add, never updated on GET).
- Zero inventory reservations or warehouse selection during cart operations.
- Vendor-wise grouping exposes customer-safe seller info only (no admin reasons/KYC/banking).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from catalog.customer_catalog import evaluate_customer_offer_eligibility
from catalog.models import Product, ProductVariant, VendorOffer
from catalog.offer_pricing import resolve_offer_price
from catalog.pricing import ZERO, get_store_pricing_settings, quantize_money
from inventory.offer_inventory import get_bulk_offer_availability
from vendors.services import VendorConflictError, VendorNotFoundError, VendorValidationError

from .models import Cart, CartItem, Wishlist, WishlistItem
from .services import (
    CartCapacityError,
    CartItemNotFoundError,
    CartValidationError,
    InsufficientCartStockError,
    ProductUnavailableError,
    WishlistItemNotFoundError,
    _deadline,
    _digest,
    _extract_uuid,
    _get_or_create_cart_locked,
    _get_or_create_wishlist_locked,
    _resolve_cart,
    _validate_quantity,
    get_max_cart_item_quantity,
    validate_active_customer,
)

# Public-safe reason codes mapping internal eligibility blocks without leaking admin details.
_SAFE_OFFER_BLOCK_REASONS = frozenset({
    "OFFER_NOT_APPROVED",
    "OFFER_SELLER_DISABLED",
    "OFFER_ADMIN_SUSPENDED",
    "MASTER_TARGET_UNAVAILABLE",
    "VENDOR_NOT_ELIGIBLE",
})


# Assert Marketplace Cart Scope
def _assert_marketplace_cart_scope(cart: Cart | None) -> None:
    if cart is not None and CartItem.objects.filter(cart=cart, offer__isnull=True).exists():
        raise CartValidationError(
            {"cart": "Cart contains legacy items and cannot mix with marketplace offer items."},
            code="mixed_cart_scope",
        )


# Safe Price Change Info
def _safe_price_change_info(
    item: CartItem,
    *,
    current_unit_price: Decimal,
    current_currency: str,
    bulk_tier_applied: bool,
) -> dict:
    ref_price = item.added_unit_price
    ref_curr = item.added_currency
    if ref_price is None or ref_curr is None:
        return {
            "reference_unit_price": None,
            "reference_currency": None,
            "price_changed": False,
            "price_change_kind": "none",
        }
    if ref_curr != current_currency:
        return {
            "reference_unit_price": f"{ref_price:.2f}",
            "reference_currency": ref_curr,
            "price_changed": True,
            "price_change_kind": "currency_changed",
        }
    if current_unit_price != ref_price:
        return {
            "reference_unit_price": f"{ref_price:.2f}",
            "reference_currency": ref_curr,
            "price_changed": True,
            "price_change_kind": "bulk_tier_changed" if bulk_tier_applied else "price_changed",
        }
    return {
        "reference_unit_price": f"{ref_price:.2f}",
        "reference_currency": ref_curr,
        "price_changed": False,
        "price_change_kind": "none",
    }


# Evaluate Line
def _evaluate_line(
    item: CartItem,
    *,
    currency: str,
    avail_dto,
    now: datetime,
) -> dict:
    """Evaluate a single marketplace CartItem using live offer eligibility, pricing, and stock."""
    offer = item.offer
    vendor = offer.vendor
    base = {
        "id": str(item.pk),
        "offer_id": str(offer.pk),
        "vendor_id": str(vendor.pk),
        "vendor_store_name": vendor.store_name,
        "vendor_slug": vendor.slug,
        "product_id": str(item.product_id),
        "variant_id": str(item.variant_id) if item.variant_id else None,
        "seller_sku": offer.seller_sku,
        "quantity": item.quantity,
        "currency": currency,
        "is_available": False,
        "unavailable_reason": None,
        "stock_status": "OUT_OF_STOCK",
        "in_stock": False,
        "available_for_requested_quantity": False,
        "reference_unit_price": f"{item.added_unit_price:.2f}" if item.added_unit_price is not None else None,
        "reference_currency": item.added_currency,
        "price_changed": False,
        "price_change_kind": "none",
        "pricing": None,
        "line_subtotal": None,
        "line_tax": None,
        "line_discount": None,
        "line_total": None,
    }

    # Inventory availability evaluated per-line using item.quantity (never shared across lines!).
    max_single = avail_dto.max_single_warehouse_available if avail_dto is not None else 0
    in_stock = max_single > 0
    can_fulfill = max_single >= item.quantity
    base["in_stock"] = in_stock
    base["stock_status"] = "IN_STOCK" if in_stock else "OUT_OF_STOCK"
    base["available_for_requested_quantity"] = can_fulfill

    # Eligibility check (excludes internal admin reasons from customer response).
    try:
        elig = evaluate_customer_offer_eligibility(
            offer_id=offer.pk, currency=currency, quantity=item.quantity, as_of=now,
        )
    except (VendorNotFoundError, VendorConflictError, VendorValidationError):
        base["unavailable_reason"] = "OFFER_UNAVAILABLE"
        return base

    if not elig.is_eligible:
        if any(r in _SAFE_OFFER_BLOCK_REASONS for r in elig.blocking_reasons):
            base["unavailable_reason"] = "OFFER_UNAVAILABLE"
        else:
            base["unavailable_reason"] = "PRICE_UNAVAILABLE"
        return base

    try:
        resolved = resolve_offer_price(
            offer_id=offer.pk, currency=currency, quantity=item.quantity, as_of=now,
        )
    except (VendorNotFoundError, VendorConflictError, VendorValidationError):
        base["unavailable_reason"] = "PRICE_UNAVAILABLE"
        return base

    change_info = _safe_price_change_info(
        item,
        current_unit_price=resolved.unit_final_price,
        current_currency=resolved.currency,
        bulk_tier_applied=resolved.applied_bulk_tier_id is not None,
    )
    base.update(change_info)
    base["pricing"] = {
        "mrp": f"{resolved.mrp:.2f}",
        "unit_selling_price": f"{resolved.unit_selling_price:.2f}",
        "unit_base_price": f"{resolved.unit_base_price:.2f}",
        "unit_tax_amount": f"{resolved.unit_tax_amount:.2f}",
        "unit_final_price": f"{resolved.unit_final_price:.2f}",
        "unit_discount_amount": f"{resolved.unit_discount_amount:.2f}",
        "discount_percentage": f"{resolved.discount_percentage:.2f}",
        "tax_percentage": f"{resolved.tax_percentage:.2f}",
        "is_tax_inclusive": resolved.is_tax_inclusive,
        "bulk_tier_applied": resolved.applied_bulk_tier_id is not None,
    }
    base["line_subtotal"] = f"{resolved.line_base_price:.2f}"
    base["line_tax"] = f"{resolved.line_tax_amount:.2f}"
    base["line_discount"] = f"{resolved.line_discount_amount:.2f}"
    base["line_total"] = f"{resolved.line_final_price:.2f}"

    if not in_stock:
        base["unavailable_reason"] = "OUT_OF_STOCK"
        return base
    if not can_fulfill:
        base["unavailable_reason"] = "INSUFFICIENT_STOCK"
        return base

    base["is_available"] = True
    return base


# Build Marketplace Summary
def _build_marketplace_summary(cart: Cart | None, *, store_settings: dict | None = None, as_of: datetime | None = None) -> dict:
    """Build strictly read-only vendor-grouped marketplace cart summary (zero DB writes/holds)."""
    settings_dict = store_settings if store_settings is not None else get_store_pricing_settings()
    currency = settings_dict["currency"]
    now = as_of or timezone.now()

    if cart is None:
        return {
            "cart_id": None,
            "scope": "marketplace",
            "currency": currency,
            "items": [],
            "vendor_groups": [],
            "item_count": 0,
            "total_quantity": 0,
            "available_subtotal": f"{ZERO:.2f}",
            "available_tax_total": f"{ZERO:.2f}",
            "available_discount_total": f"{ZERO:.2f}",
            "available_final_total": f"{ZERO:.2f}",
            "has_unavailable_items": False,
            "is_valid_for_checkout": False,
            "is_customer_purchasable": False,
        }

    _assert_marketplace_cart_scope(cart)
    rows = list(
        CartItem.objects.filter(cart=cart, offer__isnull=False)
        .select_related("offer__vendor", "product", "variant")
        .order_by("created_at", "id")
    )
    if not rows:
        return _build_marketplace_summary(None, store_settings=settings_dict, as_of=now)

    # Single batched inventory summary lookup across all offers in the cart (zero N+1).
    avail_map = get_bulk_offer_availability(
        offer_ids=[r.offer_id for r in rows], requested_quantity=1, now=now,
    )

    items: list[dict] = []
    groups_by_vendor: dict[str, dict] = {}
    cart_sub = cart_tax = cart_disc = cart_final = ZERO
    total_qty = 0
    has_unavail = False

    for row in rows:
        line = _evaluate_line(row, currency=currency, avail_dto=avail_map.get(row.offer_id), now=now)
        items.append(line)
        total_qty += row.quantity
        vid = line["vendor_id"]
        grp = groups_by_vendor.setdefault(
            vid,
            {
                "vendor_id": vid,
                "store_name": line["vendor_store_name"],
                "slug": line["vendor_slug"],
                "items": [],
                "item_count": 0,
                "total_quantity": 0,
                "_sub": ZERO,
                "_tax": ZERO,
                "_disc": ZERO,
                "_final": ZERO,
                "has_unavailable_items": False,
            },
        )
        grp["items"].append(line)
        grp["item_count"] += 1
        grp["total_quantity"] += row.quantity
        if line["is_available"]:
            sub = Decimal(line["line_subtotal"])
            tax = Decimal(line["line_tax"])
            disc = Decimal(line["line_discount"])
            fin = Decimal(line["line_total"])
            grp["_sub"] += sub
            grp["_tax"] += tax
            grp["_disc"] += disc
            grp["_final"] += fin
            cart_sub += sub
            cart_tax += tax
            cart_disc += disc
            cart_final += fin
        else:
            grp["has_unavailable_items"] = True
            has_unavail = True

    vendor_groups = [
        {
            "vendor_id": g["vendor_id"],
            "store_name": g["store_name"],
            "slug": g["slug"],
            "item_count": g["item_count"],
            "total_quantity": g["total_quantity"],
            "subtotal": f"{quantize_money(g['_sub']):.2f}",
            "tax_total": f"{quantize_money(g['_tax']):.2f}",
            "discount_total": f"{quantize_money(g['_disc']):.2f}",
            "final_total": f"{quantize_money(g['_final']):.2f}",
            "has_unavailable_items": g["has_unavailable_items"],
            "availability_status": "PARTIAL_OR_UNAVAILABLE" if g["has_unavailable_items"] else "AVAILABLE",
            "items": g["items"],
        }
        for g in sorted(groups_by_vendor.values(), key=lambda x: x["vendor_id"])
    ]

    return {
        "cart_id": str(cart.pk),
        "scope": "marketplace",
        "currency": currency,
        "items": items,
        "vendor_groups": vendor_groups,
        "item_count": len(items),
        "total_quantity": total_qty,
        "available_subtotal": f"{quantize_money(cart_sub):.2f}",
        "available_tax_total": f"{quantize_money(cart_tax):.2f}",
        "available_discount_total": f"{quantize_money(cart_disc):.2f}",
        "available_final_total": f"{quantize_money(cart_final):.2f}",
        "has_unavailable_items": has_unavail,
        "is_valid_for_checkout": bool(items and not has_unavail),
        "is_customer_purchasable": False,
    }


# Validate Offer For Cart Mutation
def _validate_offer_for_cart_mutation(
    *, offer_id, requested_qty: int, currency: str, now: datetime,
) -> tuple[VendorOffer, Decimal, str]:
    try:
        oid = _extract_uuid(offer_id, "offer_id")
    except Exception as exc:
        raise CartValidationError({"offer_id": "Invalid offer_id."}) from exc

    offer = VendorOffer.objects.select_related("product", "variant").filter(pk=oid).first()
    if offer is None:
        raise ProductUnavailableError({"offer_id": "Offer is not available."})

    elig = evaluate_customer_offer_eligibility(
        offer_id=oid, currency=currency, quantity=requested_qty, as_of=now,
    )
    if not elig.is_eligible:
        raise ProductUnavailableError({"offer_id": "Selected offer is not currently eligible."})

    resolved = resolve_offer_price(
        offer_id=oid, currency=currency, quantity=requested_qty, as_of=now,
    )
    avail = get_bulk_offer_availability(offer_ids=[oid], requested_quantity=requested_qty, now=now)[oid]
    if not avail.can_fulfill_from_single_warehouse:
        raise InsufficientCartStockError(
            {"quantity": "Insufficient single-warehouse stock for the requested quantity."}
        )
    return offer, resolved.unit_final_price, resolved.currency


# Upsert Marketplace Line Locked
def _upsert_marketplace_line_locked(
    *,
    cart: Cart,
    offer_id,
    quantity: int,
    currency: str,
    now: datetime,
) -> CartItem:
    _assert_marketplace_cart_scope(cart)
    oid = _extract_uuid(offer_id, "offer_id")
    existing = (
        CartItem.objects.select_for_update(of=("self",))
        .filter(cart=cart, offer_id=oid)
        .first()
    )
    merged_qty = (int(existing.quantity) if existing else 0) + quantity
    _validate_quantity(merged_qty, field_name="quantity")
    offer, ref_unit_price, ref_currency = _validate_offer_for_cart_mutation(
        offer_id=oid, requested_qty=merged_qty, currency=currency, now=now,
    )
    if existing is not None:
        existing.quantity = merged_qty
        existing.save(update_fields=["quantity", "updated_at"])
        cart.save(update_fields=["updated_at"])
        return existing
    if cart.items.count() >= settings.CART_MAX_UNIQUE_ITEMS:
        raise CartCapacityError("Cart item limit reached.")
    try:
        created = CartItem.objects.create(
            cart=cart,
            offer=offer,
            product_id=offer.product_id,
            variant_id=offer.variant_id,
            quantity=merged_qty,
            added_unit_price=ref_unit_price,
            added_currency=ref_currency,
        )
    except IntegrityError as exc:
        raise CartValidationError({"cart": "Cart item could not be added due to a conflicting state."}, code="mixed_cart_scope") from exc
    cart.save(update_fields=["updated_at"])
    return created


# ---------------------------------------------------------------------------
# Public Marketplace Cart Services
# ---------------------------------------------------------------------------


# Marketplace Cart Summary with Live Offer Pricing
def get_marketplace_cart_summary(*, user, guest_token=None, as_of: datetime | None = None) -> dict:
    """Strictly read-only vendor-grouped cart summary (no reference-price updates or stock holds)."""
    cart = _resolve_cart(user, guest_token, lock=False)
    return _build_marketplace_summary(cart, as_of=as_of)


# Add Offer To Cart
@transaction.atomic
def add_offer_to_cart(*, user, guest_token=None, offer_id, quantity: int = 1, as_of: datetime | None = None) -> dict:
    qty = _validate_quantity(quantity, field_name="quantity")
    now = as_of or timezone.now()
    issued = None
    if user is None and guest_token is None:
        issued = uuid4()
        cart = Cart.objects.create(guest_token_digest=_digest(issued), expires_at=_deadline())
    elif user is None:
        cart = _resolve_cart(user, guest_token)
    else:
        validate_active_customer(user)
        cart = _get_or_create_cart_locked(user)

    store_settings = get_store_pricing_settings()
    _upsert_marketplace_line_locked(
        cart=cart, offer_id=offer_id, quantity=qty, currency=store_settings["currency"], now=now,
    )
    summary = _build_marketplace_summary(cart, store_settings=store_settings, as_of=now)
    if issued:
        summary["_issued_token"] = str(issued)
    return summary


# Update Marketplace Cart Item Quantity
@transaction.atomic
def update_marketplace_cart_item_quantity(*, user, guest_token=None, item_id, quantity: int, as_of: datetime | None = None) -> dict:
    qty = _validate_quantity(quantity, field_name="quantity")
    now = as_of or timezone.now()
    target_id = _extract_uuid(item_id, "item_id")
    cart = _resolve_cart(user, guest_token)
    if cart is None:
        raise CartItemNotFoundError("Cart item not found.")
    _assert_marketplace_cart_scope(cart)
    item = (
        CartItem.objects.select_for_update(of=("self",))
        .filter(pk=target_id, cart=cart, offer__isnull=False)
        .first()
    )
    if item is None:
        raise CartItemNotFoundError("Cart item not found.")
    store_settings = get_store_pricing_settings()
    _validate_offer_for_cart_mutation(
        offer_id=item.offer_id, requested_qty=qty, currency=store_settings["currency"], now=now,
    )
    item.quantity = qty
    item.save(update_fields=["quantity", "updated_at"])
    cart.save(update_fields=["updated_at"])
    return _build_marketplace_summary(cart, store_settings=store_settings, as_of=now)


# Remove Marketplace Cart Item
@transaction.atomic
def remove_marketplace_cart_item(*, user, guest_token=None, item_id, as_of: datetime | None = None) -> dict:
    target_id = _extract_uuid(item_id, "item_id")
    cart = _resolve_cart(user, guest_token)
    if cart is None:
        raise CartItemNotFoundError("Cart item not found.")
    _assert_marketplace_cart_scope(cart)
    item = CartItem.objects.select_for_update(of=("self",)).filter(pk=target_id, cart=cart, offer__isnull=False).first()
    if item is None:
        raise CartItemNotFoundError("Cart item not found.")
    item.delete()
    cart.save(update_fields=["updated_at"])
    return _build_marketplace_summary(cart, as_of=as_of)


# Clear Marketplace Cart
@transaction.atomic
def clear_marketplace_cart(*, user, guest_token=None, as_of: datetime | None = None) -> dict:
    cart = _resolve_cart(user, guest_token)
    if cart is not None:
        _assert_marketplace_cart_scope(cart)
        ids = list(cart.items.select_for_update(of=("self",)).order_by("pk").values_list("pk", flat=True))
        if ids:
            CartItem.objects.filter(pk__in=ids).delete()
            cart.save(update_fields=["updated_at"])
    return _build_marketplace_summary(cart, as_of=as_of)


# Marketplace Cart Eligibility Revalidation
@transaction.atomic
def validate_marketplace_cart(*, user, as_of: datetime | None = None) -> dict:
    """Validate all marketplace cart lines before future checkout (does not reserve stock)."""
    validate_active_customer(user)
    cart = Cart.objects.select_for_update().filter(user=user, status=Cart.Status.ACTIVE).first()
    if cart is not None:
        _assert_marketplace_cart_scope(cart)
        list(cart.items.select_for_update(of=("self",)).order_by("pk").values_list("pk", flat=True))
    summary = _build_marketplace_summary(cart, as_of=as_of)
    if not summary["items"]:
        raise CartValidationError({"items": "Cannot proceed with an empty marketplace cart."}, code="empty_cart")
    if summary["has_unavailable_items"]:
        raise CartValidationError(
            {"items": "Cart contains unavailable or insufficient-stock offer items."},
            code="unavailable_items",
        )
    return summary


# Merge Marketplace Guest Cart
@transaction.atomic
def merge_marketplace_guest_cart(*, user, guest_token, as_of: datetime | None = None) -> dict:
    """Merge a marketplace guest cart into the authenticated customer's marketplace cart."""
    validate_active_customer(user)
    now = as_of or timezone.now()
    customer = _get_or_create_cart_locked(user)
    guest = _resolve_cart(None, guest_token)
    _assert_marketplace_cart_scope(customer)
    _assert_marketplace_cart_scope(guest)

    lines = list(
        CartItem.objects.select_for_update(of=("self",))
        .filter(cart__in=[customer, guest], offer__isnull=False)
        .order_by("cart_id", "pk")
    )
    existing_qty = {i.offer_id: i.quantity for i in lines if i.cart_id == customer.pk}
    store_settings = get_store_pricing_settings()
    currency = store_settings["currency"]
    max_qty = get_max_cart_item_quantity()
    report = []

    for item in lines:
        if item.cart_id != guest.pk:
            continue
        current = existing_qty.get(item.offer_id, 0)
        entry = {"item_id": str(item.pk), "offer_id": str(item.offer_id), "requested": item.quantity, "added": 0}
        report.append(entry)
        try:
            avail = get_bulk_offer_availability(offer_ids=[item.offer_id], requested_quantity=1, now=now)[item.offer_id]
            limit = min(max_qty, avail.max_single_warehouse_available)
            addition = min(item.quantity, limit - current)
            if addition <= 0:
                entry["reason"] = "quantity_or_stock_limit"
                continue
            _upsert_marketplace_line_locked(
                cart=customer, offer_id=item.offer_id, quantity=addition, currency=currency, now=now,
            )
            existing_qty[item.offer_id] = current + addition
            entry["added"] = addition
            if addition < item.quantity:
                entry["reason"] = "quantity_or_stock_limit"
        except (ProductUnavailableError, InsufficientCartStockError, CartValidationError) as exc:
            entry["reason"] = getattr(exc, "error_code", "unavailable")

    guest.status = Cart.Status.MERGED
    guest.save(update_fields=["status", "updated_at"])
    return {"items": report, "cart": _build_marketplace_summary(customer, store_settings=store_settings, as_of=now)}


# ---------------------------------------------------------------------------
# Public Marketplace Wishlist Services
# ---------------------------------------------------------------------------


# Validate Preferred Offer
def _validate_preferred_offer(preferred_offer_id, *, product_id: UUID, variant_id: UUID | None) -> VendorOffer | None:
    if preferred_offer_id is None:
        return None
    oid = _extract_uuid(preferred_offer_id, "preferred_offer_id")
    offer = VendorOffer.objects.filter(pk=oid).first()
    if offer is None:
        raise ProductUnavailableError({"preferred_offer_id": "Preferred offer not found."})
    if offer.product_id != product_id or offer.variant_id != variant_id:
        raise CartValidationError(
            {"preferred_offer_id": "Preferred offer must match the wishlist item's product and variant."}
        )
    return offer


# Format Wishlist Item
def _format_wishlist_item(item: WishlistItem, *, currency: str, now: datetime) -> dict:
    preferred_available = False
    if item.preferred_offer_id is not None:
        try:
            elig = evaluate_customer_offer_eligibility(
                offer_id=item.preferred_offer_id, currency=currency, quantity=1, as_of=now,
            )
            preferred_available = elig.is_eligible
        except (VendorNotFoundError, VendorConflictError, VendorValidationError):
            preferred_available = False
    return {
        "id": str(item.pk),
        "product_id": str(item.product_id),
        "variant_id": str(item.variant_id) if item.variant_id else None,
        "preferred_offer_id": str(item.preferred_offer_id) if item.preferred_offer_id else None,
        "preferred_offer_available": preferred_available,
        "created_at": item.created_at,
    }


# Get Marketplace Wishlist
def get_marketplace_wishlist(*, user, as_of: datetime | None = None) -> dict:
    validate_active_customer(user)
    now = as_of or timezone.now()
    currency = get_store_pricing_settings()["currency"]
    wishlist = Wishlist.objects.filter(user=user).first()
    if wishlist is None:
        return {"currency": currency, "items": [], "item_count": 0}
    items = list(wishlist.items.order_by("-created_at", "id"))
    formatted = [_format_wishlist_item(i, currency=currency, now=now) for i in items]
    return {"currency": currency, "items": formatted, "item_count": len(formatted)}


# Add To Marketplace Wishlist
@transaction.atomic
def add_to_marketplace_wishlist(*, user, product_id, variant_id=None, preferred_offer_id=None, as_of: datetime | None = None) -> dict:
    validate_active_customer(user)
    pid = _extract_uuid(product_id, "product_id")
    vid = _extract_uuid(variant_id, "variant_id") if variant_id is not None else None
    product = Product.objects.filter(pk=pid, is_active=True).first()
    if product is None:
        raise ProductUnavailableError({"product_id": "Product not found or inactive."})
    if vid is not None:
        variant = ProductVariant.objects.filter(pk=vid, product_id=pid, is_active=True).first()
        if variant is None:
            raise ProductUnavailableError({"variant_id": "Variant not found or inactive."})
    preferred = _validate_preferred_offer(preferred_offer_id, product_id=pid, variant_id=vid)

    wishlist = _get_or_create_wishlist_locked(user)
    qs = WishlistItem.objects.select_for_update(of=("self",)).filter(wishlist=wishlist, product_id=pid)
    qs = qs.filter(variant_id=vid) if vid is not None else qs.filter(variant__isnull=True)
    existing = qs.first()
    if existing is not None:
        if preferred_offer_id is not None and existing.preferred_offer_id != preferred.pk:
            existing.preferred_offer = preferred
            existing.save(update_fields=["preferred_offer", "updated_at"])
            wishlist.save(update_fields=["updated_at"])
    else:
        WishlistItem.objects.create(
            wishlist=wishlist, product_id=pid, variant_id=vid, preferred_offer=preferred,
        )
        wishlist.save(update_fields=["updated_at"])
    return get_marketplace_wishlist(user=user, as_of=as_of)


# Update Wishlist Preferred Offer
@transaction.atomic
def update_wishlist_preferred_offer(*, user, item_id, preferred_offer_id=None, as_of: datetime | None = None) -> dict:
    validate_active_customer(user)
    wishlist = Wishlist.objects.select_for_update().filter(user=user).first()
    if wishlist is None:
        raise WishlistItemNotFoundError("Wishlist item not found.")
    item = WishlistItem.objects.select_for_update(of=("self",)).filter(
        pk=_extract_uuid(item_id, "item_id"), wishlist=wishlist,
    ).first()
    if item is None:
        raise WishlistItemNotFoundError("Wishlist item not found.")
    preferred = _validate_preferred_offer(
        preferred_offer_id, product_id=item.product_id, variant_id=item.variant_id,
    )
    item.preferred_offer = preferred
    item.save(update_fields=["preferred_offer", "updated_at"])
    wishlist.save(update_fields=["updated_at"])
    return get_marketplace_wishlist(user=user, as_of=as_of)


# Remove Marketplace Wishlist Item
@transaction.atomic
def remove_marketplace_wishlist_item(*, user, item_id, as_of: datetime | None = None) -> dict:
    validate_active_customer(user)
    wishlist = Wishlist.objects.select_for_update().filter(user=user).first()
    if wishlist is None:
        raise WishlistItemNotFoundError("Wishlist item not found.")
    item = WishlistItem.objects.select_for_update(of=("self",)).filter(
        pk=_extract_uuid(item_id, "item_id"), wishlist=wishlist,
    ).first()
    if item is None:
        raise WishlistItemNotFoundError("Wishlist item not found.")
    item.delete()
    wishlist.save(update_fields=["updated_at"])
    return get_marketplace_wishlist(user=user, as_of=as_of)


# Move Marketplace Wishlist Item To Cart
@transaction.atomic
def move_marketplace_wishlist_item_to_cart(
    *,
    user,
    item_id,
    offer_id=None,
    use_preferred_offer: bool = False,
    quantity: int = 1,
    as_of: datetime | None = None,
) -> dict:
    """Atomically move a wishlist item to a marketplace cart using canonical lock order."""
    validate_active_customer(user)
    qty = _validate_quantity(quantity, field_name="quantity")
    now = as_of or timezone.now()

    # Canonical lock order: Cart -> Wishlist -> WishlistItem -> CartItem
    cart = _get_or_create_cart_locked(user)
    wishlist = Wishlist.objects.select_for_update().filter(user=user).first()
    if wishlist is None:
        raise WishlistItemNotFoundError("Wishlist item not found.")
    item = WishlistItem.objects.select_for_update(of=("self",)).filter(
        pk=_extract_uuid(item_id, "item_id"), wishlist=wishlist,
    ).first()
    if item is None:
        raise WishlistItemNotFoundError("Wishlist item not found.")

    if offer_id is not None:
        chosen_offer_id = _extract_uuid(offer_id, "offer_id")
    elif use_preferred_offer and item.preferred_offer_id is not None:
        chosen_offer_id = item.preferred_offer_id
    else:
        raise CartValidationError(
            {"offer_id": "An explicit eligible VendorOffer (or use_preferred_offer=True) is required."}
        )

    chosen = VendorOffer.objects.filter(pk=chosen_offer_id).first()
    if chosen is None:
        raise ProductUnavailableError({"offer_id": "Selected offer not found."})
    if chosen.product_id != item.product_id or chosen.variant_id != item.variant_id:
        raise CartValidationError(
            {"offer_id": "Selected offer does not match the wishlist item's product and variant."}
        )

    store_settings = get_store_pricing_settings()
    _upsert_marketplace_line_locked(
        cart=cart, offer_id=chosen.pk, quantity=qty, currency=store_settings["currency"], now=now,
    )
    moved_id = str(item.pk)
    item.delete()
    wishlist.save(update_fields=["updated_at"])
    return {
        "moved_item_id": moved_id,
        "cart": _build_marketplace_summary(cart, store_settings=store_settings, as_of=now),
        "wishlist": get_marketplace_wishlist(user=user, as_of=now),
    }
