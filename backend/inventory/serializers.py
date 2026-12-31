"""DRF serializers for inventory configuration, stock operations, history, reservations, and availability."""

from __future__ import annotations

from rest_framework import serializers

from catalog.models import Product, ProductVariant
from inventory.models import Inventory, StockMovement, StockReservation


# Ensure Strict Int
def _ensure_strict_int(value, field_name: str, *, minimum: int = 0) -> int:
    """Validate non-boolean integer values above a minimum bound."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise serializers.ValidationError(f"{field_name} must be an integer.")
    if value < minimum:
        if minimum == 1:
            raise serializers.ValidationError(f"{field_name} must be greater than zero.")
        raise serializers.ValidationError(f"{field_name} must be >= {minimum}.")
    return value


# Inventory Product Summary Serializer
class InventoryProductSummarySerializer(serializers.ModelSerializer):
    """Lightweight product reference embedded inside inventory responses."""

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "sku",
            "slug",
            "is_active",
        ]
        read_only_fields = fields


# Inventory Variant Summary Serializer
class InventoryVariantSummarySerializer(serializers.ModelSerializer):
    """Lightweight variant reference embedded inside inventory responses."""

    class Meta:
        model = ProductVariant
        fields = [
            "id",
            "sku",
            "is_active",
        ]
        read_only_fields = fields


# Inventory Serializer
class InventorySerializer(serializers.ModelSerializer):
    """Read serializer for product-level and variant-level inventory records."""

    product_detail = InventoryProductSummarySerializer(source="product", read_only=True)
    variant_detail = InventoryVariantSummarySerializer(source="variant", read_only=True)
    reserved_quantity = serializers.SerializerMethodField()
    available_quantity = serializers.SerializerMethodField()
    stock_status = serializers.SerializerMethodField()
    is_in_stock = serializers.SerializerMethodField()
    is_out_of_stock = serializers.SerializerMethodField()
    is_low_stock = serializers.SerializerMethodField()

    class Meta:
        model = Inventory
        fields = [
            "id",
            "product",
            "product_detail",
            "variant",
            "variant_detail",
            "quantity",
            "reserved_quantity",
            "available_quantity",
            "low_stock_threshold",
            "track_inventory",
            "is_active",
            "stock_status",
            "is_in_stock",
            "is_out_of_stock",
            "is_low_stock",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_reserved_quantity(self, obj: Inventory) -> int:
        val = getattr(obj, "annotated_effective_reserved_quantity", None)
        return int(val) if val is not None else int(obj.reserved_quantity)

    def get_available_quantity(self, obj: Inventory) -> int:
        val = getattr(obj, "annotated_available_quantity", None)
        return int(val) if val is not None else int(obj.available_quantity)

    def get_stock_status(self, obj: Inventory) -> str:
        val = getattr(obj, "annotated_stock_status", None)
        return str(val) if val is not None else obj.stock_status

    def get_is_in_stock(self, obj: Inventory) -> bool:
        status_val = self.get_stock_status(obj)
        return status_val in (
            Inventory.StockStatus.IN_STOCK,
            Inventory.StockStatus.LOW_STOCK,
            Inventory.StockStatus.UNTRACKED,
        )

    def get_is_out_of_stock(self, obj: Inventory) -> bool:
        return self.get_stock_status(obj) == Inventory.StockStatus.OUT_OF_STOCK

    def get_is_low_stock(self, obj: Inventory) -> bool:
        return self.get_stock_status(obj) == Inventory.StockStatus.LOW_STOCK


# Inventory Create Serializer
class InventoryCreateSerializer(serializers.Serializer):
    """Serializer for initializing product-level or variant-level inventory."""

    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    variant = serializers.PrimaryKeyRelatedField(
        queryset=ProductVariant.objects.all(),
        required=False,
        allow_null=True,
        default=None,
    )
    initial_quantity = serializers.IntegerField(required=False, default=0, min_value=0)
    low_stock_threshold = serializers.IntegerField(required=False, default=0, min_value=0)
    track_inventory = serializers.BooleanField(required=False, default=True)
    is_active = serializers.BooleanField(required=False, default=True)
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
        default="Initial stock configuration",
    )
    reference_type = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=50,
        default="INITIAL_SETUP",
    )
    reference_id = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=100,
        default="",
    )

    # Input Validation
    def validate(self, attrs):
        product = attrs["product"]
        variant = attrs.get("variant")
        if variant is not None and variant.product_id != product.pk:
            raise serializers.ValidationError(
                {"variant": "Selected variant does not belong to the specified product."}
            )
        _ensure_strict_int(attrs.get("initial_quantity", 0), "initial_quantity", minimum=0)
        _ensure_strict_int(
            attrs.get("low_stock_threshold", 0), "low_stock_threshold", minimum=0
        )
        return attrs


# Inventory Configuration Serializer
class InventoryConfigurationSerializer(serializers.Serializer):
    """Serializer for safe configuration updates; rejects direct stock counter edits."""

    FORBIDDEN_DIRECT_FIELDS = ("quantity", "reserved_quantity", "product", "variant")

    low_stock_threshold = serializers.IntegerField(required=False, min_value=0)
    track_inventory = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)

    # Input Validation
    def validate(self, attrs):
        raw_input = getattr(self, "initial_data", {}) or {}
        if isinstance(raw_input, dict):
            forbidden_present = [
                field for field in self.FORBIDDEN_DIRECT_FIELDS if field in raw_input
            ]
            if forbidden_present:
                raise serializers.ValidationError(
                    {
                        field: (
                            "Direct modification of this field is not permitted. "
                            "Use dedicated stock operation endpoints."
                        )
                        if field in ("quantity", "reserved_quantity")
                        else "Target product or variant cannot be changed."
                        for field in forbidden_present
                    }
                )

        if "low_stock_threshold" in attrs:
            _ensure_strict_int(
                attrs["low_stock_threshold"], "low_stock_threshold", minimum=0
            )
        if not attrs:
            raise serializers.ValidationError(
                "Provide at least one configuration field to update."
            )
        return attrs


# Stock In Serializer
class StockInSerializer(serializers.Serializer):
    """Input serializer for increasing stock via stock-in or customer return."""

    quantity = serializers.IntegerField(min_value=1)
    movement_type = serializers.ChoiceField(
        choices=[
            StockMovement.MovementType.STOCK_IN,
            StockMovement.MovementType.RETURN,
        ],
        required=False,
        default=StockMovement.MovementType.STOCK_IN,
    )
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
        default="",
    )
    reference_type = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=50,
        default="",
    )
    reference_id = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=100,
        default="",
    )


# Stock Out Serializer
class StockOutSerializer(serializers.Serializer):
    """Input serializer for decreasing stock via stock-out, damage, or fulfillment."""

    quantity = serializers.IntegerField(min_value=1)
    movement_type = serializers.ChoiceField(
        choices=[
            StockMovement.MovementType.STOCK_OUT,
            StockMovement.MovementType.DAMAGE,
            StockMovement.MovementType.ORDER_FULFILLMENT,
        ],
        required=False,
        default=StockMovement.MovementType.STOCK_OUT,
    )
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
        default="",
    )
    reference_type = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=50,
        default="",
    )
    reference_id = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=100,
        default="",
    )

    # Input Validation
    def validate(self, attrs):
        movement_type = attrs.get("movement_type", StockMovement.MovementType.STOCK_OUT)
        reason = (attrs.get("reason") or "").strip()
        if movement_type == StockMovement.MovementType.DAMAGE and not reason:
            raise serializers.ValidationError(
                {"reason": "A meaningful reason is required when recording damaged stock."}
            )
        attrs["reason"] = reason
        return attrs


# Stock Adjustment Serializer
class StockAdjustmentSerializer(serializers.Serializer):
    """Input serializer for physical inventory count adjustments."""

    new_quantity = serializers.IntegerField(min_value=0)
    reason = serializers.CharField(max_length=255, allow_blank=False, trim_whitespace=True)
    reference_type = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=50,
        default="MANUAL_ADJUSTMENT",
    )
    reference_id = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=100,
        default="",
    )

    def validate_reason(self, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise serializers.ValidationError(
                "A meaningful reason is required for stock adjustments."
            )
        return cleaned


# Stock Movement Serializer
class StockMovementSerializer(serializers.ModelSerializer):
    """Read-only serializer for append-only stock movement audit history."""

    changed_by_email = serializers.EmailField(source="changed_by.email", read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "inventory",
            "movement_type",
            "quantity",
            "previous_quantity",
            "new_quantity",
            "reference_type",
            "reference_id",
            "reason",
            "changed_by",
            "changed_by_email",
            "created_at",
        ]
        read_only_fields = fields


# Stock Reservation Serializer
class StockReservationSerializer(serializers.ModelSerializer):
    """Read-only serializer for inspecting stock reservations."""

    class Meta:
        model = StockReservation
        fields = [
            "id",
            "inventory",
            "quantity",
            "reference_type",
            "reference_id",
            "idempotency_key",
            "status",
            "expires_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


# Stock Mutation Response Serializer
class StockMutationResponseSerializer(serializers.Serializer):
    """Response envelope returned after stock-in, stock-out, and adjustment operations."""

    inventory = InventorySerializer(read_only=True)
    movement = StockMovementSerializer(read_only=True)


# Public Availability Query Serializer
class PublicAvailabilityQuerySerializer(serializers.Serializer):
    """Query parameter validator for public stock availability checks."""

    product_id = serializers.UUIDField(required=True)
    variant_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    quantity = serializers.IntegerField(required=False, default=1, min_value=1)


# Public Availability Response Serializer
class PublicAvailabilityResponseSerializer(serializers.Serializer):
    """Safe public stock availability payload exposing no internal reservation counts."""

    inventory_id = serializers.UUIDField(read_only=True)
    product_id = serializers.UUIDField(read_only=True)
    variant_id = serializers.UUIDField(read_only=True, allow_null=True)
    is_active = serializers.BooleanField(read_only=True)
    catalog_active = serializers.BooleanField(read_only=True)
    track_inventory = serializers.BooleanField(read_only=True)
    available_quantity = serializers.IntegerField(read_only=True)
    low_stock_threshold = serializers.IntegerField(read_only=True)
    stock_status = serializers.ChoiceField(
        choices=Inventory.StockStatus.choices,
        read_only=True,
    )
    is_in_stock = serializers.BooleanField(read_only=True)
    is_out_of_stock = serializers.BooleanField(read_only=True)
    is_low_stock = serializers.BooleanField(read_only=True)
    is_available = serializers.BooleanField(read_only=True)
    requested_quantity = serializers.IntegerField(read_only=True)
    can_fulfill = serializers.BooleanField(read_only=True)
