from authorization.permissions import SuperuserAdminWrites
from django.contrib import admin
from .models import Role, Permission, RolePermission, UserRoleAssignment


# Role Permission Inline
class RolePermissionInline(SuperuserAdminWrites, admin.TabularInline):
    model = RolePermission
    extra = 1
    autocomplete_fields = ["permission"]


# Role Admin
@admin.register(Role)
class RoleAdmin(SuperuserAdminWrites, admin.ModelAdmin):
    list_display = ("name", "code", "is_system_role", "is_active", "updated_at")
    list_filter = ("is_system_role", "is_active")
    search_fields = ("name", "code")
    readonly_fields = ("created_at", "updated_at")
    inlines = [RolePermissionInline]

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.is_system_role:
            return self.readonly_fields + ("code", "is_system_role")
        return self.readonly_fields


# Permission Admin
@admin.register(Permission)
class PermissionAdmin(SuperuserAdminWrites, admin.ModelAdmin):
    list_display = ("name", "code", "module", "action", "is_active")
    list_filter = ("module", "action", "is_active")
    search_fields = ("name", "code", "module")
    readonly_fields = ("created_at", "updated_at")


# Role Permission Admin
@admin.register(RolePermission)
class RolePermissionAdmin(SuperuserAdminWrites, admin.ModelAdmin):
    list_display = ("role", "permission", "created_at")
    list_filter = ("role", "permission__module")
    search_fields = ("role__name", "permission__code")
    autocomplete_fields = ["role", "permission"]


# User Role Assignment Admin
@admin.register(UserRoleAssignment)
class UserRoleAssignmentAdmin(SuperuserAdminWrites, admin.ModelAdmin):
    list_display = ("user", "role", "is_active", "assigned_at", "assigned_by", "expires_at")
    list_filter = ("role", "is_active")
    search_fields = ("user__email", "role__name", "role__code")
    autocomplete_fields = ["user", "role"]
    readonly_fields = ("assigned_at", "created_at", "updated_at")
