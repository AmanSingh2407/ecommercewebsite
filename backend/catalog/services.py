import datetime
from decimal import Decimal, InvalidOperation
from django.core.exceptions import ValidationError
from django.utils.dateparse import parse_date

from catalog.models import (
    AttributeDefinition,
    AttributeOption,
    CategoryAttribute,
    Product,
    ProductVariant,
    compute_canonical_combination_key,
)


class DynamicAttributeValidationService:
    """
    Central validation service for dynamic JSON attributes of Products and ProductVariants.
    Enforces category mapping, active options, strict data types, PATCH omission rules,
    and purchasable variant constraints across all retail verticals.
    """

    @classmethod
    def validate_product_attributes(
        cls,
        category,
        incoming_attributes: dict,
        existing_attributes: dict = None,
        is_patch: bool = False,
    ) -> dict:
        """
        Validates product dynamic attributes against the category's configured CategoryAttributes.
        Handles PATCH semantics (merging, omission preservation, explicit null handling).
        """
        if incoming_attributes is None:
            incoming_attributes = {}

        if not isinstance(incoming_attributes, dict):
            raise ValidationError({"attributes": "Product attributes must be a JSON object (dictionary)."})

        # Merge for PATCH requests
        if is_patch and existing_attributes:
            merged_attributes = dict(existing_attributes)
            for key, value in incoming_attributes.items():
                if value is None:
                    # Explicit null clears optional attributes (validated below)
                    merged_attributes[key] = None
                else:
                    merged_attributes[key] = value
        else:
            merged_attributes = dict(incoming_attributes)

        # Retrieve all category-attribute mappings for this category
        category_attributes = (
            CategoryAttribute.objects.filter(category=category, attribute__is_active=True)
            .select_related("attribute")
            .prefetch_related("attribute__options")
        )
        cat_attr_map = {ca.attribute.code: ca for ca in category_attributes}

        # 1. Reject unknown attributes
        for attr_code in merged_attributes.keys():
            normalized_code = str(attr_code).strip().lower().replace("-", "_")
            if normalized_code not in cat_attr_map:
                raise ValidationError(
                    {attr_code: f"Attribute '{attr_code}' is not applicable to category '{category.name}'."}
                )

        # 2. Validate each mapped CategoryAttribute
        cleaned_attributes = {}

        for attr_code, cat_attr in cat_attr_map.items():
            attr_def = cat_attr.attribute
            raw_val = merged_attributes.get(attr_code)

            # Check presence
            is_present = (attr_code in merged_attributes) and (raw_val is not None)

            if not is_present:
                if cat_attr.is_required:
                    raise ValidationError(
                        {attr_code: f"Attribute '{attr_def.name}' is required for category '{category.name}'."}
                    )
                # Optional attribute omitted or explicitly null
                continue

            # Validate type and options
            validated_val = cls._validate_single_attribute(attr_def, raw_val, cat_attr)
            cleaned_attributes[attr_code] = validated_val

        return cleaned_attributes

    @classmethod
    def validate_variant_attributes(
        cls,
        product: Product,
        variant_attributes: dict,
        variant_instance: ProductVariant = None,
    ) -> dict:
        """
        Validates attributes for a ProductVariant:
        1. Attributes must belong to product's category.
        2. Attributes must have is_variant_attribute=True.
        3. All variant attributes configured as required for the category must be present.
        4. Validates data types and active options.
        5. Checks combination uniqueness for the same product.
        """
        if not isinstance(variant_attributes, dict) or not variant_attributes:
            raise ValidationError({"attributes": "Variant attributes must be a non-empty JSON dictionary."})

        # Fetch variant-enabled category attributes for the product's category
        variant_cat_attrs = (
            CategoryAttribute.objects.filter(
                category=product.category,
                attribute__is_active=True,
                is_variant_attribute=True,
            )
            .select_related("attribute")
            .prefetch_related("attribute__options")
        )
        variant_attr_map = {ca.attribute.code: ca for ca in variant_cat_attrs}

        if not variant_attr_map:
            raise ValidationError(
                {"attributes": f"Category '{product.category.name}' has no variant-enabled attributes configured."}
            )

        # 1. Reject non-variant or unknown attributes
        for attr_code in variant_attributes.keys():
            normalized_code = str(attr_code).strip().lower().replace("-", "_")
            if normalized_code not in variant_attr_map:
                raise ValidationError(
                    {
                        attr_code: (
                            f"Attribute '{attr_code}' is not configured as a variant attribute "
                            f"for category '{product.category.name}'."
                        )
                    }
                )

        # 2. Validate values and presence
        cleaned_variant_attrs = {}
        for attr_code, cat_attr in variant_attr_map.items():
            attr_def = cat_attr.attribute
            raw_val = variant_attributes.get(attr_code)

            if raw_val is None:
                if cat_attr.is_required:
                    raise ValidationError(
                        {attr_code: f"Variant attribute '{attr_def.name}' is required."}
                    )
                continue

            validated_val = cls._validate_single_attribute(attr_def, raw_val, cat_attr)
            cleaned_variant_attrs[attr_code] = validated_val

        # 3. Check duplicate combination for this product
        canonical_key = compute_canonical_combination_key(cleaned_variant_attrs)
        existing_query = ProductVariant.objects.filter(
            product=product,
            combination_key=canonical_key,
        )
        if variant_instance and variant_instance.pk:
            existing_query = existing_query.exclude(pk=variant_instance.pk)

        if existing_query.exists():
            raise ValidationError(
                {"attributes": f"A variant with this exact combination ({canonical_key}) already exists for this product."}
            )

        return cleaned_variant_attrs

    @classmethod
    def _validate_single_attribute(
        cls,
        attr_def: AttributeDefinition,
        value,
        cat_attr: CategoryAttribute,
    ):
        """
        Validates a single value against AttributeDefinition data_type and active options.
        Preserves valid 0 and False values.
        """
        dtype = attr_def.data_type

        # 1. BOOLEAN
        if dtype == AttributeDefinition.DataType.BOOLEAN:
            if not isinstance(value, bool):
                raise ValidationError(
                    {attr_def.code: f"Expected boolean (true/false) for '{attr_def.name}', got {type(value).__name__}."}
                )
            return value

        # 2. INTEGER
        elif dtype == AttributeDefinition.DataType.INTEGER:
            if isinstance(value, bool) or not isinstance(value, int):
                # Attempt strict int parse only if string without decimals
                if isinstance(value, str) and value.strip().lstrip("-").isdigit():
                    return int(value.strip())
                raise ValidationError(
                    {attr_def.code: f"Expected integer for '{attr_def.name}', got '{value}'."}
                )
            return value

        # 3. DECIMAL
        elif dtype == AttributeDefinition.DataType.DECIMAL:
            if isinstance(value, bool):
                raise ValidationError(
                    {attr_def.code: f"Expected decimal number for '{attr_def.name}', got boolean."}
                )
            try:
                dec = Decimal(str(value))
                return float(dec)
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationError(
                    {attr_def.code: f"Expected decimal number for '{attr_def.name}', got '{value}'."}
                )

        # 4. DATE
        elif dtype == AttributeDefinition.DataType.DATE:
            if not isinstance(value, str):
                raise ValidationError(
                    {attr_def.code: f"Expected date string (YYYY-MM-DD) for '{attr_def.name}'."}
                )
            parsed = parse_date(value.strip())
            if not parsed:
                raise ValidationError(
                    {attr_def.code: f"Invalid date format for '{attr_def.name}'. Use 'YYYY-MM-DD'."}
                )
            return str(parsed)

        # 5. TEXT
        elif dtype == AttributeDefinition.DataType.TEXT:
            if not isinstance(value, str):
                raise ValidationError(
                    {attr_def.code: f"Expected text string for '{attr_def.name}', got {type(value).__name__}."}
                )
            return value.strip()

        # 6. SELECT (SINGLE)
        elif dtype == AttributeDefinition.DataType.SELECT:
            if not isinstance(value, str):
                raise ValidationError(
                    {attr_def.code: f"Expected select option string for '{attr_def.name}'."}
                )
            normalized_val = value.strip().lower().replace("-", "_")
            active_options = {
                opt.value: opt.label
                for opt in attr_def.options.all()
                if opt.is_active
            }
            if normalized_val not in active_options:
                valid_choices = list(active_options.keys())
                raise ValidationError(
                    {
                        attr_def.code: (
                            f"Invalid option '{value}' for '{attr_def.name}'. "
                            f"Allowed active options: {valid_choices}."
                        )
                    }
                )
            return normalized_val

        # 7. MULTISELECT
        elif dtype == AttributeDefinition.DataType.MULTISELECT:
            if not isinstance(value, list):
                raise ValidationError(
                    {attr_def.code: f"Expected a list of options for '{attr_def.name}'."}
                )
            active_options = {
                opt.value: opt.label
                for opt in attr_def.options.all()
                if opt.is_active
            }
            cleaned_list = []
            for item in value:
                if not isinstance(item, str):
                    raise ValidationError(
                        {attr_def.code: f"Each option in multiselect '{attr_def.name}' must be a string."}
                    )
                norm_item = item.strip().lower().replace("-", "_")
                if norm_item not in active_options:
                    valid_choices = list(active_options.keys())
                    raise ValidationError(
                        {
                            attr_def.code: (
                                f"Invalid option '{item}' in multiselect for '{attr_def.name}'. "
                                f"Allowed active options: {valid_choices}."
                            )
                        }
                    )
                cleaned_list.append(norm_item)
            return cleaned_list

        return value
