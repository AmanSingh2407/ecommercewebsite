"""Explicit wire formats for return operations and privacy-scoped responses."""
from functools import cache

from django.conf import settings
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers as s

from .return_models import Disposition, EvidenceCategory, ReturnStatus


# Strict
class Strict(s.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - self.fields.keys():
            raise s.ValidationError({"non_field_errors": ["Only the documented fields are allowed."]})
        if hasattr(data, "lists") and any(len(v) != 1 for _, v in data.lists()):
            raise s.ValidationError({"non_field_errors": ["Duplicate parameter."]})
        return super().to_internal_value(data)


# Count
class Count(s.IntegerField):
    def __init__(self, **kwargs):
        super().__init__(max_value=2147483647, min_value=kwargs.pop("min_value", 0), **kwargs)

    def to_internal_value(self, data):
        if type(data) is not int:
            self.fail("invalid")
        return super().to_internal_value(data)


# Page
class Page(Strict):
    page = s.IntegerField(min_value=1, max_value=2147483647, default=1)
    page_size = s.IntegerField(min_value=1, max_value=50, default=20)


# Return Filters
class ReturnFilters(Page):
    suborder_id = s.UUIDField(required=False)
    reason_id = s.UUIDField(required=False)
    status = s.ChoiceField(choices=ReturnStatus.choices, required=False)
    date_from = s.DateField(required=False)
    date_to = s.DateField(required=False)

    # Input Validation
    def validate(self, attrs):
        if "date_from" in attrs and "date_to" in attrs and attrs["date_from"] > attrs["date_to"]:
            raise s.ValidationError("Invalid date range.")
        return attrs


# Admin Filters
class AdminFilters(ReturnFilters):
    customer_id = s.IntegerField(required=False, min_value=1, max_value=2**63-1)
    vendor_id = s.UUIDField(required=False)
    order_id = s.UUIDField(required=False)


# Returnable Query
class ReturnableQuery(Page):
    suborder_id = s.UUIDField()


# Reason Query
class ReasonQuery(ReturnableQuery):
    order_item_id = s.UUIDField()


# Eligibility Query
class EligibilityQuery(Strict):
    suborder_id = s.UUIDField()
    order_item_id = s.UUIDField()
    reason_id = s.UUIDField(required=False)


# Requested Line
class RequestedLine(Strict):
    order_item_id = s.UUIDField()
    quantity = Count(min_value=1)
    reason_id = s.UUIDField(required=False)


# Return Create
class ReturnCreate(Strict):
    suborder_id = s.UUIDField()
    reason_id = s.UUIDField()
    items = RequestedLine(many=True, allow_empty=False)
    explanation = s.CharField(max_length=4000, required=False, allow_blank=True)

    def validate_items(self, rows):
        if len({i["order_item_id"] for i in rows}) != len(rows):
            raise s.ValidationError("Duplicate order item.")
        return rows


# Approval Line
class ApprovalLine(Strict):
    item_id = s.UUIDField()
    approved_quantity = Count()


# Return Approval
class ReturnApproval(Strict):
    quantities = ApprovalLine(many=True, allow_empty=False)

    def validate_quantities(self, rows):
        result = {row["item_id"]: row["approved_quantity"] for row in rows}
        if len(result) != len(rows):
            raise s.ValidationError("Duplicate return item.")
        return result


# Return Rejection
class ReturnRejection(Strict):
    rejection_reason = s.CharField(max_length=2000)


# Pickup Confirmation
class PickupConfirmation(Strict):
    tracking_number = s.CharField(max_length=128, required=False)


# Pickup Schedule
class PickupSchedule(PickupConfirmation):
    warehouse_id = s.UUIDField()
    scheduled_at = s.DateTimeField()
    carrier_code = s.CharField(max_length=64)


# Pickup Failure
class PickupFailure(Strict):
    failure_reason = s.CharField(max_length=2000)


# Inspection Input
class InspectionInput(Strict):
    item_id = s.UUIDField()
    received_quantity = Count()
    accepted_quantity = Count()
    rejected_quantity = Count()
    condition = s.CharField(max_length=100)
    disposition = s.ChoiceField(choices=Disposition.choices)
    remarks = s.CharField(max_length=4000, required=False, allow_blank=True)
    reason = s.CharField(max_length=2000, required=False)

    # Input Validation
    def validate(self, attrs):
        if attrs["rejected_quantity"] and not attrs.get("reason"):
            raise s.ValidationError("Provide the reason for rejected units.")
        return attrs


# Evidence File
@extend_schema_field(OpenApiTypes.BINARY)
class EvidenceFile(s.FileField):
    def to_internal_value(self, data):
        upload = super().to_internal_value(data)
        if upload.size > settings.PRIVATE_UPLOAD_MAX_BYTES:
            raise s.ValidationError("File too large.")
        return upload


# Evidence Upload
class EvidenceUpload(Strict):
    item_id = s.UUIDField()
    category = s.ChoiceField(choices=EvidenceCategory.choices)
    file = EvidenceFile(max_length=255)

    def validate_category(self, value):
        if (value == EvidenceCategory.INSPECTION) != (self.context["mode"] == "admin"):
            raise s.ValidationError("Invalid category for this operation.")
        return value


# Return Error Response
class ReturnErrorResponse(s.Serializer):
    error_code = s.CharField()
    detail = s.CharField()


# Return Reason Row
class ReturnReasonRow(s.Serializer):
    id = s.UUIDField()
    code = s.CharField()
    label = s.CharField()


# Eligibility Result
class EligibilityResult(s.Serializer):
    order_item_id = s.UUIDField()
    eligible = s.BooleanField()
    error_code = s.CharField(allow_null=True)
    returnable_quantity = s.IntegerField()
    reason_ids = s.ListField(child=s.UUIDField())


# Return Row
class ReturnRow(s.Serializer):
    id = s.UUIDField()
    reference = s.CharField()
    suborder_id = s.UUIDField()
    reason_id = s.UUIDField()
    requested_at = s.DateTimeField()
    status = s.CharField()


# Return Line
class ReturnLine(s.Serializer):
    id = s.UUIDField()
    order_item_id = s.UUIDField()
    reason_id = s.UUIDField()
    requested_quantity = s.IntegerField()
    approved_quantity = s.IntegerField(allow_null=True)


# Return Detail
class ReturnDetail(ReturnRow):
    explanation = s.CharField()
    rejection_reason = s.CharField()
    approved_at = s.DateTimeField(allow_null=True)
    rejected_at = s.DateTimeField(allow_null=True)
    cancelled_at = s.DateTimeField(allow_null=True)
    completed_at = s.DateTimeField(allow_null=True)
    items = ReturnLine(many=True)


# Admin Return Detail
class AdminReturnDetail(ReturnDetail):
    reviewer_id = s.IntegerField(allow_null=True)


# Return Event
class ReturnEvent(s.Serializer):
    previous_status = s.CharField()
    new_status = s.CharField()
    created_at = s.DateTimeField()


# Admin Return Event
class AdminReturnEvent(ReturnEvent):
    changed_by_id = s.IntegerField()


# Seller Return
class SellerReturn(s.Serializer):
    id = s.UUIDField()
    reference = s.CharField()
    suborder_number = s.CharField(source="suborder__suborder_number")
    reason_code = s.CharField(source="reason__code")
    requested_at = s.DateTimeField()
    status = s.CharField()


# Seller Return Line
class SellerReturnLine(s.Serializer):
    id = s.UUIDField()
    seller_sku = s.CharField(source="order_item__seller_sku")
    product_name = s.CharField(source="order_item__product_name")
    requested_quantity = s.IntegerField()
    approved_quantity = s.IntegerField(allow_null=True)
    reason_code = s.CharField(source="reason__code")


# Return Tracking
class ReturnTracking(s.Serializer):
    id = s.UUIDField()
    status = s.CharField()
    carrier_code = s.CharField()
    tracking_number = s.CharField()
    scheduled_at = s.DateTimeField()
    picked_up_at = s.DateTimeField(allow_null=True)
    received_at = s.DateTimeField(allow_null=True)
    failed_at = s.DateTimeField(allow_null=True)


# Pickup Attempt
class PickupAttempt(ReturnTracking):
    warehouse_id = s.UUIDField()
    failure_reason = s.CharField()
    created_at = s.DateTimeField()
    updated_at = s.DateTimeField()


# Return Site
class ReturnSite(s.Serializer):
    id = s.UUIDField()
    label = s.CharField()
    city = s.CharField()
    region = s.CharField()


# Inspection Record
class InspectionRecord(InspectionInput):
    id = s.UUIDField()
    inspected_at = s.DateTimeField()


# Inspection Summary
class InspectionSummary(s.Serializer):
    required = s.IntegerField()
    inspected = s.IntegerField()
    approved = s.IntegerField(allow_null=True)
    received = s.IntegerField(allow_null=True)
    accepted = s.IntegerField(allow_null=True)
    rejected = s.IntegerField(allow_null=True)
    outcome = s.CharField(allow_null=True)


# Evidence Receipt
class EvidenceReceipt(s.Serializer):
    id = s.UUIDField()
    category = s.CharField()
    media_type = s.CharField()
    byte_size = s.IntegerField()


# Evidence Metadata
class EvidenceMetadata(EvidenceReceipt):
    item_id = s.UUIDField()
    created_at = s.DateTimeField()


# Restock Input
class RestockInput(Strict):
    item_id = s.UUIDField()


# Restock Movement
class RestockMovement(s.Serializer):
    id = s.UUIDField()
    inventory_id = s.UUIDField()
    quantity = s.IntegerField()


# Return Refund Allocation
class ReturnRefundAllocation(s.Serializer):
    order_item_id = s.UUIDField(allow_null=True)
    return_item_id = s.UUIDField(allow_null=True)
    quantity = s.IntegerField()
    product_amount = s.DecimalField(max_digits=18, decimal_places=2)
    tax_amount = s.DecimalField(max_digits=18, decimal_places=2)
    shipping_amount = s.DecimalField(max_digits=18, decimal_places=2)
    shipping_tax = s.DecimalField(max_digits=18, decimal_places=2)
    coupon_discount = s.DecimalField(max_digits=18, decimal_places=2)
    amount = s.DecimalField(max_digits=18, decimal_places=2)


# Return Refund Row
class ReturnRefundRow(s.Serializer):
    id = s.UUIDField()
    refund_number = s.CharField()
    status = s.CharField()
    currency = s.CharField()
    amount = s.DecimalField(max_digits=18, decimal_places=2)
    successfully_refunded_amount = s.DecimalField(max_digits=18, decimal_places=2)
    requested_at = s.DateTimeField()
    processed_at = s.DateTimeField(allow_null=True)
    allocations = ReturnRefundAllocation(many=True)


# Return Refund Dispatch
class ReturnRefundDispatch(s.Serializer):
    id = s.UUIDField()
    initiated_at = s.DateTimeField()


# Admin Return Refund Row
class AdminReturnRefundRow(ReturnRefundRow):
    dispatch = ReturnRefundDispatch(allow_null=True)
    reconciliation_required = s.BooleanField()
    latest_observation_outcome = s.CharField(allow_null=True)
    latest_observation_at = s.DateTimeField(allow_null=True)


# Return Refund Caps
class ReturnRefundCaps(s.Serializer):
    product_ceiling = s.DecimalField(max_digits=18, decimal_places=2)
    tax_ceiling = s.DecimalField(max_digits=18, decimal_places=2)


# Return Financial Line
class ReturnFinancialLine(s.Serializer):
    id = s.UUIDField()
    order_item_id = s.UUIDField()
    requested_quantity = s.IntegerField()
    approved_quantity = s.IntegerField(allow_null=True)
    accepted_quantity = s.IntegerField(allow_null=True)
    snapshot_caps = ReturnRefundCaps(allow_null=True)


# Return Financial Context
class ReturnFinancialContext(s.Serializer):
    request_id = s.UUIDField()
    suborder_id = s.UUIDField()
    currency = s.CharField()
    lines = ReturnFinancialLine(many=True)
    missing = s.ListField(child=s.CharField())
    refund_policy_resolved = s.BooleanField()


# Page Schema
@cache
def page_schema(row):
    return type(row.__name__ + "Page", (s.Serializer,), {
        "page": s.IntegerField(), "page_size": s.IntegerField(),
        "count": s.IntegerField(), "results": row(many=True),
    })
