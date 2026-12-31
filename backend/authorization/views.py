from django.db import transaction
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError, PermissionDenied as DjangoPermissionDenied
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, OpenApiResponse
from rest_framework import generics, permissions, status
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Role, Permission, UserRoleAssignment
from .serializers import (
    RoleSerializer,
    RoleDetailSerializer,
    PermissionSerializer,
    RolePermissionAssignSerializer,
    UserRoleAssignmentSerializer,
    UserRoleAssignInputSerializer,
    MyEffectivePermissionsSerializer,
)
from .services import (
    locked_custom_role, replace_role_permissions,
    get_user_roles,
    get_user_permissions,
    assign_role_to_user,
    remove_role_from_user,
    has_permission,
)

User = get_user_model()


#Role List & Create View
@extend_schema(tags=["Authorization - Roles"])
class RoleListCreateView(generics.ListCreateAPIView):
    """
    List all available roles or create a new custom role.
    - Requires 'authorization.role.view' to list.
    - Requires 'authorization.role.create' to create.
    """
    queryset = Role.objects.all().order_by("name")
    serializer_class = RoleSerializer
    permission_classes = [permissions.IsAuthenticated]

    # Select Serializer
    def get_serializer_class(self):
        if self.request.method == "POST":
            return RoleSerializer
        return RoleSerializer

    def check_permissions(self, request):
        super().check_permissions(request)
        if request.method == "POST":
            if not has_permission(request.user, "authorization.role.create", request=request):
                raise PermissionDenied("You do not have permission to create roles.")
        else:
            if not has_permission(request.user, "authorization.role.view", request=request):
                raise PermissionDenied("You do not have permission to view roles.")


#  Role Detail, Update & Delete View
@extend_schema(tags=["Authorization - Roles"])
class RoleDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieve, update, or delete a role.
    System roles cannot be deleted or have their unique code altered.
    """
    queryset = Role.objects.all()
    serializer_class = RoleDetailSerializer
    permission_classes = [permissions.IsAuthenticated]

    def check_permissions(self, request):
        super().check_permissions(request)
        if request.method in ["PUT", "PATCH"]:
            if not has_permission(request.user, "authorization.role.update", request=request):
                raise PermissionDenied("You do not have permission to update roles.")
        elif request.method == "DELETE":
            if not has_permission(request.user, "authorization.role.delete", request=request):
                raise PermissionDenied("You do not have permission to delete roles.")
        else:
            if not has_permission(request.user, "authorization.role.view", request=request):
                raise PermissionDenied("You do not have permission to view roles.")

    # Update Operation
    @transaction.atomic
    def update(self, request, *args, **kwargs):
        try:
            _, role = locked_custom_role(request.user, self.get_object().pk, "authorization.role.update")
            serializer = self.get_serializer(role, data=request.data, partial=kwargs.get("partial", False))
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc

    # Delete Record
    @transaction.atomic
    def perform_destroy(self, instance):
        try:
            _, role = locked_custom_role(self.request.user, instance.pk, "authorization.role.delete")
            role.delete()
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc


#Permission List View
@extend_schema(tags=["Authorization - Permissions"])
class PermissionListView(generics.ListAPIView):
    """
    List all granular system permissions.
    Supports filtering by module via query parameter `?module=catalog`.
    """
    serializer_class = PermissionSerializer
    permission_classes = [permissions.IsAuthenticated]

    # Filter Queryset
    def get_queryset(self):
        if not has_permission(self.request.user, "authorization.permission.view", request=self.request):
            raise PermissionDenied("You do not have permission to view system permissions.")

        queryset = Permission.objects.filter(is_active=True).order_by("module", "action", "code")
        module = self.request.query_params.get("module")
        if module:
            queryset = queryset.filter(module__iexact=module.strip())
        return queryset


# Role Permission Assignment View
@extend_schema(
    tags=["Authorization - Roles"],
    request=RolePermissionAssignSerializer,
    responses={200: RoleDetailSerializer}
)
# Role Permission Assign Endpoint
class RolePermissionAssignView(APIView):
    """
    Synchronizes permissions assigned to a specific role.
    Replaces existing role permissions with the provided list of permission codes.
    """
    permission_classes = [permissions.IsAuthenticated]

    # POST Handler
    def post(self, request, role_id):
        if not has_permission(request.user, "authorization.role.manage_permissions", request=request):
            raise PermissionDenied("You do not have permission to modify role permissions.")

        role = get_object_or_404(Role, pk=role_id)

        serializer = RolePermissionAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        codes = serializer.validated_data["permission_codes"]
        try:
            role = replace_role_permissions(request.user, role.pk, codes)
        except DjangoValidationError as exc:
            raise ValidationError(exc.messages) from exc

        return Response(RoleDetailSerializer(role).data, status=status.HTTP_200_OK)


# User Role List View
@extend_schema(tags=["Authorization - User Roles"])
class UserRoleListView(generics.ListAPIView):
    """
    List all role assignments for a specific user.
    """
    serializer_class = UserRoleAssignmentSerializer
    permission_classes = [permissions.IsAuthenticated]

    # Filter Queryset
    def get_queryset(self):
        if not has_permission(self.request.user, "authorization.user_role.view", request=self.request):
            raise PermissionDenied("You do not have permission to view user role assignments.")

        user_id = self.kwargs["user_id"]
        target_user = get_object_or_404(User, pk=user_id)
        return UserRoleAssignment.objects.filter(user=target_user).select_related("role", "assigned_by", "user")


# User Role Assignment View
@extend_schema(
    tags=["Authorization - User Roles"],
    request=UserRoleAssignInputSerializer,
    responses={201: UserRoleAssignmentSerializer}
)
# User Role Assign Endpoint
class UserRoleAssignView(APIView):
    """
    Assigns a dynamic role to a user.
    Enforces security rules (e.g. Store Owner assignment protection).
    """
    permission_classes = [permissions.IsAuthenticated]

    # POST Handler
    def post(self, request, user_id):
        if not has_permission(request.user, "authorization.user_role.assign", request=request):
            raise PermissionDenied("You do not have permission to assign roles.")

        target_user = get_object_or_404(User, pk=user_id)

        serializer = UserRoleAssignInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        role_code = serializer.validated_data["role_code"].strip().lower()
        expires_at = serializer.validated_data.get("expires_at")

        role = get_object_or_404(Role, code=role_code, is_active=True)

        try:
            assignment = assign_role_to_user(
                user=target_user,
                role=role,
                assigned_by=request.user,
                expires_at=expires_at,
            )
        except DjangoValidationError as exc:
            raise ValidationError(str(exc.message if hasattr(exc, "message") else exc))
        except DjangoPermissionDenied as exc:
            raise PermissionDenied(str(exc))

        return Response(
            UserRoleAssignmentSerializer(assignment).data,
            status=status.HTTP_201_CREATED
        )


# User Role Removal View
@extend_schema(
    tags=["Authorization - User Roles"],
    methods=["DELETE"],
    responses={200: OpenApiResponse(description="Role revoked successfully.")}
)
# User Role Remove Endpoint
class UserRoleRemoveView(APIView):
    """
    Revokes/deactivates a role from a user.
    Protects against removing the last active Store Owner.
    """
    permission_classes = [permissions.IsAuthenticated]

    # Delete Enforcement
    def delete(self, request, user_id, role_id):
        if not has_permission(request.user, "authorization.user_role.remove", request=request):
            raise PermissionDenied("You do not have permission to revoke roles.")

        target_user = get_object_or_404(User, pk=user_id)
        role = get_object_or_404(Role, pk=role_id)

        try:
            success = remove_role_from_user(
                user=target_user,
                role=role,
                removed_by=request.user,
            )
        except DjangoValidationError as exc:
            raise ValidationError(str(exc.message if hasattr(exc, "message") else exc))
        except DjangoPermissionDenied as exc:
            raise PermissionDenied(str(exc))

        if not success:
            return Response(
                {"detail": "User was not actively assigned this role."},
                status=status.HTTP_404_NOT_FOUND
            )

        return Response(
            {"message": f"Role '{role.name}' revoked successfully."},
            status=status.HTTP_200_OK
        )


# Current User's Effective Permissions View
@extend_schema(
    tags=["Authorization - Self"],
    responses={200: MyEffectivePermissionsSerializer}
)
# My Permissions Endpoint
class MyPermissionsView(APIView):
    """
    Returns the currently authenticated user's active roles and aggregated permissions.
    Used by frontend clients to adapt UI buttons and navigation dynamically.
    """
    permission_classes = [permissions.IsAuthenticated]

    # GET Handler
    def get(self, request):
        user = request.user
        roles = get_user_roles(user)
        effective_perms = get_user_permissions(user, request=request)

        data = {
            "is_superuser": getattr(user, "is_superuser", False),
            "roles": [
                {"name": r.name, "code": r.code, "is_system_role": r.is_system_role}
                for r in roles
            ],
            "permissions": sorted(list(effective_perms)),
        }
        return Response(data, status=status.HTTP_200_OK)
