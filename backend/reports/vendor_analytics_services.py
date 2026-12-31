"""Tenant-scoped reporting. Aggregate independent relations before combining metrics."""
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
from itertools import islice

from django.db.models import Avg, Count, Exists, F, OuterRef, Q, Sum
from django.db.models.functions import Coalesce, Trunc
from django.utils import timezone
from rest_framework.exceptions import NotFound

from catalog.models import OfferReviewStatus
from catalog.offer_services import Action, _operational_offers
from inventory.models import Inventory
from inventory.offer_inventory import get_bulk_offer_availability
from orders.models import OrderItem, OrderStatus
from orders.return_models import ReturnRequest, ReturnStatus, ReturnStatusHistory
from orders.vendor_customer_services import (
    _PURCHASE, _inspections, active_vendor_id, marketplace_suborders, processed_allocations,
)
from warehouses.models import Warehouse
from .vendor_analytics_periods import INTERVALS, TZ, bounds, buckets, windows


# Ratio
def ratio(value, base, scale=1):
    if not base:
        return None
    return (Decimal(value) * scale / base).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# Change
def change(current, previous):
    delta = current - previous
    direction = "flat" if not delta else "down" if delta < 0 else "up" if previous else "new"
    return dict(current=current, previous=previous, change=delta,
                percentage=ratio(delta, previous, 100), direction=direction)


# Lines
def lines(paid):
    return OrderItem.objects.filter(suborder__in=paid, order_id=F("suborder__order_id")).order_by()


# Sales
def sales(paid, window, currency, interval=None):
    # Group all three measures on the same suborder confirmation clock.
    def grouped(qs, prefix):
        qs = qs.annotate(code=F(prefix + "currency"))
        if interval:
            return qs.annotate(bucket=Trunc(prefix + "confirmed_at", INTERVALS[interval],
                                            tzinfo=TZ)).values("code", "bucket")
        return qs.values("code")

    def key(row):
        return row["code"], row["bucket"].date() if interval else None

    aggregates = grouped(paid, "").annotate(
        gross_sales=Sum("grand_total"), orders=Count("order_id", distinct=True), suborders=Count("pk"),
        product_subtotal=Sum("subtotal"), product_tax=Sum("tax_total"), shipping=Sum("shipping_charge"),
        shipping_tax=Sum("shipping_tax"), coupon_discount=Sum("coupon_discount_total"),
        cod_fee=Sum("cod_fee"), cod_tax=Sum("cod_tax"),
    )
    amounts = {key(r): r for r in aggregates}
    units = {key(r): r["units"] for r in grouped(lines(paid), "suborder__").annotate(units=Sum("quantity"))}
    refunds = {key(r): r["amount"] for r in grouped(processed_allocations(paid), "suborder__").annotate(
        amount=Sum("amount"))}
    codes = [currency] if currency else sorted({k[0] for k in amounts})
    result = []
    for bucket, start, end in (buckets(window, interval) if interval else [(None, *window)]):
        for code in codes:
            k = (code, bucket)
            row = amounts.get(k, {})
            point = {field: row.get(field, 0) for field in (
                "gross_sales", "orders", "suborders", "product_subtotal", "product_tax",
                "shipping", "shipping_tax", "coupon_discount", "cod_fee", "cod_tax")}
            point.update(currency=code, products_sold=units.get(k, 0), refunded_amount=refunds.get(k, 0),
                         average_order_value=ratio(point["gross_sales"], point["orders"]))
            if interval:
                point.update(period_start=start, period_end=end)
            result.append(point)
    return result


# Order Metrics
def order_metrics(scope, window):
    rows = scope.filter(**bounds("created_at", window))
    distribution = dict.fromkeys(OrderStatus.values, 0)
    distribution.update(dict(rows.values("status").annotate(n=Count("pk")).values_list("status", "n")))
    total = sum(distribution.values())
    result = dict(suborders=total, distinct_orders=rows.values("order_id").distinct().count(),
                  status_counts=distribution, delivery_rate=ratio(distribution["DELIVERED"], total, 100),
                  cancellation_rate=ratio(distribution["CANCELLED"], total, 100))
    for name, start, end in (("fulfillment", "confirmed_at", "shipped_at"),
                             ("delivery", "shipped_at", "delivered_at")):
        stats = rows.filter(**{end + "__gte": F(start)}).aggregate(
            duration=Avg(F(end) - F(start)), samples=Count("pk"))
        duration = stats["duration"]
        result[name] = dict(samples=stats["samples"], average_seconds=(
            round(duration.total_seconds(), 2) if duration is not None else None))
    return result


# Customer Metrics
def customer_metrics(paid, history, window):
    # Earlier purchases across every seller warehouse and currency determine acquisition.
    prior = history.filter(_PURCHASE, confirmed_at__lt=window[0], order__customer_id=OuterRef("order__customer_id"))
    buyers = paid.values("order__customer_id").annotate(n=Count("order_id", distinct=True))
    total = buyers.count()
    returning = buyers.filter(Exists(prior)).count()
    repeat = buyers.filter(n__gt=1).count()
    purchases = paid.values("order_id").distinct().count()
    return dict(customers=total, new_customers=total - returning, returning_customers=returning,
                repeat_customers=repeat, repeat_purchase_rate=ratio(repeat, total, 100),
                orders_per_customer=ratio(purchases, total), qualifying_orders=purchases)


# Period Metrics
def period_metrics(scope, history, window, params, summary):
    paid = scope.filter(_PURCHASE, **bounds("confirmed_at", window))
    result = customer_metrics(paid, history, window)
    result["sales"] = sales(paid, window, params.get("currency"))
    if summary:
        result["operations"] = order_metrics(scope, window)
        result["products_sold"] = sum(r["products_sold"] for r in result["sales"])
        result["returned_quantity"] = _inspections(paid).aggregate(n=Sum("accepted_quantity", default=0))["n"]
    return result


# Comparison
def comparison(current, previous):
    fields = ("customers", "new_customers", "returning_customers", "repeat_customers", "qualifying_orders")
    result = {k: change(current[k], previous[k]) for k in fields}
    now, before = ({r["currency"]: r["gross_sales"] for r in period["sales"]}
                   for period in (current, previous))
    result["gross_sales"] = [
        dict(currency=c, **change(now.get(c, 0), before.get(c, 0))) for c in sorted(now.keys() | before.keys())
    ]
    return result


# Top Products
def top_products(paid, params):
    items = lines(paid)
    if product := params.get("product_id"):
        items = items.filter(product_id=product)
    variant = params["group_by"] == "variant"
    # Deleted product links cannot collapse unrelated historical products into a NULL group.
    items = items.annotate(identity=Coalesce("product_id", "offer_id"), code=F("suborder__currency"))
    keys = ["identity", "code"] + (["offer_id"] if variant else [])
    results = items.values(*keys).annotate(
        quantity_sold=Sum("quantity"), gross_sales=Sum(F("line_total") - F("coupon_discount")),
        orders=Count("order_id", distinct=True),
    )
    ordering = params["ordering"]
    sort = ["code", ordering, "identity"] if "gross_sales" in ordering else [ordering, "identity", "code"]
    results = results.order_by(*sort, *(["offer_id"] if variant else []))
    page, size = params["page"], params["page_size"]
    count = results.count()
    rows = list(results[(page-1)*size:page*size])
    if rows:
        subset = items.filter(identity__in=[r["identity"] for r in rows])
        snapshots = subset.order_by(*keys, "-suborder__confirmed_at", "-id").distinct(*keys).values(
            "identity", "code", "product_id", "product_name", "product_image", "variant_id",
            "offer_id", "variant_sku", "seller_sku", "variant_attributes")
        latest = {tuple(r[k] for k in keys): r for r in snapshots}
        accepted = _inspections(paid).filter(item__order_item_id__in=subset.values("pk")).annotate(
            identity=Coalesce("item__order_item__product_id", "item__order_item__offer_id"),
            code=F("item__order_item__suborder__currency"), offer_id=F("item__order_item__offer_id"),
        ).values(*keys).annotate(units=Sum("accepted_quantity"))
        returned = {tuple(r[k] for k in keys): r["units"] for r in accepted}
        for row in rows:
            key = tuple(row[k] for k in keys)
            info = latest[key]
            n = returned.get(key, 0)
            row.update(product_id=info["product_id"], product_name=info["product_name"],
                       product_image=info["product_image"] or None, currency=row["code"],
                       returned_quantity=n, return_rate=ratio(n, row["quantity_sold"], 100))
            for field in ("offer_id", "seller_sku", "variant_id", "variant_sku", "variant_attributes"):
                row[field] = info[field] if variant else None
    return dict(count=count, page=page, page_size=size, results=rows)


# Return Metrics
def return_metrics(scope, window):
    requests = ReturnRequest.objects.filter(suborder__in=scope, **bounds("requested_at", window))
    activity = requests.aggregate(
        requests=Count("pk"),
        pending_reviews=Count("pk", filter=Q(status__in=[ReturnStatus.REQUESTED, ReturnStatus.UNDER_REVIEW])),
        approved=Count("pk", filter=Q(approved_at__isnull=False)),
        rejected=Count("pk", filter=Q(rejected_at__isnull=False)),
    )
    activity["reasons"] = list(requests.values(code=F("reason__code")).annotate(count=Count("pk")).order_by("code"))
    # A partially accepted request may consist of fully accepted and fully rejected lines.
    partial = ReturnStatusHistory.objects.filter(
        request_id=OuterRef("item__request_id"), new_status=ReturnStatus.PARTIALLY_ACCEPTED)
    partial_request = Q(item__request__status=ReturnStatus.PARTIALLY_ACCEPTED) | Exists(partial)
    inspections = _inspections(scope).filter(**bounds("inspected_at", window)).aggregate(
        partially_accepted_quantity=Sum("accepted_quantity", filter=partial_request, default=0),
        accepted_quantity=Sum("accepted_quantity", default=0),
        rejected_quantity=Sum("rejected_quantity", default=0),
    )
    refunds = processed_allocations(scope).filter(**bounds("refund__processed_at", window))
    paid = scope.filter(_PURCHASE, **bounds("confirmed_at", window))
    sold = lines(paid).aggregate(n=Sum("quantity", default=0))["n"]
    accepted = _inspections(paid).aggregate(n=Sum("accepted_quantity", default=0))["n"]
    return dict(activity=activity, inspections=inspections,
                refunds=list(refunds.values(currency=F("suborder__currency")).annotate(
                    refund_count=Count("refund_id", distinct=True), refunded_amount=Sum("amount")).order_by("currency")),
                cohort=dict(products_sold=sold, returned_quantity=accepted, return_rate=ratio(accepted, sold, 100)))


# Inventory
def inventory(vendor, warehouse, now):
    tracked = Inventory.objects.filter(offer__vendor_id=vendor, warehouse__vendor_id=vendor, track_inventory=True)
    if warehouse:
        tracked = tracked.filter(warehouse_id=warehouse)
    # An approved offer may never have had a seller or administrator event.
    active = _operational_offers().with_review_status().filter(
        Q(seller_event__isnull=True) | ~Q(seller_event=Action.DEACTIVATE),
        Q(admin_event__isnull=True) | ~Q(admin_event=Action.SUSPEND),
        vendor_id=vendor, review_status=OfferReviewStatus.APPROVED,
    )
    if warehouse:
        active = active.filter(pk__in=tracked.values("offer_id"))
    metrics = Counter()
    sites = defaultdict(Counter)
    # Bound both IN clauses and memory. The same service as marketplace
    # availability resolves eligible sites and expired, unreleased holds.
    offers = tracked.order_by("offer_id").values_list("offer_id", flat=True).distinct()
    stream = offers.iterator(chunk_size=500)
    while batch := list(islice(stream, 500)):
        thresholds = dict(tracked.filter(offer_id__in=batch).values_list("pk", "low_stock_threshold"))
        for offer in get_bulk_offer_availability(offer_ids=batch, now=now).values():
            metrics["offers"] += 1
            eligible = []
            for row in offer.warehouses:
                if row.inventory_id not in thresholds:
                    continue
                site = sites[row.warehouse_id]
                for totals in (site, metrics):
                    totals["tracked_records"] += 1
                    totals["active_records"] += int(row.is_active)
                if not row.is_eligible_for_reservation:
                    continue
                eligible.append(row)
                for totals in (site, metrics):
                    totals["physical_quantity"] += row.quantity
                    totals["reserved_quantity"] += row.effective_reserved
                    totals["available_quantity"] += row.available_quantity
            if eligible:
                available = sum(r.available_quantity for r in eligible)
                metrics["in_stock_offers" if available else "out_of_stock_offers"] += 1
                if any(0 < r.available_quantity <= thresholds[r.inventory_id] for r in eligible):
                    metrics["low_stock_offers"] += 1
    fields = ("tracked_records", "active_records", "physical_quantity", "reserved_quantity", "available_quantity")
    result = {k: metrics[k] for k in (*fields, "offers", "in_stock_offers", "low_stock_offers", "out_of_stock_offers")}
    result["active_offers"] = active.count()
    result["warehouses"] = [dict(warehouse_id=site, **{k: values[k] for k in fields})
                            for site, values in sorted(sites.items())]
    return result


# Report
def report(actor, kind, params):
    vendor = active_vendor_id(actor)
    now = timezone.now()
    warehouse = params.get("warehouse_id")
    if warehouse and not Warehouse.objects.filter(pk=warehouse, vendor_id=vendor).exists():
        raise NotFound()
    if kind == "inventory":
        return inventory(vendor, warehouse, now)
    window, prior = windows(params, now)
    history = marketplace_suborders(vendor)
    scope = history
    if warehouse:
        scope = scope.filter(warehouse_id=warehouse)
    if currency := params.get("currency"):
        scope = scope.filter(currency=currency)
    result = dict(start=window[0], end=window[1])
    if kind in ("summary", "customers"):
        summary = kind == "summary"
        current = period_metrics(scope, history, window, params, summary)
        result.update(current=current, comparison=None)
        if params["compare_previous"]:
            previous = period_metrics(scope, history, prior, params, summary)
            result["comparison"] = dict(start=prior[0], end=prior[1], **comparison(current, previous))
        if summary:
            stock = inventory(vendor, warehouse, now)
            result["stock"] = {k: stock[k] for k in ("active_offers", "low_stock_offers", "out_of_stock_offers")}
            result["conversion"] = dict(available=False, conversion_rate=None, reason="visitor_tracking_unavailable")
    elif kind == "orders":
        result.update(order_metrics(scope, window))
    elif kind == "returns":
        result.update(return_metrics(scope, window))
    elif kind == "sales":
        paid = scope.filter(_PURCHASE, **bounds("confirmed_at", window))
        result.update(interval=params["interval"], points=sales(paid, window, currency, params["interval"]))
    elif kind == "top-products":
        result.update(top_products(scope.filter(_PURCHASE, **bounds("confirmed_at", window)), params))
    return result
