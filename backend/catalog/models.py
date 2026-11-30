import uuid
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils.text import slugify

from core.models import BaseModel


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


#  CATEGORY MODEL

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
        help_text="Detailed category description for storefront and SEO.",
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

    # SEO Metadata
    seo_title = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Custom HTML title tag for search engine optimization.",
    )
    seo_description = models.TextField(
        blank=True,
        default="",
        help_text="Meta description snippet for search engine indexing.",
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
            # 1. Prevent self-parenting
            if self.pk and self.parent_id == self.pk:
                raise ValidationError({"parent": "A category cannot be its own parent."})

            # 2. Prevent circular reference: ensure proposed parent is not a descendant of self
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


# 2. BRAND MODEL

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
    website = models.URLField(
        max_length=500,
        blank=True,
        default="",
        help_text="Official brand website URL.",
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



#  PRODUCT MODEL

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
        help_text="Unique SEO URL slug. Auto-generated from name if not provided.",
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

    # SEO Metadata
    seo_title = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Custom HTML title tag for SEO.",
    )
    seo_description = models.TextField(
        blank=True,
        default="",
        help_text="Custom meta description for search engine listings.",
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


# ============================================================================
# PRODUCT IMAGE MODEL
# ============================================================================

class ProductImage(BaseModel):
    """
    Product gallery image supporting multi-image galleries with at most
    one primary thumbnail image enforced at database level.
    """

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="images",
        help_text="Product to which this image belongs.",
    )
    image = models.ImageField(
        upload_to="products/images/",
        help_text="Product image file.",
    )
    alt_text = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Accessible image description for screen readers and SEO.",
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
