"""Shiprocket contract adapter. Builds request data and parses evidence without network I/O."""
import re
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from .models import ShipmentStatus

STATUS_MAP = {
    6: ShipmentStatus.IN_TRANSIT,
    7: ShipmentStatus.DELIVERED,
    8: ShipmentStatus.CANCELLED,
    9: ShipmentStatus.RTO_INITIATED,
    10: ShipmentStatus.RTO_DELIVERED,
    17: ShipmentStatus.OUT_FOR_DELIVERY,
    18: ShipmentStatus.IN_TRANSIT,
    21: ShipmentStatus.FAILED_ATTEMPT,
    42: ShipmentStatus.PICKED_UP,
    45: ShipmentStatus.CANCELLED,
}

AWB = re.compile(r"[A-Z0-9][A-Z0-9-]{2,99}")
SCAN_FORMAT = "%Y-%m-%d %H:%M:%S"
SENT_FORMAT = "%d %m %Y %H:%M:%S"


# Tracking Update
@dataclass(frozen=True)
class TrackingUpdate:
    awb: str
    order_id: int
    pickup_id: int
    status_id: int
    sent_at: datetime
    occurred_at: datetime


# Parse Tracking Webhook
def parse_tracking_webhook(payload, zone: ZoneInfo):
    if not isinstance(payload, dict):
        raise ValueError("Expected a tracking object.")
    awb, status = payload.get("awb"), payload.get("shipment_status_id")
    # The provider uses this reserved pair when validating a callback URL.
    if awb == "123456" and status == 7:
        return None
    direction = payload.get("is_return")
    if type(direction) is not int or direction not in (0, 1):
        raise ValueError("Invalid shipment direction.")
    if direction == 1:
        return None  # Carrier delivery of a return is not warehouse receipt.
    if type(status) is not int or not 0 < status <= 32767 or not isinstance(awb, str) or not AWB.fullmatch(awb):
        raise ValueError("Invalid shipment identity or status.")
    if status not in STATUS_MAP:
        return None
    order, pickup = payload.get("sr_order_id"), payload.get("pickup_address_id")
    if any(type(value) is not int or not 0 < value < 2**63 for value in (order, pickup)):
        raise ValueError("Missing provider order or pickup identity.")
    try:
        sent = datetime.strptime(payload["current_timestamp"], SENT_FORMAT).replace(tzinfo=zone)
        occurred = datetime.strptime(payload["date"], SCAN_FORMAT).replace(tzinfo=zone)
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError("Missing provider scan timestamp.") from exc
    if occurred > sent:
        raise ValueError("Scan is later than its notification.")
    return TrackingUpdate(awb, order, pickup, status, sent, occurred)


# Tracking Request
def tracking_request(awb):
    if not isinstance(awb, str) or not AWB.fullmatch(awb):
        raise ValueError("Invalid AWB.")
    return "GET", f"/courier/track/awb/{awb}", None


# Assignment Request
def assignment_request(provider_shipment_id):
    if type(provider_shipment_id) is not int or provider_shipment_id <= 0:
        raise ValueError("Invalid provider shipment ID.")
    return "POST", "/courier/assign/awb", {"shipment_id": provider_shipment_id, "is_return": 0}


# Label Request
def label_request(provider_shipment_id):
    if type(provider_shipment_id) is not int or provider_shipment_id <= 0:
        raise ValueError("Invalid provider shipment ID.")
    return "POST", "/courier/generate/label", {"shipment_id": [provider_shipment_id]}
