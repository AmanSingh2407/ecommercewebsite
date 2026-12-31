"""URL routing for Vendor Offers, Offer Pricing, Admin Moderation, and Marketplace Catalog."""

from django.urls import path

from .offer_views import (
    AdminOfferApproveView,
    AdminOfferDetailView,
    AdminOfferHistoryView,
    AdminOfferListView,
    AdminOfferRejectView,
    AdminOfferSuspendView,
    AdminOfferUnsuspendView,
    AdminPendingOfferQueueView,
    MarketplaceOfferSelectView,
    MarketplaceProductDetailView,
    MarketplaceProductListView,
    MarketplaceProductOffersView,
    VendorMasterDetailView,
    VendorMasterSearchView,
    VendorMasterVariantsView,
    VendorOfferBulkTiersView,
    VendorOfferDeactivateView,
    VendorOfferDetailView,
    VendorOfferHistoryView,
    VendorOfferListCreateView,
    VendorOfferPriceActivateView,
    VendorOfferPriceDeactivateView,
    VendorOfferPriceDetailView,
    VendorOfferPriceHistoryView,
    VendorOfferPriceListCreateView,
    VendorOfferReactivateView,
    VendorOfferResubmitView,
    VendorOfferSubmitView,
    VendorOfferWithdrawView,
)

vendor_offer_urlpatterns = [
    path("masters/", VendorMasterSearchView.as_view(), name="vendor-offer-masters"),
    path("masters/<uuid:product_id>/", VendorMasterDetailView.as_view(), name="vendor-offer-master-detail"),
    path("masters/<uuid:product_id>/variants/", VendorMasterVariantsView.as_view(), name="vendor-offer-master-variants"),
    path("", VendorOfferListCreateView.as_view(), name="vendor-offer-list-create"),
    path("<uuid:offer_id>/", VendorOfferDetailView.as_view(), name="vendor-offer-detail"),
    path("<uuid:offer_id>/submit/", VendorOfferSubmitView.as_view(), name="vendor-offer-submit"),
    path("<uuid:offer_id>/resubmit/", VendorOfferResubmitView.as_view(), name="vendor-offer-resubmit"),
    path("<uuid:offer_id>/withdraw/", VendorOfferWithdrawView.as_view(), name="vendor-offer-withdraw"),
    path("<uuid:offer_id>/deactivate/", VendorOfferDeactivateView.as_view(), name="vendor-offer-deactivate"),
    path("<uuid:offer_id>/reactivate/", VendorOfferReactivateView.as_view(), name="vendor-offer-reactivate"),
    path("<uuid:offer_id>/history/", VendorOfferHistoryView.as_view(), name="vendor-offer-history"),
    path("<uuid:offer_id>/prices/", VendorOfferPriceListCreateView.as_view(), name="vendor-offer-price-list-create"),
    path("<uuid:offer_id>/prices/<uuid:price_id>/", VendorOfferPriceDetailView.as_view(), name="vendor-offer-price-detail"),
    path("<uuid:offer_id>/prices/<uuid:price_id>/activate/", VendorOfferPriceActivateView.as_view(), name="vendor-offer-price-activate"),
    path("<uuid:offer_id>/prices/<uuid:price_id>/deactivate/", VendorOfferPriceDeactivateView.as_view(), name="vendor-offer-price-deactivate"),
    path("<uuid:offer_id>/prices/<uuid:price_id>/bulk-tiers/", VendorOfferBulkTiersView.as_view(), name="vendor-offer-bulk-tiers"),
    path("<uuid:offer_id>/price-history/", VendorOfferPriceHistoryView.as_view(), name="vendor-offer-price-history"),
]

admin_offer_urlpatterns = [
    path("", AdminOfferListView.as_view(), name="admin-offer-list"),
    path("pending/", AdminPendingOfferQueueView.as_view(), name="admin-offer-pending"),
    path("<uuid:offer_id>/", AdminOfferDetailView.as_view(), name="admin-offer-detail"),
    path("<uuid:offer_id>/history/", AdminOfferHistoryView.as_view(), name="admin-offer-history"),
    path("<uuid:offer_id>/approve/", AdminOfferApproveView.as_view(), name="admin-offer-approve"),
    path("<uuid:offer_id>/reject/", AdminOfferRejectView.as_view(), name="admin-offer-reject"),
    path("<uuid:offer_id>/suspend/", AdminOfferSuspendView.as_view(), name="admin-offer-suspend"),
    path("<uuid:offer_id>/unsuspend/", AdminOfferUnsuspendView.as_view(), name="admin-offer-unsuspend"),
]

marketplace_urlpatterns = [
    path("products/", MarketplaceProductListView.as_view(), name="marketplace-product-list"),
    path("products/<uuid:product_id>/", MarketplaceProductDetailView.as_view(), name="marketplace-product-detail"),
    path("products/<uuid:product_id>/offers/", MarketplaceProductOffersView.as_view(), name="marketplace-product-offers"),
    path("offers/select/", MarketplaceOfferSelectView.as_view(), name="marketplace-offer-select"),
]
