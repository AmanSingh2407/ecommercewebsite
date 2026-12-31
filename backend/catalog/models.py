import uuid
from decimal import Decimal
from django.conf import settings
from django.contrib.postgres.indexes import GinIndex, OpClass
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models import F, Q, Value
from django.db.models.functions import Lower, Replace, Trim, Upper
from django.utils.text import slugify

from core.models import BaseModel


# Currencies whose official ISO 4217 minor unit is NOT 2 decimal places (0-decimal or 3-decimal).
# Rejected explicitly because ProductPrice stores amounts with decimal_places=2.
NON_TWO_DECIMAL_ISO_CURRENCIES = frozenset({
    "BHD", "BIF", "CLP", "DJF", "GNF", "IQD", "ISK", "JOD", "JPY", "KMF",
    "KRW", "KWD", "LYD", "OMR", "PYG", "RWF", "TND", "UGX", "VND", "VUV",
    "XAF", "XOF", "XPF",
})

SUPPORTED_ISO_4217_CURRENCIES = frozenset({
    "AED", "AFN", "ALL", "AMD", "ANG", "AOA", "ARS", "AUD", "AWG", "AZN",
    "BAM", "BBD", "BDT", "BGN", "BMD", "BND", "BOB", "BRL", "BSD", "BTN",
    "BWP", "BYN", "BZD", "CAD", "CDF", "CHF", "CNY", "COP", "CRC", "CUP",
    "CVE", "CZK", "DKK", "DOP", "DZD", "EGP", "ERN", "ETB", "EUR", "FJD",
    "FKP", "GBP", "GEL", "GHS", "GIP", "GMD", "GTQ", "GYD", "HKD", "HNL",
    "HRK", "HTG", "HUF", "IDR", "ILS", "INR", "IRR", "JMD", "KES", "KGS",
    "KHR", "KPW", "KYD", "KZT", "LAK", "LBP", "LKR", "LRD", "LSL", "MAD",
    "MDL", "MGA", "MKD", "MMK", "MNT", "MOP", "MRU", "MUR", "MVR", "MWK",
    "MXN", "MYR", "MZN", "NAD", "NGN", "NIO", "NOK", "NPR", "NZD", "PAB",
    "PEN", "PGK", "PHP", "PKR", "PLN", "QAR", "RON", "RSD", "RUB", "SAR",
    "SBD", "SCR", "SDG", "SEK", "SGD", "SHP", "SLE", "SOS", "SRD", "SSP",
    "STN", "SYP", "SZL", "THB", "TJS", "TMT", "TOP", "TRY", "TTD", "TWD",
    "TZS", "UAH", "USD", "UYU", "UZS", "VES", "WST", "XCD", "YER", "ZAR",
    "ZMW", "ZWL",
})


# Validate Iso 4217 Currency
def validate_iso_4217_currency(value: str) -> str:
    """Validates a 3-letter ISO 4217 currency code supported at 2-decimal precision."""
    if not isinstance(value, str):
        raise ValidationError("Currency must be a 3-letter ISO 4217 string (e.g., 'INR', 'USD').")
    normalized = value.strip().upper()
    if len(normalized) != 3 or not normalized.isalpha():
        raise ValidationError(f"'{value}' is not a valid 3-letter ISO 4217 currency code.")
    if normalized in NON_TWO_DECIMAL_ISO_CURRENCIES:
        raise ValidationError(
            f"Currency '{normalized}' does not use 2 decimal places and is unsupported by the current 2-decimal monetary schema."
        )
    if normalized not in SUPPORTED_ISO_4217_CURRENCIES:
        raise ValidationError(
            f"'{value}' is not a supported ISO 4217 currency code (e.g., INR, USD, EUR, GBP, AED)."
        )
    return normalized


# Validate Finite Decimal
def _validate_finite_decimal(value, field_name: str) -> None:
    """Rejects non-Decimal, NaN, Infinity, or negative decimal values."""
    if value is None:
        return
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValidationError({field_name: f"'{field_name}' must be a finite decimal number."})
    if value < Decimal("0.00"):
        raise ValidationError({field_name: f"'{field_name}' cannot be negative."})


# Generate Unique Slug
def generate_unique_slug(instance, source_text: str, slug_field_name: str = "slug") -> str:
    """
    Generates a URL-safe, unique slug from source_text.
    Appends an incremental numeric counter suffix if collisions exist in the database.

    Concurrency & Data Integrity Note:
    This check resolves collisions against committed records in application logic.
    Under high-concurrency insertions of identical names, the database-level unique
    constraint ('unique=True') is the final authoritative guard ensuring zero duplicate slugs.
    """
    base_slug = slugify(source_text).strip()
    if not base_slug:
        # Fallback for empty strings or non-Latin inputs without transliteration
        base_slug = f"item-{uuid.uuid4().hex[:8]}"

    slug = base_slug
    model_class = instance.__class__
    counter = 1

    # Check for existing records with the same slug (excluding self during updates)
    while model_class.objects.filter(**{slug_field_name: slug}).exclude(pk=instance.pk).exists():
        slug = f"{base_slug}-{counter}"
        counter += 1

    return slug


# CATEGORY MODEL

# Product Category Taxonomy
class Category(BaseModel):
    """
    Universal Category model supporting unlimited nested subcategory hierarchies.
    Follows MindManthan Dedicated Installation Architecture (zero tenant coupling).
    """

    name = models.CharField(
        max_length=255,
        db_index=True,
        help_text="Human-readable category name (e.g. 'Men's Clothing', 'Fresh Fruits').",
    )
    # unique=True already provisions a unique b-tree index at the database level.
    slug = models.SlugField(
        max_length=255,
        unique=True,
        help_text="Unique URL-friendly slug. Auto-generated from name if not provided.",
    )
    description = models.TextField(
        blank=True,
        default="",
        help_text="Detailed category description for storefront.",
    )
    image = models.ImageField(
        upload_to="categories/",
        max_length=500,
        blank=True,
        null=True,
        help_text="Category banner or representative thumbnail image.",
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.RESTRICT,
        related_name="children",
        db_index=False,
        null=True,
        blank=True,
        help_text="Parent category for nested subcategory relationships.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Toggles storefront visibility of this category and its products.",
    )
    display_order = models.PositiveIntegerField(
        default=0,
        help_text="Sort order for catalog navigation menus (lower numbers display first).",
    )

    class Meta:
        verbose_name = "Category"
        verbose_name_plural = "Categories"
        ordering = ["display_order", "name"]
        constraints = [
            # Prevents direct self-parenting; indirect multi-hop cycles remain enforced in Category.clean().
            models.CheckConstraint(
                condition=Q(parent__isnull=True) | ~Q(parent=F("id")),
                name="cat_no_self_parent",
            ),
            models.CheckConstraint(
                condition=Q(slug=Lower(Trim("slug"))) & ~Q(slug=""),
                name="cat_slug_lower_nonempty",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active", "display_order"], name="cat_active_order_idx"),
            models.Index(fields=["parent", "is_active"], name="cat_parent_active_idx"),
            GinIndex(OpClass(Upper("name"), name="gin_trgm_ops"), name="cat_name_upper_trgm_idx"),
        ]

    # Model Validation
    def clean(self):
        """
        Validates normalized slug and nested hierarchy rules:
        1. Normalize slug to trimmed lowercase.
        2. Prevent self-parenting (also backed by DB constraint cat_no_self_parent).
        3. Prevent assigning a descendant as parent (circular hierarchy loop prevention;
           multi-hop cycles cannot be enforced by a simple row-level CHECK constraint).
        """
        super().clean()
        if self.slug:
            self.slug = self.slug.strip().lower()
        if self.parent_id:
            # Prevent self-parenting
            if self.pk and self.parent_id == self.pk:
                raise ValidationError({"parent": "A category cannot be its own parent."})

            # Prevent circular reference: ensure proposed parent is not a descendant of self
            if self.pk:
                current_ancestor = self.parent
                visited = set()
                while current_ancestor is not None:
                    if current_ancestor.pk == self.pk:
                        raise ValidationError(
                            {"parent": f"Circular hierarchy detected: Cannot set '{self.parent.name}' as parent because it is already a descendant of '{self.name}'."}
                        )
                    if current_ancestor.pk in visited:
                        # Existing loop detected in upstream tree, break to prevent infinite cycle
                        break
                    visited.add(current_ancestor.pk)
                    current_ancestor = current_ancestor.parent

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, self.name)
        else:
            self.slug = self.slug.strip().lower()
        self.clean()
        super().save(*args, **kwargs)

    def get_ancestors(self):
        """Returns list of ancestor Category instances from root down to immediate parent."""
        ancestors = []
        curr = self.parent
        visited = set()
        while curr and curr.pk not in visited:
            visited.add(curr.pk)
            ancestors.append(curr)
            curr = curr.parent
        return list(reversed(ancestors))

    def __str__(self):
        ancestor_names = [a.name for a in self.get_ancestors()]
        if ancestor_names:
            return f"{' > '.join(ancestor_names)} > {self.name}"
        return self.name


# BRAND MODEL

# Product Brand Catalog
class Brand(BaseModel):
    """
    Universal Brand / Manufacturer model.
    Follows MindManthan Dedicated Installation Architecture (zero tenant coupling).
    """

    name = models.CharField(
        max_length=255,
        db_index=True,
        help_text="Brand or manufacturer name (e.g. 'Apple', 'Nike', 'Organic Harvest').",
    )
    # unique=True already provisions a unique b-tree index at database level.
    slug = models.SlugField(
        max_length=255,
        unique=True,
        help_text="Unique URL-friendly slug. Auto-generated from name if not provided.",
    )
    description = models.TextField(
        blank=True,
        default="",
        help_text="Detailed brand background or manufacturer overview.",
    )
    logo = models.ImageField(
        upload_to="brands/",
        max_length=500,
        blank=True,
        null=True,
        help_text="Brand logo image.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Toggles visibility of this brand across catalog filters.",
    )

    class Meta:
        verbose_name = "Brand"
        verbose_name_plural = "Brands"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(slug=Lower(Trim("slug"))) & ~Q(slug=""),
                name="brand_slug_lower_nonempty",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active", "name"], name="brand_active_name_idx"),
            GinIndex(OpClass(Upper("name"), name="gin_trgm_ops"), name="brand_name_upper_trgm_idx"),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        if self.slug:
            self.slug = self.slug.strip().lower()

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, self.name)
        else:
            self.slug = self.slug.strip().lower()
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


# ATTRIBUTE DEFINITION MODEL (MASTER ATTRIBUTE REGISTRY)

# Attribute Definition
class AttributeDefinition(BaseModel):
    """
    Master registry of all dynamic specifications and attributes across all verticals.
    (e.g., Color, Size, RAM, Storage, Processor, Material, Weight, Pack Size, Screen Size).
    """

    class DataType(models.TextChoices):
        TEXT = "text", "Text"
        INTEGER = "integer", "Integer"
        DECIMAL = "decimal", "Decimal"
        BOOLEAN = "boolean", "Boolean"
        SELECT = "select", "Select (Single)"
        MULTISELECT = "multiselect", "Multi-Select"
        DATE = "date", "Date"

    name = models.CharField(
        max_length=255,
        db_index=True,
        help_text="Human-readable attribute name (e.g. 'RAM', 'Screen Size', 'Shoe Size').",
    )
    code = models.SlugField(
        max_length=100,
        unique=True,
        help_text="Unique, stable identifier used in dynamic JSON attribute maps (e.g. 'ram', 'screen_size').",
    )
    data_type = models.CharField(
        max_length=20,
        choices=DataType.choices,
        default=DataType.TEXT,
        db_index=True,
        help_text="Data type for validating stored attribute values.",
    )
    description = models.TextField(
        blank=True,
        default="",
        help_text="Detailed description of what this specification measures or represents.",
    )
    unit = models.CharField(
        max_length=50,
        blank=True,
        default="",
        help_text="Unit of measurement if applicable (e.g. 'GB', 'kg', 'cm', 'mAh', 'W').",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Whether this attribute is active and available for product assignment.",
    )

    class Meta:
        verbose_name = "Attribute Definition"
        verbose_name_plural = "Attribute Definitions"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(data_type__in=["text", "integer", "decimal", "boolean", "select", "multiselect", "date"]),
                name="attr_def_valid_data_type",
            ),
            models.CheckConstraint(
                condition=Q(code=Lower(Trim(Replace("code", Value("-"), Value("_"))))) & ~Q(code=""),
                name="attr_def_code_norm_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active", "data_type"], name="attr_active_type_idx"),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        if self.code:
            self.code = self.code.strip().lower().replace("-", "_")
        if self.data_type not in self.DataType.values:
            raise ValidationError(
                {"data_type": f"Unsupported attribute data_type '{self.data_type}'."}
            )

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self.code and self.name:
            self.code = slugify(self.name).replace("-", "_")
        if self.code:
            self.code = self.code.strip().lower().replace("-", "_")
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        unit_str = f" ({self.unit})" if self.unit else ""
        return f"{self.name}{unit_str} [{self.code}]"


# ATTRIBUTE OPTION MODEL

# Attribute Option
class AttributeOption(BaseModel):
    """
    Standard predefined choices for Select and MultiSelect attributes
    (e.g., RAM: ['4GB', '8GB', '16GB'], Color: ['Black', 'White', 'Blue'], Size: ['S', 'M', 'L', 'XL']).
    """

    attribute = models.ForeignKey(
        AttributeDefinition,
        on_delete=models.CASCADE,
        db_index=False,
        related_name="options",
        help_text="Parent attribute definition to which this option belongs.",
    )
    label = models.CharField(
        max_length=255,
        help_text="Customer-facing display label (e.g. '8 GB DDR5', 'Midnight Black').",
    )
    value = models.CharField(
        max_length=255,
        help_text="Stable canonical value stored in product JSON attributes (e.g. '8gb', 'midnight_black').",
    )
    display_order = models.PositiveIntegerField(
        default=0,
        help_text="Sorting order in dropdowns/selectors (lower values appear first).",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Toggles option availability for new products and variants without affecting historical data.",
    )

    class Meta:
        verbose_name = "Attribute Option"
        verbose_name_plural = "Attribute Options"
        ordering = ["display_order", "label"]
        constraints = [
            models.UniqueConstraint(
                fields=["attribute", "value"],
                name="unique_option_per_attribute",
            ),
            models.CheckConstraint(
                condition=Q(value=Lower(Trim(Replace("value", Value("-"), Value("_"))))) & ~Q(value=""),
                name="attr_opt_val_norm_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["attribute", "is_active", "display_order"], name="opt_attr_act_order_idx"),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        if self.value:
            self.value = self.value.strip().lower().replace("-", "_")

    # Save Enforcement
    def save(self, *args, **kwargs):
        if self.value:
            self.value = self.value.strip().lower().replace("-", "_")
        elif self.label:
            self.value = slugify(self.label).replace("-", "_")
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.attribute.name}: {self.label} ({self.value})"


# CATEGORY ATTRIBUTE MODEL (CATEGORY-ATTRIBUTE MAPPING)

# Category Attribute
class CategoryAttribute(BaseModel):
    """
    Maps dynamic attributes to specific categories with configuration flags.
    Determines whether an attribute is required, filterable, searchable,
    or forms purchasable variants for products in this category.
    """

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        db_index=False,
        related_name="category_attributes",
        help_text="Category configured to use this attribute.",
    )
    attribute = models.ForeignKey(
        AttributeDefinition,
        on_delete=models.CASCADE,
        related_name="category_attributes",
        help_text="Attribute definition assigned to this category.",
    )
    is_required = models.BooleanField(
        default=False,
        help_text="If True, products in this category must provide a value for this attribute.",
    )
    is_filterable = models.BooleanField(
        default=False,
        help_text="If True, this attribute is exposed as a faceted filter in storefront product listings.",
    )
    is_searchable = models.BooleanField(
        default=False,
        help_text="If True, values of this attribute are indexed for free-text search queries.",
    )
    is_variant_attribute = models.BooleanField(
        default=False,
        help_text="If True, this attribute defines purchasable product variants (e.g. Size, Color, Storage).",
    )
    display_order = models.PositiveIntegerField(
        default=0,
        help_text="Display order in category specification forms and product detail pages.",
    )
    validation_config = models.JSONField(
        default=dict,
        blank=True,
        help_text="Optional custom validation constraints (e.g. {'min': 0, 'max': 1000, 'regex': '...'}).",
    )

    class Meta:
        verbose_name = "Category Attribute"
        verbose_name_plural = "Category Attributes"
        ordering = ["display_order", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["category", "attribute"],
                name="unique_category_attribute_mapping",
            )
        ]
        indexes = [
            models.Index(fields=["category", "is_filterable"], name="cat_attr_filter_idx"),
            models.Index(fields=["category", "is_variant_attribute"], name="cat_attr_variant_idx"),
        ]

    def __str__(self):
        flags = []
        if self.is_required:
            flags.append("Required")
        if self.is_variant_attribute:
            flags.append("Variant")
        if self.is_filterable:
            flags.append("Filterable")
        tag = f" [{', '.join(flags)}]" if flags else ""
        return f"{self.category.name} -> {self.attribute.name}{tag}"


# PRODUCT MODEL

# Shared Master Product Entity
class Product(BaseModel):
    """
    Universal Product entity designed for any retail vertical (Fashion, Grocery,
    Electronics, Furniture, Beauty, etc.) without vertical-specific schema coupling.

    Pricing and Stock are decoupled and managed by their respective 'pricing'
    and 'inventory' modules.
    """

    name = models.CharField(
        max_length=255,
        db_index=True,
        help_text="Full product title displayed to customers.",
    )
    # unique=True already provisions a unique b-tree index at database level.
    slug = models.SlugField(
        max_length=255,
        unique=True,
        help_text="Unique URL slug. Auto-generated from name if not provided.",
    )
    # unique=True already provisions a unique b-tree index at database level.
    sku = models.CharField(
        max_length=100,
        unique=True,
        help_text="Stock Keeping Unit: Unique primary business identifier.",
    )
    short_description = models.TextField(
        blank=True,
        default="",
        help_text="Brief product summary displayed on cards and search results.",
    )
    description = models.TextField(
        blank=True,
        default="",
        help_text="Full detailed product specifications, features, and rich description.",
    )

    # Classification & Brand (ForeignKeys automatically indexed by Django)
    category = models.ForeignKey(
        Category,
        on_delete=models.RESTRICT,
        db_index=False,
        related_name="products",
        help_text="Primary category assignment. Protected against accidental category deletion.",
    )
    brand = models.ForeignKey(
        Brand,
        on_delete=models.RESTRICT,
        db_index=False,
        related_name="products",
        null=True,
        blank=True,
        help_text="Optional manufacturer or brand assignment.",
    )

    # Extensible Specifications (JSONB in PostgreSQL)
    attributes = models.JSONField(
        default=dict,
        blank=True,
        help_text=(
            "Extensible key-value product specifications. Supports any retail type "
            "(e.g. Fashion: {'size': 'XL', 'color': 'Blue'}, "
            "Grocery: {'unit': '1kg', 'is_organic': true}, "
            "Electronics: {'warranty': '2yr', 'storage': '256GB'})."
        ),
    )

    # Visibility & Flags
    is_active = models.BooleanField(
        default=True,
        help_text="Toggles whether this product is visible and purchasable in the storefront.",
    )
    is_featured = models.BooleanField(
        default=False,
        help_text="Highlights this product on storefront homepages and banner sections.",
    )

    class Meta:
        verbose_name = "Product"
        verbose_name_plural = "Products"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(slug=Lower(Trim("slug"))) & ~Q(slug=""),
                name="prod_slug_lower_nonempty",
            ),
            models.CheckConstraint(
                condition=Q(sku=Upper(Trim("sku"))) & ~Q(sku=""),
                name="prod_sku_upper_nonempty",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active", "is_featured", "-created_at"], name="prod_active_feat_idx"),
            models.Index(fields=["category", "is_active"], name="prod_cat_active_idx"),
            models.Index(fields=["brand", "is_active"], name="prod_brand_active_idx"),
            # jsonb_path_ops is optimized for @> containment queries generated by attributes__contains
            GinIndex(fields=["attributes"], opclasses=["jsonb_path_ops"], name="prod_attrs_gin_idx"),
            # pg_trgm expression indexes matching DRF SearchFilter UPPER(col) LIKE UPPER(...)
            GinIndex(OpClass(Upper("name"), name="gin_trgm_ops"), name="prod_name_upper_trgm_idx"),
            GinIndex(OpClass(Upper("sku"), name="gin_trgm_ops"), name="prod_sku_upper_trgm_idx"),
            GinIndex(OpClass(Upper("slug"), name="gin_trgm_ops"), name="prod_slug_upper_trgm_idx"),
            GinIndex(OpClass(Upper("description"), name="gin_trgm_ops"), name="prod_desc_upper_trgm_idx"),
            GinIndex(OpClass(Upper("short_description"), name="gin_trgm_ops"), name="prod_sdesc_upper_trgm_idx"),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        if self.slug:
            self.slug = self.slug.strip().lower()
        if self.sku:
            self.sku = self.sku.strip().upper()
        if self.attributes is not None and not isinstance(self.attributes, dict):
            raise ValidationError({"attributes": "Product attributes must be a valid JSON object (dictionary)."})

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, self.name)
        else:
            self.slug = self.slug.strip().lower()
        if self.sku:
            self.sku = self.sku.strip().upper()
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.sku})"


# PRODUCT VARIANT MODEL
def compute_canonical_combination_key(attributes: dict) -> str:
    """
    Computes a deterministic canonical key from an attributes dict.
    Sorts keys and normalizes values to lower-case string representations.
    Example: {'color': 'Black', 'storage': '256GB'} -> 'color:black|storage:256gb'
    """
    if not attributes or not isinstance(attributes, dict):
        return ""
    sorted_pairs = []
    for k in sorted(attributes.keys()):
        val = attributes[k]
        if isinstance(val, list):
            val_str = ",".join(sorted(str(v).strip().lower() for v in val))
        else:
            val_str = str(val).strip().lower()
        sorted_pairs.append(f"{str(k).strip().lower()}:{val_str}")
    return "|".join(sorted_pairs)


# Master Product Variant Entity
class ProductVariant(BaseModel):
    """
    Purchasable product combination (e.g., T-Shirt Black + M, Smartphone 8GB + 256GB Black).
    Combines with 'pricing' and 'inventory' modules for variant-level price & stock management.
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        db_index=False,
        related_name="variants",
        help_text="Parent product to which this variant belongs.",
    )
    sku = models.CharField(
        max_length=100,
        unique=True,
        help_text="Unique Stock Keeping Unit for this specific variant combination.",
    )
    attributes = models.JSONField(
        default=dict,
        blank=True,
        help_text="Key-value mapping of variant-specific attributes (e.g. {'color': 'black', 'storage': '256gb'}).",
    )
    combination_key = models.CharField(
        max_length=500,
        blank=True,
        default="",
        db_index=True,
        help_text="Deterministic canonical representation of variant attributes to enforce combination uniqueness.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Toggles visibility and purchasability of this specific variant.",
    )
    display_order = models.PositiveIntegerField(
        default=0,
        help_text="Sort order for listing variants on product detail pages.",
    )

    class Meta:
        verbose_name = "Product Variant"
        verbose_name_plural = "Product Variants"
        ordering = ["display_order", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "combination_key"],
                name="unique_product_variant_combination",
            ),
            models.UniqueConstraint(
                fields=["product", "id"],
                name="cat_var_uniq_prod_id",
            ),
            models.CheckConstraint(
                condition=Q(sku=Upper(Trim("sku"))) & ~Q(sku=""),
                name="prod_var_sku_upper_nonempty",
            ),
        ]
        indexes = [
            models.Index(fields=["product", "is_active", "display_order"], name="prod_var_act_order_idx"),
            GinIndex(fields=["attributes"], opclasses=["jsonb_path_ops"], name="prod_var_attrs_gin_idx"),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        if self.sku:
            self.sku = self.sku.strip().upper()
        if self.attributes is not None and not isinstance(self.attributes, dict):
            raise ValidationError({"attributes": "Variant attributes must be a valid JSON dictionary."})
        self.combination_key = compute_canonical_combination_key(self.attributes or {})

    # Save Enforcement
    def save(self, *args, **kwargs):
        if self.sku:
            self.sku = self.sku.strip().upper()
        self.combination_key = compute_canonical_combination_key(self.attributes or {})
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.name} - {self.sku} ({self.combination_key or 'default'})"


# PRODUCT IMAGE MODEL

# Product Image
class ProductImage(BaseModel):
    """
    Product and variant gallery image supporting at most one product-level
    primary image and one independent primary image per variant.
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        db_index=False,
        related_name="images",
        help_text="Product to which this image belongs.",
    )
    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.CASCADE,
        related_name="images",
        null=True,
        blank=True,
        help_text="Optional variant assignment; deleting a variant removes its variant-specific images.",
    )
    image = models.ImageField(
        upload_to="products/images/",
        max_length=500,
        help_text="Product image file.",
    )
    alt_text = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Accessible image description for screen readers.",
    )
    is_primary = models.BooleanField(
        default=False,
        help_text="Designates this image as the main thumbnail for its product or variant scope.",
    )
    display_order = models.PositiveIntegerField(
        default=0,
        help_text="Order in which images appear in the gallery viewer (0 first).",
    )

    class Meta:
        verbose_name = "Product Image"
        verbose_name_plural = "Product Images"
        ordering = ["display_order", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["product"],
                condition=models.Q(is_primary=True, variant__isnull=True),
                name="unique_primary_image_per_product_level",
            ),
            models.UniqueConstraint(
                fields=["variant"],
                condition=models.Q(is_primary=True, variant__isnull=False),
                name="unique_primary_image_per_variant",
            ),
        ]
        indexes = [
            models.Index(fields=["product", "display_order"], name="prod_img_order_idx"),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        if self.product_id and self.variant_id:
            if ProductImage.variant.is_cached(self):
                variant_product_id = self.variant.product_id
                variant_sku = self.variant.sku
            else:
                row = ProductVariant.objects.filter(pk=self.variant_id).values_list("product_id", "sku").first()
                if row is not None:
                    variant_product_id, variant_sku = row
                else:
                    variant_product_id, variant_sku = None, str(self.variant_id)
            if variant_product_id is not None and variant_product_id != self.product_id:
                raise ValidationError(
                    {"variant": f"Variant '{variant_sku}' does not belong to product '{self.product_id}'."}
                )

    # Save Enforcement
    def save(self, *args, **kwargs):
        """
        Atomically saves a ProductImage with parent row locking along the canonical
        hierarchy (Product -> ProductVariant -> ProductImage) so concurrent
        primary image promotions never violate scope-level uniqueness.
        """
        update_fields = kwargs.get("update_fields")
        normalized_fields = None
        if update_fields is not None:
            normalized_fields = list(dict.fromkeys(update_fields))
            if "updated_at" not in normalized_fields:
                normalized_fields.append("updated_at")
            kwargs["update_fields"] = normalized_fields

        with transaction.atomic():
            # Resolve existing DB scope when modifying an existing row with partial fields
            existing = None
            if not self._state.adding and self.pk:
                existing = (
                    ProductImage.objects.filter(pk=self.pk)
                    .values("product_id", "variant_id", "is_primary")
                    .first()
                )

            eff_product_id = self.product_id or (existing["product_id"] if existing else None)
            if normalized_fields is not None and "variant" not in normalized_fields and "variant_id" not in normalized_fields and existing:
                eff_variant_id = existing["variant_id"]
            else:
                eff_variant_id = self.variant_id

            if normalized_fields is not None and "is_primary" not in normalized_fields and existing:
                eff_is_primary = existing["is_primary"]
            else:
                eff_is_primary = self.is_primary

            # Acquire parent locks in canonical order: Product(s) -> ProductVariant(s)
            lock_product_ids = sorted(
                {pid for pid in (eff_product_id, existing["product_id"] if existing else None) if pid is not None}
            )
            if lock_product_ids:
                list(Product.objects.select_for_update().filter(pk__in=lock_product_ids).order_by("pk"))

            lock_variant_ids = sorted(
                {vid for vid in (eff_variant_id, existing["variant_id"] if existing else None) if vid is not None}
            )
            if lock_variant_ids:
                list(ProductVariant.objects.select_for_update().filter(pk__in=lock_variant_ids).order_by("pk"))

            self.clean()

            if eff_is_primary and eff_product_id:
                if eff_variant_id is None:
                    ProductImage.objects.filter(
                        product_id=eff_product_id,
                        variant__isnull=True,
                        is_primary=True,
                    ).exclude(pk=self.pk).update(is_primary=False)
                else:
                    ProductImage.objects.filter(
                        variant_id=eff_variant_id,
                        is_primary=True,
                    ).exclude(pk=self.pk).update(is_primary=False)

            super().save(*args, **kwargs)

    def __str__(self):
        role = "Primary" if self.is_primary else f"Order {self.display_order}"
        return f"Image for {self.product.name} ({role})"


# ============================================================================
# 9. TAX RATE MODEL
# ============================================================================


# GST / Tax Rate Reference Table
class TaxRate(BaseModel):
    """
    Reusable tax rate configuration inside Catalog (e.g. Zero Rated, GST 5%, GST 18%).
    Supports dynamic staff configuration without hardcoded tax slabs.
    """

    name = models.CharField(
        max_length=120,
        db_index=True,
        help_text="Human-readable tax name (e.g. 'GST 18%', 'Zero Rated').",
    )
    code = models.SlugField(
        max_length=60,
        unique=True,
        help_text="Unique tax identifier (normalized lowercase with underscores, e.g. 'gst_18').",
    )
    rate_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("100.00")),
        ],
        help_text="Tax percentage between 0.00 and 100.00.",
    )
    hsn_sac_code = models.CharField(
        max_length=20,
        blank=True,
        default="",
        db_index=True,
        help_text="Optional HSN/SAC tax classification code.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Whether this tax rate is active for new product price assignments.",
    )

    class Meta:
        verbose_name = "Tax Rate"
        verbose_name_plural = "Tax Rates"
        ordering = ["rate_percentage", "name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(rate_percentage__gte=Decimal("0.00"))
                & Q(rate_percentage__lte=Decimal("100.00")),
                name="cat_tax_rate_pct_0_100",
            ),
            models.CheckConstraint(
                condition=Q(code=Lower(Trim(Replace("code", Value("-"), Value("_"))))) & ~Q(code=""),
                name="cat_tax_code_norm_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active", "rate_percentage"], name="cat_tax_active_rate_idx"),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        if self.name is not None:
            self.name = self.name.strip()
        if not self.name:
            raise ValidationError({"name": "Tax rate name cannot be blank."})

        if self.code:
            self.code = self.code.strip().lower().replace("-", "_")
        elif self.name:
            self.code = slugify(self.name).replace("-", "_")
        if not self.code:
            raise ValidationError({"code": "Tax rate code cannot be blank."})

        if self.hsn_sac_code:
            self.hsn_sac_code = self.hsn_sac_code.strip().upper()

        _validate_finite_decimal(self.rate_percentage, "rate_percentage")
        if self.rate_percentage is not None and self.rate_percentage > Decimal("100.00"):
            raise ValidationError(
                {"rate_percentage": "Tax percentage must be between 0.00 and 100.00."}
            )

        if (
            not self._state.adding
            and self.pk
            and self.rate_percentage is not None
            and self.rate_percentage.is_finite()
        ):
            from catalog.pricing import validate_active_prices_for_tax_or_store_change

            validate_active_prices_for_tax_or_store_change(tax_rate=self, lock=False)

    # Save Enforcement
    def save(self, *args, **kwargs):
        with transaction.atomic():
            from catalog.pricing import (
                acquire_store_config_lock,
                acquire_tax_rate_lock,
            )
            from store.models import StoreConfig

            acquire_store_config_lock(exclusive=False)
            StoreConfig.objects.select_for_update().order_by("id").first()
            if not self._state.adding and self.pk:
                acquire_tax_rate_lock(self.pk, exclusive=True)
                TaxRate.objects.select_for_update().filter(pk=self.pk).first()
                list(
                    ProductPrice.objects.select_for_update(of=("self",))
                    .filter(tax_rate_id=self.pk, is_active=True)
                    .order_by("pk")
                    .values_list("pk", flat=True)
                )
                list(
                    VendorOfferPrice.objects.select_for_update(of=("self",))
                    .filter(tax_rate_id=self.pk, is_active=True)
                    .order_by("pk")
                    .values_list("pk", flat=True)
                )
                list(
                    VendorOfferBulkPriceTier.objects.select_for_update(of=("self",))
                    .filter(offer_price__tax_rate_id=self.pk, offer_price__is_active=True, is_active=True)
                    .order_by("pk")
                    .values_list("pk", flat=True)
                )
            self.full_clean()
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.rate_percentage}%)"


# ============================================================================
# 10. PRODUCT PRICE MODEL
# ============================================================================


# Currency-Scoped Product Pricing
class ProductPrice(BaseModel):
    """
    Simplified product-level (variant=NULL) and variant-level pricing stored in Catalog.
    Enforces one pricing record per product or variant per ISO 4217 currency.
    Uses 2-decimal precision (decimal_places=2).
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.RESTRICT,
        related_name="catalog_prices",
        db_index=False,
        help_text="Parent Product. Restricted from deletion while pricing records exist.",
    )
    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.RESTRICT,
        related_name="catalog_prices",
        null=True,
        blank=True,
        help_text="Optional ProductVariant. NULL indicates product-level pricing.",
    )
    currency = models.CharField(
        max_length=3,
        default="INR",
        help_text="ISO 4217 three-letter currency code (e.g. 'INR', 'USD', 'EUR').",
    )
    mrp = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Maximum Retail Price (tax-inclusive ceiling, >= 0.00).",
    )
    selling_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Selling price before tax calculation or tax-inclusive depending on is_tax_inclusive.",
    )
    tax_rate = models.ForeignKey(
        TaxRate,
        on_delete=models.PROTECT,
        related_name="product_prices",
        null=True,
        blank=True,
        help_text="Optional TaxRate assignment. Protected from accidental deletion while referenced.",
    )
    is_tax_inclusive = models.BooleanField(
        null=True,
        blank=True,
        default=None,
        help_text="Optional override for tax inclusivity; NULL inherits StoreConfig setting.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Whether this pricing record is active and eligible for purchase.",
    )

    class Meta:
        verbose_name = "Product Price"
        verbose_name_plural = "Product Prices"
        ordering = ["currency", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(mrp__gte=Decimal("0.00")),
                name="cat_price_mrp_non_neg",
            ),
            models.CheckConstraint(
                condition=Q(selling_price__gte=Decimal("0.00")),
                name="cat_price_selling_non_neg",
            ),
            models.CheckConstraint(
                condition=Q(selling_price__lte=F("mrp")),
                name="cat_price_selling_lte_mrp",
            ),
            models.CheckConstraint(
                condition=Q(currency__regex=r"^[A-Z]{3}$"),
                name="cat_price_currency_iso3_upper",
            ),
            models.UniqueConstraint(
                fields=["product", "currency"],
                condition=Q(variant__isnull=True),
                name="cat_price_uniq_prod_curr",
            ),
            models.UniqueConstraint(
                fields=["variant", "currency"],
                condition=Q(variant__isnull=False),
                name="cat_price_uniq_var_curr",
            ),
        ]
        indexes = [
            models.Index(
                fields=["product", "variant", "currency", "is_active"],
                name="cat_price_pvc_act_idx",
            ),
            models.Index(
                fields=["currency", "is_active"],
                name="cat_price_curr_act_idx",
            ),
        ]

    # Model Validation
    def clean(self):
        super().clean()

        from catalog.pricing import (
            get_store_pricing_settings,
            validate_currency_for_store,
            validate_price_within_mrp,
        )

        store_settings = get_store_pricing_settings()
        try:
            self.currency = validate_currency_for_store(
                self.currency, store_settings=store_settings
            )
        except ValidationError as exc:
            raise ValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else {"currency": exc.messages}
            )

        _validate_finite_decimal(self.mrp, "mrp")
        _validate_finite_decimal(self.selling_price, "selling_price")

        if (
            self.mrp is not None
            and self.selling_price is not None
            and self.mrp.is_finite()
            and self.selling_price.is_finite()
            and self.selling_price > self.mrp
        ):
            raise ValidationError({"selling_price": "Selling price cannot exceed MRP."})

        if self.variant_id and self.product_id:
            var_product_id = (
                self.variant.product_id
                if ProductPrice.variant.is_cached(self)
                else ProductVariant.objects.filter(pk=self.variant_id)
                .values_list("product_id", flat=True)
                .first()
            )
            if var_product_id is not None and var_product_id != self.product_id:
                raise ValidationError(
                    {"variant": "Selected variant does not belong to the specified product."}
                )

        # Disallow assigning an inactive TaxRate on new records or when switching tax_rate_id
        if self.tax_rate_id:
            tax_active = (
                self.tax_rate.is_active
                if ProductPrice.tax_rate.is_cached(self)
                else TaxRate.objects.filter(pk=self.tax_rate_id)
                .values_list("is_active", flat=True)
                .first()
            )
            if tax_active is False:
                is_new_assignment = self._state.adding
                if not is_new_assignment and self.pk:
                    prev_tax_id = (
                        ProductPrice.objects.filter(pk=self.pk)
                        .values_list("tax_rate_id", flat=True)
                        .first()
                    )
                    is_new_assignment = prev_tax_id != self.tax_rate_id
                if is_new_assignment:
                    raise ValidationError(
                        {"tax_rate": "Inactive tax rates cannot be used for new price assignments."}
                    )

        # Enforce final tax-inclusive price <= MRP when tax is applied exclusively
        if (
            self.mrp is not None
            and self.selling_price is not None
            and self.mrp.is_finite()
            and self.selling_price.is_finite()
        ):
            validate_price_within_mrp(
                mrp=self.mrp,
                selling_price=self.selling_price,
                tax_rate=self.tax_rate if self.tax_rate_id else None,
                is_tax_inclusive=self.is_tax_inclusive,
                currency=self.currency or store_settings["currency"],
                store_settings=store_settings,
                field_name="selling_price",
            )

    # Save Enforcement
    def save(self, *args, **kwargs):
        with transaction.atomic():
            from catalog.pricing import acquire_store_config_lock, acquire_tax_rate_lock
            from store.models import StoreConfig

            acquire_store_config_lock(exclusive=False)
            StoreConfig.objects.select_for_update().order_by("id").first()

            if self.tax_rate_id:
                acquire_tax_rate_lock(self.tax_rate_id, exclusive=False)
                fresh_tax = TaxRate.objects.select_for_update().filter(pk=self.tax_rate_id).first()
                if fresh_tax is not None:
                    self.tax_rate = fresh_tax

            if self.product_id:
                Product.objects.select_for_update().filter(pk=self.product_id).first()
            if self.variant_id:
                ProductVariant.objects.select_for_update().filter(pk=self.variant_id).first()
            if not self._state.adding and self.pk:
                ProductPrice.objects.select_for_update(of=("self",)).filter(pk=self.pk).first()

            self.full_clean()
            super().save(*args, **kwargs)

    def __str__(self):
        target = self.variant.sku if self.variant_id else self.product.sku
        return f"{target} [{self.currency} {self.selling_price} / MRP {self.mrp}]"


# Offer Review Status
class OfferReviewStatus(models.TextChoices):
    DRAFT = "DRAFT"
    PENDING_REVIEW = "PENDING_REVIEW"
    WITHDRAWN = "WITHDRAWN"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


# Vendor Offer Query Set
class VendorOfferQuerySet(models.QuerySet):
    def with_review_status(self):
        """One query for a whole page. No submission means a private draft."""
        latest = VendorOfferReview.objects.filter(offer_id=models.OuterRef("pk")).order_by("-revision")
        return self.annotate(review_status=models.functions.Coalesce(
            models.Subquery(latest.values("status")[:1]),
            Value(OfferReviewStatus.DRAFT, output_field=models.CharField()),
        ))


# Immutable Vendor Offer Identity Linked to Master Product
class VendorOffer(BaseModel):
    """Permanent seller identity for a shared catalog target. No publication implied."""

    vendor = models.ForeignKey("vendors.Vendor", models.PROTECT, related_name="offers", db_index=False)
    product = models.ForeignKey(Product, models.PROTECT, related_name="vendor_offers")
    variant = models.ForeignKey(ProductVariant, models.PROTECT, related_name="vendor_offers",
                                null=True, blank=True)
    seller_sku = models.CharField(max_length=100)
    objects = VendorOfferQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["vendor", "seller_sku"], name="offer_vendor_sku_uniq"),
            models.CheckConstraint(
                condition=Q(seller_sku=Upper(Trim("seller_sku")), seller_sku__regex=r"\S")
                & ~Q(seller_sku__regex=r"^\s|\s$"),
                name="offer_sku_canonical",
            ),
        ]

    # Field Validation
    def clean_fields(self, exclude=None):
        if isinstance(self.seller_sku, str):
            self.seller_sku = self.seller_sku.strip().upper()
        super().clean_fields(exclude=exclude)

    # Save Enforcement
    def save(self, **kwargs):
        if not self._state.adding:
            raise ValidationError("Offer identity is immutable.")
        self.clean_fields(exclude={"vendor", "product", "variant"})
        kwargs["force_insert"] = True
        super().save(**kwargs)


# Append-Only Offer Moderation Review
class VendorOfferReview(BaseModel):
    """One submission, finalized at most once. Ownership comes solely from the offer."""

    offer = models.ForeignKey(VendorOffer, models.PROTECT, related_name="reviews", db_index=False)
    revision = models.IntegerField()
    status = models.CharField(max_length=14, choices=OfferReviewStatus.choices,
                              default=OfferReviewStatus.PENDING_REVIEW)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    submitted_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+",
                                    null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["offer", "revision"], name="offer_review_revision_uniq"),
            models.UniqueConstraint(fields=["offer"], condition=Q(status="PENDING_REVIEW"),
                                    name="offer_one_pending"),
            models.CheckConstraint(condition=Q(revision__gt=0), name="offer_review_revision_pos"),
            models.CheckConstraint(
                condition=(
                    Q(status__in=["PENDING_REVIEW", "WITHDRAWN"], reviewed_by__isnull=True, reviewed_at__isnull=True,
                      rejection_reason__isnull=True)
                    | (
                        Q(reviewed_by__isnull=False, reviewed_at__isnull=False, reviewed_at__gte=F("submitted_at"))
                        & ~Q(reviewed_by=F("submitted_by"))
                        & (Q(status="APPROVED", rejection_reason__isnull=True)
                           | Q(status="REJECTED", rejection_reason__isnull=False, rejection_reason__regex=r"\S"))
                    )
                ),
                name="offer_review_metadata",
            ),
        ]
        indexes = [
            models.Index(fields=["submitted_at", "id"], condition=Q(status="PENDING_REVIEW"),
                         name="offer_pending_queue"),
        ]


# Vendor Offer Event
class VendorOfferEvent(BaseModel):
    """Append-only operational history, separate from the review decision."""

    class Action(models.TextChoices):
        WITHDRAW = "WITHDRAW"
        DEACTIVATE = "DEACTIVATE"
        REACTIVATE = "REACTIVATE"
        SUSPEND = "SUSPEND"
        LIFT = "LIFT"

    offer = models.ForeignKey(VendorOffer, models.PROTECT, related_name="events", db_index=False)
    sequence = models.PositiveBigIntegerField()
    action = models.CharField(max_length=10, choices=Action.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    withdrawal = models.OneToOneField(VendorOfferReview, models.PROTECT, null=True, blank=True,
                                      related_name="withdrawal_event")
    reason = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["offer", "sequence"], name="offer_event_sequence"),
            models.CheckConstraint(
                condition=Q(action="WITHDRAW", withdrawal__isnull=False)
                | Q(action__in=["DEACTIVATE", "REACTIVATE", "SUSPEND", "LIFT"], withdrawal__isnull=True),
                name="offer_event_action",
            ),
            models.CheckConstraint(
                condition=Q(reason__isnull=True)
                | (Q(reason=Trim("reason")) & Q(reason__regex=r"\S")),
                name="offer_event_reason_format",
            ),
        ]

    # Save Enforcement
    def save(self, **kwargs):
        if not self._state.adding:
            raise ValidationError("Offer events are immutable.")
        super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Offer events are permanent.")


# Vendor Offer Price
class VendorOfferPrice(BaseModel):
    """Seller-owned offer pricing keyed strictly by VendorOffer and currency.

    Completely separate from legacy ProductPrice to avoid ambiguous price
    ownership. At most one active price record may exist per (offer, currency).
    """

    offer = models.ForeignKey(VendorOffer, models.PROTECT, related_name="prices", db_index=False)
    currency = models.CharField(max_length=3)
    mrp = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))],
    )
    selling_price = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))],
    )
    tax_rate = models.ForeignKey(
        TaxRate, models.PROTECT, related_name="offer_prices", null=True, blank=True,
    )
    is_tax_inclusive = models.BooleanField(null=True, blank=True, default=None)
    effective_from = models.DateTimeField(null=True, blank=True)
    effective_until = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(mrp__gte=Decimal("0.00")), name="offer_price_mrp_non_neg"),
            models.CheckConstraint(condition=Q(selling_price__gte=Decimal("0.00")), name="offer_price_selling_non_neg"),
            models.CheckConstraint(condition=Q(selling_price__lte=F("mrp")), name="offer_price_selling_lte_mrp"),
            models.CheckConstraint(condition=Q(currency__regex=r"^[A-Z]{3}$"), name="offer_price_currency_iso3_upper"),
            models.CheckConstraint(
                condition=Q(effective_from__isnull=True)
                | Q(effective_until__isnull=True)
                | Q(effective_until__gt=F("effective_from")),
                name="offer_price_effective_range",
            ),
            models.UniqueConstraint(
                fields=["offer", "currency"],
                condition=Q(is_active=True),
                name="offer_price_uniq_active_curr",
            ),
        ]
        indexes = [
            models.Index(fields=["offer", "currency", "is_active"], name="offer_price_lookup_idx"),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        from catalog.pricing import (
            get_store_pricing_settings,
            validate_currency_for_store,
            validate_price_within_mrp,
        )

        store_settings = get_store_pricing_settings()
        if not self.currency or not str(self.currency).strip():
            raise ValidationError({"currency": "Currency must be explicitly provided."})
        self.currency = validate_currency_for_store(self.currency, store_settings=store_settings)
        _validate_finite_decimal(self.mrp, "mrp")
        _validate_finite_decimal(self.selling_price, "selling_price")

        if (
            self.mrp is not None
            and self.selling_price is not None
            and self.mrp.is_finite()
            and self.selling_price.is_finite()
            and self.selling_price > self.mrp
        ):
            raise ValidationError({"selling_price": "Selling price cannot exceed MRP."})

        if self.effective_from is not None and timezone.is_naive(self.effective_from):
            raise ValidationError({"effective_from": "effective_from must be timezone-aware."})
        if self.effective_until is not None and timezone.is_naive(self.effective_until):
            raise ValidationError({"effective_until": "effective_until must be timezone-aware."})
        if (
            self.effective_from is not None
            and self.effective_until is not None
            and self.effective_until <= self.effective_from
        ):
            raise ValidationError({"effective_until": "effective_until must be after effective_from."})

        if not self._state.adding and self.pk:
            prior = VendorOfferPrice.objects.filter(pk=self.pk).values("offer_id", "currency").first()
            if prior is not None and (prior["offer_id"] != self.offer_id or prior["currency"] != self.currency):
                raise ValidationError("Offer price ownership and currency are immutable.")

        if self.tax_rate_id:
            tax_active = (
                self.tax_rate.is_active
                if VendorOfferPrice.tax_rate.is_cached(self)
                else TaxRate.objects.filter(pk=self.tax_rate_id).values_list("is_active", flat=True).first()
            )
            if tax_active is False:
                is_new_assignment = self._state.adding
                if not is_new_assignment and self.pk:
                    prev_tax_id = (
                        VendorOfferPrice.objects.filter(pk=self.pk)
                        .values_list("tax_rate_id", flat=True)
                        .first()
                    )
                    is_new_assignment = prev_tax_id != self.tax_rate_id
                if is_new_assignment:
                    raise ValidationError(
                        {"tax_rate": "Inactive tax rates cannot be used for new offer price assignments."}
                    )

        if (
            self.mrp is not None
            and self.selling_price is not None
            and self.mrp.is_finite()
            and self.selling_price.is_finite()
        ):
            validate_price_within_mrp(
                mrp=self.mrp,
                selling_price=self.selling_price,
                tax_rate=self.tax_rate if self.tax_rate_id else None,
                is_tax_inclusive=self.is_tax_inclusive,
                currency=self.currency,
                store_settings=store_settings,
                field_name="selling_price",
            )

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Deactivate offer prices instead of deleting them.")


# Vendor Offer Bulk Price Tier
class VendorOfferBulkPriceTier(BaseModel):
    """Quantity-based unit selling price tier attached to a VendorOfferPrice."""

    offer_price = models.ForeignKey(
        VendorOfferPrice, models.PROTECT, related_name="bulk_tiers", db_index=False,
    )
    min_quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    max_quantity = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    unit_selling_price = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))],
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["min_quantity", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(min_quantity__gte=1), name="offer_bulk_min_qty_pos"),
            models.CheckConstraint(
                condition=Q(max_quantity__isnull=True) | Q(max_quantity__gte=F("min_quantity")),
                name="offer_bulk_qty_range",
            ),
            models.CheckConstraint(condition=Q(unit_selling_price__gte=Decimal("0.00")), name="offer_bulk_price_non_neg"),
            models.UniqueConstraint(
                fields=["offer_price", "min_quantity"],
                condition=Q(is_active=True),
                name="offer_bulk_uniq_active_min_qty",
            ),
        ]
        indexes = [
            models.Index(fields=["offer_price", "is_active", "min_quantity"], name="offer_bulk_lookup_idx"),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        if self.min_quantity is None or self.min_quantity < 1:
            raise ValidationError({"min_quantity": "min_quantity must be at least 1."})
        if self.max_quantity is not None and self.max_quantity < self.min_quantity:
            raise ValidationError({"max_quantity": "max_quantity cannot be less than min_quantity."})
        _validate_finite_decimal(self.unit_selling_price, "unit_selling_price")


# Vendor Offer Price History
class VendorOfferPriceHistory(BaseModel):
    """Append-only snapshot history of vendor offer price and bulk-tier changes."""

    class Action(models.TextChoices):
        CREATED = "CREATED"
        UPDATED = "UPDATED"
        ACTIVATED = "ACTIVATED"
        DEACTIVATED = "DEACTIVATED"
        BULK_TIERS_UPDATED = "BULK_TIERS_UPDATED"

    offer = models.ForeignKey(VendorOffer, models.PROTECT, related_name="price_history", db_index=False)
    offer_price = models.ForeignKey(
        VendorOfferPrice, models.PROTECT, related_name="history", null=True, blank=True,
    )
    sequence = models.PositiveBigIntegerField()
    action = models.CharField(max_length=20, choices=Action.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    currency = models.CharField(max_length=3)
    mrp = models.DecimalField(max_digits=12, decimal_places=2)
    selling_price = models.DecimalField(max_digits=12, decimal_places=2)
    tax_rate = models.ForeignKey(TaxRate, models.PROTECT, related_name="+", null=True, blank=True)
    is_tax_inclusive = models.BooleanField(null=True, blank=True)
    effective_from = models.DateTimeField(null=True, blank=True)
    effective_until = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField()
    bulk_tiers_snapshot = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["offer", "sequence"], name="offer_price_history_seq_uniq"),
            models.CheckConstraint(condition=Q(sequence__gte=1), name="offer_price_history_seq_pos"),
        ]
        indexes = [
            models.Index(fields=["offer", "currency", "-sequence"], name="offer_price_hist_curr_idx"),
        ]

    # Save Enforcement
    def save(self, **kwargs):
        if not self._state.adding:
            raise ValidationError("Offer price history is immutable.")
        kwargs["force_insert"] = True
        super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Offer price history is permanent.")
