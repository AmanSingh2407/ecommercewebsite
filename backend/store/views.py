from authorization.permissions import HasDynamicPermission
from drf_spectacular.utils import extend_schema, OpenApiResponse
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import StoreProfile, StoreConfig
from .serializers import (
    StoreProfileSerializer,
    StoreProfilePublicSerializer,
    StoreConfigSerializer,
    StoreConfigPublicSerializer,
    StorePublicBootstrapSerializer,
)


# Is Store Admin
class IsStoreAdmin(permissions.BasePermission):
    """
    Allows access only to authenticated store administrators or staff members.
    Works independently of specific role IDs or tenant models.
    """
    message = "Only store administrators and staff can perform this action."

    # Permission Check
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_active
            and (request.user.is_staff or request.user.is_superuser)
        )


# Store Profile View (Retrieve / Update)
@extend_schema(tags=["Store Profile"])
class StoreProfileView(generics.RetrieveUpdateAPIView):
    """
    Retrieve or update the store's public profile and branding details.
    - GET: Open to all clients (returns store identity and branding).
    - PUT / PATCH: Restricted to store administrators.
    """
    serializer_class = StoreProfileSerializer

    # Endpoint Permissions
    def get_permissions(self):
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated(), IsStoreAdmin(), HasDynamicPermission("store.profile.update")]

    # Fetch Target Record
    def get_object(self):
        return StoreProfile.get_solo()


# Store Configuration View (Retrieve / Update)
@extend_schema(tags=["Store Configuration"])
class StoreConfigView(generics.RetrieveUpdateAPIView):
    """
    Retrieve or update the store's core business settings, tax rules, and vendor mode.
    - Restricted to store administrators and staff.
    """
    serializer_class = StoreConfigSerializer
    # Endpoint Permissions
    def get_permissions(self):
        action = "view" if self.request.method in permissions.SAFE_METHODS else "update"
        return [permissions.IsAuthenticated(), IsStoreAdmin(), HasDynamicPermission(f"store.config.{action}")]

    # Fetch Target Record
    def get_object(self):
        return StoreConfig.get_solo()


# Store Public Bootstrap View
@extend_schema(
    tags=["Store Public"],
    responses={
        200: OpenApiResponse(
            response=StorePublicBootstrapSerializer,
            description="Combined store profile and public configuration for frontend bootstrap."
        )
    }
)
# Store Public Endpoint
class StorePublicView(APIView):
    """
    Public storefront endpoint that returns combined store identity,
    active currency, timezone, theme, and maintenance status in a single request.
    """
    permission_classes = [permissions.AllowAny]

    # GET Handler
    def get(self, request):
        profile = StoreProfile.get_solo()
        config = StoreConfig.get_solo()

        data = {
            "profile": StoreProfilePublicSerializer(profile).data,
            "config": StoreConfigPublicSerializer(config).data,
        }
        return Response(data, status=status.HTTP_200_OK)
