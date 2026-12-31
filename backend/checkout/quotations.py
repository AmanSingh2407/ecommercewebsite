"""Stateless checkout attestations. Only opaque digests and token metadata leave the server."""
import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from uuid import UUID

from django.conf import settings
from django.core import signing
from django.utils.timezone import now as current_time
from django.utils.crypto import constant_time_compare, salted_hmac


# Signing Unavailable
class SigningUnavailable(Exception):
    pass


# Invalid Quotation
class InvalidQuotation(Exception):
    pass


# Reconfirmation Required
class ReconfirmationRequired(Exception):
    pass


# Config
def _config():
    key = settings.CHECKOUT_QUOTE_SIGNING_KEY
    try:
        ttl = int(settings.CHECKOUT_QUOTE_TTL_SECONDS)
    except (TypeError, ValueError):
        raise SigningUnavailable from None
    if (not isinstance(key, str) or len(key.strip()) < 32 or len(set(key)) < 12
            or key == settings.SECRET_KEY or not 0 < ttl <= 2**31 - 1):
        raise SigningUnavailable
    return signing.Signer(key=key, fallback_keys=[], salt="checkout.quotation.v1", algorithm="sha256"), ttl


# Canonical
def _canonical(value):
    if isinstance(value, Decimal):
        whole, _, fraction = format(value, "f").partition(".")
        return (whole + "." + fraction.rstrip("0")).rstrip(".") if value else "0"
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime) and value.utcoffset() is not None:
        return value.astimezone(timezone.utc).isoformat()
    raise TypeError("Unsupported quotation value")


def _digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=_canonical,
                         allow_nan=False).encode()
    return sha256(encoded).hexdigest()


def _address(row):
    return [row.pk, _digest([row.full_name, row.phone, row.address_line_1, row.address_line_2,
                             row.landmark, row.city, row.state, row.postal_code, row.country])]


# Fingerprint
def fingerprint(customer, shipping, billing, payment_method, summary, quote, amounts):
    # Pricing includes effective price and tax IDs, unit amounts and tax policy.
    items = [
        [line["id"], line["product"].pk, line["variant"].pk if line["variant"] else None,
         line["quantity"], line["unit_pricing"], line["line_mrp"], line["line_savings"],
         line["line_subtotal"], line["line_tax_amount"], line["line_total"]]
        for line in sorted(summary["items"], key=lambda row: str(row["id"]))
    ]
    return _digest([customer.pk, summary["cart_id"], items, _address(shipping), _address(billing),
                    payment_method, quote, amounts])


def _owner(customer, issued, signer):
    return salted_hmac("checkout.owner.v1", f"{customer.pk}:{issued}", secret=signer.key,
                       algorithm="sha256").hexdigest()


# Issue
def issue(customer, digest):
    signer, ttl = _config()
    issued = int(current_time().timestamp())
    expires = issued + ttl
    payload = f"v1:{issued}:{expires}:{_owner(customer, issued, signer)}:{digest}"
    return signer.sign(payload), datetime.fromtimestamp(expires, tz=timezone.utc)


# Verify
def verify(customer, token, *, replay=False):
    """An existing order needs authentic ownership, but never a fresh quote."""
    signer, ttl = _config()
    if not isinstance(token, str) or not re.fullmatch(
            r"v1:[0-9]{1,11}:[0-9]{1,11}:[0-9a-f]{64}:[0-9a-f]{64}:[a-zA-Z0-9_-]{43}", token):
        raise InvalidQuotation
    try:
        _, start, end, owner, digest = signer.unsign(token).split(":")
    except signing.BadSignature:
        raise InvalidQuotation from None
    issued, expires = int(start), int(end)
    now = int(current_time().timestamp())
    if not constant_time_compare(owner, _owner(customer, issued, signer)) or issued > now or expires <= issued:
        raise InvalidQuotation
    if not replay and now >= min(expires, issued + ttl):
        raise ReconfirmationRequired
    return digest


# Reconfirm
def reconfirm(customer, token, current):
    if not constant_time_compare(verify(customer, token), current):
        raise ReconfirmationRequired
