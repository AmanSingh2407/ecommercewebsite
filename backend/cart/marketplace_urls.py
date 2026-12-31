"""URL routing for feature-gated Marketplace Cart & Wishlist REST APIs (MV-1F.9B)."""

from django.urls import path

from .marketplace_views import (
    MarketplaceCartClearView,
    MarketplaceCartItemDetailView,
    MarketplaceCartItemsAddView,
    MarketplaceCartMergeView,
    MarketplaceCartSummaryView,
    MarketplaceCartValidateView,
    MarketplaceWishlistItemDetailView,
    MarketplaceWishlistItemsAddView,
    MarketplaceWishlistMoveToCartView,
    MarketplaceWishlistView,
)

marketplace_cart_urlpatterns = [
    path("", MarketplaceCartSummaryView.as_view(), name="marketplace-cart-summary"),
    path("items/", MarketplaceCartItemsAddView.as_view(), name="marketplace-cart-item-add"),
    path("items/<uuid:item_id>/", MarketplaceCartItemDetailView.as_view(), name="marketplace-cart-item-detail"),
    path("clear/", MarketplaceCartClearView.as_view(), name="marketplace-cart-clear"),
    path("validate/", MarketplaceCartValidateView.as_view(), name="marketplace-cart-validate"),
    path("merge/", MarketplaceCartMergeView.as_view(), name="marketplace-cart-merge"),
]

marketplace_wishlist_urlpatterns = [
    path("", MarketplaceWishlistView.as_view(), name="marketplace-wishlist-summary"),
    path("items/", MarketplaceWishlistItemsAddView.as_view(), name="marketplace-wishlist-item-add"),
    path("items/<uuid:item_id>/", MarketplaceWishlistItemDetailView.as_view(), name="marketplace-wishlist-item-detail"),
    path("items/<uuid:item_id>/move-to-cart/", MarketplaceWishlistMoveToCartView.as_view(), name="marketplace-wishlist-move-to-cart"),
]
