"""Deferred tests. All HTTP is intercepted below the official SDK."""
import hmac
from datetime import timedelta
from secrets import token_hex
from unittest.mock import Mock, patch

import requests
from django.conf import settings
from django.db import connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from orders import services as orders
from orders.tests import Fixtures
from .gateway_orders import create_gateway_order, verify_checkout_signature
from .gateways.base import OrderIntent
from .gateways.exceptions import GatewayError
from .gateways.registry import get_gateway
from .models import Payment
from .services import PaymentError


# Gateway Tests
class GatewayTests(Fixtures, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.http = self.enterContext(patch.object(requests.Session, "request"))
        self.enterContext(self.settings(
            PAYMENTS_ONLINE_ENABLED=True, PAYMENTS_DEFAULT_GATEWAY="razorpay", RAZORPAY_MODE="test",
            RAZORPAY_KEY_ID="rzp_test_" + token_hex(8), RAZORPAY_KEY_SECRET=token_hex(24),
            RAZORPAY_ACCOUNT_ID="", RAZORPAY_CONNECT_TIMEOUT_SECONDS=5, RAZORPAY_READ_TIMEOUT_SECONDS=15,
        ))

    def online(self, mode="TEST"):
        # Existing online snapshot only. No online placement route is enabled.
        self.order = self.historical_order(payment_method="ONLINE")
        self.payment = Payment(order=self.order, method="ONLINE", gateway="razorpay", gateway_mode=mode,
                               gateway_order_state="NOT_STARTED", currency=self.order.currency,
                               amount=self.order.grand_total, amount_minor=int(self.order.grand_total * 100),
                               expires_at=self.order.payment_expires_at)
        self.payment._save_financial_state()
        self.http.return_value = self.response()

    def response(self, **changes):
        data = dict(entity="order", id="order_Example123", status="created", currency="INR",
                    amount=self.payment.amount_minor, amount_due=self.payment.amount_minor,
                    amount_paid=0, receipt="mm_" + self.payment.pk.hex)
        response = Mock(status_code=200)
        response.json.return_value = {**data, **changes}
        return response

    def create(self):
        return create_gateway_order(order=self.order, actor=self.customer)

    def test_config_and_mode_isolation(self):
        self.assertEqual(get_gateway().mode, "TEST")
        for override in (dict(RAZORPAY_KEY_SECRET=""), dict(RAZORPAY_KEY_ID=""),
                         dict(RAZORPAY_MODE="live"), dict(RAZORPAY_KEY_ID="rzp_live_" + token_hex(8)),
                         dict(RAZORPAY_CONNECT_TIMEOUT_SECONDS=0), dict(RAZORPAY_READ_TIMEOUT_SECONDS=-1),
                         dict(PAYMENTS_DEFAULT_GATEWAY="unknown"), dict(PAYMENTS_ONLINE_ENABLED=False)):
            with self.settings(**override), self.assertRaises(GatewayError):
                get_gateway()
        self.online(mode="LIVE")
        with self.assertRaises(PaymentError):
            self.create()
        self.http.assert_not_called()

    def test_invalid_currency_or_minor_units(self):
        for amount, currency in [(100, "USD"), (99, "INR"), (100.0, "INR")]:
            with self.assertRaises(GatewayError):
                get_gateway().create_order(OrderIntent(amount, currency, "receipt"))
        self.http.assert_not_called()

    def test_creation_commits_intent_and_reuses_result(self):
        self.online()

        def inspect(*args, **kwargs):
            self.assertTrue(connection.get_autocommit())
            self.assertFalse(connection.in_atomic_block)
            self.payment.refresh_from_db()
            self.assertEqual(self.payment.gateway_order_state, "CREATING")
            self.assertLessEqual(len(self.payment.gateway_receipt), 40)
            self.assertEqual(kwargs["timeout"], (5, 15))
            self.assertFalse(kwargs["allow_redirects"])
            with self.assertRaises(PaymentError):
                self.create()
            return self.response()

        self.http.side_effect = inspect
        self.assertEqual(self.create(), "order_Example123")
        self.assertEqual(self.create(), "order_Example123")
        self.assertEqual(self.http.call_count, 1)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.gateway_order_state, "CREATED")
        self.assertEqual(self.payment.amount_minor, self.order.grand_total * 100)
        self.assertEqual(self.payment.status, "PENDING")

    def test_wrong_owner_and_outer_transaction(self):
        self.online()
        with self.assertRaises(PaymentError):
            create_gateway_order(order=self.order, actor=self.actor)
        with transaction.atomic(), self.assertRaises(PaymentError):
            self.create()
        self.http.assert_not_called()

    def assert_unknown(self):
        with self.assertRaises((PaymentError, GatewayError)):
            self.create()
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.gateway_order_state, "UNKNOWN")
        self.assertTrue(self.payment.reconciliation_required)
        self.assertIsNone(self.payment.gateway_order_id)
        self.assertTrue(self.payment.gateway_receipt)
        with self.assertRaises(PaymentError):
            self.create()
        self.assertEqual(self.http.call_count, 1)

    def test_timeout(self):
        self.online()
        self.http.side_effect = requests.ReadTimeout()
        self.assert_unknown()

    def test_connection_error(self):
        self.online()
        self.http.side_effect = requests.ConnectionError()
        self.assert_unknown()

    def test_bad_response(self):
        self.online()
        self.http.return_value = self.response(id=None)
        self.assert_unknown()

    def test_mismatched_amount(self):
        self.online()
        self.http.return_value = self.response(amount=self.payment.amount_minor + 1)
        self.assert_unknown()

    def test_mismatched_currency(self):
        self.online()
        self.http.return_value = self.response(currency="USD")
        self.assert_unknown()

    def test_wrong_receipt(self):
        self.online()
        self.http.return_value = self.response(receipt="different")
        self.assert_unknown()

    def test_refused_authentication(self):
        self.online()
        self.http.return_value = Mock(status_code=401)
        with self.assertRaises(GatewayError) as error:
            self.create()
        self.assertEqual(error.exception.code, "gateway_authentication")
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.gateway_order_state, "FAILED")
        with self.assertRaises(PaymentError):
            self.create()
        self.assertEqual(self.http.call_count, 1)

    def test_cancellation_during_creation(self):
        self.online()

        def cancel(*args, **kwargs):
            orders.cancel_order(order=self.order, actor=self.customer, reason="Changed")
            return self.response()

        self.http.side_effect = cancel
        self.assert_unknown()
        self.assertEqual(self.payment.status, "CANCELLED")

    def test_expiration_during_creation(self):
        self.online()

        def expire(*args, **kwargs):
            with patch.object(timezone, "now", return_value=self.payment.expires_at + timedelta(seconds=1)):
                orders.expire_order(order=self.order)
            return self.response()

        self.http.side_effect = expire
        self.assert_unknown()
        self.assertEqual(self.payment.status, "EXPIRED")

    def test_signature_never_settles(self):
        self.online()
        stored = self.create()
        payment_id = "pay_Example456"
        signature = hmac.digest(settings.RAZORPAY_KEY_SECRET.encode(),
                                f"{stored}|{payment_id}".encode(), "sha256").hex()
        args = dict(order=self.order, actor=self.customer, reported_order_id=stored,
                    payment_id=payment_id, signature=signature)
        self.assertTrue(verify_checkout_signature(**args))
        for change in (dict(signature="0" * 64), dict(reported_order_id="order_Different"),
                       dict(payment_id="pay_Other")):
            self.assertFalse(verify_checkout_signature(**{**args, **change}))
        self.assertEqual(self.http.call_count, 1)
        self.payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual(self.payment.captured_amount, 0)
        self.assertEqual(self.order.payment_status, "PENDING")

    def test_fetch_normalization(self):
        self.online()
        gateway = get_gateway()
        self.assertEqual(gateway.fetch_order("order_Example123").status, "CREATED")
        self.http.return_value = self.response(entity="payment", status="authorized", id="pay_Example",
                                                order_id="order_Example123")
        self.assertEqual(gateway.fetch_payment("pay_Example").status, "AUTHORIZED")

    def test_cod_and_disabled_public_placement(self):
        with self.settings(PAYMENTS_ONLINE_ENABLED=False):
            with self.assertRaises(orders.OrderError):
                self.place(payment_method="ONLINE")
            self.order = self.place()
            self.assertEqual(self.order.payment.status, "PENDING")
            with self.assertRaises(GatewayError):
                self.create()
        with self.assertRaises(PaymentError):
            self.create()
        self.http.assert_not_called()
