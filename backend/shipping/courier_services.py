"""Durable courier intake and explicit synchronization to the fulfillment state machine."""
import hashlib
import re
from hmac import compare_digest
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import fulfillment_services as fs
from .models import CourierPickupReference, CourierShipmentLink, CourierTrackingNotice, ShipmentEventSource, ShipmentEvent
from .shiprocket import STATUS_MAP, parse_tracking_webhook

CARRIER = "shiprocket"


# Account Config
def account_config(account):
    accounts = getattr(settings, "SHIPROCKET_ACCOUNTS", {})
    cfg = accounts.get(account, {}) if isinstance(accounts, dict) else {}
    if not getattr(settings, "SHIPROCKET_TRACKING_ENABLED", False) or not isinstance(cfg, dict):
        raise fs.ShipmentError("Courier tracking is disabled.", code="courier_disabled")
    token, name = cfg.get("webhook_token"), cfg.get("scan_timezone")
    if not isinstance(token, str) or not 32 <= len(token) <= 1024 or not isinstance(name, str):
        raise fs.ShipmentError("Courier account is unavailable.", code="courier_disabled")
    try:
        return token, ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise fs.ShipmentError("Courier timezone is unavailable.", code="courier_disabled") from exc


# Authenticate Request
def authenticate(account, received):
    token, zone = account_config(account)
    if not isinstance(received, str) or len(received) > 1024 or not compare_digest(
        token.encode("utf-8"), received.encode("utf-8")
    ):
        raise fs.ShipmentError("Invalid courier token.", code="untrusted_evidence")
    return zone


# Ingest Notice
def ingest_notice(*, account, payload, zone):
    update = parse_tracking_webhook(payload, zone)
    if update is None:
        return
    if update.sent_at > timezone.now():
        raise ValueError("Notification timestamp is in the future.")
    link = CourierShipmentLink.objects.filter(
        pickup__account=account, pickup__provider_pickup_id=update.pickup_id,
        awb=update.awb, provider_order_id=update.order_id,
    ).first()
    if link is None:
        return
    row, created = CourierTrackingNotice.objects.get_or_create(
        link=link, provider_sent_at=update.sent_at,
        defaults=dict(occurred_at=update.occurred_at, status_id=update.status_id),
    )
    if not created and (row.occurred_at, row.status_id) != (update.occurred_at, update.status_id):
        raise fs.ShipmentError("Conflicting replay.", code="courier_conflict")


# Bind Shipment
@transaction.atomic
def bind_shipment(*, actor, shipment_id, pickup_id, provider_order_id, provider_shipment_id, awb, label_sha256=""):
    operator, _, _, suborder, shipment = fs._lock_shipment_hierarchy(
        shipment_id, actor=actor, admin_mode=True, perm_code=fs.PERM_SHIPMENT_TRACK,
    )
    pickup = CourierPickupReference.objects.filter(pk=pickup_id, warehouse_id=shipment.warehouse_id).first()
    _, number = fs._normalize_tracking(CARRIER, awb)
    if (pickup is None or shipment.warehouse_id != suborder.warehouse_id
            or (shipment.carrier_code, shipment.awb_number) != (CARRIER, number)
            or (label_sha256 and not re.fullmatch(r"[0-9a-f]{64}", label_sha256))):
        raise fs.ShipmentError("Courier identity does not match shipment.", code="courier_conflict")
    try:
        row, created = CourierShipmentLink.objects.get_or_create(
            shipment=shipment, defaults=dict(pickup=pickup, awb=number, provider_order_id=provider_order_id,
                                             provider_shipment_id=provider_shipment_id, recorded_by=operator,
                                             label_sha256=label_sha256),
        )
    except IntegrityError as exc:
        raise fs.ShipmentError("Duplicate courier binding.", code="courier_conflict") from exc
    if not created and (row.pickup_id, row.awb, row.provider_order_id, row.provider_shipment_id, row.label_sha256) != (
        pickup.pk, number, provider_order_id, provider_shipment_id, label_sha256
    ):
        raise fs.ShipmentError("Courier identity cannot change.", code="courier_conflict")
    return row


# Notice Rows
def notice_rows(*, actor, shipment_id):
    shipment = fs.get_shipment(actor=actor, shipment_id=shipment_id, mode="admin")
    return CourierTrackingNotice.objects.filter(link__shipment=shipment).order_by("-occurred_at", "-id")


# Sync Notice
@transaction.atomic
def sync_notice(*, actor, shipment_id, notice_id):
    _, _, _, _, shipment = fs._lock_shipment_hierarchy(
        shipment_id, actor=actor, admin_mode=True, perm_code=fs.PERM_SHIPMENT_TRACK,
    )
    notice = CourierTrackingNotice.objects.select_related("link__pickup").filter(
        pk=notice_id, link__shipment=shipment,
    ).first()
    if notice is None:
        raise fs.ShipmentError("Courier notice not found.", code="not_found")
    account_config(notice.link.pickup.account)
    if (shipment.carrier_code, shipment.awb_number) != (CARRIER, notice.link.awb):
        raise fs.ShipmentError("Courier identity changed.", code="courier_conflict")
    # Distinct provider sends of the same scan share one operational event.
    digest = hashlib.sha256(f"{notice.status_id}:{notice.occurred_at.isoformat()}".encode()).hexdigest()
    key = f"sr:{digest}"
    prior = ShipmentEvent.objects.filter(shipment=shipment, provider_event_id=key).first()
    if prior is not None:
        return prior
    latest = shipment.events.order_by("-occurred_at").values_list("occurred_at", flat=True).first()
    if latest and notice.occurred_at < latest:
        raise fs.ShipmentError("Out-of-order courier notice.", code="stale_notice")
    target = STATUS_MAP.get(notice.status_id)
    if target is None:
        raise fs.ShipmentError("Unknown courier status.", code="invalid_status")
    _, event, _, _ = fs.record_shipment_event(
        shipment_id=shipment.pk, new_status=target, event_source=ShipmentEventSource.CARRIER_API,
        occurred_at=notice.occurred_at, provider_event_id=key, actor=actor, admin_mode=True,
        carrier_verified=True, reason="Shiprocket tracking scan", metadata={"scan_code": str(notice.status_id)},
    )
    return event
