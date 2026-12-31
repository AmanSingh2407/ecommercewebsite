"""URL routing for feature-gated Marketplace Checkout REST APIs (MV-1F.10B)."""

from django.urls import path

from .marketplace_views import (
    MarketplaceCheckoutInitView,
    MarketplaceCheckoutPreviewView,
    MarketplaceCheckoutReserveView,
    MarketplaceCheckoutSessionCancelView,
    MarketplaceCheckoutSessionDetailView,
    MarketplaceCheckoutSessionListView,
)

marketplace_checkout_urlpatterns = [
    path("", MarketplaceCheckoutInitView.as_view(), name="marketplace-checkout-init"),
    path("preview/", MarketplaceCheckoutPreviewView.as_view(), name="marketplace-checkout-preview"),
    path("reserve/", MarketplaceCheckoutReserveView.as_view(), name="marketplace-checkout-reserve"),
    path("sessions/", MarketplaceCheckoutSessionListView.as_view(), name="marketplace-checkout-sessions"),
    path(
        "sessions/<uuid:session_id>/",
        MarketplaceCheckoutSessionDetailView.as_view(),
        name="marketplace-checkout-session-detail",
    ),
    path(
        "sessions/<uuid:session_id>/cancel/",
        MarketplaceCheckoutSessionCancelView.as_view(),
        name="marketplace-checkout-session-cancel",
    ),
]
