"""Collect alerts from committed source evidence, without delivery side effects."""
from datetime import datetime, timedelta

from django.core.exceptions import ValidationError
from django.db.models import F, Q
from django.utils import timezone

from catalog.models import VendorOfferReview
from inventory.models import StockMovement
from orders.models import OrderScope, OrderStatusHistory, ReturnStatusHistory, VendorSubOrderStatusHistory
from payments.models import RefundReconciliation
from shipping.models import ShipmentEvent, ShipmentStatus
from vendors.models import VendorStatusHistory

from .models import AlertKind as Kind, BusinessAlert

SHIPMENT_ALERTS = {
    ShipmentStatus.PICKED_UP: Kind.SHIPPED,
    ShipmentStatus.OUT_FOR_DELIVERY: Kind.OUT_FOR_DELIVERY,
    ShipmentStatus.DELIVERED: Kind.DELIVERED,
}


# Verified Refunds
def verified_refunds():
    return RefundReconciliation.objects.filter(
         source="PROVIDER_READ", outcome="PROCESSED",
        attempt__refund__payment__order__order_scope=OrderScope.MARKETPLACE,
        attempt__refund__status="PROCESSED", attempt__refund__processed_at__isnull=False,
        attempt__refund__reconciliation_required=False, attempt__refund__attempt__status="CAPTURED",
        attempt__refund__attempt__gateway_verified_at__isnull=False,
        gateway_refund_id=F("attempt__refund__gateway_refund_id"),
        observed_payment_id=F("attempt__refund__attempt__gateway_payment_id"),
        observed_amount_minor=F("attempt__refund__amount_minor"), observed_currency=F("attempt__refund__currency"),
    ).exclude(gateway_refund_id="")


# Candidates
def candidates(start, end):
    events = OrderStatusHistory.objects.filter(
        created_at__gte=start, created_at__lt=end, new_status="CONFIRMED",
        order__order_scope=OrderScope.MARKETPLACE, order__payment_status__in=["PAID", "PARTIALLY_REFUNDED", "REFUNDED"],
        order__payment__captured_at__isnull=False,
    ).values("order_id", "order__customer_id", "created_at")
    for row in events.iterator():
        yield Kind.ORDER_CONFIRMED, row["order_id"], row["created_at"], {
            "customer_id": row["order__customer_id"], "context": {"reference": str(row["order_id"])},
        }

    events = VendorSubOrderStatusHistory.objects.filter(
        created_at__gte=start, created_at__lt=end, new_status="CONFIRMED",
        suborder__status__in=["CONFIRMED", "PROCESSING"],
        suborder__order__order_scope=OrderScope.MARKETPLACE, suborder__order__payment_status="PAID",
        suborder__order__payment__captured_at__isnull=False,
        suborder__order__payment__reconciliation_required=False,
    ).values("suborder_id", "suborder__vendor_id", "created_at")
    for row in events.iterator():
        yield Kind.NEW_ORDER, row["suborder_id"], row["created_at"], {
            "vendor_id": row["suborder__vendor_id"], "context": {"reference": str(row["suborder_id"])},
        }

    events = ShipmentEvent.objects.filter(
        recorded_at__gte=start, recorded_at__lt=end, new_status__in=SHIPMENT_ALERTS,
        shipment__suborder__order__order_scope=OrderScope.MARKETPLACE,
    ).exclude(previous_status=F("new_status")).filter(
        ~Q(new_status=ShipmentStatus.DELIVERED) | Q(carrier_verified=True, event_source="CARRIER_API"),
    ).values("shipment_id", "new_status", "recorded_at", "shipment__suborder__order__customer_id",
             "shipment__awb_number")
    for row in events.iterator():
        if row["new_status"] == ShipmentStatus.PICKED_UP and not row["shipment__awb_number"]:
            continue
        shipment = row["shipment_id"]
        yield SHIPMENT_ALERTS[row["new_status"]], shipment, row["recorded_at"], {
            "customer_id": row["shipment__suborder__order__customer_id"],
            "context": {"tracking_path": f"/api/v1/shipping/marketplace/shipments/{shipment}/tracking/"},
        }

    events = ReturnStatusHistory.objects.filter(
        created_at__gte=start, created_at__lt=end, new_status__in=["APPROVED", "REQUESTED"],
        request__suborder__order__order_scope=OrderScope.MARKETPLACE,
    ).values("request_id", "created_at", "new_status", "request__suborder__vendor_id",
             "request__suborder__order__customer_id")
    for row in events.iterator():
        kind, owner = ((Kind.RETURN_REQUEST, {"vendor_id": row["request__suborder__vendor_id"]})
                       if row["new_status"] == "REQUESTED" else
                       (Kind.RETURN_APPROVED, {"customer_id": row["request__suborder__order__customer_id"]}))
        yield kind, row["request_id"], row["created_at"], {**owner, "context": {"reference": str(row["request_id"])}}

    events = verified_refunds().filter(created_at__gte=start, created_at__lt=end).values(
        "attempt__refund_id", "attempt__refund__payment__order__customer_id", "created_at")
    for row in events.iterator():
        yield Kind.REFUND_PROCESSED, row["attempt__refund_id"], row["created_at"], {
            "customer_id": row["attempt__refund__payment__order__customer_id"],
            "context": {"reference": str(row["attempt__refund_id"])},
        }

    events = VendorStatusHistory.objects.filter(
        created_at__gte=start, created_at__lt=end, kyc__vendor_id=F("vendor_id"),
        event__in=["SUBMITTED", "REVIEW_STARTED", "APPROVED", "CHANGES_REQUESTED", "REJECTED", "WITHDRAWN"],
    ).values("id", "created_at", "vendor_id", "event")
    for row in events.iterator():
        yield Kind.KYC_STATUS, row["id"], row["created_at"], {
            "vendor_id": row["vendor_id"], "context": {"status": row["event"]},
        }

    reviews = VendorOfferReview.objects.filter(
        reviewed_at__gte=start, reviewed_at__lt=end, reviewed_by__isnull=False, status__in=["APPROVED", "REJECTED"],
    ).values("id", "reviewed_at", "offer__vendor_id", "offer_id", "status")
    for row in reviews.iterator():
        yield Kind.LISTING_DECISION, row["id"], row["reviewed_at"], {
            "vendor_id": row["offer__vendor_id"], "context": {"reference": str(row["offer_id"]), "status": row["status"]},
        }

    low = StockMovement.objects.filter(
        created_at__gte=start, created_at__lt=end, inventory__is_active=True, inventory__track_inventory=True,
        inventory__offer__isnull=False, inventory__warehouse__vendor_id=F("inventory__offer__vendor_id"),
        inventory__low_stock_threshold__gt=0, previous_quantity__gt=F("inventory__low_stock_threshold"),
        new_quantity__lte=F("inventory__low_stock_threshold"), new_quantity__gt=0,
        inventory__quantity__gt=F("inventory__reserved_quantity"),
        inventory__quantity__lte=F("inventory__reserved_quantity") + F("inventory__low_stock_threshold"),
    ).values("id", "created_at", "inventory__offer__vendor_id", "inventory__offer_id", "inventory__offer__seller_sku")
    for row in low.iterator():
        yield Kind.LOW_STOCK, row["id"], row["created_at"], {
            "vendor_id": row["inventory__offer__vendor_id"], "context": {"reference": str(row["inventory__offer_id"]), "sku": row["inventory__offer__seller_sku"]},
        }
    # FIN-2 records preparation and trace observations. It has no confirmed payout release source.


# Collect Alerts
def collect_alerts(start, end):
    if (any(not isinstance(value, datetime) or timezone.is_naive(value) for value in (start, end))
            or not start < end <= timezone.now() or end - start > timedelta(days=7)):
        raise ValidationError("Supply an aware, completed window of up to seven days.")
    created = 0
    for kind, source_id, occurred, fields in candidates(start, end):
        _, inserted = BusinessAlert.objects.get_or_create(
            kind=kind, source_id=source_id, defaults=dict(occurred_at=occurred, **fields),
        )
        created += inserted
    return created
