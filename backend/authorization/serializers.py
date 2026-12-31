from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from .models import Role, Permission, UserRoleAssignment


# Permission Serializer
class PermissionSerializer(serializers.ModelSerializer):
    """
    Serializer for granular system permissions.
    """

    class Meta:
        model = Permission
        fields = [
            "id",
            "name",
            "code",
            "description",
            "module",
            "action",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


# Role Serializer
class RoleSerializer(serializers.ModelSerializer):
    """
    Serializer for system and custom roles.
    """
    permission_count = serializers.IntegerField(
        source="role_permissions.count",
        read_only=True
    )

    class Meta:
        model = Role
        fields = [
            "id",
            "name",
            "code",
            "description",
            "is_system_role",
            "is_active",
            "permission_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "is_system_role", "permission_count", "created_at", "updated_at"]

    def validate_code(self, value):
        value = value.strip().lower()
        from .management.commands.seed_rbac import SYSTEM_ROLES
        if value in {role["code"] for role in SYSTEM_ROLES}:
            raise serializers.ValidationError("Reserved system role code.")
        if not value.replace("_", "").isalnum():
            raise serializers.ValidationError("Role code must contain only lowercase letters, numbers, and underscores.")
        return value


# Role Detail Serializer
class RoleDetailSerializer(RoleSerializer):
    """
    Detailed Role Serializer including full nested list of granted permissions.
    """
    permissions = serializers.SerializerMethodField()

    class Meta(RoleSerializer.Meta):
        fields = RoleSerializer.Meta.fields + ["permissions"]

    # Endpoint Permissions
    @extend_schema_field(PermissionSerializer(many=True))
    def get_permissions(self, obj):
        permissions = Permission.objects.filter(
            permission_roles__role=obj,
            is_active=True
        )
        return PermissionSerializer(permissions, many=True).data


# Role Permission Assign Serializer
class RolePermissionAssignSerializer(serializers.Serializer):
    """
    Payload for bulk assigning permissions to a role.
    """
    permission_codes = serializers.ListField(
        child=serializers.CharField(),
        required=True,
        help_text="List of permission codes to grant to this role."
    )


# User Role Assignment Serializer
class UserRoleAssignmentSerializer(serializers.ModelSerializer):
    """
    Serializer for active and historical user role assignments.
    """
    role_code = serializers.CharField(source="role.code", read_only=True)
    role_name = serializers.CharField(source="role.name", read_only=True)
    user_email = serializers.EmailField(source="user.email", read_only=True)
    assigned_by_email = serializers.EmailField(source="assigned_by.email", read_only=True)

    class Meta:
        model = UserRoleAssignment
        fields = [
            "id",
            "user",
            "user_email",
            "role",
            "role_code",
            "role_name",
            "is_active",
            "assigned_at",
            "assigned_by",
            "assigned_by_email",
            "expires_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "user_email",
            "role_code",
            "role_name",
            "assigned_at",
            "assigned_by_email",
            "created_at",
            "updated_at",
        ]


# User Role Assign Input Serializer
class UserRoleAssignInputSerializer(serializers.Serializer):
    """
    Input serializer for assigning a role to a user.
    """
    role_code = serializers.CharField(
        required=True,
        help_text="Machine-readable code of the role to assign."
    )
    expires_at = serializers.DateTimeField(
        required=False,
        allow_null=True,
        help_text="Optional expiry date for temporary access."
    )


# My Effective Permissions Serializer
class MyEffectivePermissionsSerializer(serializers.Serializer):
    """
    Response schema for current user's aggregated permissions and active roles.
    """
    is_superuser = serializers.BooleanField()
    roles = serializers.ListField(child=serializers.DictField())
    permissions = serializers.ListField(child=serializers.CharField())
