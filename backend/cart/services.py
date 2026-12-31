"""Transaction-safe service layer for Customer Cart and Wishlist management.

All Cart and Wishlist workflows pass through this module:
- Authenticated, active, unlocked customer enforcement for customer actions.
- Singleton Cart and Wishlist creation concurrency safety (savepoint + IntegrityError retry).
- Canonical service lock hierarchy across mutations:
  ``Cart -> CartItem`` (cart writes), ``Wishlist -> WishlistItem`` (wishlist writes),
  and ``Cart -> Wishlist -> WishlistItem -> CartItem`` (wishlist-to-cart transfers;
  no locks acquired on Catalog/Inventory).
- Live Decimal-only pricing and tax computation delegated to ``catalog.pricing``.
- Live read-only availability checks delegated to ``inventory.services`` (zero stock holds).
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4
from datetime import timedelta
from hashlib import sha256

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q
from django.utils import timezone

from cart.models import Cart, CartItem, Wishlist, WishlistItem
from catalog.models import Product, ProductImage, ProductPrice, ProductVariant
from catalog.pricing import (
    ZERO,
    compute_variant_price_range,
    format_pricing_response,
    get_store_pricing_settings,
    quantize_money,
    select_price_for_currency,
    serialize_product_price,
)
from catalog.services import (
    load_category_visibility_map,
    validate_catalog_item_visibility,
)
from inventory.models import Inventory
from inventory.services import (
    InventoryError,
    InventoryNotFoundError,
    get_bulk_stock_availability,
    get_stock_availability,
)


DEFAULT_MAX_CART_ITEM_QUANTITY = 100


# Domain Exceptions


# Cart Error
class CartError(ValidationError):
    """Base domain exception for Cart and Wishlist service errors."""

    default_code = "cart_error"
    http_status = 400

    def __init__(
        self,
        message,
        *,
        code: str | None = None,
        params: dict | None = None,
        details: dict | None = None,
    ):
        super().__init__(message, code=code or self.default_code, params=params)
        self.error_code = code or self.default_code
        self.details = details or {}


# Invalid Cart User Error
class InvalidCartUserError(CartError):
    """Raised when the user is unauthenticated, inactive, or not in ACTIVE account status."""

    default_code = "invalid_cart_user"
    http_status = 403


# Cart Validation Error
class CartValidationError(CartError):
    """Raised for invalid quantities, variant requirements, ownership mismatches, or empty cart checkout."""

    default_code = "cart_validation_error"
    http_status = 400


# Cart Capacity Error
class CartCapacityError(CartValidationError):
    default_code = "cart_full"
    http_status = 409


# Cart Item Not Found Error
class CartItemNotFoundError(CartError):
    """Raised when a requested CartItem does not exist in the customer's cart."""

    default_code = "cart_item_not_found"
    http_status = 404


# Wishlist Item Not Found Error
class WishlistItemNotFoundError(CartError):
    """Raised when a requested WishlistItem does not exist in the customer's wishlist."""

    default_code = "wishlist_item_not_found"
    http_status = 404


# Product Unavailable Error
class ProductUnavailableError(CartError):
    """Raised when a product/variant is inactive, lacks valid pricing, or lacks active inventory."""

    default_code = "product_unavailable"
    http_status = 400


# Insufficient Cart Stock Error
class InsufficientCartStockError(CartError):
    """Raised when requested or merged quantity exceeds current available inventory."""

    default_code = "insufficient_stock"
    http_status = 409


# Configuration & Input Helpers


# Get Max Cart Item Quantity
def get_max_cart_item_quantity() -> int:
    """Return configured per-line maximum cart quantity (defaults to 100)."""
    configured = getattr(settings, "MAX_CART_ITEM_QUANTITY", DEFAULT_MAX_CART_ITEM_QUANTITY)
    if isinstance(configured, bool) or not isinstance(configured, int) or configured < 1:
        return DEFAULT_MAX_CART_ITEM_QUANTITY
    return configured


# Validate Active Customer
def validate_active_customer(user) -> None:
    """Ensure the caller is an authenticated, active, unlocked customer account."""
    if user is None or not getattr(user, "is_authenticated", False):
        raise InvalidCartUserError("Authentication is required for cart and wishlist operations.")
    if not getattr(user, "is_active", False):
        raise InvalidCartUserError("User account is inactive.")
    account_status = getattr(user, "status", None)
    if account_status is not None and account_status != "active":
        raise InvalidCartUserError(f"User account status '{account_status}' cannot use cart or wishlist.")
    locked_until = getattr(user, "locked_until", None)
    if getattr(user, "is_account_locked", False) or (
        locked_until is not None and locked_until > timezone.now()
    ):
        raise InvalidCartUserError(
            "User account is temporarily locked.",
            code="account_locked",
        )


# Extract UUID
def _extract_uuid(value_or_obj, field_name: str) -> UUID:
    """Extract and validate a UUID from a model instance or UUID/string identifier."""
    raw = value_or_obj.pk if hasattr(value_or_obj, "pk") else value_or_obj
    if raw is None or raw == "":
        raise CartValidationError({field_name: f"'{field_name}' is required."})
    if isinstance(raw, UUID):
        return raw
    try:
        return UUID(str(raw).strip())
    except (ValueError, TypeError) as exc:
        raise CartValidationError({field_name: f"Invalid UUID for '{field_name}'."}) from exc


# Validate Quantity
def _validate_quantity(quantity, *, field_name: str = "quantity") -> int:
    """Validate strict non-boolean integer quantity within [1, MAX_CART_ITEM_QUANTITY]."""
    max_qty = get_max_cart_item_quantity()
    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise CartValidationError({field_name: f"'{field_name}' must be an integer."})
    if quantity < 1:
        raise CartValidationError({field_name: f"'{field_name}' must be at least 1."})
    if quantity > max_qty:
        raise CartValidationError(
            {field_name: f"'{field_name}' cannot exceed maximum allowed quantity of {max_qty}."}
        )
    return quantity


# Get Or Create Cart Locked
def _get_or_create_cart_locked(user) -> Cart:
    """Fetch and lock the customer's singleton Cart row, handling concurrent first creation."""
    cart = Cart.objects.select_for_update().filter(user=user, status=Cart.Status.ACTIVE).first()
    if cart is not None:
        return cart
    try:
        with transaction.atomic():
            Cart.objects.create(user=user)
    except IntegrityError:
        pass
    return Cart.objects.select_for_update().get(user=user, status=Cart.Status.ACTIVE)


# Get Or Create Wishlist Locked
def _get_or_create_wishlist_locked(user) -> Wishlist:
    """Fetch and lock the customer's singleton Wishlist row, handling concurrent first creation."""
    wishlist = Wishlist.objects.select_for_update().filter(user=user).first()
    if wishlist is not None:
        return wishlist
    try:
        with transaction.atomic():
            Wishlist.objects.create(user=user)
    except IntegrityError:
        pass
    return Wishlist.objects.select_for_update().get(user=user)


# Catalog, Pricing & Stock Resolution Helpers


# Resolve Target Objects
def _resolve_target_objects(
    product_ref,
    variant_ref=None,
    *,
    include_pricing: bool = True,
    currency: str | None = None,
) -> tuple[Product, ProductVariant | None]:
    """Fetch Product and optional ProductVariant, enforcing strict product-variant ownership."""
    product_id = _extract_uuid(product_ref, "product")
    product_qs = Product.objects.select_related("category", "brand")
    if include_pricing and variant_ref is None:
        price_qs = ProductPrice.objects.filter(
            variant__isnull=True,
            is_active=True,
        ).select_related("tax_rate")
        if currency is not None:
            price_qs = price_qs.filter(currency=currency)
        product_qs = product_qs.prefetch_related(
            Prefetch("catalog_prices", queryset=price_qs)
        )

    product = product_qs.filter(pk=product_id).first()
    if product is None:
        raise ProductUnavailableError({"product": "Product not found."})

    variant = None
    if variant_ref is not None:
        variant_id = _extract_uuid(variant_ref, "variant")
        variant_qs = ProductVariant.objects.all()
        if include_pricing:
            var_price_qs = ProductPrice.objects.filter(is_active=True).select_related("tax_rate")
            if currency is not None:
                var_price_qs = var_price_qs.filter(currency=currency)
            variant_qs = variant_qs.prefetch_related(
                Prefetch("catalog_prices", queryset=var_price_qs)
            )
        variant = variant_qs.filter(pk=variant_id).first()
        if variant is None:
            raise ProductUnavailableError({"variant": "Product variant not found."})
        if variant.product_id != product.pk:
            raise CartValidationError(
                {"variant": "Selected variant does not belong to the specified product."}
            )

    return product, variant


# Product Variant Flags
def _product_variant_flags(product: Product) -> tuple[bool, bool]:
    """Return (has_any_variants, has_active_variants) in a single query unless prefetched."""
    if hasattr(product, "_prefetched_objects_cache") and "variants" in product._prefetched_objects_cache:
        variants = product._prefetched_objects_cache["variants"]
        return bool(variants), any(v.is_active for v in variants)
    flags = list(
        ProductVariant.objects.filter(product_id=product.pk).values_list("is_active", flat=True)
    )
    return bool(flags), any(flags)


def _product_has_any_variants(product: Product) -> bool:
    """Check whether product defines any variants (active or inactive)."""
    has_any, _ = _product_variant_flags(product)
    return has_any


def _product_has_active_variants(product: Product) -> bool:
    """Check whether product has active variants using prefetched cache when available."""
    _, has_active = _product_variant_flags(product)
    return has_active


# Resolve Unit Pricing Breakdown
def _resolve_unit_pricing_breakdown(
    *,
    product: Product,
    variant: ProductVariant | None,
    store_settings: dict,
) -> dict | None:
    """Resolve current valid unit pricing breakdown via catalog.pricing without parent fallback."""
    currency = store_settings["currency"]
    if variant is not None:
        prices = (
            variant._prefetched_objects_cache["catalog_prices"]
            if hasattr(variant, "_prefetched_objects_cache")
            and "catalog_prices" in variant._prefetched_objects_cache
            else variant.catalog_prices.filter(currency=currency, is_active=True).select_related("tax_rate")
        )
    else:
        prices = (
            product._prefetched_objects_cache["catalog_prices"]
            if hasattr(product, "_prefetched_objects_cache")
            and "catalog_prices" in product._prefetched_objects_cache
            else product.catalog_prices.filter(
                variant__isnull=True,
                currency=currency,
                is_active=True,
            ).select_related("tax_rate")
        )

    matched = select_price_for_currency(prices, currency=currency, include_inactive=False)
    return serialize_product_price(matched, store_settings=store_settings, include_inactive=False)


# Image Sort Key
def _image_sort_key(img, *, prefer_product_level: bool = False) -> tuple:
    """Deterministic ordering key matching Catalog's primary/display_order/recency priority."""
    created_ts = img.created_at.timestamp() if getattr(img, "created_at", None) else 0.0
    scope_rank = (0 if img.variant_id is None else 1) if prefer_product_level else 0
    return (
        0 if img.is_primary else 1,
        scope_rank,
        getattr(img, "display_order", 0),
        -created_ts,
        str(getattr(img, "pk", "")),
    )


# Select Thumbnail Name From Maps
def _select_thumbnail_name_from_maps(
    *,
    product_id: UUID,
    variant_id: UUID | None,
    product_images_map: dict[UUID, list[ProductImage]],
    variant_images_map: dict[UUID, list[ProductImage]],
) -> str | None:
    """Pick representative image path honoring variant primary -> product primary scope."""
    if variant_id is not None:
        var_imgs = sorted(variant_images_map.get(variant_id, ()), key=_image_sort_key)
        for img in var_imgs:
            if img.image:
                return img.image.name

    prod_imgs = sorted(
        product_images_map.get(product_id, ()),
        key=lambda img: _image_sort_key(img, prefer_product_level=True),
    )
    for img in prod_imgs:
        if img.image:
            return img.image.name
    return None


# Load Images For Products
def _load_images_for_products(
    product_ids: set[UUID],
) -> tuple[dict[UUID, list[ProductImage]], dict[UUID, list[ProductImage]]]:
    """Load ProductImage rows for a set of products in a single query."""
    product_images_map: dict[UUID, list[ProductImage]] = {}
    variant_images_map: dict[UUID, list[ProductImage]] = {}
    if not product_ids:
        return product_images_map, variant_images_map

    for img in ProductImage.objects.filter(product_id__in=product_ids).only(
        "id",
        "product_id",
        "variant_id",
        "image",
        "is_primary",
        "display_order",
        "created_at",
    ):
        product_images_map.setdefault(img.product_id, []).append(img)
        if img.variant_id is not None:
            variant_images_map.setdefault(img.variant_id, []).append(img)
    return product_images_map, variant_images_map


# Validate Target For Cart Mutation
def _validate_target_for_cart_mutation(
    *,
    product: Product,
    variant: ProductVariant | None,
    requested_qty: int,
    store_settings: dict,
    category_map: dict | None = None,
) -> dict:
    """Validate ownership, variant selection, catalog visibility, pricing, and live stock."""
    if variant is None:
        has_any, has_active = _product_variant_flags(product)
        if has_any:
            if has_active:
                raise CartValidationError(
                    {"variant": "Variant selection is required for this product."}
                )
            raise ProductUnavailableError("No active variants are available for this product.")

    visible, reason = validate_catalog_item_visibility(
        product,
        variant,
        category_map=category_map,
    )
    if not visible:
        raise ProductUnavailableError(reason or "Product is unavailable.")

    unit_pricing = _resolve_unit_pricing_breakdown(
        product=product,
        variant=variant,
        store_settings=store_settings,
    )
    if unit_pricing is None:
        raise ProductUnavailableError(
            f"No valid active pricing available in '{store_settings['currency']}' for this item."
        )

    try:
        stock_info = get_stock_availability(
            product=product,
            variant=variant,
            requested_quantity=requested_qty,
        )
    except InventoryNotFoundError as exc:
        raise ProductUnavailableError(
            "Inventory is not configured for this item."
        ) from exc
    except InventoryError as exc:
        raise CartValidationError(str(exc)) from exc

    if not stock_info["is_active"] or not stock_info["catalog_active"]:
        raise ProductUnavailableError(
            stock_info["inactive_reason"] or "Item inventory is inactive."
        )

    if not stock_info["can_fulfill"]:
        avail = stock_info["available_quantity"]
        raise InsufficientCartStockError(
            f"Only {avail} unit(s) available in stock for this item (requested {requested_qty})."
        )

    return stock_info


# Format Cart Line Stock Status
def _format_cart_line_stock_status(
    *,
    avail_entry: dict | None,
    catalog_visible: bool,
    catalog_reason: str | None,
) -> dict:
    """Adapt shared inventory availability output for Cart/Wishlist presentation."""
    if not catalog_visible:
        return {
            "stock_status": Inventory.StockStatus.INACTIVE,
            "is_in_stock": False,
            "is_available": False,
            "available_quantity": 0,
            "can_fulfill": False,
            "reason": catalog_reason or "Product is unavailable.",
        }

    if avail_entry is None or avail_entry["stock_status"] == Inventory.StockStatus.INACTIVE:
        reason = (
            avail_entry["inactive_reason"]
            if avail_entry is not None and avail_entry.get("inactive_reason")
            else "Inventory is not configured for this item."
        )
        return {
            "stock_status": Inventory.StockStatus.INACTIVE,
            "is_in_stock": False,
            "is_available": False,
            "available_quantity": 0,
            "can_fulfill": False,
            "reason": reason,
        }

    status = avail_entry["stock_status"]
    avail = avail_entry["available_quantity"]
    is_in_stock = avail_entry["is_in_stock"]
    is_available = avail_entry["is_available"]
    can_fulfill = avail_entry["can_fulfill"]
    requested_qty = avail_entry["requested_quantity"]

    if status == Inventory.StockStatus.UNTRACKED:
        return {
            "stock_status": status,
            "is_in_stock": True,
            "is_available": True,
            "available_quantity": avail,
            "can_fulfill": True,
            "reason": None,
        }

    reason = None
    if not is_in_stock:
        reason = "Item is currently out of stock."
    elif not can_fulfill:
        reason = f"Only {avail} unit(s) available in stock (cart has {requested_qty})."

    return {
        "stock_status": status,
        "is_in_stock": is_in_stock,
        "is_available": is_available,
        "available_quantity": avail,
        "can_fulfill": can_fulfill,
        "reason": reason,
    }


# Compute Line Monetary Totals
def _compute_line_monetary_totals(unit_pricing: dict, quantity: int) -> dict:
    """Compute exact 2-decimal line totals guaranteeing line_subtotal + line_tax_amount == line_total."""
    qty_dec = Decimal(quantity)
    line_mrp = quantize_money(unit_pricing["mrp"] * qty_dec)
    line_subtotal = quantize_money(unit_pricing["base_price"] * qty_dec)
    line_tax_amount = quantize_money(unit_pricing["tax_amount"] * qty_dec)
    line_total = quantize_money(unit_pricing["final_price"] * qty_dec)
    line_savings = max(ZERO, line_mrp - line_total)
    return {
        "line_mrp": line_mrp,
        "line_subtotal": line_subtotal,
        "line_tax_amount": line_tax_amount,
        "line_savings": line_savings,
        "line_total": line_total,
    }


# Build Cart Summary Dict
def _build_cart_summary_dict(
    cart: Cart | None,
    *,
    store_settings: dict | None = None,
    category_map: dict | None = None,
) -> dict:
    """Assemble live-computed cart payload and totals without modifying DB state."""
    settings_dict = store_settings if store_settings is not None else get_store_pricing_settings()
    currency = settings_dict["currency"]

    if cart is None:
        return {
            "cart_id": None,
            "currency": currency,
            "total_items": 0,
            "total_quantity": 0,
            "mrp_total": ZERO,
            "subtotal": ZERO,
            "tax_total": ZERO,
            "savings_total": ZERO,
            "final_total": ZERO,
            "has_unavailable_items": False,
            "items": [],
            "created_at": None,
            "updated_at": None,
        }

    # Fetch line items with related catalog metadata in one query; compute totals
    # from live catalog pricing without mutating persisted cart rows.
    items = list(
        cart.items.select_related("product", "product__category", "product__brand", "variant")
        .order_by("created_at", "id")
    )

    if not items:
        return {
            "cart_id": str(cart.pk),
            "currency": currency,
            "total_items": 0,
            "total_quantity": 0,
            "mrp_total": ZERO,
            "subtotal": ZERO,
            "tax_total": ZERO,
            "savings_total": ZERO,
            "final_total": ZERO,
            "has_unavailable_items": False,
            "items": [],
            "created_at": cart.created_at,
            "updated_at": cart.updated_at,
        }

    # Batch-load variant metadata for product-level wishlist entries to flag
    # unavailable items without issuing per-item queries.
    all_product_ids = {item.product_id for item in items}
    simple_product_ids = {item.product_id for item in items if item.variant_id is None}
    variant_ids = {item.variant_id for item in items if item.variant_id is not None}

    variant_flags_by_product: dict[UUID, tuple[bool, bool]] = {}
    if simple_product_ids:
        variant_flag_rows = (
            ProductVariant.objects.filter(product_id__in=simple_product_ids)
            .values("product_id")
            .annotate(
                total_count=Count("id"),
                active_count=Count("id", filter=Q(is_active=True)),
            )
        )
        for row in variant_flag_rows:
            variant_flags_by_product[row["product_id"]] = (
                row["total_count"] > 0,
                row["active_count"] > 0,
            )

    price_filter = Q()
    if simple_product_ids:
        price_filter |= Q(product_id__in=simple_product_ids, variant__isnull=True)
    if variant_ids:
        price_filter |= Q(variant_id__in=variant_ids)

    product_price_map: dict[UUID, ProductPrice] = {}
    variant_price_map: dict[UUID, ProductPrice] = {}
    if price_filter:
        for price_obj in ProductPrice.objects.select_related("tax_rate").filter(
            price_filter,
            currency=currency,
            is_active=True,
        ):
            if price_obj.variant_id is None:
                product_price_map[price_obj.product_id] = price_obj
            else:
                variant_price_map[price_obj.variant_id] = price_obj

    product_images_map, variant_images_map = _load_images_for_products(all_product_ids)

    now = timezone.now()
    resolved_category_map = (
        category_map if category_map is not None else load_category_visibility_map()
    )
    availability_targets = [
        {
            "product": item.product,
            "variant": item.variant,
            "requested_quantity": int(item.quantity),
        }
        for item in items
    ]
    inv_map = get_bulk_stock_availability(
        targets=availability_targets,
        category_map=resolved_category_map,
        now=now,
    )

    mrp_total = ZERO
    subtotal = ZERO
    tax_total = ZERO
    final_total = ZERO
    total_quantity = 0
    has_unavailable_items = False
    serialized_items: list[dict] = []

    for item in items:
        product = item.product
        variant = item.variant
        qty = int(item.quantity)

        avail_entry = inv_map.get((item.product_id, item.variant_id))
        visible = bool(avail_entry["catalog_active"]) if avail_entry else False
        vis_reason = avail_entry["inactive_reason"] if avail_entry and not visible else None
        if visible and variant is None:
            has_any_variants, has_active_variants = variant_flags_by_product.get(
                product.pk, (False, False)
            )
            if has_any_variants:
                visible = False
                vis_reason = (
                    "Variant selection is required for this product."
                    if has_active_variants
                    else "No active variants are available for this product."
                )

        price_obj = (
            variant_price_map.get(variant.pk)
            if variant is not None
            else product_price_map.get(product.pk)
        )
        # Match the price eligibility checks applied when saving an order line.
        if price_obj and (price_obj.product_id != product.pk or
                          (price_obj.tax_rate_id and not price_obj.tax_rate.is_active)):
            price_obj = None
        unit_pricing = serialize_product_price(
            price_obj,
            store_settings=settings_dict,
            include_inactive=False,
        )
        stock_status = _format_cart_line_stock_status(
            avail_entry=avail_entry,
            catalog_visible=visible,
            catalog_reason=vis_reason,
        )

        unavailable_reason = stock_status["reason"]
        if unavailable_reason is None and unit_pricing is None:
            unavailable_reason = f"No valid active pricing available in '{currency}'."

        is_available = unavailable_reason is None and unit_pricing is not None and stock_status["can_fulfill"]

        if is_available:
            line_totals = _compute_line_monetary_totals(unit_pricing, qty)
            mrp_total += line_totals["line_mrp"]
            subtotal += line_totals["line_subtotal"]
            tax_total += line_totals["line_tax_amount"]
            final_total += line_totals["line_total"]
            total_quantity += qty
        else:
            has_unavailable_items = True
            line_totals = None

        serialized_items.append(
            {
                "id": str(item.pk),
                "product": product,
                "variant": variant,
                "thumbnail": _select_thumbnail_name_from_maps(
                    product_id=product.pk,
                    variant_id=variant.pk if variant is not None else None,
                    product_images_map=product_images_map,
                    variant_images_map=variant_images_map,
                ),
                "quantity": qty,
                "unit_pricing": format_pricing_response(unit_pricing) if unit_pricing else None,
                "line_mrp": line_totals["line_mrp"] if line_totals else None,
                "line_subtotal": line_totals["line_subtotal"] if line_totals else None,
                "line_tax_amount": line_totals["line_tax_amount"] if line_totals else None,
                "line_savings": line_totals["line_savings"] if line_totals else None,
                "line_total": line_totals["line_total"] if line_totals else None,
                "stock": {
                    "stock_status": stock_status["stock_status"],
                    "available_quantity": stock_status["available_quantity"],
                    "is_in_stock": stock_status["is_in_stock"],
                    "can_fulfill": stock_status["can_fulfill"],
                },
                "is_available": is_available,
                "unavailable_reason": unavailable_reason,
                "created_at": item.created_at,
                "updated_at": item.updated_at,
            }
        )

    savings_total = max(ZERO, mrp_total - final_total)

    return {
        "cart_id": str(cart.pk),
        "currency": currency,
        "total_items": len(serialized_items),
        "total_quantity": total_quantity,
        "mrp_total": mrp_total,
        "subtotal": subtotal,
        "tax_total": tax_total,
        "savings_total": savings_total,
        "final_total": final_total,
        "has_unavailable_items": has_unavailable_items,
        "items": serialized_items,
        "created_at": cart.created_at,
        "updated_at": cart.updated_at,
    }


# Build Wishlist Dict
def _build_wishlist_dict(
    wishlist: Wishlist | None,
    *,
    store_settings: dict | None = None,
    category_map: dict | None = None,
) -> dict:
    """Assemble live-computed wishlist payload without mutating DB state."""
    settings_dict = store_settings if store_settings is not None else get_store_pricing_settings()
    currency = settings_dict["currency"]

    if wishlist is None:
        return {
            "wishlist_id": None,
            "currency": currency,
            "total_items": 0,
            "items": [],
            "created_at": None,
            "updated_at": None,
        }

    items = list(
        wishlist.items.select_related("product", "product__category", "product__brand", "variant")
        .order_by("-created_at", "id")
    )

    if not items:
        return {
            "wishlist_id": str(wishlist.pk),
            "currency": currency,
            "total_items": 0,
            "items": [],
            "created_at": wishlist.created_at,
            "updated_at": wishlist.updated_at,
        }

    # Batch-load variant metadata for product-level wishlist entries to flag
    # unavailable items without issuing per-item queries.
    all_product_ids = {item.product_id for item in items}
    product_level_ids = {item.product_id for item in items if item.variant_id is None}
    item_variant_ids = {item.variant_id for item in items if item.variant_id is not None}

    variants_by_product: dict[UUID, list[ProductVariant]] = {}
    active_product_level_variant_ids: set[UUID] = set()
    if product_level_ids:
        for pv in ProductVariant.objects.filter(product_id__in=product_level_ids).only(
            "id", "product_id", "is_active"
        ):
            variants_by_product.setdefault(pv.product_id, []).append(pv)
            if pv.is_active:
                active_product_level_variant_ids.add(pv.pk)

    simple_product_ids = {pid for pid in product_level_ids if pid not in variants_by_product}
    all_price_variant_ids = item_variant_ids | active_product_level_variant_ids

    price_filter = Q()
    if simple_product_ids:
        price_filter |= Q(product_id__in=simple_product_ids, variant__isnull=True)
    if all_price_variant_ids:
        price_filter |= Q(variant_id__in=all_price_variant_ids)

    product_price_map: dict[UUID, ProductPrice] = {}
    variant_price_map: dict[UUID, ProductPrice] = {}
    if price_filter:
        for price_obj in ProductPrice.objects.select_related("tax_rate").filter(
            price_filter,
            currency=currency,
            is_active=True,
        ):
            if price_obj.variant_id is None:
                product_price_map[price_obj.product_id] = price_obj
            else:
                variant_price_map[price_obj.variant_id] = price_obj

    for pv_list in variants_by_product.values():
        for pv in pv_list:
            if pv.is_active:
                matched_price = variant_price_map.get(pv.pk)
                pv._prefetched_objects_cache = {
                    "catalog_prices": [matched_price] if matched_price is not None else []
                }

    product_images_map, variant_images_map = _load_images_for_products(all_product_ids)

    now = timezone.now()
    resolved_category_map = (
        category_map if category_map is not None else load_category_visibility_map()
    )
    availability_targets = [
        {
            "product": item.product,
            "variant": item.variant,
            "requested_quantity": 1,
        }
        for item in items
        if not (item.variant_id is None and item.product_id in variants_by_product)
    ]
    inv_map = get_bulk_stock_availability(
        targets=availability_targets,
        category_map=resolved_category_map,
        now=now,
    )

    serialized_items: list[dict] = []
    for item in items:
        product = item.product
        variant = item.variant
        visible, vis_reason = validate_catalog_item_visibility(
            product,
            variant,
            category_map=resolved_category_map,
        )
        variants_for_product = variants_by_product.get(product.pk, ()) if variant is None else ()
        has_any_variants = bool(variants_for_product) if variant is None else False
        has_active_variants = (
            any(v.is_active for v in variants_for_product) if has_any_variants else False
        )
        requires_variant_selection = variant is None and has_active_variants

        if variant is None and has_any_variants:
            unit_pricing = None
        else:
            price_obj = (
                variant_price_map.get(variant.pk)
                if variant is not None
                else product_price_map.get(product.pk)
            )
            unit_pricing = serialize_product_price(
                price_obj,
                store_settings=settings_dict,
                include_inactive=False,
            )

        price_range = None
        if requires_variant_selection:
            price_range = compute_variant_price_range(
                variants_for_product,
                currency=currency,
                store_settings=settings_dict,
            )

        if requires_variant_selection:
            stock_info = {
                "stock_status": "VARIANT_REQUIRED" if visible else Inventory.StockStatus.INACTIVE,
                "is_in_stock": None,
                "available_quantity": None,
                "is_available": visible,
                "reason": None if visible else vis_reason,
            }
        elif variant is None and has_any_variants and not has_active_variants:
            stock_info = {
                "stock_status": Inventory.StockStatus.INACTIVE,
                "is_in_stock": False,
                "available_quantity": 0,
                "is_available": False,
                "reason": vis_reason or "No active variants are available for this product.",
            }
        else:
            avail_entry = inv_map.get((item.product_id, item.variant_id))
            stock_status = _format_cart_line_stock_status(
                avail_entry=avail_entry,
                catalog_visible=visible,
                catalog_reason=vis_reason,
            )
            stock_info = {
                "stock_status": stock_status["stock_status"],
                "is_in_stock": stock_status["is_in_stock"],
                "available_quantity": stock_status["available_quantity"],
                "is_available": stock_status["is_available"],
                "reason": stock_status["reason"],
            }

        serialized_items.append(
            {
                "id": str(item.pk),
                "product": product,
                "variant": variant,
                "thumbnail": _select_thumbnail_name_from_maps(
                    product_id=product.pk,
                    variant_id=variant.pk if variant is not None else None,
                    product_images_map=product_images_map,
                    variant_images_map=variant_images_map,
                ),
                "requires_variant_selection": requires_variant_selection,
                "pricing": format_pricing_response(unit_pricing) if unit_pricing else None,
                "price_range": price_range,
                "availability": stock_info,
                "created_at": item.created_at,
                "updated_at": item.updated_at,
            }
        )

    return {
        "wishlist_id": str(wishlist.pk),
        "currency": currency,
        "total_items": len(serialized_items),
        "items": serialized_items,
        "created_at": wishlist.created_at,
        "updated_at": wishlist.updated_at,
    }


# Assert Legacy Cart Scope
def _assert_legacy_cart_scope(cart: Cart | None) -> None:
    """Fail closed if a cart contains marketplace VendorOffer items."""
    if cart is not None and CartItem.objects.filter(cart=cart, offer__isnull=False).exists():
        raise CartValidationError(
            {"cart": "Cart contains marketplace offer items and cannot be used with legacy cart or checkout operations."},
            code="mixed_cart_scope",
        )


# Upsert Cart Line Locked
def _upsert_cart_line_locked(
    *,
    cart: Cart,
    product: Product,
    variant: ProductVariant | None,
    quantity: int,
    store_settings: dict,
    category_map: dict | None = None,
) -> CartItem:
    """Lock target CartItem row (if present), validate merged stock/limits, and persist."""
    _assert_legacy_cart_scope(cart)
    existing_qs = (
        CartItem.objects.select_for_update(of=("self",))
        .select_related("variant")
        .filter(cart=cart, product=product, offer__isnull=True)
    )
    if variant is not None:
        existing_qs = existing_qs.filter(variant=variant)
    else:
        existing_qs = existing_qs.filter(variant__isnull=True)

    existing_item = existing_qs.first()
    merged_qty = (int(existing_item.quantity) if existing_item else 0) + quantity
    _validate_quantity(merged_qty, field_name="quantity")

    _validate_target_for_cart_mutation(
        product=product,
        variant=variant,
        requested_qty=merged_qty,
        store_settings=store_settings,
        category_map=category_map,
    )

    if existing_item is not None:
        existing_item.quantity = merged_qty
        existing_item.save(update_fields=["quantity", "updated_at"])
        cart.save(update_fields=["updated_at"])
        return existing_item

    if cart.items.count() >= settings.CART_MAX_UNIQUE_ITEMS:
        raise CartCapacityError("Cart item limit reached.")
    created_item = CartItem.objects.create(
        cart=cart,
        product=product,
        variant=variant,
        quantity=merged_qty,
    )
    cart.save(update_fields=["updated_at"])
    return created_item


# Public Cart Services


# Digest
def _digest(token):
    try:
        value = UUID(str(token))
        if value.version == 4:
            return sha256(value.bytes).hexdigest()
    except ValueError:
        pass
    raise CartItemNotFoundError("Cart unavailable.")


def _deadline():
    return timezone.now() + timedelta(days=settings.CART_GUEST_TTL_DAYS)


# Resolve Cart
def _resolve_cart(user, token, *, lock=True):
    carts = Cart.objects.filter(status=Cart.Status.ACTIVE)
    if lock:
        carts = carts.select_for_update()
    if user is not None:
        validate_active_customer(user)
        return carts.filter(user=user).first()
    if token is None and not lock:
        return None
    cart = carts.filter(user__isnull=True, guest_token_digest=_digest(token)).first()
    if not cart or cart.expires_at <= timezone.now():
        raise CartItemNotFoundError("Cart unavailable.")
    if lock:
        cart.expires_at = _deadline()
        cart.save(update_fields=["expires_at"])
    return cart


# Get Cart Summary
def get_cart_summary(*, user, guest_token=None) -> dict:
    """Read-only retrieval of the customer's live-calculated Cart summary."""
    cart = _resolve_cart(user, guest_token, lock=False)
    _assert_legacy_cart_scope(cart)
    return _build_cart_summary_dict(cart)


# Cart Item Addition & Stock Check
@transaction.atomic
def add_to_cart(*, user, guest_token=None, product, variant=None, quantity: int = 1) -> dict:
    """Add product or variant to the customer's Cart, merging matching lines atomically."""
    qty = _validate_quantity(quantity, field_name="quantity")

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
    target_product, target_variant = _resolve_target_objects(
        product,
        variant,
        include_pricing=True,
        currency=store_settings["currency"],
    )
    category_map = load_category_visibility_map()

    _upsert_cart_line_locked(
        cart=cart,
        product=target_product,
        variant=target_variant,
        quantity=qty,
        store_settings=store_settings,
        category_map=category_map,
    )
    summary = _build_cart_summary_dict(
        cart,
        store_settings=store_settings,
        category_map=category_map,
    )
    if issued:
        summary["_issued_token"] = str(issued)
    return summary


# Update Cart Item Quantity
@transaction.atomic
def update_cart_item_quantity(*, user, guest_token=None, item_id, quantity: int) -> dict:
    """Set exact quantity on an existing CartItem owned by the authenticated customer."""
    qty = _validate_quantity(quantity, field_name="quantity")
    target_item_id = _extract_uuid(item_id, "item_id")

    cart = _resolve_cart(user, guest_token)
    if cart is None:
        raise CartItemNotFoundError("Cart item not found.")

    cart_item = (
        CartItem.objects.select_for_update(of=("self",))
        .select_related("product", "product__category", "product__brand", "variant")
        .filter(pk=target_item_id, cart=cart, offer__isnull=True)
        .first()
    )
    if cart_item is None:
        raise CartItemNotFoundError("Cart item not found.")

    target_product = cart_item.product
    target_variant = cart_item.variant
    store_settings = get_store_pricing_settings()
    category_map = load_category_visibility_map()
    _validate_target_for_cart_mutation(
        product=target_product,
        variant=target_variant,
        requested_qty=qty,
        store_settings=store_settings,
        category_map=category_map,
    )

    cart_item.quantity = qty
    cart_item.save(update_fields=["quantity", "updated_at"])
    cart.save(update_fields=["updated_at"])
    return _build_cart_summary_dict(
        cart,
        store_settings=store_settings,
        category_map=category_map,
    )


# Remove Cart Item
@transaction.atomic
def remove_cart_item(*, user, guest_token=None, item_id) -> dict:
    """Remove a single CartItem owned by the customer without touching Inventory."""
    target_item_id = _extract_uuid(item_id, "item_id")

    cart = _resolve_cart(user, guest_token)
    if cart is None:
        raise CartItemNotFoundError("Cart item not found.")

    cart_item = (
        CartItem.objects.select_for_update(of=("self",))
        .filter(pk=target_item_id, cart=cart, offer__isnull=True)
        .first()
    )
    if cart_item is None:
        raise CartItemNotFoundError("Cart item not found.")

    cart_item.delete()
    cart.save(update_fields=["updated_at"])
    return _build_cart_summary_dict(cart)


# Clear Cart
@transaction.atomic
def clear_cart(*, user, guest_token=None) -> dict:
    """Delete all items from the customer's persistent Cart (safe during Checkout completion)."""
    cart = _resolve_cart(user, guest_token)
    if cart is not None:
        _assert_legacy_cart_scope(cart)
        # Canonical lock order: Cart -> CartItem (ordered deterministically by pk).
        locked_item_ids = list(
            cart.items.select_for_update(of=("self",))
            .order_by("pk")
            .values_list("pk", flat=True)
        )
        if locked_item_ids:
            CartItem.objects.filter(pk__in=locked_item_ids).delete()
            cart.save(update_fields=["updated_at"])
    return _build_cart_summary_dict(cart)


# Validate Cart For Checkout
@transaction.atomic
def validate_cart_for_checkout(*, user) -> dict:
    """Transactionally lock and revalidate all Cart items live before Checkout reservation."""
    validate_active_customer(user)
    cart = Cart.objects.select_for_update().filter(user=user, status=Cart.Status.ACTIVE).first()
    if cart is not None:
        _assert_legacy_cart_scope(cart)
        # Canonical lock order: Cart -> CartItem (ordered deterministically by pk).
        list(
            cart.items.select_for_update(of=("self",))
            .order_by("pk")
            .values_list("pk", flat=True)
        )
    summary = _build_cart_summary_dict(cart)

    return validate_checkout_summary(summary)


# Validate Checkout Summary
def validate_checkout_summary(summary: dict) -> dict:
    """Validate a server-built cart summary without taking locks or performing writes."""
    if not summary["items"]:
        raise CartValidationError(
            {"items": "Cannot proceed to checkout with an empty cart."},
            code="empty_cart",
        )

    for line in summary["items"]:
        _validate_quantity(line["quantity"])
    if summary["has_unavailable_items"]:
        unavailable = [
            {
                "item_id": entry["id"],
                "product_id": str(entry["product"].pk),
                "variant_id": str(entry["variant"].pk) if entry["variant"] else None,
                "reason": entry["unavailable_reason"],
            }
            for entry in summary["items"]
            if not entry["is_available"]
        ]
        raise CartValidationError(
            {
                "items": "Cart contains unavailable or out-of-stock items. Resolve them before checkout.",
            },
            code="cart_unavailable_items",
            details={"unavailable_items": unavailable},
        )

    return summary


# Public Wishlist Services


# Get Wishlist
def get_wishlist(*, user) -> dict:
    """Read-only retrieval of the customer's live Wishlist items."""
    validate_active_customer(user)
    wishlist = Wishlist.objects.filter(user=user).first()
    return _build_wishlist_dict(wishlist)


# Add To Wishlist
@transaction.atomic
def add_to_wishlist(*, user, product, variant=None) -> dict:
    """Idempotently save an active product (or variant) to the customer's Wishlist."""
    validate_active_customer(user)
    target_product, target_variant = _resolve_target_objects(
        product,
        variant,
        include_pricing=False,
    )
    category_map = load_category_visibility_map()

    visible, reason = validate_catalog_item_visibility(
        target_product,
        target_variant,
        category_map=category_map,
    )
    if not visible:
        raise ProductUnavailableError(reason or "Product is unavailable.")

    wishlist = _get_or_create_wishlist_locked(user)

    existing_qs = WishlistItem.objects.select_for_update().filter(
        wishlist=wishlist,
        product=target_product,
    )
    if target_variant is not None:
        existing_qs = existing_qs.filter(variant=target_variant)
    else:
        existing_qs = existing_qs.filter(variant__isnull=True)

    existing = existing_qs.first()
    if existing is not None:
        created = False
        saved_item = existing
    else:
        created = True
        saved_item = WishlistItem.objects.create(
            wishlist=wishlist,
            product=target_product,
            variant=target_variant,
        )
        wishlist.save(update_fields=["updated_at"])

    wishlist_data = _build_wishlist_dict(wishlist, category_map=category_map)
    item_payload = next(
        (entry for entry in wishlist_data["items"] if entry["id"] == str(saved_item.pk)),
        None,
    )
    return {
        "created": created,
        "item": item_payload,
        "wishlist": wishlist_data,
    }


# Remove Wishlist Item
@transaction.atomic
def remove_wishlist_item(*, user, item_id) -> dict:
    """Remove a single WishlistItem owned by the authenticated customer."""
    validate_active_customer(user)
    target_item_id = _extract_uuid(item_id, "item_id")

    wishlist = Wishlist.objects.select_for_update().filter(user=user).first()
    if wishlist is None:
        raise WishlistItemNotFoundError("Wishlist item not found.")

    wishlist_item = (
        WishlistItem.objects.select_for_update(of=("self",))
        .filter(pk=target_item_id, wishlist=wishlist)
        .first()
    )
    if wishlist_item is None:
        raise WishlistItemNotFoundError("Wishlist item not found.")

    wishlist_item.delete()
    wishlist.save(update_fields=["updated_at"])
    return _build_wishlist_dict(wishlist)


# Move Wishlist Item To Cart
@transaction.atomic
def move_wishlist_item_to_cart(
    *,
    user,
    item_id,
    variant=None,
    quantity: int = 1,
) -> dict:
    """Atomically move a WishlistItem into the customer's Cart using canonical lock order."""
    validate_active_customer(user)
    qty = _validate_quantity(quantity, field_name="quantity")
    target_item_id = _extract_uuid(item_id, "item_id")

    # Canonical lock order: Cart -> Wishlist -> WishlistItem -> CartItem
    cart = _get_or_create_cart_locked(user)
    wishlist = Wishlist.objects.select_for_update().filter(user=user).first()
    if wishlist is None:
        raise WishlistItemNotFoundError("Wishlist item not found.")

    wishlist_item = (
        WishlistItem.objects.select_for_update(of=("self",))
        .select_related("product", "product__category", "product__brand", "variant")
        .filter(pk=target_item_id, wishlist=wishlist)
        .first()
    )
    if wishlist_item is None:
        raise WishlistItemNotFoundError("Wishlist item not found.")

    target_product = wishlist_item.product
    target_variant = wishlist_item.variant
    if variant is not None:
        override_variant_id = _extract_uuid(variant, "variant")
        if wishlist_item.variant_id is not None and override_variant_id != wishlist_item.variant_id:
            raise CartValidationError(
                {"variant": "Provided variant conflicts with the wishlist item's variant."}
            )
        if wishlist_item.variant_id is None:
            target_variant = ProductVariant.objects.filter(pk=override_variant_id).first()
            if target_variant is None:
                raise ProductUnavailableError({"variant": "Product variant not found."})
            if target_variant.product_id != target_product.pk:
                raise CartValidationError(
                    {"variant": "Selected variant does not belong to the specified product."}
                )

    store_settings = get_store_pricing_settings()
    shared_category_map = load_category_visibility_map()

    _upsert_cart_line_locked(
        cart=cart,
        product=target_product,
        variant=target_variant,
        quantity=qty,
        store_settings=store_settings,
        category_map=shared_category_map,
    )

    # Delete wishlist entry only after CartItem upsert & stock/pricing validation succeed.
    moved_id = str(wishlist_item.pk)
    wishlist_item.delete()
    wishlist.save(update_fields=["updated_at"])

    return {
        "moved_item_id": moved_id,
        "cart": _build_cart_summary_dict(
            cart,
            store_settings=store_settings,
            category_map=shared_category_map,
        ),
        "wishlist": _build_wishlist_dict(
            wishlist,
            store_settings=store_settings,
            category_map=shared_category_map,
        ),
    }


# Guest-to-Customer Cart Merge on Login
@transaction.atomic
def merge_guest_cart(*, user, guest_token):
    validate_active_customer(user)
    customer = _get_or_create_cart_locked(user)
    guest = _resolve_cart(None, guest_token)
    _assert_legacy_cart_scope(customer)
    _assert_legacy_cart_scope(guest)
    lines = list(CartItem.objects.select_for_update(of=("self",))
                 .filter(cart__in=[customer, guest]).select_related("product", "variant")
                 .order_by("cart_id", "pk"))
    quantities = {(i.product_id, i.variant_id): i.quantity for i in lines if i.cart_id == customer.pk}
    pricing = get_store_pricing_settings()
    categories = load_category_visibility_map()
    report = []
    for item in lines:
        if item.cart_id != guest.pk:
            continue
        current = quantities.get((item.product_id, item.variant_id), 0)
        result = {"item_id": str(item.pk), "requested": item.quantity, "added": 0}
        report.append(result)
        try:
            stock = _validate_target_for_cart_mutation(
                product=item.product, variant=item.variant, requested_qty=1,
                store_settings=pricing, category_map=categories,
            )
            limit = get_max_cart_item_quantity()
            if stock["track_inventory"]:
                limit = min(limit, stock["available_quantity"])
            addition = min(item.quantity, limit - current)
            if addition <= 0:
                result["reason"] = "quantity_or_stock_limit"
                continue
            _upsert_cart_line_locked(cart=customer, product=item.product, variant=item.variant,
                                     quantity=addition, store_settings=pricing, category_map=categories)
            result["added"] = addition
            if addition < item.quantity:
                result["reason"] = "quantity_or_stock_limit"
        except (ProductUnavailableError, InsufficientCartStockError, CartValidationError) as exc:
            result["reason"] = exc.error_code
    guest.status = Cart.Status.MERGED
    guest.save(update_fields=["status", "updated_at"])
    return {"items": report, "cart": _build_cart_summary_dict(customer)}


# Expire Guest Carts
@transaction.atomic
def expire_guest_carts(*, batch_size=500):
    now = timezone.now()
    due = Cart.objects.filter(status=Cart.Status.ACTIVE, user__isnull=True, expires_at__lte=now)
    ids = list(due.select_for_update(skip_locked=True).order_by("expires_at", "pk")
               .values_list("pk", flat=True)[:batch_size])
    return due.filter(pk__in=ids).update(status=Cart.Status.ABANDONED, updated_at=now)
