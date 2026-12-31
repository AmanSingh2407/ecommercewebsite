"""Provider request adapters. They perform no network I/O and never persist OTPs."""
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from django.conf import settings
from django.core.validators import validate_email

from accounts.authentication import account_can_authenticate
from vendors.models import VendorMembership
from vendors.notification_preference_services import evaluate_notification_preference

from .models import AlertKind as Kind


# Delivery Unavailable
class DeliveryUnavailable(Exception):
    pass


# Provider Request
@dataclass(frozen=True)
class ProviderRequest:
    url: str
    headers: dict = field(repr=False)
    body: dict = field(repr=False)


VENDOR_PREFERENCES = {
    Kind.KYC_STATUS: "KYC_UPDATE",
    Kind.NEW_ORDER: "NEW_ORDER",
    Kind.LOW_STOCK: "LOW_STOCK_ALERT",
    Kind.RETURN_REQUEST: "RETURN_REQUEST",
    Kind.PAYOUT_RELEASED: "PAYOUT_UPDATE",
}
SUBJECTS = {
    Kind.ORDER_CONFIRMED: "Your order is confirmed",
    Kind.SHIPPED: "Your shipment is on its way",
    Kind.OUT_FOR_DELIVERY: "Your shipment is out for delivery",
    Kind.DELIVERED: "Your shipment was delivered",
    Kind.RETURN_APPROVED: "Your return was approved",
    Kind.REFUND_PROCESSED: "Your refund was processed",
    Kind.KYC_STATUS: "Seller KYC status changed",
    Kind.LISTING_DECISION: "Listing decision recorded",
    Kind.NEW_ORDER: "New order to pack",
    Kind.LOW_STOCK: "Stock is running low",
    Kind.RETURN_REQUEST: "Return request received",
}


# Config
def _config():
    cfg = getattr(settings, "COM_NOTIFICATION_PROVIDERS", {})
    if not getattr(settings, "COM_NOTIFICATION_DELIVERY_ENABLED", False) or not isinstance(cfg, dict):
        raise DeliveryUnavailable("External notifications are disabled.")
    return cfg


# Required
def _required(cfg, key):
    value = cfg.get(key)
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise DeliveryUnavailable("Approved provider configuration is missing.")
    return value.strip()


def _mobile(number):
    if not isinstance(number, str) or not re.fullmatch(r"\+?[1-9][0-9]{7,14}", number):
        raise DeliveryUnavailable("An approved international mobile number is required.")
    return number.lstrip("+")


# Request
def _request(cfg, *, channel, kind, recipient, subject, text, variables, key=None):
    if channel == "EMAIL":
        validate_email(recipient)
        headers = {"Authorization": f'Bearer {_required(cfg, "resend_key")}'}
        if key:
            headers["Idempotency-Key"] = key
        return ProviderRequest("https://api.resend.com/emails", headers,
                               {"from": _required(cfg, "resend_from"), "to": [recipient],
                                "subject": subject, "text": text})

    if channel == "SMS":
        template = _required(cfg.get("sms_templates", {}), kind)
        return ProviderRequest("https://control.msg91.com/api/v5/flow", {"authkey": _required(cfg, "msg91_key")},
                               {"template_id": template, "recipients": [{"mobiles": _mobile(recipient), **variables}]})

    if channel == "WHATSAPP":
        template = cfg.get("whatsapp_templates", {}).get(kind, {})
        phone = _required(cfg, "whatsapp_phone_id")
        version = _required(cfg, "whatsapp_graph_version")
        if not re.fullmatch(r"[0-9]+", phone) or not re.fullmatch(r"v[0-9]+\.[0-9]+", version):
            raise DeliveryUnavailable("Invalid WhatsApp configuration.")
        fields = template.get("body_fields", [])
        if not isinstance(fields, (list, tuple)) or any(name not in variables for name in fields):
            raise DeliveryUnavailable("Approved WhatsApp template fields are required.")
        if kind == Kind.SHIPPED and "TRACKING_URL" not in fields:
            raise DeliveryUnavailable("The approved shipped template must include the tracking link.")
        components = []
        if fields:
            components.append({"type": "body", "parameters": [
                {"type": "text", "text": variables[name]} for name in fields
            ]})
        if kind == "OTP":
            if tuple(fields) != ("OTP",):
                raise DeliveryUnavailable("An approved WhatsApp authentication template is required.")
            components.append({"type": "button", "sub_type": "url", "index": "0",
                               "parameters": [{"type": "text", "text": variables["OTP"]}]})
        return ProviderRequest(f"https://graph.facebook.com/{version}/{phone}/messages",
                               {"Authorization": f'Bearer {_required(cfg, "whatsapp_token")}'},
                               {"messaging_product": "whatsapp", "to": _mobile(recipient), "type": "template",
                                "template": {"name": _required(template, "name"),
                                             "language": {"code": _required(template, "language")},
                                             "components": components}})
    raise DeliveryUnavailable("Unsupported delivery channel.")


# Prepare OTP Request
def prepare_otp_request(*, channel, recipient, code):
    """Adapt an existing ephemeral OTP challenge, with no separate OTP store."""
    cfg = _config()
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
        raise DeliveryUnavailable("Invalid OTP format.")
    return _request(cfg, channel=channel, kind="OTP", recipient=recipient,
                    subject="Your verification code", text=f"Your verification code is {code}.",
                    variables={"OTP": code})


# Recipient
def _recipient(alert, channel, cfg):
    if alert.vendor_id:
        member = VendorMembership.objects.filter(
            vendor_id=alert.vendor_id, revoked_at__isnull=True, role="OWNER",
        ).select_related("user").first()
        category = VENDOR_PREFERENCES.get(alert.kind)
        if category and not evaluate_notification_preference(
            vendor_id=alert.vendor_id, category=category, channel=channel,
        ):
            raise DeliveryUnavailable("Vendor preference blocks the channel.")
        user = member.user if member else None
    else:
        user = alert.customer
    if user is None or not account_can_authenticate(user):
        raise DeliveryUnavailable("Recipient is unavailable.")
    if channel == "EMAIL" and user.email_verified:
        return user.email
    if channel in ("SMS", "WHATSAPP") and user.phone_verified:
        if channel == "WHATSAPP" and user.pk not in cfg.get("whatsapp_consent_user_ids", ()):
            raise DeliveryUnavailable("WhatsApp recipient consent is unavailable.")
        return user.phone
    raise DeliveryUnavailable("Verified contact is unavailable.")


# Prepare Business Request
def prepare_business_request(alert, channel):
    cfg = _config()
    if alert.kind not in SUBJECTS or channel not in cfg.get("business_channels", {}).get(alert.kind, ()):
        raise DeliveryUnavailable("This event or channel has no approved delivery configuration.")
    to = _recipient(alert, channel, cfg)
    subject = SUBJECTS[alert.kind]
    variables = {"EVENT": subject}
    for name in ("status", "reference", "sku"):
        if name in alert.context:
            variables[name.upper()] = str(alert.context[name])
    if "tracking_path" in alert.context:
        path = alert.context["tracking_path"]
        origin = urlsplit(_required(cfg, "tracking_origin"))
        if (origin.scheme != "https" or not origin.hostname or origin.username or origin.password
                or origin.path not in ("", "/") or origin.query or origin.fragment or not re.fullmatch(
                    r"/api/v1/shipping/marketplace/shipments/[0-9a-f-]{36}/tracking/", path)):
            raise DeliveryUnavailable("Approved tracking origin is required.")
        variables["TRACKING_URL"] = f"{origin.scheme}://{origin.netloc}{path}"
    return _request(cfg, channel=channel, kind=alert.kind, recipient=to, subject=subject,
                    text="\n".join(variables.values()), variables=variables, key=str(alert.pk))
