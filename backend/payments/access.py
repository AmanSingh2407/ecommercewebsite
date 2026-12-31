"""Scoped financial reads and service selection for authenticated callers."""
from django.db.models import Exists, F, OuterRef, Q, Value
from django.utils import timezone

from orders.models import OrderItem, OrderScope
from . import services, settlement
from .gateway_orders import MAX_RETRY_ATTEMPTS
from .gateways.exceptions import GatewayError
from .gateways.registry import get_gateway, get_verification_gateway
from .models import Payment, PaymentAttempt, PaymentWebhookEvent, Refund


# Retry Condition
def _retry_condition():
    try:
        gateway = get_gateway()
        get_verification_gateway()
    except GatewayError:
        return Value(False)
    attempts = PaymentAttempt.objects.filter(payment_id=OuterRef("pk"))
    items = OrderItem.objects.filter(order_id=OuterRef("order_id"))
    invalid_holds = items.filter(stock_reservation__isnull=False).exclude(
        stock_reservation__status="ACTIVE", stock_reservation__expires_at=OuterRef("expires_at"))
    return (Q(method="ONLINE", gateway=gateway.name, gateway_mode=gateway.mode,
              currency__in=gateway.currencies, status="PENDING", gateway_order_state="CREATED",
              order__status="PENDING", order__payment_status="PENDING", reconciliation_required=False,
              expires_at__gt=timezone.now(), expires_at=F("order__payment_expires_at"))
            & Exists(items) & Exists(attempts) & ~Exists(attempts[MAX_RETRY_ATTEMPTS:])
            & ~Exists(attempts.exclude(status="FAILED", reconciliation_required=False))
            & ~Exists(Refund.objects.filter(payment_id=OuterRef("pk"))) & ~Exists(invalid_holds))


# Payments For
def payments_for(actor, *, admin=False, detail=False):
    rows = Payment.objects.select_related("order", "cod_collection").prefetch_related("attempts").filter(
        order__order_scope=OrderScope.LEGACY,
    )
    if admin:
        settlement._staff(actor, "payment.view")
        if detail:
            settlement._staff(actor, "transaction.view")
    else:
        rows = rows.filter(order__customer=services._actor(actor))
    return rows.annotate(retry_eligible=_retry_condition())


# Events For
def events_for(actor):
    settlement._staff(actor, "webhook.view")
    return PaymentWebhookEvent.objects.filter(gateway="razorpay", gateway_mode="TEST")


# Filtered
def filtered(rows, params, *, events=False):
    fields = ("status", "event_type") if events else ("method", "status", "order_id", "reconciliation_required")
    rows = rows.filter(**{key: params[key] for key in fields if key in params})
    if term := params.get("search"):
        if events:
            rows = rows.filter(Q(gateway_event_id__icontains=term) | Q(event_type__icontains=term))
        else:
            rows = rows.filter(order__order_number__icontains=term)
    return rows.order_by(params["ordering"], "pk")


# Review
def review(*, payment, actor, recover=False, **inputs):
    settlement._staff(actor, "transaction.reconcile")
    if recover:
        settlement.recover_gateway_order(order=payment.order_id, actor=actor, **inputs)
    elif payment.method == "COD":
        services._require(not inputs, "invalid_identifier")
        services.reconcile_payment(order=payment.order_id, actor=actor)
    else:
        services._require("gateway_payment_id" in inputs, "invalid_identifier")
        settlement.reconcile_online_payment(order=payment.order_id, actor=actor,
                                            payment_id=inputs["gateway_payment_id"])
    payment.refresh_from_db()
    return dict(payment_id=payment.pk, status=payment.status,
                reconciliation_required=payment.reconciliation_required)
