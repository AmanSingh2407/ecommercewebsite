from django.conf import settings
from django.db import models
from django.db.models import Q

from core.models import BaseModel


# Ticket Category
class TicketCategory(models.TextChoices):
    ORDER = "ORDER"
    PAYMENT = "PAYMENT"
    RETURN = "RETURN"
    PAYOUT = "PAYOUT"
    LISTING = "LISTING"
    OTHER = "OTHER"


# Ticket Status
class TicketStatus(models.TextChoices):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


# Customer & Vendor Support Ticket
class SupportTicket(BaseModel):
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, null=True)
    vendor = models.ForeignKey("vendors.Vendor", models.PROTECT, null=True)
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    category = models.CharField(max_length=12, choices=TicketCategory)
    subject = models.CharField(max_length=160)
    status = models.CharField(max_length=12, choices=TicketStatus, default=TicketStatus.OPEN)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(customer__isnull=True, vendor__isnull=False)
                                   | Q(customer__isnull=False, vendor__isnull=True, customer=models.F("opened_by")),
                                   name="support_single_owner"),
            models.CheckConstraint(condition=Q(category__in=TicketCategory.values, status__in=TicketStatus.values),
                                   name="support_ticket_choices"),
        ]
        indexes = [models.Index(fields=["status", "-created_at"], name="support_queue_status")]


# Support Ticket Thread Message
class TicketMessage(BaseModel):
    ticket = models.ForeignKey(SupportTicket, models.PROTECT, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)
    admin_reply = models.BooleanField(default=False)
    body = models.TextField()


# Ticket Attachment
class TicketAttachment(BaseModel):
    ticket = models.ForeignKey(SupportTicket, models.PROTECT, related_name="attachments")
    asset = models.OneToOneField("media_assets.MediaAsset", models.PROTECT)


# Alert Kind
class AlertKind(models.TextChoices):
    ORDER_CONFIRMED = "ORDER_CONFIRMED"
    SHIPPED = "SHIPPED"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    DELIVERED = "DELIVERED"
    RETURN_APPROVED = "RETURN_APPROVED"
    REFUND_PROCESSED = "REFUND_PROCESSED"
    KYC_STATUS = "KYC_STATUS"
    LISTING_DECISION = "LISTING_DECISION"
    NEW_ORDER = "NEW_ORDER"
    LOW_STOCK = "LOW_STOCK"
    RETURN_REQUEST = "RETURN_REQUEST"
    PAYOUT_RELEASED = "PAYOUT_RELEASED"


# Business Alert
class BusinessAlert(BaseModel):
    """Delivery-disabled queue of business evidence. No contact or OTP content."""

    kind = models.CharField(max_length=24, choices=AlertKind)
    source_id = models.UUIDField()
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, null=True)
    vendor = models.ForeignKey("vendors.Vendor", models.PROTECT, null=True)
    occurred_at = models.DateTimeField()
    context = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["kind", "source_id"], name="alert_business_effect_once"),
            models.CheckConstraint(condition=Q(customer__isnull=True, vendor__isnull=False)
                                   | Q(customer__isnull=False, vendor__isnull=True), name="alert_single_recipient"),
            models.CheckConstraint(condition=Q(kind__in=AlertKind.values), name="alert_kind_valid"),
        ]

# Transactional Notification Dispatch Queue
class AlertDispatch(BaseModel):
    """Permanent per-channel claim. An ambiguous submission is never replayed automatically."""

    class State(models.TextChoices):
        CLAIMED = "CLAIMED"
        ACCEPTED = "ACCEPTED"
        UNKNOWN = "UNKNOWN"

    alert = models.ForeignKey(BusinessAlert, models.PROTECT, related_name="dispatches")
    channel = models.CharField(max_length=8)
    state = models.CharField(max_length=8, choices=State, default=State.CLAIMED)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["alert", "channel"], name="alert_dispatch_once"),
            models.CheckConstraint(condition=Q(channel__in=["EMAIL", "SMS", "WHATSAPP"],
                                               state__in=["CLAIMED", "ACCEPTED", "UNKNOWN"]),
                                   name="alert_dispatch_shape"),
        ]
