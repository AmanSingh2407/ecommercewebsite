
from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import generics
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.exceptions import PermissionDenied

try:
    from accounts.models import Membership
except ImportError:
    Membership = None

from .models import Tenant, Domain, StoreSettings
from .serializers import (
    TenantSerializer,
    TenantCreateSerializer,
    DomainSerializer,
    StoreSettingsSerializer,
)

User = get_user_model()


# --------------------------------------------------
# 1. Platform Super Admin Permission
# --------------------------------------------------

# Is Platform Super Admin
class IsPlatformSuperAdmin(BasePermission):

    message = "Only platform administrators can perform this action."

    # Permission Check
    def has_permission(self, request, view):

        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_active
            and request.user.is_superuser
        )


# --------------------------------------------------
# 2. Tenant List and Create
# --------------------------------------------------

# Tenant List Create Endpoint
class TenantListCreateView(generics.ListCreateAPIView):

    permission_classes = [
        IsAuthenticated,
        IsPlatformSuperAdmin,
    ]

    queryset = Tenant.objects.all().order_by("-created_at")

    # Select Serializer
    def get_serializer_class(self):

        if self.request.method == "POST":
            return TenantCreateSerializer

        return TenantSerializer

    # Create Record
    @transaction.atomic
    def perform_create(self, serializer):

        tenant = serializer.save()

        StoreSettings.objects.get_or_create(
            tenant=tenant
        )


# --------------------------------------------------
# 3. Tenant Retrieve and Update
# --------------------------------------------------

# Tenant Detail Endpoint
class TenantDetailView(generics.RetrieveUpdateAPIView):

    serializer_class = TenantSerializer

    permission_classes = [
        IsAuthenticated,
        IsPlatformSuperAdmin,
    ]

    queryset = Tenant.objects.all()


# --------------------------------------------------
# 4. Tenant Domain List and Create
# --------------------------------------------------

# Domain List Create Endpoint
class DomainListCreateView(generics.ListCreateAPIView):

    serializer_class = DomainSerializer

    permission_classes = [
        IsAuthenticated,
        IsPlatformSuperAdmin,
    ]

    def get_tenant(self):

        return get_object_or_404(
            Tenant,
            pk=self.kwargs["tenant_id"]
        )

    # Filter Queryset
    def get_queryset(self):

        tenant = self.get_tenant()

        return Domain.objects.filter(
            tenant=tenant
        ).order_by("-is_primary", "domain")

    def get_serializer_context(self):

        context = super().get_serializer_context()
        context["tenant"] = self.get_tenant()

        return context


# --------------------------------------------------
# 5. Domain Retrieve, Update and Delete
# --------------------------------------------------

# Domain Detail Endpoint
class DomainDetailView(generics.RetrieveUpdateDestroyAPIView):

    serializer_class = DomainSerializer

    permission_classes = [
        IsAuthenticated,
        IsPlatformSuperAdmin,
    ]

    # Filter Queryset
    def get_queryset(self):

        return Domain.objects.filter(
            tenant_id=self.kwargs["tenant_id"]
        )

    def get_serializer_context(self):

        context = super().get_serializer_context()
        context["tenant"] = get_object_or_404(
            Tenant,
            pk=self.kwargs["tenant_id"]
        )

        return context


# --------------------------------------------------
# 6. Store Settings Retrieve and Update
# --------------------------------------------------

# Store Settings Detail Endpoint
class StoreSettingsDetailView(generics.RetrieveUpdateAPIView):

    serializer_class = StoreSettingsSerializer

    permission_classes = [IsAuthenticated]

    def get_tenant(self):

        tenant_id = self.kwargs["tenant_id"]

        if self.request.user.is_superuser:
            return get_object_or_404(
                Tenant,
                pk=tenant_id
            )

        tenant = getattr(
            self.request,
            "tenant",
            None
        )

        if tenant is None or str(tenant.pk) != str(tenant_id):
            raise PermissionDenied(
                "You cannot access another store's settings."
            )

        if tenant.status != Tenant.Status.ACTIVE:
            raise PermissionDenied(
                "This store is inactive."
            )

        if Membership is not None:
            membership = Membership.objects.filter(
                user=self.request.user,
                tenant=tenant,
                role=getattr(User, "Role", None) and User.Role.STORE_OWNER or "store_owner",
                is_active=True
            ).first()

            if not membership:
                raise PermissionDenied(
                    "Only the store owner can manage store settings."
                )
        elif not (self.request.user.is_staff or self.request.user.is_superuser):
            raise PermissionDenied(
                "Only the store owner can manage store settings."
            )

        return tenant

    # Fetch Target Record
    def get_object(self):

        tenant = self.get_tenant()

        settings, created = StoreSettings.objects.get_or_create(
            tenant=tenant
        )

        return settings
