from django.urls import path
from .views import (
    RoleListCreateView,
    RoleDetailView,
    PermissionListView,
    RolePermissionAssignView,
    UserRoleListView,
    UserRoleAssignView,
    UserRoleRemoveView,
    MyPermissionsView,
)

app_name = "authorization"

# Authorization URL Routes
urlpatterns = [
    # Self: Current User's Effective Roles & Permissions
    path("me/permissions/", MyPermissionsView.as_view(), name="my-permissions"),

    # Role Management
    path("roles/", RoleListCreateView.as_view(), name="role-list-create"),
    path("roles/<uuid:pk>/", RoleDetailView.as_view(), name="role-detail"),
    path("roles/<uuid:role_id>/permissions/", RolePermissionAssignView.as_view(), name="role-permission-assign"),

    # Granular Permissions Catalog
    path("permissions/", PermissionListView.as_view(), name="permission-list"),

    # User Role Assignments
    path("users/<int:user_id>/roles/", UserRoleListView.as_view(), name="user-role-list"),
    path("users/<int:user_id>/roles/assign/", UserRoleAssignView.as_view(), name="user-role-assign"),
    path("users/<int:user_id>/roles/<uuid:role_id>/", UserRoleRemoveView.as_view(), name="user-role-remove"),
]
