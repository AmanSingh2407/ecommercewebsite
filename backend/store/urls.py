from django.urls import path
from .views import (
    StoreProfileView,
    StoreConfigView,
    StorePublicView,
)

app_name = "store"

# Store URL Routes
urlpatterns = [
    # Store Identity & Branding
    path("profile/", StoreProfileView.as_view(), name="store-profile"),

    # Store Business Settings & Feature Modules (Admin)
    path("config/", StoreConfigView.as_view(), name="store-config"),

    # Public Storefront Bootstrap Endpoint
    path("public/", StorePublicView.as_view(), name="store-public"),
]
