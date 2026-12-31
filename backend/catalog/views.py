"""
MindManthan Universal E-Commerce Backend — Catalog Views
Module: catalog.views
Technology: Django REST Framework (DRF)

Provides production-ready ViewSets for:
1. CategoryViewSet:
   - GET /api/v1/catalog/categories/ (Public: active only)
   - GET /api/v1/catalog/categories/{id}/ (Public: active only)
   - POST /api/v1/catalog/categories/ (Staff: catalog.category.manage)
   - PUT /api/v1/catalog/categories/{id}/ (Staff: catalog.category.manage)
   - PATCH /api/v1/catalog/categories/{id}/ (Staff: catalog.category.manage)
   - DELETE /api/v1/catalog/categories/{id}/ (Staff: safe RESTRICT deletion)

Architectural Rules:
- Zero multi-tenancy coupling.
- Clean separation between public catalog browsing and staff management.
- Query optimization: select_related('parent') on all operations.
"""

from decimal import Decimal
import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection, models
from django.db.models import (
    Case,
    Count,
    DecimalField,
    Exists,
    ExpressionWrapper,
    F,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce, Round
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import filters, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from authorization.services import has_permission
from .services import get_public_valid_category_ids
from .models import (
    AttributeDefinition,
    AttributeOption,
    Brand,
    Category,
    CategoryAttribute,
    Product,
    ProductImage,
    ProductPrice,
    ProductVariant,
    TaxRate,
)
from .pricing import (
    format_pricing_response,
    get_store_pricing_settings,
    serialize_product_price,
    to_finite_decimal,
    upsert_product_price,
    validate_currency_for_store,
)
from .serializers import (
    AttributeDefinitionSerializer,
    AttributeOptionSerializer,
    BrandSerializer,
    CategoryAttributeSerializer,
    CategoryConfigurationSerializer,
    CategorySerializer,
    ProductImageSerializer,
    ProductPriceCalculatedSerializer,
    ProductPriceWriteSerializer,
    ProductSerializer,
    ProductVariantSerializer,
    TaxRateSerializer,
)

# PAGINATION
class CatalogPagination(PageNumberPagination):
    """
    Standard pagination for catalog listing endpoints.
    Allows clients to override page_size up to 100 items.
    """
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

# PERMISSIONS
class HasCategoryManagePermission(permissions.BasePermission):
    """
    Grants category mutation privileges to:
    1. Django superusers.
    2. Users possessing the dynamic RBAC permission 'catalog.category.manage'.
    """
    message = "You do not have permission to manage categories (required: 'catalog.category.manage')."

    # Permission Check
    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False

        if getattr(user, "is_superuser", False):
            return True

        return has_permission(user, "catalog.category.manage", request=request)


# CATEGORY VIEWSET
@extend_schema_view(
    list=extend_schema(
        tags=["Catalog - Categories"],
        summary="List categories",
        description=(
            "Retrieves a paginated list of categories. "
            "Public clients see active categories only. "
            "Authorized staff possessing 'catalog.category.manage' see all categories "
            "and can filter by is_active."
        ),
        parameters=[
            OpenApiParameter(
                name="parent",
                type=str,
                description="Filter by parent category UUID, or 'null'/'root' for root-level categories.",
                required=False,
            ),
            OpenApiParameter(
                name="is_root",
                type=bool,
                description="Filter for top-level root categories (parent is null).",
                required=False,
            ),
            OpenApiParameter(
                name="is_active",
                type=bool,
                description="Filter by active status (authorized staff only).",
                required=False,
            ),
            OpenApiParameter(
                name="slug",
                type=str,
                description="Exact slug lookup.",
                required=False,
            ),
            OpenApiParameter(
                name="search",
                type=str,
                description="Search query against category name or slug.",
                required=False,
            ),
            OpenApiParameter(
                name="ordering",
                type=str,
                description="Field to order results by (e.g. 'display_order', 'name', '-created_at').",
                required=False,
            ),
        ],
    ),
    retrieve=extend_schema(
        tags=["Catalog - Categories"],
        summary="Retrieve category details",
        description=(
            "Retrieves detailed information for a single category by UUID. "
            "Public clients receive 404 for inactive categories."
        ),
    ),
    create=extend_schema(
        tags=["Catalog - Categories"],
        summary="Create a new category",
        description="Creates a new category. Restricted to staff with 'catalog.category.manage'.",
    ),
    update=extend_schema(
        tags=["Catalog - Categories"],
        summary="Update a category (Full)",
        description="Replaces all editable fields of a category. Restricted to staff with 'catalog.category.manage'.",
    ),
    partial_update=extend_schema(
        tags=["Catalog - Categories"],
        summary="Update a category (Partial)",
        description="Updates specific fields of a category. Restricted to staff with 'catalog.category.manage'.",
    ),
    destroy=extend_schema(
        tags=["Catalog - Categories"],
        summary="Delete a category",
        description=(
            "Deletes an existing category. "
            "Safely handles RESTRICT relationships: returns 409 Conflict if category contains subcategories or products."
        ),
    ),
)
# Category View Set
class CategoryViewSet(viewsets.ModelViewSet):
    """
    Universal Category management ViewSet.
    Supports public browsing and staff administration.
    """

    queryset = Category.objects.all().select_related("parent")
    serializer_class = CategorySerializer
    pagination_class = CatalogPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["name", "slug"]
    ordering_fields = ["name", "display_order", "created_at"]
    ordering = ["display_order", "name"]

    # Endpoint Permissions
    def get_permissions(self):
        """
        - GET / HEAD / OPTIONS: Open to all clients (AllowAny).
        - POST / PUT / PATCH / DELETE: Requires authentication + 'catalog.category.manage'.
        """
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated(), HasCategoryManagePermission()]

    def _can_manage_categories(self) -> bool:
        """Determines if the requesting user possesses category management privileges."""
        user = self.request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if getattr(user, "is_superuser", False):
            return True
        return has_permission(user, "catalog.category.manage", request=self.request)

    # Filter Queryset
    def get_queryset(self):
        """
        Applies security boundaries and query filters:
        - Public clients: restricted strictly to active categories (is_active=True).
        - Authorized staff: can view all categories and filter by is_active.
        - Supports parent hierarchy, slug, and root-category filters.
        """
        can_manage = self._can_manage_categories()

        if can_manage:
            qs = Category.objects.all().select_related("parent")
            # Staff can filter by is_active explicitly
            is_active_param = self.request.query_params.get("is_active")
            if is_active_param is not None:
                val = is_active_param.strip().lower()
                if val in ("true", "1"):
                    qs = qs.filter(is_active=True)
                elif val in ("false", "0"):
                    qs = qs.filter(is_active=False)
        else:
            # Public users can only see active categories
            qs = Category.objects.filter(is_active=True).select_related("parent")

        # Parent hierarchy filtering
        parent_param = self.request.query_params.get("parent")
        if parent_param is not None:
            val = parent_param.strip().lower()
            if val in ("null", "root", "none"):
                qs = qs.filter(parent__isnull=True)
            elif parent_param.strip():
                qs = qs.filter(parent_id=parent_param.strip())
        elif self.request.query_params.get("is_root", "").strip().lower() in ("true", "1"):
            qs = qs.filter(parent__isnull=True)

        # Slug filtering
        slug_param = self.request.query_params.get("slug")
        if slug_param:
            qs = qs.filter(slug=slug_param.strip().lower())

        return qs

    def destroy(self, request, *args, **kwargs):
        """
        Deletes a category safely respecting database RESTRICT foreign key constraints.
        Returns HTTP 409 Conflict with descriptive guidance if subcategories or products exist.
        """
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except models.RestrictedError:
            children_count = instance.children.count()
            products_count = instance.products.count()
            reasons = []
            if children_count > 0:
                reasons.append(f"{children_count} subcategories")
            if products_count > 0:
                reasons.append(f"{products_count} associated products")
            reason_str = " and ".join(reasons) if reasons else "dependent catalog records"

            return Response(
                {
                    "error": "restricted_deletion",
                    "message": (
                        f"Cannot delete category '{instance.name}' because it contains {reason_str}. "
                        "Reassign or delete the associated subcategories and products first, "
                        "or set this category to inactive instead."
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )

        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        tags=["Catalog - Categories"],
        summary="Retrieve dynamic category configuration",
        description="Returns dynamic form configuration (attributes, data types, units, options) for product creation.",
        responses={200: CategoryConfigurationSerializer},
    )
    @action(detail=True, methods=["get"], url_path="configuration")
    def configuration(self, request, pk=None):
        """
        Dynamic Category Configuration API:
        Returns complete form specifications for the frontend to render product creation forms.
        """
        category = self.get_object()
        serializer = CategoryConfigurationSerializer(category, context={"request": request})
        return Response(serializer.data)


# BRAND VIEWSET
@extend_schema_view(
    list=extend_schema(
        tags=["Catalog - Brands"],
        summary="List brands",
        description=(
            "Retrieves a paginated list of brands/manufacturers. "
            "Public clients see active brands only. "
            "Authorized staff possessing 'catalog.category.manage' see all brands "
            "and can filter by is_active. "
            "products_count is optimized via query prefetch/annotation."
        ),
        parameters=[
            OpenApiParameter(
                name="is_active",
                type=bool,
                description="Filter by active status (authorized staff only).",
                required=False,
            ),
            OpenApiParameter(
                name="slug",
                type=str,
                description="Exact slug lookup.",
                required=False,
            ),
            OpenApiParameter(
                name="search",
                type=str,
                description="Search query against brand name or slug.",
                required=False,
            ),
            OpenApiParameter(
                name="ordering",
                type=str,
                description="Field to order results by (e.g. 'name', '-created_at').",
                required=False,
            ),
        ],
    ),
    retrieve=extend_schema(
        tags=["Catalog - Brands"],
        summary="Retrieve brand details",
        description=(
            "Retrieves detailed profile information for a single brand by UUID. "
            "Public clients receive 404 for inactive brands."
        ),
    ),
    create=extend_schema(
        tags=["Catalog - Brands"],
        summary="Create a new brand",
        description="Creates a new brand profile. Restricted to staff with 'catalog.category.manage'.",
    ),
    update=extend_schema(
        tags=["Catalog - Brands"],
        summary="Update a brand (Full)",
        description="Replaces all editable fields of a brand. Restricted to staff with 'catalog.category.manage'.",
    ),
    partial_update=extend_schema(
        tags=["Catalog - Brands"],
        summary="Update a brand (Partial)",
        description="Updates specific fields of a brand. Restricted to staff with 'catalog.category.manage'.",
    ),
    destroy=extend_schema(
        tags=["Catalog - Brands"],
        summary="Delete a brand",
        description=(
            "Deletes an existing brand. "
            "Safely handles RESTRICT relationships: returns 409 Conflict if brand is associated with products."
        ),
    ),
)
# Brand View Set
class BrandViewSet(viewsets.ModelViewSet):
    """
    Universal Brand / Manufacturer management ViewSet.
    Supports public browsing and staff administration.
    Optimizes products_count query efficiency.
    """

    queryset = Brand.objects.annotate(products_count=Count("products")).prefetch_related("products")
    serializer_class = BrandSerializer
    pagination_class = CatalogPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["name", "slug"]
    ordering_fields = ["name", "created_at"]
    ordering = ["name"]

    # Endpoint Permissions
    def get_permissions(self):
        """
        - GET / HEAD / OPTIONS: Open to all clients (AllowAny).
        - POST / PUT / PATCH / DELETE: Requires authentication + 'catalog.category.manage'.
        """
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated(), HasCategoryManagePermission()]

    def _can_manage_brands(self) -> bool:
        """Determines if requesting user possesses brand management privileges."""
        user = self.request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if getattr(user, "is_superuser", False):
            return True
        return has_permission(user, "catalog.category.manage", request=self.request)

    # Filter Queryset
    def get_queryset(self):
        """
        Applies security boundaries and query filters:
        - Public clients: restricted strictly to active brands (is_active=True).
        - Authorized staff: can view all brands and filter by is_active.
        - Supports exact slug filtering and N+1 query optimization.
        """
        can_manage = self._can_manage_brands()
        base_qs = Brand.objects.annotate(products_count=Count("products")).prefetch_related("products")

        if can_manage:
            qs = base_qs
            is_active_param = self.request.query_params.get("is_active")
            if is_active_param is not None:
                val = is_active_param.strip().lower()
                if val in ("true", "1"):
                    qs = qs.filter(is_active=True)
                elif val in ("false", "0"):
                    qs = qs.filter(is_active=False)
        else:
            # Public users can only see active brands
            qs = base_qs.filter(is_active=True)

        # Exact slug filtering
        slug_param = self.request.query_params.get("slug")
        if slug_param:
            qs = qs.filter(slug=slug_param.strip().lower())

        return qs

    def destroy(self, request, *args, **kwargs):
        """
        Deletes a brand safely respecting Product.brand RESTRICT foreign key constraint.
        Returns HTTP 409 Conflict with descriptive guidance if products exist.
        """
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except models.RestrictedError:
            products_count = instance.products.count()
            return Response(
                {
                    "error": "restricted_deletion",
                    "message": (
                        f"Cannot delete brand '{instance.name}' because it is associated with "
                        f"{products_count} products. Reassign or delete the associated products "
                        "first, or set this brand to inactive instead."
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )

        return Response(status=status.HTTP_204_NO_CONTENT)


# PRODUCT PERMISSIONS & ANCESTOR HIERARCHY HELPERS

# Get Public Valid Category IDs
def _get_public_valid_category_ids() -> set:
    """
    Computes category IDs that are active and whose entire ancestor chain is active.
    Delegates to shared ``catalog.services.get_public_valid_category_ids``.
    """
    return get_public_valid_category_ids()


# Has Product Permission
class HasProductPermission(permissions.BasePermission):
    """
    Enforces granular RBAC permissions for Product operations:
    - SAFE_METHODS (GET, HEAD, OPTIONS):
        Public access allowed; visibility scoping enforced in get_queryset.
    - Product Create (POST):
        Requires 'catalog.product.create'.
    - Product Update (PUT, PATCH):
        Requires 'catalog.product.update'.
    - Product Delete (DELETE):
        Requires 'catalog.product.delete'.
    - Product Image Mutations (POST/PATCH/DELETE on images/):
        Requires 'catalog.product.update'.
    - Superusers bypass all permission checks.
    """
    message = "You do not have permission to perform this product operation."

    # Permission Check
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True

        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False

        if getattr(user, "is_superuser", False):
            return True

        action = getattr(view, "action", None)
        if action in ("images", "image_detail", "set_primary_image"):
            if request.method in permissions.SAFE_METHODS:
                return True
            return has_permission(user, "catalog.product.update", request=request)

        if action in ("pricing", "variant_pricing"):
            if request.method in permissions.SAFE_METHODS:
                return True
            return has_permission(user, "catalog.product.update", request=request) or has_permission(
                user, "pricing.price_list.manage", request=request
            )

        if request.method == "POST":
            return has_permission(user, "catalog.product.create", request=request)
        elif request.method in ("PUT", "PATCH"):
            return has_permission(user, "catalog.product.update", request=request)
        elif request.method == "DELETE":
            return has_permission(user, "catalog.product.delete", request=request)

        return False


# Has Tax Rate Permission
class HasTaxRatePermission(permissions.BasePermission):
    """RBAC permission enforcement for Catalog TaxRate management endpoints."""

    message = "You do not have permission to access or manage tax rates."

    VIEW_CODES = (
        "catalog.category.manage",
        "catalog.product.view",
        "catalog.product.update",
        "pricing.price_list.view",
        "pricing.price_list.manage",
    )
    MANAGE_CODES = (
        "catalog.category.manage",
        "catalog.product.update",
        "pricing.price_list.manage",
    )

    # Permission Check
    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if getattr(user, "is_superuser", False):
            return True

        required = (
            self.VIEW_CODES
            if request.method in permissions.SAFE_METHODS
            else self.MANAGE_CODES
        )
        return any(has_permission(user, code, request=request) for code in required)


# Catalog Product Ordering Filter
class CatalogProductOrderingFilter(filters.OrderingFilter):
    """Supports sorting products by final payable price (with NULLS LAST) and core fields."""

    def filter_queryset(self, request, queryset, view):
        ordering = self.get_ordering(request, queryset, view)
        if not ordering:
            return queryset

        expressions = []
        for item in ordering:
            if item in ("price", "final_price", "min_price"):
                expressions.append(F("annotated_min_price").asc(nulls_last=True))
            elif item in ("-price", "-final_price", "-max_price"):
                expressions.append(F("annotated_max_price").desc(nulls_last=True))
            elif item == "-min_price":
                expressions.append(F("annotated_min_price").desc(nulls_last=True))
            elif item == "max_price":
                expressions.append(F("annotated_max_price").asc(nulls_last=True))
            else:
                expressions.append(item)
        return queryset.order_by(*expressions)


# Get Request Pricing Context
def _get_request_pricing_context(request) -> tuple[dict, str]:
    """Resolve and cache StoreConfig pricing defaults and active currency on request."""
    cached = getattr(request, "_cached_catalog_pricing_ctx", None)
    if cached is not None:
        return cached

    try:
        store_settings = get_store_pricing_settings()
        raw_currency = request.query_params.get("currency")
        active_currency = validate_currency_for_store(
            raw_currency, store_settings=store_settings
        )
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else {"currency": exc.messages}
        raise DRFValidationError(detail) from exc

    result = (store_settings, active_currency)
    request._cached_catalog_pricing_ctx = result
    return result


# Parse Optional Price Param
def _parse_optional_price_param(raw_value: str | None, param_name: str) -> Decimal | None:
    """Strictly parse non-negative finite Decimal price filter query parameters."""
    if raw_value is None or not raw_value.strip():
        return None
    try:
        return to_finite_decimal(raw_value.strip(), param_name)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, "message_dict") else {param_name: exc.messages}
        raise DRFValidationError(detail) from exc


# Build Eligible Price Subquery
def _build_eligible_price_subquery(*, active_currency: str, store_settings: dict):
    """Build correlated ProductPrice queryset computing DB-level final payable price.

    Simple products (no variants) match active product-level pricing (`variant IS NULL`).
    Variant products (with any variants) match only active variants with active pricing.
    """
    inclusive_q = (
        ~Q(is_tax_inclusive=False)
        if store_settings["prices_include_tax"]
        else Q(is_tax_inclusive=True)
    )
    effective_rate = Coalesce(
        "tax_rate__rate_percentage",
        Value(store_settings["default_rate"]),
        output_field=DecimalField(max_digits=5, decimal_places=2),
    )
    final_price_expr = Case(
        When(inclusive_q, then=F("selling_price")),
        default=Round(
            ExpressionWrapper(
                F("selling_price")
                + (
                    F("selling_price")
                    * effective_rate
                    / Value(Decimal("100.00"))
                ),
                output_field=DecimalField(max_digits=18, decimal_places=6),
            ),
            2,
        ),
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )

    return (
        ProductPrice.objects.filter(
            product_id=OuterRef("pk"),
            currency=active_currency,
            is_active=True,
        )
        .annotate(
            _prod_has_variants=Exists(
                ProductVariant.objects.filter(product_id=OuterRef("product_id"))
            ),
            final_price=final_price_expr,
        )
        .filter(
            Q(variant__isnull=False, variant__is_active=True)
            | Q(variant__isnull=True, _prod_has_variants=False)
        )
        .filter(final_price__lte=F("mrp"))
    )


# TAX RATE VIEWSET
@extend_schema_view(
    list=extend_schema(
        tags=["Catalog - Tax Rates"],
        summary="List tax rates",
        parameters=[
            OpenApiParameter(name="is_active", type=bool, description="Filter by active status.", required=False),
            OpenApiParameter(name="code", type=str, description="Filter by exact tax code.", required=False),
            OpenApiParameter(name="search", type=str, description="Search by name, code, or HSN/SAC code.", required=False),
            OpenApiParameter(name="ordering", type=str, description="Order by rate_percentage, name, code, created_at.", required=False),
        ],
    ),
    retrieve=extend_schema(tags=["Catalog - Tax Rates"], summary="Retrieve tax rate"),
    create=extend_schema(tags=["Catalog - Tax Rates"], summary="Create tax rate"),
    update=extend_schema(tags=["Catalog - Tax Rates"], summary="Update tax rate"),
    partial_update=extend_schema(tags=["Catalog - Tax Rates"], summary="Partial update tax rate"),
    destroy=extend_schema(tags=["Catalog - Tax Rates"], summary="Delete unreferenced tax rate"),
)
# Tax Rate View Set
class TaxRateViewSet(viewsets.ModelViewSet):
    """Staff RBAC-protected CRUD API for dynamic reusable TaxRates."""

    queryset = TaxRate.objects.all()
    serializer_class = TaxRateSerializer
    permission_classes = [HasTaxRatePermission]
    pagination_class = CatalogPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["name", "code", "hsn_sac_code"]
    ordering_fields = ["rate_percentage", "name", "code", "created_at"]
    ordering = ["rate_percentage", "name"]

    # Filter Queryset
    def get_queryset(self):
        qs = super().get_queryset()
        code = self.request.query_params.get("code")
        if code:
            qs = qs.filter(code__iexact=code.strip().lower().replace("-", "_"))
        is_active = self.request.query_params.get("is_active")
        if is_active is not None:
            val = is_active.strip().lower()
            if val in ("true", "1"):
                qs = qs.filter(is_active=True)
            elif val in ("false", "0"):
                qs = qs.filter(is_active=False)
        return qs

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except (models.ProtectedError, models.RestrictedError):
            return Response(
                {
                    "error": "tax_rate_in_use",
                    "message": (
                        f"Cannot delete tax rate '{instance.name}' because it is referenced "
                        "by existing product pricing records. Deactivate it instead."
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        tags=["Catalog - Tax Rates"],
        summary="Deactivate a tax rate safely",
        request=None,
        responses={200: TaxRateSerializer},
    )
    @action(detail=True, methods=["post"], url_path="deactivate")
    def deactivate(self, request, pk=None):
        instance = self.get_object()
        if instance.is_active:
            instance.is_active = False
            instance.save()
        return Response(TaxRateSerializer(instance).data, status=status.HTTP_200_OK)


# PRODUCT VIEWSET
@extend_schema_view(
    list=extend_schema(
        tags=["Catalog - Products"],
        summary="List products",
        description=(
            "Retrieves a paginated list of products including dynamic calculated pricing "
            "and variant price ranges. Public clients see active products only; staff with "
            "'catalog.product.view' see all products."
        ),
        parameters=[
            OpenApiParameter(name="category", type=str, description="Filter by Category UUID.", required=False),
            OpenApiParameter(name="brand", type=str, description="Filter by Brand UUID (or 'null').", required=False),
            OpenApiParameter(name="currency", type=str, description="ISO 4217 3-letter currency code (defaults to StoreConfig.currency).", required=False),
            OpenApiParameter(name="min_price", type=str, description="Minimum final payable price filter (inclusive).", required=False),
            OpenApiParameter(name="max_price", type=str, description="Maximum final payable price filter (inclusive).", required=False),
            OpenApiParameter(name="is_active", type=bool, description="Filter by active status (staff only).", required=False),
            OpenApiParameter(name="is_featured", type=bool, description="Filter by featured status.", required=False),
            OpenApiParameter(name="slug", type=str, description="Filter by exact slug.", required=False),
            OpenApiParameter(name="search", type=str, description="Search by name, SKU, slug, or description.", required=False),
            OpenApiParameter(name="ordering", type=str, description="Order by price, -price, name, sku, created_at, -created_at.", required=False),
        ],
    ),
    retrieve=extend_schema(
        tags=["Catalog - Products"],
        summary="Retrieve product detail",
        description="Retrieves full product details including pricing, variant pricing, and gallery images.",
    ),
    create=extend_schema(
        tags=["Catalog - Products"],
        summary="Create product (with optional nested pricing)",
        description="Atomically creates a Product and optional ProductPrice. Requires 'catalog.product.create'.",
    ),
    update=extend_schema(
        tags=["Catalog - Products"],
        summary="Update product (with optional nested pricing)",
        description="Updates product fields and optional nested pricing. Requires 'catalog.product.update'.",
    ),
    partial_update=extend_schema(
        tags=["Catalog - Products"],
        summary="Partial update product (with optional nested pricing)",
        description="Partially updates product fields and optional nested pricing. Requires 'catalog.product.update'.",
    ),
    destroy=extend_schema(
        tags=["Catalog - Products"],
        summary="Delete product",
        description="Safely deletes a product and cleans up image storage. Requires 'catalog.product.delete' permission.",
    ),
)
# Product View Set
class ProductViewSet(viewsets.ModelViewSet):
    """
    Production-ready REST API ViewSet for Product, ProductImage, and integrated Pricing.
    Enforces granular RBAC permissions, single-currency price filtering/sorting,
    and optimized queryset prefetching to eliminate N+1 queries.
    """
    serializer_class = ProductSerializer
    pagination_class = CatalogPagination
    filter_backends = [filters.SearchFilter, CatalogProductOrderingFilter]
    search_fields = ["name", "sku", "slug", "description", "short_description"]
    ordering_fields = [
        "name",
        "sku",
        "created_at",
        "price",
        "final_price",
        "min_price",
        "max_price",
    ]
    ordering = ["-created_at"]

    # Endpoint Permissions
    def get_permissions(self):
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated(), HasProductPermission()]

    def _can_view_all_products(self) -> bool:
        """Determines if the requesting user has privileges to view inactive products."""
        user = self.request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if getattr(user, "is_superuser", False):
            return True
        return has_permission(user, "catalog.product.view", request=self.request)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        store_settings, active_currency = _get_request_pricing_context(self.request)
        context["_store_pricing_settings"] = store_settings
        context["_pricing_currency"] = active_currency
        context["_can_view_all_products"] = self._can_view_all_products()
        return context

    # Filter Queryset
    def get_queryset(self):
        """
        Applies security boundaries, prefetching, price filtering/annotations, and query filters.
        """
        if getattr(self, "swagger_fake_view", False):
            return Product.objects.none()

        can_view_all = self._can_view_all_products()
        store_settings, active_currency = _get_request_pricing_context(self.request)

        base_qs = Product.objects.select_related("category", "brand").prefetch_related(
            "images",
            Prefetch(
                "catalog_prices",
                queryset=ProductPrice.objects.filter(variant__isnull=True).select_related(
                    "tax_rate"
                ),
            ),
            Prefetch(
                "variants",
                queryset=ProductVariant.objects.prefetch_related(
                    "images",
                    Prefetch(
                        "catalog_prices",
                        queryset=ProductPrice.objects.select_related("tax_rate"),
                    ),
                ),
            ),
        )

        if can_view_all:
            qs = base_qs
            is_active_param = self.request.query_params.get("is_active")
            if is_active_param is not None:
                val = is_active_param.strip().lower()
                if val in ("true", "1"):
                    qs = qs.filter(is_active=True)
                elif val in ("false", "0"):
                    qs = qs.filter(is_active=False)
        else:
            valid_cat_ids = _get_public_valid_category_ids()
            qs = base_qs.filter(
                is_active=True,
                category_id__in=valid_cat_ids,
            ).filter(
                Q(brand__isnull=True) | Q(brand__is_active=True)
            )

        eligible_prices = _build_eligible_price_subquery(
            active_currency=active_currency,
            store_settings=store_settings,
        )
        qs = qs.annotate(
            annotated_min_price=Subquery(
                eligible_prices.order_by("final_price").values("final_price")[:1],
                output_field=DecimalField(max_digits=12, decimal_places=2),
            ),
            annotated_max_price=Subquery(
                eligible_prices.order_by("-final_price").values("final_price")[:1],
                output_field=DecimalField(max_digits=12, decimal_places=2),
            ),
        )

        min_price = _parse_optional_price_param(
            self.request.query_params.get("min_price"), "min_price"
        )
        max_price = _parse_optional_price_param(
            self.request.query_params.get("max_price"), "max_price"
        )
        if min_price is not None and max_price is not None and min_price > max_price:
            raise DRFValidationError(
                {"min_price": "min_price cannot be greater than max_price."}
            )
        if min_price is not None or max_price is not None:
            bounded_prices = eligible_prices
            if min_price is not None:
                bounded_prices = bounded_prices.filter(final_price__gte=min_price)
            if max_price is not None:
                bounded_prices = bounded_prices.filter(final_price__lte=max_price)
            qs = qs.filter(Exists(bounded_prices))

        # Category filter
        category_param = self.request.query_params.get("category")
        if category_param:
            qs = qs.filter(category_id=category_param)

        # Brand filter
        brand_param = self.request.query_params.get("brand")
        if brand_param:
            if brand_param.strip().lower() in ("null", "none"):
                qs = qs.filter(brand__isnull=True)
            else:
                qs = qs.filter(brand_id=brand_param)

        # Featured filter
        is_featured_param = self.request.query_params.get("is_featured")
        if is_featured_param is not None:
            val = is_featured_param.strip().lower()
            if val in ("true", "1"):
                qs = qs.filter(is_featured=True)
            elif val in ("false", "0"):
                qs = qs.filter(is_featured=False)

        # Slug exact filter
        slug_param = self.request.query_params.get("slug")
        if slug_param:
            qs = qs.filter(slug=slug_param.strip().lower())

        # Dynamic attribute filtering: ?attr__<attr_code>=<value>
        # Uses @> JSONB containment on PostgreSQL so GIN (jsonb_path_ops) indexes are eligible,
        # falling back cleanly to key transforms on backends without JSON containment (e.g. SQLite).
        supports_json_contains = connection.features.supports_json_field_contains

        def _attr_filter(key: str, target_val) -> Q:
            if supports_json_contains:
                return Q(attributes__contains={key: target_val})
            return Q(**{f"attributes__{key}": target_val})

        for param, val in self.request.query_params.items():
            if param.startswith("attr__"):
                attr_name = param[len("attr__"):].strip().lower().replace("-", "_")
                clean_val = val.strip()
                lower_val = clean_val.lower()
                if lower_val == "true":
                    qs = qs.filter(_attr_filter(attr_name, True))
                elif lower_val == "false":
                    qs = qs.filter(_attr_filter(attr_name, False))
                elif clean_val.lstrip("-").isdigit():
                    qs = qs.filter(
                        _attr_filter(attr_name, int(clean_val))
                        | _attr_filter(attr_name, clean_val)
                    )
                else:
                    decimal_candidate = None
                    if "." in clean_val:
                        try:
                            f_val = float(clean_val)
                            if f_val == f_val and abs(f_val) != float("inf"):
                                decimal_candidate = f_val
                        except ValueError:
                            decimal_candidate = None
                    if decimal_candidate is not None:
                        qs = qs.filter(
                            _attr_filter(attr_name, decimal_candidate)
                            | _attr_filter(attr_name, clean_val)
                        )
                    else:
                        if supports_json_contains:
                            qs = qs.filter(
                                Q(attributes__contains={attr_name: clean_val})
                                | Q(attributes__contains={attr_name: lower_val})
                                | Q(attributes__contains={attr_name: [lower_val]})
                            )
                        else:
                            qs = qs.filter(
                                Q(**{f"attributes__{attr_name}": clean_val})
                                | Q(**{f"attributes__{attr_name}": lower_val})
                            )

        return qs

    def destroy(self, request, *args, **kwargs):
        """
        Deletes a product safely. Handles restricted and protected relations
        by downstream foreign keys (orders, inventory, etc.).
        """
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except (models.ProtectedError, models.RestrictedError):
            return Response(
                {
                    "error": "restricted_deletion",
                    "message": (
                        f"Cannot delete product '{instance.name}' because it is referenced "
                        "by protected downstream records. Mark this product inactive instead."
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)

    # Delete Record
    def perform_destroy(self, instance):
        """Deletes product first (respecting RESTRICT) before removing disk image files."""
        images_to_delete = [img.image for img in instance.images.all() if img.image]
        instance.delete()
        for image_field in images_to_delete:
            image_field.delete(save=False)


    # NESTED PRODUCT IMAGE ACTIONS
    @extend_schema(methods=["GET"], tags=["Catalog - Products"],
                   parameters=[OpenApiParameter("variant", str, description="Variant UUID or null for product images.")],
                   responses={200: ProductImageSerializer(many=True)})
    @extend_schema(methods=["POST"], tags=["Catalog - Products"],
                   request={"multipart/form-data": {
                       "type": "object", "required": ["image"], "properties": {
                           "image": {"type": "string", "format": "binary"},
                           "variant": {"type": "string", "format": "uuid"},
                           "alt_text": {"type": "string"}, "is_primary": {"type": "boolean"},
                           "display_order": {"type": "integer"},
                       },
                   }}, responses={201: ProductImageSerializer})
    @action(detail=True, methods=["get", "post"], url_path="images")
    def images(self, request, pk=None):
        """
        GET: Lists all gallery images for this product.
        POST: Uploads a new product image (requires 'catalog.product.update').
        """
        product = self.get_object()

        if request.method == "GET":
            images = product.images.all()
            variant_param = request.query_params.get("variant")
            if variant_param is not None:
                if variant_param.strip().lower() in ("null", "none", ""):
                    images = images.filter(variant__isnull=True)
                else:
                    images = images.filter(variant_id=variant_param.strip())
            serializer = ProductImageSerializer(images, many=True, context={"request": request})
            return Response(serializer.data)

        # POST: upload image
        serializer = ProductImageSerializer(
            data=request.data,
            context={"request": request, "product": product},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save(product=product)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @extend_schema(
        tags=["Catalog - Products"],
        summary="Update or delete a product image",
        parameters=[
            OpenApiParameter(
                name="image_id",
                type=uuid.UUID,
                location=OpenApiParameter.PATH,
                description="ProductImage UUID.",
            )
        ],
        request=ProductImageSerializer,
        responses={200: ProductImageSerializer, 204: None},
    )
    @action(
        detail=True,
        methods=["patch", "delete"],
        url_path=r"images/(?P<image_id>[^/.]+)",
    )
    def image_detail(self, request, pk=None, image_id=None):
        """
        PATCH: Updates image metadata (alt_text, display_order, is_primary).
        DELETE: Deletes image and cleans up file storage.
        Requires 'catalog.product.update'.
        """
        product = self.get_object()
        image = get_object_or_404(ProductImage, id=image_id, product=product)

        if request.method == "PATCH":
            serializer = ProductImageSerializer(
                image,
                data=request.data,
                partial=True,
                context={"request": request, "product": product},
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)

        # DELETE
        if image.image:
            image.image.delete(save=False)
        image.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        tags=["Catalog - Products"],
        summary="Set primary image for a product",
        parameters=[
            OpenApiParameter(
                name="image_id",
                type=uuid.UUID,
                location=OpenApiParameter.PATH,
                description="ProductImage UUID.",
            )
        ],
        request=None,
        responses={200: ProductImageSerializer},
    )
    @action(
        detail=True,
        methods=["post"],
        url_path=r"images/(?P<image_id>[^/.]+)/set-primary",
    )
    def set_primary_image(self, request, pk=None, image_id=None):
        """
        Atomically marks the specified image as primary within its scope
        (product-level or its variant-level), unmarking only that scope's prior primary.
        Requires 'catalog.product.update'.
        """
        product = self.get_object()
        image = get_object_or_404(ProductImage, id=image_id, product=product)

        image.is_primary = True
        image.save(update_fields=["is_primary", "updated_at"])

        serializer = ProductImageSerializer(image, context={"request": request})
        return Response(serializer.data)

    @extend_schema(methods=["GET"], tags=["Catalog - Products"],
                   responses={200: ProductVariantSerializer(many=True)})
    @extend_schema(methods=["POST"], tags=["Catalog - Products"],
                   request=ProductVariantSerializer, responses={201: ProductVariantSerializer})
    @action(detail=True, methods=["get", "post"], url_path="variants")
    def variants(self, request, pk=None):
        """
        Nested endpoint to list or create variants for this product.
        GET: Public see active variants only; staff see all.
        POST: Requires 'catalog.product.update'.
        """
        product = self.get_object()
        if request.method == "POST":
            serializer = ProductVariantSerializer(
                data=request.data,
                context={**self.get_serializer_context(), "product": product},
            )
            serializer.is_valid(raise_exception=True)
            serializer.save(product=product)
            return Response(serializer.data, status=status.HTTP_201_CREATED)

        variants_qs = product.variants.prefetch_related(
            "images",
            Prefetch("catalog_prices", queryset=ProductPrice.objects.select_related("tax_rate")),
        ).all()
        if not self._can_view_all_products():
            variants_qs = variants_qs.filter(is_active=True)
        serializer = ProductVariantSerializer(
            variants_qs, many=True, context=self.get_serializer_context()
        )
        return Response(serializer.data)

    def _handle_target_pricing(self, request, *, product: Product, variant: ProductVariant | None):
        """Shared handler for GET/PUT/PATCH on product-level and variant-level pricing."""
        store_settings, active_currency = _get_request_pricing_context(request)
        can_view_all = self._can_view_all_products()

        existing_qs = ProductPrice.objects.filter(
            product=product,
            currency=active_currency,
        ).select_related("tax_rate")
        if variant is not None:
            existing_qs = existing_qs.filter(variant=variant)
        else:
            existing_qs = existing_qs.filter(variant__isnull=True)
        existing_price = existing_qs.first()

        if request.method == "GET":
            include_inactive = (
                can_view_all
                and request.query_params.get("include_inactive", "").strip().lower()
                in ("true", "1")
            )
            breakdown = (
                serialize_product_price(
                    existing_price,
                    store_settings=store_settings,
                    include_inactive=include_inactive,
                )
                if existing_price is not None
                else None
            )
            if breakdown is None:
                return Response(
                    {
                        "detail": (
                            f"No {'price' if include_inactive else 'active price'} found "
                            f"in currency '{active_currency}'."
                        )
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )
            return Response(format_pricing_response(breakdown), status=status.HTTP_200_OK)

        # PUT / PATCH upsert
        ctx = dict(self.get_serializer_context())
        req_curr = (
            request.data.get("currency")
            if isinstance(request.data, dict)
            else None
        )
        if req_curr:
            try:
                norm_curr = validate_currency_for_store(
                    req_curr, store_settings=store_settings
                )
            except DjangoValidationError as exc:
                raise DRFValidationError(
                    exc.message_dict if hasattr(exc, "message_dict") else {"currency": exc.messages}
                ) from exc
            target_qs = ProductPrice.objects.filter(
                product=product,
                currency=norm_curr,
            ).select_related("tax_rate")
            target_qs = (
                target_qs.filter(variant=variant)
                if variant is not None
                else target_qs.filter(variant__isnull=True)
            )
            existing_for_write = target_qs.first()
            if existing_for_write is None and existing_price is not None:
                existing_for_write = existing_price
        else:
            existing_for_write = existing_price

        if existing_for_write is not None:
            ctx["existing_price"] = existing_for_write

        serializer = ProductPriceWriteSerializer(data=request.data, context=ctx)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            saved = upsert_product_price(
                product=product,
                variant=variant,
                mrp=data["mrp"],
                selling_price=data["selling_price"],
                currency=data["currency"],
                tax_rate=data.get("tax_rate"),
                is_tax_inclusive=data.get("is_tax_inclusive"),
                is_active=data.get("is_active", True),
            )
        except DjangoValidationError as exc:
            raise DRFValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            ) from exc

        breakdown = serialize_product_price(
            saved,
            store_settings=store_settings,
            include_inactive=True,
        )
        return Response(format_pricing_response(breakdown), status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Catalog - Products"],
        summary="Get or set product-level pricing",
        parameters=[
            OpenApiParameter(name="currency", type=str, description="ISO 4217 currency code (defaults to StoreConfig.currency).", required=False),
            OpenApiParameter(name="include_inactive", type=bool, description="Include inactive prices (staff only).", required=False),
        ],
        request=ProductPriceWriteSerializer,
        responses={200: ProductPriceCalculatedSerializer},
    )
    @action(detail=True, methods=["get", "put", "patch"], url_path="pricing")
    def pricing(self, request, pk=None):
        """Retrieve or upsert product-level (variant=NULL) pricing."""
        product = self.get_object()
        return self._handle_target_pricing(request, product=product, variant=None)

    @extend_schema(
        tags=["Catalog - Products"],
        summary="Get or set variant-level pricing",
        parameters=[
            OpenApiParameter(name="variant_id", type=uuid.UUID, location=OpenApiParameter.PATH, description="ProductVariant UUID."),
            OpenApiParameter(name="currency", type=str, description="ISO 4217 currency code (defaults to StoreConfig.currency).", required=False),
            OpenApiParameter(name="include_inactive", type=bool, description="Include inactive prices (staff only).", required=False),
        ],
        request=ProductPriceWriteSerializer,
        responses={200: ProductPriceCalculatedSerializer},
    )
    @action(
        detail=True,
        methods=["get", "put", "patch"],
        url_path=r"variants/(?P<variant_id>[^/.]+)/pricing",
    )
    def variant_pricing(self, request, pk=None, variant_id=None):
        """Retrieve or upsert pricing for a specific ProductVariant belonging to this Product."""
        product = self.get_object()
        variant_qs = ProductVariant.objects.filter(product=product)
        if not self._can_view_all_products():
            variant_qs = variant_qs.filter(is_active=True)
        variant = get_object_or_404(variant_qs, id=variant_id)
        return self._handle_target_pricing(request, product=product, variant=variant)


# ATTRIBUTE PERMISSION

# Has Attribute Manage Permission
class HasAttributeManagePermission(permissions.BasePermission):
    """
    Grants attribute and category mapping privileges to:
    1. Superusers.
    2. Users with 'catalog.category.manage'.
    SAFE_METHODS are open for catalog browsing.
    """
    message = "You do not have permission to manage catalog attributes (required: 'catalog.category.manage')."

    # Permission Check
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if getattr(user, "is_superuser", False):
            return True
        return has_permission(user, "catalog.category.manage", request=request)


# ATTRIBUTE DEFINITION VIEWSET

@extend_schema_view(
    list=extend_schema(
        tags=["Catalog - Attributes"],
        summary="List attribute definitions",
        description="Retrieves a paginated list of all platform attribute definitions and their options.",
        parameters=[
            OpenApiParameter(name="data_type", type=str, description="Filter by data_type.", required=False),
            OpenApiParameter(name="is_active", type=bool, description="Filter by active status.", required=False),
            OpenApiParameter(name="code", type=str, description="Filter by exact attribute code.", required=False),
            OpenApiParameter(name="search", type=str, description="Search by name or code.", required=False),
        ],
    ),
    retrieve=extend_schema(
        tags=["Catalog - Attributes"],
        summary="Retrieve attribute definition",
    ),
    create=extend_schema(
        tags=["Catalog - Attributes"],
        summary="Create attribute definition",
    ),
    update=extend_schema(
        tags=["Catalog - Attributes"],
        summary="Update attribute definition",
    ),
    destroy=extend_schema(
        tags=["Catalog - Attributes"],
        summary="Delete attribute definition",
    ),
)
# Attribute Definition View Set
class AttributeDefinitionViewSet(viewsets.ModelViewSet):
    """
    API for managing master Attribute Definitions.
    """
    queryset = AttributeDefinition.objects.prefetch_related("options").all()
    serializer_class = AttributeDefinitionSerializer
    permission_classes = [HasAttributeManagePermission]
    pagination_class = CatalogPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["name", "code", "description"]
    ordering_fields = ["name", "code", "data_type", "created_at"]
    ordering = ["name"]

    # Filter Queryset
    def get_queryset(self):
        qs = super().get_queryset()
        data_type = self.request.query_params.get("data_type")
        if data_type:
            qs = qs.filter(data_type=data_type.strip().lower())
        code = self.request.query_params.get("code")
        if code:
            qs = qs.filter(code=code.strip().lower())
        is_active = self.request.query_params.get("is_active")
        if is_active is not None:
            val = is_active.strip().lower()
            if val in ("true", "1"):
                qs = qs.filter(is_active=True)
            elif val in ("false", "0"):
                qs = qs.filter(is_active=False)
        return qs


# ============================================================================
# ATTRIBUTE OPTION VIEWSET
# ============================================================================

@extend_schema_view(
    list=extend_schema(
        tags=["Catalog - Attribute Options"],
        summary="List attribute options",
        parameters=[
            OpenApiParameter(name="attribute", type=str, description="Filter by AttributeDefinition UUID.", required=False),
            OpenApiParameter(name="is_active", type=bool, description="Filter by active status.", required=False),
        ],
    ),
    retrieve=extend_schema(tags=["Catalog - Attribute Options"], summary="Retrieve option detail"),
    create=extend_schema(tags=["Catalog - Attribute Options"], summary="Create option for attribute"),
    update=extend_schema(tags=["Catalog - Attribute Options"], summary="Update option"),
    destroy=extend_schema(tags=["Catalog - Attribute Options"], summary="Delete option"),
)
# Attribute Option View Set
class AttributeOptionViewSet(viewsets.ModelViewSet):
    """
    API for managing options for Select/MultiSelect attributes.
    """
    queryset = AttributeOption.objects.select_related("attribute").all()
    serializer_class = AttributeOptionSerializer
    permission_classes = [HasAttributeManagePermission]
    pagination_class = CatalogPagination
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ["display_order", "label", "created_at"]
    ordering = ["display_order", "label"]

    # Filter Queryset
    def get_queryset(self):
        qs = super().get_queryset()
        attr_id = self.request.query_params.get("attribute")
        if attr_id:
            qs = qs.filter(attribute_id=attr_id)
        is_active = self.request.query_params.get("is_active")
        if is_active is not None:
            val = is_active.strip().lower()
            if val in ("true", "1"):
                qs = qs.filter(is_active=True)
            elif val in ("false", "0"):
                qs = qs.filter(is_active=False)
        return qs


# ============================================================================
# CATEGORY ATTRIBUTE VIEWSET
# ============================================================================

@extend_schema_view(
    list=extend_schema(
        tags=["Catalog - Category Attributes"],
        summary="List category attribute mappings",
        parameters=[
            OpenApiParameter(name="category", type=str, description="Filter by Category UUID.", required=False),
            OpenApiParameter(name="attribute", type=str, description="Filter by Attribute UUID.", required=False),
            OpenApiParameter(name="is_filterable", type=bool, description="Filter by filterable status.", required=False),
            OpenApiParameter(name="is_variant_attribute", type=bool, description="Filter by variant status.", required=False),
        ],
    ),
    retrieve=extend_schema(tags=["Catalog - Category Attributes"], summary="Retrieve mapping detail"),
    create=extend_schema(tags=["Catalog - Category Attributes"], summary="Map attribute to category"),
    update=extend_schema(tags=["Catalog - Category Attributes"], summary="Update mapping configuration"),
    destroy=extend_schema(tags=["Catalog - Category Attributes"], summary="Remove attribute from category"),
)
# Category Attribute View Set
class CategoryAttributeViewSet(viewsets.ModelViewSet):
    """
    API for managing Category-Attribute mappings.
    """
    queryset = CategoryAttribute.objects.select_related("category", "attribute").prefetch_related("attribute__options").all()
    serializer_class = CategoryAttributeSerializer
    permission_classes = [HasAttributeManagePermission]
    pagination_class = CatalogPagination
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ["display_order", "created_at"]
    ordering = ["display_order", "created_at"]

    # Filter Queryset
    def get_queryset(self):
        qs = super().get_queryset()
        cat_id = self.request.query_params.get("category")
        if cat_id:
            qs = qs.filter(category_id=cat_id)
        attr_id = self.request.query_params.get("attribute")
        if attr_id:
            qs = qs.filter(attribute_id=attr_id)
        is_filterable = self.request.query_params.get("is_filterable")
        if is_filterable is not None:
            val = is_filterable.strip().lower()
            if val in ("true", "1"):
                qs = qs.filter(is_filterable=True)
            elif val in ("false", "0"):
                qs = qs.filter(is_filterable=False)
        is_variant = self.request.query_params.get("is_variant_attribute")
        if is_variant is not None:
            val = is_variant.strip().lower()
            if val in ("true", "1"):
                qs = qs.filter(is_variant_attribute=True)
            elif val in ("false", "0"):
                qs = qs.filter(is_variant_attribute=False)
        return qs


# ============================================================================
# PRODUCT VARIANT VIEWSET
# ============================================================================

@extend_schema_view(
    list=extend_schema(
        tags=["Catalog - Product Variants"],
        summary="List product variants",
        parameters=[
            OpenApiParameter(name="product", type=str, description="Filter by Product UUID.", required=False),
            OpenApiParameter(name="sku", type=str, description="Filter by exact variant SKU.", required=False),
            OpenApiParameter(name="is_active", type=bool, description="Filter by active status (staff only).", required=False),
        ],
    ),
    retrieve=extend_schema(tags=["Catalog - Product Variants"], summary="Retrieve variant detail"),
    create=extend_schema(tags=["Catalog - Product Variants"], summary="Create product variant"),
    update=extend_schema(tags=["Catalog - Product Variants"], summary="Update product variant"),
    destroy=extend_schema(tags=["Catalog - Product Variants"], summary="Delete product variant"),
)
# Product Variant View Set
class ProductVariantViewSet(viewsets.ModelViewSet):
    """
    API for managing purchasable Product Variants.
    """
    serializer_class = ProductVariantSerializer
    permission_classes = [HasProductPermission]
    pagination_class = CatalogPagination
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ["display_order", "sku", "created_at"]
    ordering = ["display_order", "-created_at"]

    def _can_view_all(self) -> bool:
        user = self.request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if getattr(user, "is_superuser", False):
            return True
        return has_permission(user, "catalog.product.view", request=self.request)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        store_settings, active_currency = _get_request_pricing_context(self.request)
        context["_store_pricing_settings"] = store_settings
        context["_pricing_currency"] = active_currency
        context["_can_view_all_products"] = self._can_view_all()
        return context

    # Filter Queryset
    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ProductVariant.objects.none()

        base_qs = ProductVariant.objects.select_related(
            "product", "product__category"
        ).prefetch_related(
            "images",
            Prefetch("catalog_prices", queryset=ProductPrice.objects.select_related("tax_rate")),
        )
        if self._can_view_all():
            qs = base_qs
            is_active_param = self.request.query_params.get("is_active")
            if is_active_param is not None:
                val = is_active_param.strip().lower()
                if val in ("true", "1"):
                    qs = qs.filter(is_active=True)
                elif val in ("false", "0"):
                    qs = qs.filter(is_active=False)
        else:
            valid_cat_ids = _get_public_valid_category_ids()
            qs = base_qs.filter(
                is_active=True,
                product__is_active=True,
                product__category_id__in=valid_cat_ids,
            )

        prod_id = self.request.query_params.get("product")
        if prod_id:
            qs = qs.filter(product_id=prod_id)

        sku = self.request.query_params.get("sku")
        if sku:
            qs = qs.filter(sku__iexact=sku.strip())

        return qs

    def destroy(self, request, *args, **kwargs):
        """Delete a variant safely, returning 409 Conflict when protected by pricing or inventory."""
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except (models.ProtectedError, models.RestrictedError):
            return Response(
                {
                    "error": "restricted_deletion",
                    "message": (
                        f"Cannot delete variant '{instance.sku}' because it is referenced "
                        "by protected downstream records. Mark it inactive instead."
                    ),
                },
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


