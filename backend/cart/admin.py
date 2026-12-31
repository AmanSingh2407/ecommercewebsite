"""Inspection-oriented Django Admin configuration for Cart and Wishlist models.

Security & Integrity Policy:
- All Cart and Wishlist mutations MUST pass through ``cart.services`` so ownership,
  catalog visibility, live pricing, positive integer limits, and live inventory
  checks cannot be bypassed from admin forms.
- Admin views are strictly read-only inspection interfaces (``add``, ``change``, and
  ``delete`` disabled, including bulk ``delete_selected``), while preserving Django's
  built-in staff ``view`` permission enforcement.
"""

from __future__ import annotations

from django.contrib import admin
from django.db.models import Count
from django.urls import NoReverseMatch, reverse
from django.utils.html import format_html

from cart.models import Cart, CartItem, Wishlist, WishlistItem


# Admin Change Link
def _admin_change_link(obj, label: str | None = None) -> str:
    """Build a safe HTML link to a related object's Django Admin change page."""
    if obj is None:
        return "-"
    display_text = label if label is not None else str(obj)
    try:
        url = reverse(
            f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change",
            args=[obj.pk],
        )
    except NoReverseMatch:
        return display_text
    return format_html('<a href="{}">{}</a>', url, display_text)


# Read Only Inspection Admin Mixin
class ReadOnlyInspectionAdminMixin:
    """Restrict Django Admin to safe, permission-checked read-only inspection."""

    def has_add_permission(self, request, obj=None) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions


# Cart Item Inline
class CartItemInline(ReadOnlyInspectionAdminMixin, admin.TabularInline):
    """Read-only inline view of Cart lines inside CartAdmin."""

    model = CartItem
    fields = (
        "id",
        "product_link",
        "variant_link",
        "quantity",
        "created_at",
        "updated_at",
    )
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True

    # Filter Queryset
    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("product", "variant")
            .order_by("created_at", "id")
        )

    @admin.display(description="Product")
    def product_link(self, obj: CartItem) -> str:
        return _admin_change_link(
            obj.product,
            f"{obj.product.name} ({obj.product.sku})" if obj.product else None,
        )

    @admin.display(description="Variant")
    def variant_link(self, obj: CartItem) -> str:
        return _admin_change_link(
            obj.variant,
            obj.variant.sku if obj.variant else None,
        )


# Wishlist Item Inline
class WishlistItemInline(ReadOnlyInspectionAdminMixin, admin.TabularInline):
    """Read-only inline view of Wishlist entries inside WishlistAdmin."""

    model = WishlistItem
    fields = (
        "id",
        "product_link",
        "variant_link",
        "created_at",
        "updated_at",
    )
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True

    # Filter Queryset
    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("product", "variant")
            .order_by("-created_at", "id")
        )

    @admin.display(description="Product")
    def product_link(self, obj: WishlistItem) -> str:
        return _admin_change_link(
            obj.product,
            f"{obj.product.name} ({obj.product.sku})" if obj.product else None,
        )

    @admin.display(description="Variant")
    def variant_link(self, obj: WishlistItem) -> str:
        return _admin_change_link(
            obj.variant,
            obj.variant.sku if obj.variant else None,
        )


# Cart Admin
@admin.register(Cart)
class CartAdmin(ReadOnlyInspectionAdminMixin, admin.ModelAdmin):
    """Read-only admin inspection view for persistent customer Carts."""

    list_display = (
        "id",
        "user_link", "status", "expires_at",
        "item_count",
        "created_at",
        "updated_at",
    )
    list_filter = ("status", "created_at", "updated_at")
    search_fields = (
        "id",
        "user__email",
        "user__first_name",
        "user__last_name",
    )
    list_select_related = ("user",)
    readonly_fields = (
        "id",
        "user_link", "status", "expires_at",
        "item_count",
        "created_at",
        "updated_at",
    )
    fields = readonly_fields
    inlines = (CartItemInline,)
    ordering = ("-updated_at",)

    # Filter Queryset
    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("user")
            .annotate(_item_count=Count("items"))
        )

    @admin.display(description="Customer", ordering="user__email")
    def user_link(self, obj: Cart) -> str:
        return _admin_change_link(obj.user, getattr(obj.user, "email", None))

    @admin.display(description="Items", ordering="_item_count")
    def item_count(self, obj: Cart) -> int:
        return getattr(obj, "_item_count", obj.items.count())


# Cart Item Admin
@admin.register(CartItem)
class CartItemAdmin(ReadOnlyInspectionAdminMixin, admin.ModelAdmin):
    """Read-only admin inspection view for Cart line items."""

    list_display = (
        "id",
        "cart_link",
        "customer_link",
        "product_link",
        "variant_link",
        "quantity",
        "created_at",
        "updated_at",
    )
    list_filter = ("created_at", "updated_at")
    search_fields = (
        "id",
        "cart__id",
        "cart__user__email",
        "product__name",
        "product__sku",
        "variant__sku",
    )
    list_select_related = ("cart", "cart__user", "product", "variant")
    readonly_fields = (
        "id",
        "cart_link",
        "customer_link",
        "product_link",
        "variant_link",
        "quantity",
        "created_at",
        "updated_at",
    )
    fields = readonly_fields
    ordering = ("-updated_at", "id")

    # Filter Queryset
    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("cart", "cart__user", "product", "variant")
        )

    @admin.display(description="Cart", ordering="cart_id")
    def cart_link(self, obj: CartItem) -> str:
        return _admin_change_link(obj.cart, str(obj.cart_id))

    @admin.display(description="Customer", ordering="cart__user__email")
    def customer_link(self, obj: CartItem) -> str:
        user = obj.cart.user if obj.cart_id else None
        return _admin_change_link(user, getattr(user, "email", None))

    @admin.display(description="Product", ordering="product__name")
    def product_link(self, obj: CartItem) -> str:
        return _admin_change_link(
            obj.product,
            f"{obj.product.name} ({obj.product.sku})" if obj.product else None,
        )

    @admin.display(description="Variant", ordering="variant__sku")
    def variant_link(self, obj: CartItem) -> str:
        return _admin_change_link(
            obj.variant,
            obj.variant.sku if obj.variant else None,
        )


# Wishlist Admin
@admin.register(Wishlist)
class WishlistAdmin(ReadOnlyInspectionAdminMixin, admin.ModelAdmin):
    """Read-only admin inspection view for persistent customer Wishlists."""

    list_display = (
        "id",
        "user_link",
        "item_count",
        "created_at",
        "updated_at",
    )
    list_filter = ("created_at", "updated_at")
    search_fields = (
        "id",
        "user__email",
        "user__first_name",
        "user__last_name",
    )
    list_select_related = ("user",)
    readonly_fields = (
        "id",
        "user_link",
        "item_count",
        "created_at",
        "updated_at",
    )
    fields = readonly_fields
    inlines = (WishlistItemInline,)
    ordering = ("-updated_at",)

    # Filter Queryset
    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("user")
            .annotate(_item_count=Count("items"))
        )

    @admin.display(description="Customer", ordering="user__email")
    def user_link(self, obj: Wishlist) -> str:
        return _admin_change_link(obj.user, getattr(obj.user, "email", None))

    @admin.display(description="Items", ordering="_item_count")
    def item_count(self, obj: Wishlist) -> int:
        return getattr(obj, "_item_count", obj.items.count())


# Wishlist Item Admin
@admin.register(WishlistItem)
class WishlistItemAdmin(ReadOnlyInspectionAdminMixin, admin.ModelAdmin):
    """Read-only admin inspection view for Wishlist entries."""

    list_display = (
        "id",
        "wishlist_link",
        "customer_link",
        "product_link",
        "variant_link",
        "created_at",
        "updated_at",
    )
    list_filter = ("created_at", "updated_at")
    search_fields = (
        "id",
        "wishlist__id",
        "wishlist__user__email",
        "product__name",
        "product__sku",
        "variant__sku",
    )
    list_select_related = ("wishlist", "wishlist__user", "product", "variant")
    readonly_fields = (
        "id",
        "wishlist_link",
        "customer_link",
        "product_link",
        "variant_link",
        "created_at",
        "updated_at",
    )
    fields = readonly_fields
    ordering = ("-created_at", "id")

    # Filter Queryset
    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("wishlist", "wishlist__user", "product", "variant")
        )

    @admin.display(description="Wishlist", ordering="wishlist_id")
    def wishlist_link(self, obj: WishlistItem) -> str:
        return _admin_change_link(obj.wishlist, str(obj.wishlist_id))

    @admin.display(description="Customer", ordering="wishlist__user__email")
    def customer_link(self, obj: WishlistItem) -> str:
        user = obj.wishlist.user if obj.wishlist_id else None
        return _admin_change_link(user, getattr(user, "email", None))

    @admin.display(description="Product", ordering="product__name")
    def product_link(self, obj: WishlistItem) -> str:
        return _admin_change_link(
            obj.product,
            f"{obj.product.name} ({obj.product.sku})" if obj.product else None,
        )

    @admin.display(description="Variant", ordering="variant__sku")
    def variant_link(self, obj: WishlistItem) -> str:
        return _admin_change_link(
            obj.variant,
            obj.variant.sku if obj.variant else None,
        )
