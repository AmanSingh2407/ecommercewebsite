"""
MindManthan Universal E-Commerce Backend — Catalog Serializers
Module: catalog.serializers
Technology: Django REST Framework (DRF)

Provides production-ready serializers for:
1. CategorySerializer (nested hierarchies, circular prevention, active parent validation)
2. BrandSerializer (manufacturer/brand profiles, slug & website validation)
3. ProductImageSerializer (gallery management, format/size validation, primary constraint)
4. ProductSerializer (universal catalog entity, SKU normalization, JSON attributes)

Follows Dedicated Installation Architecture:
- Zero multi-tenancy or tenant-filtering coupling.
- Clean separation of concerns: Pricing and Inventory remain decoupled.
"""

from rest_framework import serializers

from .models import Category, Brand, Product, ProductImage

ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif", "avif"}
MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB



# CATEGORY SERIALIZER
class CategorySerializer(serializers.ModelSerializer):
    """
    Universal Category serializer supporting nested subcategories.
    Enforces self-parent prevention, ancestor circularity detection,
    and active-parent validation.
    """

    parent = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        required=False,
        allow_null=True,
        help_text="UUID of parent category for nested hierarchy. Set null for root category.",
    )
    parent_name = serializers.CharField(
        source="parent.name",
        read_only=True,
        default=None,
        help_text="Human-readable name of the parent category.",
    )
    parent_slug = serializers.CharField(
        source="parent.slug",
        read_only=True,
        default=None,
        help_text="URL slug of the parent category.",
    )
    ancestors = serializers.SerializerMethodField(
        read_only=True,
        help_text="Ordered list of ancestor categories from root to immediate parent.",
    )
    slug = serializers.SlugField(
        max_length=255,
        required=False,
        allow_blank=True,
        help_text="Unique URL slug. Auto-generated from name if omitted.",
    )

    class Meta:
        model = Category
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "image",
            "parent",
            "parent_name",
            "parent_slug",
            "ancestors",
            "is_active",
            "display_order",
            "seo_title",
            "seo_description",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_ancestors(self, obj) -> list[dict]:
        """Returns breadcrumb-ready ancestor chain for navigation."""
        return [
            {"id": str(ancestor.id), "name": ancestor.name, "slug": ancestor.slug}
            for ancestor in obj.get_ancestors()
        ]

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Category name cannot be blank.")
        return value

    def validate_slug(self, value: str) -> str:
        if value:
            value = value.strip().lower()
            qs = Category.objects.filter(slug=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(f"A category with slug '{value}' already exists.")
        return value

    def validate_parent(self, value: Category | None) -> Category | None:
        """
        Validates parent relationship:
        1. Prevent self-parenting.
        2. Prevent circular reference (assigning a descendant as parent).
        """
        if value and self.instance:
            # 1. Prevent self-parenting
            if value.pk == self.instance.pk:
                raise serializers.ValidationError("A category cannot be its own parent.")

            # 2. Prevent circular hierarchy (ensure proposed parent is not a descendant)
            current_ancestor = value
            visited = set()
            while current_ancestor is not None:
                if current_ancestor.pk == self.instance.pk:
                    raise serializers.ValidationError(
                        f"Circular hierarchy detected: Cannot set '{value.name}' as parent "
                        f"because it is already a descendant of '{self.instance.name}'."
                    )
                if current_ancestor.pk in visited:
                    break
                visited.add(current_ancestor.pk)
                current_ancestor = current_ancestor.parent

        return value

    def validate(self, data: dict) -> dict:
        """
        Cross-field validation:
        1. Ensures an active category cannot be assigned to an inactive parent.
        """
        parent = data.get("parent", self.instance.parent if self.instance else None)
        is_active = data.get("is_active", self.instance.is_active if self.instance else True)

        if parent and not parent.is_active and is_active:
            raise serializers.ValidationError({
                "parent": (
                    f"Cannot assign inactive parent category '{parent.name}' to an active category. "
                    "Either activate the parent category first or set this category to inactive."
                )
            })

        return data


# BRAND SERIALIZER
class BrandSerializer(serializers.ModelSerializer):
    """
    Brand / Manufacturer serializer.
    Handles brand profile details, logo validation, and URL slug uniqueness.
    """

    slug = serializers.SlugField(
        max_length=255,
        required=False,
        allow_blank=True,
        help_text="Unique URL slug. Auto-generated from name if omitted.",
    )
    products_count = serializers.IntegerField(
        source="products.count",
        read_only=True,
        help_text="Total number of products associated with this brand.",
    )

    class Meta:
        model = Brand
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "logo",
            "website",
            "is_active",
            "products_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "products_count", "created_at", "updated_at"]

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Brand name cannot be blank.")
        return value

    def validate_slug(self, value: str) -> str:
        if value:
            value = value.strip().lower()
            qs = Brand.objects.filter(slug=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(f"A brand with slug '{value}' already exists.")
        return value

    def validate_logo(self, value):
        if value:
            ext = value.name.split(".")[-1].lower() if "." in value.name else ""
            if ext not in ALLOWED_IMAGE_EXTENSIONS:
                raise serializers.ValidationError(
                    f"Unsupported image format '.{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}."
                )
            if value.size > MAX_IMAGE_SIZE_BYTES:
                raise serializers.ValidationError("Logo image file size cannot exceed 10 MB.")
        return value

    def validate_website(self, value: str) -> str:
        if value:
            value = value.strip()
        return value



# PRODUCT IMAGE SERIALIZER
class ProductImageSerializer(serializers.ModelSerializer):
    """
    Product gallery image serializer.
    Validates file formats, sizes, and respects the primary-image constraint.
    """

    product = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(),
        required=False,
        help_text="Product UUID to which this image belongs.",
    )

    class Meta:
        model = ProductImage
        fields = [
            "id",
            "product",
            "image",
            "alt_text",
            "is_primary",
            "display_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
        # Allow model atomic save() to unmark previous primary images and rely on
        # database UniqueConstraint 'unique_primary_image_per_product'.
        validators = []

    def validate_image(self, value):
        ext = value.name.split(".")[-1].lower() if "." in value.name else ""
        if ext not in ALLOWED_IMAGE_EXTENSIONS:
            raise serializers.ValidationError(
                f"Unsupported image format '.{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}."
            )
        if value.size > MAX_IMAGE_SIZE_BYTES:
            raise serializers.ValidationError("Product image file size cannot exceed 10 MB.")
        return value

    def validate_alt_text(self, value: str) -> str:
        return value.strip() if value else ""

    def validate(self, data: dict) -> dict:
        """
        Validates product reference presence on creation (from data, instance, or context).
        """
        product = (
            data.get("product")
            or (self.instance.product if self.instance else None)
            or self.context.get("product")
        )
        if not product and not self.instance:
            raise serializers.ValidationError({"product": "Product reference is required."})
        return data



# PRODUCT SERIALIZER
class ProductSerializer(serializers.ModelSerializer):
    """
    Universal Product serializer for any retail vertical.
    Enforces SKU normalization, JSON attributes validation,
    and active category/brand reference checks.
    Includes nested read-only product images.
    """

    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        help_text="Primary category UUID assignment.",
    )
    category_name = serializers.CharField(
        source="category.name",
        read_only=True,
        help_text="Human-readable primary category name.",
    )
    brand = serializers.PrimaryKeyRelatedField(
        queryset=Brand.objects.all(),
        required=False,
        allow_null=True,
        help_text="Optional manufacturer or brand UUID.",
    )
    brand_name = serializers.CharField(
        source="brand.name",
        read_only=True,
        default=None,
        help_text="Human-readable brand name.",
    )
    images = ProductImageSerializer(
        many=True,
        read_only=True,
        help_text="List of gallery images associated with this product.",
    )
    primary_image = serializers.SerializerMethodField(
        read_only=True,
        help_text="Primary thumbnail image details for cards and listings.",
    )
    slug = serializers.SlugField(
        max_length=255,
        required=False,
        allow_blank=True,
        help_text="Unique SEO URL slug. Auto-generated from name if omitted.",
    )

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "sku",
            "short_description",
            "description",
            "category",
            "category_name",
            "brand",
            "brand_name",
            "attributes",
            "images",
            "primary_image",
            "is_active",
            "is_featured",
            "seo_title",
            "seo_description",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "category_name",
            "brand_name",
            "images",
            "primary_image",
            "created_at",
            "updated_at",
        ]

    def get_primary_image(self, obj) -> dict | None:
        """Returns the primary image representation or the first available image."""
        if hasattr(obj, "_prefetched_objects_cache") and "images" in obj._prefetched_objects_cache:
            images = list(obj._prefetched_objects_cache["images"])
            primary = next((img for img in images if img.is_primary), None)
            if not primary and images:
                primary = sorted(
                    images,
                    key=lambda img: (
                        img.display_order,
                        -img.created_at.timestamp() if img.created_at else 0,
                    ),
                )[0]
        else:
            primary = obj.images.filter(is_primary=True).first()
            if not primary:
                primary = obj.images.order_by("display_order", "-created_at").first()

        if primary:
            request = self.context.get("request")
            image_url = primary.image.url if primary.image else None
            if image_url and request:
                image_url = request.build_absolute_uri(image_url)
            return {
                "id": str(primary.id),
                "image": image_url,
                "alt_text": primary.alt_text,
                "is_primary": primary.is_primary,
            }
        return None

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Product name cannot be blank.")
        return value

    def validate_sku(self, value: str) -> str:
        """
        Normalizes SKU to uppercase and trimmed string, matching model behavior.
        Enforces SKU uniqueness across the catalog.
        """
        value = value.strip().upper()
        if not value:
            raise serializers.ValidationError("SKU cannot be blank.")

        qs = Product.objects.filter(sku__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(f"A product with SKU '{value}' already exists.")

        return value

    def validate_slug(self, value: str) -> str:
        if value:
            value = value.strip().lower()
            qs = Product.objects.filter(slug=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(f"A product with slug '{value}' already exists.")
        return value

    def validate_attributes(self, value) -> dict:
        """
        Validates that product attributes are a JSON object (dictionary)
        with valid non-empty string keys.
        """
        if value is None:
            return {}

        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Product attributes must be a JSON object (dictionary)."
            )

        for k in value.keys():
            if not isinstance(k, str) or not k.strip():
                raise serializers.ValidationError("Attribute keys must be non-empty strings.")

        return value

    def validate_category(self, value: Category) -> Category:
        """Ensures that the assigned category is active."""
        if not value.is_active:
            raise serializers.ValidationError(
                f"Cannot assign inactive category '{value.name}' to a product."
            )
        return value

    def validate_brand(self, value: Brand | None) -> Brand | None:
        """Ensures that the assigned brand (if provided) is active."""
        if value and not value.is_active:
            raise serializers.ValidationError(
                f"Cannot assign inactive brand '{value.name}' to a product."
            )
        return value
