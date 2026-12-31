"""URL routing for Customer Cart endpoints (/api/v1/cart/)."""

from django.urls import path
from drf_spectacular.utils import extend_schema, extend_schema_view

from cart import views

from cart.views import CartMergeView, CartClearView, CartItemDetailView, CartItemsView, CartView

app_name = "cart"

# Separate operation IDs preserve the original /wishlist/ OpenAPI contract.
@extend_schema_view(get=extend_schema(operation_id="v1_cart_wishlist_retrieve"))
class WishlistAlias(views.WishlistView):
    pass


# Wishlist Add Alias
@extend_schema_view(post=extend_schema(operation_id="v1_cart_wishlist_add"))
class WishlistAddAlias(views.WishlistItemsView):
    pass


# Wishlist Delete Alias
@extend_schema_view(delete=extend_schema(operation_id="v1_cart_wishlist_delete"))
class WishlistDeleteAlias(views.WishlistItemDetailView):
    pass


# Wishlist Move Alias
@extend_schema_view(post=extend_schema(operation_id="v1_cart_wishlist_move"))
class WishlistMoveAlias(views.WishlistMoveToCartView):
    pass


# Cart URL Routes
urlpatterns = [
    path("merge/", CartMergeView.as_view(), name="cart-merge"),
    path("wishlist/", WishlistAlias.as_view()),
    path("wishlist/items/", WishlistAddAlias.as_view()),
    path("wishlist/items/<uuid:item_id>/", WishlistDeleteAlias.as_view()),
    path("wishlist/items/<uuid:item_id>/move-to-cart/", WishlistMoveAlias.as_view()),
    path("", CartView.as_view(), name="cart-detail"),
    path("items/", CartItemsView.as_view(), name="cart-item-add"),
    path(
        "items/<uuid:item_id>/",
        CartItemDetailView.as_view(),
        name="cart-item-detail",
    ),
    path("clear/", CartClearView.as_view(), name="cart-clear"),
]
