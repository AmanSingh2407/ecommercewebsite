"""Seller Notification Preferences services (SPA-7).

Strictly separates preference storage from notification generation, templates,
and delivery providers. Never sends real emails/SMS/push/WhatsApp messages and
never allows disabling mandatory security/account/KYC communications.
"""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from vendors.models import (
    EventOrigin,
    MembershipRole,
    NotificationCategory,
    NotificationChannel,
    Vendor,
    VendorEvent,
    VendorNotificationPreference,
    VendorStatus,
)
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorValidationError,
    _append_business_history,
    _require_active_owner,
    get_current_vendor_membership,
)

MAX_BULK_PREFERENCE_UPDATES = 50

# Mandatory communications cannot be suppressed by preference changes.
_CATEGORY_META: dict[str, dict] = {
    NotificationCategory.NEW_ORDER: {"label": "New Order", "group": "orders", "status": "supported", "mandatory": False, "default_email": True, "default_sms": False},
    NotificationCategory.ORDER_STATUS_UPDATE: {"label": "Order Status Update", "group": "orders", "status": "supported", "mandatory": False, "default_email": True, "default_sms": False},
    NotificationCategory.ORDER_CANCELLED: {"label": "Order Cancelled", "group": "orders", "status": "supported", "mandatory": False, "default_email": True, "default_sms": False},
    NotificationCategory.SHIPMENT_UPDATE: {"label": "Shipment Update", "group": "fulfillment", "status": "supported", "mandatory": False, "default_email": True, "default_sms": False},
    NotificationCategory.DELIVERY_UPDATE: {"label": "Delivery Update", "group": "fulfillment", "status": "supported", "mandatory": False, "default_email": True, "default_sms": False},
    NotificationCategory.RETURN_REQUEST: {"label": "Return Request", "group": "returns", "status": "supported", "mandatory": False, "default_email": True, "default_sms": False},
    NotificationCategory.LOW_STOCK_ALERT: {"label": "Low Stock Alert", "group": "inventory", "status": "supported", "mandatory": False, "default_email": True, "default_sms": False},
    NotificationCategory.OUT_OF_STOCK_ALERT: {"label": "Out of Stock Alert", "group": "inventory", "status": "supported", "mandatory": False, "default_email": True, "default_sms": False},
    NotificationCategory.CUSTOMER_REVIEW: {"label": "Customer Review", "group": "reviews", "status": "supported", "mandatory": False, "default_email": True, "default_sms": False},
    NotificationCategory.VENDOR_ACCOUNT_UPDATE: {"label": "Vendor Account Update", "group": "account", "status": "supported", "mandatory": True, "default_email": True, "default_sms": False},
    NotificationCategory.KYC_UPDATE: {"label": "KYC Update", "group": "account", "status": "supported", "mandatory": True, "default_email": True, "default_sms": False},
    NotificationCategory.SECURITY_ALERT: {"label": "Security Alert", "group": "security", "status": "supported", "mandatory": True, "default_email": True, "default_sms": False},
    NotificationCategory.MARKETING_ANNOUNCEMENT: {"label": "Marketing & Announcements", "group": "marketing", "status": "supported", "mandatory": False, "default_email": False, "default_sms": False},
    NotificationCategory.REFUND_UPDATE: {"label": "Refund Update", "group": "financial", "status": "planned", "mandatory": False, "default_email": False, "default_sms": False, "unavailable_reason": "financial_module_not_implemented"},
    NotificationCategory.SETTLEMENT_UPDATE: {"label": "Settlement Update", "group": "financial", "status": "planned", "mandatory": False, "default_email": False, "default_sms": False, "unavailable_reason": "financial_module_not_implemented"},
    NotificationCategory.PAYOUT_UPDATE: {"label": "Payout Update", "group": "financial", "status": "planned", "mandatory": False, "default_email": False, "default_sms": False, "unavailable_reason": "financial_module_not_implemented"},
}

_STORABLE_CHANNELS = frozenset({NotificationChannel.EMAIL, NotificationChannel.SMS})


# Get Supported Notification Channels
def get_supported_notification_channels() -> list[dict]:
    email_ready = bool(getattr(settings, "EMAIL_HOST_USER", "") and getattr(settings, "EMAIL_HOST_PASSWORD", ""))
    sms_ready = bool(getattr(settings, "SMS_GATEWAY_CONFIGURED", False))
    return [
        {
            "code": NotificationChannel.EMAIL,
            "label": "Email",
            "preference_storage_available": True,
            "delivery_available": email_ready,
            "delivery_enforced": False,
            "unavailable_reason": None if email_ready else "email_credentials_unconfigured",
        },
        {
            "code": NotificationChannel.SMS,
            "label": "SMS",
            "preference_storage_available": True,
            "delivery_available": sms_ready,
            "delivery_enforced": False,
            "unavailable_reason": None if sms_ready else "sms_gateway_unconfigured",
        },
        {
            "code": NotificationChannel.IN_APP,
            "label": "In-App",
            "preference_storage_available": False,
            "delivery_available": False,
            "delivery_enforced": False,
            "unavailable_reason": "in_app_feed_not_implemented",
        },
        {
            "code": NotificationChannel.PUSH,
            "label": "Push",
            "preference_storage_available": False,
            "delivery_available": False,
            "delivery_enforced": False,
            "unavailable_reason": "push_provider_not_configured",
        },
        {
            "code": NotificationChannel.WHATSAPP,
            "label": "WhatsApp",
            "preference_storage_available": False,
            "delivery_available": False,
            "delivery_enforced": False,
            "unavailable_reason": "whatsapp_provider_not_configured",
        },
    ]


# Get Supported Notification Categories
def get_supported_notification_categories() -> list[dict]:
    out = []
    for code in NotificationCategory.values:
        meta = _CATEGORY_META[code]
        available = meta["status"] == "supported"
        out.append({
            "code": code,
            "label": meta["label"],
            "group": meta["group"],
            "status": meta["status"],
            "available": available,
            "mandatory": meta["mandatory"],
            "unavailable_reason": meta.get("unavailable_reason"),
        })
    return out


# Default Enabled
def _default_enabled(category: str, channel: str) -> bool:
    meta = _CATEGORY_META[category]
    if channel == NotificationChannel.EMAIL:
        return bool(meta["default_email"])
    if channel == NotificationChannel.SMS:
        return bool(meta["default_sms"])
    return False


# Is Editable
def _is_editable(category: str, channel: str) -> tuple[bool, str | None]:
    meta = _CATEGORY_META[category]
    if meta["status"] != "supported":
        return False, meta.get("unavailable_reason", "category_unavailable")
    if channel not in _STORABLE_CHANNELS:
        return False, "channel_unavailable"
    if meta["mandatory"]:
        return False, "mandatory_notification"
    return True, None


# Get Effective Notification Preferences
def get_effective_notification_preferences(*, vendor_id: UUID, using: str = "default") -> list[dict]:
    """Read-only effective preferences (ZERO database writes on GET)."""
    saved_map: dict[tuple[str, str], VendorNotificationPreference] = {
        (p.category, p.channel): p
        for p in VendorNotificationPreference.objects.using(using).filter(vendor_id=vendor_id)
    }
    rows: list[dict] = []
    for category in NotificationCategory.values:
        meta = _CATEGORY_META[category]
        available = meta["status"] == "supported"
        for channel in (NotificationChannel.EMAIL, NotificationChannel.SMS):
            saved = saved_map.get((category, channel))
            editable, reason = _is_editable(category, channel)
            if meta["mandatory"] and channel == NotificationChannel.EMAIL:
                enabled = True
            elif saved is not None and editable:
                enabled = saved.enabled
            else:
                enabled = _default_enabled(category, channel)
            rows.append({
                "category": category,
                "channel": channel,
                "enabled": enabled,
                "is_saved": saved is not None,
                "mandatory": meta["mandatory"],
                "available": available,
                "editable": editable,
                "unavailable_reason": reason,
                "updated_at": saved.updated_at if saved is not None else None,
            })
    return rows


def _allowed_actions(vendor: Vendor) -> list[str]:
    if vendor.status in (VendorStatus.SUSPENDED, VendorStatus.CLOSED):
        return []
    return ["update_preferences"]


# Build Payload
def _build_payload(vendor: Vendor, *, using: str = "default") -> dict:
    return {
        "vendor_id": vendor.pk,
        "scope": "VENDOR",
        "vendor_status": vendor.status,
        "categories": get_supported_notification_categories(),
        "channels": get_supported_notification_channels(),
        "preferences": get_effective_notification_preferences(vendor_id=vendor.pk, using=using),
        "allowed_actions": _allowed_actions(vendor),
        "delivery_dispatch_integrated": False,
        "limitations": [
            "Preferences are persisted for upcoming dispatch integration; no live dispatch consumer enforces them yet.",
            "Mandatory security, account, and KYC email alerts cannot be disabled.",
            "Marketing announcements default to opt-out (false).",
            "In-app, push, WhatsApp, and planned financial event categories are unavailable.",
        ],
    }


# Get Vendor Notification Preferences
def get_vendor_notification_preferences(*, actor, vendor_id: UUID | None = None, using: str = "default") -> dict:
    """Return effective preferences strictly for the active vendor OWNER (zero DB writes)."""
    membership = get_current_vendor_membership(user=actor, vendor_id=vendor_id, using=using)
    if membership is None or membership.role != MembershipRole.OWNER:
        raise VendorPermissionError(
            "Only the active vendor owner can view notification preferences.", code="OWNER_REQUIRED",
        )
    vendor = Vendor.objects.using(using).filter(pk=membership.vendor_id).first()
    if vendor is None:
        raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
    return _build_payload(vendor, using=using)


# Update Vendor Notification Preferences
@transaction.atomic
def update_vendor_notification_preferences(
    *,
    actor,
    preferences: list[Mapping[str, object]],
    vendor_id: UUID | None = None,
    operation_id: UUID | None = None,
    using: str = "default",
) -> dict:
    """Atomically validate & save editable notification preferences (all-or-nothing)."""
    if not isinstance(preferences, list) or not preferences:
        raise VendorValidationError("Provide at least one notification preference.", code="EMPTY_UPDATE")
    if len(preferences) > MAX_BULK_PREFERENCE_UPDATES:
        raise VendorValidationError("Too many preferences in a single request.", code="BATCH_LIMIT_EXCEEDED")

    membership = get_current_vendor_membership(user=actor, vendor_id=vendor_id, using=using)
    if membership is None or membership.role != MembershipRole.OWNER:
        raise VendorPermissionError(
            "Only the active vendor owner can update notification preferences.", code="OWNER_REQUIRED",
        )
    db_actor, _ = _require_active_owner(actor=actor, vendor_id=membership.vendor_id, using=using)
    vendor = Vendor.objects.using(using).select_for_update().filter(pk=membership.vendor_id).first()
    if vendor is None:
        raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
    if vendor.status == VendorStatus.SUSPENDED:
        raise VendorPermissionError("Suspended vendor cannot modify notification preferences.", code="VENDOR_SUSPENDED")
    if vendor.status == VendorStatus.CLOSED:
        raise VendorConflictError("Closed vendor notification preferences cannot be modified.", code="VENDOR_CLOSED")

    normalized: list[tuple[str, str, bool]] = []
    seen: set[tuple[str, str]] = set()
    for entry in preferences:
        if not isinstance(entry, Mapping):
            raise VendorValidationError("Each preference must be an object.", code="INVALID_PREFERENCE")
        if set(entry.keys()) != {"category", "channel", "enabled"}:
            raise VendorValidationError(
                "Each preference must contain strictly 'category', 'channel', and 'enabled'.",
                code="INVALID_PREFERENCE_FIELDS",
            )
        cat = entry["category"]
        chn = entry["channel"]
        en = entry["enabled"]
        if cat not in _CATEGORY_META:
            raise VendorValidationError(f"Unknown notification category: {cat}.", code="INVALID_CATEGORY")
        if chn not in NotificationChannel.values:
            raise VendorValidationError(f"Unknown notification channel: {chn}.", code="INVALID_CHANNEL")
        if type(en) is not bool:
            raise VendorValidationError("'enabled' must be a boolean.", code="INVALID_BOOLEAN")
        if (cat, chn) in seen:
            raise VendorValidationError("Duplicate category-channel entry in request.", code="DUPLICATE_PREFERENCE")
        seen.add((cat, chn))
        editable, reason = _is_editable(cat, chn)
        if not editable:
            raise VendorValidationError(
                f"Preference {cat}/{chn} cannot be modified ({reason}).",
                code=(reason or "PREFERENCE_LOCKED").upper(),
            )
        normalized.append((cat, chn, en))

    existing_map = {
        (p.category, p.channel): p
        for p in VendorNotificationPreference.objects.using(using).select_for_update().filter(vendor_id=vendor.pk)
    }

    changed = False
    try:
        for cat, chn, en in normalized:
            existing = existing_map.get((cat, chn))
            if existing is not None:
                if existing.enabled != en:
                    existing.enabled = en
                    existing.save(using=using, update_fields=["enabled", "updated_at"])
                    changed = True
            else:
                VendorNotificationPreference.objects.using(using).create(
                    vendor_id=vendor.pk, category=cat, channel=chn, enabled=en,
                )
                changed = True
        if changed:
            _append_business_history(
                vendor_id=vendor.pk,
                actor_id=db_actor.pk,
                event=VendorEvent.NOTIFICATION_PREFERENCES_UPDATED,
                origin=EventOrigin.HUMAN,
                after="UPDATED",
                operation_id=operation_id,
                using=using,
            )
    except (IntegrityError, ValidationError) as exc:
        raise VendorConflictError("Notification preference update conflicted.", code="PREFERENCE_CONFLICT") from exc

    return _build_payload(vendor, using=using)


# Evaluate Notification Preference
def evaluate_notification_preference(*, vendor_id: UUID, category: str, channel: str, using: str = "default") -> bool:
    """Reusable dispatch-time evaluator (never suppresses mandatory security/account alerts)."""
    meta = _CATEGORY_META.get(category)
    if meta is None or meta["status"] != "supported":
        return False
    if meta["mandatory"] and channel == NotificationChannel.EMAIL:
        return True
    if channel not in _STORABLE_CHANNELS:
        return False
    saved = (
        VendorNotificationPreference.objects.using(using)
        .filter(vendor_id=vendor_id, category=category, channel=channel)
        .values_list("enabled", flat=True)
        .first()
    )
    return _default_enabled(category, channel) if saved is None else bool(saved)
