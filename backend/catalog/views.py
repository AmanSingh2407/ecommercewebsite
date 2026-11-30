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

from django.db import models, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiParameter
from rest_framework import filters, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from authorization.services import has_permission
from .models import Category, Brand, Product, ProductImage
from .serializers import (
    CategorySerializer,
    BrandSerializer,
    ProductSerializer,
    ProductImageSerializer,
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
def _get_public_valid_category_ids() -> set:
    """
    Computes category IDs that are active and whose entire ancestor chain is active.
    Prevents public exposure of products nested under any inactive ancestor.
    """
    categories = Category.objects.all().only("id", "parent_id", "is_active")
    cats_map = {c.id: (c.parent_id, c.is_active) for c in categories}
    valid_ids = set()

    for cat_id, (parent_id, is_active) in cats_map.items():
        if not is_active:
            continue
        curr_parent = parent_id
        is_chain_active = True
        visited = {cat_id}
        while curr_parent:
            if curr_parent in visited or curr_parent not in cats_map:
                is_chain_active = False
                break
            visited.add(curr_parent)
            p_parent, p_active = cats_map[curr_parent]
            if not p_active:
                is_chain_active = False
                break
            curr_parent = p_parent
        if is_chain_active:
            valid_ids.add(cat_id)

    return valid_ids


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

        if request.method == "POST":
            return has_permission(user, "catalog.product.create", request=request)
        elif request.method in ("PUT", "PATCH"):
            return has_permission(user, "catalog.product.update", request=request)
        elif request.method == "DELETE":
            return has_permission(user, "catalog.product.delete", request=request)

        return False


# PRODUCT VIEWSET
@extend_schema_view(
    list=extend_schema(
        tags=["Catalog - Products"],
        summary="List products",
        description=(
            "Retrieves a paginated list of products. "
            "Public clients see active products only (where category and ancestors are also active). "
            "Staff with 'catalog.product.view' see all products and can filter by is_active."
        ),
        parameters=[
            OpenApiParameter(name="category", type=str, description="Filter by Category UUID.", required=False),
            OpenApiParameter(name="brand", type=str, description="Filter by Brand UUID (or 'null').", required=False),
            OpenApiParameter(name="is_active", type=bool, description="Filter by active status (staff only).", required=False),
            OpenApiParameter(name="is_featured", type=bool, description="Filter by featured status.", required=False),
            OpenApiParameter(name="slug", type=str, description="Filter by exact slug.", required=False),
            OpenApiParameter(name="search", type=str, description="Search by name, SKU, slug, or description.", required=False),
            OpenApiParameter(name="ordering", type=str, description="Order by name, sku, created_at, -created_at.", required=False),
        ],
    ),
    retrieve=extend_schema(
        tags=["Catalog - Products"],
        summary="Retrieve product detail",
        description="Retrieves full product details including images and primary image.",
    ),
    create=extend_schema(
        tags=["Catalog - Products"],
        summary="Create product",
        description="Creates a new product. Requires 'catalog.product.create' permission.",
    ),
    update=extend_schema(
        tags=["Catalog - Products"],
        summary="Update product",
        description="Updates all product fields. Requires 'catalog.product.update' permission.",
    ),
    partial_update=extend_schema(
        tags=["Catalog - Products"],
        summary="Partial update product",
        description="Partially updates product fields. Requires 'catalog.product.update' permission.",
    ),
    destroy=extend_schema(
        tags=["Catalog - Products"],
        summary="Delete product",
        description="Safely deletes a product and cleans up image storage. Requires 'catalog.product.delete' permission.",
    ),
)
class ProductViewSet(viewsets.ModelViewSet):
    """
    Production-ready REST API ViewSet for Product and ProductImage management.
    Enforces granular RBAC permissions, zero pricing/stock coupling,
    and optimized queries with prefetching.
    """
    serializer_class = ProductSerializer
    pagination_class = CatalogPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["name", "sku", "slug", "description", "short_description"]
    ordering_fields = ["name", "sku", "created_at"]
    ordering = ["-created_at"]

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

    def get_queryset(self):
        """
        Applies security boundaries and query filters:
        - Public clients: restricted strictly to active products (is_active=True)
          whose category and all ancestor categories are active, and brand is active (or null).
        - Authorized staff with 'catalog.product.view': view all products and filter by is_active.
        - Performance: select_related('category', 'brand') and prefetch_related('images').
        """
        can_view_all = self._can_view_all_products()
        base_qs = Product.objects.select_related("category", "brand").prefetch_related("images")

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

        return qs

    def destroy(self, request, *args, **kwargs):
        """
        Deletes a product safely. Handles models.RestrictedError if protected
        by downstream foreign keys (orders, inventory, etc.).
        """
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except models.RestrictedError:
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

    def perform_destroy(self, instance):
        """Cleans up physical image files from disk upon deletion."""
        for img in instance.images.all():
            if img.image:
                img.image.delete(save=False)
        instance.delete()


    # NESTED PRODUCT IMAGE ACTIONS
    @action(detail=True, methods=["get", "post"], url_path="images")
    def images(self, request, pk=None):
        """
        GET: Lists all gallery images for this product.
        POST: Uploads a new product image (requires 'catalog.product.update').
        """
        product = self.get_object()

        if request.method == "GET":
            images = product.images.all()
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

    @action(
        detail=True,
        methods=["post"],
        url_path=r"images/(?P<image_id>[^/.]+)/set-primary",
    )
    def set_primary_image(self, request, pk=None, image_id=None):
        """
        Atomically marks the specified image as primary, unmarking any previous primary image.
        Requires 'catalog.product.update'.
        """
        product = self.get_object()
        image = get_object_or_404(ProductImage, id=image_id, product=product)

        with transaction.atomic():
            ProductImage.objects.filter(product=product, is_primary=True).exclude(pk=image.pk).update(is_primary=False)
            image.is_primary = True
            image.save()

        serializer = ProductImageSerializer(image, context={"request": request})
        return Response(serializer.data)

