"""Thin DRF views for feature-gated Marketplace Cart & Wishlist REST APIs (MV-1F.9B).

Reuses ``ShoppingCartView``, ``CartBaseAPIView``, ``MergeThrottle``,
``X-Cart-Token`` guest transport, and ``cart.marketplace_services``.
Disabled by default (404) until both ``MARKETPLACE_PUBLIC_CATALOG_ENABLED`` and
``MARKETPLACE_CART_ENABLED`` are explicitly enabled.
"""

from __future__ import annotations

from uuid import UUID

from django.conf import settings
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from cart import marketplace_services as mkt
from cart import services
from cart.marketplace_serializers import (
    AddOfferToCartSerializer,
    AddToMarketplaceWishlistSerializer,
    EmptyMarketplaceCartActionSerializer,
    MarketplaceCartSummarySerializer,
    MarketplaceGuestMergeResponseSerializer,
    MarketplaceWishlistResponseSerializer,
    MoveMarketplaceWishlistResponseSerializer,
    MoveMarketplaceWishlistToCartSerializer,
    UpdateMarketplaceCartItemSerializer,
    UpdateWishlistPreferredOfferSerializer,
)
from cart.permissions import IsActiveCustomer
from cart.serializers import CartErrorResponseSerializer
from cart.views import (
    CartBaseAPIView,
    MergeThrottle,
    ShoppingCartView,
    _GUEST_HEADER,
    _format_cart_error_payload,
)

_ERR_400 = OpenApiResponse(response=CartErrorResponseSerializer, description="Invalid input or unavailable offer.")
_ERR_401 = OpenApiResponse(response=CartErrorResponseSerializer, description="Authentication required.")
_ERR_403 = OpenApiResponse(response=CartErrorResponseSerializer, description="Inactive or forbidden account.")
_ERR_404 = OpenApiResponse(response=CartErrorResponseSerializer, description="Feature disabled or item not found.")
_ERR_409 = OpenApiResponse(response=CartErrorResponseSerializer, description="Mixed scope, stock, or capacity conflict.")
_ITEM_ID = OpenApiParameter("item_id", OpenApiTypes.UUID, OpenApiParameter.PATH, required=True)


# Feature Disabled Response
def _feature_disabled_response() -> Response | None:
    if not (
        getattr(settings, "MARKETPLACE_PUBLIC_CATALOG_ENABLED", False)
        and getattr(settings, "MARKETPLACE_CART_ENABLED", False)
    ):
        return Response(
            {"error_code": "marketplace_cart_disabled", "detail": "Marketplace cart is not enabled."},
            status=status.HTTP_404_NOT_FOUND,
        )
    return None


# Marketplace Cart Base Mixin
class _MarketplaceCartBaseMixin:
    def handle_exception(self, exc):
        if isinstance(exc, services.CartValidationError) and getattr(exc, "error_code", None) in (
            "mixed_cart_scope",
            "unavailable_items",
        ):
            return Response(_format_cart_error_payload(exc), status=status.HTTP_409_CONFLICT)
        return super().handle_exception(exc)


# Marketplace Cart Endpoint
class _MarketplaceCartView(_MarketplaceCartBaseMixin, ShoppingCartView):
    pass


# Marketplace Wishlist Endpoint
class _MarketplaceWishlistView(_MarketplaceCartBaseMixin, CartBaseAPIView):
    permission_classes = [IsAuthenticated, IsActiveCustomer]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


# ---------------------------------------------------------------------------
# Marketplace Cart Endpoints (/api/v1/cart/marketplace/...)
# ---------------------------------------------------------------------------


# Marketplace Cart Summary Endpoint
class MarketplaceCartSummaryView(_MarketplaceCartView):
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="marketplace_cart_retrieve",
        tags=["Marketplace Cart"],
        summary="Retrieve vendor-grouped marketplace cart summary",
        description="Read-only live recomputation. Does not reserve stock or update reference prices.",
        parameters=[_GUEST_HEADER],
        responses={200: MarketplaceCartSummarySerializer, 401: _ERR_401, 403: _ERR_403, 404: _ERR_404, 409: _ERR_409},
    )
    # GET Handler
    def get(self, request):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        summary = mkt.get_marketplace_cart_summary(**self.owner(request))
        return self._serialize_payload(MarketplaceCartSummarySerializer, summary, request)


# Marketplace Cart Items Add Endpoint
class MarketplaceCartItemsAddView(_MarketplaceCartView):
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="marketplace_cart_items_add",
        tags=["Marketplace Cart"],
        summary="Add an exact VendorOffer to the marketplace cart",
        description="Merges quantity if the same offer already exists. Issues X-Cart-Token on first guest add.",
        parameters=[_GUEST_HEADER],
        request=AddOfferToCartSerializer,
        responses={200: MarketplaceCartSummarySerializer, 201: MarketplaceCartSummarySerializer, 400: _ERR_400, 404: _ERR_404, 409: _ERR_409},
    )
    # POST Handler
    def post(self, request):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        serializer = AddOfferToCartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        summary = mkt.add_offer_to_cart(
            **self.owner(request),
            offer_id=serializer.validated_data["offer_id"],
            quantity=serializer.validated_data.get("quantity", 1),
        )
        issued = summary.pop("_issued_token", None)
        response = self._serialize_payload(
            MarketplaceCartSummarySerializer,
            summary,
            request,
            status_code=status.HTTP_201_CREATED if issued else status.HTTP_200_OK,
        )
        if issued:
            response["X-Cart-Token"] = issued
        return response


# Marketplace Cart Item Detail Endpoint
class MarketplaceCartItemDetailView(_MarketplaceCartView):
    http_method_names = ["patch", "delete", "options"]

    @extend_schema(
        operation_id="marketplace_cart_items_update",
        tags=["Marketplace Cart"],
        summary="Update quantity on a marketplace cart item",
        parameters=[_GUEST_HEADER, _ITEM_ID],
        request=UpdateMarketplaceCartItemSerializer,
        responses={200: MarketplaceCartSummarySerializer, 400: _ERR_400, 404: _ERR_404, 409: _ERR_409},
    )
    # PATCH Handler
    def patch(self, request, item_id: UUID):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        serializer = UpdateMarketplaceCartItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        summary = mkt.update_marketplace_cart_item_quantity(
            **self.owner(request), item_id=item_id, quantity=serializer.validated_data["quantity"],
        )
        return self._serialize_payload(MarketplaceCartSummarySerializer, summary, request)

    @extend_schema(
        operation_id="marketplace_cart_items_remove",
        tags=["Marketplace Cart"],
        summary="Remove a single marketplace cart item",
        parameters=[_GUEST_HEADER, _ITEM_ID],
        responses={200: MarketplaceCartSummarySerializer, 404: _ERR_404, 409: _ERR_409},
    )
    # Delete Enforcement
    def delete(self, request, item_id: UUID):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        summary = mkt.remove_marketplace_cart_item(**self.owner(request), item_id=item_id)
        return self._serialize_payload(MarketplaceCartSummarySerializer, summary, request)


# Marketplace Cart Clear Endpoint
class MarketplaceCartClearView(_MarketplaceCartView):
    http_method_names = ["delete", "options"]

    @extend_schema(
        operation_id="marketplace_cart_clear",
        tags=["Marketplace Cart"],
        summary="Clear all marketplace items from the current cart",
        parameters=[_GUEST_HEADER],
        responses={200: MarketplaceCartSummarySerializer, 404: _ERR_404, 409: _ERR_409},
    )
    # Delete Enforcement
    def delete(self, request):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        summary = mkt.clear_marketplace_cart(**self.owner(request))
        return self._serialize_payload(MarketplaceCartSummarySerializer, summary, request)


# Marketplace Cart Validate Endpoint
class MarketplaceCartValidateView(_MarketplaceWishlistView):
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="marketplace_cart_validate",
        tags=["Marketplace Cart"],
        summary="Validate current marketplace cart contents (does not reserve stock or start checkout)",
        request=EmptyMarketplaceCartActionSerializer,
        responses={200: MarketplaceCartSummarySerializer, 400: _ERR_400, 401: _ERR_401, 403: _ERR_403, 404: _ERR_404, 409: _ERR_409},
    )
    # POST Handler
    def post(self, request):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        serializer = EmptyMarketplaceCartActionSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        summary = mkt.validate_marketplace_cart(user=request.user)
        return self._serialize_payload(MarketplaceCartSummarySerializer, summary, request)


# Marketplace Cart Merge Endpoint
class MarketplaceCartMergeView(_MarketplaceWishlistView):
    http_method_names = ["post", "options"]

    def get_throttles(self):
        return [*super().get_throttles(), MergeThrottle()]

    @extend_schema(
        operation_id="marketplace_cart_merge",
        tags=["Marketplace Cart"],
        summary="Merge a marketplace guest cart into the authenticated customer cart",
        parameters=[_GUEST_HEADER],
        request=EmptyMarketplaceCartActionSerializer,
        responses={200: MarketplaceGuestMergeResponseSerializer, 400: _ERR_400, 401: _ERR_401, 403: _ERR_403, 404: _ERR_404, 409: _ERR_409},
    )
    # POST Handler
    def post(self, request):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        serializer = EmptyMarketplaceCartActionSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        result = mkt.merge_marketplace_guest_cart(
            user=request.user, guest_token=request.headers.get("X-Cart-Token"),
        )
        return self._serialize_payload(MarketplaceGuestMergeResponseSerializer, result, request)


# ---------------------------------------------------------------------------
# Marketplace Wishlist Endpoints (/api/v1/wishlist/marketplace/...)
# ---------------------------------------------------------------------------


# Marketplace Wishlist Endpoint
class MarketplaceWishlistView(_MarketplaceWishlistView):
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        operation_id="marketplace_wishlist_retrieve",
        tags=["Marketplace Wishlist"],
        summary="Retrieve authenticated customer's marketplace wishlist",
        responses={200: MarketplaceWishlistResponseSerializer, 401: _ERR_401, 403: _ERR_403, 404: _ERR_404},
    )
    # GET Handler
    def get(self, request):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        data = mkt.get_marketplace_wishlist(user=request.user)
        return self._serialize_payload(MarketplaceWishlistResponseSerializer, data, request)


# Marketplace Wishlist Items Add Endpoint
class MarketplaceWishlistItemsAddView(_MarketplaceWishlistView):
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="marketplace_wishlist_items_add",
        tags=["Marketplace Wishlist"],
        summary="Save a master product/variant with optional preferred VendorOffer",
        request=AddToMarketplaceWishlistSerializer,
        responses={200: MarketplaceWishlistResponseSerializer, 400: _ERR_400, 401: _ERR_401, 403: _ERR_403, 404: _ERR_404},
    )
    # POST Handler
    def post(self, request):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        serializer = AddToMarketplaceWishlistSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        data = mkt.add_to_marketplace_wishlist(
            user=request.user,
            product_id=d["product_id"],
            variant_id=d.get("variant_id"),
            preferred_offer_id=d.get("preferred_offer_id"),
        )
        return self._serialize_payload(MarketplaceWishlistResponseSerializer, data, request)


# Marketplace Wishlist Item Detail Endpoint
class MarketplaceWishlistItemDetailView(_MarketplaceWishlistView):
    http_method_names = ["patch", "delete", "options"]

    @extend_schema(
        operation_id="marketplace_wishlist_items_update_preferred",
        tags=["Marketplace Wishlist"],
        summary="Update or clear preferred VendorOffer on a wishlist item",
        parameters=[_ITEM_ID],
        request=UpdateWishlistPreferredOfferSerializer,
        responses={200: MarketplaceWishlistResponseSerializer, 400: _ERR_400, 401: _ERR_401, 403: _ERR_403, 404: _ERR_404},
    )
    # PATCH Handler
    def patch(self, request, item_id: UUID):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        serializer = UpdateWishlistPreferredOfferSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = mkt.update_wishlist_preferred_offer(
            user=request.user,
            item_id=item_id,
            preferred_offer_id=serializer.validated_data["preferred_offer_id"],
        )
        return self._serialize_payload(MarketplaceWishlistResponseSerializer, data, request)

    @extend_schema(
        operation_id="marketplace_wishlist_items_remove",
        tags=["Marketplace Wishlist"],
        summary="Remove an item from the customer's wishlist",
        parameters=[_ITEM_ID],
        responses={200: MarketplaceWishlistResponseSerializer, 401: _ERR_401, 403: _ERR_403, 404: _ERR_404},
    )
    # Delete Enforcement
    def delete(self, request, item_id: UUID):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        data = mkt.remove_marketplace_wishlist_item(user=request.user, item_id=item_id)
        return self._serialize_payload(MarketplaceWishlistResponseSerializer, data, request)


# Marketplace Wishlist Move To Cart Endpoint
class MarketplaceWishlistMoveToCartView(_MarketplaceWishlistView):
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="marketplace_wishlist_items_move_to_cart",
        tags=["Marketplace Wishlist"],
        summary="Atomically move a wishlist item to the marketplace cart",
        parameters=[_ITEM_ID],
        request=MoveMarketplaceWishlistToCartSerializer,
        responses={200: MoveMarketplaceWishlistResponseSerializer, 400: _ERR_400, 401: _ERR_401, 403: _ERR_403, 404: _ERR_404, 409: _ERR_409},
    )
    # POST Handler
    def post(self, request, item_id: UUID):
        disabled = _feature_disabled_response()
        if disabled is not None:
            return disabled
        serializer = MoveMarketplaceWishlistToCartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        result = mkt.move_marketplace_wishlist_item_to_cart(
            user=request.user,
            item_id=item_id,
            offer_id=d.get("offer_id"),
            use_preferred_offer=d.get("use_preferred_offer", False),
            quantity=d.get("quantity", 1),
        )
        return self._serialize_payload(MoveMarketplaceWishlistResponseSerializer, result, request)
