from collections.abc import Mapping

from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import filters, mixins, permissions, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotAuthenticated, NotFound, PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Address
from authorization.services import has_permission
from cart import services as cart_services
from cart.permissions import IsActiveCustomer

from . import services
from .models import ShippingMethod, ShippingRate, ShippingZone, ShippingZoneRule
from .permissions import HasShippingPermission
from .serializers import (
    ShippingErrorResponseSerializer,
    ShippingMethodSerializer, ShippingRateSerializer,
    ShippingMethodsRequestSerializer, ShippingMethodsResponseSerializer,
    ShippingQuoteRequestSerializer, ShippingQuoteResponseSerializer,
    ShippingServiceabilityRequestSerializer, ShippingServiceabilityResponseSerializer,
    ShippingZoneRuleSerializer, ShippingZoneSerializer,
)


# Shipping Index Endpoint
@extend_schema(exclude=True)
class ShippingIndexView(APIView):
    """
    Health check and index endpoint for Shipping & Logistics.
    """
    permission_classes = [permissions.AllowAny]

    # GET Handler
    def get(self, request):
        return Response({
            "module": "shipping",
            "name": "Shipping & Logistics",
            "status": "ready"
        })


# Shipping Pagination
class ShippingPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


# Shipping Filter
class ShippingFilter(filters.BaseFilterBackend):
    """Use the same field definitions for query validation and OpenAPI."""

    def filter_queryset(self, request, queryset, view):
        for name, field in view.query_fields.items():
            if name not in request.query_params:
                continue
            try:
                value = field.run_validation(request.query_params[name])
            except ValidationError as exc:
                raise ValidationError({name: exc.detail}) from exc
            lookup = name + "__iexact" if isinstance(field, serializers.CharField) else name
            queryset = queryset.filter(**{lookup: value})
        return queryset

    def get_schema_operation_parameters(self, view):
        parameters = []
        for name, field in view.query_fields.items():
            schema = {"type": "string"}
            if isinstance(field, serializers.BooleanField):
                schema = {"type": "boolean"}
            elif isinstance(field, serializers.UUIDField):
                schema["format"] = "uuid"
            elif isinstance(field, serializers.ChoiceField):
                schema["enum"] = list(field.choices)
            parameters.append({"in": "query", "name": name, "required": False, "schema": schema})
        return parameters


@extend_schema(tags=["Shipping management"])
@extend_schema_view(
    list=extend_schema(description="List shipping configuration with filters, search and ordering."),
    retrieve=extend_schema(description="Retrieve a shipping configuration by UUID."),
    create=extend_schema(description=(
        "Creating an active record also requires activate permission. "
        "With create permission alone, omit is_active to create an inactive record."
    )),
    update=extend_schema(description="Update configuration. Use status actions to change is_active."),
    partial_update=extend_schema(description="Edit selected fields. Use status actions to change is_active."),
)
# Shipping Management View Set
class ShippingManagementViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
    mixins.UpdateModelMixin, viewsets.GenericViewSet,
):
    permission_classes = [permissions.IsAuthenticated, HasShippingPermission]
    pagination_class = ShippingPagination
    filter_backends = [ShippingFilter, filters.SearchFilter, filters.OrderingFilter]
    lookup_value_regex = "[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"
    query_fields = {"is_active": serializers.BooleanField()}
    ordering = ("-created_at",)

    def filter_queryset(self, queryset):
        if self.action != "list":
            return queryset
        queryset = super().filter_queryset(queryset)
        # Keep pagination stable when several records share the same sort value.
        return queryset.order_by(*queryset.query.order_by, "id")

    # Create Record
    def perform_create(self, serializer):
        can_activate = has_permission(
            self.request.user, f"{self.permission_prefix}.activate", self.request
        )
        active = serializer.validated_data.get("is_active", can_activate)
        if active and not can_activate:
            raise PermissionDenied("Creating an active record requires activation permission.")
        serializer.save(is_active=active)

    # Update Operation
    def update(self, request, *args, **kwargs):
        if isinstance(request.data, Mapping) and "is_active" in request.data:
            raise ValidationError({"is_active": ["Use the activate or deactivate action."]})
        return super().update(request, *args, **kwargs)

    def _set_status(self, request, active):
        if request.data != {}:
            raise ValidationError({"detail": "Status actions accept no request fields."})
        instance = self.get_object()
        if instance.is_active == active:
            return Response(self.get_serializer(instance).data)
        serializer = self.get_serializer(instance, data={"is_active": active}, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @extend_schema(request=None, description="Activate this configuration after validating it.")
    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        return self._set_status(request, True)

    @extend_schema(request=None, description="Deactivate this configuration without deleting it.")
    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        return self._set_status(request, False)


# Shipping Zone View Set
class ShippingZoneViewSet(ShippingManagementViewSet):
    queryset = ShippingZone.objects.all()
    serializer_class = ShippingZoneSerializer
    permission_prefix = "shipping.zone"
    search_fields = ("name", "code", "description")
    ordering_fields = ("name", "code", "priority", "created_at", "updated_at")
    ordering = ("priority", "name")


# Shipping Zone Rule View Set
class ShippingZoneRuleViewSet(ShippingManagementViewSet):
    queryset = ShippingZoneRule.objects.select_related("zone")
    serializer_class = ShippingZoneRuleSerializer
    permission_prefix = "shipping.zone_rule"
    query_fields = {
        **ShippingManagementViewSet.query_fields,
        "zone": serializers.UUIDField(),
        "country": serializers.CharField(max_length=100),
        "state": serializers.CharField(max_length=100),
        "city": serializers.CharField(max_length=100),
        "postal_code": serializers.CharField(max_length=20),
        "match_type": serializers.ChoiceField(choices=ShippingZoneRule.MatchType.choices),
        "is_serviceable": serializers.BooleanField(),
        "cod_allowed": serializers.BooleanField(),
    }
    search_fields = ("zone__name", "country", "state", "city", "postal_code",
                     "postal_range_start", "postal_range_end")
    ordering_fields = ("country", "state", "city", "postal_code", "created_at", "updated_at")


# Shipping Method View Set
class ShippingMethodViewSet(ShippingManagementViewSet):
    queryset = ShippingMethod.objects.select_related("tax_rate")
    serializer_class = ShippingMethodSerializer
    permission_prefix = "shipping.method"
    query_fields = {
        **ShippingManagementViewSet.query_fields,
        "is_taxable": serializers.BooleanField(),
        "supports_cod": serializers.BooleanField(),
        "tax_rate": serializers.UUIDField(),
    }
    search_fields = ("name", "code", "carrier_name", "description")
    ordering_fields = ("name", "code", "display_order", "estimated_min_days",
                       "estimated_max_days", "created_at", "updated_at")
    ordering = ("display_order", "name")


# Shipping Rate View Set
class ShippingRateViewSet(ShippingManagementViewSet):
    queryset = ShippingRate.objects.select_related("zone", "shipping_method")
    serializer_class = ShippingRateSerializer
    permission_prefix = "shipping.rate"
    query_fields = {
        **ShippingManagementViewSet.query_fields,
        "zone": serializers.UUIDField(),
        "shipping_method": serializers.UUIDField(),
        "currency": serializers.CharField(min_length=3, max_length=3),
        "rate_type": serializers.ChoiceField(choices=ShippingRate.RateType.choices),
        "is_cod_eligible": serializers.BooleanField(),
    }
    search_fields = ("zone__name", "zone__code", "shipping_method__name",
                     "shipping_method__code", "currency")
    ordering_fields = ("base_charge", "cod_fee", "min_order_value", "max_order_value",
                       "currency", "free_shipping_threshold", "created_at", "updated_at")

_DESTINATION_ERRORS = {
    400: ShippingErrorResponseSerializer,
    401: ShippingErrorResponseSerializer,
    403: ShippingErrorResponseSerializer,
    404: ShippingErrorResponseSerializer,
    429: ShippingErrorResponseSerializer,
}
_CART_ERRORS = {**_DESTINATION_ERRORS, 409: ShippingErrorResponseSerializer, 503: ShippingErrorResponseSerializer}


# Customer Shipping Endpoint
class CustomerShippingView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsActiveCustomer]

    def handle_exception(self, exc):
        if isinstance(exc, (services.AmbiguousShippingConfigurationError,
                            services.InvalidShippingTaxConfigurationError,
                            services.InvalidShippingCurrencyError)):
            return Response({"error_code": exc.error_code, "detail": "Shipping configuration is unavailable."},
                            status=503)
        if isinstance(exc, services.ShippingError):
            return Response({"error_code": exc.error_code, "detail": exc.messages[0]}, status=exc.http_status)
        if isinstance(exc, cart_services.CartValidationError) and exc.error_code in {
            "empty_cart", "cart_unavailable_items"
        }:
            return Response({"error_code": exc.error_code, "detail": exc.messages[0]}, status=409)
        if isinstance(exc, cart_services.CartError):
            return Response({"error_code": exc.error_code, "detail": "Unable to use this cart."},
                            status=exc.http_status)
        if isinstance(exc, DjangoValidationError):
            return Response({"error_code": "pricing_unavailable", "detail": "Cart pricing is unavailable."},
                            status=503)
        response = super().handle_exception(exc)
        if isinstance(exc, ValidationError):
            response.data = {"error_code": "invalid_request", "detail": "Invalid shipping request.",
                             "errors": exc.detail}
        return response

    def destination(self, request, data):
        if data["destination"] is not None:
            return {"destination": data["destination"]}
        if not request.user.is_authenticated:
            raise NotAuthenticated("Sign in to use a saved address.")
        if not IsActiveCustomer().has_permission(request, self):
            raise PermissionDenied("An active account is required.")
        address = Address.objects.filter(user=request.user, pk=data["address_id"]).only(
            "country", "state", "city", "postal_code"
        ).first()
        if address is None:
            raise NotFound("Address not found.")
        return {"address": address}

    def cart_options(self, request, data):
        target = self.destination(request, data)
        summary = cart_services.get_cart_summary(user=request.user)
        if not summary["items"]:
            raise cart_services.CartValidationError("Your cart is empty.", code="empty_cart")
        if summary["has_unavailable_items"]:
            raise cart_services.CartValidationError(
                "Resolve unavailable cart items before calculating shipping.", code="cart_unavailable_items"
            )
        return {
            **target, "is_cod": data["is_cod"],
            "eligible_subtotal": summary["subtotal"], "currency": summary["currency"],
        }


# Shipping Serviceability Endpoint
class ShippingServiceabilityView(CustomerShippingView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        tags=["Customer shipping"], request=ShippingServiceabilityRequestSerializer,
        responses={200: ShippingServiceabilityResponseSerializer, **_DESTINATION_ERRORS},
        description="Check an inline destination publicly or supply your own saved address_id with JWT. "
                    "Regional COD coverage does not guarantee method availability.",
    )
    # POST Handler
    def post(self, request):
        serializer = ShippingServiceabilityRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = services.check_serviceability(**self.destination(request, serializer.validated_data))
        return Response(ShippingServiceabilityResponseSerializer(result).data)


# Shipping Available Methods Endpoint
class ShippingAvailableMethodsView(CustomerShippingView):
    @extend_schema(
        tags=["Customer shipping"], request=ShippingMethodsRequestSerializer,
        responses={200: ShippingMethodsResponseSerializer, **_CART_ERRORS},
        description="List methods for a destination or saved address using the live Cart subtotal and "
                    "currency. Set is_cod to filter options and include COD fees.",
    )
    # POST Handler
    def post(self, request):
        serializer = ShippingMethodsRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        options = self.cart_options(request, serializer.validated_data)
        result = services.get_available_shipping_methods(**options)
        if result["is_serviceable"] and not result["methods"]:
            result["reason"] = "No shipping methods are available for this selection."
        return Response(ShippingMethodsResponseSerializer(result).data)


# Shipping Quote Endpoint
class ShippingQuoteView(CustomerShippingView):
    @extend_schema(
        tags=["Customer shipping"], request=ShippingQuoteRequestSerializer,
        responses={200: ShippingQuoteResponseSerializer, **_CART_ERRORS},
        description="Quote one shipping_method_id or shipping_method_code for your current Cart. "
                    "Supply a destination or saved address_id. No stock is reserved.",
    )
    # POST Handler
    def post(self, request):
        serializer = ShippingQuoteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = services.calculate_shipping_quote(
            shipping_method=data["shipping_method_id"] or data["shipping_method_code"],
            **self.cart_options(request, data),
        )
        return Response(ShippingQuoteResponseSerializer(result).data)
