"""
MindManthan Universal E-Commerce Backend — Catalog Serializers
Module: catalog.serializers
Technology: Django REST Framework (DRF)

Provides production-ready serializers for:
1. CategorySerializer & Attribute Serializers
2. BrandSerializer
3. ProductImageSerializer & ProductVariantSerializer (with nested pricing)
4. ProductSerializer (unified product + pricing creation, variant pricing & price range)
5. TaxRateSerializer & ProductPrice serializers
"""

from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema_field, extend_schema_serializer
from rest_framework import serializers

from .models import (
    AttributeDefinition,
    AttributeOption,
    Brand,
    Category,
    CategoryAttribute,
    Product,
    ProductImage,
    ProductPrice,
    ProductVariant,
    TaxRate,
    compute_canonical_combination_key,
)
from .pricing import (
    compute_variant_price_range,
    format_pricing_response,
    get_store_pricing_settings,
    select_price_for_currency,
    serialize_product_price,
    upsert_product_price,
    validate_currency_for_store,
    validate_price_within_mrp,
)
from .services import DynamicAttributeValidationService

ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif", "avif"}
MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


# ATTRIBUTE OPTION SERIALIZER

# Attribute Option Serializer
class AttributeOptionSerializer(serializers.ModelSerializer):
    """
    Serializer for predefined options of Select/MultiSelect attributes.
    """

    attribute = serializers.PrimaryKeyRelatedField(
        queryset=AttributeDefinition.objects.all(),
        required=False,
        help_text="Parent AttributeDefinition UUID.",
    )

    class Meta:
        model = AttributeOption
        fields = [
            "id",
            "attribute",
            "label",
            "value",
            "display_order",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_value(self, value: str) -> str:
        value = value.strip().lower().replace("-", "_")
        if not value:
            raise serializers.ValidationError("Option value cannot be blank.")
        return value

    # Input Validation
    def validate(self, data: dict) -> dict:
        attr = data.get("attribute") or (self.instance.attribute if self.instance else None) or self.context.get("attribute")
        val = data.get("value") or (self.instance.value if self.instance else None)
        if attr and val:
            qs = AttributeOption.objects.filter(attribute=attr, value=val)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"value": f"An option with value '{val}' already exists for attribute '{attr.name}'."}
                )
        return data


# ATTRIBUTE DEFINITION SERIALIZER

# Attribute Definition Serializer
class AttributeDefinitionSerializer(serializers.ModelSerializer):
    """
    Serializer for AttributeDefinition master registry.
    Includes nested active and inactive options.
    """

    options = AttributeOptionSerializer(many=True, read_only=True)
    code = serializers.SlugField(
        max_length=100,
        required=False,
        allow_blank=True,
        help_text="Unique stable code (e.g. 'ram', 'color'). Auto-generated from name if omitted.",
    )

    class Meta:
        model = AttributeDefinition
        fields = [
            "id",
            "name",
            "code",
            "data_type",
            "description",
            "unit",
            "is_active",
            "options",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "options", "created_at", "updated_at"]

    def validate_code(self, value: str) -> str:
        if value:
            value = value.strip().lower().replace("-", "_")
            qs = AttributeDefinition.objects.filter(code=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(f"Attribute code '{value}' is already taken.")
        return value


# CATEGORY ATTRIBUTE MAPPING SERIALIZER

# Category Attribute Serializer
class CategoryAttributeSerializer(serializers.ModelSerializer):
    """
    Serializer for mapping Attributes to Categories.
    """

    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        help_text="Category UUID.",
    )
    category_name = serializers.CharField(source="category.name", read_only=True)
    attribute = serializers.PrimaryKeyRelatedField(
        queryset=AttributeDefinition.objects.all(),
        help_text="AttributeDefinition UUID.",
    )
    attribute_name = serializers.CharField(source="attribute.name", read_only=True)
    attribute_code = serializers.CharField(source="attribute.code", read_only=True)
    data_type = serializers.CharField(source="attribute.data_type", read_only=True)
    unit = serializers.CharField(source="attribute.unit", read_only=True)
    options = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = CategoryAttribute
        fields = [
            "id",
            "category",
            "category_name",
            "attribute",
            "attribute_name",
            "attribute_code",
            "data_type",
            "unit",
            "is_required",
            "is_filterable",
            "is_searchable",
            "is_variant_attribute",
            "display_order",
            "validation_config",
            "options",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "category_name",
            "attribute_name",
            "attribute_code",
            "data_type",
            "unit",
            "options",
            "created_at",
            "updated_at",
        ]

    def get_options(self, obj) -> list[dict]:
        """Returns active options for Select/MultiSelect attributes."""
        if obj.attribute.data_type in (
            AttributeDefinition.DataType.SELECT,
            AttributeDefinition.DataType.MULTISELECT,
        ):
            return [
                {
                    "id": str(opt.id),
                    "label": opt.label,
                    "value": opt.value,
                    "display_order": opt.display_order,
                }
                for opt in obj.attribute.options.filter(is_active=True).order_by("display_order", "label")
            ]
        return []

    # Input Validation
    def validate(self, data: dict) -> dict:
        cat = data.get("category") or (self.instance.category if self.instance else None)
        attr = data.get("attribute") or (self.instance.attribute if self.instance else None)
        if cat and attr:
            qs = CategoryAttribute.objects.filter(category=cat, attribute=attr)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"attribute": f"Attribute '{attr.name}' is already mapped to category '{cat.name}'."}
                )
        return data


# CATEGORY CONFIGURATION SERIALIZER (FOR DYNAMIC FRONTEND FORM GENERATION)

# Category Configuration Attribute Serializer
class CategoryConfigurationAttributeSerializer(serializers.Serializer):
    """Attribute specification item within category configuration."""

    id = serializers.UUIDField(source="attribute.id")
    name = serializers.CharField(source="attribute.name")
    code = serializers.CharField(source="attribute.code")
    data_type = serializers.CharField(source="attribute.data_type")
    unit = serializers.CharField(source="attribute.unit")
    description = serializers.CharField(source="attribute.description")
    is_required = serializers.BooleanField()
    is_filterable = serializers.BooleanField()
    is_searchable = serializers.BooleanField()
    is_variant_attribute = serializers.BooleanField()
    display_order = serializers.IntegerField()
    validation_config = serializers.DictField()
    options = serializers.SerializerMethodField()

    def get_options(self, obj) -> list[dict]:
        if obj.attribute.data_type in (
            AttributeDefinition.DataType.SELECT,
            AttributeDefinition.DataType.MULTISELECT,
        ):
            return [
                {
                    "id": str(opt.id),
                    "label": opt.label,
                    "value": opt.value,
                    "display_order": opt.display_order,
                }
                for opt in obj.attribute.options.filter(is_active=True).order_by("display_order", "label")
            ]
        return []


# Category Configuration Serializer
class CategoryConfigurationSerializer(serializers.Serializer):
    """
    Returns full dynamic product creation form configuration for a category.
    Frontend consumes this payload to dynamically render all input widgets,
    validation rules, units, and dropdown options.
    """

    category_id = serializers.UUIDField(source="id")
    category_name = serializers.CharField(source="name")
    category_slug = serializers.CharField(source="slug")
    attributes = serializers.SerializerMethodField()

    def get_attributes(self, obj) -> list[dict]:
        cat_attrs = (
            CategoryAttribute.objects.filter(category=obj, attribute__is_active=True)
            .select_related("attribute")
            .prefetch_related("attribute__options")
            .order_by("display_order", "created_at")
        )
        return CategoryConfigurationAttributeSerializer(cat_attrs, many=True).data


# ============================================================================
# TAX RATE & PRODUCT PRICE SERIALIZERS
# ============================================================================


# Translate Django Validation Error
def _translate_django_validation_error(exc: DjangoValidationError):
    """Convert Django ValidationError into DRF ValidationError preserving field errors."""
    if hasattr(exc, "message_dict"):
        raise serializers.ValidationError(exc.message_dict) from exc
    raise serializers.ValidationError(exc.messages) from exc


# Tax Rate Serializer
@extend_schema_serializer(component_name="CatalogTaxRate")
class TaxRateSerializer(serializers.ModelSerializer):
    """Serializer for dynamic reusable TaxRate configuration inside Catalog."""

    code = serializers.SlugField(
        max_length=60,
        required=False,
        allow_blank=True,
        help_text="Unique tax identifier (e.g. 'gst_18', 'zero_rated'). Auto-generated from name if omitted.",
    )
    rate_percentage = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("100.00"),
        help_text="Tax percentage between 0.00 and 100.00.",
    )
    hsn_sac_code = serializers.CharField(
        max_length=20,
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional HSN/SAC tax classification code.",
    )

    class Meta:
        model = TaxRate
        fields = [
            "id",
            "name",
            "code",
            "rate_percentage",
            "hsn_sac_code",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_name(self, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise serializers.ValidationError("Tax rate name cannot be blank.")
        return cleaned

    def validate_code(self, value: str) -> str:
        if value:
            normalized = value.strip().lower().replace("-", "_")
            qs = TaxRate.objects.filter(code__iexact=normalized)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    f"A tax rate with code '{normalized}' already exists."
                )
            return normalized
        return value

    def validate_hsn_sac_code(self, value: str) -> str:
        return (value or "").strip().upper()

    def validate_rate_percentage(self, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise serializers.ValidationError("Tax rate must be a finite decimal number.")
        return value

    # Create Operation
    def create(self, validated_data):
        try:
            return super().create(validated_data)
        except (DjangoValidationError, IntegrityError) as exc:
            if isinstance(exc, DjangoValidationError):
                _translate_django_validation_error(exc)
            raise serializers.ValidationError(
                {"code": "A tax rate with this code already exists."}
            ) from exc

    # Update Operation
    def update(self, instance, validated_data):
        try:
            return super().update(instance, validated_data)
        except (DjangoValidationError, IntegrityError) as exc:
            if isinstance(exc, DjangoValidationError):
                _translate_django_validation_error(exc)
            raise serializers.ValidationError(
                {"code": "A tax rate with this code already exists."}
            ) from exc


# Product Price Write Serializer
class ProductPriceWriteSerializer(serializers.Serializer):
    """Input serializer for product-level or variant-level pricing configuration."""

    currency = serializers.CharField(
        max_length=3,
        required=False,
        allow_blank=True,
        help_text="3-letter ISO 4217 currency code (defaults to StoreConfig.currency).",
    )
    mrp = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        help_text="Maximum Retail Price (tax-inclusive ceiling, >= 0.00).",
    )
    selling_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        help_text="Selling price before or including tax based on is_tax_inclusive.",
    )
    tax_rate = serializers.PrimaryKeyRelatedField(
        queryset=TaxRate.objects.all(),
        required=False,
        allow_null=True,
        help_text="Optional active TaxRate UUID.",
    )
    is_tax_inclusive = serializers.BooleanField(
        required=False,
        allow_null=True,
        help_text="Optional override for tax inclusivity; null inherits StoreConfig.",
    )
    is_active = serializers.BooleanField(
        required=False,
        default=True,
        help_text="Whether this price record is active and purchasable.",
    )

    def _get_store_settings(self) -> dict:
        if "_store_pricing_settings" in self.context:
            return self.context["_store_pricing_settings"]
        return get_store_pricing_settings()

    # Input Validation
    def validate(self, attrs: dict) -> dict:
        store_settings = self._get_store_settings()
        existing_price: ProductPrice | None = self.context.get("existing_price")

        if "currency" in attrs and attrs["currency"]:
            try:
                attrs["currency"] = validate_currency_for_store(
                    attrs["currency"], store_settings=store_settings
                )
            except DjangoValidationError as exc:
                _translate_django_validation_error(exc)
        elif existing_price is not None:
            attrs["currency"] = existing_price.currency
        else:
            attrs["currency"] = validate_currency_for_store(
                None, store_settings=store_settings
            )

        # Require explicit repricing when switching currency of an existing price record
        if (
            existing_price is not None
            and attrs["currency"] != existing_price.currency
            and ("mrp" not in attrs or "selling_price" not in attrs)
        ):
            raise serializers.ValidationError(
                {
                    "currency": (
                        "Changing currency requires explicit repricing; "
                        "provide both 'mrp' and 'selling_price'."
                    )
                }
            )

        if existing_price is None:
            if "mrp" not in attrs:
                raise serializers.ValidationError({"mrp": "This field is required."})
            if "selling_price" not in attrs:
                raise serializers.ValidationError({"selling_price": "This field is required."})

        mrp = attrs.get("mrp", existing_price.mrp if existing_price else None)
        selling_price = attrs.get(
            "selling_price", existing_price.selling_price if existing_price else None
        )

        if not mrp.is_finite() or not selling_price.is_finite():
            raise serializers.ValidationError(
                "Monetary values must be finite decimal numbers (NaN/Infinity not allowed)."
            )

        if selling_price > mrp:
            raise serializers.ValidationError(
                {"selling_price": "Selling price cannot exceed MRP."}
            )

        tax_rate = attrs.get(
            "tax_rate", existing_price.tax_rate if existing_price else None
        )
        if tax_rate is not None and not tax_rate.is_active:
            is_new_assignment = (
                existing_price is None or existing_price.tax_rate_id != tax_rate.pk
            )
            if is_new_assignment:
                raise serializers.ValidationError(
                    {"tax_rate": "Inactive tax rates cannot be used for new price assignments."}
                )

        is_tax_inclusive = attrs.get(
            "is_tax_inclusive",
            existing_price.is_tax_inclusive if existing_price else None,
        )

        try:
            validate_price_within_mrp(
                mrp=mrp,
                selling_price=selling_price,
                tax_rate=tax_rate,
                is_tax_inclusive=is_tax_inclusive,
                currency=attrs["currency"],
                store_settings=store_settings,
                field_name="selling_price",
            )
        except DjangoValidationError as exc:
            _translate_django_validation_error(exc)

        attrs["mrp"] = mrp
        attrs["selling_price"] = selling_price
        attrs["tax_rate"] = tax_rate
        attrs["is_tax_inclusive"] = is_tax_inclusive
        if existing_price is not None and "is_active" not in self.initial_data:
            attrs["is_active"] = existing_price.is_active

        return attrs


# Product Price Calculated Serializer
class ProductPriceCalculatedSerializer(serializers.Serializer):
    """Calculated pricing breakdown returned within product, variant, and pricing APIs."""

    id = serializers.UUIDField(read_only=True)
    currency = serializers.CharField(read_only=True, help_text="ISO 4217 3-letter currency code.")
    mrp = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    selling_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    base_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    discount_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    discount_percentage = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True)
    tax_rate = serializers.UUIDField(read_only=True, allow_null=True)
    tax_rate_code = serializers.CharField(read_only=True, allow_null=True)
    tax_percentage = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True)
    tax_amount = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    is_tax_inclusive = serializers.BooleanField(read_only=True)
    final_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    is_active = serializers.BooleanField(read_only=True)


# Product Price Range Serializer
class ProductPriceRangeSerializer(serializers.Serializer):
    """Minimum and maximum payable prices across active variants in a single currency."""

    currency = serializers.CharField(read_only=True)
    min_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    max_price = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)


# Pricing Nested Field
@extend_schema_field(ProductPriceCalculatedSerializer(allow_null=True))
class PricingNestedField(serializers.Field):
    """Custom nested field accepting write pricing payloads and outputting calculated breakdowns."""

    def get_attribute(self, instance):
        return instance

    def _get_store_settings_and_currency(self) -> tuple[dict, str, bool]:
        context = getattr(self, "context", {}) or {}
        store_settings = context.get("_store_pricing_settings")
        if store_settings is None:
            store_settings = get_store_pricing_settings()
        currency = context.get("_pricing_currency") or store_settings["currency"]
        can_view_all = bool(context.get("_can_view_all_products", False))
        return store_settings, currency, can_view_all

    def to_internal_value(self, data):
        if data is None:
            return None
        if not isinstance(data, dict):
            raise serializers.ValidationError("Pricing must be a JSON object.")

        existing_price = None
        parent_instance = getattr(self.parent, "instance", None)
        if parent_instance is not None:
            store_settings, target_currency, _ = self._get_store_settings_and_currency()
            raw_curr = data.get("currency")
            if raw_curr:
                try:
                    target_currency = validate_currency_for_store(
                        raw_curr, store_settings=store_settings
                    )
                except DjangoValidationError:
                    pass
            if isinstance(parent_instance, Product):
                existing_price = (
                    ProductPrice.objects.filter(
                        product=parent_instance,
                        variant__isnull=True,
                        currency=target_currency,
                    )
                    .select_related("tax_rate")
                    .first()
                )
            elif isinstance(parent_instance, ProductVariant):
                existing_price = (
                    ProductPrice.objects.filter(
                        product_id=parent_instance.product_id,
                        variant=parent_instance,
                        currency=target_currency,
                    )
                    .select_related("tax_rate")
                    .first()
                )

        ctx = dict(getattr(self, "context", {}) or {})
        if existing_price is not None:
            ctx["existing_price"] = existing_price

        write_serializer = ProductPriceWriteSerializer(data=data, context=ctx)
        write_serializer.is_valid(raise_exception=True)
        return write_serializer.validated_data

    # Format Response
    def to_representation(self, instance):
        store_settings, currency, can_view_all = self._get_store_settings_and_currency()
        if hasattr(instance, "_prefetched_objects_cache") and "catalog_prices" in instance._prefetched_objects_cache:
            prices = instance._prefetched_objects_cache["catalog_prices"]
        elif isinstance(instance, Product):
            prices = instance.catalog_prices.filter(variant__isnull=True).select_related("tax_rate")
        else:
            prices = instance.catalog_prices.select_related("tax_rate")

        matched = select_price_for_currency(
            prices, currency=currency, include_inactive=can_view_all
        )
        breakdown = serialize_product_price(
            matched,
            store_settings=store_settings,
            include_inactive=can_view_all,
        )
        return format_pricing_response(breakdown)


# PRODUCT VARIANT SERIALIZER

# Product Variant Serializer
class ProductVariantSerializer(serializers.ModelSerializer):
    """
    Serializer for purchasable ProductVariant combinations with nested pricing support.
    Validates variant attributes against category variant specifications,
    enforces active options, and prevents duplicate combinations.
    """

    product = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(),
        required=False,
        help_text="Product to which this variant belongs.",
    )
    product_name = serializers.CharField(source="product.name", read_only=True)
    images = serializers.SerializerMethodField(read_only=True)
    pricing = PricingNestedField(
        required=False,
        allow_null=True,
        help_text="Variant-specific pricing input (on write) or calculated breakdown (on read).",
    )
    is_purchasable = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ProductVariant
        fields = [
            "id",
            "product",
            "product_name",
            "sku",
            "attributes",
            "combination_key",
            "is_active",
            "display_order",
            "pricing",
            "is_purchasable",
            "images",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "product_name",
            "combination_key",
            "is_purchasable",
            "images",
            "created_at",
            "updated_at",
        ]

    def get_is_purchasable(self, obj) -> bool:
        if not obj.is_active:
            return False
        store_settings = self.context.get("_store_pricing_settings") or get_store_pricing_settings()
        currency = self.context.get("_pricing_currency") or store_settings["currency"]
        prices = (
            obj._prefetched_objects_cache["catalog_prices"]
            if hasattr(obj, "_prefetched_objects_cache") and "catalog_prices" in obj._prefetched_objects_cache
            else obj.catalog_prices.select_related("tax_rate").all()
        )
        matched = select_price_for_currency(prices, currency=currency, include_inactive=False)
        return (
            serialize_product_price(matched, store_settings=store_settings, include_inactive=False)
            is not None
        )

    def get_images(self, obj) -> list[dict]:
        request = self.context.get("request")
        return [
            {
                "id": str(img.id),
                "image": request.build_absolute_uri(img.image.url) if request and img.image else (img.image.url if img.image else None),
                "alt_text": img.alt_text,
                "is_primary": img.is_primary,
                "display_order": img.display_order,
            }
            for img in obj.images.all()
        ]

    def to_internal_value(self, data):
        nested_product = self.context.get("product")
        if (
            nested_product is not None
            and isinstance(data, dict)
            and "product" in data
            and data.get("product") not in (None, "")
        ):
            if str(data.get("product")).strip() != str(nested_product.pk):
                raise serializers.ValidationError(
                    {"product": "Payload product ID conflicts with the URL product."}
                )
        ret = super().to_internal_value(data)
        if nested_product is not None:
            ret["product"] = nested_product
        if "attributes" in ret and isinstance(ret["attributes"], dict):
            ret["combination_key"] = compute_canonical_combination_key(ret["attributes"])
        return ret

    def validate_sku(self, value: str) -> str:
        value = value.strip().upper()
        if not value:
            raise serializers.ValidationError("Variant SKU cannot be blank.")
        qs = ProductVariant.objects.filter(sku__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(f"A product variant with SKU '{value}' already exists.")
        return value

    # Input Validation
    def validate(self, data: dict) -> dict:
        product = data.get("product") or (self.instance.product if self.instance else None) or self.context.get("product")
        if not product and not self.instance:
            raise serializers.ValidationError({"product": "Product reference is required."})

        # Validate variant attributes
        attributes = data.get("attributes")
        if attributes is None and self.instance:
            attributes = self.instance.attributes
        if attributes is not None:
            try:
                validated_attrs = DynamicAttributeValidationService.validate_variant_attributes(
                    product=product,
                    variant_attributes=attributes,
                    variant_instance=self.instance,
                )
                data["attributes"] = validated_attrs
            except DjangoValidationError as exc:
                raise serializers.ValidationError(
                    {"attributes": exc.message_dict if hasattr(exc, "message_dict") else exc.messages}
                )

        return data

    # Create Operation
    @transaction.atomic
    def create(self, validated_data: dict) -> ProductVariant:
        pricing_data = validated_data.pop("pricing", None)
        variant = super().create(validated_data)
        if pricing_data is not None:
            try:
                upsert_product_price(
                    product=variant.product,
                    variant=variant,
                    mrp=pricing_data["mrp"],
                    selling_price=pricing_data["selling_price"],
                    currency=pricing_data["currency"],
                    tax_rate=pricing_data.get("tax_rate"),
                    is_tax_inclusive=pricing_data.get("is_tax_inclusive"),
                    is_active=pricing_data.get("is_active", True),
                )
            except DjangoValidationError as exc:
                _translate_django_validation_error(exc)
        return variant

    # Update Operation
    @transaction.atomic
    def update(self, instance: ProductVariant, validated_data: dict) -> ProductVariant:
        pricing_data = validated_data.pop("pricing", None)
        variant = super().update(instance, validated_data)
        if pricing_data is not None:
            try:
                upsert_product_price(
                    product=variant.product,
                    variant=variant,
                    mrp=pricing_data["mrp"],
                    selling_price=pricing_data["selling_price"],
                    currency=pricing_data["currency"],
                    tax_rate=pricing_data.get("tax_rate"),
                    is_tax_inclusive=pricing_data.get("is_tax_inclusive"),
                    is_active=pricing_data.get("is_active", True),
                )
            except DjangoValidationError as exc:
                _translate_django_validation_error(exc)
        return variant


# CATEGORY SERIALIZER
class CategorySerializer(serializers.ModelSerializer):
    """
    Universal Category serializer supporting nested subcategories.
    Enforces self-parent prevention, ancestor circularity detection,
    and active-parent validation.
    """

    parent = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        required=False,
        allow_null=True,
        help_text="UUID of parent category for nested hierarchy. Set null for root category.",
    )
    parent_name = serializers.CharField(
        source="parent.name",
        read_only=True,
        default=None,
        help_text="Human-readable name of the parent category.",
    )
    parent_slug = serializers.CharField(
        source="parent.slug",
        read_only=True,
        default=None,
        help_text="URL slug of the parent category.",
    )
    ancestors = serializers.SerializerMethodField(
        read_only=True,
        help_text="Ordered list of ancestor categories from root to immediate parent.",
    )
    slug = serializers.SlugField(
        max_length=255,
        required=False,
        allow_blank=True,
        help_text="Unique URL slug. Auto-generated from name if omitted.",
    )

    class Meta:
        model = Category
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "image",
            "parent",
            "parent_name",
            "parent_slug",
            "ancestors",
            "is_active",
            "display_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_ancestors(self, obj) -> list[dict]:
        """Returns breadcrumb-ready ancestor chain for navigation."""
        return [
            {"id": str(ancestor.id), "name": ancestor.name, "slug": ancestor.slug}
            for ancestor in obj.get_ancestors()
        ]

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Category name cannot be blank.")
        return value

    def validate_slug(self, value: str) -> str:
        if value:
            value = value.strip().lower()
            qs = Category.objects.filter(slug=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(f"A category with slug '{value}' already exists.")
        return value

    def validate_parent(self, value: Category | None) -> Category | None:
        """
        Validates parent relationship:
        1. Prevent self-parenting.
        2. Prevent circular reference (assigning a descendant as parent).
        """
        if value and self.instance:
            # 1. Prevent self-parenting
            if value.pk == self.instance.pk:
                raise serializers.ValidationError("A category cannot be its own parent.")

            # 2. Prevent circular hierarchy (ensure proposed parent is not a descendant)
            current_ancestor = value
            visited = set()
            while current_ancestor is not None:
                if current_ancestor.pk == self.instance.pk:
                    raise serializers.ValidationError(
                        f"Circular hierarchy detected: Cannot set '{value.name}' as parent "
                        f"because it is already a descendant of '{self.instance.name}'."
                    )
                if current_ancestor.pk in visited:
                    break
                visited.add(current_ancestor.pk)
                current_ancestor = current_ancestor.parent

        return value

    # Input Validation
    def validate(self, data: dict) -> dict:
        """
        Cross-field validation:
        1. Ensures an active category cannot be assigned to an inactive parent.
        """
        parent = data.get("parent", self.instance.parent if self.instance else None)
        is_active = data.get("is_active", self.instance.is_active if self.instance else True)

        if parent and not parent.is_active and is_active:
            raise serializers.ValidationError({
                "parent": (
                    f"Cannot assign inactive parent category '{parent.name}' to an active category. "
                    "Either activate the parent category first or set this category to inactive."
                )
            })

        return data


# BRAND SERIALIZER

# Brand Serializer
class BrandSerializer(serializers.ModelSerializer):
    """
    Brand / Manufacturer serializer.
    Handles brand profile details, logo validation,
    and URL slug uniqueness.
    """

    slug = serializers.SlugField(
        max_length=255,
        required=False,
        allow_blank=True,
        help_text="Unique URL slug. Auto-generated from name if omitted.",
    )
    description = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        help_text="Optional detailed brand background or manufacturer overview.",
    )
    products_count = serializers.IntegerField(
        source="products.count",
        read_only=True,
        help_text="Total number of products associated with this brand.",
    )

    class Meta:
        model = Brand
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "logo",
            "is_active",
            "products_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "products_count", "created_at", "updated_at"]

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Brand name cannot be blank.")
        return value

    def validate_description(self, value: str | None) -> str:
        if value is None:
            return ""
        return value.strip()

    def validate_slug(self, value: str) -> str:
        if value:
            value = value.strip().lower()
            qs = Brand.objects.filter(slug=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(f"A brand with slug '{value}' already exists.")
        return value

    def validate_logo(self, value):
        if value:
            ext = value.name.split(".")[-1].lower() if "." in value.name else ""
            if ext not in ALLOWED_IMAGE_EXTENSIONS:
                raise serializers.ValidationError(
                    f"Unsupported image format '.{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}."
                )
            if value.size > MAX_IMAGE_SIZE_BYTES:
                raise serializers.ValidationError("Logo image file size cannot exceed 10 MB.")
        return value


# PRODUCT IMAGE SERIALIZER

# Product Image Serializer
class ProductImageSerializer(serializers.ModelSerializer):
    """
    Product and variant gallery image serializer.
    Validates file formats, sizes, and product-variant ownership.
    """

    product = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(),
        required=False,
        help_text="Product UUID to which this image belongs.",
    )
    variant = serializers.PrimaryKeyRelatedField(
        queryset=ProductVariant.objects.all(),
        required=False,
        allow_null=True,
        help_text="Optional ProductVariant UUID for variant-specific gallery images.",
    )

    class Meta:
        model = ProductImage
        fields = [
            "id",
            "product",
            "variant",
            "image",
            "alt_text",
            "is_primary",
            "display_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
        # Allow model atomic save() to unmark previous scope primary images; DB partial
        # unique constraints remain authoritative.
        validators = []

    def validate_image(self, value):
        ext = value.name.split(".")[-1].lower() if "." in value.name else ""
        if ext not in ALLOWED_IMAGE_EXTENSIONS:
            raise serializers.ValidationError(
                f"Unsupported image format '.{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}."
            )
        if value.size > MAX_IMAGE_SIZE_BYTES:
            raise serializers.ValidationError("Product image file size cannot exceed 10 MB.")
        return value

    def validate_alt_text(self, value: str) -> str:
        return value.strip() if value else ""

    # Input Validation
    def validate(self, data: dict) -> dict:
        """
        Validates product presence on creation and ensures variant (if set)
        belongs to the target product.
        """
        product = (
            data.get("product")
            or (self.instance.product if self.instance else None)
            or self.context.get("product")
        )
        if not product and not self.instance:
            raise serializers.ValidationError({"product": "Product reference is required."})

        variant = data.get(
            "variant",
            self.instance.variant if self.instance else self.context.get("variant"),
        )
        if variant is not None and product is not None and variant.product_id != product.id:
            raise serializers.ValidationError(
                {"variant": f"Variant '{variant.sku}' does not belong to product '{product.name}'."}
            )
        return data

    # Create Operation
    def create(self, validated_data: dict) -> ProductImage:
        try:
            return super().create(validated_data)
        except DjangoValidationError as exc:
            _translate_django_validation_error(exc)

    # Update Operation
    def update(self, instance: ProductImage, validated_data: dict) -> ProductImage:
        try:
            return super().update(instance, validated_data)
        except DjangoValidationError as exc:
            _translate_django_validation_error(exc)


# PRODUCT SERIALIZER

# Product Serializer
class ProductSerializer(serializers.ModelSerializer):
    """
    Universal Product serializer for any retail vertical.
    Enforces SKU normalization, JSON attributes validation,
    and active category/brand reference checks.
    Includes nested read-only product images.
    """

    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        help_text="Primary category UUID assignment.",
    )
    category_name = serializers.CharField(
        source="category.name",
        read_only=True,
        help_text="Human-readable primary category name.",
    )
    brand = serializers.PrimaryKeyRelatedField(
        queryset=Brand.objects.all(),
        required=False,
        allow_null=True,
        help_text="Optional manufacturer or brand UUID.",
    )
    brand_name = serializers.CharField(
        source="brand.name",
        read_only=True,
        default=None,
        help_text="Human-readable brand name.",
    )
    images = ProductImageSerializer(
        many=True,
        read_only=True,
        help_text="List of gallery images associated with this product.",
    )
    variants = ProductVariantSerializer(
        many=True,
        read_only=True,
        help_text="List of purchasable product variants.",
    )
    pricing = PricingNestedField(
        required=False,
        allow_null=True,
        help_text="Product-level pricing input (on write) or calculated breakdown (on read).",
    )
    price_range = serializers.SerializerMethodField(
        read_only=True,
        help_text="Min/max final payable price across active variants in the active currency.",
    )
    is_purchasable = serializers.SerializerMethodField(
        read_only=True,
        help_text="True when active and backed by valid active pricing (product-level or active variant).",
    )
    primary_image = serializers.SerializerMethodField(
        read_only=True,
        help_text="Primary thumbnail image details for cards and listings.",
    )
    slug = serializers.SlugField(
        max_length=255,
        required=False,
        allow_blank=True,
        help_text="Unique URL slug. Auto-generated from name if omitted.",
    )

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "sku",
            "short_description",
            "description",
            "category",
            "category_name",
            "brand",
            "brand_name",
            "attributes",
            "pricing",
            "price_range",
            "is_purchasable",
            "variants",
            "images",
            "primary_image",
            "is_active",
            "is_featured",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "category_name",
            "brand_name",
            "price_range",
            "is_purchasable",
            "variants",
            "images",
            "primary_image",
            "created_at",
            "updated_at",
        ]

    def _get_pricing_context(self) -> tuple[dict, str]:
        store_settings = (
            self.context.get("_store_pricing_settings") or get_store_pricing_settings()
        )
        currency = self.context.get("_pricing_currency") or store_settings["currency"]
        return store_settings, currency

    @extend_schema_field(ProductPriceRangeSerializer(allow_null=True))
    def get_price_range(self, obj) -> dict | None:
        store_settings, currency = self._get_pricing_context()
        variants = (
            obj._prefetched_objects_cache["variants"]
            if hasattr(obj, "_prefetched_objects_cache")
            and "variants" in obj._prefetched_objects_cache
            else obj.variants.prefetch_related("catalog_prices__tax_rate").all()
        )
        return compute_variant_price_range(
            variants, currency=currency, store_settings=store_settings
        )

    def get_is_purchasable(self, obj) -> bool:
        if not obj.is_active:
            return False
        store_settings, currency = self._get_pricing_context()
        variants = (
            list(obj._prefetched_objects_cache["variants"])
            if hasattr(obj, "_prefetched_objects_cache")
            and "variants" in obj._prefetched_objects_cache
            else list(obj.variants.prefetch_related("catalog_prices__tax_rate").all())
        )
        if variants:
            for variant in variants:
                if not variant.is_active:
                    continue
                var_prices = (
                    variant._prefetched_objects_cache["catalog_prices"]
                    if hasattr(variant, "_prefetched_objects_cache")
                    and "catalog_prices" in variant._prefetched_objects_cache
                    else variant.catalog_prices.select_related("tax_rate").all()
                )
                matched = select_price_for_currency(
                    var_prices, currency=currency, include_inactive=False
                )
                if serialize_product_price(
                    matched, store_settings=store_settings, include_inactive=False
                ) is not None:
                    return True
            return False

        prod_prices = (
            obj._prefetched_objects_cache["catalog_prices"]
            if hasattr(obj, "_prefetched_objects_cache")
            and "catalog_prices" in obj._prefetched_objects_cache
            else obj.catalog_prices.filter(variant__isnull=True).select_related("tax_rate")
        )
        matched = select_price_for_currency(
            prod_prices, currency=currency, include_inactive=False
        )
        return (
            serialize_product_price(
                matched, store_settings=store_settings, include_inactive=False
            )
            is not None
        )

    # Create Operation
    @transaction.atomic
    def create(self, validated_data: dict) -> Product:
        pricing_data = validated_data.pop("pricing", None)
        product = super().create(validated_data)
        if pricing_data is not None:
            try:
                upsert_product_price(
                    product=product,
                    variant=None,
                    mrp=pricing_data["mrp"],
                    selling_price=pricing_data["selling_price"],
                    currency=pricing_data["currency"],
                    tax_rate=pricing_data.get("tax_rate"),
                    is_tax_inclusive=pricing_data.get("is_tax_inclusive"),
                    is_active=pricing_data.get("is_active", True),
                )
            except DjangoValidationError as exc:
                _translate_django_validation_error(exc)
        return product

    # Update Operation
    @transaction.atomic
    def update(self, instance: Product, validated_data: dict) -> Product:
        pricing_data = validated_data.pop("pricing", None)
        product = super().update(instance, validated_data)
        if pricing_data is not None:
            try:
                upsert_product_price(
                    product=product,
                    variant=None,
                    mrp=pricing_data["mrp"],
                    selling_price=pricing_data["selling_price"],
                    currency=pricing_data["currency"],
                    tax_rate=pricing_data.get("tax_rate"),
                    is_tax_inclusive=pricing_data.get("is_tax_inclusive"),
                    is_active=pricing_data.get("is_active", True),
                )
            except DjangoValidationError as exc:
                _translate_django_validation_error(exc)
        return product

    def to_internal_value(self, data):
        """Normalize empty brand string ('') to None so unbranded products succeed seamlessly."""
        if isinstance(data, dict) and isinstance(data.get("brand"), str) and not data.get("brand").strip():
            data = data.copy()
            data["brand"] = None
        return super().to_internal_value(data)

    def get_primary_image(self, obj) -> dict | None:
        """Returns the product-level primary image (or variant/fallback gallery image)."""
        if hasattr(obj, "_prefetched_objects_cache") and "images" in obj._prefetched_objects_cache:
            images = list(obj._prefetched_objects_cache["images"])
            ordered = sorted(
                images,
                key=lambda img: (
                    img.display_order,
                    -img.created_at.timestamp() if img.created_at else 0,
                ),
            )
            primary = next((img for img in ordered if img.is_primary and img.variant_id is None), None)
            if not primary:
                primary = next((img for img in ordered if img.is_primary), None)
            if not primary:
                primary = next((img for img in ordered if img.variant_id is None), None)
            if not primary and ordered:
                primary = ordered[0]
        else:
            primary = obj.images.filter(variant__isnull=True, is_primary=True).first()
            if not primary:
                primary = obj.images.filter(is_primary=True).first()
            if not primary:
                primary = obj.images.filter(variant__isnull=True).order_by("display_order", "-created_at").first()
            if not primary:
                primary = obj.images.order_by("display_order", "-created_at").first()

        if primary:
            request = self.context.get("request")
            image_url = primary.image.url if primary.image else None
            if image_url and request:
                image_url = request.build_absolute_uri(image_url)
            return {
                "id": str(primary.id),
                "image": image_url,
                "alt_text": primary.alt_text,
                "is_primary": primary.is_primary,
            }
        return None

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Product name cannot be blank.")
        return value

    def validate_sku(self, value: str) -> str:
        """
        Normalizes SKU to uppercase and trimmed string, matching model behavior.
        Enforces SKU uniqueness across the catalog.
        """
        value = value.strip().upper()
        if not value:
            raise serializers.ValidationError("SKU cannot be blank.")

        qs = Product.objects.filter(sku__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(f"A product with SKU '{value}' already exists.")

        return value

    def validate_slug(self, value: str) -> str:
        if value:
            value = value.strip().lower()
            qs = Product.objects.filter(slug=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(f"A product with slug '{value}' already exists.")
        return value

    def validate_attributes(self, value) -> dict:
        """
        Validates that product attributes are a JSON object (dictionary)
        with valid non-empty string keys.
        """
        if value is None:
            return {}

        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Product attributes must be a JSON object (dictionary)."
            )

        for k in value.keys():
            if not isinstance(k, str) or not k.strip():
                raise serializers.ValidationError("Attribute keys must be non-empty strings.")

        return value

    def validate_category(self, value: Category) -> Category:
        """Ensures that the assigned category is active."""
        if not value.is_active:
            raise serializers.ValidationError(
                f"Cannot assign inactive category '{value.name}' to a product."
            )
        return value

    def validate_brand(self, value: Brand | None) -> Brand | None:
        """Ensures that the assigned brand (if provided) is active."""
        if value and not value.is_active:
            raise serializers.ValidationError(
                f"Cannot assign inactive brand '{value.name}' to a product."
            )
        return value

    # Input Validation
    def validate(self, data: dict) -> dict:
        """
        Cross-field dynamic attribute validation:
        If category has configured CategoryAttributes, validates incoming attributes
        against attribute definitions, data types, active options, and PATCH semantics.
        """
        category = data.get("category") or (self.instance.category if self.instance else None)
        if category:
            has_configured_attrs = CategoryAttribute.objects.filter(
                category=category,
                attribute__is_active=True,
            ).exists()
            if has_configured_attrs:
                incoming_attrs = data.get("attributes")
                existing_attrs = self.instance.attributes if self.instance else {}
                is_patch = self.partial if hasattr(self, "partial") else False

                # If creating or if attributes is explicitly passed on update
                if incoming_attrs is not None or not self.instance:
                    try:
                        validated_attrs = DynamicAttributeValidationService.validate_product_attributes(
                            category=category,
                            incoming_attributes=incoming_attrs or {},
                            existing_attributes=existing_attrs,
                            is_patch=is_patch,
                        )
                        data["attributes"] = validated_attrs
                    except DjangoValidationError as exc:
                        raise serializers.ValidationError(
                            {"attributes": exc.message_dict if hasattr(exc, "message_dict") else exc.messages}
                        )
        return data
