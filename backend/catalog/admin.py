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
- Decoupled from pricing and inventory (no price or stock fields in ProductAdmin).
- Query optimization: select_related() on all ForeignKeys to eliminate N+1 queries.
- Search-indexed autocomplete on parent, category, brand, and product relationships.
"""

from django.contrib import admin

from .models import Brand, Category, Product, ProductImage

# INLINE ADMIN: PRODUCT IMAGES
class ProductImageInline(admin.TabularInline):
    """
    Allows managing product gallery images directly within the Product admin form.
    """
    model = ProductImage
    extra = 1
    fields = ["image", "alt_text", "is_primary", "display_order", "created_at"]
    readonly_fields = ["created_at"]
    ordering = ["display_order", "-created_at"]


# CATEGORY ADMIN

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
            "SEO Metadata",
            {
                "classes": ["collapse"],
                "fields": ["seo_title", "seo_description"],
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

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("parent")

#  BRAND ADMIN
@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    """
    Administration interface for Brand / Manufacturer profiles.
    """

    list_display = ["name", "slug", "website", "is_active"]
    search_fields = ["name", "slug"]
    list_filter = ["is_active"]
    list_editable = ["is_active"]
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ["id", "created_at", "updated_at"]

    fieldsets = [
        (
            "Brand Information",
            {
                "fields": ["name", "slug", "description", "logo", "website", "is_active"],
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
    inlines = [ProductImageInline]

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
            "Search Engine Optimization (SEO)",
            {
                "classes": ["collapse"],
                "fields": ["seo_title", "seo_description"],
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

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("category", "brand")


# 4. PRODUCT IMAGE ADMIN

@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    """
    Standalone administration interface for Product Images.
    Supports autocomplete lookup of the associated Product.
    """

    list_display = ["product", "is_primary", "display_order", "created_at"]
    search_fields = ["product__name", "product__sku"]
    list_filter = ["is_primary"]
    list_editable = ["is_primary", "display_order"]
    autocomplete_fields = ["product"]
    readonly_fields = ["id", "created_at", "updated_at"]

    fieldsets = [
        (
            "Image Details",
            {
                "fields": ["product", "image", "alt_text", "is_primary", "display_order"],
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

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("product")
