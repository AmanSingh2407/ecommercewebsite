"""Test-only Razorpay integration. No capture, webhook or settlement capability."""
import re

import razorpay
import requests
from django.conf import settings
from django.db import connection

from .base import GatewayOrder, GatewayPayment, GatewayRefund, OrderIntent
from .exceptions import GatewayError


def _valid_id(value, prefix):
    return isinstance(value, str) and bool(re.fullmatch(prefix + r"_[a-zA-Z0-9]{1,90}", value))


# Transport
class _Transport(requests.Session):
    """Enforce timeouts at the SDK's HTTP boundary and sanitize before SDK logging."""

    def __init__(self, timeout, read_only, refund_only=False):
        self.refund_only = refund_only
        self.read_only = read_only
        super().__init__()
        self.timeout = timeout
        self.trust_env = False

    def request(self, method, url, **kwargs):
        if connection.in_atomic_block or not connection.get_autocommit():
            raise GatewayError("transaction_active")
        enabled = settings.PAYMENTS_ONLINE_ENABLED
        if self.refund_only:
            enabled = (settings.PAYMENTS_REFUNDS_ENABLED and method.upper() == "POST"
                       and bool(re.fullmatch(r"https://api[.]razorpay[.]com/v1/payments/pay_[A-Za-z0-9]+/refund", url)))
        elif self.read_only:
            enabled = settings.PAYMENTS_VERIFICATION_ENABLED and method.upper() == "GET"
        if enabled is not True or settings.RAZORPAY_MODE != "test":
            raise GatewayError("online_disabled")
        kwargs.update(timeout=self.timeout, allow_redirects=False)
        try:
            response = super().request(method, url, **kwargs)
            if response.status_code in (401, 403):
                raise GatewayError("gateway_authentication")
            if not 200 <= response.status_code < 300:
                raise GatewayError("gateway_http_error")
            # Malformed JSON must not reach the SDK's RequestException printer.
            response.json()
            return response
        except requests.Timeout:
            raise GatewayError("gateway_timeout") from None
        except requests.ConnectionError:
            raise GatewayError("gateway_connection") from None
        except (requests.RequestException, ValueError):
            raise GatewayError("gateway_response") from None


# Razorpay Gateway
class RazorpayGateway:
    name = "razorpay"
    mode = "TEST"
    currencies = frozenset({"INR"})
    payment_states = {"created": "CREATED", "authorized": "AUTHORIZED", "captured": "CAPTURED",
                      "refunded": "REFUNDED", "failed": "FAILED"}

    def __init__(self, *, read_only=False, refund_only=False):
        self.refund_only = refund_only
        self.read_only = read_only
        enabled = settings.PAYMENTS_VERIFICATION_ENABLED if read_only else settings.PAYMENTS_ONLINE_ENABLED
        if refund_only:
            enabled = settings.PAYMENTS_REFUNDS_ENABLED and not read_only
        key, secret = settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET
        timeout = (settings.RAZORPAY_CONNECT_TIMEOUT_SECONDS, settings.RAZORPAY_READ_TIMEOUT_SECONDS)
        if (enabled is not True or settings.RAZORPAY_MODE != "test"
                or not isinstance(key, str) or not re.fullmatch(r"rzp_test_[A-Za-z0-9]+", key)
                or not isinstance(secret, str) or not secret or not secret.isascii()
                or not secret.isprintable() or any(c.isspace() for c in secret)
                or any(type(t) is not int or not 0 < t <= 300 for t in timeout)
                or (settings.RAZORPAY_ACCOUNT_ID and not _valid_id(settings.RAZORPAY_ACCOUNT_ID, "acc"))):
            raise GatewayError("gateway_configuration")
        self._auth = (key, secret)
        self._timeout = timeout

    def public_key_id(self):
        if self.read_only or self.refund_only or not settings.PAYMENTS_ONLINE_ENABLED:
            raise GatewayError("online_disabled")
        return self._auth[0]

    def valid_order_id(self, order_id):
        return _valid_id(order_id, "order")

    # Input Validation
    def validate(self, intent):
        if intent.currency not in self.currencies:
            raise GatewayError("unsupported_currency")
        if (type(intent.amount_minor) is not int or intent.amount_minor < 100
                or not isinstance(intent.receipt, str)
                or not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", intent.receipt)):
            raise GatewayError("invalid_intent")

    def _call(self, resource, operation, *args, **kwargs):
        creating_refund = (resource, operation) == ("payment", "refund")
        if creating_refund != self.refund_only:
            raise GatewayError("refund_disabled")
        try:
            with _Transport(self._timeout, self.read_only, self.refund_only) as session:
                client = razorpay.Client(session=session, auth=self._auth)
                client.enable_retry(False)
                data = getattr(getattr(client, resource), operation)(*args, **kwargs)
        except GatewayError:
            raise
        except requests.Timeout:
            raise GatewayError("gateway_timeout") from None
        except requests.ConnectionError:
            raise GatewayError("gateway_connection") from None
        except Exception:
            raise GatewayError("gateway_response") from None
        if (not isinstance(data, dict) or data.get("mode", "test") != "test"
                or (settings.RAZORPAY_ACCOUNT_ID and "account_id" in data
                    and data["account_id"] != settings.RAZORPAY_ACCOUNT_ID)):
            raise GatewayError("gateway_identity")
        if operation == "payments":
            if data.get("entity") != "collection" or not isinstance(data.get("items"), list):
                raise GatewayError("gateway_response")
            return data["items"]
        if (data.get("entity") != ("refund" if creating_refund else resource) or type(data.get("amount")) is not int
                or not 0 < data["amount"] < 10**18 or not isinstance(data.get("currency"), str)
                or (data["currency"] not in self.currencies and not (self.read_only and resource == "payment"))):
            raise GatewayError("gateway_response")
        return data

    def _order(self, data):
        if (not _valid_id(data.get("id"), "order") or not isinstance(data.get("receipt"), str)
                or data.get("status") not in ("created", "attempted", "paid")):
            raise GatewayError("gateway_response")
        result = GatewayOrder(data["id"], data["amount"], data["currency"], data["receipt"],
                              data["status"].upper(), data.get("amount_paid"), data.get("amount_due"))
        self.validate(OrderIntent(result.amount_minor, result.currency, result.receipt))
        return result

    def create_order(self, intent):
        if self.read_only:
            raise GatewayError("online_disabled")
        self.validate(intent)
        data = self._call("order", "create", data={"amount": intent.amount_minor,
                          "currency": intent.currency, "receipt": intent.receipt, "partial_payment": False})
        result = self._order(data)
        if (result.status != "CREATED" or data.get("amount_paid") != 0
                or data.get("amount_due") != intent.amount_minor or result.receipt != intent.receipt
                or result.amount_minor != intent.amount_minor or result.currency != intent.currency):
            raise GatewayError("gateway_mismatch")
        return result

    def fetch_order(self, order_id):
        if not _valid_id(order_id, "order"):
            raise GatewayError("invalid_identifier")
        result = self._order(self._call("order", "fetch", order_id))
        if result.order_id != order_id:
            raise GatewayError("gateway_mismatch")
        return result

    def list_payment_ids(self, order_id):
        if not self.read_only or not _valid_id(order_id, "order"):
            raise GatewayError("invalid_identifier")
        items = self._call("order", "payments", order_id)
        ids = []
        for item in items:
            if (not isinstance(item, dict) or item.get("entity") != "payment"
                    or item.get("order_id") != order_id or not _valid_id(item.get("id"), "pay")):
                raise GatewayError("gateway_response")
            ids.append(item["id"])
        return tuple(dict.fromkeys(ids))

    def _refund(self, data):
        if (not _valid_id(data.get("id"), "rfnd") or not _valid_id(data.get("payment_id"), "pay")
                or not isinstance(data.get("receipt"), str)
                or not 1 <= len(data["receipt"]) <= 40
                or data.get("status") not in ("pending", "processed", "failed")):
            raise GatewayError("gateway_response")
        return GatewayRefund(data["id"], data["payment_id"], data["amount"], data["currency"],
                             data["receipt"], data["status"].upper())

    def create_refund(self, payment_id, amount_minor, currency, receipt):
        if (not self.refund_only or not _valid_id(payment_id, "pay")
                or not isinstance(currency, str) or currency not in self.currencies
                or type(amount_minor) is not int or not 0 < amount_minor < 10**18
                or not isinstance(receipt, str) or not re.fullmatch(r"mmr_[a-f0-9]{32}", receipt)):
            raise GatewayError("invalid_refund")
        result = self._refund(self._call("payment", "refund", payment_id,
                              data={"amount": amount_minor, "receipt": receipt, "speed": "normal"}))
        if (result.payment_id, result.amount_minor, result.currency, result.receipt) != (
                payment_id, amount_minor, currency, receipt):
            raise GatewayError("gateway_mismatch")
        return result

    def fetch_refund(self, refund_id):
        if not self.read_only or not _valid_id(refund_id, "rfnd"):
            raise GatewayError("invalid_identifier")
        result = self._refund(self._call("refund", "fetch", refund_id))
        if result.refund_id != refund_id:
            raise GatewayError("gateway_mismatch")
        return result

    def fetch_payment(self, payment_id):
        if not _valid_id(payment_id, "pay"):
            raise GatewayError("invalid_identifier")
        data = self._call("payment", "fetch", payment_id)
        if (data.get("id") != payment_id or not _valid_id(data.get("order_id"), "order")
                or not isinstance(data.get("status"), str) or not data["status"]):
            raise GatewayError("gateway_response")
        return GatewayPayment(payment_id, data["order_id"], data["amount"], data["currency"],
                              self.payment_states.get(data["status"], "UNKNOWN"), data.get("captured"),
                              data.get("amount_refunded"))

    def verify_signature(self, *, stored_order_id, reported_order_id, payment_id, signature):
        if (not _valid_id(stored_order_id, "order") or reported_order_id != stored_order_id
                or not _valid_id(payment_id, "pay") or not isinstance(signature, str)
                or not re.fullmatch(r"[a-f0-9]{64}", signature)):
            return False
        try:
            with _Transport(self._timeout, self.read_only) as session:
                client = razorpay.Client(session=session, auth=self._auth)
                return client.utility.verify_payment_signature({
                    "razorpay_order_id": stored_order_id, "razorpay_payment_id": payment_id,
                    "razorpay_signature": signature,
                }) is True
        except razorpay.errors.SignatureVerificationError:
            return False
        except Exception:
            raise GatewayError("signature_unavailable") from None
