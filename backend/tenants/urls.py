from django.urls import path

from .views import (
    TenantListCreateView,
    TenantDetailView,
    DomainListCreateView,
    DomainDetailView,
    StoreSettingsDetailView,
)

# Tenants URL Routes
urlpatterns = [

    # Tenant Management
    path("", TenantListCreateView.as_view(), name="tenant-list-create"),
    path("<uuid:pk>/", TenantDetailView.as_view(), name="tenant-detail"),

    # Domain Management
    path(
        "<uuid:tenant_id>/domains/",
        DomainListCreateView.as_view(),
        name="domain-list-create"
    ),
    path(
        "<uuid:tenant_id>/domains/<int:pk>/",
        DomainDetailView.as_view(),
        name="domain-detail"
    ),

    # Store Settings
    path(
        "<uuid:tenant_id>/settings/",
        StoreSettingsDetailView.as_view(),
        name="store-settings"
    ),
]
