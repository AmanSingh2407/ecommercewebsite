"""Read-only business logic and calculation services for universal Shipping Management.

Architectural Contracts (Phase 2C-2):
- Strictly read-only: performs zero inventory reservations, zero order writes, and
  zero DB mutations.
- Reuses ``catalog.pricing`` (Decimal ``ROUND_HALF_UP`` 2-decimal precision, StoreConfig
  currency validation, and tax inclusivity/rate breakdown) and ``store.models.StoreConfig``.
- Evaluates destination serviceability and zone precedence deterministically:
  1. ``EXACT_POSTAL`` (with regional qualifier sub-rank)
  2. ``POSTAL_PREFIX`` (longest matching prefix wins)
  3. ``POSTAL_RANGE`` (narrowest numeric span wins; equal-length digit bounds)
  4. ``COUNTRY_STATE`` (city+state > state > country-wide)
  At equal specificity, explicit exclusions (``is_serviceable=False``) override
  inclusions, followed by lowest ``ShippingZone.priority``, then deterministic UUID tie-break.
- ``shipping_charge`` monetary semantics:
  - When ``is_tax_inclusive=True`` (tax-inclusive pricing), ``shipping_charge`` ALREADY
    includes ``shipping_tax_amount`` (``base + shipping_tax_amount == shipping_charge``), so
    ``total_shipping_cost`` does NOT add ``shipping_tax_amount`` a second time.
  - When ``is_tax_inclusive=False`` (tax-exclusive pricing), ``shipping_tax_amount`` is
    added on top of ``shipping_charge``.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
import re
from uuid import UUID

from django.core.exceptions import ValidationError

from catalog.pricing import (
    ZERO,
    calculate_price_breakdown,
    parse_store_pricing_settings,
    quantize_money,
    resolve_effective_tax_and_inclusivity,
    to_finite_decimal,
    validate_currency_for_store,
)
from shipping.models import (
    ShippingMethod,
    ShippingRate,
    ShippingZone,
    ShippingZoneRule,
)
from store.models import StoreConfig

_ASCII_DIGITS_RE = re.compile(r"^[0-9]+$")


# Domain Exceptions


# Shipping Error
class ShippingError(ValidationError):
    """Base domain exception for Shipping calculation and validation errors."""

    default_code = "shipping_error"
    http_status = 400

    def __init__(self, message, *, code: str | None = None, params: dict | None = None):
        super().__init__(message, code=code or self.default_code, params=params)
        self.error_code = code or self.default_code


# Invalid Destination Error
class InvalidDestinationError(ShippingError):
    """Raised when destination address fields are missing, malformed, or non-string."""

    default_code = "invalid_destination"
    http_status = 400


# Unserviceable Destination Error
class UnserviceableDestinationError(ShippingError):
    """Raised when no active zone covers a destination or an explicit exclusion rejects it."""

    default_code = "unserviceable_destination"
    http_status = 400


# Shipping Method Unavailable Error
class ShippingMethodUnavailableError(ShippingError):
    """Raised when a requested shipping method does not exist, is inactive, or has no active rate."""

    default_code = "shipping_method_unavailable"
    http_status = 400


# Shipping Rate Unavailable Error
class ShippingRateUnavailableError(ShippingError):
    """Raised when no active shipping rate matches the zone, currency, and order subtotal."""

    default_code = "shipping_rate_unavailable"
    http_status = 400


# Ambiguous Shipping Configuration Error
class AmbiguousShippingConfigurationError(ShippingError):
    """Raised when conflicting active shipping rates or invalid StoreConfig rows are detected."""

    default_code = "ambiguous_shipping_configuration"
    http_status = 409


# COD Unavailable Error
class CodUnavailableError(ShippingError):
    """Raised when Cash on Delivery is requested but blocked by store, rule, method, or rate policy."""

    default_code = "cod_unavailable"
    http_status = 400


# Invalid Shipping Currency Error
class InvalidShippingCurrencyError(ShippingError):
    """Raised when the shipping currency is invalid or disallowed by StoreConfig."""

    default_code = "invalid_shipping_currency"
    http_status = 400


# Invalid Shipping Tax Configuration Error
class InvalidShippingTaxConfigurationError(ShippingError):
    """Raised when shipping tax configuration or referenced TaxRate is invalid or inactive."""

    default_code = "invalid_tax_configuration"
    http_status = 400


# Internal Configuration & Validation Helpers


def _collapse_whitespace(raw: str) -> str:
    return " ".join(raw.strip().split())


# Extract UUID Or None
def _extract_uuid_or_none(value) -> UUID | None:
    if isinstance(value, UUID):
        return value
    if not isinstance(value, str):
        return None
    try:
        return UUID(value.strip())
    except (ValueError, TypeError):
        return None


# Load Store Shipping Context
def _load_store_shipping_context() -> dict:
    """Read StoreConfig pricing, currency, and delivery settings safely in one query."""
    configs = list(
        StoreConfig.objects.only("currency", "tax_configuration", "delivery_configuration")[:2]
    )
    if len(configs) > 1:
        raise AmbiguousShippingConfigurationError(
            "Multiple StoreConfig rows found; expected a single store configuration."
        )

    if not configs:
        raw_currency = StoreConfig._meta.get_field("currency").get_default()
        raw_tax_cfg = {}
        raw_delivery_cfg = {}
    else:
        cfg = configs[0]
        raw_currency = cfg.currency
        raw_tax_cfg = cfg.tax_configuration
        if not isinstance(raw_tax_cfg, dict):
            raise InvalidShippingTaxConfigurationError("StoreConfig.tax_configuration must be a JSON object.")
        raw_delivery_cfg = cfg.delivery_configuration

    try:
        pricing_settings = parse_store_pricing_settings(raw_currency, raw_tax_cfg)
    except ValidationError as exc:
        raise InvalidShippingTaxConfigurationError(
            exc.messages[0] if hasattr(exc, "messages") else str(exc)
        ) from exc

    if not isinstance(raw_delivery_cfg, dict):
        raise AmbiguousShippingConfigurationError(
            "StoreConfig.delivery_configuration must be a JSON object."
        )

    raw_cod_enabled = raw_delivery_cfg.get("cod_enabled", True)
    if not isinstance(raw_cod_enabled, bool):
        raise AmbiguousShippingConfigurationError(
            "StoreConfig.delivery_configuration 'cod_enabled' must be a boolean."
        )

    tax_cod_fee = raw_delivery_cfg.get("tax_cod_fee", False)
    if not isinstance(tax_cod_fee, bool):
        raise InvalidShippingTaxConfigurationError("COD tax policy must be boolean.")

    raw_threshold = raw_delivery_cfg.get(
        "free_shipping_threshold",
        raw_delivery_cfg.get("free_shipping_above"),
    )
    if raw_threshold is None or raw_threshold == "":
        store_free_threshold = None
    else:
        try:
            store_free_threshold = to_finite_decimal(raw_threshold, "free_shipping_threshold")
        except ValidationError as exc:
            raise AmbiguousShippingConfigurationError(
                exc.messages[0] if hasattr(exc, "messages") else str(exc)
            ) from exc

    return {
        "pricing": pricing_settings,
        "cod_enabled": raw_cod_enabled,
        "tax_cod_fee": tax_cod_fee,
        "free_shipping_threshold": store_free_threshold,
    }


# Is COD Enabled
def is_cod_enabled() -> bool:
    """Store capability only. Destination, method and rate still require a quote."""
    return _load_store_shipping_context()["cod_enabled"]


# Resolve Currency
def _resolve_currency(currency: str | None, *, pricing_settings: dict) -> str:
    if currency is not None and not isinstance(currency, str):
        raise InvalidShippingCurrencyError("Currency must be a string.")
    try:
        return validate_currency_for_store(currency, store_settings=pricing_settings)
    except ValidationError as exc:
        msg = exc.messages[0] if hasattr(exc, "messages") else str(exc)
        raise InvalidShippingCurrencyError(msg) from exc


# Validate Eligible Subtotal
def _validate_eligible_subtotal(eligible_subtotal) -> Decimal:
    try:
        return to_finite_decimal(eligible_subtotal, "eligible_subtotal")
    except ValidationError as exc:
        msg = exc.messages[0] if hasattr(exc, "messages") else str(exc)
        raise ShippingError(msg, code="invalid_eligible_subtotal") from exc


# Resolve Destination Arg
def _resolve_destination_arg(
    *,
    destination: dict | None = None,
    address=None,
    country: str | None = None,
    state: str | None = None,
    city: str | None = None,
    postal_code: str | None = None,
) -> dict[str, str]:
    if destination is not None:
        if address is not None or any(v is not None for v in (country, state, city, postal_code)):
            raise InvalidDestinationError("Supply only one destination source.")
        if not isinstance(destination, dict):
            raise InvalidDestinationError("Destination must be a dictionary.")
        if set(destination) - {"country", "state", "city", "postal_code"}:
            raise InvalidDestinationError("Unexpected destination fields.")
        return normalize_destination(
            country=destination.get("country"),
            state=destination.get("state"),
            city=destination.get("city"),
            postal_code=destination.get("postal_code"),
        )
    return normalize_destination(
        address=address,
        country=country,
        state=state,
        city=city,
        postal_code=postal_code,
    )


# Match And Score Rule
def _match_and_score_rule(
    rule: ShippingZoneRule,
    dest: dict[str, str],
) -> tuple[int, int, int, int, int, str, str] | None:
    """Return deterministic precedence sort key if rule matches destination, else None."""
    dest_country = dest["country"].lower()
    if rule.country.strip().lower() != dest_country:
        return None

    rule_state = rule.state.strip().lower()
    rule_city = rule.city.strip().lower()
    dest_state = dest["state"].lower()
    dest_city = dest["city"].lower()
    dest_postal = dest["postal_code"]

    # Optional state/city qualifiers must match when specified on any rule type
    if rule_state and rule_state != dest_state:
        return None
    if rule_city and rule_city != dest_city:
        return None

    regional_sub_rank = 0 if rule_city else (1 if rule_state else 2)

    if rule.match_type == ShippingZoneRule.MatchType.EXACT_POSTAL:
        if not dest_postal or rule.postal_code != dest_postal:
            return None
        tier = 1
        sub_rank = 0
    elif rule.match_type == ShippingZoneRule.MatchType.POSTAL_PREFIX:
        if not dest_postal or not dest_postal.startswith(rule.postal_code):
            return None
        tier = 2
        sub_rank = -len(rule.postal_code)
    elif rule.match_type == ShippingZoneRule.MatchType.POSTAL_RANGE:
        if not dest_postal or not _ASCII_DIGITS_RE.match(dest_postal):
            return None
        if len(dest_postal) != len(rule.postal_range_start):
            return None
        postal_num = int(dest_postal)
        start_num = int(rule.postal_range_start)
        end_num = int(rule.postal_range_end)
        if not (start_num <= postal_num <= end_num):
            return None
        tier = 3
        sub_rank = end_num - start_num
    elif rule.match_type == ShippingZoneRule.MatchType.COUNTRY_STATE:
        tier = 4
        sub_rank = regional_sub_rank
    else:
        return None

    return (
        tier,
        sub_rank,
        regional_sub_rank,
        0 if not rule.is_serviceable else 1,
        int(rule.zone.priority),
        str(rule.zone_id),
        str(rule.id),
    )


# Rate Matches Subtotal
def _rate_matches_subtotal(rate: ShippingRate, eligible_subtotal: Decimal) -> bool:
    if rate.rate_type == ShippingRate.RateType.FLAT:
        return True
    if eligible_subtotal < rate.min_order_value:
        return False
    if rate.max_order_value is not None and eligible_subtotal >= rate.max_order_value:
        return False
    return True


# Resolve Estimated Days
def _resolve_estimated_days(
    *,
    shipping_method: ShippingMethod,
    rate: ShippingRate,
    matched_rule: ShippingZoneRule | None = None,
) -> tuple[int, int]:
    """Resolve transit days via Rule override -> Rate override -> Method defaults."""
    if (
        matched_rule is not None
        and matched_rule.estimated_min_days_override is not None
        and matched_rule.estimated_max_days_override is not None
    ):
        return (
            int(matched_rule.estimated_min_days_override),
            int(matched_rule.estimated_max_days_override),
        )
    if rate.estimated_min_days is not None and rate.estimated_max_days is not None:
        return int(rate.estimated_min_days), int(rate.estimated_max_days)
    return int(shipping_method.estimated_min_days), int(shipping_method.estimated_max_days)


# Compute Shipping Charges And Tax
def _compute_shipping_charges_and_tax(
    *,
    shipping_method: ShippingMethod,
    rate: ShippingRate,
    eligible_subtotal: Decimal,
    currency: str,
    store_ctx: dict,
    cod_allowed: bool,
    is_cod: bool,
    include_tax_context: bool = False,
) -> dict:
    """Compute base shipping, threshold discount, COD fee, tax breakdown, and payable total."""
    pricing_settings = store_ctx["pricing"]

    if rate.free_shipping_threshold is not None:
        threshold = quantize_money(rate.free_shipping_threshold)
    else:
        threshold = store_ctx["free_shipping_threshold"]

    base_shipping_charge = quantize_money(rate.base_charge)
    if threshold is not None and eligible_subtotal >= threshold:
        shipping_discount = base_shipping_charge
        shipping_charge = ZERO
    else:
        shipping_discount = ZERO
        shipping_charge = base_shipping_charge

    cod_fee = quantize_money(rate.cod_fee) if (is_cod and cod_allowed) else ZERO

    if shipping_method.is_taxable:
        tax_rate = shipping_method.tax_rate
        if tax_rate is not None and not tax_rate.is_active:
            raise InvalidShippingTaxConfigurationError(
                f"TaxRate '{tax_rate.code}' assigned to shipping method '{shipping_method.code}' is inactive."
            )
        try:
            rate_pct, is_tax_inclusive = resolve_effective_tax_and_inclusivity(
                tax_rate=tax_rate,
                is_tax_inclusive=shipping_method.is_tax_inclusive,
                store_settings=pricing_settings,
            )
            ship_breakdown = calculate_price_breakdown(
                mrp=shipping_charge,
                selling_price=shipping_charge,
                tax_percentage=rate_pct,
                is_tax_inclusive=is_tax_inclusive,
                currency=currency,
            )
            shipping_tax_amount = ship_breakdown["tax_amount"]
            shipping_payable = ship_breakdown["final_price"]

            if store_ctx["tax_cod_fee"] and cod_fee > ZERO:
                cod_breakdown = calculate_price_breakdown(
                    mrp=cod_fee,
                    selling_price=cod_fee,
                    tax_percentage=rate_pct,
                    is_tax_inclusive=is_tax_inclusive,
                    currency=currency,
                )
                cod_tax_amount = cod_breakdown["tax_amount"]
                cod_payable = cod_breakdown["final_price"]
            else:
                cod_tax_amount = ZERO
                cod_payable = cod_fee
        except ValidationError as exc:
            msg = exc.messages[0] if hasattr(exc, "messages") else str(exc)
            raise InvalidShippingTaxConfigurationError(msg) from exc
    else:
        if shipping_method.tax_rate_id is not None:
            raise InvalidShippingTaxConfigurationError(
                f"Shipping method '{shipping_method.code}' is non-taxable but has a tax_rate assigned."
            )
        is_tax_inclusive = bool(pricing_settings["prices_include_tax"])
        shipping_tax_amount = ZERO
        cod_tax_amount = ZERO
        shipping_payable = shipping_charge
        cod_payable = cod_fee

    total_shipping_cost = quantize_money(shipping_payable + cod_payable)

    return {
        **({"shipping_tax_rate_id": shipping_method.tax_rate_id,
            "shipping_tax_percentage": rate_pct if shipping_method.is_taxable else ZERO}
           if include_tax_context else {}),
        "base_shipping_charge": base_shipping_charge,
        "free_shipping_threshold": threshold,
        "is_free_shipping": shipping_charge == ZERO,
        "shipping_discount": shipping_discount,
        "shipping_charge": shipping_charge,
        "cod_fee": cod_fee,
        "shipping_tax_amount": shipping_tax_amount,
        "cod_tax_amount": cod_tax_amount,
        "is_taxable": shipping_method.is_taxable,
        "is_tax_inclusive": is_tax_inclusive,
        "total_shipping_cost": total_shipping_cost,
    }


# Evaluate COD Eligibility
def _evaluate_cod_eligibility(
    *,
    store_cod_enabled: bool,
    rule: ShippingZoneRule,
    shipping_method: ShippingMethod,
    rate: ShippingRate,
) -> tuple[bool, str | None]:
    """Evaluate COD eligibility across StoreConfig, ZoneRule, ShippingMethod, and ShippingRate."""
    if not store_cod_enabled:
        return False, "Cash on Delivery is disabled by store configuration."
    if not rule.cod_allowed:
        return False, "Cash on Delivery is not available for the selected postal area."
    if not shipping_method.supports_cod:
        return False, f"Shipping method '{shipping_method.name}' does not support Cash on Delivery."
    if not rate.is_cod_eligible:
        return False, f"Cash on Delivery is disabled for shipping rate on '{shipping_method.name}'."
    return True, None


# Public Shipping Services


# Normalize Destination
def normalize_destination(
    *,
    address=None,
    country: str | None = None,
    state: str | None = None,
    city: str | None = None,
    postal_code: str | None = None,
) -> dict[str, str]:
    """Normalize destination country, state, city, and postal code without dropping leading zeros."""
    if address is not None:
        if any(v is not None for v in (country, state, city, postal_code)):
            raise InvalidDestinationError("Supply an address or destination fields, not both.")
        raw_country = getattr(address, "country", None)
        raw_state = getattr(address, "state", "")
        raw_city = getattr(address, "city", "")
        raw_postal = getattr(address, "postal_code", "")
    else:
        raw_country = country
        raw_state = state if state is not None else ""
        raw_city = city if city is not None else ""
        raw_postal = postal_code if postal_code is not None else ""

    if not isinstance(raw_country, str) or not _collapse_whitespace(raw_country):
        raise InvalidDestinationError({"country": "Destination 'country' is required."})

    if raw_state is None:
        raw_state = ""
    elif not isinstance(raw_state, str):
        raise InvalidDestinationError({"state": "Destination 'state' must be a string."})

    if raw_city is None:
        raw_city = ""
    elif not isinstance(raw_city, str):
        raise InvalidDestinationError({"city": "Destination 'city' must be a string."})

    if raw_postal is None:
        raw_postal = ""
    elif not isinstance(raw_postal, str):
        raise InvalidDestinationError(
            {"postal_code": "Destination 'postal_code' must be a string to preserve leading zeros."}
        )

    normalized = {
        "country": _collapse_whitespace(raw_country),
        "state": _collapse_whitespace(raw_state),
        "city": _collapse_whitespace(raw_city),
        "postal_code": _collapse_whitespace(raw_postal).upper(),
    }
    for field, value in normalized.items():
        limit = ShippingZoneRule._meta.get_field(field).max_length
        if len(value) > limit or not value.isprintable():
            raise InvalidDestinationError(
                {field: f"Use at most {limit} printable characters."}
            )
    return normalized


# Resolve Shipping Zone
def resolve_shipping_zone(
    *,
    destination: dict | None = None,
    address=None,
    country: str | None = None,
    state: str | None = None,
    city: str | None = None,
    postal_code: str | None = None,
) -> dict:
    """Resolve the winning active ShippingZone and ShippingZoneRule for a destination."""
    dest = _resolve_destination_arg(
        destination=destination,
        address=address,
        country=country,
        state=state,
        city=city,
        postal_code=postal_code,
    )

    candidate_rules = list(
        ShippingZoneRule.objects.select_related("zone")
        .filter(
            is_active=True,
            zone__is_active=True,
            country__iexact=dest["country"],
        )
    )

    best_key = None
    winning_rule: ShippingZoneRule | None = None

    for rule in candidate_rules:
        score = _match_and_score_rule(rule, dest)
        if score is None:
            continue
        if best_key is None or score < best_key:
            best_key = score
            winning_rule = rule

    if winning_rule is None:
        return {
            "is_serviceable": False,
            "destination": dest,
            "zone": None,
            "zone_id": None,
            "zone_name": None,
            "matched_rule": None,
            "matched_rule_id": None,
            "cod_allowed": False,
            "reason": "Destination is not covered by any active shipping zone.",
        }

    if not winning_rule.is_serviceable:
        return {
            "is_serviceable": False,
            "destination": dest,
            "zone": winning_rule.zone,
            "zone_id": winning_rule.zone_id,
            "zone_name": winning_rule.zone.name,
            "matched_rule": winning_rule,
            "matched_rule_id": winning_rule.pk,
            "cod_allowed": False,
            "reason": "Delivery to this destination is explicitly restricted.",
        }

    return {
        "is_serviceable": True,
        "destination": dest,
        "zone": winning_rule.zone,
        "zone_id": winning_rule.zone_id,
        "zone_name": winning_rule.zone.name,
        "matched_rule": winning_rule,
        "matched_rule_id": winning_rule.pk,
        "cod_allowed": bool(winning_rule.cod_allowed),
        "reason": None,
    }


# Check Serviceability
def check_serviceability(
    *,
    destination: dict | None = None,
    address=None,
    country: str | None = None,
    state: str | None = None,
    city: str | None = None,
    postal_code: str | None = None,
) -> dict:
    """Return read-only serviceability and rule metadata for a normalized destination."""
    resolved = resolve_shipping_zone(
        destination=destination,
        address=address,
        country=country,
        state=state,
        city=city,
        postal_code=postal_code,
    )
    return {
        "is_serviceable": resolved["is_serviceable"],
        "zone_id": resolved["zone_id"],
        "zone_name": resolved["zone_name"],
        "matched_rule_id": resolved["matched_rule_id"],
        "cod_allowed": resolved["cod_allowed"],
        "reason": resolved["reason"],
    }


# Calculate Shipping Rate
def calculate_shipping_rate(
    *,
    zone,
    shipping_method,
    eligible_subtotal,
    currency: str | None = None,
    raise_if_unavailable: bool = True,
    _store_ctx: dict | None = None,
    _prefetched_rates: list[ShippingRate] | None = None,
) -> dict | None:
    """Resolve the single applicable ShippingRate for (zone, shipping_method, currency, subtotal)."""
    store_ctx = _store_ctx if _store_ctx is not None else _load_store_shipping_context()
    resolved_currency = _resolve_currency(currency, pricing_settings=store_ctx["pricing"])
    subtotal_dec = _validate_eligible_subtotal(eligible_subtotal)

    zone_id = zone.pk if isinstance(zone, ShippingZone) else _extract_uuid_or_none(zone)
    if zone_id is None:
        raise ShippingError({"zone": "Valid ShippingZone or UUID is required."})

    # Only the internal batch path already loaded active methods and zones together.
    if isinstance(zone, ShippingZone) and not zone.is_active:
        raise UnserviceableDestinationError("Shipping zone is inactive.")
    if _prefetched_rates is None and not ShippingZone.objects.filter(pk=zone_id, is_active=True).exists():
        raise UnserviceableDestinationError("Shipping zone is unavailable.")

    if isinstance(shipping_method, ShippingMethod) and not shipping_method.is_active:
        raise ShippingMethodUnavailableError("Requested shipping method is inactive.")
    if isinstance(shipping_method, ShippingMethod) and _prefetched_rates is not None:
        method_obj = shipping_method
    else:
        if isinstance(shipping_method, ShippingMethod):
            shipping_method = shipping_method.pk
        method_id = _extract_uuid_or_none(shipping_method)
        if method_id is not None:
            method_obj = (
                ShippingMethod.objects.select_related("tax_rate")
                .filter(pk=method_id, is_active=True)
                .first()
            )
        else:
            if not isinstance(shipping_method, str) or not shipping_method.strip() or "\x00" in shipping_method:
                raise ShippingMethodUnavailableError("A shipping method UUID or code is required.")
            method_code = shipping_method.strip().lower().replace("-", "_")
            method_obj = (
                ShippingMethod.objects.select_related("tax_rate")
                .filter(code=method_code, is_active=True)
                .first()
            )
        if method_obj is None:
            raise ShippingMethodUnavailableError("Requested shipping method is unavailable.")

    if _prefetched_rates is not None:
        candidates = [
            r
            for r in _prefetched_rates
            if r.zone_id == zone_id
            and r.shipping_method_id == method_obj.pk
            and r.currency == resolved_currency
            and r.is_active
        ]
    else:
        candidates = list(
            ShippingRate.objects.filter(
                zone_id=zone_id,
                zone__is_active=True,
                shipping_method_id=method_obj.pk,
                shipping_method__is_active=True,
                currency=resolved_currency,
                is_active=True,
            ).order_by("min_order_value", "pk")
        )

    rate_types = {r.rate_type for r in candidates}
    if not rate_types.issubset(ShippingRate.RateType.values):
        raise AmbiguousShippingConfigurationError("Unsupported shipping rate type.")
    if len(rate_types) > 1:
        raise AmbiguousShippingConfigurationError(
            f"Conflicting active FLAT and ORDER_VALUE_SLAB rates configured for shipping method '{method_obj.code}'."
        )

    matching_rates = [r for r in candidates if _rate_matches_subtotal(r, subtotal_dec)]
    if len(matching_rates) > 1:
        raise AmbiguousShippingConfigurationError(
            f"Multiple active shipping rates match subtotal {subtotal_dec} for '{method_obj.code}'."
        )

    if not matching_rates:
        if raise_if_unavailable:
            raise ShippingRateUnavailableError(
                f"No active shipping rate configured for '{method_obj.name}' in '{resolved_currency}'."
            )
        return None

    selected_rate = matching_rates[0]
    return {
        "shipping_method": method_obj,
        "shipping_rate": selected_rate,
        "currency": resolved_currency,
        "eligible_subtotal": subtotal_dec,
    }


# Get Available Shipping Methods
def get_available_shipping_methods(
    *,
    eligible_subtotal,
    destination: dict | None = None,
    address=None,
    country: str | None = None,
    state: str | None = None,
    city: str | None = None,
    postal_code: str | None = None,
    currency: str | None = None,
    is_cod: bool = False,
) -> dict:
    """List all active available shipping methods and calculated rates for destination and subtotal."""
    store_ctx = _load_store_shipping_context()
    resolved_currency = _resolve_currency(currency, pricing_settings=store_ctx["pricing"])
    subtotal_dec = _validate_eligible_subtotal(eligible_subtotal)

    if not isinstance(is_cod, bool):
        raise ShippingError("COD options must be boolean.", code="invalid_cod_options")

    zone_info = resolve_shipping_zone(
        destination=destination,
        address=address,
        country=country,
        state=state,
        city=city,
        postal_code=postal_code,
    )
    if not zone_info["is_serviceable"]:
        return {
            "is_serviceable": False,
            "zone_id": zone_info["zone_id"],
            "zone_name": zone_info["zone_name"],
            "matched_rule_id": zone_info["matched_rule_id"],
            "currency": resolved_currency,
            "eligible_subtotal": subtotal_dec,
            "reason": zone_info["reason"],
            "methods": [],
        }

    zone: ShippingZone = zone_info["zone"]
    matched_rule: ShippingZoneRule = zone_info["matched_rule"]

    zone_rates = list(
        ShippingRate.objects.select_related("shipping_method", "shipping_method__tax_rate")
        .filter(
            zone_id=zone.pk,
            zone__is_active=True,
            currency=resolved_currency,
            is_active=True,
            shipping_method__is_active=True,
        )
        .order_by("shipping_method__display_order", "shipping_method__name", "min_order_value", "pk")
    )

    rates_by_method: dict[UUID, list[ShippingRate]] = defaultdict(list)
    methods_ordered: list[ShippingMethod] = []
    seen_method_ids: set[UUID] = set()
    for rate in zone_rates:
        if rate.shipping_method_id not in seen_method_ids:
            seen_method_ids.add(rate.shipping_method_id)
            methods_ordered.append(rate.shipping_method)
        rates_by_method[rate.shipping_method_id].append(rate)

    options: list[dict] = []
    for method in methods_ordered:
        rate_match = calculate_shipping_rate(
            zone=zone,
            shipping_method=method,
            eligible_subtotal=subtotal_dec,
            currency=resolved_currency,
            raise_if_unavailable=False,
            _store_ctx=store_ctx,
            _prefetched_rates=rates_by_method[method.pk],
        )
        if rate_match is None:
            continue

        selected_rate: ShippingRate = rate_match["shipping_rate"]
        cod_allowed, _ = _evaluate_cod_eligibility(
            store_cod_enabled=store_ctx["cod_enabled"],
            rule=matched_rule,
            shipping_method=method,
            rate=selected_rate,
        )
        if is_cod and not cod_allowed:
            continue

        charges = _compute_shipping_charges_and_tax(
            shipping_method=method,
            rate=selected_rate,
            eligible_subtotal=subtotal_dec,
            currency=resolved_currency,
            store_ctx=store_ctx,
            cod_allowed=cod_allowed,
            is_cod=is_cod,
        )
        est_min, est_max = _resolve_estimated_days(
            shipping_method=method,
            rate=selected_rate,
            matched_rule=matched_rule,
        )

        options.append(
            {
                "is_serviceable": True,
                "zone_id": zone.pk,
                "matched_rule_id": matched_rule.pk,
                "shipping_method_id": method.pk,
                "shipping_method_code": method.code,
                "shipping_method_name": method.name,
                "shipping_rate_id": selected_rate.pk,
                "currency": resolved_currency,
                "eligible_subtotal": subtotal_dec,
                **charges,
                "cod_allowed": cod_allowed,
                "estimated_min_days": est_min,
                "estimated_max_days": est_max,
            }
        )

    return {
        "is_serviceable": True,
        "zone_id": zone.pk,
        "zone_name": zone.name,
        "matched_rule_id": matched_rule.pk,
        "currency": resolved_currency,
        "eligible_subtotal": subtotal_dec,
        "reason": None,
        "methods": options,
    }


# Destination Shipping Rate & Tax Quote
def calculate_shipping_quote(
    *,
    shipping_method,
    eligible_subtotal,
    destination: dict | None = None,
    address=None,
    country: str | None = None,
    state: str | None = None,
    city: str | None = None,
    postal_code: str | None = None,
    currency: str | None = None,
    is_cod: bool = False,
    include_tax_context: bool = False,
) -> dict:
    """Calculate the authoritative shipping quote for a selected method, destination, and subtotal."""
    store_ctx = _load_store_shipping_context()
    resolved_currency = _resolve_currency(currency, pricing_settings=store_ctx["pricing"])
    subtotal_dec = _validate_eligible_subtotal(eligible_subtotal)

    if not isinstance(is_cod, bool):
        raise ShippingError("COD options must be boolean.", code="invalid_cod_options")

    zone_info = resolve_shipping_zone(
        destination=destination,
        address=address,
        country=country,
        state=state,
        city=city,
        postal_code=postal_code,
    )
    if not zone_info["is_serviceable"]:
        raise UnserviceableDestinationError(
            zone_info["reason"] or "Destination is not serviceable."
        )

    zone: ShippingZone = zone_info["zone"]
    matched_rule: ShippingZoneRule = zone_info["matched_rule"]

    rate_match = calculate_shipping_rate(
        zone=zone,
        shipping_method=shipping_method,
        eligible_subtotal=subtotal_dec,
        currency=resolved_currency,
        raise_if_unavailable=True,
        _store_ctx=store_ctx,
    )
    method_obj: ShippingMethod = rate_match["shipping_method"]
    selected_rate: ShippingRate = rate_match["shipping_rate"]

    cod_allowed, cod_reason = _evaluate_cod_eligibility(
        store_cod_enabled=store_ctx["cod_enabled"],
        rule=matched_rule,
        shipping_method=method_obj,
        rate=selected_rate,
    )
    if is_cod and not cod_allowed:
        raise CodUnavailableError(cod_reason or "Cash on Delivery is unavailable.")

    charges = _compute_shipping_charges_and_tax(
        shipping_method=method_obj,
        rate=selected_rate,
        eligible_subtotal=subtotal_dec,
        currency=resolved_currency,
        store_ctx=store_ctx,
        cod_allowed=cod_allowed,
        is_cod=is_cod,
        include_tax_context=include_tax_context,
    )
    est_min, est_max = _resolve_estimated_days(
        shipping_method=method_obj,
        rate=selected_rate,
        matched_rule=matched_rule,
    )

    return {
        "is_serviceable": True,
        "zone_id": zone.pk,
        "matched_rule_id": matched_rule.pk,
        "shipping_method_id": method_obj.pk,
        "shipping_method_code": method_obj.code,
        "shipping_method_name": method_obj.name,
        "shipping_rate_id": selected_rate.pk,
        "currency": resolved_currency,
        "eligible_subtotal": subtotal_dec,
        **charges,
        "cod_allowed": cod_allowed,
        "estimated_min_days": est_min,
        "estimated_max_days": est_max,
    }
