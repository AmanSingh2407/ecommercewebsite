"""Marketplace returns. Financial and seller identity remain on the original order lines."""
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from core.models import BaseModel
from core.security.private_storage import OPAQUE_REF_RE


# Return Number
def return_number():
    return f"RET-{uuid4().hex.upper()}"


# Return Record
class ReturnRecord(BaseModel):
    class Meta:
        abstract = True

    # Save Enforcement
    def save(self, **kwargs):
        self.full_clean()
        super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Return records must be retained.")


# Return Snapshot
class ReturnSnapshot(ReturnRecord):
    class Meta:
        abstract = True

    # Save Enforcement
    def save(self, **kwargs):
        if not self._state.adding:
            raise ValidationError("Return snapshots are immutable.")
        super().save(**kwargs)


# Return Reason
class ReturnReason(ReturnSnapshot):
    """Use a new code for changes to the historical meaning of a reason."""
    code = models.SlugField(unique=True)
    label = models.CharField(max_length=160)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(code__regex=r"^[-a-zA-Z0-9_]+$", label__regex=r"\S"),
                                   name="ret_reason_present"),
        ]


# Return Status
class ReturnStatus(models.TextChoices):
    REQUESTED = "REQUESTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    RECEIVED = "RECEIVED"
    UNDER_INSPECTION = "UNDER_INSPECTION"
    ACCEPTED = "ACCEPTED"
    PARTIALLY_ACCEPTED = "PARTIALLY_ACCEPTED"
    INSPECTION_REJECTED = "INSPECTION_REJECTED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


# Return Request
class ReturnRequest(ReturnRecord):
    # suborder.order.customer and suborder.vendor are the sole ownership paths.
    suborder = models.ForeignKey("orders.VendorSubOrder", models.PROTECT, related_name="return_requests")
    reference = models.CharField(max_length=40, unique=True, default=return_number, editable=False)
    idempotency_key = models.CharField(max_length=128)
    reason = models.ForeignKey(ReturnReason, models.PROTECT, related_name="requests")
    explanation = models.TextField(blank=True)
    policy_snapshot = models.JSONField(default=dict, blank=True)
    requested_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=24, choices=ReturnStatus, default=ReturnStatus.REQUESTED)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, null=True, blank=True, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "requested_at"], name="ret_status_time")]
        constraints = [
            models.UniqueConstraint(fields=["suborder", "idempotency_key"], name="ret_sub_idempotent"),
            models.CheckConstraint(condition=Q(status__in=ReturnStatus.values, reference__regex=r"\S",
                                               idempotency_key__regex=r"\S"), name="ret_valid_request"),
            models.CheckConstraint(condition=Q(approved_at__isnull=True) | Q(rejected_at__isnull=True),
                                   name="ret_single_decision"),
        ]

    # Model Validation
    def clean(self):
        if not isinstance(self.policy_snapshot, dict):
            raise ValidationError({"policy_snapshot": "Expected a policy object."})
        if self._state.adding and self.status != ReturnStatus.REQUESTED:
            raise ValidationError({"status": "Start in REQUESTED."})


# Return Item
class ReturnItem(ReturnRecord):
    request = models.ForeignKey(ReturnRequest, models.PROTECT, related_name="items")
    order_item = models.ForeignKey("orders.OrderItem", models.PROTECT, related_name="return_items")
    reason = models.ForeignKey(ReturnReason, models.PROTECT, related_name="items")
    requested_quantity = models.PositiveIntegerField()
    approved_quantity = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["request", "order_item"], name="ret_unique_line"),
            models.CheckConstraint(condition=Q(requested_quantity__gt=0)
                                   & (Q(approved_quantity__isnull=True) | Q(approved_quantity__lte=F("requested_quantity"))),
                                   name="ret_approval_bounds"),
        ]

    # Model Validation
    def clean(self):
        if self.request_id and self.order_item_id and not self.order_item.suborder_id == self.request.suborder_id:
            raise ValidationError({"order_item": "The line must belong to this suborder."})


# Return Status History
class ReturnStatusHistory(ReturnSnapshot):
    """Written by the request trigger in the same transaction as the transition."""
    request = models.ForeignKey(ReturnRequest, models.PROTECT, related_name="history")
    previous_status = models.CharField(max_length=24, choices=ReturnStatus, blank=True)
    new_status = models.CharField(max_length=24, choices=ReturnStatus)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["request", "new_status"], name="ret_once_per_state")]


# Evidence Category
class EvidenceCategory(models.TextChoices):
    PRODUCT = "PRODUCT"
    DAMAGE = "DAMAGE"
    INCORRECT_PRODUCT = "INCORRECT_PRODUCT"
    MISSING_COMPONENT = "MISSING_COMPONENT"
    INSPECTION = "INSPECTION"


# Return Evidence
class ReturnEvidence(ReturnSnapshot):
    item = models.ForeignKey(ReturnItem, models.PROTECT, related_name="evidence")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    category = models.CharField(max_length=24, choices=EvidenceCategory)
    object_ref = models.CharField(max_length=255, unique=True, validators=[RegexValidator(OPAQUE_REF_RE)])
    media_type = models.CharField(max_length=64)
    byte_size = models.PositiveBigIntegerField()
    # Optional SPA-12G link to centralized MediaAsset (NULL for legacy private_storage rows).
    media_asset = models.ForeignKey(
        "media_assets.MediaAsset",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="return_evidences",
    )

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(category__in=EvidenceCategory.values, byte_size__gt=0,
                                               object_ref__regex=r"^[A-Za-z0-9_-]+$",
                                               media_type__regex=r"^image/[a-zA-Z0-9.+-]+$"),
                                   name="ret_private_image"),
        ]


# Disposition
class Disposition(models.TextChoices):
    RESTOCKABLE = "RESTOCKABLE"
    DAMAGED = "DAMAGED"
    QUARANTINE = "QUARANTINE"
    NON_RESTOCKABLE = "NON_RESTOCKABLE"


# Return Inspection
class ReturnInspection(ReturnSnapshot):
    """One final count per line, including a zero count for a missing line."""
    item = models.OneToOneField(ReturnItem, models.PROTECT, related_name="inspection")
    inspector = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    inspected_at = models.DateTimeField(default=timezone.now)
    received_quantity = models.PositiveIntegerField()
    accepted_quantity = models.PositiveIntegerField()
    rejected_quantity = models.PositiveIntegerField()
    condition = models.CharField(max_length=100)
    remarks = models.TextField(blank=True)
    disposition = models.CharField(max_length=20, choices=Disposition)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(received_quantity=F("accepted_quantity") + F("rejected_quantity"),
                                               disposition__in=Disposition.values, condition__regex=r"\S"),
                                   name="ret_inspection_balanced"),
        ]


# Pickup Status
class PickupStatus(models.TextChoices):
    PICKUP_SCHEDULED = "PICKUP_SCHEDULED"
    PICKUP_FAILED = "PICKUP_FAILED"
    PICKED_UP = "PICKED_UP"
    IN_TRANSIT = "IN_TRANSIT"
    RECEIVED = "RECEIVED"
    CANCELLED = "CANCELLED"


# Reverse Shipment
class ReverseShipment(ReturnRecord):
    """A failed pickup is retained. A retry uses a new attempt."""
    request = models.ForeignKey(ReturnRequest, models.PROTECT, related_name="reverse_shipments")
    warehouse = models.ForeignKey("warehouses.Warehouse", models.PROTECT, related_name="reverse_shipments")
    pickup_address_snapshot = models.JSONField()
    carrier_code = models.CharField(max_length=64)
    tracking_number = models.CharField(max_length=128, blank=True)
    status = models.CharField(max_length=24, choices=PickupStatus, default=PickupStatus.PICKUP_SCHEDULED)
    scheduled_at = models.DateTimeField()
    picked_up_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    failed_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["request"], condition=~Q(status__in=["PICKUP_FAILED", "CANCELLED"]),
                                    name="ret_one_live_pickup"),
            models.UniqueConstraint(fields=["carrier_code", "tracking_number"], condition=~Q(tracking_number=""),
                                    name="ret_carrier_tracking"),
            models.CheckConstraint(condition=Q(status__in=PickupStatus.values, carrier_code__regex=r"\S"),
                                   name="ret_valid_pickup"),
        ]

    # Model Validation
    def clean(self):
        if not isinstance(self.pickup_address_snapshot, dict) or not self.pickup_address_snapshot:
            raise ValidationError({"pickup_address_snapshot": "Expected a pickup address object."})
        if self.warehouse_id and self.request_id:
            site = self.warehouse
            if not site.returns or site.state != "ACTIVE" or site.vendor_id != self.request.suborder.vendor_id:
                raise ValidationError({"warehouse": "An active return site for this seller is required."})
