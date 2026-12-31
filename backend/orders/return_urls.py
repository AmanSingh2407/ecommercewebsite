from django.urls import path

from inventory.offer_inventory import PERM_MANAGE_OFFER_INVENTORY

from . import return_access as access, return_evidence_services as evidence
from . import return_inspection_services as inspection, return_serializers as s
from . import return_services as returns, reverse_logistics_services as logistics
from .return_restock_services import restock_return_line
from .return_views import Operation, return_view

PREFIX = {"customer": "orders/marketplace", "admin": "admin", "vendor": "vendor"}
DETAIL = "<uuid:return_id>/"
# Orders URL Routes
urlpatterns = []


# Route
def route(mode, suffix, **methods):
    name = next(iter(methods.values())).name.replace("_", "-")
    urlpatterns.append(path(f"{PREFIX[mode]}/returns/{suffix}", return_view(mode, **methods),
                            name=f"{mode}-returns-{name}"))


route("customer", "", get=Operation("list", returns.list_customer_returns, s.ReturnRow, query=s.ReturnFilters),
      post=Operation("create", returns.create_return_request, s.ReturnRow, body=s.ReturnCreate))
route("customer", "reasons/", get=Operation("reasons", returns.get_available_return_reasons,
                                            s.ReturnReasonRow, query=s.ReasonQuery))
route("customer", "eligibility/", get=Operation("eligibility", returns.evaluate_return_eligibility,
                                                s.EligibilityResult, query=s.EligibilityQuery))
route("customer", "returnable-items/", get=Operation("returnable_items", returns.get_returnable_order_items,
                                                     s.EligibilityResult, query=s.ReturnableQuery))
route("customer", DETAIL, get=Operation("detail", returns.get_customer_return, s.ReturnDetail))
route("customer", DETAIL+"history/", get=Operation("history", returns.get_customer_return_history,
                                                   s.ReturnEvent, query=s.Page))
route("customer", DETAIL+"cancel/", post=Operation("cancel", returns.cancel_return_request, s.ReturnRow))
route("customer", DETAIL+"tracking/", get=Operation("tracking", returns.get_customer_tracking,
                                                    s.ReturnTracking, query=s.Page))

route("vendor", "", get=Operation("list", returns.list_vendor_returns, s.SellerReturn, query=s.ReturnFilters))
route("vendor", DETAIL, get=Operation("detail", returns.get_vendor_return, s.SellerReturn))
route("vendor", DETAIL+"history/", get=Operation("history", returns.get_vendor_return_history,
                                                 s.ReturnEvent, query=s.Page))
route("vendor", DETAIL+"items/", get=Operation("items", returns.get_vendor_return_items,
                                               s.SellerReturnLine, query=s.Page))
route("vendor", DETAIL+"tracking/", get=Operation("tracking", returns.get_vendor_tracking,
                                                  s.ReturnTracking, query=s.Page))
route("vendor", DETAIL+"evidence/", get=Operation(
    "evidence_metadata", evidence.list_vendor_suborder_return_evidence_metadata,
    s.EvidenceMetadata, query=s.Page))


route("admin", "", get=Operation("list", returns.list_admin_returns, s.ReturnRow, query=s.AdminFilters))
route("admin", "pending/", get=Operation("pending", returns.list_pending_returns, s.ReturnRow, query=s.AdminFilters))
route("admin", DETAIL, get=Operation("detail", returns.get_admin_return, s.AdminReturnDetail))
route("admin", DETAIL+"items/", get=Operation("items", returns.get_admin_return_items, s.ReturnLine, query=s.Page))
route("admin", DETAIL+"history/", get=Operation("history", returns.get_admin_return_history,
                                                s.AdminReturnEvent, query=s.Page))
route("admin", DETAIL+"start-review/", post=Operation("start_review", returns.start_return_review,
                                                      s.ReturnRow, access.REVIEW))
route("admin", DETAIL+"approve/", post=Operation("approve", returns.approve_return_request,
                                                 s.ReturnRow, access.APPROVE, body=s.ReturnApproval))
route("admin", DETAIL+"reject/", post=Operation("reject", returns.reject_return_request,
                                                s.ReturnRow, access.REJECT, body=s.ReturnRejection))

for mode in ("customer", "admin"):
    route(mode, DETAIL+"evidence/",
          get=Operation("evidence", evidence.list_return_evidence, s.EvidenceMetadata, access.EVIDENCE,
                        query=s.Page, tag="Return Evidence"),
          post=Operation("attach_evidence", evidence.attach_return_evidence, s.EvidenceReceipt, access.INSPECT,
                         body=s.EvidenceUpload, tag="Return Evidence"))
    route(mode, DETAIL+"evidence/<uuid:evidence_id>/download/",
          get=Operation("download_evidence", evidence.get_return_evidence, None, access.EVIDENCE,
                        tag="Return Evidence"))


# Pickup
def pickup(name, service, **kwargs):
    return Operation(name, service, permission=access.PICKUP, tag="Reverse Logistics", **kwargs)


attempt = DETAIL+"pickups/<uuid:shipment_id>/"
route("admin", DETAIL+"warehouses/", get=pickup("warehouses", logistics.get_eligible_return_warehouses,
                                               output=s.ReturnSite, query=s.Page))
route("admin", DETAIL+"pickups/",
      get=pickup("pickup_history", logistics.get_reverse_shipment_history, output=s.PickupAttempt, query=s.Page),
      post=pickup("schedule", logistics.schedule_reverse_pickup, output=s.PickupAttempt, body=s.PickupSchedule))
route("admin", DETAIL+"pickups/retry/", post=pickup("retry", logistics.retry_reverse_pickup,
                                                   output=s.PickupAttempt, body=s.PickupSchedule))
route("admin", attempt, get=pickup("pickup_detail", logistics.get_reverse_shipment, output=s.PickupAttempt))
for suffix, service, body in (
    ("cancel", logistics.cancel_reverse_pickup, s.Strict),
    ("failure", logistics.record_pickup_failure, s.PickupFailure),
    ("picked-up", logistics.mark_reverse_shipment_picked_up, s.PickupConfirmation),
    ("in-transit", logistics.mark_reverse_shipment_in_transit, s.Strict),
    ("receive", logistics.receive_reverse_shipment, s.Strict),
):
    route("admin", attempt+suffix+"/", post=pickup("pickup_"+suffix.replace("-", "_"), service,
                                                  output=s.PickupAttempt, body=body))

for suffix, method, service, response, body in (
    ("", "get", inspection.get_return_inspection_summary, s.InspectionSummary, s.Strict),
    ("start/", "post", inspection.start_return_inspection, s.ReturnRow, s.Strict),
    ("items/", "post", inspection.record_return_item_inspection, s.InspectionRecord, s.InspectionInput),
    ("finalize/", "post", inspection.finalize_return_inspection, s.ReturnRow, s.Strict),
):
    operation = Operation("inspection_"+(suffix.strip("/") or "summary"), service, response,
                          access.INSPECT, body=body, tag="Return Inspection")
    route("admin", DETAIL+"inspection/"+suffix, **{method: operation})


route("customer", DETAIL+"refunds/", get=Operation(
    "refunds", returns.get_customer_return_refunds, s.ReturnRefundRow, query=s.Page, tag="Return Refunds"))
route("vendor", DETAIL+"refunds/", get=Operation(
    "refunds", returns.get_vendor_return_refunds, s.ReturnRefundRow, query=s.Page, tag="Return Refunds"))
route("admin", DETAIL+"refunds/", get=Operation(
    "refunds", returns.get_admin_return_refunds, s.AdminReturnRefundRow, access.FINANCIAL,
    query=s.Page, tag="Return Refunds"))
route("admin", DETAIL+"financial-context/", get=Operation(
    "financial_context", returns.get_return_financial_context, s.ReturnFinancialContext,
    access.FINANCIAL, tag="Return Refunds"))
route("admin", DETAIL+"inspection/restock/", post=Operation(
    "restock", restock_return_line, s.RestockMovement, PERM_MANAGE_OFFER_INVENTORY,
    body=s.RestockInput, tag="Return Inspection"))
