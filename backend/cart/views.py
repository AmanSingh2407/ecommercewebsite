"""Thin DRF API views for Customer Cart and Wishlist endpoints.

Architectural Boundaries:
- All business logic, concurrency locking, catalog visibility checks, decimal pricing/tax
  totals, and read-only stock availability checks reside in ``cart.services``.
- Write serializers validate primitive shapes only; read serializers format live-computed
  service dictionaries with zero database queries and ``context={"request": request}``.
- Authentication uses ``AccountJWTAuthentication`` paired with ``[IsAuthenticated, IsActiveCustomer]``;
  customer identity always comes from ``request.user`` and never from request payloads.
"""

from __future__ import annotations

from hashlib import sha256
from uuid import UUID

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.throttling import UserRateThrottle
from rest_framework.response import Response
from rest_framework.views import APIView
from accounts.authentication import AccountJWTAuthentication

from cart import services
from cart.permissions import IsActiveCustomer
from cart.serializers import (
    AddToCartSerializer,
    AddToWishlistSerializer,
    CartErrorResponseSerializer,
    CartReadSerializer,
    MoveToCartResponseSerializer,
    MoveToCartSerializer,
    UpdateCartItemSerializer,
    WishlistAddResponseSerializer,
    WishlistReadSerializer,
)

_ERR_400 = OpenApiResponse(
    response=CartErrorResponseSerializer,
    description="Invalid request payload, quantity limit exceeded, or product/variant unavailable.",
)
_ERR_401 = OpenApiResponse(
    response=CartErrorResponseSerializer,
    description="Authentication credentials missing or invalid.",
)
_ERR_403 = OpenApiResponse(
    response=CartErrorResponseSerializer,
    description="Authenticated user account is inactive or not permitted.",
)
_ERR_404 = OpenApiResponse(
    response=CartErrorResponseSerializer,
    description="Cart or Wishlist item was not found for the authenticated customer.",
)
_ERR_409 = OpenApiResponse(
    response=CartErrorResponseSerializer,
    description="Requested or merged quantity exceeds currently available inventory.",
)
_ITEM_ID_PARAM = OpenApiParameter(
    name="item_id",
    type=OpenApiTypes.UUID,
    location=OpenApiParameter.PATH,
    required=True,
    description="Line item UUID owned by the authenticated customer.",
)


# Format Cart Error Payload
def _format_cart_error_payload(exc: services.CartError) -> dict:
    """Format a CartError (Django ValidationError subclass) into a safe JSON payload."""
    error_code = getattr(exc, "error_code", None) or getattr(exc, "default_code", "cart_error")
    details = getattr(exc, "details", None) or {}

    error_dict = getattr(exc, "error_dict", None)
    if error_dict:
        errors = exc.message_dict
        first_detail = next(
            (msg for msgs in errors.values() for msg in msgs if msg),
            "Invalid request.",
        )
        payload = {
            "error_code": error_code,
            "detail": first_detail,
            "errors": errors,
        }
        if details:
            payload.update(details)
        return payload

    messages = getattr(exc, "messages", None)
    detail = messages[0] if messages else str(exc)
    payload = {
        "error_code": error_code,
        "detail": detail,
    }
    if details:
        payload.update(details)
    return payload


# Normalize Drf Error Response
def _normalize_drf_error_response(exc, response: Response) -> Response:
    """Align DRF auth/permission/validation responses with CartErrorResponseSerializer."""
    if response is None or not isinstance(response.data, dict) and not isinstance(response.data, list):
        return response

    default_code = getattr(exc, "default_code", "error")
    if isinstance(response.data, dict):
        if "error_code" in response.data and "detail" in response.data:
            return response
        if "detail" in response.data and len(response.data) == 1:
            detail_val = response.data["detail"]
            code_val = getattr(detail_val, "code", None) or default_code
            response.data = {
                "error_code": str(code_val),
                "detail": str(detail_val),
            }
            return response
        normalized_errors = {
            str(field): [str(msg) for msg in (msgs if isinstance(msgs, list) else [msgs])]
            for field, msgs in response.data.items()
        }
        first_detail = next(
            (msg for msgs in normalized_errors.values() for msg in msgs if msg),
            "Invalid request.",
        )
        response.data = {
            "error_code": "validation_error" if response.status_code == 400 else str(default_code),
            "detail": first_detail,
            "errors": normalized_errors,
        }
        return response

    messages = [str(item) for item in response.data]
    response.data = {
        "error_code": "validation_error" if response.status_code == 400 else str(default_code),
        "detail": messages[0] if messages else "Invalid request.",
        "errors": {"non_field_errors": messages},
    }
    return response


# Cart Exception Mixin
class CartExceptionMixin:
    """Translate cart domain exceptions into structured HTTP responses without hiding bugs."""

    def handle_exception(self, exc):
        if isinstance(exc, services.InvalidCartUserError):
            return Response(
                _format_cart_error_payload(exc),
                status=status.HTTP_403_FORBIDDEN,
            )
        if isinstance(exc, (services.CartItemNotFoundError, services.WishlistItemNotFoundError)):
            return Response(
                _format_cart_error_payload(exc),
                status=status.HTTP_404_NOT_FOUND,
            )
        if isinstance(exc, (services.InsufficientCartStockError, services.CartCapacityError)):
            return Response(
                _format_cart_error_payload(exc),
                status=status.HTTP_409_CONFLICT,
            )
        if isinstance(exc, services.CartError):
            return Response(
                _format_cart_error_payload(exc),
                status=status.HTTP_400_BAD_REQUEST,
            )
        response = super().handle_exception(exc)
        return _normalize_drf_error_response(exc, response)


# Cart Base API
class CartBaseAPIView(CartExceptionMixin, APIView):
    """Shared base view enforcing JWT authentication and active customer access."""

    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsAuthenticated, IsActiveCustomer]

    def _serialize_payload(
        self,
        serializer_cls,
        payload: dict,
        request,
        *,
        status_code: int = status.HTTP_200_OK,
    ) -> Response:
        serializer = serializer_cls(payload, context={"request": request})
        return Response(serializer.data, status=status_code)


# Cart Views

# Cart Write Throttle
class CartWriteThrottle(UserRateThrottle):
    scope = "cart_write"


# Guest Token Throttle
class GuestTokenThrottle(UserRateThrottle):
    scope = "cart_guest_token"

    def get_cache_key(self, request, view):
        token = request.headers.get("X-Cart-Token")
        if not token or request.user.is_authenticated:
            return None
        try:
            identity = sha256(UUID(token).bytes).hexdigest()
        except ValueError:
            return None
        return self.cache_format % {"scope": self.scope, "ident": identity}


# Cart Create Throttle
class CartCreateThrottle(UserRateThrottle):
    scope = "cart_create"


# Merge Throttle
class MergeThrottle(UserRateThrottle):
    scope = "cart_merge"


_GUEST_HEADER = OpenApiParameter(
    "X-Cart-Token", UUID, OpenApiParameter.HEADER,
    description="Guest credential issued on first add. A valid JWT selects the customer cart.",
)


# Shopping Cart Endpoint
class ShoppingCartView(CartBaseAPIView):
    # Endpoint Permissions
    def get_permissions(self):
        if self.request.user.is_authenticated:
            return super().get_permissions()
        return [AllowAny()]

    def get_throttles(self):
        throttles = super().get_throttles()
        if self.request.method in ("POST", "PATCH", "DELETE"):
            throttles.extend([CartWriteThrottle(), GuestTokenThrottle()])
            if not self.request.user.is_authenticated and "X-Cart-Token" not in self.request.headers:
                throttles.append(CartCreateThrottle())
        return throttles

    def owner(self, request):
        if request.user.is_authenticated:
            return {"user": request.user}
        return {"user": None, "guest_token": request.headers.get("X-Cart-Token")}

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


# Shopping Cart REST APIs
class CartView(ShoppingCartView):
    """Retrieve the authenticated customer's persistent Cart."""

    http_method_names = ["get", "head", "options"]

    @extend_schema(
        tags=["Cart"],
        summary="Get customer or guest cart",
        parameters=[_GUEST_HEADER],
        responses={
            200: CartReadSerializer,
            401: _ERR_401,
            403: _ERR_403,
        },
        operation_id="v1_cart_retrieve",
    )
    # GET Handler
    def get(self, request):
        summary = services.get_cart_summary(**self.owner(request))
        return self._serialize_payload(CartReadSerializer, summary, request)


# Cart Items Endpoint
class CartItemsView(ShoppingCartView):
    """Add a product/variant to the current customer's cart or merge quantities."""

    http_method_names = ["post", "options"]

    @extend_schema(
        tags=["Cart"],
        summary="Add item to cart or merge matching line quantity",
        request=AddToCartSerializer,
        parameters=[_GUEST_HEADER, OpenApiParameter("X-Cart-Token", UUID, OpenApiParameter.HEADER,
                                                    response=[200], description="New guest credential")],
        responses={
            200: CartReadSerializer,
            400: _ERR_400,
            401: _ERR_401,
            403: _ERR_403,
            409: _ERR_409,
        },
        operation_id="v1_cart_items_add",
    )
    # POST Handler
    def post(self, request):
        serializer = AddToCartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        summary = services.add_to_cart(
            **self.owner(request),
            product=serializer.validated_data["product"],
            variant=serializer.validated_data.get("variant"),
            quantity=serializer.validated_data["quantity"],
        )
        token = summary.pop("_issued_token", None)
        response = self._serialize_payload(CartReadSerializer, summary, request)
        if token:
            response["X-Cart-Token"] = token
        return response


# Cart Item Detail Endpoint
class CartItemDetailView(ShoppingCartView):
    """Update quantity or remove a single CartItem owned by the authenticated customer."""

    http_method_names = ["patch", "delete", "options"]

    @extend_schema(
        tags=["Cart"],
        summary="Update cart item quantity",
        parameters=[_ITEM_ID_PARAM, _GUEST_HEADER],
        request=UpdateCartItemSerializer,
        responses={
            200: CartReadSerializer,
            400: _ERR_400,
            401: _ERR_401,
            403: _ERR_403,
            404: _ERR_404,
            409: _ERR_409,
        },
        operation_id="v1_cart_items_update",
    )
    # PATCH Handler
    def patch(self, request, item_id: UUID):
        serializer = UpdateCartItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        summary = services.update_cart_item_quantity(
            **self.owner(request),
            item_id=item_id,
            quantity=serializer.validated_data["quantity"],
        )
        return self._serialize_payload(
            CartReadSerializer,
            summary,
            request,
            status_code=status.HTTP_200_OK,
        )

    @extend_schema(
        tags=["Cart"],
        summary="Remove item from cart",
        parameters=[_ITEM_ID_PARAM, _GUEST_HEADER],
        responses={
            204: OpenApiResponse(description="Cart item removed successfully."),
            401: _ERR_401,
            403: _ERR_403,
            404: _ERR_404,
        },
        operation_id="v1_cart_items_delete",
    )
    # Delete Enforcement
    def delete(self, request, item_id: UUID):
        services.remove_cart_item(**self.owner(request), item_id=item_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


# Cart Clear Endpoint
class CartClearView(ShoppingCartView):
    """Clear all items from the authenticated customer's Cart."""

    http_method_names = ["post", "delete", "options"]

    @extend_schema(
        tags=["Cart"],
        summary="Clear customer or guest cart",
        parameters=[_GUEST_HEADER],
        request=None,
        responses={
            204: OpenApiResponse(description="Cart cleared successfully."),
            401: _ERR_401,
            403: _ERR_403,
        },
        operation_id="v1_cart_clear",
    )
    # POST Handler
    def post(self, request):
        services.clear_cart(**self.owner(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


    # Delete Enforcement
    @extend_schema(operation_id="v1_cart_clear_delete", parameters=[_GUEST_HEADER], responses={204: None})
    def delete(self, request):
        return self.post(request)


# Cart Merge Endpoint
class CartMergeView(CartBaseAPIView):
    def get_throttles(self):
        return [*super().get_throttles(), MergeThrottle()]

    @extend_schema(request=None, responses={200: dict}, operation_id="v1_cart_merge",
                   parameters=[OpenApiParameter("X-Cart-Token", UUID, OpenApiParameter.HEADER, required=True)])
    # POST Handler
    def post(self, request):
        result = services.merge_guest_cart(user=request.user, guest_token=request.headers.get("X-Cart-Token"))
        result["cart"] = CartReadSerializer(result["cart"], context={"request": request}).data
        return Response(result, headers={"Cache-Control": "private, no-store"})


# Wishlist Views

# Wishlist Endpoint
class WishlistView(CartBaseAPIView):
    """Retrieve the authenticated customer's persistent Wishlist."""

    http_method_names = ["get", "head", "options"]

    @extend_schema(
        tags=["Wishlist"],
        summary="Get current customer's wishlist",
        responses={
            200: WishlistReadSerializer,
            401: _ERR_401,
            403: _ERR_403,
        },
        operation_id="v1_wishlist_retrieve",
    )
    # GET Handler
    def get(self, request):
        wishlist = services.get_wishlist(user=request.user)
        return self._serialize_payload(WishlistReadSerializer, wishlist, request)


# Wishlist Items Endpoint
class WishlistItemsView(CartBaseAPIView):
    """Idempotently save a product or variant to the customer's Wishlist."""

    http_method_names = ["post", "options"]

    @extend_schema(
        tags=["Wishlist"],
        summary="Add product or variant to wishlist (idempotent)",
        request=AddToWishlistSerializer,
        responses={
            201: WishlistAddResponseSerializer,
            200: WishlistAddResponseSerializer,
            400: _ERR_400,
            401: _ERR_401,
            403: _ERR_403,
        },
        operation_id="v1_wishlist_items_add",
    )
    # POST Handler
    def post(self, request):
        serializer = AddToWishlistSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        result = services.add_to_wishlist(
            user=request.user,
            product=serializer.validated_data["product"],
            variant=serializer.validated_data.get("variant"),
        )
        response_status = (
            status.HTTP_201_CREATED if result["created"] else status.HTTP_200_OK
        )
        return self._serialize_payload(
            WishlistAddResponseSerializer,
            result,
            request,
            status_code=response_status,
        )


# Wishlist Item Detail Endpoint
class WishlistItemDetailView(CartBaseAPIView):
    """Remove a single WishlistItem owned by the authenticated customer."""

    http_method_names = ["delete", "options"]

    @extend_schema(
        tags=["Wishlist"],
        summary="Remove item from wishlist",
        parameters=[_ITEM_ID_PARAM],
        responses={
            204: OpenApiResponse(description="Wishlist item removed successfully."),
            401: _ERR_401,
            403: _ERR_403,
            404: _ERR_404,
        },
        operation_id="v1_wishlist_items_delete",
    )
    # Delete Enforcement
    def delete(self, request, item_id: UUID):
        services.remove_wishlist_item(user=request.user, item_id=item_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


# Wishlist Move To Cart Endpoint
class WishlistMoveToCartView(CartBaseAPIView):
    """Atomically move a WishlistItem into the customer's Cart."""

    http_method_names = ["post", "options"]

    @extend_schema(
        tags=["Wishlist"],
        summary="Move wishlist item to cart",
        parameters=[_ITEM_ID_PARAM],
        request=MoveToCartSerializer,
        responses={
            200: MoveToCartResponseSerializer,
            400: _ERR_400,
            401: _ERR_401,
            403: _ERR_403,
            404: _ERR_404,
            409: _ERR_409,
        },
        operation_id="v1_wishlist_items_move_to_cart",
    )
    # POST Handler
    def post(self, request, item_id: UUID):
        serializer = MoveToCartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        result = services.move_wishlist_item_to_cart(
            user=request.user,
            item_id=item_id,
            variant=serializer.validated_data.get("variant"),
            quantity=serializer.validated_data["quantity"],
        )
        return self._serialize_payload(
            MoveToCartResponseSerializer,
            result,
            request,
            status_code=status.HTTP_200_OK,
        )
