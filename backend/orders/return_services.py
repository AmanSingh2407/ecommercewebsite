"""Customer returns, seller projections, review decisions and historical finances."""
from datetime import date
from decimal import Decimal, ROUND_DOWN

from django.db.models import F, OuterRef, Prefetch, Q, Subquery
from django.utils import timezone

from payments.models import Payment, RefundAllocation, RefundReconciliation, RefundSource
from .models import Invoice, InvoiceItem, ReturnItem, ReturnRequest, ReturnStatus
from .return_access import (
    APPROVE, FINANCIAL, REJECT, REVIEW, VIEW, ReturnError as ReturnError, admin, customer,
    identifier, locked, one, requests, require, text, transition, vendor_id, write,
)
from .return_evidence_services import (
    attach_return_evidence as attach_return_evidence, get_return_evidence as get_return_evidence,
)
from .return_eligibility import (
    calculate_returnable_quantity as calculate_returnable_quantity,
    evaluate_return_eligibility as evaluate_return_eligibility,
    get_available_return_reasons as get_available_return_reasons,
    get_returnable_order_items as get_returnable_order_items,
    evaluate_lines, owned_suborder,
)


# Payload
def _payload(items, reason_id):
    require(isinstance(items, (list, tuple)) and items, "invalid_items")
    result = {}
    for row in items:
        require(isinstance(row, dict) and {"order_item_id", "quantity"} <= row.keys()
                and row.keys() <= {"order_item_id", "quantity", "reason_id"}, "invalid_items")
        pk = identifier(row["order_item_id"])
        require(pk not in result, "duplicate_item")
        qty = row["quantity"]
        require(type(qty) is int and qty > 0, "invalid_quantity")
        result[pk] = (qty, identifier(row.get("reason_id", reason_id)))
    return result


# Create Return Request
@write
def create_return_request(*, user, suborder_id, reason_id, items, idempotency_key, explanation=""):
    # Serialize keys across this customer's suborders. 0006 also serializes each
    # original line. Insert in UUID order to keep multi-line lock order stable.
    owner = customer(user, lock=True)
    sub = owned_suborder(owner, suborder_id)
    key = text(idempotency_key)
    require(len(key) <= 128, "invalid_idempotency_key")
    reason = identifier(reason_id)
    note = text(explanation, optional=True)
    payload = _payload(items, reason)
    existing = list(requests().filter(suborder__order__customer=owner, idempotency_key=key)[:2])
    if existing:
        prior = existing[0]
        saved = {pk: (qty, why) for pk, qty, why in prior.items.values_list(
            "order_item_id", "requested_quantity", "reason_id")}
        require(len(existing) == 1 and prior.suborder_id == sub.pk and prior.reason_id == reason
                and prior.explanation == note and saved == payload, "idempotency_conflict")
        return prior

    now = timezone.now()
    rows = evaluate_lines(sub, list(payload), at=now)
    require(reason in {why for _, why in payload.values()}, "invalid_reason")
    for pk, (qty, why) in payload.items():
        row = rows[pk]
        require(row["eligible"], row["error_code"])
        require(why in row["reason_ids"], "invalid_reason")
        require(qty <= row["returnable_quantity"], "invalid_quantity")
    request = ReturnRequest.objects.create(
        suborder=sub, changed_by=owner, idempotency_key=key, requested_at=now,
        reason_id=reason, explanation=note,
        policy_snapshot={str(pk): row["policy"] for pk, row in rows.items()},
    )
    ReturnItem.objects.bulk_create([
        ReturnItem(request=request, order_item_id=pk, requested_quantity=payload[pk][0],
                   reason_id=payload[pk][1]) for pk in sorted(payload)
    ])
    return request


def _customer_requests(user):
    return requests().filter(suborder__order__customer=customer(user))


# Filtered
def _filtered(qs, *, status=None, suborder_id=None, reason_id=None, date_from=None, date_to=None):
    if status is not None:
        require(status in ReturnStatus.values, "invalid_status")
        qs = qs.filter(status=status)
    if suborder_id is not None:
        qs = qs.filter(suborder_id=identifier(suborder_id))
    if reason_id is not None:
        qs = qs.filter(reason_id=identifier(reason_id))
    if date_from:
        qs = qs.filter(requested_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(requested_at__date__lte=date_to)
    return qs


# List Customer Returns
def list_customer_returns(*, user, **filters):
    return _filtered(_customer_requests(user), **filters).select_related("reason").order_by("-requested_at", "-id")


# Get Customer Return
def get_customer_return(*, user, request_id):
    return one(list_customer_returns(user=user).prefetch_related("items__reason"), pk=identifier(request_id))


# Get Customer Return History
def get_customer_return_history(*, user, request_id):
    request = one(_customer_requests(user), pk=identifier(request_id))
    return request.history.values("previous_status", "new_status", "created_at")


# Cancel Return Request
@write
def cancel_return_request(*, user, request_id):
    owner = customer(user)
    request = locked(request_id, owner=owner)
    require(request.status in ("REQUESTED", "UNDER_REVIEW", "APPROVED"), "invalid_transition")
    require(not request.reverse_shipments.exclude(status__in=["CANCELLED", "PICKUP_FAILED"]).exists(),
            "pickup_active")
    return transition(request, owner, "CANCELLED", cancelled_at=timezone.now())


def _vendor_requests(actor):
    return requests().filter(suborder__vendor_id=vendor_id(actor))


# List Vendor Returns
def list_vendor_returns(*, actor, **filters):
    return _filtered(_vendor_requests(actor), **filters).order_by("-requested_at", "-id").values(
        "id", "reference", "suborder__suborder_number", "reason__code", "requested_at", "status")


# Get Vendor Return
def get_vendor_return(*, actor, request_id):
    row = one(list_vendor_returns(actor=actor), pk=identifier(request_id))
    row["items"] = ReturnItem.objects.filter(request_id=row["id"]).order_by("id").values(
        "id", "order_item__seller_sku", "order_item__product_name", "requested_quantity",
        "approved_quantity", "reason__code")
    return row


# Get Vendor Return History
def get_vendor_return_history(*, actor, request_id):
    request = one(_vendor_requests(actor), pk=identifier(request_id))
    return request.history.values("previous_status", "new_status", "created_at")


# List Admin Returns
def list_admin_returns(*, actor, customer_id=None, vendor_id=None, order_id=None, suborder_id=None,
                       status=None, reason_id=None, date_from=None, date_to=None):
    admin(actor, VIEW)
    qs = requests().select_related("suborder", "reason")
    if customer_id is not None:
        require(type(customer_id) is int and 0 < customer_id < 2**63, "invalid_identifier")
        qs = qs.filter(suborder__order__customer_id=customer_id)
    for name, value in (("suborder__vendor_id", vendor_id), ("suborder__order_id", order_id),
                        ("suborder_id", suborder_id), ("reason_id", reason_id)):
        if value is not None:
            qs = qs.filter(**{name: identifier(value)})
    if status is not None:
        require(status in ReturnStatus.values, "invalid_status")
        qs = qs.filter(status=status)
    require(all(d is None or type(d) is date for d in (date_from, date_to))
            and (not date_from or not date_to or date_from <= date_to), "invalid_dates")
    if date_from:
        qs = qs.filter(requested_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(requested_at__date__lte=date_to)
    return qs.order_by("-requested_at", "-id")


# List Pending Returns
def list_pending_returns(*, actor, **filters):
    return list_admin_returns(actor=actor, **filters).filter(status__in=["REQUESTED", "UNDER_REVIEW"])


# Get Admin Return
def get_admin_return(*, actor, request_id):
    qs = list_admin_returns(actor=actor).prefetch_related("items__reason")
    return one(qs, pk=identifier(request_id))


# Get Admin Return History
def get_admin_return_history(*, actor, request_id):
    admin(actor, VIEW)
    return one(requests(), pk=identifier(request_id)).history.all()


# Start Return Review
@write
def start_return_review(*, actor, request_id):
    reviewer = admin(actor, REVIEW)
    request = locked(request_id)
    require(request.status == "REQUESTED", "invalid_transition")
    return transition(request, reviewer, "UNDER_REVIEW")


# Admin Return Request Approval
@write
def approve_return_request(*, actor, request_id, quantities):
    """Explicit return-item UUID -> approved count, including zero for a declined line."""
    reviewer = admin(actor, APPROVE)
    request = locked(request_id)
    require(request.status == "UNDER_REVIEW", "invalid_transition")
    require(isinstance(quantities, dict) and quantities, "invalid_decision")
    decisions = {identifier(k): v for k, v in quantities.items()}
    items = list(request.items.select_for_update().order_by("id"))
    require(len(decisions) == len(quantities) and set(decisions) == {i.pk for i in items}, "invalid_decision")
    for item in items:
        qty = decisions[item.pk]
        require(item.approved_quantity is None and type(qty) is int
                and 0 <= qty <= item.requested_quantity, "invalid_quantity")
        item.approved_quantity = qty
    require(any(decisions.values()), "invalid_decision")
    ReturnItem.objects.bulk_update(items, ["approved_quantity"])
    return transition(request, reviewer, "APPROVED", reviewer=reviewer, approved_at=timezone.now())


# Admin Return Request Rejection
@write
def reject_return_request(*, actor, request_id, rejection_reason):
    reviewer = admin(actor, REJECT)
    request = locked(request_id)
    require(request.status == "UNDER_REVIEW", "invalid_transition")
    return transition(request, reviewer, "REJECTED", reviewer=reviewer, rejected_at=timezone.now(),
                      rejection_reason=text(rejection_reason))


# Return Refunds
def _return_refunds(request):
    sub = request.suborder
    allocations = RefundAllocation.objects.filter(
        Q(order_item__isnull=True, return_item__isnull=True)
        | Q(order_item__suborder_id=request.suborder_id, return_item__request=request,
            return_item__order_item_id=F("order_item_id")),
        suborder_id=request.suborder_id,
    ).order_by("id")
    return request.refunds.filter(
        source_type=RefundSource.RETURN, source_reference=str(request.pk),
        payment__order_id=sub.order_id, currency=sub.currency,
    ).prefetch_related(Prefetch("allocations", queryset=allocations)).order_by("-requested_at", "-id")


# Get Customer Return Refunds
def get_customer_return_refunds(*, user, request_id):
    return _return_refunds(one(_customer_requests(user), pk=identifier(request_id)))


# Get Vendor Return Refunds
def get_vendor_return_refunds(*, actor, request_id):
    return _return_refunds(one(_vendor_requests(actor), pk=identifier(request_id)))


# Get Admin Return Refunds
def get_admin_return_refunds(*, actor, request_id):
    admin(actor, FINANCIAL)
    request = one(requests(), pk=identifier(request_id))
    observations = RefundReconciliation.objects.filter(attempt__refund_id=OuterRef("pk")).order_by(
        "-observed_at", "-id")
    return _return_refunds(request).select_related("dispatch").annotate(
        latest_observation_outcome=Subquery(observations.values("outcome")[:1]),
        latest_observation_at=Subquery(observations.values("observed_at")[:1]),
    )


# Snapshot Refund Caps
def snapshot_refund_caps(line):
    """Compute only the original per-quantity limits enforced by rf_line."""
    accepted = line["accepted_quantity"]
    approved = line["approved_quantity"]
    ordered = line["order_item__quantity"]
    if type(accepted) is not int or type(approved) is not int or not 0 <= accepted <= approved <= ordered:
        return None

    def cap(field):
        return (line["order_item__" + field] * accepted / ordered).quantize(
            Decimal("0.01"), rounding=ROUND_DOWN)

    return dict(product_ceiling=cap("line_subtotal"), tax_ceiling=cap("line_tax")) if ordered else None


# Get Return Financial Context
def get_return_financial_context(*, actor, request_id):
    """Read-only references for a future refund decision. No prorating or refund quote."""
    admin(actor, FINANCIAL)
    request = one(requests().select_related("suborder__order"), pk=identifier(request_id))
    sub = request.suborder
    payment = Payment.objects.filter(order_id=sub.order_id).values("id", "currency", "status").first()
    invoices = Invoice.objects.filter(order_id=sub.order_id, suborder=sub, vendor_id=sub.vendor_id)
    headers = list(invoices.values("id", "invoice_number", "status", "is_legal_tax_invoice", "currency"))
    fields = ("quantity", "unit_mrp", "unit_selling_price", "unit_base_price", "unit_tax_amount",
              "line_subtotal", "line_discount", "line_total", "line_tax", "tax_percentage",
              "tax_rate_code", "hsn_sac_code", "is_tax_inclusive", "coupon_discount",
              "coupon_funding_source", "coupon_funded_by_vendor_id")
    lines = list(request.items.order_by("id").values(
        "id", "order_item_id", "requested_quantity", "approved_quantity",
        *["order_item__" + field for field in fields], accepted_quantity=F("inspection__accepted_quantity")))
    for line in lines:
        line["snapshot_caps"] = snapshot_refund_caps(line)
    tax_lines = list(InvoiceItem.objects.filter(invoice__in=invoices, order_item_id__in=[
        row["order_item_id"] for row in lines]).values("id", "invoice_id", "order_item_id",
        "taxable_value", "cgst_amount", "sgst_amount", "igst_amount", "utgst_amount", "cess_amount"))
    missing = []
    if not payment:
        missing.append("payment")
    if not headers:
        missing.append("invoice")
    if {r["order_item_id"] for r in lines} - {r["order_item_id"] for r in tax_lines}:
        missing.append("invoice_lines")
    if any(r["approved_quantity"] is None for r in lines):
        missing.append("approval")
    if any(r["approved_quantity"] and r["accepted_quantity"] is None for r in lines):
        missing.append("inspection")
    if sub.currency != sub.order.currency or any(row and row["currency"] != sub.currency
                                                for row in [payment, *headers]):
        missing.append("consistent_currency")
    return dict(request_id=request.pk, order_id=sub.order_id, suborder_id=sub.pk, vendor_id=sub.vendor_id,
                currency=sub.currency, shipping_charge=sub.shipping_charge, shipping_tax=sub.shipping_tax,
                shipping_discount=sub.shipping_discount, cod_fee=sub.cod_fee, cod_tax=sub.cod_tax,
                coupon_discount_total=sub.coupon_discount_total, payment=payment, invoices=headers,
                lines=lines, invoice_lines=tax_lines, missing=missing, refund_policy_resolved=False)


# Get Customer Tracking
def get_customer_tracking(*, user, request_id):
    return _tracking(one(_customer_requests(user), pk=identifier(request_id)))


# Get Vendor Tracking
def get_vendor_tracking(*, actor, request_id):
    return _tracking(one(_vendor_requests(actor), pk=identifier(request_id)))


def _tracking(request):
    return request.reverse_shipments.order_by("-created_at", "-id").values(
        "id", "status", "carrier_code", "tracking_number", "scheduled_at", "picked_up_at",
        "received_at", "failed_at")


# Get Vendor Return Items
def get_vendor_return_items(*, actor, request_id):
    return get_vendor_return(actor=actor, request_id=request_id)["items"]


# Get Admin Return Items
def get_admin_return_items(*, actor, request_id):
    admin(actor, VIEW)
    return one(requests(), pk=identifier(request_id)).items.order_by("id")
