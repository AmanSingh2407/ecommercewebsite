"""Explicit DRF serializers for Marketplace Shipment REST APIs (MV-1F.13C).

Strict request allowlists reject forged verification flags, internal sources,
actor overrides, timestamps, and unexpected fields. Separate customer, vendor,
and administrative response allowlists prevent leaking private warehouse data,
inventory/reservation IDs, fingerprints, raw carrier payloads, or cross-tenant info.
"""

from __future__ import annotations

from rest_framework import serializers

from shipping.models import ShipmentEventSource, ShipmentStatus

_OPERATIONAL_TRANSITION_CHOICES = (
    (ShipmentStatus.PICKED_UP, "Picked Up"),
    (ShipmentStatus.IN_TRANSIT, "In Transit"),
    (ShipmentStatus.OUT_FOR_DELIVERY, "Out for Delivery"),
    (ShipmentStatus.DELIVERED, "Delivered (requires trusted carrier verification)"),
    (ShipmentStatus.FAILED_ATTEMPT, "Failed Attempt"),
    (ShipmentStatus.RTO_INITIATED, "RTO Initiated"),
    (ShipmentStatus.RTO_DELIVERED, "RTO Delivered"),
)


from core.serializers import StrictDictInputSerializer


# Strict Shipment Input Serializer
class _StrictShipmentInputSerializer(StrictDictInputSerializer):
    """Compatibility alias for shared ``StrictDictInputSerializer``."""


# ---------------------------------------------------------------------------
# Strict Request Serializers
# ---------------------------------------------------------------------------


# Shipment Item Input Serializer
class ShipmentItemInputSerializer(_StrictShipmentInputSerializer):
    order_item_id = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1)


# Create Shipment Input Serializer
class CreateShipmentInputSerializer(_StrictShipmentInputSerializer):
    suborder_id = serializers.UUIDField()
    idempotency_key = serializers.CharField(
        min_length=1,
        max_length=128,
        trim_whitespace=True,
        help_text="Suborder-scoped key ensuring idempotent shipment creation.",
    )
    items = ShipmentItemInputSerializer(many=True, allow_empty=False)


# Assign Tracking Input Serializer
class AssignTrackingInputSerializer(_StrictShipmentInputSerializer):
    carrier_code = serializers.CharField(min_length=1, max_length=64, trim_whitespace=True)
    awb_number = serializers.CharField(min_length=3, max_length=100, trim_whitespace=True)


# Shipment Ready Input Serializer
class ShipmentReadyInputSerializer(_StrictShipmentInputSerializer):
    reason = serializers.CharField(
        max_length=255,
        required=False,
        allow_blank=True,
        default="Packed and ready to ship",
    )


# Shipment Transition Input Serializer
class ShipmentTransitionInputSerializer(_StrictShipmentInputSerializer):
    target_status = serializers.ChoiceField(choices=_OPERATIONAL_TRANSITION_CHOICES)
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    location = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    metadata = serializers.DictField(required=False, default=dict)


# Shipment Cancel Input Serializer
class ShipmentCancelInputSerializer(_StrictShipmentInputSerializer):
    reason = serializers.CharField(min_length=1, max_length=255, trim_whitespace=True)


# ---------------------------------------------------------------------------
# Shared Error & Summary Serializers
# ---------------------------------------------------------------------------


# Shipment Error Serializer
class ShipmentErrorSerializer(serializers.Serializer):
    error_code = serializers.CharField(read_only=True)
    detail = serializers.CharField(read_only=True)


# Shipment Fulfillment Metrics Serializer
class ShipmentFulfillmentMetricsSerializer(serializers.Serializer):
    ordered_qty = serializers.IntegerField(read_only=True)
    allocated_qty = serializers.IntegerField(read_only=True)
    remaining_qty = serializers.IntegerField(read_only=True)
    packed_qty = serializers.IntegerField(read_only=True)
    shipped_qty = serializers.IntegerField(read_only=True)
    delivered_qty = serializers.IntegerField(read_only=True)
    rto_qty = serializers.IntegerField(read_only=True)
    is_partially_allocated = serializers.BooleanField(read_only=True)
    is_partially_packed = serializers.BooleanField(read_only=True)
    is_partially_shipped = serializers.BooleanField(read_only=True)
    is_partially_delivered = serializers.BooleanField(read_only=True)
    has_rto = serializers.BooleanField(read_only=True)


# ---------------------------------------------------------------------------
# Customer-Safe Response Serializers (ZERO warehouse/inventory/reservation IDs)
# ---------------------------------------------------------------------------


# Customer Shipment Item Serializer
class CustomerShipmentItemSerializer(serializers.Serializer):
    order_item_id = serializers.UUIDField(read_only=True)
    product_name = serializers.CharField(read_only=True)
    product_sku = serializers.CharField(read_only=True)
    variant_sku = serializers.CharField(read_only=True)
    quantity = serializers.IntegerField(read_only=True)


# Customer Tracking Event Serializer
class CustomerTrackingEventSerializer(serializers.Serializer):
    previous_status = serializers.CharField(read_only=True, allow_null=True)
    new_status = serializers.CharField(read_only=True)
    carrier_verified = serializers.BooleanField(read_only=True)
    occurred_at = serializers.DateTimeField(read_only=True)
    location = serializers.CharField(read_only=True)


# Customer Shipment Summary Serializer
class CustomerShipmentSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    shipment_number = serializers.CharField(read_only=True)
    order_id = serializers.UUIDField(read_only=True)
    order_number = serializers.CharField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    vendor_store_name = serializers.CharField(read_only=True, allow_null=True)
    vendor_slug = serializers.CharField(read_only=True, allow_null=True)
    carrier_code = serializers.CharField(read_only=True)
    awb_number = serializers.CharField(read_only=True)
    tracking_verified = serializers.BooleanField(read_only=True)
    status = serializers.ChoiceField(choices=ShipmentStatus.choices, read_only=True)
    estimated_min_days = serializers.IntegerField(read_only=True)
    estimated_max_days = serializers.IntegerField(read_only=True)
    ready_at = serializers.DateTimeField(read_only=True, allow_null=True)
    picked_up_at = serializers.DateTimeField(read_only=True, allow_null=True)
    shipped_at = serializers.DateTimeField(read_only=True, allow_null=True)
    delivered_at = serializers.DateTimeField(read_only=True, allow_null=True)
    cancelled_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)


# Customer Shipment Detail Serializer
class CustomerShipmentDetailSerializer(CustomerShipmentSummarySerializer):
    items = CustomerShipmentItemSerializer(many=True, read_only=True)
    tracking_events = CustomerTrackingEventSerializer(many=True, read_only=True)


# Customer Shipment List Serializer
class CustomerShipmentListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = CustomerShipmentSummarySerializer(many=True, read_only=True)


# ---------------------------------------------------------------------------
# Vendor-Isolated Response Serializers (NO parent totals or other vendors)
# ---------------------------------------------------------------------------


# Vendor Tracking Event Serializer
class VendorTrackingEventSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    previous_status = serializers.CharField(read_only=True, allow_null=True)
    new_status = serializers.CharField(read_only=True)
    event_source = serializers.ChoiceField(choices=ShipmentEventSource.choices, read_only=True)
    carrier_verified = serializers.BooleanField(read_only=True)
    occurred_at = serializers.DateTimeField(read_only=True)
    recorded_at = serializers.DateTimeField(read_only=True)
    reason = serializers.CharField(read_only=True)
    location = serializers.CharField(read_only=True)
    metadata = serializers.JSONField(read_only=True)


# Vendor Shipment Summary Serializer
class VendorShipmentSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    shipment_number = serializers.CharField(read_only=True)
    suborder_id = serializers.UUIDField(read_only=True)
    suborder_number = serializers.CharField(read_only=True)
    order_number = serializers.CharField(read_only=True)
    warehouse_id = serializers.UUIDField(read_only=True)
    carrier_code = serializers.CharField(read_only=True)
    awb_number = serializers.CharField(read_only=True)
    tracking_verified = serializers.BooleanField(read_only=True)
    tracking_source = serializers.CharField(read_only=True)
    status = serializers.ChoiceField(choices=ShipmentStatus.choices, read_only=True)
    ready_at = serializers.DateTimeField(read_only=True, allow_null=True)
    picked_up_at = serializers.DateTimeField(read_only=True, allow_null=True)
    shipped_at = serializers.DateTimeField(read_only=True, allow_null=True)
    delivered_at = serializers.DateTimeField(read_only=True, allow_null=True)
    rto_initiated_at = serializers.DateTimeField(read_only=True, allow_null=True)
    rto_delivered_at = serializers.DateTimeField(read_only=True, allow_null=True)
    cancelled_at = serializers.DateTimeField(read_only=True, allow_null=True)
    cancellation_reason = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


# Vendor Shipment Detail Serializer
class VendorShipmentDetailSerializer(VendorShipmentSummarySerializer):
    shipping_snapshot = serializers.JSONField(read_only=True)
    tracking_snapshot = serializers.JSONField(read_only=True)
    items = CustomerShipmentItemSerializer(many=True, read_only=True)
    tracking_events = VendorTrackingEventSerializer(many=True, read_only=True)


# Vendor Shipment List Serializer
class VendorShipmentListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = VendorShipmentSummarySerializer(many=True, read_only=True)


# Vendor Shipment Action Response Serializer
class VendorShipmentActionResponseSerializer(serializers.Serializer):
    shipment = VendorShipmentDetailSerializer(read_only=True)
    fulfillment = ShipmentFulfillmentMetricsSerializer(read_only=True)


# ---------------------------------------------------------------------------
# Administrative Response Serializers
# ---------------------------------------------------------------------------


# Admin Tracking Event Serializer
class AdminTrackingEventSerializer(VendorTrackingEventSerializer):
    provider_event_id = serializers.CharField(read_only=True)
    actor_id = serializers.IntegerField(read_only=True, allow_null=True)


# Admin Shipment Summary Serializer
class AdminShipmentSummarySerializer(VendorShipmentSummarySerializer):
    order_id = serializers.UUIDField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)


# Admin Shipment Detail Serializer
class AdminShipmentDetailSerializer(VendorShipmentDetailSerializer):
    order_id = serializers.UUIDField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    tracking_events = AdminTrackingEventSerializer(many=True, read_only=True)


# Admin Shipment List Serializer
class AdminShipmentListSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = AdminShipmentSummarySerializer(many=True, read_only=True)


# Admin Shipment Action Response Serializer
class AdminShipmentActionResponseSerializer(serializers.Serializer):
    shipment = AdminShipmentDetailSerializer(read_only=True)
    fulfillment = ShipmentFulfillmentMetricsSerializer(read_only=True)
