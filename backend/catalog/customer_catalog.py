"""Customer-facing catalog, multi-seller offer discovery, price aggregation, and selection (MV-1F.7E).

Service layer only — no REST endpoints, inventory reservation, cart writes,
checkout, or automatic publication. Always keeps ``is_customer_purchasable=False``
until inventory and purchasing checks are integrated and satisfied.

Never exposes vendor KYC documents, bank details, private contacts, internal
rejection/suspension reasons, review history, permissions, or operational metadata.
Never falls back to another vendor's offer or to legacy ``ProductPrice``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db.models import CharField, Exists, OuterRef, Prefetch, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from vendors import activation_services as lifecycle
from vendors.services import VendorConflictError, VendorNotFoundError, VendorValidationError

from .models import (
    Category,
    OfferReviewStatus as State,
    Product,
    ProductImage,
    ProductVariant,
    VendorOffer,
    VendorOfferEvent,
    VendorOfferPrice,
    VendorOfferReview,
)
from .offer_pricing import _validate_explicit_currency
from .offer_services import _id, _operational_offers
from .pricing import (
    ZERO,
    calculate_price_breakdown,
    get_store_pricing_settings,
    quantize_money,
    resolve_effective_tax_and_inclusivity,
    to_finite_decimal,
)
from .services import (
    get_public_valid_category_ids,
    load_category_visibility_map,
    validate_catalog_item_visibility,
)

Action = VendorOfferEvent.Action
_ALLOWED_SORTS = frozenset({"name", "price_asc", "price_desc", "newest"})
_MAX_PAGE_SIZE = 100


# Public Seller DTO
@dataclass(frozen=True, slots=True)
class PublicSellerDTO:
    vendor_id: UUID
    store_name: str | None
    slug: str | None


# Public Image DTO
@dataclass(frozen=True, slots=True)
class PublicImageDTO:
    id: UUID
    url: str
    alt_text: str
    is_primary: bool
    display_order: int
    variant_id: UUID | None


# Public Offer Price DTO
@dataclass(frozen=True, slots=True)
class PublicOfferPriceDTO:
    offer_price_id: UUID
    currency: str
    quantity: int
    applied_bulk_tier_id: UUID | None
    mrp: Decimal
    unit_selling_price: Decimal
    unit_base_price: Decimal
    unit_tax_amount: Decimal
    unit_final_price: Decimal
    unit_discount_amount: Decimal
    discount_percentage: Decimal
    tax_rate_code: str | None
    tax_percentage: Decimal
    is_tax_inclusive: bool
    line_base_price: Decimal
    line_tax_amount: Decimal
    line_final_price: Decimal
    line_discount_amount: Decimal


# Public Stock Availability DTO
@dataclass(frozen=True, slots=True)
class PublicStockAvailabilityDTO:
    """Strictly public availability summary — zero warehouse IDs, balances, or reservations."""

    stock_status: str
    in_stock: bool
    available_for_requested_quantity: bool


# Customer Offer DTO
@dataclass(frozen=True, slots=True)
class CustomerOfferDTO:
    offer_id: UUID
    product_id: UUID
    variant_id: UUID | None
    seller_sku: str
    seller: PublicSellerDTO
    price: PublicOfferPriceDTO
    is_catalog_eligible: bool
    is_customer_purchasable: bool
    stock_availability: PublicStockAvailabilityDTO | None = None


# Customer Offer Eligibility Result
@dataclass(frozen=True, slots=True)
class CustomerOfferEligibilityResult:
    offer_id: UUID
    vendor_id: UUID
    is_eligible: bool
    is_customer_purchasable: bool
    blocking_reasons: tuple[str, ...]


# Product Price Summary DTO
@dataclass(frozen=True, slots=True)
class ProductPriceSummaryDTO:
    currency: str
    quantity: int
    min_price: Decimal
    max_price: Decimal
    eligible_seller_count: int


# Customer Variant DTO
@dataclass(frozen=True, slots=True)
class CustomerVariantDTO:
    id: UUID
    sku: str
    attributes: dict
    display_order: int
    price_summary: ProductPriceSummaryDTO | None
    images: tuple[PublicImageDTO, ...]
    stock_availability: PublicStockAvailabilityDTO | None = None


# Customer Product Card DTO
@dataclass(frozen=True, slots=True)
class CustomerProductCardDTO:
    id: UUID
    name: str
    slug: str
    sku: str
    category_id: UUID
    category_name: str
    brand_id: UUID | None
    brand_name: str | None
    primary_image_url: str | None
    price_summary: ProductPriceSummaryDTO
    stock_availability: PublicStockAvailabilityDTO | None = None


# Customer Product Page DTO
@dataclass(frozen=True, slots=True)
class CustomerProductPageDTO:
    results: tuple[CustomerProductCardDTO, ...]
    total_count: int
    page: int
    page_size: int


# Customer Product Detail DTO
@dataclass(frozen=True, slots=True)
class CustomerProductDetailDTO:
    id: UUID
    name: str
    slug: str
    sku: str
    description: str
    attributes: dict
    category: dict
    brand: dict | None
    images: tuple[PublicImageDTO, ...]
    variants: tuple[CustomerVariantDTO, ...]
    offers: tuple[CustomerOfferDTO, ...]
    price_summary: ProductPriceSummaryDTO | None
    is_customer_purchasable: bool
    stock_availability: PublicStockAvailabilityDTO | None = None


# Selected Customer Offer DTO
@dataclass(frozen=True, slots=True)
class SelectedCustomerOfferDTO:
    offer_id: UUID
    vendor_id: UUID
    product_id: UUID
    variant_id: UUID | None
    seller_sku: str
    seller: PublicSellerDTO
    price: PublicOfferPriceDTO
    as_of: datetime
    is_price_reservation: bool
    is_customer_purchasable: bool
    stock_availability: PublicStockAvailabilityDTO | None = None


# Validate Eval Args
def _validate_eval_args(*, currency: str, quantity: int, as_of: datetime | None):
    if type(quantity) is not int or quantity < 1:
        raise VendorValidationError("Quantity must be a positive integer.", code="INVALID_QUANTITY")
    store_settings = get_store_pricing_settings()
    norm_currency = _validate_explicit_currency(currency, store_settings=store_settings)
    now = as_of or timezone.now()
    if timezone.is_naive(now):
        raise VendorValidationError("as_of must be timezone-aware.", code="INVALID_TIMESTAMP")
    return store_settings, norm_currency, now


# Resolve Active Price From Prefetched
def _resolve_active_price_from_prefetched(
    offer: VendorOffer,
    *,
    currency: str,
    quantity: int,
    now: datetime,
    store_settings: dict,
) -> PublicOfferPriceDTO | None:
    prices = getattr(offer, "active_prices", None)
    if prices is None:
        prices = (
            VendorOfferPrice.objects.filter(offer_id=offer.pk, currency=currency, is_active=True)
            .filter(Q(effective_from__isnull=True) | Q(effective_from__lte=now))
            .filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now))
            .select_related("tax_rate")
            .prefetch_related("bulk_tiers")
        )
    price = None
    for candidate in prices:
        if candidate.currency != currency or not candidate.is_active:
            continue
        if candidate.effective_from is not None and candidate.effective_from > now:
            continue
        if candidate.effective_until is not None and candidate.effective_until <= now:
            continue
        price = candidate
        break
    if price is None:
        return None

    matched_tier = None
    for tier in price.bulk_tiers.all():
        if not tier.is_active:
            continue
        if tier.min_quantity <= quantity and (tier.max_quantity is None or quantity <= tier.max_quantity):
            if matched_tier is None or tier.min_quantity > matched_tier.min_quantity:
                matched_tier = tier

    unit_selling = matched_tier.unit_selling_price if matched_tier is not None else price.selling_price
    eff_rate, eff_inclusive = resolve_effective_tax_and_inclusivity(
        tax_rate=price.tax_rate if price.tax_rate_id else None,
        is_tax_inclusive=price.is_tax_inclusive,
        store_settings=store_settings,
    )
    breakdown = calculate_price_breakdown(
        mrp=price.mrp,
        selling_price=unit_selling,
        tax_percentage=eff_rate,
        is_tax_inclusive=eff_inclusive,
        currency=price.currency,
    )
    if breakdown["final_price"] > price.mrp:
        return None

    qty_dec = Decimal(quantity)
    if eff_inclusive:
        line_final = quantize_money(breakdown["final_price"] * qty_dec)
        line_base = quantize_money(breakdown["base_price"] * qty_dec)
        line_tax = line_final - line_base
    else:
        line_base = quantize_money(breakdown["base_price"] * qty_dec)
        line_tax = quantize_money(breakdown["tax_amount"] * qty_dec)
        line_final = line_base + line_tax
    line_discount = max(ZERO, quantize_money(price.mrp * qty_dec) - line_final)

    return PublicOfferPriceDTO(
        offer_price_id=price.pk,
        currency=price.currency,
        quantity=quantity,
        applied_bulk_tier_id=matched_tier.pk if matched_tier is not None else None,
        mrp=breakdown["mrp"],
        unit_selling_price=breakdown["selling_price"],
        unit_base_price=breakdown["base_price"],
        unit_tax_amount=breakdown["tax_amount"],
        unit_final_price=breakdown["final_price"],
        unit_discount_amount=breakdown["discount_amount"],
        discount_percentage=breakdown["discount_percentage"],
        tax_rate_code=price.tax_rate.code if price.tax_rate_id else None,
        tax_percentage=breakdown["tax_percentage"],
        is_tax_inclusive=eff_inclusive,
        line_base_price=line_base,
        line_tax_amount=line_tax,
        line_final_price=line_final,
        line_discount_amount=line_discount,
    )


# Annotated Customer Offers
def _annotated_customer_offers(*, currency: str, now: datetime):
    latest_review = VendorOfferReview.objects.filter(offer_id=OuterRef("pk")).order_by("-revision")
    active_prices = (
        VendorOfferPrice.objects.filter(currency=currency, is_active=True)
        .filter(Q(effective_from__isnull=True) | Q(effective_from__lte=now))
        .filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now))
        .select_related("tax_rate")
        .prefetch_related("bulk_tiers")
    )
    return (
        _operational_offers()
        .annotate(
            review_status=Coalesce(
                Subquery(latest_review.values("status")[:1]),
                Value(State.DRAFT, output_field=CharField()),
            )
        )
        .select_related("vendor", "product__brand", "variant")
        .prefetch_related(Prefetch("prices", queryset=active_prices, to_attr="active_prices"))
    )


# To Public Image
def _to_public_image(img: ProductImage) -> PublicImageDTO:
    return PublicImageDTO(
        id=img.pk,
        url=img.image.url if img.image else "",
        alt_text=img.alt_text,
        is_primary=img.is_primary,
        display_order=img.display_order,
        variant_id=img.variant_id,
    )


# To Public Availability
def _to_public_availability(avail_dto) -> PublicStockAvailabilityDTO:
    if avail_dto is None:
        return PublicStockAvailabilityDTO(
            stock_status="OUT_OF_STOCK", in_stock=False, available_for_requested_quantity=False,
        )
    in_stock = avail_dto.max_single_warehouse_available > 0
    can_fulfill = bool(avail_dto.can_fulfill_from_single_warehouse)
    return PublicStockAvailabilityDTO(
        stock_status="IN_STOCK" if in_stock else "OUT_OF_STOCK",
        in_stock=in_stock,
        available_for_requested_quantity=can_fulfill,
    )


# Aggregate Public Availability
def _aggregate_public_availability(offers: list[CustomerOfferDTO]) -> PublicStockAvailabilityDTO | None:
    if not offers:
        return None
    avails = [o.stock_availability for o in offers if o.stock_availability is not None]
    if not avails:
        return PublicStockAvailabilityDTO(
            stock_status="OUT_OF_STOCK", in_stock=False, available_for_requested_quantity=False,
        )
    in_stock = any(a.in_stock for a in avails)
    can_fulfill = any(a.available_for_requested_quantity for a in avails)
    return PublicStockAvailabilityDTO(
        stock_status="IN_STOCK" if in_stock else "OUT_OF_STOCK",
        in_stock=in_stock,
        available_for_requested_quantity=can_fulfill,
    )


# Attach Bulk Availability
def _attach_bulk_availability(
    offers: list[CustomerOfferDTO], *, quantity: int, now: datetime,
) -> list[CustomerOfferDTO]:
    if not offers:
        return offers
    from inventory.offer_inventory import get_bulk_offer_availability

    avail_map = get_bulk_offer_availability(
        offer_ids=[o.offer_id for o in offers], requested_quantity=quantity, now=now,
    )
    return [
        CustomerOfferDTO(
            offer_id=o.offer_id,
            product_id=o.product_id,
            variant_id=o.variant_id,
            seller_sku=o.seller_sku,
            seller=o.seller,
            price=o.price,
            is_catalog_eligible=o.is_catalog_eligible,
            is_customer_purchasable=False,
            stock_availability=_to_public_availability(avail_map.get(o.offer_id)),
        )
        for o in offers
    ]


# Build Price Summary
def _build_price_summary(offers: list[CustomerOfferDTO], *, currency: str, quantity: int) -> ProductPriceSummaryDTO | None:
    if not offers:
        return None
    prices = [o.price.unit_final_price for o in offers]
    seller_ids = {o.seller.vendor_id for o in offers}
    return ProductPriceSummaryDTO(
        currency=currency,
        quantity=quantity,
        min_price=min(prices),
        max_price=max(prices),
        eligible_seller_count=len(seller_ids),
    )


# Category Subtree IDs
def _category_subtree_ids(root_category_id: UUID, valid_ids: set[UUID]) -> set[UUID]:
    if root_category_id not in valid_ids:
        return set()
    children_map: dict[UUID | None, list[UUID]] = {}
    for cid, parent_id in Category.objects.filter(pk__in=valid_ids).values_list("id", "parent_id"):
        children_map.setdefault(parent_id, []).append(cid)
    result: set[UUID] = set()
    stack = [root_category_id]
    while stack:
        current = stack.pop()
        if current in result:
            continue
        result.add(current)
        stack.extend(children_map.get(current, ()))
    return result


# Customer Offer Visibility & Eligibility Gate
def evaluate_customer_offer_eligibility(
    *,
    offer_id,
    currency: str,
    quantity: int = 1,
    as_of: datetime | None = None,
) -> CustomerOfferEligibilityResult:
    """Centralized eligibility check separating catalog visibility from purchasing."""
    store_settings, norm_currency, now = _validate_eval_args(currency=currency, quantity=quantity, as_of=as_of)
    oid = _id(offer_id)
    offer = _annotated_customer_offers(currency=norm_currency, now=now).filter(pk=oid).first()
    if offer is None:
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")

    reasons: list[str] = []
    if offer.review_status != State.APPROVED:
        reasons.append("OFFER_NOT_APPROVED")
    if getattr(offer, "seller_event", None) == Action.DEACTIVATE:
        reasons.append("OFFER_SELLER_DISABLED")
    if getattr(offer, "admin_event", None) == Action.SUSPEND:
        reasons.append("OFFER_ADMIN_SUSPENDED")

    category_map = load_category_visibility_map()
    visible, _ = validate_catalog_item_visibility(offer.product, offer.variant, category_map=category_map)
    if not visible:
        reasons.append("MASTER_TARGET_UNAVAILABLE")

    if not lifecycle.can_vendor_sell(offer.vendor_id, as_of=now).can_sell:
        reasons.append("VENDOR_NOT_ELIGIBLE")

    price = _resolve_active_price_from_prefetched(
        offer, currency=norm_currency, quantity=quantity, now=now, store_settings=store_settings,
    )
    if price is None:
        reasons.append("VALID_OFFER_PRICE_UNAVAILABLE")

    return CustomerOfferEligibilityResult(
        offer_id=offer.pk,
        vendor_id=offer.vendor_id,
        is_eligible=not reasons,
        is_customer_purchasable=False,
        blocking_reasons=tuple(reasons),
    )


# Filter Eligible Offers
def _filter_eligible_offers(
    raw_offers,
    *,
    currency: str,
    quantity: int,
    now: datetime,
    store_settings: dict,
    category_map: dict | None = None,
    vendor_elig_cache: dict[UUID, bool] | None = None,
) -> list[CustomerOfferDTO]:
    candidates = [
        o for o in raw_offers
        if o.review_status == State.APPROVED
        and getattr(o, "seller_event", None) != Action.DEACTIVATE
        and getattr(o, "admin_event", None) != Action.SUSPEND
    ]
    if not candidates:
        return []

    if category_map is None:
        category_map = load_category_visibility_map()
    if vendor_elig_cache is None:
        vendor_elig_cache = {}
    for vid in {o.vendor_id for o in candidates}:
        if vid not in vendor_elig_cache:
            vendor_elig_cache[vid] = lifecycle.can_vendor_sell(vid, as_of=now).can_sell

    eligible: list[CustomerOfferDTO] = []
    for offer in candidates:
        if not vendor_elig_cache[offer.vendor_id]:
            continue
        if not validate_catalog_item_visibility(offer.product, offer.variant, category_map=category_map)[0]:
            continue
        price = _resolve_active_price_from_prefetched(
            offer, currency=currency, quantity=quantity, now=now, store_settings=store_settings,
        )
        if price is None:
            continue
        eligible.append(
            CustomerOfferDTO(
                offer_id=offer.pk,
                product_id=offer.product_id,
                variant_id=offer.variant_id,
                seller_sku=offer.seller_sku,
                seller=PublicSellerDTO(
                    vendor_id=offer.vendor_id,
                    store_name=offer.vendor.store_name,
                    slug=offer.vendor.slug,
                ),
                price=price,
                is_catalog_eligible=True,
                is_customer_purchasable=False,
            )
        )
    # Deterministic sort by resolved tax-inclusive final unit price, then offer_id.
    eligible.sort(key=lambda o: (o.price.unit_final_price, str(o.offer_id)))
    return eligible


# Get Eligible Offers For Product
def get_eligible_offers_for_product(
    *,
    product_id,
    currency: str,
    variant_id=None,
    quantity: int = 1,
    as_of: datetime | None = None,
) -> tuple[CustomerOfferDTO, ...]:
    """Return eligible vendor offers for an exact product (and optional variant)."""
    store_settings, norm_currency, now = _validate_eval_args(currency=currency, quantity=quantity, as_of=as_of)
    pid = _id(product_id)
    qs = _annotated_customer_offers(currency=norm_currency, now=now).filter(product_id=pid)
    if variant_id is not None:
        qs = qs.filter(variant_id=_id(variant_id))
    else:
        qs = qs.filter(variant__isnull=True)
    eligible = _filter_eligible_offers(
        qs, currency=norm_currency, quantity=quantity, now=now, store_settings=store_settings,
    )
    return tuple(_attach_bulk_availability(eligible, quantity=quantity, now=now))


# Aggregate Product Prices
def aggregate_product_prices(
    *,
    product_id,
    currency: str,
    variant_id=None,
    quantity: int = 1,
    as_of: datetime | None = None,
    eligible_offers: tuple[CustomerOfferDTO, ...] | list[CustomerOfferDTO] | None = None,
) -> ProductPriceSummaryDTO | None:
    """Compute min/max resolved tax-inclusive price and seller count (no ProductPrice fallback)."""
    _, norm_currency, now = _validate_eval_args(currency=currency, quantity=quantity, as_of=as_of)
    offers = (
        list(eligible_offers)
        if eligible_offers is not None
        else list(
            get_eligible_offers_for_product(
                product_id=product_id, currency=norm_currency, variant_id=variant_id, quantity=quantity, as_of=now,
            )
        )
    )
    return _build_price_summary(offers, currency=norm_currency, quantity=quantity)


# Customer Marketplace Product Discovery
def list_customer_products(
    *,
    currency: str,
    category_id=None,
    brand_id=None,
    search: str = "",
    attributes: dict | None = None,
    min_price=None,
    max_price=None,
    sort: str = "name",
    quantity: int = 1,
    as_of: datetime | None = None,
    page: int = 1,
    page_size: int = 20,
) -> CustomerProductPageDTO:
    """Discover deduplicated visible master products that have >= 1 eligible marketplace offer."""
    if sort not in _ALLOWED_SORTS:
        raise VendorValidationError("Unsupported sort option.", code="INVALID_SORT")
    if type(page) is not int or page < 1:
        raise VendorValidationError("page must be a positive integer.", code="INVALID_PAGINATION")
    if type(page_size) is not int or page < 1 or page_size > _MAX_PAGE_SIZE:
        raise VendorValidationError(f"page_size must be between 1 and {_MAX_PAGE_SIZE}.", code="INVALID_PAGINATION")
    if not isinstance(search, str) or len(search) > 255 or "\x00" in search:
        raise VendorValidationError("Invalid search query.", code="INVALID_SEARCH")

    store_settings, norm_currency, now = _validate_eval_args(currency=currency, quantity=quantity, as_of=as_of)

    try:
        min_p = to_finite_decimal(min_price, "min_price") if min_price is not None else None
        max_p = to_finite_decimal(max_price, "max_price") if max_price is not None else None
    except ValidationError as exc:
        raise VendorValidationError("Invalid price filter.", code="INVALID_PRICE_FILTER") from exc
    if min_p is not None and max_p is not None and min_p > max_p:
        raise VendorValidationError("min_price cannot exceed max_price.", code="INVALID_PRICE_RANGE")

    category_map = load_category_visibility_map()
    valid_cat_ids = set(get_public_valid_category_ids())
    if category_id is not None:
        subtree = _category_subtree_ids(_id(category_id), valid_cat_ids)
        if not subtree:
            return CustomerProductPageDTO(results=(), total_count=0, page=page, page_size=page_size)
        valid_cat_ids = subtree

    # EXISTS subquery guarantees zero duplicate master rows when multiple sellers list the same product.
    price_exists = (
        VendorOfferPrice.objects.filter(offer_id=OuterRef("pk"), currency=norm_currency, is_active=True)
        .filter(Q(effective_from__isnull=True) | Q(effective_from__lte=now))
        .filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now))
    )
    offer_exists = VendorOffer.objects.filter(product_id=OuterRef("pk")).filter(Exists(price_exists))

    qs = (
        Product.objects.filter(
            Q(brand__isnull=True) | Q(brand__is_active=True),
            is_active=True,
            category_id__in=valid_cat_ids,
        )
        .filter(Exists(offer_exists))
        .select_related("category", "brand")
        .prefetch_related(
            Prefetch(
                "images",
                queryset=ProductImage.objects.filter(variant__isnull=True, is_primary=True).order_by("display_order", "id"),
                to_attr="primary_images",
            ),
            Prefetch(
                "vendor_offers",
                queryset=_annotated_customer_offers(currency=norm_currency, now=now),
                to_attr="annotated_offers",
            ),
        )
    )
    if brand_id is not None:
        qs = qs.filter(brand_id=_id(brand_id))
    term = search.strip()
    if term:
        qs = qs.filter(
            Q(name__icontains=term)
            | Q(slug__icontains=term)
            | Q(sku__icontains=term)
            | Q(variants__is_active=True, variants__sku__icontains=term)
        ).distinct()
    if attributes is not None:
        if not isinstance(attributes, dict):
            raise VendorValidationError("attributes filter must be a dict.", code="INVALID_ATTRIBUTES")
        if attributes:
            qs = qs.filter(attributes__contains=attributes)

    vendor_elig_cache: dict[UUID, bool] = {}
    pending_products: list[tuple[Product, list[CustomerOfferDTO], ProductPriceSummaryDTO]] = []
    all_eligible_offers: list[CustomerOfferDTO] = []
    for product in qs.order_by("name", "id"):
        eligible_offers = _filter_eligible_offers(
            getattr(product, "annotated_offers", ()),
            currency=norm_currency,
            quantity=quantity,
            now=now,
            store_settings=store_settings,
            category_map=category_map,
            vendor_elig_cache=vendor_elig_cache,
        )
        summary = _build_price_summary(eligible_offers, currency=norm_currency, quantity=quantity)
        if summary is None:
            continue
        if min_p is not None and summary.min_price < min_p:
            continue
        if max_p is not None and summary.min_price > max_p:
            continue
        pending_products.append((product, eligible_offers, summary))
        all_eligible_offers.extend(eligible_offers)

    # Single batched inventory availability lookup across all matched offers (zero N+1!).
    avail_by_offer: dict[UUID, PublicStockAvailabilityDTO] = {}
    if all_eligible_offers:
        enriched = _attach_bulk_availability(all_eligible_offers, quantity=quantity, now=now)
        avail_by_offer = {o.offer_id: o.stock_availability for o in enriched if o.stock_availability is not None}

    cards: list[tuple[CustomerProductCardDTO, datetime]] = []
    for product, eligible_offers, summary in pending_products:
        prod_offers = [
            CustomerOfferDTO(
                offer_id=o.offer_id, product_id=o.product_id, variant_id=o.variant_id,
                seller_sku=o.seller_sku, seller=o.seller, price=o.price,
                is_catalog_eligible=o.is_catalog_eligible, is_customer_purchasable=False,
                stock_availability=avail_by_offer.get(o.offer_id),
            )
            for o in eligible_offers
        ]
        primary_imgs = getattr(product, "primary_images", ())
        primary_url = primary_imgs[0].image.url if primary_imgs and primary_imgs[0].image else None
        cards.append(
            (
                CustomerProductCardDTO(
                    id=product.pk,
                    name=product.name,
                    slug=product.slug,
                    sku=product.sku,
                    category_id=product.category_id,
                    category_name=product.category.name,
                    brand_id=product.brand_id,
                    brand_name=product.brand.name if product.brand_id else None,
                    primary_image_url=primary_url,
                    price_summary=summary,
                    stock_availability=_aggregate_public_availability(prod_offers),
                ),
                product.created_at,
            )
        )

    if sort == "name":
        cards.sort(key=lambda item: (item[0].name.lower(), str(item[0].id)))
    elif sort == "price_asc":
        cards.sort(key=lambda item: (item[0].price_summary.min_price, str(item[0].id)))
    elif sort == "price_desc":
        cards.sort(key=lambda item: (-item[0].price_summary.min_price, str(item[0].id)))
    elif sort == "newest":
        cards.sort(key=lambda item: (-item[1].timestamp(), str(item[0].id)))

    total = len(cards)
    start = (page - 1) * page_size
    page_items = tuple(item[0] for item in cards[start:start + page_size])
    return CustomerProductPageDTO(results=page_items, total_count=total, page=page, page_size=page_size)


# Get Customer Product Detail
def get_customer_product_detail(
    *,
    product_id,
    currency: str,
    variant_id=None,
    quantity: int = 1,
    as_of: datetime | None = None,
) -> CustomerProductDetailDTO:
    """Return strictly public master product detail, eligible variants, offers, and price summaries."""
    store_settings, norm_currency, now = _validate_eval_args(currency=currency, quantity=quantity, as_of=as_of)
    pid = _id(product_id)
    product = (
        Product.objects.filter(
            Q(brand__isnull=True) | Q(brand__is_active=True),
            pk=pid,
            is_active=True,
            category_id__in=get_public_valid_category_ids(),
        )
        .select_related("category", "brand")
        .prefetch_related(
            Prefetch("images", queryset=ProductImage.objects.order_by("display_order", "id"), to_attr="all_images"),
            Prefetch(
                "variants",
                queryset=ProductVariant.objects.filter(is_active=True).order_by("display_order", "id"),
                to_attr="active_variants",
            ),
            Prefetch(
                "vendor_offers",
                queryset=_annotated_customer_offers(currency=norm_currency, now=now),
                to_attr="annotated_offers",
            ),
        )
        .first()
    )
    if product is None:
        raise VendorNotFoundError("Product not found.", code="PRODUCT_UNAVAILABLE")

    category_map = load_category_visibility_map()
    vendor_elig_cache: dict[UUID, bool] = {}
    all_eligible = _attach_bulk_availability(
        _filter_eligible_offers(
            getattr(product, "annotated_offers", ()),
            currency=norm_currency,
            quantity=quantity,
            now=now,
            store_settings=store_settings,
            category_map=category_map,
            vendor_elig_cache=vendor_elig_cache,
        ),
        quantity=quantity,
        now=now,
    )

    all_images = getattr(product, "all_images", ())
    product_images = tuple(_to_public_image(i) for i in all_images if i.variant_id is None)
    images_by_variant: dict[UUID, list[PublicImageDTO]] = {}
    for img in all_images:
        if img.variant_id is not None:
            images_by_variant.setdefault(img.variant_id, []).append(_to_public_image(img))

    offers_by_variant: dict[UUID | None, list[CustomerOfferDTO]] = {}
    for offer in all_eligible:
        offers_by_variant.setdefault(offer.variant_id, []).append(offer)

    variants = tuple(
        CustomerVariantDTO(
            id=v.pk,
            sku=v.sku,
            attributes=v.attributes,
            display_order=v.display_order,
            price_summary=_build_price_summary(
                offers_by_variant.get(v.pk, []), currency=norm_currency, quantity=quantity,
            ),
            images=tuple(images_by_variant.get(v.pk, ())),
            stock_availability=_aggregate_public_availability(offers_by_variant.get(v.pk, [])),
        )
        for v in getattr(product, "active_variants", ())
    )

    if variant_id is not None:
        vid = _id(variant_id)
        if not any(v.id == vid for v in variants):
            raise VendorNotFoundError("Variant not available.", code="VARIANT_UNAVAILABLE")
        scoped_offers = tuple(offers_by_variant.get(vid, ()))
    else:
        scoped_offers = tuple(all_eligible)

    return CustomerProductDetailDTO(
        id=product.pk,
        name=product.name,
        slug=product.slug,
        sku=product.sku,
        description=product.description,
        attributes=product.attributes,
        category={"id": product.category_id, "name": product.category.name, "slug": product.category.slug},
        brand=(
            {"id": product.brand_id, "name": product.brand.name, "slug": product.brand.slug}
            if product.brand_id
            else None
        ),
        images=product_images,
        variants=variants,
        offers=scoped_offers,
        price_summary=_build_price_summary(list(scoped_offers), currency=norm_currency, quantity=quantity),
        is_customer_purchasable=False,
        stock_availability=_aggregate_public_availability(list(scoped_offers)),
    )


# Select Customer Offer
def select_customer_offer(
    *,
    offer_id,
    product_id,
    currency: str,
    variant_id=None,
    quantity: int = 1,
    as_of: datetime | None = None,
) -> SelectedCustomerOfferDTO:
    """Validate and resolve a specific customer-selected VendorOffer for future cart integration.

    Does not reserve inventory, create cart items, or guarantee a purchase/price lock.
    """
    store_settings, norm_currency, now = _validate_eval_args(currency=currency, quantity=quantity, as_of=as_of)
    oid = _id(offer_id)
    pid = _id(product_id)
    vid = _id(variant_id) if variant_id is not None else None

    offer = _annotated_customer_offers(currency=norm_currency, now=now).filter(pk=oid).first()
    if offer is None:
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
    if offer.product_id != pid or offer.variant_id != vid:
        raise VendorConflictError("Offer does not match requested product or variant.", code="OFFER_TARGET_MISMATCH")

    eligible = _filter_eligible_offers(
        [offer],
        currency=norm_currency,
        quantity=quantity,
        now=now,
        store_settings=store_settings,
    )
    if not eligible:
        raise VendorConflictError("Selected offer is not currently eligible.", code="OFFER_NOT_ELIGIBLE")
    from inventory.offer_inventory import resolve_offer_availability

    dto = eligible[0]
    pub_avail = _to_public_availability(
        resolve_offer_availability(offer_id=dto.offer_id, requested_quantity=quantity, now=now)
    )
    return SelectedCustomerOfferDTO(
        offer_id=dto.offer_id,
        vendor_id=dto.seller.vendor_id,
        product_id=dto.product_id,
        variant_id=dto.variant_id,
        seller_sku=dto.seller_sku,
        seller=dto.seller,
        price=dto.price,
        as_of=now,
        is_price_reservation=False,
        is_customer_purchasable=False,
        stock_availability=pub_avail,
    )
