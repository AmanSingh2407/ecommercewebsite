from django.contrib.auth.admin import GroupAdmin
from django.contrib.auth.models import Group
from authorization.permissions import SuperuserAdminWrites

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User, Address


# Custom User Admin
@admin.register(User)
class CustomUserAdmin(SuperuserAdminWrites, UserAdmin):

    ordering = ("email",)

    list_display = (
        "email",
        "first_name",
        "last_name",
        "phone",
        "status",
        "email_verified",
        "phone_verified",
        "is_staff",
        "is_active",
    )

    list_filter = (
        "status",
        "email_verified",
        "phone_verified",
        "is_staff",
        "is_active",
    )

    search_fields = (
        "email",
        "first_name",
        "last_name",
        "phone",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
        "last_login",
        "last_login_ip",
        "password_changed_at",
        "last_activity_at",
    )

    fieldsets = (
        ("Account Information", {
            "fields": (
                "email",
                "password",
                "first_name",
                "last_name",
                "phone",
            )
        }),
        ("Account Status", {
            "fields": (
                "status",
                "email_verified",
                "phone_verified",
                "is_active",
            )
        }),
        ("Security", {
            "fields": (
                "failed_login_attempts",
                "locked_until",
                "last_login_ip",
                "password_changed_at",
                "last_activity_at",
            )
        }),
        ("Permissions", {
            "fields": (
                "is_staff",
                "is_superuser",
                "groups",
                "user_permissions",
            )
        }),
        ("Important Dates", {
            "fields": (
                "last_login",
                "created_at",
                "updated_at",
            )
        }),
    )

    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": (
                "email",
                "first_name",
                "last_name",
                "password1",
                "password2",
                "is_staff",
                "is_superuser",
            ),
        }),
    )


# Address Admin
@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):

    list_display = (
        "full_name",
        "user",
        "phone",
        "city",
        "state",
        "country",
        "is_default",
    )

    list_filter = (
        "address_type",
        "is_default",
        "country",
        "state",
    )

    search_fields = (
        "full_name",
        "phone",
        "user__email",
        "city",
        "postal_code",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

# A staff member with Django change_group could otherwise grant their own group privileges.
admin.site.unregister(Group)


# Protected Group Admin
@admin.register(Group)
class ProtectedGroupAdmin(SuperuserAdminWrites, GroupAdmin):
    pass
