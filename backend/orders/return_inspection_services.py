"""Physical inspection only. Dispositions are recorded without stock movements."""
from django.db.models import Count, Sum

from .models import Disposition, ReturnInspection
from .return_access import INSPECT, admin, identifier, locked, one, requests, require, text, transition, write


# Start Return Inspection
@write
def start_return_inspection(*, actor, request_id):
    inspector = admin(actor, INSPECT)
    request = locked(request_id)
    require(request.status == "RECEIVED", "invalid_transition")
    return transition(request, inspector, "UNDER_INSPECTION")


# Record Return Item Inspection
@write
def record_return_item_inspection(*, actor, request_id, item_id, received_quantity, accepted_quantity,
                                  rejected_quantity, condition, disposition, remarks="", reason=""):
    inspector = admin(actor, INSPECT)
    request = locked(request_id)
    require(request.status == "UNDER_INSPECTION", "invalid_transition")
    item = one(request.items.select_for_update(), pk=identifier(item_id))
    require(not ReturnInspection.objects.filter(item=item).exists(), "already_inspected")
    require(all(type(v) is int and v >= 0 for v in (received_quantity, accepted_quantity, rejected_quantity))
            and item.approved_quantity and received_quantity <= item.approved_quantity
            and accepted_quantity + rejected_quantity == received_quantity, "invalid_quantity")
    require(disposition in Disposition.values, "invalid_disposition")
    note = text(remarks, optional=True)
    reason = text(reason, optional=True)
    if reason:
        note = f"Reason: {reason}\n{note}".rstrip()
    return ReturnInspection.objects.create(
        item=item, inspector=inspector, received_quantity=received_quantity, accepted_quantity=accepted_quantity,
        rejected_quantity=rejected_quantity, condition=text(condition), disposition=disposition, remarks=note)


# Summary
def _summary(request):
    totals = request.items.filter(approved_quantity__gt=0).aggregate(
        required=Count("id"), inspected=Count("inspection"), approved=Sum("approved_quantity"),
        received=Sum("inspection__received_quantity"), accepted=Sum("inspection__accepted_quantity"),
        rejected=Sum("inspection__rejected_quantity"))
    outcome = None
    if totals["required"] and totals["inspected"] == totals["required"]:
        if not totals["accepted"]:
            outcome = "INSPECTION_REJECTED"
        elif totals["accepted"] == totals["approved"]:
            outcome = "ACCEPTED"
        else:
            outcome = "PARTIALLY_ACCEPTED"
    return dict(totals, outcome=outcome)


# Get Return Inspection Summary
def get_return_inspection_summary(*, actor, request_id):
    admin(actor, INSPECT)
    return _summary(one(requests(), pk=identifier(request_id)))


# Finalize Return Inspection
@write
def finalize_return_inspection(*, actor, request_id):
    inspector = admin(actor, INSPECT)
    request = locked(request_id)
    require(request.status == "UNDER_INSPECTION", "invalid_transition")
    outcome = _summary(request)["outcome"]
    require(outcome, "inspection_incomplete")
    return transition(request, inspector, outcome)
