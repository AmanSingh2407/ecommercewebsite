"""Domain services for Contact Us submissions and Admin Inquiry Management (FE-1D)."""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, time, timedelta
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone

from accounts.models import User
from authorization.services import has_permission
from content.models import (
    ContactMessage,
    ContactMessageStatus,
    ContactMessageStatusHistory,
    ContactNotificationStatus,
    generate_contact_reference,
)
from vendors.models import VendorMembership

PERM_CONTACT_VIEW = "content.contact.view"
PERM_CONTACT_MANAGE = "content.contact.manage"

DUPLICATE_WINDOW = timedelta(minutes=10)

_HEADER_CTL_RE = re.compile(r"[\r\n\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_BODY_CTL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HTML_TAG_RE = re.compile(r"<[a-zA-Z!/][^>]*>")
_JS_URI_RE = re.compile(r"javascript\s*:", re.IGNORECASE)
_PHONE_RE = re.compile(r"\A\+?[0-9][0-9\s\-()]{6,19}\Z")

_ALLOWED_TRANSITIONS = {
    ContactMessageStatus.NEW: frozenset({
        ContactMessageStatus.IN_PROGRESS,
        ContactMessageStatus.RESOLVED,
        ContactMessageStatus.CLOSED,
    }),
    ContactMessageStatus.IN_PROGRESS: frozenset({
        ContactMessageStatus.RESOLVED,
        ContactMessageStatus.CLOSED,
    }),
    ContactMessageStatus.RESOLVED: frozenset({
        ContactMessageStatus.IN_PROGRESS,
        ContactMessageStatus.CLOSED,
    }),
    ContactMessageStatus.CLOSED: frozenset(),
}

ALLOWED_ORDERINGS = frozenset({
    "created_at", "-created_at",
    "updated_at", "-updated_at",
    "status", "-status",
    "reference_code", "-reference_code",
})


# Contact Error
class ContactError(Exception):
    """Domain error mapped cleanly to HTTP responses."""

    def __init__(self, message: str, *, code: str):
        super().__init__(message)
        self.message = message
        self.code = code


# Require Admin Perm
def _require_admin_perm(actor, perm_code: str) -> User:
    """Require unaffiliated active non-superuser admin with explicit RBAC permission."""
    if not actor or not getattr(actor, "is_authenticated", False):
        raise ContactError("Authentication required.", code="auth_required")
    db_actor = User.objects.filter(pk=actor.pk).first()
    if (
        db_actor is None
        or not db_actor.is_active
        or db_actor.status != User.AccountStatus.ACTIVE
    ):
        raise ContactError("Active administrator account required.", code="access_denied")
    if db_actor.is_superuser:
        raise ContactError(
            "Superuser bypass is not allowed for contact inquiry administration.",
            code="access_denied",
        )
    if VendorMembership.objects.filter(user_id=db_actor.pk, revoked_at__isnull=True).exists():
        raise ContactError(
            "Vendor-affiliated accounts cannot access contact inquiry administration.",
            code="access_denied",
        )
    if not has_permission(db_actor, perm_code):
        raise ContactError(
            "Missing required contact inquiry permission.",
            code="access_denied",
        )
    return db_actor


# Reject Unsafe Markup
def _reject_unsafe_markup(value: str, field_name: str) -> None:
    if _HTML_TAG_RE.search(value) or _JS_URI_RE.search(value):
        raise ContactError(
            f"HTML markup or script content is not allowed in {field_name}.",
            code="unsafe_content",
        )


# Clean Single Line
def _clean_single_line(raw: str, field_name: str, *, max_len: int) -> str:
    if not isinstance(raw, str):
        raise ContactError(f"{field_name} must be text.", code="invalid_input")
    if _HEADER_CTL_RE.search(raw):
        raise ContactError(
            f"Invalid control or newline characters in {field_name}.",
            code="invalid_input",
        )
    cleaned = raw.strip()
    if not cleaned:
        raise ContactError(f"{field_name} is required.", code="invalid_input")
    if len(cleaned) > max_len:
        raise ContactError(f"{field_name} exceeds maximum length.", code="invalid_input")
    _reject_unsafe_markup(cleaned, field_name)
    return cleaned


# Clean Body
def _clean_body(raw: str, field_name: str, *, required: bool, max_len: int) -> str:
    if raw is None:
        raw = ""
    if not isinstance(raw, str):
        raise ContactError(f"{field_name} must be text.", code="invalid_input")
    if _BODY_CTL_RE.search(raw):
        raise ContactError(
            f"Invalid control characters in {field_name}.",
            code="invalid_input",
        )
    cleaned = raw.strip()
    if required and not cleaned:
        raise ContactError(f"{field_name} is required.", code="invalid_input")
    if len(cleaned) > max_len:
        raise ContactError(f"{field_name} exceeds maximum length.", code="invalid_input")
    if cleaned:
        _reject_unsafe_markup(cleaned, field_name)
    return cleaned


# Clean Email
def _clean_email(raw: str) -> str:
    if not isinstance(raw, str) or _HEADER_CTL_RE.search(raw):
        raise ContactError("Invalid email address.", code="invalid_input")
    email = raw.strip().lower()
    if not email or len(email) > 254:
        raise ContactError("Invalid email address.", code="invalid_input")
    try:
        validate_email(email)
    except ValidationError as exc:
        raise ContactError("Invalid email address.", code="invalid_input") from exc
    return email


# Clean Phone
def _clean_phone(raw: str | None) -> str:
    if not raw:
        return ""
    if not isinstance(raw, str) or _HEADER_CTL_RE.search(raw):
        raise ContactError("Invalid phone number.", code="invalid_input")
    phone = raw.strip()
    if not phone:
        return ""
    if not _PHONE_RE.match(phone):
        raise ContactError("Invalid phone number format.", code="invalid_input")
    return phone


def _fingerprint(email: str, subject: str, message: str) -> str:
    norm = f"{email}\n{subject.lower()}\n{message.lower()}".encode("utf-8")
    return hashlib.sha256(norm).hexdigest()


# Date Bounds
def _date_bounds(date_from: date | None, date_to: date | None):
    tz = timezone.get_current_timezone()
    start_dt = (
        timezone.make_aware(datetime.combine(date_from, time.min), tz)
        if date_from is not None
        else None
    )
    end_dt = (
        timezone.make_aware(datetime.combine(date_to + timedelta(days=1), time.min), tz)
        if date_to is not None
        else None
    )
    return start_dt, end_dt


# Queue Contact Notification
def queue_contact_notification(inquiry: ContactMessage) -> str:
    """Integration hook reusing the platform's notification delivery gate.

    External delivery remains disabled until ``COM_NOTIFICATION_DELIVERY_ENABLED``
    and an approved provider configuration are explicitly enabled.
    """
    if not getattr(settings, "COM_NOTIFICATION_DELIVERY_ENABLED", False):
        return ContactNotificationStatus.DISABLED
    providers = getattr(settings, "COM_NOTIFICATION_PROVIDERS", {}) or {}
    if not providers:
        return ContactNotificationStatus.PENDING_PROVIDER
    # Future approved provider dispatch plugs into ``notifications`` here.
    return ContactNotificationStatus.PENDING_PROVIDER


# Public Inquiry Validation, Honeypot & Deduplication
def submit_contact_message(
    *,
    full_name: str,
    email: str,
    subject: str,
    message: str,
    phone: str = "",
    honeypot: str = "",
    user=None,
) -> dict:
    """Validate, sanitize, deduplicate, and store a public Contact Us inquiry."""
    if (honeypot or "").strip():
        raise ContactError("Submission rejected.", code="spam_detected")

    clean_name = _clean_single_line(full_name, "full_name", max_len=150)
    clean_email = _clean_email(email)
    clean_phone = _clean_phone(phone)
    clean_subject = _clean_single_line(subject, "subject", max_len=180)
    clean_message = _clean_body(message, "message", required=True, max_len=5000)

    if len(clean_message) < 10:
        raise ContactError("Message must be at least 10 characters.", code="invalid_input")

    fp = _fingerprint(clean_email, clean_subject, clean_message)
    cutoff = timezone.now() - DUPLICATE_WINDOW
    submitted_by = (
        user
        if user is not None and getattr(user, "is_authenticated", False) and getattr(user, "pk", None)
        else None
    )

    with transaction.atomic():
        if ContactMessage.objects.filter(
            dedupe_fingerprint=fp,
            created_at__gte=cutoff,
        ).exists():
            raise ContactError(
                "A duplicate inquiry was recently submitted. Please wait before submitting again.",
                code="duplicate_submission",
            )

        inquiry = None
        for _ in range(5):
            try:
                inquiry = ContactMessage.objects.create(
                    reference_code=generate_contact_reference(),
                    full_name=clean_name,
                    email=clean_email,
                    phone=clean_phone,
                    subject=clean_subject,
                    message=clean_message,
                    status=ContactMessageStatus.NEW,
                    submitted_by=submitted_by,
                    dedupe_fingerprint=fp,
                    notification_status=ContactNotificationStatus.DISABLED,
                )
                break
            except IntegrityError:
                continue
        if inquiry is None:
            raise ContactError("Could not generate a unique inquiry reference.", code="service_unavailable")

        notif_status = queue_contact_notification(inquiry)
        if notif_status != inquiry.notification_status:
            inquiry.notification_status = notif_status
            inquiry.save(update_fields=["notification_status", "updated_at"])

        ContactMessageStatusHistory.objects.create(
            contact_message=inquiry,
            previous_status=None,
            new_status=ContactMessageStatus.NEW,
            actor=submitted_by,
            note="Inquiry received.",
        )

    return {
        "reference_code": inquiry.reference_code,
        "status": inquiry.status,
        "submitted_at": inquiry.created_at,
        "notification_queued": inquiry.notification_status == ContactNotificationStatus.QUEUED,
        "message": "Your inquiry has been received. Our team will respond soon.",
    }


# Serialize History
def _serialize_history(entry: ContactMessageStatusHistory) -> dict:
    return {
        "id": entry.pk,
        "previous_status": entry.previous_status,
        "new_status": entry.new_status,
        "actor_id": entry.actor_id,
        "note": entry.note,
        "created_at": entry.created_at,
    }


# Serialize Summary
def _serialize_summary(msg: ContactMessage) -> dict:
    return {
        "id": msg.pk,
        "reference_code": msg.reference_code,
        "full_name": msg.full_name,
        "email": msg.email,
        "phone": msg.phone,
        "subject": msg.subject,
        "status": msg.status,
        "notification_status": msg.notification_status,
        "is_authenticated_submission": msg.submitted_by_id is not None,
        "last_handled_by_id": msg.last_handled_by_id,
        "resolved_at": msg.resolved_at,
        "closed_at": msg.closed_at,
        "created_at": msg.created_at,
        "updated_at": msg.updated_at,
    }


# Serialize Detail
def _serialize_detail(msg: ContactMessage) -> dict:
    payload = _serialize_summary(msg)
    payload.update({
        "message": msg.message,
        "admin_note": msg.admin_note,
        "submitted_by_id": msg.submitted_by_id,
        "status_history": [
            _serialize_history(h)
            for h in msg.status_history.order_by("-created_at", "-id")
        ],
    })
    return payload


# List Contact Messages
def list_contact_messages(actor, filters: dict) -> dict:
    _require_admin_perm(actor, PERM_CONTACT_VIEW)
    qs = ContactMessage.objects.all()

    if status_filter := filters.get("status"):
        qs = qs.filter(status=status_filter)

    if search := (filters.get("search") or "").strip():
        qs = qs.filter(
            Q(reference_code__icontains=search)
            | Q(full_name__icontains=search)
            | Q(email__icontains=search)
            | Q(subject__icontains=search)
        )

    start_dt, end_dt = _date_bounds(filters.get("date_from"), filters.get("date_to"))
    if start_dt is not None:
        qs = qs.filter(created_at__gte=start_dt)
    if end_dt is not None:
        qs = qs.filter(created_at__lt=end_dt)

    ordering = filters.get("ordering") or "-created_at"
    if ordering not in ALLOWED_ORDERINGS:
        raise ContactError("Invalid ordering parameter.", code="invalid_input")
    qs = qs.order_by(ordering, "-id")

    page = filters.get("page", 1)
    page_size = filters.get("page_size", 20)
    total = qs.count()
    offset = (page - 1) * page_size
    rows = list(qs[offset : offset + page_size])
    return {
        "count": total,
        "page": page,
        "page_size": page_size,
        "results": [_serialize_summary(m) for m in rows],
    }


# Get Contact Stats
def get_contact_stats(actor, filters: dict) -> dict:
    _require_admin_perm(actor, PERM_CONTACT_VIEW)
    counts = ContactMessage.objects.aggregate(
        total_messages=Count("id"),
        new_messages=Count("id", filter=Q(status=ContactMessageStatus.NEW)),
        in_progress_messages=Count("id", filter=Q(status=ContactMessageStatus.IN_PROGRESS)),
        resolved_messages=Count("id", filter=Q(status=ContactMessageStatus.RESOLVED)),
        closed_messages=Count("id", filter=Q(status=ContactMessageStatus.CLOSED)),
    )
    today = timezone.localdate()
    date_from = filters.get("date_from") or (today - timedelta(days=29))
    date_to = filters.get("date_to") or today
    if date_from > date_to:
        raise ContactError("date_from must be on or before date_to.", code="invalid_input")
    start_dt, end_dt = _date_bounds(date_from, date_to)
    period_count = ContactMessage.objects.filter(
        created_at__gte=start_dt, created_at__lt=end_dt,
    ).count()
    return {
        **counts,
        "period_submissions": {
            "date_from": date_from,
            "date_to": date_to,
            "count": period_count,
        },
    }


# Get Contact Message Detail
def get_contact_message_detail(actor, message_id: UUID) -> dict:
    _require_admin_perm(actor, PERM_CONTACT_VIEW)
    msg = ContactMessage.objects.filter(pk=message_id).first()
    if msg is None:
        raise ContactError("Contact inquiry not found.", code="not_found")
    return _serialize_detail(msg)


# Update Contact Message Status
def update_contact_message_status(
    actor,
    message_id: UUID,
    *,
    target_status: str,
    note: str = "",
) -> dict:
    if target_status not in ContactMessageStatus.values:
        raise ContactError("Invalid inquiry status.", code="invalid_input")
    clean_note = _clean_body(note, "note", required=False, max_len=2000)

    with transaction.atomic():
        db_actor = _require_admin_perm(actor, PERM_CONTACT_MANAGE)
        msg = ContactMessage.objects.select_for_update().filter(pk=message_id).first()
        if msg is None:
            raise ContactError("Contact inquiry not found.", code="not_found")

        previous_status = msg.status
        allowed = _ALLOWED_TRANSITIONS.get(previous_status, frozenset())
        if target_status not in allowed:
            raise ContactError(
                f"Cannot transition inquiry from '{previous_status}' to '{target_status}'.",
                code="invalid_status_transition",
            )

        now = timezone.now()
        msg.status = target_status
        msg.last_handled_by = db_actor
        msg.admin_note = clean_note
        update_fields = ["status", "last_handled_by", "admin_note", "updated_at"]
        if target_status == ContactMessageStatus.RESOLVED:
            msg.resolved_at = now
            update_fields.append("resolved_at")
        elif target_status == ContactMessageStatus.CLOSED:
            msg.closed_at = now
            update_fields.append("closed_at")
        elif target_status == ContactMessageStatus.IN_PROGRESS and msg.resolved_at is not None:
            msg.resolved_at = None
            update_fields.append("resolved_at")
        msg.save(update_fields=update_fields)

        ContactMessageStatusHistory.objects.create(
            contact_message=msg,
            previous_status=previous_status,
            new_status=target_status,
            actor=db_actor,
            note=clean_note,
        )
        return _serialize_detail(msg)
