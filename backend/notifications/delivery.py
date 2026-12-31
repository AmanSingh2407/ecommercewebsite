"""Opt-in delivery transport. No implicit retries or redirect following."""
import json
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef

from .events import verified_refunds
from .models import AlertDispatch, AlertKind, BusinessAlert
from .providers import DeliveryUnavailable, _config, prepare_business_request, prepare_otp_request


# No Redirect
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Submit
def submit(request):
    _config()
    if (request.url not in ("https://api.resend.com/emails", "https://control.msg91.com/api/v5/flow")
            and not re.fullmatch(r"https://graph\.facebook\.com/v[0-9]+\.[0-9]+/[0-9]+/messages", request.url)):
        raise DeliveryUnavailable("Unknown provider endpoint.")
    wire = Request(request.url, data=json.dumps(request.body).encode(),
                   headers={"Content-Type": "application/json", **request.headers}, method="POST")
    try:
        with build_opener(NoRedirect()).open(wire, timeout=8) as response:
            body = response.read(65537)
        if len(body) > 65536:
            raise ValueError
        result = json.loads(body)
        if not isinstance(result, dict):
            raise ValueError
        if request.url.startswith("https://api.resend.com/"):
            accepted = bool(result.get("id"))
        elif request.url.startswith("https://control.msg91.com/"):
            accepted = result.get("type") == "success"
        else:
            messages = result.get("messages")
            accepted = isinstance(messages, list) and bool(messages) and isinstance(messages[0], dict) and bool(
                messages[0].get("id"))
        if not accepted:
            raise ValueError
    except (OSError, ValueError):
        raise DeliveryUnavailable("Provider submission was not confirmed.") from None


# Send Phone OTP
def send_phone_otp(*, channel, recipient, code):
    submit(prepare_otp_request(channel=channel, recipient=recipient, code=code))


# Dispatch Alerts
def dispatch_alerts(*, limit):
    config = _config()
    if not transaction.get_autocommit():
        raise DeliveryUnavailable("Delivery must run outside an enclosing transaction.")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100.")
    attempted = 0
    for channel in ("EMAIL", "SMS", "WHATSAPP"):
        prior = AlertDispatch.objects.filter(alert_id=OuterRef("pk"), channel=channel)
        kinds = [kind for kind, channels in config.get("business_channels", {}).items() if channel in channels]
        rows = BusinessAlert.objects.filter(kind__in=kinds).exclude(Exists(prior)).order_by("created_at", "id")
        for alert in rows.iterator(chunk_size=100):
            if alert.kind == AlertKind.REFUND_PROCESSED and not verified_refunds().filter(
                attempt__refund_id=alert.source_id,
                attempt__refund__payment__order__customer_id=alert.customer_id,
            ).exists():
                continue
            try:
                request = prepare_business_request(alert, channel)
            except (DeliveryUnavailable, ValidationError):
                continue
            claim, created = AlertDispatch.objects.get_or_create(alert=alert, channel=channel)
            if not created:
                continue
            try:
                submit(request)
            except DeliveryUnavailable:
                state = AlertDispatch.State.UNKNOWN
            else:
                state = AlertDispatch.State.ACCEPTED
            AlertDispatch.objects.filter(pk=claim.pk).update(state=state)
            attempted += 1
            if attempted >= limit:
                return attempted
    return attempted
