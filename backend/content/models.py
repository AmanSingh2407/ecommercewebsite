"""Contact Us inquiry and immutable status history models (FE-1D).

Lives inside the existing ``content`` app (distinct from the ``notifications``
Support Ticket module for authenticated order/vendor/payout disputes).
"""

from __future__ import annotations

import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q

from core.models import BaseModel

_HEX64 = RegexValidator(r"\A[0-9a-f]{64}\Z", "Expected a lowercase SHA-256 hex digest.")


# Generate Contact Reference
def generate_contact_reference() -> str:
    return f"CNT-{secrets.token_hex(5).upper()}"


# Contact Message Status
class ContactMessageStatus(models.TextChoices):
    NEW = "NEW", "New"
    IN_PROGRESS = "IN_PROGRESS", "In Progress"
    RESOLVED = "RESOLVED", "Resolved"
    CLOSED = "CLOSED", "Closed"


# Contact Notification Status
class ContactNotificationStatus(models.TextChoices):
    DISABLED = "DISABLED", "Delivery Disabled"
    PENDING_PROVIDER = "PENDING_PROVIDER", "Pending Provider"
    QUEUED = "QUEUED", "Queued"
    FAILED = "FAILED", "Failed"


# Public Contact Us Inquiry Record
class ContactMessage(BaseModel):
    """Public Contact Us submission stored securely for admin triage."""

    Status = ContactMessageStatus
    NotificationStatus = ContactNotificationStatus

    reference_code = models.CharField(
        max_length=24,
        unique=True,
        default=generate_contact_reference,
        editable=False,
    )
    full_name = models.CharField(max_length=150)
    email = models.EmailField(max_length=254)
    phone = models.CharField(max_length=20, blank=True, default="")
    subject = models.CharField(max_length=180)
    message = models.TextField(max_length=5000)

    status = models.CharField(
        max_length=20,
        choices=ContactMessageStatus.choices,
        default=ContactMessageStatus.NEW,
        db_index=True,
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="contact_messages",
    )
    dedupe_fingerprint = models.CharField(max_length=64, validators=[_HEX64])
    notification_status = models.CharField(
        max_length=24,
        choices=ContactNotificationStatus.choices,
        default=ContactNotificationStatus.DISABLED,
    )
    admin_note = models.TextField(max_length=2000, blank=True, default="")
    last_handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="handled_contact_messages",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["status", "-created_at"], name="cnt_msg_status_created_idx"),
            models.Index(fields=["dedupe_fingerprint", "-created_at"], name="cnt_msg_dedupe_idx"),
            models.Index(fields=["email", "-created_at"], name="cnt_msg_email_created_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=ContactMessageStatus.values),
                name="cnt_msg_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(notification_status__in=ContactNotificationStatus.values),
                name="cnt_msg_valid_notif_status",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(reference_code="")
                    & ~Q(full_name="")
                    & ~Q(email="")
                    & ~Q(subject="")
                    & ~Q(message="")
                ),
                name="cnt_msg_required_nonempty",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.reference_code} [{self.status}]"


# Append-Only Inquiry Status Audit Log
class ContactMessageStatusHistory(BaseModel):
    """Append-only audit trail for ContactMessage status transitions."""

    contact_message = models.ForeignKey(
        ContactMessage,
        on_delete=models.PROTECT,
        related_name="status_history",
    )
    previous_status = models.CharField(
        max_length=20,
        choices=ContactMessageStatus.choices,
        null=True,
        blank=True,
    )
    new_status = models.CharField(
        max_length=20,
        choices=ContactMessageStatus.choices,
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="contact_status_changes",
    )
    note = models.TextField(max_length=2000, blank=True, default="")

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["contact_message", "-created_at"], name="cnt_hist_msg_created_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(new_status__in=ContactMessageStatus.values)
                & (Q(previous_status__isnull=True) | Q(previous_status__in=ContactMessageStatus.values)),
                name="cnt_hist_valid_statuses",
            ),
        ]

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Contact status history records are immutable.")
        self.full_clean()
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Contact status history records cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.contact_message_id}: {self.previous_status} -> {self.new_status}"
