import datetime
from decimal import Decimal, InvalidOperation
import re
from uuid import UUID

from django.core.exceptions import ValidationError
from django.utils.dateparse import parse_date

from catalog.models import (
    AttributeDefinition,
    Category,
    CategoryAttribute,
    Product,
    ProductVariant,
    compute_canonical_combination_key,
)


# Dynamic Attribute Validation Service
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
                if isinstance(value, str) and value.strip().lstrip("-").isdigit():
                    parsed_int = int(value.strip())
                else:
                    raise ValidationError(
                        {attr_def.code: f"Expected integer for '{attr_def.name}', got '{value}'."}
                    )
            else:
                parsed_int = value
            cfg = cat_attr.validation_config or {}
            if isinstance(cfg, dict):
                if "min" in cfg and cfg["min"] is not None and parsed_int < int(cfg["min"]):
                    raise ValidationError(
                        {attr_def.code: f"Value {parsed_int} for '{attr_def.name}' must be >= {cfg['min']}."}
                    )
                if "max" in cfg and cfg["max"] is not None and parsed_int > int(cfg["max"]):
                    raise ValidationError(
                        {attr_def.code: f"Value {parsed_int} for '{attr_def.name}' must be <= {cfg['max']}."}
                    )
            return parsed_int

        # 3. DECIMAL
        elif dtype == AttributeDefinition.DataType.DECIMAL:
            if isinstance(value, bool):
                raise ValidationError(
                    {attr_def.code: f"Expected decimal number for '{attr_def.name}', got boolean."}
                )
            try:
                dec = Decimal(str(value).strip() if isinstance(value, str) else str(value))
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationError(
                    {attr_def.code: f"Expected decimal number for '{attr_def.name}', got '{value}'."}
                )
            if not dec.is_finite():
                raise ValidationError(
                    {attr_def.code: f"Expected finite decimal number for '{attr_def.name}', got '{value}'."}
                )
            cfg = cat_attr.validation_config or {}
            if isinstance(cfg, dict):
                if "min" in cfg and cfg["min"] is not None and dec < Decimal(str(cfg["min"])):
                    raise ValidationError(
                        {attr_def.code: f"Value {dec} for '{attr_def.name}' must be >= {cfg['min']}."}
                    )
                if "max" in cfg and cfg["max"] is not None and dec > Decimal(str(cfg["max"])):
                    raise ValidationError(
                        {attr_def.code: f"Value {dec} for '{attr_def.name}' must be <= {cfg['max']}."}
                    )
            return float(dec)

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
            cleaned_text = value.strip()
            cfg = cat_attr.validation_config or {}
            if isinstance(cfg, dict) and cfg.get("regex"):
                if not re.search(str(cfg["regex"]), cleaned_text):
                    raise ValidationError(
                        {attr_def.code: f"Value '{cleaned_text}' for '{attr_def.name}' does not match required pattern."}
                    )
            return cleaned_text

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


# Load Category Visibility Map
def load_category_visibility_map() -> dict[UUID, tuple[bool, UUID | None]]:
    """Load category active flags and parent IDs once for O(1) batched ancestry checks."""
    return {
        cat_id: (is_active, parent_id)
        for cat_id, is_active, parent_id in Category.objects.values_list(
            "id", "is_active", "parent_id"
        )
    }


# Get Public Valid Category IDs
def get_public_valid_category_ids(
    *,
    category_map: dict[UUID, tuple[bool, UUID | None]] | None = None,
) -> set[UUID]:
    """Return category IDs that are active along their entire ancestor hierarchy."""
    cats_map = category_map if category_map is not None else load_category_visibility_map()
    valid_ids: set[UUID] = set()

    for cat_id, (is_active, parent_id) in cats_map.items():
        if not is_active:
            continue
        curr_parent = parent_id
        is_chain_active = True
        visited: set[UUID] = {cat_id}
        while curr_parent is not None:
            if curr_parent in visited or curr_parent not in cats_map:
                is_chain_active = False
                break
            visited.add(curr_parent)
            p_active, p_parent = cats_map[curr_parent]
            if not p_active:
                is_chain_active = False
                break
            curr_parent = p_parent
        if is_chain_active:
            valid_ids.add(cat_id)

    return valid_ids


# Validate Catalog Item Visibility
def validate_catalog_item_visibility(
    product: Product,
    variant: ProductVariant | None = None,
    *,
    category_map: dict[UUID, tuple[bool, UUID | None]] | None = None,
) -> tuple[bool, str | None]:
    """Verify product, variant ownership/status, brand, and full category ancestry are active.

    Passing a preloaded ``category_map`` from ``load_category_visibility_map()`` avoids
    per-item category queries during batched Cart and Wishlist evaluation.
    """
    if variant is not None and variant.product_id != product.pk:
        return False, "Selected variant does not belong to the specified product."

    if not product.is_active:
        return False, "Product is inactive."

    if product.brand_id is not None:
        if not product.brand or not product.brand.is_active:
            return False, "Brand is inactive."

    if product.category_id is None:
        return False, "Product category is missing."

    if category_map is not None:
        curr_id: UUID | None = product.category_id
        visited: set[UUID] = set()
        while curr_id is not None:
            entry = category_map.get(curr_id)
            if entry is None:
                return False, "Product category is missing."
            is_active, parent_id = entry
            if not is_active:
                return False, "Category hierarchy contains an inactive category."
            if curr_id in visited:
                return False, "Category hierarchy contains a cycle."
            visited.add(curr_id)
            curr_id = parent_id
    else:
        cat = product.category
        visited_cats: set[UUID] = set()
        while cat is not None:
            if not cat.is_active:
                return False, "Category hierarchy contains an inactive category."
            if cat.pk in visited_cats:
                return False, "Category hierarchy contains a cycle."
            visited_cats.add(cat.pk)
            cat = cat.parent

    if variant is not None and not variant.is_active:
        return False, "Product variant is inactive."

    return True, None
