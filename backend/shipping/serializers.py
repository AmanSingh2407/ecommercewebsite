"""DRF serializers for admin Shipping configuration and customer Shipping queries.

Architectural Boundaries (Phase 2C-3):
- Admin ``ModelSerializer`` classes mirror ``shipping.models`` validation rules, preserve
  model monetary precision, and delegate persistence + concurrency-locked overlap/rule
  checks to ``instance.save()`` without duplicating locking logic in serializers.
- Customer request serializers accept only normalized destinations, integer
  ``accounts.Address`` IDs (ownership enforced in views/services), and shipping method
  selectors—never client-supplied user IDs, prices, taxes, fees, or authoritative
  cart subtotals.
- Read-only response serializers map verbatim onto ``shipping.services`` dictionaries
  with zero database queries and two-decimal JSON string monetary outputs.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
import re

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.utils.text import slugify
from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers

from catalog.models import TaxRate
from catalog.pricing import get_store_pricing_settings, validate_currency_for_store
from shipping import services
from shipping.models import (
    ShippingMethod,
    ShippingRate,
    ShippingZone,
    ShippingZoneRule,
)

_ASCII_DIGITS_RE = re.compile(r"^[0-9]+$")
_KNOWN_INTEGRITY_CONSTRAINT_MESSAGES = {
    "ship_rate_no_active_overlap": (
        "An active shipping rate already overlaps this zone, method, currency, and order value interval."
    ),
    "ship_rate_uniq_active_flat": (
        "An active FLAT shipping rate already exists for this zone, method, and currency."
    ),
    "ship_rate_uniq_active_slab": (
        "An active ORDER_VALUE_SLAB rate already exists with this min_order_value."
    ),
    "ship_rule_uniq_active_selector": (
        "An active shipping zone rule with this exact selector already exists."
    ),
}


# Translate Django Validation Error
def _translate_django_validation_error(exc: DjangoValidationError):
    """Convert Django ValidationError into DRF ValidationError cleanly."""
    if hasattr(exc, "message_dict"):
        raise serializers.ValidationError(exc.message_dict) from exc
    raise serializers.ValidationError(exc.messages) from exc


# Translate Known Integrity Error
def _translate_known_integrity_error(exc: IntegrityError):
    """Convert known Shipping uniqueness/exclusion IntegrityErrors to ValidationError; re-raise others."""
    cause = exc.__cause__
    name = getattr(getattr(cause, "diag", None), "constraint_name", None)
    msg = str(exc)
    for constraint_name, human_message in _KNOWN_INTEGRITY_CONSTRAINT_MESSAGES.items():
        if name == constraint_name or (not name and constraint_name in msg):
            raise serializers.ValidationError({"non_field_errors": [human_message]}) from exc
    # A concurrent create may pass full_clean() before a competing code is committed.
    if getattr(cause, "sqlstate", None) == "23505" and name and name.startswith(
        ("shipping_shippingzone_code_", "shipping_shippingmethod_code_")
    ):
        raise serializers.ValidationError({"code": ["This code is already in use."]}) from exc
    raise exc


# Strict Primitive Fields & Input Mixin


# Strict Input Mixin
class StrictInputMixin:
    """Reject unknown request fields rather than silently ignoring tampered/typo keys."""

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown_fields = sorted(
                str(key) for key in data.keys() if key not in self.fields
            )
            if unknown_fields:
                raise serializers.ValidationError(
                    {
                        field: ["This field is not allowed."]
                        for field in unknown_fields
                    }
                )
        return super().to_internal_value(data)


# Strict String Field
class StrictStringField(serializers.CharField):
    """String field rejecting booleans, integers, floats, lists, and dicts (preserves leading zeros)."""

    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


# Strict Int Field
class StrictIntField(serializers.IntegerField):
    """Integer field rejecting booleans, floats, Decimals, and non-integer strings."""

    def to_internal_value(self, data):
        if isinstance(data, (bool, float, Decimal)):
            self.fail("invalid")
        if isinstance(data, str):
            stripped = data.strip()
            unsigned = stripped[1:] if stripped[:1] in ("+", "-") else stripped
            if not unsigned.isdigit():
                self.fail("invalid")
        return super().to_internal_value(data)


# Strict Decimal Field
class StrictDecimalField(serializers.DecimalField):
    """Decimal field explicitly rejecting booleans while serializing two-decimal strings."""

    def __init__(self, **kwargs):
        kwargs.setdefault("coerce_to_string", True)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        if isinstance(data, bool):
            self.fail("invalid")
        return super().to_internal_value(data)


# Admin Configuration ModelSerializers


# Shipping Management Serializer
class ShippingManagementSerializer(StrictInputMixin, serializers.ModelSerializer):
    """Keep model validation and constraint handling identical for all staff writes."""

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            immutable = set(data).intersection(self.Meta.read_only_fields)
            if immutable:
                raise serializers.ValidationError({key: ["This field is read-only."] for key in immutable})
        return super().to_internal_value(data)

    # Create Operation
    def create(self, validated_data):
        return self._save(self.Meta.model(**validated_data))

    # Update Operation
    def update(self, instance, validated_data):
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        # An ordinary edit must never overwrite a concurrent status change.
        self._save(instance, update_fields={*validated_data, "updated_at"})
        instance.refresh_from_db()
        return instance

    @staticmethod
    def _save(instance, **kwargs):
        try:
            instance.save(**kwargs)
        except DjangoValidationError as exc:
            _translate_django_validation_error(exc)
        except IntegrityError as exc:
            _translate_known_integrity_error(exc)
        return instance


# Shipping Zone Serializer
@extend_schema_serializer(component_name="ShippingZone")
class ShippingZoneSerializer(ShippingManagementSerializer):
    """Serializer for managing dynamic delivery regions (ShippingZone)."""

    name = StrictStringField(max_length=120)
    code = serializers.SlugField(
        max_length=64,
        required=False,
        allow_blank=True,
        help_text="Normalized lowercase zone code (auto-generated from name if omitted).",
    )
    priority = StrictIntField(required=False, default=100, min_value=0)

    class Meta:
        model = ShippingZone
        fields = [
            "id",
            "name",
            "code",
            "description",
            "priority",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Shipping zone name cannot be blank.")
        return cleaned

    def validate_code(self, value: str) -> str:
        if not value:
            return ""
        return value.strip().lower().replace("-", "_")

    # Input Validation
    def validate(self, attrs):
        if self.instance is None and not attrs.get("code") and attrs.get("name"):
            attrs["code"] = slugify(attrs["name"]).replace("-", "_")
            if not attrs["code"]:
                raise serializers.ValidationError({"code": "Shipping zone code is required."})
        return attrs


# Shipping Zone Rule Serializer
@extend_schema_serializer(component_name="ShippingZoneRule")
class ShippingZoneRuleSerializer(ShippingManagementSerializer):
    """Serializer for geographic/postal zone rules supporting partial updates."""

    country = StrictStringField(max_length=100)
    state = StrictStringField(max_length=100, required=False, allow_blank=True, default="")
    city = StrictStringField(max_length=100, required=False, allow_blank=True, default="")
    postal_code = StrictStringField(
        max_length=20,
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=False,
    )
    postal_range_start = StrictStringField(
        max_length=20,
        required=False,
        allow_blank=True,
        default="",
    )
    postal_range_end = StrictStringField(
        max_length=20,
        required=False,
        allow_blank=True,
        default="",
    )
    estimated_min_days_override = StrictIntField(
        required=False, allow_null=True, min_value=0, default=None
    )
    estimated_max_days_override = StrictIntField(
        required=False, allow_null=True, min_value=0, default=None
    )

    class Meta:
        model = ShippingZoneRule
        fields = [
            "id",
            "zone",
            "country",
            "state",
            "city",
            "match_type",
            "postal_code",
            "postal_range_start",
            "postal_range_end",
            "is_serviceable",
            "cod_allowed",
            "estimated_min_days_override",
            "estimated_max_days_override",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    # Input Validation
    def validate(self, attrs):
        inst = self.instance
        country = attrs.get("country", inst.country if inst else "").strip()
        state = attrs.get("state", inst.state if inst else "").strip()
        city = attrs.get("city", inst.city if inst else "").strip()
        match_type = attrs.get("match_type", inst.match_type if inst else None)
        postal_code = " ".join(
            attrs.get("postal_code", inst.postal_code if inst else "").strip().upper().split()
        )
        range_start = attrs.get(
            "postal_range_start", inst.postal_range_start if inst else ""
        ).strip()
        range_end = attrs.get(
            "postal_range_end", inst.postal_range_end if inst else ""
        ).strip()
        min_ovr = attrs.get(
            "estimated_min_days_override",
            inst.estimated_min_days_override if inst else None,
        )
        max_ovr = attrs.get(
            "estimated_max_days_override",
            inst.estimated_max_days_override if inst else None,
        )
        is_serviceable = attrs.get(
            "is_serviceable", inst.is_serviceable if inst else True
        )

        if not country:
            raise serializers.ValidationError({"country": "Country cannot be blank."})
        if city and not state:
            raise serializers.ValidationError(
                {"city": "State must be specified alongside city."}
            )

        if match_type in (
            ShippingZoneRule.MatchType.EXACT_POSTAL,
            ShippingZoneRule.MatchType.POSTAL_PREFIX,
        ):
            if not postal_code:
                raise serializers.ValidationError(
                    {"postal_code": f"'postal_code' is required for '{match_type}' rules."}
                )
            if range_start or range_end:
                raise serializers.ValidationError(
                    {
                        "postal_range_start": (
                            f"Postal range bounds must be empty for '{match_type}' rules."
                        )
                    }
                )
        elif match_type == ShippingZoneRule.MatchType.POSTAL_RANGE:
            if postal_code:
                raise serializers.ValidationError(
                    {"postal_code": "'postal_code' must be empty for 'POSTAL_RANGE' rules."}
                )
            if not range_start or not range_end:
                raise serializers.ValidationError(
                    {
                        "postal_range_start": (
                            "Both 'postal_range_start' and 'postal_range_end' are required."
                        )
                    }
                )
            if not _ASCII_DIGITS_RE.match(range_start):
                raise serializers.ValidationError(
                    {"postal_range_start": "Must contain ASCII digits only."}
                )
            if not _ASCII_DIGITS_RE.match(range_end):
                raise serializers.ValidationError(
                    {"postal_range_end": "Must contain ASCII digits only."}
                )
            if len(range_start) != len(range_end):
                raise serializers.ValidationError(
                    {
                        "postal_range_end": (
                            "'postal_range_start' and 'postal_range_end' must have the same digit length."
                        )
                    }
                )
            if int(range_start) > int(range_end):
                raise serializers.ValidationError(
                    {
                        "postal_range_end": (
                            "'postal_range_end' must be >= 'postal_range_start'."
                        )
                    }
                )
        elif match_type == ShippingZoneRule.MatchType.COUNTRY_STATE:
            if postal_code or range_start or range_end:
                raise serializers.ValidationError(
                    {
                        "match_type": (
                            "Postal code and range fields must be empty for 'COUNTRY_STATE' rules."
                        )
                    }
                )

        if (min_ovr is None) != (max_ovr is None):
            raise serializers.ValidationError(
                {
                    "estimated_max_days_override": (
                        "Both estimated_min_days_override and estimated_max_days_override must be set together."
                    )
                }
            )
        if min_ovr is not None and max_ovr is not None and max_ovr < min_ovr:
            raise serializers.ValidationError(
                {
                    "estimated_max_days_override": (
                        "estimated_max_days_override cannot be less than estimated_min_days_override."
                    )
                }
            )

        if "country" in attrs:
            attrs["country"] = country
        if "state" in attrs:
            attrs["state"] = state
        if "city" in attrs:
            attrs["city"] = city
        if "postal_code" in attrs:
            attrs["postal_code"] = postal_code
        if "postal_range_start" in attrs:
            attrs["postal_range_start"] = range_start
        if "postal_range_end" in attrs:
            attrs["postal_range_end"] = range_end
        if not is_serviceable:
            attrs["cod_allowed"] = False

        return attrs


# Shipping Method Serializer
@extend_schema_serializer(component_name="ShippingMethod")
class ShippingMethodSerializer(ShippingManagementSerializer):
    """Serializer for managing ShippingMethod delivery tiers and tax settings."""

    name = StrictStringField(max_length=120)
    code = serializers.SlugField(
        max_length=64,
        required=False,
        allow_blank=True,
        help_text="Normalized lowercase method code (auto-generated from name if omitted).",
    )
    tax_rate = serializers.PrimaryKeyRelatedField(
        queryset=TaxRate.objects.all(),
        required=False,
        allow_null=True,
        default=None,
    )
    is_tax_inclusive = serializers.BooleanField(
        required=False,
        allow_null=True,
        default=None,
    )
    estimated_min_days = StrictIntField(required=False, default=2, min_value=0)
    estimated_max_days = StrictIntField(required=False, default=5, min_value=0)
    display_order = StrictIntField(required=False, default=0, min_value=0)

    class Meta:
        model = ShippingMethod
        fields = [
            "id",
            "code",
            "name",
            "description",
            "carrier_name",
            "supports_cod",
            "is_taxable",
            "tax_rate",
            "is_tax_inclusive",
            "estimated_min_days",
            "estimated_max_days",
            "display_order",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_name(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Shipping method name cannot be blank.")
        return cleaned

    def validate_code(self, value: str) -> str:
        if not value:
            return ""
        return value.strip().lower().replace("-", "_")

    # Input Validation
    def validate(self, attrs):
        inst = self.instance
        if inst is None and not attrs.get("code") and attrs.get("name"):
            attrs["code"] = slugify(attrs["name"]).replace("-", "_")
            if not attrs["code"]:
                raise serializers.ValidationError({"code": "Shipping method code is required."})

        min_days = attrs.get(
            "estimated_min_days", inst.estimated_min_days if inst else 2
        )
        max_days = attrs.get(
            "estimated_max_days", inst.estimated_max_days if inst else 5
        )
        if max_days < min_days:
            raise serializers.ValidationError(
                {"estimated_max_days": "estimated_max_days must be >= estimated_min_days."}
            )

        is_taxable = attrs.get("is_taxable", inst.is_taxable if inst else False)
        tax_rate = attrs.get("tax_rate", inst.tax_rate if inst else None)
        if not is_taxable and tax_rate is not None:
            raise serializers.ValidationError(
                {"tax_rate": "tax_rate cannot be assigned when is_taxable is False."}
            )

        if tax_rate is not None and not tax_rate.is_active:
            is_new_assignment = inst is None or inst.tax_rate_id != tax_rate.pk
            if is_new_assignment or attrs.get("is_active") is True:
                raise serializers.ValidationError(
                    {"tax_rate": "Inactive tax rates cannot be assigned to shipping methods."}
                )

        return attrs


# Shipping Rate Serializer
@extend_schema_serializer(component_name="ShippingRate")
class ShippingRateSerializer(ShippingManagementSerializer):
    """Serializer for zone- and method-scoped FLAT and ORDER_VALUE_SLAB rates."""

    currency = StrictStringField(max_length=3, required=False)
    rate_type = serializers.ChoiceField(
        choices=ShippingRate.RateType.choices,
        required=False,
        default=ShippingRate.RateType.FLAT,
    )
    base_charge = StrictDecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0.00")
    )
    cod_fee = StrictDecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        default=Decimal("0.00"),
    )
    free_shipping_threshold = StrictDecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        allow_null=True,
        default=None,
    )
    min_order_value = StrictDecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        default=Decimal("0.00"),
    )
    max_order_value = StrictDecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        allow_null=True,
        default=None,
    )
    estimated_min_days = StrictIntField(
        required=False, allow_null=True, min_value=0, default=None
    )
    estimated_max_days = StrictIntField(
        required=False, allow_null=True, min_value=0, default=None
    )

    class Meta:
        model = ShippingRate
        # DRF's conditional uniqueness validators require currency before validate()
        # resolves the store default. ShippingRate.save() locks and validates all constraints.
        validators = []
        fields = [
            "id",
            "zone",
            "shipping_method",
            "currency",
            "rate_type",
            "base_charge",
            "cod_fee",
            "free_shipping_threshold",
            "min_order_value",
            "max_order_value",
            "is_cod_eligible",
            "estimated_min_days",
            "estimated_max_days",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    # Input Validation
    def validate(self, attrs):
        inst = self.instance
        raw_currency = attrs.get("currency", inst.currency if inst else None)
        try:
            store_settings = get_store_pricing_settings()
            currency = validate_currency_for_store(raw_currency, store_settings=store_settings)
            if inst is None or "currency" in attrs:
                attrs["currency"] = currency
        except DjangoValidationError as exc:
            _translate_django_validation_error(exc)

        rate_type = attrs.get("rate_type", inst.rate_type if inst else ShippingRate.RateType.FLAT)
        min_val = attrs.get(
            "min_order_value",
            inst.min_order_value if inst else Decimal("0.00"),
        )
        max_val = attrs.get(
            "max_order_value",
            inst.max_order_value if inst else None,
        )

        if rate_type == ShippingRate.RateType.FLAT:
            if min_val != Decimal("0.00"):
                raise serializers.ValidationError(
                    {"min_order_value": "'min_order_value' must be 0.00 for FLAT rates."}
                )
            if max_val is not None:
                raise serializers.ValidationError(
                    {"max_order_value": "'max_order_value' must be NULL for FLAT rates."}
                )
        elif rate_type == ShippingRate.RateType.ORDER_VALUE_SLAB:
            if max_val is not None and max_val <= min_val:
                raise serializers.ValidationError(
                    {
                        "max_order_value": (
                            "'max_order_value' (exclusive upper bound) must exceed 'min_order_value'."
                        )
                    }
                )

        min_days = attrs.get(
            "estimated_min_days", inst.estimated_min_days if inst else None
        )
        max_days = attrs.get(
            "estimated_max_days", inst.estimated_max_days if inst else None
        )
        if (min_days is None) != (max_days is None):
            raise serializers.ValidationError(
                {
                    "estimated_max_days": (
                        "Both estimated_min_days and estimated_max_days must be set together."
                    )
                }
            )
        if min_days is not None and max_days is not None and max_days < min_days:
            raise serializers.ValidationError(
                {"estimated_max_days": "estimated_max_days cannot be less than estimated_min_days."}
            )

        return attrs


# Customer Request Serializers


# Shipping Destination Serializer
@extend_schema_serializer(component_name="ShippingDestinationInput")
class ShippingDestinationSerializer(StrictInputMixin, serializers.Serializer):
    """Normalized customer destination payload preserving leading zeros and alphanumeric postcodes."""

    country = StrictStringField(max_length=100, help_text="Destination country name.")
    state = StrictStringField(
        max_length=100,
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional destination state or province.",
    )
    city = StrictStringField(
        max_length=100,
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional destination city.",
    )
    postal_code = StrictStringField(
        max_length=20,
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=False,
        help_text="Postal/ZIP/PIN code string (leading zeros preserved).",
    )

    # Input Validation
    def validate(self, attrs):
        try:
            return services.normalize_destination(
                country=attrs.get("country"),
                state=attrs.get("state", ""),
                city=attrs.get("city", ""),
                postal_code=attrs.get("postal_code", ""),
            )
        except DjangoValidationError as exc:
            _translate_django_validation_error(exc)


# Shipping Address Selection Serializer
@extend_schema_serializer(component_name="ShippingAddressSelectionInput")
class ShippingAddressSelectionSerializer(StrictInputMixin, serializers.Serializer):
    """Request payload selecting an existing customer Accounts Address by integer PK."""

    address_id = StrictIntField(
        min_value=1,
        help_text="Saved Accounts Address integer ID owned by the authenticated customer.",
    )


# Shipping Serviceability Request Serializer
@extend_schema_serializer(component_name="ShippingServiceabilityInput")
class ShippingServiceabilityRequestSerializer(StrictInputMixin, serializers.Serializer):
    """Supply an inline destination or an authenticated customer's saved address."""

    address_id = StrictIntField(
        required=False,
        allow_null=True,
        default=None,
        min_value=1, max_value=2**63 - 1,
        help_text="Saved customer Address integer ID (mutually exclusive with destination).",
    )
    destination = ShippingDestinationSerializer(
        required=False,
        allow_null=True,
        default=None,
        help_text="Inline normalized destination (mutually exclusive with address_id).",
    )

    # Input Validation
    def validate(self, attrs):
        has_address = attrs.get("address_id") is not None
        has_dest = attrs.get("destination") is not None
        if has_address == has_dest:
            raise serializers.ValidationError(
                "Provide exactly one of 'address_id' or 'destination'."
            )
        return attrs


# Shipping Methods Request Serializer
@extend_schema_serializer(component_name="ShippingMethodsQueryInput")
class ShippingMethodsRequestSerializer(ShippingServiceabilityRequestSerializer):
    """Customer input for querying available shipping methods using Cart subtotal."""

    is_cod = serializers.BooleanField(
        required=False,
        default=False,
        help_text="If True, filters and computes COD fees where Cash on Delivery is eligible.",
    )


# Shipping Quote Request Serializer
@extend_schema_serializer(component_name="ShippingQuoteRequestInput")
class ShippingQuoteRequestSerializer(ShippingMethodsRequestSerializer):
    """Select one shipping method for the live Cart."""

    shipping_method_id = serializers.UUIDField(
        required=False,
        allow_null=True,
        default=None,
        help_text="Selected ShippingMethod UUID (mutually exclusive with shipping_method_code).",
    )
    shipping_method_code = StrictStringField(
        max_length=64,
        required=False,
        allow_null=True,
        allow_blank=False,
        default=None,
        help_text="Selected ShippingMethod code (mutually exclusive with shipping_method_id).",
    )

    def validate_shipping_method_code(self, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower().replace("-", "_")
        if not cleaned:
            raise serializers.ValidationError("shipping_method_code cannot be blank.")
        return cleaned

    # Input Validation
    def validate(self, attrs):
        attrs = super().validate(attrs)
        has_method_id = attrs.get("shipping_method_id") is not None
        has_method_code = attrs.get("shipping_method_code") is not None
        if has_method_id == has_method_code:
            raise serializers.ValidationError(
                "Provide exactly one of 'shipping_method_id' or 'shipping_method_code'."
            )

        return attrs


# Customer Read-Only Response Serializers (Zero DB Queries)


# Shipping Serviceability Response Serializer
@extend_schema_serializer(component_name="ShippingServiceabilityResponse")
class ShippingServiceabilityResponseSerializer(serializers.Serializer):
    """Read-only response matching ``shipping.services.check_serviceability()``."""

    is_serviceable = serializers.BooleanField(read_only=True)
    regional_cod_allowed = serializers.BooleanField(
        source="cod_allowed", read_only=True,
        help_text="Geographic eligibility only. Final COD availability depends on the method and Cart.",
    )
    reason = serializers.CharField(read_only=True, allow_null=True)


# Shipping Quote Response Serializer
@extend_schema_serializer(component_name="ShippingQuoteResponse")
class ShippingQuoteResponseSerializer(serializers.Serializer):
    """Read-only quote response matching ``calculate_shipping_quote()`` and method list items.

    When ``is_tax_inclusive=True``, ``shipping_charge`` already includes
    ``shipping_tax_amount`` and ``total_shipping_cost`` does not add tax again.
    """

    is_serviceable = serializers.BooleanField(read_only=True)
    shipping_method_id = serializers.UUIDField(read_only=True)
    shipping_method_code = serializers.CharField(read_only=True)
    shipping_method_name = serializers.CharField(read_only=True)
    currency = serializers.CharField(read_only=True)
    eligible_subtotal = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True
    )
    base_shipping_charge = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    free_shipping_threshold = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True, allow_null=True
    )
    is_free_shipping = serializers.BooleanField(read_only=True)
    shipping_discount = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    shipping_charge = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    cod_allowed = serializers.BooleanField(read_only=True)
    cod_fee = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    is_taxable = serializers.BooleanField(read_only=True)
    is_tax_inclusive = serializers.BooleanField(read_only=True)
    shipping_tax_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    cod_tax_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True
    )
    total_shipping_cost = serializers.DecimalField(
        max_digits=14, decimal_places=2, read_only=True
    )
    estimated_min_days = serializers.IntegerField(read_only=True)
    estimated_max_days = serializers.IntegerField(read_only=True)


# Shipping Methods Response Serializer
@extend_schema_serializer(component_name="ShippingMethodsResponse")
class ShippingMethodsResponseSerializer(serializers.Serializer):
    """Read-only response matching ``shipping.services.get_available_shipping_methods()``."""

    is_serviceable = serializers.BooleanField(read_only=True)
    currency = serializers.CharField(read_only=True)
    eligible_subtotal = serializers.DecimalField(
        max_digits=20, decimal_places=2, read_only=True
    )
    reason = serializers.CharField(read_only=True, allow_null=True)
    methods = ShippingQuoteResponseSerializer(many=True, read_only=True)


# Shipping Error Response Serializer
@extend_schema_serializer(component_name="ShippingErrorResponse")
class ShippingErrorResponseSerializer(serializers.Serializer):
    """Structured error response schema for Shipping API endpoints."""

    error_code = serializers.CharField(read_only=True, required=False)
    detail = serializers.CharField(read_only=True)
    errors = serializers.JSONField(read_only=True, required=False)
