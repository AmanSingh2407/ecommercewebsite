"""Database models for universal Shipping Zones, Rules, Methods, and Rates.

Architectural Contracts (Phase 2C-1):
- Inherits ``core.models.BaseModel`` (UUID primary keys and timestamps) with zero
  multi-tenancy coupling, zero courier API state, and zero product-category hardcoding.
- Reuses ``catalog.models.TaxRate`` and ``catalog.pricing`` currency/tax conventions.
- Postal codes preserve leading zeros and support international alphanumeric formats
  for ``EXACT_POSTAL`` and ``POSTAL_PREFIX`` rules, while ``POSTAL_RANGE`` enforces
  equal-length ASCII digit bounds so numeric and lexicographical range ordering agree.
- ``ShippingRate`` models half-open order value intervals ``[min_order_value, max_order_value)``
  (with ``NULL`` representing unbounded upper range). Both PostgreSQL ``EXCLUDE USING gist``
  (added conditionally in migration ``shipping.0001_initial``) and transaction-locked
  ``ShippingRate.save()`` validation prevent duplicate, overlapping, or ambiguous
  ``FLAT`` + ``ORDER_VALUE_SLAB`` active rate configurations.
"""

from __future__ import annotations

from decimal import Decimal
import hashlib
import re
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import connection, models, transaction
from django.db.models import F, Q, Value
from django.db.models.functions import Lower, Replace, Trim, Upper
from django.utils.text import slugify

from core.models import BaseModel

_ASCII_DIGITS_RE = re.compile(r"^[0-9]+$")


# Normalize Code
def _normalize_code(raw: str | None) -> str:
    """Normalize stable slug/code identifiers using lowercase underscores."""
    if not raw:
        return ""
    return raw.strip().lower().replace("-", "_")


# Normalize Text
def _normalize_text(raw: str | None) -> str:
    """Trim surrounding whitespace cleanly on character fields."""
    if raw is None:
        return ""
    return raw.strip()


# Normalize Postal
def _normalize_postal(raw: str | None) -> str:
    """Trim and uppercase postal codes while collapsing interior runs and preserving leading zeros."""
    if not raw:
        return ""
    return " ".join(raw.strip().upper().split())


# Ranges Overlap
def _ranges_overlap(
    start_a: Decimal,
    end_a: Decimal | None,
    start_b: Decimal,
    end_b: Decimal | None,
) -> bool:
    """Return True if half-open intervals [start_a, end_a) and [start_b, end_b) overlap."""
    if end_a is not None and end_a <= start_b:
        return False
    if end_b is not None and end_b <= start_a:
        return False
    return True


_SHIPPING_ADVISORY_NAMESPACE = 1296913200  # "MMSP" -> MindManthan Shipping


# Acquire Rule Scope Lock
def _acquire_rule_scope_lock(country: str, state: str, city: str) -> None:
    """Serialize concurrent POSTAL_RANGE inserts/updates within a regional scope on PostgreSQL."""
    if connection.vendor != "postgresql":
        return
    key = f"{country.strip().lower()}|{state.strip().lower()}|{city.strip().lower()}"
    digest = hashlib.blake2b(key.encode("utf-8"), digest_size=4).digest()
    objid = (int.from_bytes(digest, "big") & 0x7FFFFFFF) or 1
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(%s, %s)",
            [_SHIPPING_ADVISORY_NAMESPACE, objid],
        )


# Delivery Serviceability Zone Definition
class ShippingZone(BaseModel):
    """Named delivery region evaluated deterministically by priority and rule specificity."""

    name = models.CharField(
        max_length=120,
        unique=True,
        help_text="Human-readable name for the delivery region (e.g., 'Metro Tier 1', 'Domestic Standard').",
    )
    code = models.SlugField(
        max_length=64,
        unique=True,
        help_text="Unique normalized zone identifier (lowercase with underscores, e.g., 'metro_tier_1').",
    )
    description = models.TextField(
        blank=True,
        default="",
        help_text="Optional operational notes describing coverage of this zone.",
    )
    priority = models.PositiveIntegerField(
        default=100,
        help_text="Deterministic tie-breaker when multiple active zones match at equal rule specificity (lower wins).",
    )
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Toggles whether this zone and its rates participate in checkout shipping evaluation.",
    )

    class Meta:
        verbose_name = "Shipping Zone"
        verbose_name_plural = "Shipping Zones"
        ordering = ["priority", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(code=Lower(Trim(Replace("code", Value("-"), Value("_"))))) & ~Q(code=""),
                name="ship_zone_code_norm_chk",
            ),
            models.CheckConstraint(
                condition=Q(name=Trim("name")) & ~Q(name=""),
                name="ship_zone_name_trimmed_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active", "priority"], name="ship_zone_act_prio_idx"),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()
        self.name = _normalize_text(self.name)
        if not self.name:
            raise ValidationError({"name": "Shipping zone name is required."})

        if self.code:
            self.code = _normalize_code(self.code)
        elif self.name:
            self.code = slugify(self.name).replace("-", "_")
        if not self.code:
            raise ValidationError({"code": "Shipping zone code is required."})

    # Save Enforcement
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.name} [{self.code}]"


# Shipping Zone Rule
class ShippingZoneRule(BaseModel):
    """Geographic and postal matching rule assigning or excluding destinations for a ShippingZone."""

    class MatchType(models.TextChoices):
        EXACT_POSTAL = "EXACT_POSTAL", "Exact Postal Code"
        POSTAL_PREFIX = "POSTAL_PREFIX", "Postal Code Prefix"
        POSTAL_RANGE = "POSTAL_RANGE", "Numeric Postal Code Range"
        COUNTRY_STATE = "COUNTRY_STATE", "Country & Optional State/City"

    zone = models.ForeignKey(
        ShippingZone,
        on_delete=models.CASCADE,
        db_index=False,
        related_name="rules",
        help_text="Parent ShippingZone matched or excluded by this rule.",
    )
    country = models.CharField(
        max_length=100,
        help_text="Country name matched case-insensitively against customer delivery addresses.",
    )
    state = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Optional state/province qualifier matched case-insensitively.",
    )
    city = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Optional city qualifier (requires state when specified).",
    )
    match_type = models.CharField(
        max_length=20,
        choices=MatchType.choices,
        help_text="Matching strategy determining which postal/regional fields apply.",
    )
    postal_code = models.CharField(
        max_length=20,
        blank=True,
        default="",
        help_text="Exact postal code or prefix (preserves leading zeros; alphanumeric supported).",
    )
    postal_range_start = models.CharField(
        max_length=20,
        blank=True,
        default="",
        help_text="Inclusive ASCII numeric start bound for POSTAL_RANGE (preserves leading zeros).",
    )
    postal_range_end = models.CharField(
        max_length=20,
        blank=True,
        default="",
        help_text="Inclusive ASCII numeric end bound for POSTAL_RANGE (same digit length as start).",
    )
    is_serviceable = models.BooleanField(
        default=True,
        help_text="Set False to define an explicit exclusion rule for non-deliverable areas.",
    )
    cod_allowed = models.BooleanField(
        default=True,
        help_text="Indicates whether Cash on Delivery is permitted for matching destinations.",
    )
    estimated_min_days_override = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Optional rule-level minimum transit days overriding zone/method defaults.",
    )
    estimated_max_days_override = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Optional rule-level maximum transit days overriding zone/method defaults.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Toggles whether this rule participates in address serviceability resolution.",
    )

    class Meta:
        verbose_name = "Shipping Zone Rule"
        verbose_name_plural = "Shipping Zone Rules"
        ordering = ["country", "match_type", "postal_code", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(country=Trim("country")) & ~Q(country=""),
                name="ship_rule_country_non_empty",
            ),
            models.CheckConstraint(
                condition=Q(state=Trim("state")) & Q(city=Trim("city")),
                name="ship_rule_state_city_trim_chk",
            ),
            models.CheckConstraint(
                condition=Q(
                    match_type__in=[
                        "EXACT_POSTAL",
                        "POSTAL_PREFIX",
                        "POSTAL_RANGE",
                        "COUNTRY_STATE",
                    ]
                ),
                name="ship_rule_valid_match_type",
            ),
            models.CheckConstraint(
                condition=Q(postal_code=Upper(Trim("postal_code"))),
                name="ship_rule_postal_norm_chk",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(match_type__in=["EXACT_POSTAL", "POSTAL_PREFIX"])
                        & ~Q(postal_code="")
                        & Q(postal_range_start="")
                        & Q(postal_range_end="")
                    )
                    | (
                        Q(match_type="POSTAL_RANGE")
                        & Q(postal_code="")
                        & Q(postal_range_start__regex=r"^[0-9]+$")
                        & Q(postal_range_end__regex=r"^[0-9]+$")
                    )
                    | (
                        Q(match_type="COUNTRY_STATE")
                        & Q(postal_code="")
                        & Q(postal_range_start="")
                        & Q(postal_range_end="")
                    )
                ),
                name="ship_rule_match_fields_chk",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(estimated_min_days_override__isnull=True)
                        & Q(estimated_max_days_override__isnull=True)
                    )
                    | (
                        Q(estimated_min_days_override__isnull=False)
                        & Q(estimated_max_days_override__isnull=False)
                        & Q(estimated_max_days_override__gte=F("estimated_min_days_override"))
                    )
                ),
                name="ship_rule_override_days_chk",
            ),
            models.CheckConstraint(
                condition=Q(is_serviceable=True) | Q(cod_allowed=False),
                name="ship_rule_unserv_no_cod_chk",
            ),
            models.UniqueConstraint(
                Lower("country"),
                Lower("state"),
                Lower("city"),
                "match_type",
                "postal_code",
                "postal_range_start",
                "postal_range_end",
                condition=Q(is_active=True),
                name="ship_rule_uniq_active_selector",
            ),
        ]
        indexes = [
            models.Index(
                fields=["is_active", "country", "match_type"],
                name="ship_rule_act_cntry_mt_idx",
            ),
            models.Index(
                fields=["country", "postal_code", "is_active"],
                name="ship_rule_cntry_post_idx",
            ),
            models.Index(
                fields=["zone", "is_active"],
                name="ship_rule_zone_act_idx",
            ),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()

        self.country = _normalize_text(self.country)
        self.state = _normalize_text(self.state)
        self.city = _normalize_text(self.city)
        self.postal_code = _normalize_postal(self.postal_code)
        self.postal_range_start = _normalize_text(self.postal_range_start)
        self.postal_range_end = _normalize_text(self.postal_range_end)

        if not self.country:
            raise ValidationError({"country": "Country is required for shipping rules."})

        if self.city and not self.state:
            raise ValidationError(
                {"city": "State must be specified alongside city for deterministic rule matching."}
            )

        if self.match_type not in self.MatchType.values:
            raise ValidationError({"match_type": f"Unsupported match_type '{self.match_type}'."})

        if self.match_type in (self.MatchType.EXACT_POSTAL, self.MatchType.POSTAL_PREFIX):
            if not self.postal_code:
                raise ValidationError(
                    {"postal_code": f"'postal_code' is required for '{self.match_type}' rules."}
                )
            if self.postal_range_start or self.postal_range_end:
                raise ValidationError(
                    {
                        "postal_range_start": (
                            f"Postal range bounds must be empty for '{self.match_type}' rules."
                        )
                    }
                )
        elif self.match_type == self.MatchType.POSTAL_RANGE:
            if self.postal_code:
                raise ValidationError(
                    {"postal_code": "'postal_code' must be empty for 'POSTAL_RANGE' rules."}
                )
            if not self.postal_range_start or not self.postal_range_end:
                raise ValidationError(
                    {
                        "postal_range_start": (
                            "Both 'postal_range_start' and 'postal_range_end' are required for 'POSTAL_RANGE' rules."
                        )
                    }
                )
            if not _ASCII_DIGITS_RE.match(self.postal_range_start):
                raise ValidationError(
                    {
                        "postal_range_start": (
                            "'postal_range_start' must contain ASCII digits only (leading zeros preserved)."
                        )
                    }
                )
            if not _ASCII_DIGITS_RE.match(self.postal_range_end):
                raise ValidationError(
                    {
                        "postal_range_end": (
                            "'postal_range_end' must contain ASCII digits only (leading zeros preserved)."
                        )
                    }
                )
            if len(self.postal_range_start) != len(self.postal_range_end):
                raise ValidationError(
                    {
                        "postal_range_end": (
                            "'postal_range_start' and 'postal_range_end' must have the same digit length "
                            "so numeric and lexical range boundaries match consistently."
                        )
                    }
                )
            if int(self.postal_range_start) > int(self.postal_range_end):
                raise ValidationError(
                    {
                        "postal_range_end": (
                            "'postal_range_end' must be greater than or equal to 'postal_range_start'."
                        )
                    }
                )
        elif self.match_type == self.MatchType.COUNTRY_STATE:
            if self.postal_code or self.postal_range_start or self.postal_range_end:
                raise ValidationError(
                    {
                        "match_type": (
                            "Postal code and postal range fields must be empty for 'COUNTRY_STATE' rules."
                        )
                    }
                )

        min_ovr = self.estimated_min_days_override
        max_ovr = self.estimated_max_days_override
        if (min_ovr is None) != (max_ovr is None):
            raise ValidationError(
                {
                    "estimated_max_days_override": (
                        "Both estimated_min_days_override and estimated_max_days_override must be set together."
                    )
                }
            )
        if min_ovr is not None and max_ovr is not None and max_ovr < min_ovr:
            raise ValidationError(
                {
                    "estimated_max_days_override": (
                        "estimated_max_days_override cannot be less than estimated_min_days_override."
                    )
                }
            )

        if not self.is_serviceable:
            self.cod_allowed = False

        if self.is_active and self.match_type == self.MatchType.POSTAL_RANGE and self.zone_id:
            self._validate_no_overlapping_active_postal_range()

    def _validate_no_overlapping_active_postal_range(self) -> None:
        """Prevent overlapping active POSTAL_RANGE intervals within the same regional scope."""
        qs = ShippingZoneRule.objects.filter(
            is_active=True,
            match_type=self.MatchType.POSTAL_RANGE,
            country__iexact=self.country,
            state__iexact=self.state,
            city__iexact=self.city,
        )
        if self.pk:
            qs = qs.exclude(pk=self.pk)

        start_val = int(self.postal_range_start)
        end_val = int(self.postal_range_end)
        for existing in qs.only("id", "zone_id", "postal_range_start", "postal_range_end"):
            if len(existing.postal_range_start) != len(self.postal_range_start):
                continue
            ex_start = int(existing.postal_range_start)
            ex_end = int(existing.postal_range_end)
            if start_val <= ex_end and ex_start <= end_val:
                raise ValidationError(
                    {
                        "postal_range_start": (
                            f"Postal range [{self.postal_range_start}, {self.postal_range_end}] overlaps "
                            f"existing active rule [{existing.postal_range_start}, {existing.postal_range_end}]."
                        )
                    }
                )

    # Save Enforcement
    def save(self, *args, **kwargs):
        with transaction.atomic():
            if self.country:
                _acquire_rule_scope_lock(self.country, self.state or "", self.city or "")
            if self.zone_id:
                ShippingZone.objects.select_for_update().filter(pk=self.zone_id).first()
            self.full_clean()
            super().save(*args, **kwargs)

    def __str__(self) -> str:
        target = (
            self.postal_code
            or (f"{self.postal_range_start}-{self.postal_range_end}" if self.postal_range_start else None)
            or ", ".join(p for p in (self.city, self.state, self.country) if p)
        )
        mode = "Include" if self.is_serviceable else "Exclude"
        return f"{self.zone.code} | {mode} {self.match_type}: {target}"


# Shipping Method & COD Configuration
class ShippingMethod(BaseModel):
    """Configurable delivery tier (e.g., Standard, Express, Same-Day) with optional tax policy."""

    code = models.SlugField(
        max_length=64,
        unique=True,
        help_text="Unique normalized method identifier (lowercase with underscores, e.g., 'standard_ground').",
    )
    name = models.CharField(
        max_length=120,
        unique=True,
        help_text="Customer-facing name of the shipping method.",
    )
    description = models.TextField(
        blank=True,
        default="",
        help_text="Optional customer-facing delivery tier summary.",
    )
    carrier_name = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="Optional descriptive carrier or logistics partner label.",
    )
    supports_cod = models.BooleanField(
        default=True,
        help_text="Whether this delivery method permits Cash on Delivery.",
    )
    is_taxable = models.BooleanField(
        default=False,
        help_text="Whether shipping fees under this method are subject to tax.",
    )
    tax_rate = models.ForeignKey(
        "catalog.TaxRate",
        on_delete=models.PROTECT,
        related_name="shipping_methods",
        null=True,
        blank=True,
        help_text="Optional TaxRate applied when is_taxable=True; NULL falls back to StoreConfig default.",
    )
    is_tax_inclusive = models.BooleanField(
        null=True,
        blank=True,
        default=None,
        help_text="Optional tax inclusivity override; NULL inherits StoreConfig tax configuration.",
    )
    estimated_min_days = models.PositiveSmallIntegerField(
        default=2,
        help_text="Default minimum transit days for this shipping method.",
    )
    estimated_max_days = models.PositiveSmallIntegerField(
        default=5,
        help_text="Default maximum transit days for this shipping method.",
    )
    display_order = models.PositiveIntegerField(
        default=0,
        help_text="Presentation sort order during checkout method selection.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Toggles availability of this shipping method in checkout.",
    )

    class Meta:
        verbose_name = "Shipping Method"
        verbose_name_plural = "Shipping Methods"
        ordering = ["display_order", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(code=Lower(Trim(Replace("code", Value("-"), Value("_"))))) & ~Q(code=""),
                name="ship_method_code_norm_chk",
            ),
            models.CheckConstraint(
                condition=Q(name=Trim("name")) & ~Q(name=""),
                name="ship_method_name_trimmed_chk",
            ),
            models.CheckConstraint(
                condition=Q(estimated_max_days__gte=F("estimated_min_days")),
                name="ship_method_days_valid",
            ),
            models.CheckConstraint(
                condition=Q(is_taxable=True) | Q(tax_rate__isnull=True),
                name="ship_method_tax_consistency",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active", "display_order"], name="ship_meth_act_order_idx"),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()
        self.name = _normalize_text(self.name)
        self.carrier_name = _normalize_text(self.carrier_name)
        if not self.name:
            raise ValidationError({"name": "Shipping method name is required."})

        if self.code:
            self.code = _normalize_code(self.code)
        elif self.name:
            self.code = slugify(self.name).replace("-", "_")
        if not self.code:
            raise ValidationError({"code": "Shipping method code is required."})

        if self.estimated_max_days < self.estimated_min_days:
            raise ValidationError(
                {"estimated_max_days": "estimated_max_days must be >= estimated_min_days."}
            )

        if not self.is_taxable and self.tax_rate_id is not None:
            raise ValidationError(
                {"tax_rate": "tax_rate cannot be assigned when is_taxable is False."}
            )

        if self.tax_rate_id is not None:
            from catalog.models import TaxRate

            tax_active = (
                self.tax_rate.is_active
                if ShippingMethod.tax_rate.is_cached(self)
                else TaxRate.objects.filter(pk=self.tax_rate_id)
                .values_list("is_active", flat=True)
                .first()
            )
            if tax_active is False:
                is_new_assignment = self._state.adding
                if not is_new_assignment and self.pk:
                    prev_tax_id = (
                        ShippingMethod.objects.filter(pk=self.pk)
                        .values_list("tax_rate_id", flat=True)
                        .first()
                    )
                    is_new_assignment = prev_tax_id != self.tax_rate_id
                if is_new_assignment:
                    raise ValidationError(
                        {"tax_rate": "Inactive tax rates cannot be assigned to shipping methods."}
                    )

    # Save Enforcement
    def save(self, *args, **kwargs):
        with transaction.atomic():
            if self.tax_rate_id:
                from catalog.models import TaxRate
                from catalog.pricing import acquire_tax_rate_lock

                acquire_tax_rate_lock(self.tax_rate_id, exclusive=False)
                fresh_tax = TaxRate.objects.select_for_update().filter(pk=self.tax_rate_id).first()
                if fresh_tax is not None:
                    self.tax_rate = fresh_tax
            self.full_clean()
            super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.name} [{self.code}]"


# Weight / Value Shipping Rate Rule
class ShippingRate(BaseModel):
    """Zone- and method-scoped configurable shipping rate supporting FLAT and half-open [min, max) slabs.

    Threshold Resolution Policy:
    - ``free_shipping_threshold`` (if non-null) is the rate-specific threshold override;
      ``0.00`` explicitly enables free shipping at any eligible order value.
    - When ``free_shipping_threshold`` is ``NULL``, future Shipping services fall back
      to ``StoreConfig.delivery_configuration["free_shipping_threshold"]`` if configured.
    """

    class RateType(models.TextChoices):
        FLAT = "FLAT", "Flat Rate"
        ORDER_VALUE_SLAB = "ORDER_VALUE_SLAB", "Order Value Slab"

    zone = models.ForeignKey(
        ShippingZone,
        on_delete=models.RESTRICT,
        db_index=False,
        related_name="rates",
        help_text="Target ShippingZone governed by this rate.",
    )
    shipping_method = models.ForeignKey(
        ShippingMethod,
        on_delete=models.RESTRICT,
        db_index=False,
        related_name="rates",
        help_text="Target ShippingMethod governed by this rate.",
    )
    currency = models.CharField(
        max_length=3,
        default="INR",
        help_text="ISO 4217 3-letter currency code validated against StoreConfig policy.",
    )
    rate_type = models.CharField(
        max_length=24,
        choices=RateType.choices,
        default=RateType.FLAT,
        help_text="FLAT applies across all order values; ORDER_VALUE_SLAB uses half-open [min, max) bounds.",
    )
    base_charge = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Base delivery fee in the configured currency (>= 0.00).",
    )
    cod_fee = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Optional Cash on Delivery surcharge (>= 0.00).",
    )
    free_shipping_threshold = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Optional order threshold for free base shipping; NULL falls back to StoreConfig.",
    )
    min_order_value = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Inclusive lower order value bound (must be 0.00 for FLAT).",
    )
    max_order_value = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Exclusive upper order value bound (NULL = unbounded; must be NULL for FLAT).",
    )
    is_cod_eligible = models.BooleanField(
        default=True,
        help_text="Rate-level Cash on Delivery eligibility toggle.",
    )
    estimated_min_days = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Optional zone/rate-specific minimum transit days overriding ShippingMethod default.",
    )
    estimated_max_days = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Optional zone/rate-specific maximum transit days overriding ShippingMethod default.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Toggles whether this rate participates in checkout shipping calculation.",
    )

    class Meta:
        verbose_name = "Shipping Rate"
        verbose_name_plural = "Shipping Rates"
        ordering = ["zone", "shipping_method", "currency", "min_order_value"]
        constraints = [
            models.CheckConstraint(
                condition=Q(rate_type__in=["FLAT", "ORDER_VALUE_SLAB"]),
                name="ship_rate_type_valid",
            ),
            models.CheckConstraint(
                condition=Q(currency__regex=r"^[A-Z]{3}$"),
                name="ship_rate_currency_iso3_upper",
            ),
            models.CheckConstraint(
                condition=Q(base_charge__gte=Decimal("0.00")),
                name="ship_rate_base_non_neg",
            ),
            models.CheckConstraint(
                condition=Q(cod_fee__gte=Decimal("0.00")),
                name="ship_rate_cod_fee_non_neg",
            ),
            models.CheckConstraint(
                condition=Q(free_shipping_threshold__isnull=True)
                | Q(free_shipping_threshold__gte=Decimal("0.00")),
                name="ship_rate_free_thresh_non_neg",
            ),
            models.CheckConstraint(
                condition=Q(min_order_value__gte=Decimal("0.00")),
                name="ship_rate_min_order_non_neg",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(rate_type="FLAT")
                        & Q(min_order_value=Decimal("0.00"))
                        & Q(max_order_value__isnull=True)
                    )
                    | (
                        Q(rate_type="ORDER_VALUE_SLAB")
                        & (
                            Q(max_order_value__isnull=True)
                            | Q(max_order_value__gt=F("min_order_value"))
                        )
                    )
                ),
                name="ship_rate_slab_bounds_valid",
            ),
            models.CheckConstraint(
                condition=(
                    (Q(estimated_min_days__isnull=True) & Q(estimated_max_days__isnull=True))
                    | (
                        Q(estimated_min_days__isnull=False)
                        & Q(estimated_max_days__isnull=False)
                        & Q(estimated_max_days__gte=F("estimated_min_days"))
                    )
                ),
                name="ship_rate_days_valid",
            ),
            models.UniqueConstraint(
                fields=["zone", "shipping_method", "currency"],
                condition=Q(is_active=True, rate_type="FLAT"),
                name="ship_rate_uniq_active_flat",
            ),
            models.UniqueConstraint(
                fields=["zone", "shipping_method", "currency", "min_order_value"],
                condition=Q(is_active=True, rate_type="ORDER_VALUE_SLAB"),
                name="ship_rate_uniq_active_slab",
            ),
        ]
        indexes = [
            models.Index(
                fields=["zone", "shipping_method", "currency", "is_active"],
                name="ship_rate_zmc_act_idx",
            ),
            models.Index(
                fields=["is_active", "currency"],
                name="ship_rate_act_curr_idx",
            ),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()

        from catalog.models import _validate_finite_decimal
        from catalog.pricing import get_store_pricing_settings, validate_currency_for_store

        store_settings = get_store_pricing_settings()
        try:
            self.currency = validate_currency_for_store(
                self.currency, store_settings=store_settings
            )
        except ValidationError as exc:
            raise ValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else {"currency": exc.messages}
            ) from exc

        if self.rate_type not in self.RateType.values:
            raise ValidationError({"rate_type": f"Unsupported rate_type '{self.rate_type}'."})

        _validate_finite_decimal(self.base_charge, "base_charge")
        _validate_finite_decimal(self.cod_fee, "cod_fee")
        _validate_finite_decimal(self.free_shipping_threshold, "free_shipping_threshold")
        _validate_finite_decimal(self.min_order_value, "min_order_value")
        _validate_finite_decimal(self.max_order_value, "max_order_value")

        if self.rate_type == self.RateType.FLAT:
            if self.min_order_value != Decimal("0.00"):
                raise ValidationError(
                    {"min_order_value": "'min_order_value' must be 0.00 for FLAT rates."}
                )
            if self.max_order_value is not None:
                raise ValidationError(
                    {"max_order_value": "'max_order_value' must be NULL for FLAT rates."}
                )
        elif self.rate_type == self.RateType.ORDER_VALUE_SLAB:
            if self.max_order_value is not None and self.max_order_value <= self.min_order_value:
                raise ValidationError(
                    {
                        "max_order_value": (
                            "'max_order_value' (exclusive upper bound) must be strictly greater than 'min_order_value'."
                        )
                    }
                )

        if (self.estimated_min_days is None) != (self.estimated_max_days is None):
            raise ValidationError(
                {
                    "estimated_max_days": (
                        "Both estimated_min_days and estimated_max_days must be specified together."
                    )
                }
            )
        if (
            self.estimated_min_days is not None
            and self.estimated_max_days is not None
            and self.estimated_max_days < self.estimated_min_days
        ):
            raise ValidationError(
                {"estimated_max_days": "estimated_max_days cannot be less than estimated_min_days."}
            )

        if self.is_active and self.zone_id and self.shipping_method_id:
            self._validate_active_rate_overlap()

    def _validate_active_rate_overlap(self, *, lock: bool = False) -> None:
        """Validate no active FLAT vs ORDER_VALUE_SLAB conflict or overlapping slabs exist."""
        qs = ShippingRate.objects.filter(
            zone_id=self.zone_id,
            shipping_method_id=self.shipping_method_id,
            currency=self.currency,
            is_active=True,
        )
        if lock:
            qs = qs.select_for_update(of=("self",))
        if self.pk:
            qs = qs.exclude(pk=self.pk)

        for existing in qs.order_by("min_order_value", "pk"):
            if existing.rate_type != self.rate_type:
                raise ValidationError(
                    {
                        "rate_type": (
                            f"Cannot combine active '{self.rate_type}' and '{existing.rate_type}' "
                            f"rates for the same zone, shipping method, and currency."
                        )
                    }
                )
            if _ranges_overlap(
                self.min_order_value,
                self.max_order_value,
                existing.min_order_value,
                existing.max_order_value,
            ):
                upper_display = (
                    str(existing.max_order_value) if existing.max_order_value is not None else "infinity"
                )
                raise ValidationError(
                    {
                        "min_order_value": (
                            f"Active rate interval overlaps existing active rate "
                            f"[{existing.min_order_value}, {upper_display})."
                        )
                    }
                )

    # Save Enforcement
    def save(self, *args, **kwargs):
        with transaction.atomic():
            # Canonical lock order: StoreConfig -> ShippingZone -> ShippingMethod -> ShippingRate
            from catalog.pricing import acquire_store_config_lock
            from store.models import StoreConfig

            acquire_store_config_lock(exclusive=False)
            StoreConfig.objects.select_for_update().order_by("id").first()

            if self.zone_id:
                ShippingZone.objects.select_for_update().filter(pk=self.zone_id).first()
            if self.shipping_method_id:
                ShippingMethod.objects.select_for_update().filter(pk=self.shipping_method_id).first()

            if self.zone_id and self.shipping_method_id and self.currency:
                list(
                    ShippingRate.objects.select_for_update(of=("self",))
                    .filter(
                        zone_id=self.zone_id,
                        shipping_method_id=self.shipping_method_id,
                        currency=self.currency.strip().upper(),
                        is_active=True,
                    )
                    .order_by("pk")
                    .values_list("pk", flat=True)
                )

            self.full_clean()
            super().save(*args, **kwargs)

    def __str__(self) -> str:
        return (
            f"{self.zone.code} / {self.shipping_method.code} "
            f"[{self.currency} {self.rate_type}: {self.base_charge}]"
        )


# ---------------------------------------------------------------------------
# Marketplace Shipments, Items & Append-Only Tracking Events (MV-1F.13B)
# ---------------------------------------------------------------------------

# Generate Shipment Number
def generate_shipment_number() -> str:
    return f"SHP-{uuid4().hex.upper()}"


# Shipment Status
class ShipmentStatus(models.TextChoices):
    CREATED = "CREATED", "Created"
    READY_TO_SHIP = "READY_TO_SHIP", "Ready to Ship"
    PICKED_UP = "PICKED_UP", "Picked Up"
    IN_TRANSIT = "IN_TRANSIT", "In Transit"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY", "Out for Delivery"
    DELIVERED = "DELIVERED", "Delivered"
    FAILED_ATTEMPT = "FAILED_ATTEMPT", "Failed Attempt"
    RTO_INITIATED = "RTO_INITIATED", "RTO Initiated"
    RTO_DELIVERED = "RTO_DELIVERED", "RTO Delivered"
    CANCELLED = "CANCELLED", "Cancelled"


# Shipment Event Source
class ShipmentEventSource(models.TextChoices):
    INTERNAL = "INTERNAL", "Internal"
    MANUAL = "MANUAL", "Manual"
    CARRIER_API = "CARRIER_API", "Carrier API"


_SHIPMENT_HEX64 = RegexValidator(r"\A[0-9a-f]{64}\Z", "Expected a lowercase SHA-256 hex digest.")


# Partial / Full Vendor Suborder Shipment
class Shipment(BaseModel):
    """Fulfillment shipment belonging to one marketplace VendorSubOrder and its Warehouse.

    Supports partial shipments (multiple Shipment rows per VendorSubOrder).
    Tracking metadata is provider-neutral: ``tracking_verified`` is strictly
    False for manual entries and may only be True for ``CARRIER_API`` sources.
    """

    Status = ShipmentStatus
    EventSource = ShipmentEventSource

    suborder = models.ForeignKey(
        "orders.VendorSubOrder",
        on_delete=models.PROTECT,
        related_name="shipments",
        db_index=False,
    )
    warehouse = models.ForeignKey(
        "warehouses.Warehouse",
        on_delete=models.PROTECT,
        related_name="shipments",
        db_index=False,
    )
    shipment_number = models.CharField(
        max_length=50,
        unique=True,
        default=generate_shipment_number,
        editable=False,
    )
    idempotency_key = models.CharField(max_length=128)
    request_fingerprint = models.CharField(max_length=64, validators=[_SHIPMENT_HEX64])
    status = models.CharField(
        max_length=24,
        choices=ShipmentStatus.choices,
        default=ShipmentStatus.CREATED,
    )
    carrier_code = models.CharField(max_length=64, blank=True, default="")
    awb_number = models.CharField(max_length=100, blank=True, default="")
    tracking_verified = models.BooleanField(default=False)
    tracking_source = models.CharField(
        max_length=24,
        choices=ShipmentEventSource.choices,
        blank=True,
        default="",
    )
    shipping_snapshot = models.JSONField(default=dict, blank=True)
    tracking_snapshot = models.JSONField(default=dict, blank=True)

    ready_at = models.DateTimeField(null=True, blank=True)
    picked_up_at = models.DateTimeField(null=True, blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    rto_initiated_at = models.DateTimeField(null=True, blank=True)
    rto_delivered_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=255, blank=True, default="")

    _mutable_fields = frozenset({
        "status",
        "carrier_code",
        "awb_number",
        "tracking_verified",
        "tracking_source",
        "tracking_snapshot",
        "ready_at",
        "picked_up_at",
        "shipped_at",
        "delivered_at",
        "rto_initiated_at",
        "rto_delivered_at",
        "cancelled_at",
        "cancellation_reason",
        "updated_at",
    })

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["suborder", "status", "-created_at"], name="ship_shp_sub_st_idx"),
            models.Index(fields=["warehouse", "status"], name="ship_shp_wh_st_idx"),
            models.Index(fields=["status", "-created_at"], name="ship_shp_st_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["suborder", "idempotency_key"],
                name="ship_shp_sub_idem_uniq",
            ),
            models.UniqueConstraint(
                fields=["carrier_code", "awb_number"],
                condition=~Q(carrier_code="") & ~Q(awb_number=""),
                name="ship_shp_carrier_awb_uniq",
            ),
            models.CheckConstraint(
                condition=Q(status__in=ShipmentStatus.values),
                name="ship_shp_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(tracking_source="") | Q(tracking_source__in=ShipmentEventSource.values),
                name="ship_shp_valid_track_src",
            ),
            models.CheckConstraint(
                condition=~Q(shipment_number="") & ~Q(idempotency_key="") & ~Q(request_fingerprint=""),
                name="ship_shp_identity_present",
            ),
            models.CheckConstraint(
                condition=(Q(carrier_code="") & Q(awb_number=""))
                | (~Q(carrier_code="") & ~Q(awb_number="")),
                name="ship_shp_carrier_awb_pair",
            ),
            models.CheckConstraint(
                condition=Q(carrier_code="") | Q(carrier_code=Lower(Trim("carrier_code"))),
                name="ship_shp_carrier_norm",
            ),
            models.CheckConstraint(
                condition=Q(awb_number="") | Q(awb_number=Upper(Trim("awb_number"))),
                name="ship_shp_awb_norm",
            ),
            models.CheckConstraint(
                condition=Q(tracking_verified=False) | Q(tracking_source="CARRIER_API"),
                name="ship_shp_verified_src_chk",
            ),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()
        self.carrier_code = (self.carrier_code or "").strip().lower()
        self.awb_number = (self.awb_number or "").strip().upper()
        self.cancellation_reason = (self.cancellation_reason or "").strip()
        if not isinstance(self.shipping_snapshot, dict):
            raise ValidationError({"shipping_snapshot": "Expected a JSON object."})
        if not isinstance(self.tracking_snapshot, dict):
            raise ValidationError({"tracking_snapshot": "Expected a JSON object."})
        if bool(self.carrier_code) != bool(self.awb_number):
            raise ValidationError({"awb_number": "carrier_code and awb_number must be provided together."})
        if self.tracking_verified and self.tracking_source != ShipmentEventSource.CARRIER_API:
            raise ValidationError({"tracking_verified": "Only CARRIER_API tracking may be marked verified."})
        if self._state.adding:
            self.idempotency_key = (self.idempotency_key or "").strip()
            if not self.idempotency_key:
                raise ValidationError({"idempotency_key": "An idempotency key is required."})
        else:
            fields = [f.attname for f in self._meta.concrete_fields if f.name not in self._mutable_fields]
            stored = type(self).objects.values(*fields).get(pk=self.pk)
            changed = [k for k in fields if stored[k] != getattr(self, k)]
            if changed:
                raise ValidationError({k: "Shipment identity and snapshots are immutable." for k in changed})

    # Save Enforcement
    def save(self, *args, **kwargs):
        self.full_clean()
        if not self._state.adding:
            fields = kwargs.get("update_fields")
            if fields is not None:
                fields = set(fields)
                if not fields.issubset(self._mutable_fields):
                    raise ValidationError("Only shipment lifecycle and tracking fields can be updated.")
                kwargs["update_fields"] = fields | {"updated_at"}
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Cancel a shipment instead of deleting it.")

    def __str__(self) -> str:
        return self.shipment_number


# Shipment Item Allocation
class ShipmentItem(BaseModel):
    """Immutable partial/full allocation of one OrderItem to a Shipment."""

    shipment = models.ForeignKey(
        Shipment,
        on_delete=models.PROTECT,
        related_name="items",
        db_index=False,
    )
    order_item = models.ForeignKey(
        "orders.OrderItem",
        on_delete=models.PROTECT,
        related_name="shipment_items",
        db_index=False,
    )
    quantity = models.PositiveIntegerField()

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["order_item"], name="ship_item_ord_idx"),
            models.Index(fields=["shipment"], name="ship_item_shp_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["shipment", "order_item"],
                name="ship_item_uniq_shp_ord",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1),
                name="ship_item_pos_qty",
            ),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()
        if not isinstance(self.quantity, int) or self.quantity < 1:
            raise ValidationError({"quantity": "Quantity must be a positive integer."})

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Shipment items are immutable.")
        self.full_clean()
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Shipment items cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.shipment_id}:{self.order_item_id} x {self.quantity}"


# Append-Only Shipment Tracking History
class ShipmentEvent(BaseModel):
    """Append-only operational, manual, or future carrier-verified tracking event."""

    shipment = models.ForeignKey(
        Shipment,
        on_delete=models.PROTECT,
        related_name="events",
        db_index=False,
    )
    previous_status = models.CharField(
        max_length=24,
        choices=ShipmentStatus.choices,
        null=True,
        blank=True,
    )
    new_status = models.CharField(max_length=24, choices=ShipmentStatus.choices)
    event_source = models.CharField(max_length=24, choices=ShipmentEventSource.choices)
    provider_event_id = models.CharField(max_length=128, blank=True, default="")
    carrier_verified = models.BooleanField(default=False)
    occurred_at = models.DateTimeField()
    recorded_at = models.DateTimeField(auto_now_add=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="shipment_events",
    )
    reason = models.CharField(max_length=255, blank=True, default="")
    location = models.CharField(max_length=160, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["occurred_at", "recorded_at", "id"]
        indexes = [
            models.Index(fields=["shipment", "occurred_at", "id"], name="ship_evt_timeline_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(new_status__in=ShipmentStatus.values)
                & (
                    Q(previous_status__isnull=True)
                    | Q(previous_status__in=ShipmentStatus.values)
                ),
                name="ship_evt_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(event_source__in=ShipmentEventSource.values),
                name="ship_evt_valid_source",
            ),
            models.CheckConstraint(
                condition=Q(carrier_verified=False) | Q(event_source="CARRIER_API"),
                name="ship_evt_verified_src_chk",
            ),
            models.UniqueConstraint(
                fields=["shipment", "provider_event_id"],
                condition=~Q(provider_event_id=""),
                name="ship_evt_prov_dedup_uniq",
            ),
            models.UniqueConstraint(
                fields=["shipment"],
                condition=Q(previous_status__isnull=True),
                name="ship_evt_one_initial",
            ),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()
        self.provider_event_id = (self.provider_event_id or "").strip()
        self.reason = (self.reason or "").strip()
        self.location = (self.location or "").strip()
        if not isinstance(self.metadata, dict):
            raise ValidationError({"metadata": "Expected a JSON object."})
        if self.carrier_verified and self.event_source != ShipmentEventSource.CARRIER_API:
            raise ValidationError({"carrier_verified": "Only CARRIER_API events may be marked carrier_verified."})

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Shipment events are append-only.")
        self.full_clean()
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Shipment events cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.shipment_id}: {self.previous_status}->{self.new_status} [{self.event_source}]"

# Courier Evidence
class CourierEvidence(BaseModel):
    class Meta:
        abstract = True

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Courier evidence is immutable.")
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Courier evidence cannot be deleted.")


# Courier Pickup Reference
class CourierPickupReference(CourierEvidence):
    """Confirmed Shiprocket pickup identity scoped to an account and warehouse."""

    warehouse = models.ForeignKey("warehouses.Warehouse", models.PROTECT)
    account = models.SlugField(max_length=64)
    provider_pickup_id = models.PositiveBigIntegerField()
    pickup_location = models.CharField(max_length=128)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["account", "warehouse"], name="ship_pickup_account_wh"),
            models.UniqueConstraint(fields=["account", "provider_pickup_id"], name="ship_pickup_remote_uniq"),
            models.CheckConstraint(condition=Q(provider_pickup_id__gt=0, pickup_location__regex=r"\S"),
                                   name="ship_pickup_ref_shape"),
        ]


# Courier Shipment Link
class CourierShipmentLink(CourierEvidence):
    shipment = models.OneToOneField(Shipment, models.PROTECT, related_name="courier_link")
    pickup = models.ForeignKey(CourierPickupReference, models.PROTECT)
    provider_order_id = models.PositiveBigIntegerField()
    provider_shipment_id = models.PositiveBigIntegerField()
    awb = models.CharField(max_length=100, unique=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)
    label_sha256 = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider_shipment_id"], name="ship_link_remote_uniq"),
            models.CheckConstraint(condition=Q(provider_order_id__gt=0, provider_shipment_id__gt=0,
                                               awb__regex=r"^[A-Z0-9][A-Z0-9-]{2,99}$")
                                   & (Q(label_sha256="") | Q(label_sha256__regex=r"^[0-9a-f]{64}$")),
                                   name="ship_link_shape"),
        ]


# Courier Tracking Notice
class CourierTrackingNotice(CourierEvidence):
    """The normalized subset of an authenticated Shiprocket notice."""

    link = models.ForeignKey(CourierShipmentLink, models.PROTECT, related_name="notices")
    provider_sent_at = models.DateTimeField()
    occurred_at = models.DateTimeField()
    status_id = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["link", "provider_sent_at"], name="ship_notice_replay_uniq"),
            models.CheckConstraint(condition=Q(status_id__gt=0, occurred_at__lte=F("provider_sent_at")),
                                   name="ship_notice_shape"),
        ]
        indexes = [models.Index(fields=["link", "occurred_at", "id"], name="ship_notice_timeline")]
