"""
MindManthan Universal E-Commerce Backend — Catalog Admin Configuration
Module: catalog.admin
Technology: Django Admin

Provides production-ready administration interfaces for:
1. CategoryAdmin (nested hierarchy, parent autocomplete, display ordering)
2. BrandAdmin (brand/manufacturer management, logo upload)
3. ProductAdmin (SKU, active/featured controls, JSON attributes, image inlines)
4. ProductImageAdmin (gallery image management, primary image tagging)

Architectural Rules:
- Integrated simplified Catalog pricing (TaxRate & ProductPrice) without inventory coupling.
- Query optimization: select_related() on all ForeignKeys to eliminate N+1 queries.
- Search-indexed autocomplete on parent, category, brand, product, variant, and tax_rate relationships.
"""

from django.contrib import admin, messages
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models
from django.http import HttpResponseRedirect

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
)
from .pricing import (
    calculate_price_breakdown,
    resolve_effective_tax_and_inclusivity,
    upsert_product_price,
)

# ============================================================================
# INLINES
# ============================================================================

# Attribute Option Inline
class AttributeOptionInline(admin.TabularInline):
    model = AttributeOption
    extra = 2
    fields = ["label", "value", "display_order", "is_active"]
    ordering = ["display_order", "label"]


# Category Attribute Inline
class CategoryAttributeInline(admin.TabularInline):
    model = CategoryAttribute
    extra = 1
    fields = [
        "attribute",
        "is_required",
        "is_filterable",
        "is_searchable",
        "is_variant_attribute",
        "display_order",
    ]
    autocomplete_fields = ["attribute"]
    ordering = ["display_order"]


# Product Variant Inline
class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 0
    fields = ["sku", "attributes", "combination_key", "is_active", "display_order"]
    readonly_fields = ["combination_key"]
    ordering = ["display_order", "sku"]


# Product Price Inline
class ProductPriceInline(admin.TabularInline):
    model = ProductPrice
    extra = 0
    fields = [
        "variant",
        "currency",
        "mrp",
        "selling_price",
        "tax_rate",
        "is_tax_inclusive",
        "is_active",
    ]
    autocomplete_fields = ["variant", "tax_rate"]
    ordering = ["currency", "-created_at"]


# Product Image Inline
class ProductImageInline(admin.TabularInline):
    """
    Allows managing product & variant gallery images directly within the Product admin form.
    """
    model = ProductImage
    extra = 1
    fields = ["variant", "image", "alt_text", "is_primary", "display_order", "created_at"]
    autocomplete_fields = ["variant"]
    readonly_fields = ["created_at"]
    ordering = ["display_order", "-created_at"]


# CATEGORY ADMIN

# Category Admin
@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    """
    Administration interface for Category hierarchies.
    Supports nested subcategories with autocomplete parent selection.
    """

    list_display = ["name", "slug", "parent", "is_active", "display_order"]
    search_fields = ["name", "slug"]
    list_filter = ["is_active", "parent"]
    list_editable = ["is_active", "display_order"]
    prepopulated_fields = {"slug": ("name",)}
    autocomplete_fields = ["parent"]
    readonly_fields = ["id", "created_at", "updated_at"]
    inlines = [CategoryAttributeInline]

    fieldsets = [
        (
            "Basic Information",
            {
                "fields": ["name", "slug", "description", "image"],
            },
        ),
        (
            "Hierarchy & Navigation",
            {
                "fields": ["parent", "display_order", "is_active"],
            },
        ),
        (
            "System Information",
            {
                "classes": ["collapse"],
                "fields": ["id", "created_at", "updated_at"],
            },
        ),
    ]

    # Filter Queryset
    def get_queryset(self, request):
        return super().get_queryset(request).select_related("parent")

#  BRAND ADMIN
@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    """
    Administration interface for Brand / Manufacturer profiles.
    """

    list_display = ["name", "slug", "is_active"]
    search_fields = ["name", "slug"]
    list_filter = ["is_active"]
    list_editable = ["is_active"]
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ["id", "created_at", "updated_at"]

    fieldsets = [
        (
            "Brand Information",
            {
                "fields": ["name", "slug", "description", "logo", "is_active"],
            },
        ),
        (
            "System Information",
            {
                "classes": ["collapse"],
                "fields": ["id", "created_at", "updated_at"],
            },
        ),
    ]


# 3. PRODUCT ADMIN
@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    """
    Administration interface for Universal Products.
    Excludes pricing and stock fields (decoupled architecture).
    """

    list_display = ["name", "sku", "category", "brand", "is_active", "is_featured"]
    search_fields = ["name", "sku", "slug"]
    list_filter = ["category", "brand", "is_active", "is_featured"]
    list_editable = ["is_active", "is_featured"]
    prepopulated_fields = {"slug": ("name",)}
    autocomplete_fields = ["category", "brand"]
    readonly_fields = ["id", "created_at", "updated_at"]
    inlines = [ProductImageInline, ProductVariantInline, ProductPriceInline]

    fieldsets = [
        (
            "Basic Details",
            {
                "fields": ["name", "slug", "sku", "short_description", "description"],
            },
        ),
        (
            "Classification & Manufacturer",
            {
                "fields": ["category", "brand"],
            },
        ),
        (
            "Specifications (Attributes)",
            {
                "fields": ["attributes"],
            },
        ),
        (
            "Visibility & Merchandising",
            {
                "fields": ["is_active", "is_featured"],
            },
        ),
        (
            "System Information",
            {
                "classes": ["collapse"],
                "fields": ["id", "created_at", "updated_at"],
            },
        ),
    ]

    # Filter Queryset
    def get_queryset(self, request):
        return super().get_queryset(request).select_related("category", "brand")


# 4. PRODUCT IMAGE ADMIN

# Product Image Admin
@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    """
    Standalone administration interface for Product and Variant Images.
    Supports autocomplete lookup of the associated Product and Variant.
    """

    list_display = ["product", "variant", "is_primary", "display_order", "created_at"]
    search_fields = ["product__name", "product__sku", "variant__sku"]
    list_filter = ["is_primary"]
    list_editable = ["is_primary", "display_order"]
    autocomplete_fields = ["product", "variant"]
    readonly_fields = ["id", "created_at", "updated_at"]

    fieldsets = [
        (
            "Image Details",
            {
                "fields": ["product", "variant", "image", "alt_text", "is_primary", "display_order"],
            },
        ),
        (
            "System Information",
            {
                "classes": ["collapse"],
                "fields": ["id", "created_at", "updated_at"],
            },
        ),
    ]

    # Filter Queryset
    def get_queryset(self, request):
        return super().get_queryset(request).select_related("product", "variant")

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        try:
            return super().changeform_view(
                request, object_id=object_id, form_url=form_url, extra_context=extra_context
            )
        except DjangoValidationError as exc:
            detail = exc.messages[0] if hasattr(exc, "messages") and exc.messages else str(exc)
            self.message_user(request, detail, level=messages.ERROR)
            return HttpResponseRedirect(request.get_full_path())


# ============================================================================
# 5. ATTRIBUTE DEFINITION ADMIN
# ============================================================================

# Attribute Definition Admin
@admin.register(AttributeDefinition)
class AttributeDefinitionAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "data_type", "unit", "is_active"]
    search_fields = ["name", "code", "description"]
    list_filter = ["is_active", "data_type"]
    list_editable = ["is_active"]
    readonly_fields = ["id", "created_at", "updated_at"]
    inlines = [AttributeOptionInline]
    prepopulated_fields = {"code": ("name",)}


# ============================================================================
# 6. ATTRIBUTE OPTION ADMIN
# ============================================================================

# Attribute Option Admin
@admin.register(AttributeOption)
class AttributeOptionAdmin(admin.ModelAdmin):
    list_display = ["label", "value", "attribute", "display_order", "is_active"]
    search_fields = ["label", "value", "attribute__name", "attribute__code"]
    list_filter = ["is_active", "attribute"]
    list_editable = ["display_order", "is_active"]
    autocomplete_fields = ["attribute"]
    readonly_fields = ["id", "created_at", "updated_at"]


# ============================================================================
# 7. CATEGORY ATTRIBUTE ADMIN
# ============================================================================

# Category Attribute Admin
@admin.register(CategoryAttribute)
class CategoryAttributeAdmin(admin.ModelAdmin):
    list_display = [
        "category",
        "attribute",
        "is_required",
        "is_filterable",
        "is_searchable",
        "is_variant_attribute",
        "display_order",
    ]
    search_fields = ["category__name", "attribute__name", "attribute__code"]
    list_filter = ["is_required", "is_filterable", "is_variant_attribute", "category"]
    list_editable = ["is_required", "is_filterable", "is_variant_attribute", "display_order"]
    autocomplete_fields = ["category", "attribute"]
    readonly_fields = ["id", "created_at", "updated_at"]


# ============================================================================
# 8. PRODUCT VARIANT ADMIN
# ============================================================================

# Product Variant Admin
@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = ["sku", "product", "combination_key", "is_active", "display_order"]
    search_fields = ["sku", "product__name", "product__sku", "combination_key"]
    list_filter = ["is_active", "product__category"]
    list_editable = ["is_active", "display_order"]
    autocomplete_fields = ["product"]
    readonly_fields = ["id", "combination_key", "created_at", "updated_at"]


# 9. TAX RATE ADMIN


# Pricing Validation Admin Mixin
class PricingValidationAdminMixin:
    """Convert concurrent ValidationError during Admin submit into clean error banners."""

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        try:
            return super().changeform_view(
                request, object_id=object_id, form_url=form_url, extra_context=extra_context
            )
        except DjangoValidationError as exc:
            detail = exc.messages[0] if hasattr(exc, "messages") and exc.messages else str(exc)
            self.message_user(request, detail, level=messages.ERROR)
            return HttpResponseRedirect(request.get_full_path())


# Tax Rate Admin
@admin.register(TaxRate)
class TaxRateAdmin(PricingValidationAdminMixin, admin.ModelAdmin):
    """Administration interface for reusable dynamic tax rates."""

    list_display = ["name", "code", "rate_percentage", "hsn_sac_code", "is_active", "updated_at"]
    search_fields = ["name", "code", "hsn_sac_code"]
    list_filter = ["is_active", "rate_percentage"]
    list_editable = ["is_active"]
    prepopulated_fields = {"code": ("name",)}
    readonly_fields = ["id", "created_at", "updated_at"]

    def delete_model(self, request, obj):
        try:
            super().delete_model(request, obj)
        except (models.ProtectedError, models.RestrictedError):
            self.message_user(
                request,
                f"Cannot delete TaxRate '{obj.name}' because it is referenced by ProductPrice records.",
                level=messages.ERROR,
            )


# 10. PRODUCT PRICE ADMIN


# Product Price Admin
@admin.register(ProductPrice)
class ProductPriceAdmin(PricingValidationAdminMixin, admin.ModelAdmin):
    """Administration interface for product-level and variant-level pricing."""

    list_display = [
        "id",
        "product",
        "variant",
        "currency",
        "mrp",
        "selling_price",
        "display_final_price",
        "tax_rate",
        "is_tax_inclusive",
        "is_active",
        "updated_at",
    ]
    search_fields = ["product__name", "product__sku", "variant__sku", "currency"]
    list_filter = ["is_active", "currency", "is_tax_inclusive", "tax_rate"]
    list_editable = ["is_active"]
    autocomplete_fields = ["product", "variant", "tax_rate"]
    readonly_fields = ["id", "display_final_price", "created_at", "updated_at"]

    # Filter Queryset
    def get_queryset(self, request):
        return super().get_queryset(request).select_related("product", "variant", "tax_rate")

    def save_model(self, request, obj, form, change) -> None:
        if not change:
            saved = upsert_product_price(
                product=obj.product,
                variant=obj.variant,
                mrp=obj.mrp,
                selling_price=obj.selling_price,
                currency=obj.currency,
                tax_rate=obj.tax_rate,
                is_tax_inclusive=obj.is_tax_inclusive,
                is_active=obj.is_active,
            )
            for field in obj._meta.concrete_fields:
                setattr(obj, field.attname, getattr(saved, field.attname))
            obj._state.adding = saved._state.adding
            obj._state.db = saved._state.db
            return
        super().save_model(request, obj, form, change)

    @admin.display(description="Final Payable Price")
    def display_final_price(self, obj: ProductPrice) -> str:
        rate, inclusive = resolve_effective_tax_and_inclusivity(
            tax_rate=obj.tax_rate if obj.tax_rate_id else None,
            is_tax_inclusive=obj.is_tax_inclusive,
        )
        breakdown = calculate_price_breakdown(
            mrp=obj.mrp,
            selling_price=obj.selling_price,
            tax_percentage=rate,
            is_tax_inclusive=inclusive,
            currency=obj.currency,
        )
        return f"{obj.currency} {breakdown['final_price']:.2f}"
