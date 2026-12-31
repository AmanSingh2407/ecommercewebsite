"""Manual, authorized reverse pickup attempts. No carrier calls or inferred events."""
from datetime import datetime

from django.utils import timezone

from warehouses.models import Warehouse, WarehouseState
from .models import OrderAddress, ReverseShipment
from .return_access import PICKUP, admin, identifier, locked, one, requests, require, text, transition, write


def _sites(request):
    return Warehouse.objects.filter(vendor_id=request.suborder.vendor_id, returns=True,
                                    state=WarehouseState.ACTIVE)


# Get Eligible Return Warehouses
def get_eligible_return_warehouses(*, actor, request_id):
    admin(actor, PICKUP)
    request = one(requests().select_related("suborder"), pk=identifier(request_id))
    require(request.status == "APPROVED", "invalid_transition")
    return _sites(request).order_by("label", "id").values("id", "label", "city", "region")


# Schedule
def _schedule(actor, request_id, warehouse_id, scheduled_at, carrier_code, tracking_number, *, retry):
    admin(actor, PICKUP)
    request = locked(request_id)
    require(request.status == "APPROVED", "invalid_transition")
    require(isinstance(scheduled_at, datetime) and timezone.is_aware(scheduled_at)
            and scheduled_at >= request.approved_at, "invalid_schedule")
    previous = request.reverse_shipments.order_by("-created_at", "-id").first()
    if retry:
        require(previous and previous.status in ("PICKUP_FAILED", "CANCELLED"), "retry_unavailable")
    else:
        require(previous is None, "pickup_exists")
    site = one(_sites(request).select_for_update(), pk=identifier(warehouse_id))
    address = OrderAddress.objects.filter(
        order_id=request.suborder.order_id, address_type=OrderAddress.AddressType.SHIPPING
    ).values("full_name", "phone", "address_line_1", "address_line_2", "landmark", "city",
             "state", "postal_code", "country").first()
    require(address and address["address_line_1"] and address["postal_code"], "pickup_address_unavailable")
    return ReverseShipment.objects.create(
        request=request, warehouse=site, pickup_address_snapshot=address, scheduled_at=scheduled_at,
        carrier_code=text(carrier_code), tracking_number=text(tracking_number, optional=True))


# Schedule Reverse Pickup
@write
def schedule_reverse_pickup(*, actor, request_id, warehouse_id, scheduled_at, carrier_code, tracking_number=""):
    return _schedule(actor, request_id, warehouse_id, scheduled_at, carrier_code, tracking_number, retry=False)


# Retry Reverse Pickup
@write
def retry_reverse_pickup(*, actor, request_id, warehouse_id, scheduled_at, carrier_code, tracking_number=""):
    return _schedule(actor, request_id, warehouse_id, scheduled_at, carrier_code, tracking_number, retry=True)


# Attempt
def _attempt(actor, request_id, shipment_id, allowed):
    operator = admin(actor, PICKUP)
    request = locked(request_id)
    shipment = one(request.reverse_shipments.select_for_update(), pk=identifier(shipment_id))
    require(request.status == "APPROVED" and shipment.status in allowed, "invalid_transition")
    return operator, request, shipment


# Record
def _record(shipment, status, **fields):
    # Warehouse eligibility applies at assignment. Record actual events even if
    # the site later becomes inactive. 0006 protects the stored assignment.
    changed = ReverseShipment.objects.filter(pk=shipment.pk, status=shipment.status).update(
        status=status, updated_at=timezone.now(), **fields)
    require(changed == 1, "return_conflict")
    shipment.refresh_from_db()
    return shipment


# Cancel Reverse Pickup
@write
def cancel_reverse_pickup(*, actor, request_id, shipment_id):
    _, _, shipment = _attempt(actor, request_id, shipment_id, ["PICKUP_SCHEDULED"])
    return _record(shipment, "CANCELLED")


# Record Pickup Failure
@write
def record_pickup_failure(*, actor, request_id, shipment_id, failure_reason):
    _, _, shipment = _attempt(actor, request_id, shipment_id, ["PICKUP_SCHEDULED"])
    return _record(shipment, "PICKUP_FAILED", failed_at=timezone.now(), failure_reason=text(failure_reason))


# Mark Reverse Shipment Picked Up
@write
def mark_reverse_shipment_picked_up(*, actor, request_id, shipment_id, tracking_number=None):
    _, _, shipment = _attempt(actor, request_id, shipment_id, ["PICKUP_SCHEDULED"])
    tracking = shipment.tracking_number if tracking_number is None else text(tracking_number)
    require(len(tracking) <= 128 and (not shipment.tracking_number or shipment.tracking_number == tracking),
            "tracking_conflict")
    return _record(shipment, "PICKED_UP", picked_up_at=timezone.now(), tracking_number=tracking)


# Mark Reverse Shipment In Transit
@write
def mark_reverse_shipment_in_transit(*, actor, request_id, shipment_id):
    _, _, shipment = _attempt(actor, request_id, shipment_id, ["PICKED_UP"])
    return _record(shipment, "IN_TRANSIT")


# Receive Reverse Shipment
@write
def receive_reverse_shipment(*, actor, request_id, shipment_id):
    operator, request, shipment = _attempt(actor, request_id, shipment_id, ["PICKED_UP", "IN_TRANSIT"])
    received = _record(shipment, "RECEIVED", received_at=timezone.now())
    transition(request, operator, "RECEIVED")
    return received


# Get Reverse Shipment History
def get_reverse_shipment_history(*, actor, request_id):
    admin(actor, PICKUP)
    request = one(requests(), pk=identifier(request_id))
    return request.reverse_shipments.order_by("created_at", "id").values(
        "id", "warehouse_id", "carrier_code", "tracking_number", "status", "scheduled_at",
        "picked_up_at", "received_at", "failed_at", "failure_reason", "created_at", "updated_at")


# Get Reverse Shipment
def get_reverse_shipment(*, actor, request_id, shipment_id):
    history = get_reverse_shipment_history(actor=actor, request_id=request_id)
    return one(history, pk=identifier(shipment_id))
