from decimal import DecimalException

from django.core.exceptions import ValidationError
from django.db import DatabaseError
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import exceptions
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from cart import services as cart
from cart.permissions import IsActiveCustomer
from shipping import services as shipping
from payments.gateways.exceptions import GatewayError
from . import quotations, services
from .serializers import (
    CheckoutErrorSerializer, CheckoutInitSerializer, CheckoutPreviewInputSerializer,
    CheckoutPreviewSerializer,
)


ERRORS = {
    code: OpenApiResponse(CheckoutErrorSerializer, description=description)
    for code, description in {
        400: "Invalid request, payment or delivery selection.",
        401: "Customer JWT missing or invalid.",
        403: "Account unavailable or locked.",
        404: "Address unavailable to this customer.",
        409: "Cart requires changes.",
        429: "Checkout rate limit exceeded.",
        503: "Pricing, delivery configuration or checkout temporarily unavailable.",
    }.items()
}


# Failure
def failure(status, code, detail):
    return Response({"error_code": code, "detail": detail}, status=status)


# Checkout Endpoint
class CheckoutView(APIView):
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsAuthenticated, IsActiveCustomer]
    parser_classes = [JSONParser]

    def get_throttles(self):
        return [*super().get_throttles(), ScopedRateThrottle()]

    def handle_exception(self, exc):
        if isinstance(exc, GatewayError):
            status = 400 if exc.code in ("online_disabled", "unsupported_currency", "invalid_intent") else 503
            return failure(status, "payment_unavailable", "Payment method unavailable.")
        if isinstance(exc, quotations.SigningUnavailable):
            return failure(503, "quotation_unavailable", "Checkout quotation temporarily unavailable.")
        if isinstance(exc, cart.InvalidCartUserError):
            return failure(403, "account_unavailable", "An active customer account is required.")
        if isinstance(exc, cart.CartError):
            return failure(409, exc.error_code, "Review your cart before checkout.")
        if isinstance(exc, services.CheckoutError):
            if exc.code == "invalid_address":
                return failure(404, exc.code, "Address unavailable.")
            return failure(400, exc.code, "Check your payment and shipping selection.")
        if isinstance(exc, (shipping.AmbiguousShippingConfigurationError,
                            shipping.InvalidShippingTaxConfigurationError,
                            shipping.InvalidShippingCurrencyError)):
            return failure(503, "delivery_unavailable", "Delivery configuration unavailable.")
        if isinstance(exc, shipping.ShippingError):
            return failure(400, exc.error_code, "Check your destination, method and payment selection.")
        if isinstance(exc, (ValidationError, DatabaseError, DecimalException)):
            return failure(503, "checkout_unavailable", "Checkout is temporarily unavailable.")
        response = super().handle_exception(exc)
        code, detail = {
            400: ("invalid_request", "Check the checkout request fields."),
            401: ("unauthorized", "Sign in with a valid customer token."),
            403: ("forbidden", "An active customer account is required."),
            415: ("unsupported_media_type", "Send a JSON object."),
            429: ("throttled", "Too many requests. Try again later."),
        }.get(response.status_code, ("request_failed", "Request unavailable."))
        response.data = {"error_code": code, "detail": detail}
        return response

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.query_params:
            raise exceptions.ValidationError("Unexpected query parameters.")


# Checkout Index Endpoint
class CheckoutIndexView(CheckoutView):
    throttle_scope = "checkout_read"

    @extend_schema(
        tags=["Customer checkout"], responses={200: CheckoutInitSerializer, **ERRORS},
        description="Read your live cart, saved address summaries and payment capabilities. "
                    "Merge guest items first. Eligibility here is preliminary.",
    )
    # GET Handler
    def get(self, request):
        result = services.initialize_checkout(user=request.user)
        return Response(CheckoutInitSerializer(result).data)


# Checkout Preview Endpoint
class CheckoutPreviewView(CheckoutView):
    throttle_scope = "checkout_preview"

    @extend_schema(
        tags=["Customer checkout"], request=CheckoutPreviewInputSerializer,
        responses={200: CheckoutPreviewSerializer, 415: CheckoutErrorSerializer, **ERRORS},
        description="Choose a method via POST /api/v1/shipping/available-methods/ with is_cod matching the payment method. "
                    "Preview reserves nothing. Submit quotation_token with the confirmed order (required for ONLINE) before "
                    "quotation_expires_at. A changed or expired quote requires a new preview and confirmation.",
        examples=[OpenApiExample("COD preview", request_only=True, value={
            "shipping_address_id": 12, "shipping_method_id": "470ae65c-ef29-424c-a7b4-5dd62b931852",
            "payment_method": "COD",
        }), OpenApiExample("ONLINE preview", request_only=True, value={
            "shipping_address_id": 12, "shipping_method_id": "470ae65c-ef29-424c-a7b4-5dd62b931852",
            "payment_method": "ONLINE",
        })],
    )
    # POST Handler
    def post(self, request):
        serializer = CheckoutPreviewInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = services.preview_checkout(user=request.user, **serializer.validated_data)
        return Response(CheckoutPreviewSerializer(result).data, headers={"Cache-Control": "private, no-store"})
