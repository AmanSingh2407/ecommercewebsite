"""URL routing for Customer Wishlist endpoints (/api/v1/wishlist/)."""

from django.urls import path

from cart.views import (
    WishlistItemDetailView,
    WishlistItemsView,
    WishlistMoveToCartView,
    WishlistView,
)

app_name = "wishlist"

# Cart URL Routes
urlpatterns = [
    path("", WishlistView.as_view(), name="wishlist-detail"),
    path("items/", WishlistItemsView.as_view(), name="wishlist-item-add"),
    path(
        "items/<uuid:item_id>/",
        WishlistItemDetailView.as_view(),
        name="wishlist-item-detail",
    ),
    path(
        "items/<uuid:item_id>/move-to-cart/",
        WishlistMoveToCartView.as_view(),
        name="wishlist-item-move-to-cart",
    ),
]
