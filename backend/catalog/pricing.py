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
import hashlib

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction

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

# Signed 32-bit PostgreSQL advisory lock namespace ("MMPR" -> MindManthan Pricing)
PRICING_ADVISORY_NAMESPACE = 1296912466
STORE_CONFIG_LOCK_OBJID = 0


# Tax Rate Lock Objid
def _tax_rate_lock_objid(tax_rate_id) -> int:
    """Map a TaxRate UUID deterministically to a positive 31-bit integer (1..2^31-1)."""
    digest = hashlib.blake2b(str(tax_rate_id).encode("utf-8"), digest_size=4).digest()
    raw_int = int.from_bytes(digest, "big") & 0x7FFFFFFF
    return raw_int or 1


# Acquire Store Config Lock
def acquire_store_config_lock(*, exclusive: bool = False) -> None:
    """Acquire PostgreSQL transaction-level advisory lock for StoreConfig pricing policy.

    Serializes StoreConfig initial creation and updates (exclusive mode) against all
    TaxRate and ProductPrice writes (shared mode), even when zero StoreConfig rows exist.
    """
    if connection.vendor != "postgresql":
        return
    fn = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {fn}(%s, %s)",
            [PRICING_ADVISORY_NAMESPACE, STORE_CONFIG_LOCK_OBJID],
        )


# Acquire Tax Rate Lock
def acquire_tax_rate_lock(tax_rate_id, *, exclusive: bool = False) -> None:
    """Acquire PostgreSQL transaction-level advisory lock for a specific TaxRate ID."""
    if tax_rate_id is None or connection.vendor != "postgresql":
        return
    fn = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {fn}(%s, %s)",
            [PRICING_ADVISORY_NAMESPACE, _tax_rate_lock_objid(tax_rate_id)],
        )


# Exact Two-Decimal Monetary Rounding
def quantize_money(amount: Decimal) -> Decimal:
    """Round a finite Decimal monetary value to 2 decimal places (ROUND_HALF_UP)."""
    try:
        return amount.quantize(CENT_QUANT, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValidationError("Calculated monetary amount exceeds supported precision.") from exc


# To Finite Decimal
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


# Parse Store Pricing Settings
def parse_store_pricing_settings(currency: str | None, tax_configuration: dict | None) -> dict:
    """Parse and validate StoreConfig currency and tax_configuration without querying DB."""
    store_currency = validate_iso_4217_currency(currency or "INR")
    tax_cfg = tax_configuration or {}
    if not isinstance(tax_cfg, dict):
        raise ValidationError({"tax_configuration": "StoreConfig.tax_configuration must be a JSON object."})

    prices_include_tax = tax_cfg.get(
        "prices_include_tax",
        tax_cfg.get("include_tax", False),
    )
    if not isinstance(prices_include_tax, bool):
        raise ValidationError({"tax_configuration": "StoreConfig 'prices_include_tax' must be a boolean."})

    raw_rate = tax_cfg.get("default_rate", tax_cfg.get("default_tax_rate"))
    if raw_rate is None or raw_rate == "":
        default_rate = ZERO
    else:
        default_rate = to_finite_decimal(raw_rate, "default_rate")
        if default_rate > HUNDRED:
            raise ValidationError({"tax_configuration": "StoreConfig default tax rate must be between 0 and 100."})

    allowed_currencies = None
    raw_allowed = tax_cfg.get("allowed_currencies")
    if raw_allowed is not None:
        if not isinstance(raw_allowed, list) or not raw_allowed:
            raise ValidationError(
                {"tax_configuration": "StoreConfig 'allowed_currencies' must be a non-empty list of ISO 4217 codes."}
            )
        normalized_allowed = frozenset(validate_iso_4217_currency(c) for c in raw_allowed)
        allowed_currencies = normalized_allowed | {store_currency}

    return {
        "currency": store_currency,
        "allowed_currencies": allowed_currencies,
        "prices_include_tax": prices_include_tax,
        "default_rate": default_rate,
    }


# Store Currency & Pricing Configuration
def get_store_pricing_settings() -> dict:
    """Read StoreConfig default currency, allowed currencies policy, and tax defaults."""
    configs = list(StoreConfig.objects.only("currency", "tax_configuration")[:2])
    if len(configs) > 1:
        raise ValidationError(
            "Multiple StoreConfig rows found; expected a single store configuration."
        )

    if not configs:
        return parse_store_pricing_settings("INR", {})

    config = configs[0]
    return parse_store_pricing_settings(config.currency, config.tax_configuration)


# Validate Currency For Store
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


# Resolve Effective Tax And Inclusivity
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


# Authoritative Tax & Price Breakdown Calculation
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


# Validate Price Within MRP
def validate_price_within_mrp(
    *,
    mrp: Decimal,
    selling_price: Decimal,
    tax_rate: TaxRate | None = None,
    is_tax_inclusive: bool | None = None,
    currency: str | None = None,
    store_settings: dict | None = None,
    field_name: str = "selling_price",
) -> dict:
    """Compute breakdown via the authoritative service and verify final_price <= MRP."""
    settings_dict = store_settings if store_settings is not None else get_store_pricing_settings()
    eff_rate, eff_inclusive = resolve_effective_tax_and_inclusivity(
        tax_rate=tax_rate,
        is_tax_inclusive=is_tax_inclusive,
        store_settings=settings_dict,
    )
    breakdown = calculate_price_breakdown(
        mrp=mrp,
        selling_price=selling_price,
        tax_percentage=eff_rate,
        is_tax_inclusive=eff_inclusive,
        currency=currency or settings_dict["currency"],
    )
    if breakdown["final_price"] > breakdown["mrp"]:
        raise ValidationError(
            {
                field_name: (
                    f"Final tax-inclusive price ({breakdown['final_price']}) "
                    f"cannot exceed MRP ({breakdown['mrp']})."
                )
            }
        )
    return breakdown


# Validate Active Prices For Tax Or Store Change
def validate_active_prices_for_tax_or_store_change(
    *,
    tax_rate: TaxRate | None = None,
    store_settings: dict | None = None,
    lock: bool = False,
) -> None:
    """Validate that active ProductPrice and VendorOfferPrice records stay valid.

    Called when updating a TaxRate or StoreConfig so global/tax updates cannot
    push existing active prices (including active bulk tiers) above their MRP
    ceiling or violate currency policy.
    """
    from catalog.models import VendorOfferBulkPriceTier, VendorOfferPrice

    qs = ProductPrice.objects.filter(is_active=True).order_by("pk")
    if tax_rate is not None:
        qs = qs.filter(tax_rate_id=tax_rate.pk)
    if lock:
        qs = qs.select_for_update(of=("self",))
    qs = qs.select_related("tax_rate")

    resolved_settings = store_settings if store_settings is not None else get_store_pricing_settings()
    allowed = resolved_settings.get("allowed_currencies")
    err_key = "rate_percentage" if tax_rate is not None else "tax_configuration"

    for price_obj in qs:
        if tax_rate is None and allowed is not None and price_obj.currency not in allowed:
            raise ValidationError(
                {
                    "tax_configuration": (
                        f"Active pricing record {price_obj.pk} uses currency '{price_obj.currency}', "
                        f"which would be disallowed by updated allowed_currencies."
                    )
                }
            )
        effective_tax = tax_rate if tax_rate is not None else (
            price_obj.tax_rate if price_obj.tax_rate_id else None
        )
        try:
            validate_price_within_mrp(
                mrp=price_obj.mrp,
                selling_price=price_obj.selling_price,
                tax_rate=effective_tax,
                is_tax_inclusive=price_obj.is_tax_inclusive,
                currency=price_obj.currency,
                store_settings=resolved_settings,
                field_name=err_key,
            )
        except ValidationError as exc:
            msg = exc.messages[0] if hasattr(exc, "messages") and exc.messages else str(exc)
            raise ValidationError(
                {
                    err_key: (
                        f"Update rejected because active ProductPrice {price_obj.pk} would become invalid: {msg}"
                    )
                }
            ) from exc

    offer_qs = VendorOfferPrice.objects.filter(is_active=True).order_by("pk")
    if tax_rate is not None:
        offer_qs = offer_qs.filter(tax_rate_id=tax_rate.pk)
    if lock:
        offer_qs = offer_qs.select_for_update(of=("self",))
    offer_qs = offer_qs.select_related("tax_rate")

    for offer_price in offer_qs:
        if tax_rate is None and allowed is not None and offer_price.currency not in allowed:
            raise ValidationError(
                {
                    "tax_configuration": (
                        f"Active VendorOfferPrice {offer_price.pk} uses currency '{offer_price.currency}', "
                        f"which would be disallowed by updated allowed_currencies."
                    )
                }
            )
        effective_tax = tax_rate if tax_rate is not None else (
            offer_price.tax_rate if offer_price.tax_rate_id else None
        )
        try:
            validate_price_within_mrp(
                mrp=offer_price.mrp,
                selling_price=offer_price.selling_price,
                tax_rate=effective_tax,
                is_tax_inclusive=offer_price.is_tax_inclusive,
                currency=offer_price.currency,
                store_settings=resolved_settings,
                field_name=err_key,
            )
        except ValidationError as exc:
            msg = exc.messages[0] if hasattr(exc, "messages") and exc.messages else str(exc)
            raise ValidationError(
                {
                    err_key: (
                        f"Update rejected because active VendorOfferPrice {offer_price.pk} would become invalid: {msg}"
                    )
                }
            ) from exc

        tier_qs = VendorOfferBulkPriceTier.objects.filter(offer_price_id=offer_price.pk, is_active=True).order_by("pk")
        if lock:
            tier_qs = tier_qs.select_for_update(of=("self",))
        for tier in tier_qs:
            try:
                validate_price_within_mrp(
                    mrp=offer_price.mrp,
                    selling_price=tier.unit_selling_price,
                    tax_rate=effective_tax,
                    is_tax_inclusive=offer_price.is_tax_inclusive,
                    currency=offer_price.currency,
                    store_settings=resolved_settings,
                    field_name=err_key,
                )
            except ValidationError as exc:
                msg = exc.messages[0] if hasattr(exc, "messages") and exc.messages else str(exc)
                raise ValidationError(
                    {
                        err_key: (
                            f"Update rejected because active VendorOfferBulkPriceTier {tier.pk} "
                            f"on VendorOfferPrice {offer_price.pk} would become invalid: {msg}"
                        )
                    }
                ) from exc


# Serialize Product Price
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
    if not include_inactive and breakdown["final_price"] > price_obj.mrp:
        return None
    breakdown["id"] = str(price_obj.pk)
    breakdown["tax_rate"] = str(price_obj.tax_rate_id) if price_obj.tax_rate_id else None
    breakdown["tax_rate_code"] = price_obj.tax_rate.code if price_obj.tax_rate_id else None
    breakdown["is_active"] = price_obj.is_active
    return breakdown


# Format Pricing Response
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


# Select Price For Currency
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


# Compute Variant Price Range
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


# Upsert Product Price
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

    Follows the canonical pricing lock hierarchy inside ``transaction.atomic()``:
    StoreConfig advisory (shared) -> StoreConfig row -> TaxRate advisory (shared) ->
    TaxRate row -> Product -> ProductVariant -> ProductPrice.
    """
    acquire_store_config_lock(exclusive=False)
    locked_config = StoreConfig.objects.select_for_update().order_by("id").first()
    store_settings = (
        parse_store_pricing_settings(locked_config.currency, locked_config.tax_configuration)
        if locked_config is not None
        else parse_store_pricing_settings("INR", {})
    )

    locked_tax_rate = None
    if tax_rate is not None:
        acquire_tax_rate_lock(tax_rate.pk, exclusive=False)
        locked_tax_rate = TaxRate.objects.select_for_update().get(pk=tax_rate.pk)

    locked_product = Product.objects.select_for_update().get(pk=product.pk)
    locked_variant = None
    if variant is not None:
        locked_variant = ProductVariant.objects.select_for_update().get(pk=variant.pk)
        if locked_variant.product_id != locked_product.pk:
            raise ValidationError(
                {"variant": "Selected variant does not belong to the specified product."}
            )

    resolved_currency = validate_currency_for_store(currency, store_settings=store_settings)

    qs = ProductPrice.objects.select_for_update(of=("self",)).filter(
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
            tax_rate=locked_tax_rate,
            is_tax_inclusive=is_tax_inclusive,
            is_active=is_active,
        )
    else:
        existing.mrp = mrp
        existing.selling_price = selling_price
        existing.tax_rate = locked_tax_rate
        existing.is_tax_inclusive = is_tax_inclusive
        existing.is_active = is_active
        price_obj = existing

    try:
        price_obj.save()
    except IntegrityError as exc:
        raise ValidationError(
            {"currency": f"Duplicate pricing record exists for currency '{resolved_currency}'."}
        ) from exc

    return price_obj
