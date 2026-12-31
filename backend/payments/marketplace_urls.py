"""URL routing for Marketplace Payment REST APIs (MV-1F.12C)."""

from django.urls import path

from .marketplace_views import (
    AdminMarketplacePaymentAttemptsView,
    AdminMarketplacePaymentDetailView,
    AdminMarketplacePaymentListView,
    AdminMarketplacePaymentReconcileView,
    CustomerMarketplaceCODAuthorizeView,
    CustomerMarketplacePaymentDetailView,
    CustomerMarketplacePaymentInitiateView,
    CustomerMarketplacePaymentVerifyView,
)

customer_marketplace_payment_urlpatterns = [
    path("initiate/", CustomerMarketplacePaymentInitiateView.as_view(), name="mkt-payments-initiate"),
    path("<uuid:order_id>/", CustomerMarketplacePaymentDetailView.as_view(), name="mkt-payments-detail"),
    path("<uuid:order_id>/verify/", CustomerMarketplacePaymentVerifyView.as_view(), name="mkt-payments-verify"),
    path("<uuid:order_id>/cod-authorize/", CustomerMarketplaceCODAuthorizeView.as_view(), name="mkt-payments-cod-authorize"),
]

admin_marketplace_payment_urlpatterns = [
    path("", AdminMarketplacePaymentListView.as_view(), name="admin-mkt-payments-list"),
    path("<uuid:payment_id>/", AdminMarketplacePaymentDetailView.as_view(), name="admin-mkt-payments-detail"),
    path("<uuid:payment_id>/attempts/", AdminMarketplacePaymentAttemptsView.as_view(), name="admin-mkt-payments-attempts"),
    path("<uuid:payment_id>/reconcile/", AdminMarketplacePaymentReconcileView.as_view(), name="admin-mkt-payments-reconcile"),
]
