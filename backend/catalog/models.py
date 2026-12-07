import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models import F, Q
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


def _validate_finite_decimal(value, field_name: str) -> None:
    """Rejects non-Decimal, NaN, Infinity, or negative decimal values."""
    if value is None:
        return
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValidationError({field_name: f"'{field_name}' must be a finite decimal number."})
    if value < Decimal("0.00"):
        raise ValidationError({field_name: f"'{field_name}' cannot be negative."})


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
        blank=True,
        null=True,
        help_text="Category banner or representative thumbnail image.",
    )
    # ForeignKeys automatically provision a single-column db_index by default in Django.
    parent = models.ForeignKey(
        "self",
        on_delete=models.RESTRICT,
        related_name="children",
        null=True,
        blank=True,
        help_text="Parent category for nested subcategory relationships.",
    )
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Toggles storefront visibility of this category and its products.",
    )
    display_order = models.PositiveIntegerField(
        default=0,
        db_index=True,
        help_text="Sort order for catalog navigation menus (lower numbers display first).",
    )


    class Meta:
        verbose_name = "Category"
        verbose_name_plural = "Categories"
        ordering = ["display_order", "name"]
        indexes = [
            # Composite indexes for composite queries (redundant single-column slug index removed)
            models.Index(fields=["is_active", "display_order"], name="cat_active_order_idx"),
            models.Index(fields=["parent", "is_active"], name="cat_parent_active_idx"),
        ]

    def clean(self):
        """
        Validates nested hierarchy rules:
        1. Prevent self-parenting (a category cannot be its own parent).
        2. Prevent assigning a descendant as parent (circular hierarchy loop prevention).
        Traverses the entire ancestor chain using a visited set without arbitrary depth limits.
        """
        super().clean()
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

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, self.name)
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
        blank=True,
        null=True,
        help_text="Brand logo image.",
    )
    is_active = models.BooleanField(
        default=True,
        db_index=True,
        help_text="Toggles visibility of this brand across catalog filters.",
    )

    class Meta:
        verbose_name = "Brand"
        verbose_name_plural = "Brands"
        ordering = ["name"]
        indexes = [
            # Composite index for filtering active brands by name (redundant single slug index removed)
            models.Index(fields=["is_active", "name"], name="brand_active_name_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


# ATTRIBUTE DEFINITION MODEL (MASTER ATTRIBUTE REGISTRY)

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
        db_index=True,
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
        db_index=True,
        help_text="Whether this attribute is active and available for product assignment.",
    )

    class Meta:
        verbose_name = "Attribute Definition"
        verbose_name_plural = "Attribute Definitions"
        ordering = ["name"]
        indexes = [
            models.Index(fields=["is_active", "data_type"], name="attr_active_type_idx"),
        ]

    def clean(self):
        super().clean()
        if self.code:
            self.code = self.code.strip().lower().replace("-", "_")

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

class AttributeOption(BaseModel):
    """
    Standard predefined choices for Select and MultiSelect attributes
    (e.g., RAM: ['4GB', '8GB', '16GB'], Color: ['Black', 'White', 'Blue'], Size: ['S', 'M', 'L', 'XL']).
    """

    attribute = models.ForeignKey(
        AttributeDefinition,
        on_delete=models.CASCADE,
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
        db_index=True,
        help_text="Sorting order in dropdowns/selectors (lower values appear first).",
    )
    is_active = models.BooleanField(
        default=True,
        db_index=True,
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
            )
        ]
        indexes = [
            models.Index(fields=["attribute", "is_active", "display_order"], name="opt_attr_act_order_idx"),
        ]

    def clean(self):
        super().clean()
        if self.value:
            self.value = self.value.strip().lower().replace("-", "_")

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

class CategoryAttribute(BaseModel):
    """
    Maps dynamic attributes to specific categories with configuration flags.
    Determines whether an attribute is required, filterable, searchable,
    or forms purchasable variants for products in this category.
    """

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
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
        db_index=True,
        help_text="If True, this attribute is exposed as a faceted filter in storefront product listings.",
    )
    is_searchable = models.BooleanField(
        default=False,
        help_text="If True, values of this attribute are indexed for free-text search queries.",
    )
    is_variant_attribute = models.BooleanField(
        default=False,
        db_index=True,
        help_text="If True, this attribute defines purchasable product variants (e.g. Size, Color, Storage).",
    )
    display_order = models.PositiveIntegerField(
        default=0,
        db_index=True,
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
        related_name="products",
        help_text="Primary category assignment. Protected against accidental category deletion.",
    )
    brand = models.ForeignKey(
        Brand,
        on_delete=models.RESTRICT,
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
        db_index=True,
        help_text="Toggles whether this product is visible and purchasable in the storefront.",
    )
    is_featured = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Highlights this product on storefront homepages and banner sections.",
    )


    class Meta:
        verbose_name = "Product"
        verbose_name_plural = "Products"
        ordering = ["-created_at"]
        indexes = [
            # Composite indexes for multi-field filtering and sorting (redundant single slug/sku indexes removed)
            models.Index(fields=["is_active", "is_featured", "-created_at"], name="prod_active_feat_idx"),
            models.Index(fields=["category", "is_active"], name="prod_cat_active_idx"),
            models.Index(fields=["brand", "is_active"], name="prod_brand_active_idx"),
        ]

    def clean(self):
        super().clean()
        if self.attributes is not None and not isinstance(self.attributes, dict):
            raise ValidationError({"attributes": "Product attributes must be a valid JSON object (dictionary)."})

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, self.name)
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


class ProductVariant(BaseModel):
    """
    Purchasable product combination (e.g., T-Shirt Black + M, Smartphone 8GB + 256GB Black).
    Combines with 'pricing' and 'inventory' modules for variant-level price & stock management.
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="variants",
        help_text="Parent product to which this variant belongs.",
    )
    sku = models.CharField(
        max_length=100,
        unique=True,
        db_index=True,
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
        db_index=True,
        help_text="Toggles visibility and purchasability of this specific variant.",
    )
    display_order = models.PositiveIntegerField(
        default=0,
        db_index=True,
        help_text="Sort order for listing variants on product detail pages.",
    )

    class Meta:
        verbose_name = "Product Variant"
        verbose_name_plural = "Product Variants"
        ordering = ["display_order", "-created_at"]
        constraints = [
            # Enforce combination uniqueness per product at database level
            models.UniqueConstraint(
                fields=["product", "combination_key"],
                name="unique_product_variant_combination",
            )
        ]
        indexes = [
            models.Index(fields=["product", "is_active", "display_order"], name="prod_var_act_order_idx"),
        ]

    def clean(self):
        super().clean()
        if self.sku:
            self.sku = self.sku.strip().upper()
        if self.attributes is not None and not isinstance(self.attributes, dict):
            raise ValidationError({"attributes": "Variant attributes must be a valid JSON dictionary."})
        self.combination_key = compute_canonical_combination_key(self.attributes or {})

    def save(self, *args, **kwargs):
        if self.sku:
            self.sku = self.sku.strip().upper()
        self.combination_key = compute_canonical_combination_key(self.attributes or {})
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.name} - {self.sku} ({self.combination_key or 'default'})"



# PRODUCT IMAGE MODEL

class ProductImage(BaseModel):
    """
    Product gallery image supporting multi-image galleries with at most
    one primary thumbnail image enforced at database level.
    Supports optional variant-level assignment.
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="images",
        help_text="Product to which this image belongs.",
    )
    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.SET_NULL,
        related_name="images",
        null=True,
        blank=True,
        help_text="Optional variant assignment for variant-specific gallery images.",
    )
    image = models.ImageField(
        upload_to="products/images/",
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
        db_index=True,
        help_text="Designates this image as the main product thumbnail. Only one allowed per product.",
    )
    display_order = models.PositiveIntegerField(
        default=0,
        db_index=True,
        help_text="Order in which images appear in the gallery viewer (0 first).",
    )

    class Meta:
        verbose_name = "Product Image"
        verbose_name_plural = "Product Images"
        ordering = ["display_order", "-created_at"]
        constraints = [
            # Enforce at most one primary image per product at the database level
            models.UniqueConstraint(
                fields=["product"],
                condition=models.Q(is_primary=True),
                name="unique_primary_image_per_product",
            )
        ]
        indexes = [
            models.Index(fields=["product", "display_order"], name="prod_img_order_idx"),
        ]

    @transaction.atomic
    def save(self, *args, **kwargs):
        """
        Saves the product image. When designated as primary (is_primary=True),
        atomically unmarks any other primary images for this product.

        Data Integrity Note:
        Bulk operations (such as QuerySet.update(), bulk_create(), or direct SQL)
        bypass Django model save() logic. The database-level UniqueConstraint
        'unique_primary_image_per_product' serves as the authoritative constraint
        preventing multiple primary images per product under all circumstances.
        """
        if self.is_primary and self.product_id:
            ProductImage.objects.filter(
                product_id=self.product_id,
                is_primary=True,
            ).exclude(pk=self.pk).update(is_primary=False)

        super().save(*args, **kwargs)

    def __str__(self):
        role = "Primary" if self.is_primary else f"Order {self.display_order}"
        return f"Image for {self.product.name} ({role})"


# ============================================================================
# 9. TAX RATE MODEL
# ============================================================================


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
        db_index=True,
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
        ]
        indexes = [
            models.Index(fields=["is_active", "rate_percentage"], name="cat_tax_active_rate_idx"),
        ]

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

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.rate_percentage}%)"


# ============================================================================
# 10. PRODUCT PRICE MODEL
# ============================================================================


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
        db_index=True,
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
        db_index=True,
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

    def clean(self):
        super().clean()

        from catalog.pricing import (
            calculate_price_breakdown,
            get_store_pricing_settings,
            resolve_effective_tax_and_inclusivity,
            validate_currency_for_store,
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
            eff_rate, eff_inclusive = resolve_effective_tax_and_inclusivity(
                tax_rate=self.tax_rate if self.tax_rate_id else None,
                is_tax_inclusive=self.is_tax_inclusive,
                store_settings=store_settings,
            )
            breakdown = calculate_price_breakdown(
                mrp=self.mrp,
                selling_price=self.selling_price,
                tax_percentage=eff_rate,
                is_tax_inclusive=eff_inclusive,
                currency=self.currency or store_settings["currency"],
            )
            if breakdown["final_price"] > self.mrp:
                raise ValidationError(
                    {
                        "selling_price": (
                            f"Final tax-inclusive price ({breakdown['final_price']}) "
                            f"cannot exceed MRP ({self.mrp})."
                        )
                    }
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        target = self.variant.sku if self.variant_id else self.product.sku
        return f"{target} [{self.currency} {self.selling_price} / MRP {self.mrp}]"
