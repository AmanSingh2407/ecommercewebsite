"""Explicit DRF serializers for Vendor & Admin Offer Inventory REST APIs (MV-1F.8B).

Security guarantees:
- Zero ``fields = "__all__"``.
- All input serializers reject unknown or protected fields (e.g. ``vendor_id``,
  ``reserved_quantity``, ``available_quantity``, ``changed_by``, ``status``,
  ``previous_quantity``, ``new_quantity``, ``offer_id``/``warehouse_id`` on updates).
"""

from __future__ import annotations

from rest_framework import serializers


from core.serializers import StrictDictInputSerializer


# Strict Inventory Input Serializer
class _StrictInventoryInputSerializer(StrictDictInputSerializer):
    """Compatibility alias for shared ``StrictDictInputSerializer``."""


# Offer Inventory Create Serializer
class OfferInventoryCreateSerializer(_StrictInventoryInputSerializer):
    offer_id = serializers.UUIDField()
    warehouse_id = serializers.UUIDField()
    initial_quantity = serializers.IntegerField(min_value=0, required=False, default=0)
    low_stock_threshold = serializers.IntegerField(min_value=0, required=False, default=0)
    is_active = serializers.BooleanField(required=False, default=True)
    reason = serializers.CharField(max_length=255, required=False, allow_blank=False, default="Initial offer warehouse stock")


# Offer Inventory Config Update Serializer
class OfferInventoryConfigUpdateSerializer(_StrictInventoryInputSerializer):
    low_stock_threshold = serializers.IntegerField(min_value=0, required=False)
    is_active = serializers.BooleanField(required=False)

    # Input Validation
    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one updatable field ('low_stock_threshold' or 'is_active').")
        return attrs


# Offer Stock Delta Serializer
class OfferStockDeltaSerializer(_StrictInventoryInputSerializer):
    quantity = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    reference_type = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    reference_id = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")


# Offer Stock Reason Delta Serializer
class OfferStockReasonDeltaSerializer(_StrictInventoryInputSerializer):
    quantity = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=255, allow_blank=False, trim_whitespace=True)
    reference_type = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    reference_id = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")


# Offer Stock Adjust Serializer
class OfferStockAdjustSerializer(_StrictInventoryInputSerializer):
    new_quantity = serializers.IntegerField(min_value=0)
    reason = serializers.CharField(max_length=255, allow_blank=False, trim_whitespace=True)
    reference_type = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    reference_id = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")


# Offer Inventory Response Serializer
class OfferInventoryResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    offer_id = serializers.UUIDField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    warehouse_id = serializers.UUIDField(read_only=True)
    product_id = serializers.UUIDField(read_only=True)
    variant_id = serializers.UUIDField(read_only=True, allow_null=True)
    quantity = serializers.IntegerField(read_only=True)
    reserved_quantity = serializers.IntegerField(read_only=True)
    available_quantity = serializers.IntegerField(read_only=True)
    low_stock_threshold = serializers.IntegerField(read_only=True)
    track_inventory = serializers.BooleanField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    stock_status = serializers.CharField(read_only=True)


# Offer Stock Movement Response Serializer
class OfferStockMovementResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    inventory_id = serializers.UUIDField(read_only=True)
    movement_type = serializers.CharField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    previous_quantity = serializers.IntegerField(read_only=True)
    new_quantity = serializers.IntegerField(read_only=True)
    reference_type = serializers.CharField(read_only=True)
    reference_id = serializers.CharField(read_only=True)
    reason = serializers.CharField(read_only=True)
    changed_by_id = serializers.IntegerField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)


# Offer Stock Mutation Response Serializer
class OfferStockMutationResponseSerializer(serializers.Serializer):
    inventory = OfferInventoryResponseSerializer(read_only=True)
    movement = OfferStockMovementResponseSerializer(read_only=True)


# Offer Stock Reservation Response Serializer
class OfferStockReservationResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    inventory_id = serializers.UUIDField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    reference_type = serializers.CharField(read_only=True)
    reference_id = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


# Warehouse Stock Response Serializer
class WarehouseStockResponseSerializer(serializers.Serializer):
    inventory_id = serializers.UUIDField(read_only=True)
    warehouse_id = serializers.UUIDField(read_only=True)
    warehouse_state = serializers.CharField(read_only=True)
    pickup = serializers.BooleanField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)
    track_inventory = serializers.BooleanField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)
    reserved_quantity = serializers.IntegerField(read_only=True)
    effective_reserved = serializers.IntegerField(read_only=True)
    available_quantity = serializers.IntegerField(read_only=True)
    is_eligible_for_reservation = serializers.BooleanField(read_only=True)
    can_fulfill_requested = serializers.BooleanField(read_only=True)


# Offer Availability Response Serializer
class OfferAvailabilityResponseSerializer(serializers.Serializer):
    offer_id = serializers.UUIDField(read_only=True)
    requested_quantity = serializers.IntegerField(read_only=True)
    warehouses = WarehouseStockResponseSerializer(many=True, read_only=True)
    total_physical_quantity = serializers.IntegerField(read_only=True)
    total_reserved_quantity = serializers.IntegerField(read_only=True)
    total_available_quantity = serializers.IntegerField(read_only=True)
    max_single_warehouse_available = serializers.IntegerField(read_only=True)
    can_fulfill_from_single_warehouse = serializers.BooleanField(read_only=True)
