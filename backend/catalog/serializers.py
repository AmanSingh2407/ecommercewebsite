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

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import (
    Category,
    Brand,
    Product,
    ProductImage,
    AttributeDefinition,
    AttributeOption,
    CategoryAttribute,
    ProductVariant,
)
from .services import DynamicAttributeValidationService

ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif", "avif"}
MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB



# ATTRIBUTE OPTION SERIALIZER

class AttributeOptionSerializer(serializers.ModelSerializer):
    """
    Serializer for predefined options of Select/MultiSelect attributes.
    """

    attribute = serializers.PrimaryKeyRelatedField(
        queryset=AttributeDefinition.objects.all(),
        required=False,
        help_text="Parent AttributeDefinition UUID.",
    )

    class Meta:
        model = AttributeOption
        fields = [
            "id",
            "attribute",
            "label",
            "value",
            "display_order",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_value(self, value: str) -> str:
        value = value.strip().lower().replace("-", "_")
        if not value:
            raise serializers.ValidationError("Option value cannot be blank.")
        return value

    def validate(self, data: dict) -> dict:
        attr = data.get("attribute") or (self.instance.attribute if self.instance else None) or self.context.get("attribute")
        val = data.get("value") or (self.instance.value if self.instance else None)
        if attr and val:
            qs = AttributeOption.objects.filter(attribute=attr, value=val)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"value": f"An option with value '{val}' already exists for attribute '{attr.name}'."}
                )
        return data


# ATTRIBUTE DEFINITION SERIALIZER

class AttributeDefinitionSerializer(serializers.ModelSerializer):
    """
    Serializer for AttributeDefinition master registry.
    Includes nested active and inactive options.
    """

    options = AttributeOptionSerializer(many=True, read_only=True)
    code = serializers.SlugField(
        max_length=100,
        required=False,
        allow_blank=True,
        help_text="Unique stable code (e.g. 'ram', 'color'). Auto-generated from name if omitted.",
    )

    class Meta:
        model = AttributeDefinition
        fields = [
            "id",
            "name",
            "code",
            "data_type",
            "description",
            "unit",
            "is_active",
            "options",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "options", "created_at", "updated_at"]

    def validate_code(self, value: str) -> str:
        if value:
            value = value.strip().lower().replace("-", "_")
            qs = AttributeDefinition.objects.filter(code=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(f"Attribute code '{value}' is already taken.")
        return value



# CATEGORY ATTRIBUTE MAPPING SERIALIZER

class CategoryAttributeSerializer(serializers.ModelSerializer):
    """
    Serializer for mapping Attributes to Categories.
    """

    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        help_text="Category UUID.",
    )
    category_name = serializers.CharField(source="category.name", read_only=True)
    attribute = serializers.PrimaryKeyRelatedField(
        queryset=AttributeDefinition.objects.all(),
        help_text="AttributeDefinition UUID.",
    )
    attribute_name = serializers.CharField(source="attribute.name", read_only=True)
    attribute_code = serializers.CharField(source="attribute.code", read_only=True)
    data_type = serializers.CharField(source="attribute.data_type", read_only=True)
    unit = serializers.CharField(source="attribute.unit", read_only=True)
    options = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = CategoryAttribute
        fields = [
            "id",
            "category",
            "category_name",
            "attribute",
            "attribute_name",
            "attribute_code",
            "data_type",
            "unit",
            "is_required",
            "is_filterable",
            "is_searchable",
            "is_variant_attribute",
            "display_order",
            "validation_config",
            "options",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "category_name",
            "attribute_name",
            "attribute_code",
            "data_type",
            "unit",
            "options",
            "created_at",
            "updated_at",
        ]

    def get_options(self, obj) -> list[dict]:
        """Returns active options for Select/MultiSelect attributes."""
        if obj.attribute.data_type in (
            AttributeDefinition.DataType.SELECT,
            AttributeDefinition.DataType.MULTISELECT,
        ):
            return [
                {
                    "id": str(opt.id),
                    "label": opt.label,
                    "value": opt.value,
                    "display_order": opt.display_order,
                }
                for opt in obj.attribute.options.filter(is_active=True).order_by("display_order", "label")
            ]
        return []

    def validate(self, data: dict) -> dict:
        cat = data.get("category") or (self.instance.category if self.instance else None)
        attr = data.get("attribute") or (self.instance.attribute if self.instance else None)
        if cat and attr:
            qs = CategoryAttribute.objects.filter(category=cat, attribute=attr)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"attribute": f"Attribute '{attr.name}' is already mapped to category '{cat.name}'."}
                )
        return data



# CATEGORY CONFIGURATION SERIALIZER (FOR DYNAMIC FRONTEND FORM GENERATION)

class CategoryConfigurationAttributeSerializer(serializers.Serializer):
    """Attribute specification item within category configuration."""

    id = serializers.UUIDField(source="attribute.id")
    name = serializers.CharField(source="attribute.name")
    code = serializers.CharField(source="attribute.code")
    data_type = serializers.CharField(source="attribute.data_type")
    unit = serializers.CharField(source="attribute.unit")
    description = serializers.CharField(source="attribute.description")
    is_required = serializers.BooleanField()
    is_filterable = serializers.BooleanField()
    is_searchable = serializers.BooleanField()
    is_variant_attribute = serializers.BooleanField()
    display_order = serializers.IntegerField()
    validation_config = serializers.DictField()
    options = serializers.SerializerMethodField()

    def get_options(self, obj) -> list[dict]:
        if obj.attribute.data_type in (
            AttributeDefinition.DataType.SELECT,
            AttributeDefinition.DataType.MULTISELECT,
        ):
            return [
                {
                    "id": str(opt.id),
                    "label": opt.label,
                    "value": opt.value,
                    "display_order": opt.display_order,
                }
                for opt in obj.attribute.options.filter(is_active=True).order_by("display_order", "label")
            ]
        return []


class CategoryConfigurationSerializer(serializers.Serializer):
    """
    Returns full dynamic product creation form configuration for a category.
    Frontend consumes this payload to dynamically render all input widgets,
    validation rules, units, and dropdown options.
    """

    category_id = serializers.UUIDField(source="id")
    category_name = serializers.CharField(source="name")
    category_slug = serializers.CharField(source="slug")
    attributes = serializers.SerializerMethodField()

    def get_attributes(self, obj) -> list[dict]:
        cat_attrs = (
            CategoryAttribute.objects.filter(category=obj, attribute__is_active=True)
            .select_related("attribute")
            .prefetch_related("attribute__options")
            .order_by("display_order", "created_at")
        )
        return CategoryConfigurationAttributeSerializer(cat_attrs, many=True).data


# PRODUCT VARIANT SERIALIZER

class ProductVariantSerializer(serializers.ModelSerializer):
    """
    Serializer for purchasable ProductVariant combinations.
    Validates variant attributes against category variant specifications,
    enforces active options, and prevents duplicate combinations.
    """

    product = serializers.PrimaryKeyRelatedField(
        queryset=Product.objects.all(),
        required=False,
        help_text="Product to which this variant belongs.",
    )
    product_name = serializers.CharField(source="product.name", read_only=True)
    images = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ProductVariant
        fields = [
            "id",
            "product",
            "product_name",
            "sku",
            "attributes",
            "combination_key",
            "is_active",
            "display_order",
            "images",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "product_name",
            "combination_key",
            "images",
            "created_at",
            "updated_at",
        ]

    def get_images(self, obj) -> list[dict]:
        request = self.context.get("request")
        return [
            {
                "id": str(img.id),
                "image": request.build_absolute_uri(img.image.url) if request and img.image else (img.image.url if img.image else None),
                "alt_text": img.alt_text,
                "is_primary": img.is_primary,
                "display_order": img.display_order,
            }
            for img in obj.images.all()
        ]

    def validate_sku(self, value: str) -> str:
        value = value.strip().upper()
        if not value:
            raise serializers.ValidationError("Variant SKU cannot be blank.")
        qs = ProductVariant.objects.filter(sku__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(f"A product variant with SKU '{value}' already exists.")
        return value

    def validate(self, data: dict) -> dict:
        product = data.get("product") or (self.instance.product if self.instance else None) or self.context.get("product")
        if not product and not self.instance:
            raise serializers.ValidationError({"product": "Product reference is required."})

        # Validate variant attributes
        attributes = data.get("attributes")
        if attributes is None and self.instance:
            attributes = self.instance.attributes
        if attributes is not None:
            try:
                validated_attrs = DynamicAttributeValidationService.validate_variant_attributes(
                    product=product,
                    variant_attributes=attributes,
                    variant_instance=self.instance,
                )
                data["attributes"] = validated_attrs
            except DjangoValidationError as exc:
                raise serializers.ValidationError(
                    {"attributes": exc.message_dict if hasattr(exc, "message_dict") else exc.messages}
                )

        return data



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
    Handles brand profile details, optional website URL, logo validation,
    and URL slug uniqueness.
    """

    slug = serializers.SlugField(
        max_length=255,
        required=False,
        allow_blank=True,
        help_text="Unique URL slug. Auto-generated from name if omitted.",
    )
    description = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        help_text="Optional detailed brand background or manufacturer overview.",
    )
    website = serializers.URLField(
        max_length=500,
        required=False,
        allow_blank=True,
        allow_null=True,
        help_text="Optional official brand website URL.",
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

    def validate_description(self, value: str | None) -> str:
        if value is None:
            return ""
        return value.strip()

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

    def validate_website(self, value: str | None) -> str:
        if value is None:
            return ""
        return value.strip()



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
    variants = ProductVariantSerializer(
        many=True,
        read_only=True,
        help_text="List of purchasable product variants.",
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
            "variants",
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
            "variants",
            "images",
            "primary_image",
            "created_at",
            "updated_at",
        ]

    def to_internal_value(self, data):
        """Normalize empty brand string ('') to None so unbranded products succeed seamlessly."""
        if isinstance(data, dict) and isinstance(data.get("brand"), str) and not data.get("brand").strip():
            data = data.copy()
            data["brand"] = None
        return super().to_internal_value(data)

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

    def validate(self, data: dict) -> dict:
        """
        Cross-field dynamic attribute validation:
        If category has configured CategoryAttributes, validates incoming attributes
        against attribute definitions, data types, active options, and PATCH semantics.
        """
        category = data.get("category") or (self.instance.category if self.instance else None)
        if category:
            has_configured_attrs = CategoryAttribute.objects.filter(
                category=category,
                attribute__is_active=True,
            ).exists()
            if has_configured_attrs:
                incoming_attrs = data.get("attributes")
                existing_attrs = self.instance.attributes if self.instance else {}
                is_patch = self.partial if hasattr(self, "partial") else False

                # If creating or if attributes is explicitly passed on update
                if incoming_attrs is not None or not self.instance:
                    try:
                        validated_attrs = DynamicAttributeValidationService.validate_product_attributes(
                            category=category,
                            incoming_attributes=incoming_attrs or {},
                            existing_attributes=existing_attrs,
                            is_patch=is_patch,
                        )
                        data["attributes"] = validated_attrs
                    except DjangoValidationError as exc:
                        raise serializers.ValidationError(
                            {"attributes": exc.message_dict if hasattr(exc, "message_dict") else exc.messages}
                        )
        return data
