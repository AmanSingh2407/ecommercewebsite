"""Signed ingress and a durable, leased inbox. No raw bodies are persisted."""
import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .gateway_orders import _outside_transaction
from .gateways.exceptions import GatewayError
from .gateways.registry import get_verification_gateway
from .models import (EventStatus as E, GatewayOrderState as G, Payment, PaymentWebhookEvent,
                     VerificationSource as Source)
from .services import PaymentError, _atomic, _require
from .settlement import _apply, _audit, _fetch, _staff, _unverified

REFUND_EVENTS = {"refund.created", "refund.processed", "refund.failed"}
PAYMENT_EVENTS = {"payment.authorized", "payment.failed", "payment.captured", "order.paid"}


SUPPORTED = PAYMENT_EVENTS | REFUND_EVENTS


# Webhook Error
class WebhookError(Exception):
    def __init__(self, status):
        self.status = status


# Check Signature
def _check_signature(body, signature):
    # Fail closed unless TEST mode credentials are isolated from Django and API secrets.
    secret = settings.RAZORPAY_WEBHOOK_SECRET
    previous = settings.RAZORPAY_PREVIOUS_WEBHOOK_SECRET
    if (settings.RAZORPAY_MODE != "test" or not secret.strip()
            or not re.fullmatch(r"acc_[A-Za-z0-9]+", settings.RAZORPAY_ACCOUNT_ID)
            or any(key and key in (settings.RAZORPAY_KEY_SECRET, settings.SECRET_KEY)
                   for key in (secret, previous))):
        raise WebhookError(503)
    if not re.fullmatch(r"[a-f0-9]{64}", signature or ""):
        raise WebhookError(401)
    # Check both current and previous secrets in constant time to support key rotation.
    valid = False
    for key in (secret, previous):
        if key.strip():
            expected = hmac.new(key.encode(), body, hashlib.sha256).hexdigest()
            valid |= hmac.compare_digest(expected, signature)
    if not valid:
        raise WebhookError(401)


# Object
def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise WebhookError(400)
    return result


# Ingest
def ingest(*, body, signature, event_id):
    if len(body) > settings.PAYMENTS_WEBHOOK_MAX_BYTES:
        raise WebhookError(413)
    _check_signature(body, signature)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,150}", event_id or ""):
        raise WebhookError(400)
    try:
        msg = json.loads(body.decode("utf8"), object_pairs_hook=_object)
        if (msg["account_id"] != settings.RAZORPAY_ACCOUNT_ID or msg.get("mode", "test") != "test"
                or msg.get("entity", "event") != "event"):
            raise WebhookError(403)
        kind = msg["event"]
        if not re.fullmatch(r"[a-z0-9_.-]{1,100}", kind):
            raise WebhookError(400)
        event = PaymentWebhookEvent(gateway="razorpay", gateway_mode="TEST", gateway_event_id=event_id,
                                    event_type=kind, signature_verified_at=timezone.now(),
                                    payload_digest=hashlib.sha256(body).hexdigest())
        if "created_at" in msg:
            if type(msg["created_at"]) is not int:
                raise WebhookError(400)
            event.gateway_created_at = datetime.fromtimestamp(msg["created_at"], dt_timezone.utc)
        if kind in PAYMENT_EVENTS:
            entity = msg["payload"]["payment"]["entity"]
            if (not re.fullmatch(r"pay_[A-Za-z0-9]{1,90}", entity["id"])
                    or not re.fullmatch(r"order_[A-Za-z0-9]{1,90}", entity["order_id"])
                    or entity.get("entity") != "payment"):
                raise WebhookError(400)
            event.gateway_payment_id, event.gateway_order_id = entity["id"], entity["order_id"]
            event.event_data = dict(amount_minor=entity["amount"], currency=entity["currency"],
                                    captured=entity["captured"])
            if kind == "order.paid" and msg["payload"]["order"]["entity"]["id"] != entity["order_id"]:
                raise WebhookError(400)
        elif kind in REFUND_EVENTS:
            entity = msg["payload"]["refund"]["entity"]
            if (entity.get("entity") != "refund" or not re.fullmatch(r"rfnd_[A-Za-z0-9]{1,90}", entity["id"])
                    or not re.fullmatch(r"pay_[A-Za-z0-9]{1,90}", entity["payment_id"])):
                raise WebhookError(400)
            event.gateway_refund_id = entity["id"]
            event.gateway_payment_id = entity["payment_id"]
            event.event_data = dict(amount_minor=entity["amount"], currency=entity["currency"])
        else:
            event.status = E.IGNORED
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError, OSError, RecursionError):
        raise WebhookError(400) from None

    # Deduplicate by provider event ID; reject conflicting payload digests with 409.
    identity = dict(gateway="razorpay", gateway_mode="TEST", gateway_event_id=event_id)
    existing = PaymentWebhookEvent.objects.filter(**identity).first()
    if not existing:
        try:
            with transaction.atomic():
                event._save_financial_state()
            return event.pk
        except (ValidationError, IntegrityError) as exc:
            existing = PaymentWebhookEvent.objects.filter(**identity).first()
            if not existing:
                raise WebhookError(503 if isinstance(exc, IntegrityError) else 400) from None
    if existing.payload_digest != event.payload_digest:
        raise WebhookError(409)
    return existing.pk


def _due(now):
    return (Q(status=E.RECEIVED) | Q(status=E.RETRY_PENDING, next_retry_at__lte=now)
            | Q(status=E.PROCESSING, processing_started_at__lte=now - timedelta(seconds=settings.PAYMENTS_WEBHOOK_LEASE_SECONDS)))


# Claim
@transaction.atomic
def _claim():
    now = timezone.now()
    row = (PaymentWebhookEvent.objects.select_for_update(skip_locked=True)
           .filter(_due(now), gateway="razorpay", gateway_mode="TEST", event_type__in=SUPPORTED)
           .order_by("received_at", "pk").first())
    if row:
        row.status, row.processing_started_at = E.PROCESSING, now
        row.next_retry_at, row.error_code = None, ""
        row.processing_attempts += 1
        row._save_financial_state()
    return row


def _lease(row):
    return PaymentWebhookEvent.objects.select_for_update().filter(
        pk=row.pk, status=E.PROCESSING, processing_started_at=row.processing_started_at,
        processing_attempts=row.processing_attempts).first()


# Retry
@transaction.atomic
def _retry(row, code):
    current = _lease(row)
    if current:
        current.error_code = code
        current.status = E.DEAD_LETTER if current.processing_attempts >= settings.PAYMENTS_WEBHOOK_MAX_TRIES else E.RETRY_PENDING
        if current.status == E.RETRY_PENDING:
            delay = settings.PAYMENTS_WEBHOOK_BACKOFF_SECONDS * 2 ** (current.processing_attempts - 1)
            current.next_retry_at = timezone.now() + timedelta(seconds=min(delay, 86400))
        current._save_financial_state()


# Process Next Event
def process_next_event():
    """Trusted worker only. Each lease commits before any read-only provider calls."""
    _outside_transaction()
    gateway = get_verification_gateway()
    event = _claim()
    if not event:
        return False
    if event.event_type in REFUND_EVENTS:
        from .refunds import observe_event
        try:
            result = gateway.fetch_refund(event.gateway_refund_id)
            if result.status == "PENDING" and event.event_type != "refund.created":
                _retry(event, "REFUND_NOT_VISIBLE")
                return True
            with transaction.atomic():
                current = _lease(event)
                if current is None:
                    return True
                refund = observe_event(current, gateway, result)
                if refund.reconciliation_required:
                    _retry(event, "REFUND_CONFLICT")
                    return True
                current.payment_id, current.attempt_id = refund.payment_id, refund.attempt_id
                current.status, current.processed_at = E.PROCESSED, timezone.now()
                current.error_code = ""
                current._save_financial_state()
        except GatewayError:
            _retry(event, "PROVIDER_UNAVAILABLE")
        except PaymentError as exc:
            _retry(event, "UNMATCHED_REFUND" if exc.code == "unmatched_refund" else "REFUND_REVIEW_REQUIRED")
        except (ValidationError, IntegrityError):
            _retry(event, "REFUND_REVIEW_REQUIRED")
        return True
    try:
        payment = Payment.objects.select_related("order").filter(
            gateway=gateway.name, gateway_mode=gateway.mode,
            gateway_order_id=event.gateway_order_id,
            gateway_order_state=G.CREATED, method="ONLINE",
        ).first()
        _require(payment is not None, "unmatched_order")
        if payment.order.order_scope != "LEGACY":
            # Route authenticated marketplace webhook to dedicated marketplace finalizer
            # (independent of customer-facing marketplace feature gates).
            from .marketplace_services import _record_unverified_marketplace_attempt, process_marketplace_payment_event

            try:
                observed, remote = _fetch(gateway, payment, event.gateway_payment_id)
                if event.event_type in ("payment.captured", "order.paid") and observed.status not in ("CAPTURED", "REFUNDED"):
                    raise PaymentError("capture_not_visible")
                if observed.status == "CAPTURED" and remote.status in ("CREATED", "ATTEMPTED"):
                    raise PaymentError("order_not_yet_paid")
                with transaction.atomic():
                    current = _lease(event)
                    if current is None:
                        return True
                    attempt = process_marketplace_payment_event(
                        payment=payment, gateway=gateway, observed=observed, remote=remote,
                    )
                    current.payment_id, current.attempt_id = payment.pk, attempt.pk
                    current.status, current.processed_at = E.PROCESSED, timezone.now()
                    current.error_code = "REVIEW_REQUIRED" if attempt.reconciliation_required else ""
                    current._save_financial_state()
            except GatewayError:
                try:
                    _record_unverified_marketplace_attempt(payment, gateway, event.gateway_payment_id, Source.WEBHOOK)
                finally:
                    _retry(event, "PROVIDER_UNAVAILABLE")
            except (ValidationError, IntegrityError):
                _retry(event, "VERIFICATION_PENDING")
            return True
        observed, remote = _fetch(gateway, payment, event.gateway_payment_id)
        if event.event_type in ("payment.captured", "order.paid") and observed.status not in ("CAPTURED", "REFUNDED"):
            raise PaymentError("capture_not_visible")
        if observed.status == "CAPTURED" and remote.status in ("CREATED", "ATTEMPTED"):
            # The two provider reads can straddle an order update. Retry before allocating.
            raise PaymentError("order_not_yet_paid")
        with transaction.atomic():
            current = _lease(event)
            if current is None:
                return True
            attempt = _apply(payment, gateway, observed, remote, Source.WEBHOOK)
            current.payment_id, current.attempt_id = payment.pk, attempt.pk
            current.status, current.processed_at = E.PROCESSED, timezone.now()
            current.error_code = "REVIEW_REQUIRED" if attempt.reconciliation_required else ""
            current._save_financial_state()
    except GatewayError:
        try:
            _unverified(payment, gateway, event.gateway_payment_id, Source.WEBHOOK)
        finally:
            _retry(event, "PROVIDER_UNAVAILABLE")
    except (ValidationError, IntegrityError):
        _retry(event, "VERIFICATION_PENDING")
    return True


# Requeue Event
@_atomic
def requeue_event(*, actor, event_id):
    user = _staff(actor, "webhook.retry", lock=True)
    row = PaymentWebhookEvent.objects.select_for_update().get(pk=event_id, gateway="razorpay", gateway_mode="TEST")
    deferred = (row.status == E.IGNORED and row.error_code == "REFUND_DEFERRED"
                and row.event_type in REFUND_EVENTS)
    mkt_deferred = (row.status in (E.RETRY_PENDING, E.DEAD_LETTER) and row.error_code == "MARKETPLACE_DEFERRED"
                    and row.event_type in PAYMENT_EVENTS)
    _require(deferred or mkt_deferred or (row.status == E.DEAD_LETTER and row.event_type in SUPPORTED))
    row.status, row.next_retry_at = E.RETRY_PENDING, timezone.now()
    row._save_financial_state()
    _audit(user, row, "Webhook recovery requested")


# Event Status
@_atomic
def event_status(*, actor, event_id):
    _staff(actor, "webhook.view")
    return PaymentWebhookEvent.objects.values("id", "event_type", "status", "processing_attempts",
                                               "error_code", "received_at", "processed_at").get(
        pk=event_id, gateway="razorpay", gateway_mode="TEST")
