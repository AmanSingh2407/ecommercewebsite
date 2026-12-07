"""Pricing calculation, StoreConfig resolution, and safe upsert helpers for Catalog.

Monetary Rounding Policy:
- Uses Python Decimal with ROUND_HALF_UP quantized to 2 decimal places (0.01).
- MRP represents the maximum tax-inclusive retail price ceiling.
- Tax-inclusive breakdown:
    final_price = selling_price
    base_price  = round(final_price / (1 + rate / 100), 2)
    tax_amount  = final_price - base_price
- Tax-exclusive breakdown:
    base_price  = selling_price
    tax_amount  = round(base_price * rate / 100, 2)
    final_price = base_price + tax_amount
- Discount comparison is always computed against MRP vs final payable price:
    discount_amount     = max(0.00, mrp - final_price)
    discount_percentage = round((discount_amount / mrp) * 100, 2)  [or 0.00 when mrp == 0]
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from catalog.models import (
    Product,
    ProductPrice,
    ProductVariant,
    TaxRate,
    validate_iso_4217_currency,
)
from store.models import StoreConfig


CENT_QUANT = Decimal("0.01")
ZERO = Decimal("0.00")
HUNDRED = Decimal("100.00")
ONE = Decimal("1.00")


def quantize_money(amount: Decimal) -> Decimal:
    """Round a finite Decimal monetary value to 2 decimal places (ROUND_HALF_UP)."""
    try:
        return amount.quantize(CENT_QUANT, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValidationError("Calculated monetary amount exceeds supported precision.") from exc


def to_finite_decimal(value, field_name: str) -> Decimal:
    """Convert incoming numeric/string value into a non-negative finite Decimal."""
    if isinstance(value, bool):
        raise ValidationError({field_name: f"'{field_name}' cannot be a boolean."})
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationError({field_name: f"Invalid decimal value for '{field_name}'."}) from exc
    if not dec.is_finite():
        raise ValidationError({field_name: f"'{field_name}' must be a finite decimal number."})
    if dec < ZERO:
        raise ValidationError({field_name: f"'{field_name}' cannot be negative."})
    return quantize_money(dec)


def get_store_pricing_settings() -> dict:
    """Read StoreConfig default currency, allowed currencies policy, and tax defaults."""
    configs = list(StoreConfig.objects.only("currency", "tax_configuration")[:2])
    if len(configs) > 1:
        raise ValidationError(
            "Multiple StoreConfig rows found; expected a single store configuration."
        )

    if not configs:
        return {
            "currency": "INR",
            "allowed_currencies": None,
            "prices_include_tax": False,
            "default_rate": ZERO,
        }

    config = configs[0]
    store_currency = validate_iso_4217_currency(config.currency or "INR")
    tax_cfg = config.tax_configuration or {}
    if not isinstance(tax_cfg, dict):
        raise ValidationError("StoreConfig.tax_configuration must be a JSON object.")

    prices_include_tax = tax_cfg.get(
        "prices_include_tax",
        tax_cfg.get("include_tax", False),
    )
    if not isinstance(prices_include_tax, bool):
        raise ValidationError("StoreConfig 'prices_include_tax' must be a boolean.")

    raw_rate = tax_cfg.get("default_rate", tax_cfg.get("default_tax_rate"))
    if raw_rate is None or raw_rate == "":
        default_rate = ZERO
    else:
        default_rate = to_finite_decimal(raw_rate, "default_rate")
        if default_rate > HUNDRED:
            raise ValidationError("StoreConfig default tax rate must be between 0 and 100.")

    allowed_currencies = None
    raw_allowed = tax_cfg.get("allowed_currencies")
    if raw_allowed is not None:
        if not isinstance(raw_allowed, list) or not raw_allowed:
            raise ValidationError(
                "StoreConfig 'allowed_currencies' must be a non-empty list of ISO 4217 codes."
            )
        normalized_allowed = frozenset(validate_iso_4217_currency(c) for c in raw_allowed)
        allowed_currencies = normalized_allowed | {store_currency}

    return {
        "currency": store_currency,
        "allowed_currencies": allowed_currencies,
        "prices_include_tax": prices_include_tax,
        "default_rate": default_rate,
    }


def validate_currency_for_store(
    currency: str | None = None,
    *,
    store_settings: dict | None = None,
) -> str:
    """Validate ISO 4217 2-decimal currency against StoreConfig defaults and policy."""
    settings = store_settings if store_settings is not None else get_store_pricing_settings()
    if currency is None or (isinstance(currency, str) and not currency.strip()):
        return settings["currency"]

    normalized = validate_iso_4217_currency(currency)
    allowed = settings.get("allowed_currencies")
    if allowed is not None and normalized not in allowed:
        raise ValidationError(
            {
                "currency": (
                    f"Currency '{normalized}' is not permitted by StoreConfig "
                    f"(allowed: {', '.join(sorted(allowed))})."
                )
            }
        )
    return normalized


def resolve_effective_tax_and_inclusivity(
    *,
    tax_rate: TaxRate | None = None,
    is_tax_inclusive: bool | None = None,
    store_settings: dict | None = None,
) -> tuple[Decimal, bool]:
    """Resolve effective tax percentage and inclusivity using StoreConfig fallback when needed."""
    settings = None
    if tax_rate is None or is_tax_inclusive is None:
        settings = store_settings if store_settings is not None else get_store_pricing_settings()

    if tax_rate is not None:
        rate_pct = quantize_money(tax_rate.rate_percentage)
    else:
        rate_pct = settings["default_rate"]

    if is_tax_inclusive is not None:
        inclusive = is_tax_inclusive
    else:
        inclusive = settings["prices_include_tax"]

    return rate_pct, inclusive


def calculate_price_breakdown(
    *,
    mrp: Decimal,
    selling_price: Decimal,
    tax_percentage: Decimal = ZERO,
    is_tax_inclusive: bool = False,
    currency: str = "INR",
) -> dict:
    """Calculate dynamic base price, tax amount, final price, and discount vs MRP."""
    mrp_dec = to_finite_decimal(mrp, "mrp")
    selling_dec = to_finite_decimal(selling_price, "selling_price")
    rate_dec = to_finite_decimal(tax_percentage, "tax_percentage")
    if rate_dec > HUNDRED:
        raise ValidationError({"tax_percentage": "Tax percentage must be between 0.00 and 100.00."})

    if is_tax_inclusive:
        final_price = selling_dec
        if rate_dec == ZERO:
            base_price = final_price
            tax_amount = ZERO
        else:
            divisor = ONE + (rate_dec / HUNDRED)
            base_price = quantize_money(final_price / divisor)
            tax_amount = final_price - base_price
    else:
        base_price = selling_dec
        if rate_dec == ZERO:
            tax_amount = ZERO
        else:
            tax_amount = quantize_money((base_price * rate_dec) / HUNDRED)
        final_price = base_price + tax_amount

    discount_amount = max(ZERO, mrp_dec - final_price)
    if mrp_dec > ZERO and discount_amount > ZERO:
        discount_percentage = quantize_money((discount_amount / mrp_dec) * HUNDRED)
    else:
        discount_percentage = ZERO

    return {
        "currency": currency,
        "mrp": mrp_dec,
        "selling_price": selling_dec,
        "base_price": base_price,
        "tax_percentage": rate_dec,
        "tax_amount": tax_amount,
        "is_tax_inclusive": bool(is_tax_inclusive),
        "final_price": final_price,
        "discount_amount": discount_amount,
        "discount_percentage": discount_percentage,
    }


def serialize_product_price(
    price_obj: ProductPrice | None,
    *,
    store_settings: dict | None = None,
    include_inactive: bool = False,
) -> dict | None:
    """Build API pricing representation from a prefetched ProductPrice instance."""
    if price_obj is None:
        return None
    if not include_inactive and not price_obj.is_active:
        return None

    rate_pct, inclusive = resolve_effective_tax_and_inclusivity(
        tax_rate=price_obj.tax_rate if price_obj.tax_rate_id else None,
        is_tax_inclusive=price_obj.is_tax_inclusive,
        store_settings=store_settings,
    )
    breakdown = calculate_price_breakdown(
        mrp=price_obj.mrp,
        selling_price=price_obj.selling_price,
        tax_percentage=rate_pct,
        is_tax_inclusive=inclusive,
        currency=price_obj.currency,
    )
    breakdown["id"] = str(price_obj.pk)
    breakdown["tax_rate"] = str(price_obj.tax_rate_id) if price_obj.tax_rate_id else None
    breakdown["tax_rate_code"] = price_obj.tax_rate.code if price_obj.tax_rate_id else None
    breakdown["is_active"] = price_obj.is_active
    return breakdown


def format_pricing_response(serialized_breakdown: dict | None) -> dict | None:
    """Format Decimal fields inside pricing breakdown to 2-decimal strings for JSON output."""
    if serialized_breakdown is None:
        return None
    return {
        "id": serialized_breakdown["id"],
        "currency": serialized_breakdown["currency"],
        "mrp": f"{serialized_breakdown['mrp']:.2f}",
        "selling_price": f"{serialized_breakdown['selling_price']:.2f}",
        "base_price": f"{serialized_breakdown['base_price']:.2f}",
        "discount_amount": f"{serialized_breakdown['discount_amount']:.2f}",
        "discount_percentage": f"{serialized_breakdown['discount_percentage']:.2f}",
        "tax_rate": serialized_breakdown["tax_rate"],
        "tax_rate_code": serialized_breakdown["tax_rate_code"],
        "tax_percentage": f"{serialized_breakdown['tax_percentage']:.2f}",
        "tax_amount": f"{serialized_breakdown['tax_amount']:.2f}",
        "is_tax_inclusive": serialized_breakdown["is_tax_inclusive"],
        "final_price": f"{serialized_breakdown['final_price']:.2f}",
        "is_active": serialized_breakdown["is_active"],
    }


def select_price_for_currency(
    prices_iterable,
    *,
    currency: str,
    include_inactive: bool = False,
) -> ProductPrice | None:
    """Select exact matching ProductPrice for currency from prefetched records (without parent fallback)."""
    for price in prices_iterable:
        if price.currency == currency and (include_inactive or price.is_active):
            return price
    return None


def compute_variant_price_range(
    variants_iterable,
    *,
    currency: str,
    store_settings: dict | None = None,
) -> dict | None:
    """Compute min/max final payable price across active variants for a single currency."""
    final_prices: list[Decimal] = []
    for variant in variants_iterable:
        if not variant.is_active:
            continue
        var_prices = (
            variant._prefetched_objects_cache["catalog_prices"]
            if hasattr(variant, "_prefetched_objects_cache")
            and "catalog_prices" in variant._prefetched_objects_cache
            else variant.catalog_prices.select_related("tax_rate").all()
        )
        matched = select_price_for_currency(var_prices, currency=currency, include_inactive=False)
        if matched is None:
            continue
        breakdown = serialize_product_price(
            matched,
            store_settings=store_settings,
            include_inactive=False,
        )
        if breakdown is not None:
            final_prices.append(breakdown["final_price"])

    if not final_prices:
        return None

    return {
        "currency": currency,
        "min_price": f"{min(final_prices):.2f}",
        "max_price": f"{max(final_prices):.2f}",
    }


@transaction.atomic
def upsert_product_price(
    *,
    product: Product,
    variant: ProductVariant | None = None,
    mrp: Decimal,
    selling_price: Decimal,
    currency: str | None = None,
    tax_rate: TaxRate | None = None,
    is_tax_inclusive: bool | None = None,
    is_active: bool = True,
) -> ProductPrice:
    """Create or update the single ProductPrice record for (product, variant, currency).

    Executes inside ``transaction.atomic()`` with row-level locking on parent Product
    (and ProductVariant if provided) to prevent concurrent duplicate pricing rows.
    """
    locked_product = Product.objects.select_for_update().get(pk=product.pk)
    locked_variant = None
    if variant is not None:
        locked_variant = ProductVariant.objects.select_for_update().get(pk=variant.pk)
        if locked_variant.product_id != locked_product.pk:
            raise ValidationError(
                {"variant": "Selected variant does not belong to the specified product."}
            )

    store_settings = get_store_pricing_settings()
    resolved_currency = validate_currency_for_store(currency, store_settings=store_settings)

    qs = ProductPrice.objects.select_for_update().filter(
        product=locked_product,
        currency=resolved_currency,
    )
    if locked_variant is not None:
        qs = qs.filter(variant=locked_variant)
    else:
        qs = qs.filter(variant__isnull=True)

    existing = qs.first()
    if existing is None:
        price_obj = ProductPrice(
            product=locked_product,
            variant=locked_variant,
            currency=resolved_currency,
            mrp=mrp,
            selling_price=selling_price,
            tax_rate=tax_rate,
            is_tax_inclusive=is_tax_inclusive,
            is_active=is_active,
        )
    else:
        existing.mrp = mrp
        existing.selling_price = selling_price
        existing.tax_rate = tax_rate
        existing.is_tax_inclusive = is_tax_inclusive
        existing.is_active = is_active
        price_obj = existing

    try:
        price_obj.full_clean()
        price_obj.save()
    except IntegrityError as exc:
        raise ValidationError(
            {"currency": f"Duplicate pricing record exists for currency '{resolved_currency}'."}
        ) from exc

    return price_obj
