from django.contrib import admin
from .models import StoreProfile, StoreConfig


# Store Profile Admin
@admin.register(StoreProfile)
class StoreProfileAdmin(admin.ModelAdmin):
    """
    Django Admin interface for Store Profile.
    Restricts creation so that only a single active profile can exist.
    """
    list_display = (
        "name",
        "contact_email",
        "contact_phone",
        "website_url",
        "updated_at",
    )
    fieldsets = (
        ("Branding & Identity", {
            "fields": ("name", "slug", "description", "logo", "favicon")
        }),
        ("Contact & Location", {
            "fields": ("contact_email", "contact_phone", "address", "website_url")
        }),
        ("Timestamps", {
            "fields": ("created_at", "updated_at"),
            "classes": ("collapse",),
        }),
    )
    readonly_fields = ("created_at", "updated_at")

    def has_add_permission(self, request):
        # Prevent creating multiple store profiles
        if StoreProfile.objects.exists():
            return False
        return super().has_add_permission(request)


# Store Config Admin
@admin.register(StoreConfig)
class StoreConfigAdmin(admin.ModelAdmin):
    """
    Django Admin interface for Store Business Configuration.
    Restricts creation so that only a single active configuration can exist.
    """
    list_display = (
        "currency",
        "timezone",
        "vendor_mode",
        "is_maintenance_mode",
        "updated_at",
    )
    list_filter = ("vendor_mode", "is_maintenance_mode")
    fieldsets = (
        ("Regional Settings", {
            "fields": ("currency", "timezone")
        }),
        ("Operating Mode & Modules", {
            "fields": ("vendor_mode", "enabled_modules", "is_maintenance_mode")
        }),
        ("Design Theme", {
            "fields": ("theme",),
            "classes": ("collapse",),
        }),
        ("Commerce Rules", {
            "fields": ("tax_configuration", "delivery_configuration"),
            "classes": ("collapse",),
        }),
        ("Timestamps", {
            "fields": ("created_at", "updated_at"),
            "classes": ("collapse",),
        }),
    )
    readonly_fields = ("created_at", "updated_at")

    def has_add_permission(self, request):
        # Prevent creating multiple configurations
        if StoreConfig.objects.exists():
            return False
        return super().has_add_permission(request)
