"""Restore verified, sellable returns to their original stock location."""

from checkout.marketplace_services import CHECKOUT_REFERENCE_TYPE
from inventory.models import Inventory, StockMovement, StockReservation
from inventory.offer_inventory import PERM_MANAGE_OFFER_INVENTORY
from inventory.services import restock_returned_items
from warehouses.models import WarehouseState

from .models import Disposition, PickupStatus, ReturnInspection, ReturnStatus
from .return_access import INSPECT, admin, identifier, locked, one, require, write


# Restock Return Line
@write
def restock_return_line(*, actor, request_id, item_id):
    operator = admin(actor, PERM_MANAGE_OFFER_INVENTORY)
    admin(operator, INSPECT)
    request = locked(request_id)
    require(request.status in (ReturnStatus.ACCEPTED, ReturnStatus.PARTIALLY_ACCEPTED, ReturnStatus.COMPLETED),
            "invalid_transition")
    inspection = one(
        ReturnInspection.objects.select_related("item__order_item__stock_reservation"),
        item_id=identifier(item_id), item__request=request,
    )
    quantity = inspection.accepted_quantity
    require(inspection.disposition == Disposition.RESTOCKABLE
            and 0 < quantity <= inspection.received_quantity <= (inspection.item.approved_quantity or 0),
            "restock_ineligible")

    item = inspection.item.order_item
    sub = request.suborder
    hold = item.stock_reservation
    require(item.suborder_id == sub.pk and item.order_id == sub.order_id and item.offer_id
            and hold and hold.status == StockReservation.Status.CONSUMED
            and hold.quantity == item.quantity
            and hold.reference_type == CHECKOUT_REFERENCE_TYPE
            and hold.reference_id == str(sub.order.checkout_session_id),
            "restock_evidence_unavailable")

    # Serialize replay by return request. Every physical write and its movement
    # share this transaction and a reference to the immutable inspection.
    reference = dict(reference_type="RETURN_INSPECTION", reference_id=str(inspection.pk),
                     movement_type=StockMovement.MovementType.RETURN)
    prior = list(StockMovement.objects.filter(**reference)[:2])
    if prior:
        require(len(prior) == 1 and prior[0].inventory_id == hold.inventory_id
                and prior[0].quantity == quantity, "return_conflict")
        return prior[0]

    # Cross-warehouse stock transfer requires a separate verified workflow.
    one(request.reverse_shipments, status=PickupStatus.RECEIVED, received_at__isnull=False,
        warehouse_id=sub.warehouse_id)
    inventory = one(
        Inventory.objects.select_for_update(of=("self",)),
        pk=hold.inventory_id, offer_id=item.offer_id, offer__vendor_id=sub.vendor_id,
        warehouse_id=sub.warehouse_id,
        warehouse__vendor_id=sub.vendor_id, warehouse__state=WarehouseState.ACTIVE,
        is_active=True, track_inventory=True,
    )
    _, movement = restock_returned_items(
        inventory=inventory, quantity=quantity, reference_type=reference["reference_type"],
        reference_id=reference["reference_id"], changed_by=operator, allow_marketplace=True,
    )
    return movement
