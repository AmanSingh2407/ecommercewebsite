"""Read-only seller purchase projections. No account or address joins."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import CharField, Count, F, Max, Min, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Cast, Concat, Left
from rest_framework.exceptions import NotFound

from payments.models import RefundAllocation, RefundSource, RefundStatus
from shipping.fulfillment_services import _PACKED_STATUSES, _SHIPPED_STATUSES
from shipping.models import ShipmentItem, ShipmentStatus
from vendors.models import Vendor, VendorStatus
from . import marketplace_services as orders
from .models import OrderItem, OrderScope, OrderStatus, PaymentStatus, VendorSubOrder
from .return_models import ReturnInspection

_PURCHASE = Q(
    status__in=[OrderStatus.CONFIRMED, OrderStatus.PROCESSING, OrderStatus.PACKED,
                OrderStatus.SHIPPED, OrderStatus.DELIVERED],
    confirmed_at__isnull=False,
    order__payment_status__in=[PaymentStatus.PAID, PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED],
)
_BUYER = "order__customer_id"


# Active Vendor ID
def active_vendor_id(actor):
    _, member = orders._require_vendor_owner(actor)
    if not Vendor.objects.filter(pk=member.vendor_id, status=VendorStatus.ACTIVE).exists():
        raise orders.MarketplaceOrderError("Active vendor required.", code="vendor_inactive")
    return member.vendor_id


# Marketplace Suborders
def marketplace_suborders(vendor_id):
    return VendorSubOrder.objects.filter(
        vendor_id=vendor_id, order__order_scope=OrderScope.MARKETPLACE,
    ).order_by()


def _scope(actor):
    return marketplace_suborders(active_vendor_id(actor))


# Customers
def _customers(scope, params):
    paid = scope.filter(_PURCHASE)
    # A random UUID already unique to this seller. Accept only the canonical
    # first purchase, even when the same account buys from another seller.
    anchor = paid.filter(order__customer_id=OuterRef(_BUYER)).order_by("confirmed_at", "pk")
    rows = paid.values(_BUYER).annotate(
        customer_id=Subquery(anchor.values("pk")[:1]),
        total_orders=Count("order_id", distinct=True),
        first_purchase=Min("confirmed_at"), last_purchase=Max("confirmed_at"),
    )
    if term := params.get("search"):
        matches = paid.filter(Q(order__order_number__icontains=term) |
                              Q(suborder_number__icontains=term)).values(_BUYER)
        # Match the visible alias only, never the buyer's private account name.
        rows = rows.alias(label=Concat(Value("Customer "), Left(Cast("customer_id", CharField()), 8)))
        rows = rows.filter(Q(order__customer_id__in=matches) | Q(label__icontains=term))
    for key, lookup in (("date_from", "first_purchase__date__gte"),
                        ("date_to", "last_purchase__date__lte"),
                        ("min_orders", "total_orders__gte"), ("max_orders", "total_orders__lte")):
        if key in params:
            rows = rows.filter(**{lookup: params[key]})
    if "repeat_customer" in params:
        rows = rows.filter(total_orders__gt=1) if params["repeat_customer"] else rows.filter(total_orders=1)
    return rows.order_by(params.get("ordering", "-last_purchase"), "customer_id")


# Inspections
def _inspections(paid):
    return ReturnInspection.objects.filter(
        item__request__suborder__in=paid,
        item__order_item__suborder_id=F("item__request__suborder_id"),
    )


# Processed Allocations
def processed_allocations(paid):
    return RefundAllocation.objects.filter(
        Q(order_item__isnull=True) | Q(order_item__suborder_id=F("suborder_id")),
        suborder__in=paid, refund__status=RefundStatus.PROCESSED,
        refund__source_type__in=[RefundSource.RETURN, RefundSource.ORDER_CANCELLATION,
                                RefundSource.PARTIAL_CANCELLATION],
        refund__payment__order_id=F("suborder__order_id"), refund__currency=F("suborder__currency"),
    ).order_by()


# Summaries
def _summaries(scope, rows):
    if not rows:
        return []
    paid = scope.filter(_PURCHASE, order__customer_id__in=[r[_BUYER] for r in rows])
    # Aggregate each independent one-to-many relation separately for the page.
    units = dict(OrderItem.objects.filter(
        suborder__in=paid, order_id=F("suborder__order_id"),
    ).values("order__customer_id").annotate(n=Sum("quantity")).values_list("order__customer_id", "n"))
    allocations = processed_allocations(paid).values("suborder__order__customer_id", "suborder__currency").annotate(amount=Sum("amount"))
    refunds = {(r["suborder__order__customer_id"], r["suborder__currency"]): r["amount"] for r in allocations}
    totals = defaultdict(list)
    for r in paid.values(_BUYER, "currency").annotate(gross=Sum("grand_total")).order_by("currency"):
        buyer, currency = r[_BUYER], r["currency"]
        totals[buyer].append(dict(currency=currency, gross_amount=r["gross"],
                                  refunded_amount=refunds.get((buyer, currency), Decimal("0.00"))))
    for row in rows:
        buyer = row.pop(_BUYER)
        row.update(display_name="Customer " + str(row["customer_id"])[:8],
                   repeat_customer=row["total_orders"] > 1, total_quantity=units.get(buyer, 0),
                   purchase_totals=totals[buyer])
    return rows


def _page(qs, params, render):
    page, size = params["page"], params["page_size"]
    start = (page - 1) * size
    return dict(count=qs.count(), page=page, page_size=size, results=render(list(qs[start:start + size])))


# List Vendor Customers
def list_vendor_customers(actor, params):
    scope = _scope(actor)
    return _page(_customers(scope, params), params, lambda rows: _summaries(scope, rows))


# Resolve
def _resolve(actor, customer_id):
    scope = _scope(actor)
    buyer = scope.filter(_PURCHASE, pk=customer_id).values_list(_BUYER, flat=True).first()
    if buyer is None:
        raise NotFound()
    owned = scope.filter(order__customer_id=buyer)
    row = _customers(owned, {}).first()
    if not row or row["customer_id"] != customer_id:
        raise NotFound()
    return owned, row


# History
def _history(scope, params):
    rows = scope.filter(_PURCHASE | Q(status=OrderStatus.CANCELLED))
    if term := params.get("search"):
        rows = rows.filter(Q(order__order_number__icontains=term) | Q(suborder_number__icontains=term))
    for key, lookup in (("status", "status"), ("payment_status", "order__payment_status"),
                        ("date_from", "order__placed_at__date__gte"), ("date_to", "order__placed_at__date__lte")):
        if key in params:
            rows = rows.filter(**{lookup: params[key]})
    return rows.annotate(order_date=F("order__placed_at"), order_number=F("order__order_number"),
                         payment_status=F("order__payment_status")).values(
        "id", "order_number", "suborder_number", "order_date", "status", "payment_status",
        "grand_total", "currency",
    ).order_by(params.get("ordering", "-order_date"), "-id")


# History Rows
def _history_rows(rows):
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    items = OrderItem.objects.filter(suborder_id__in=ids, order_id=F("suborder__order_id")).values(
        "suborder_id").annotate(lines=Count("pk"), units=Sum("quantity"))
    counts = {r["suborder_id"]: r for r in items}
    shipments = ShipmentItem.objects.filter(
        shipment__suborder_id__in=ids, order_item__suborder_id=F("shipment__suborder_id"),
    ).exclude(shipment__status=ShipmentStatus.CANCELLED).values("shipment__suborder_id").annotate(
        allocated_qty=Sum("quantity"),
        packed_qty=Sum("quantity", filter=Q(shipment__status__in=_PACKED_STATUSES), default=0),
        shipped_qty=Sum("quantity", filter=Q(shipment__status__in=_SHIPPED_STATUSES), default=0),
        delivered_qty=Sum("quantity", filter=Q(shipment__status=ShipmentStatus.DELIVERED), default=0),
    )
    progress = {r.pop("shipment__suborder_id"): r for r in shipments}
    key = "item__request__suborder_id"
    returns = dict(_inspections(ids).values(key).annotate(n=Sum("accepted_quantity")).values_list(key, "n"))
    for row in rows:
        pk = row["id"]
        count = counts.get(pk, {})
        row.update(item_count=count.get("lines", 0), total_quantity=count.get("units", 0),
                   returned_quantity=returns.get(pk, 0), fulfillment=progress.get(pk, dict(
                       allocated_qty=0, packed_qty=0, shipped_qty=0, delivered_qty=0)))
    return rows


# Get Vendor Customer
def get_vendor_customer(actor, customer_id):
    scope, row = _resolve(actor, customer_id)
    result = _summaries(scope, [row])[0]
    result.update(
        cancelled_orders=scope.filter(status=OrderStatus.CANCELLED).values("order_id").distinct().count(),
        returned_quantity=_inspections(scope.filter(_PURCHASE)).aggregate(n=Sum("accepted_quantity", default=0))["n"],
        recent_orders=_history_rows(list(_history(scope, {})[:5])),
    )
    return result


# Get Vendor Customer Orders
def get_vendor_customer_orders(actor, customer_id, params):
    scope, _ = _resolve(actor, customer_id)
    return _page(_history(scope, params), params, _history_rows)
