"""Deferred HTTP regression suite. Block outbound transport even on a mock miss."""
from datetime import timedelta
from secrets import token_hex, token_urlsafe
from unittest.mock import patch

from django.utils import timezone
from rest_framework.test import APITransactionTestCase

from inventory.models import StockReservation
from orders.models import Order
from .gateways.base import GatewayOrder, GatewayPayment
from .gateways.exceptions import GatewayError
from .gateways.razorpay import RazorpayGateway
from .models import Payment, PaymentWebhookEvent
from .services import PaymentError
from .test_services import SettlementFixtures


# Payment API Tests
class PaymentAPITests(SettlementFixtures, APITransactionTestCase):
    root = "/api/v1/payments/"
    orders = "/api/v1/orders/"

    def setUp(self):
        super().setUp()
        # Independent throttle buckets even when a test database reuses user IDs.
        self.enterContext(self.settings(CACHES={"default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": token_hex(16)}}))
        self.secret = token_hex(24)
        self.enterContext(self.settings(
            PAYMENTS_ONLINE_ENABLED=True, PAYMENTS_VERIFICATION_ENABLED=True,
            PAYMENTS_DEFAULT_GATEWAY="razorpay", RAZORPAY_MODE="test", RAZORPAY_ACCOUNT_ID="",
            RAZORPAY_KEY_ID="rzp_test_" + token_hex(8), RAZORPAY_KEY_SECRET=self.secret,
            CHECKOUT_QUOTE_SIGNING_KEY=token_urlsafe(32)))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("Network disabled")))
        self.create = self.enterContext(patch.object(RazorpayGateway, "create_order"))
        self.create.side_effect = lambda intent: GatewayOrder(
            "order_Example", intent.amount_minor, intent.currency, intent.receipt, "CREATED")
        self.client.force_authenticate(self.customer)
        self.selection = dict(shipping_address_id=self.address.pk, shipping_method_id=str(self.method.pk),
                              payment_method="ONLINE")
        self.callback = dict(razorpay_order_id="order_Example", razorpay_payment_id="pay_One",
                             razorpay_signature=token_hex(32))

    def post(self, url, **data):
        return self.client.post(url, data, format="json")

    def quote(self):
        preview = self.post("/api/v1/checkout/preview/", **self.selection)
        self.assertEqual(preview.status_code, 200)
        return dict(self.selection, quotation_token=preview.data["quotation_token"], idempotency_key="purchase")

    def online(self):
        self.payload = self.quote()
        self.assertEqual(self.post(self.orders, **self.payload).status_code, 201)
        self.create.assert_not_called()
        self.payment = Payment.objects.get()
        self.assertEqual(self.payment.expires_at, StockReservation.objects.get().expires_at)
        self.url = self.root + str(self.payment.pk) + "/"
        self.start = dict(order_id=str(self.payment.order_id), idempotency_key="start")

    def initiate(self):
        return self.post(self.root + "initiate/", **self.start)

    def observe(self, state):
        p = self.payment
        paid = state == "CAPTURED"
        self.enterContext(patch.object(RazorpayGateway, "verify_signature", return_value=True))
        self.enterContext(patch.object(RazorpayGateway, "fetch_payment", return_value=GatewayPayment(
            "pay_One", "order_Example", p.amount_minor, p.currency, state, paid, 0)))
        self.enterContext(patch.object(RazorpayGateway, "fetch_order", return_value=GatewayOrder(
            "order_Example", p.amount_minor, p.currency, "mm_" + p.pk.hex, "PAID" if paid else "ATTEMPTED",
            p.amount_minor if paid else 0, 0 if paid else p.amount_minor)))
        return self.post(self.url + "verify/", **self.callback)

    def test_flag_quote_and_rollback(self):
        self.assertEqual(self.post(self.orders, **self.selection, idempotency_key="one").status_code, 400)
        payload = self.quote()
        with self.settings(PAYMENTS_ONLINE_ENABLED=False):
            self.assertEqual(self.post(self.orders, **payload).status_code, 400)
        with patch("orders.services.payments._initialize_payment", side_effect=PaymentError("conflict")):
            self.assertEqual(self.post(self.orders, **payload).status_code, 400)
        self.assertFalse(Order.objects.exists())
        self.assertFalse(StockReservation.objects.exists())
        self.assertEqual(self.post(self.orders, **payload).status_code, 201)

    def test_replay_and_settle_while_disabled(self):
        self.online()
        first = self.initiate()
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data, self.initiate().data)
        self.create.assert_called_once()
        self.assertNotIn(self.secret, str(first.data))
        with self.settings(PAYMENTS_ONLINE_ENABLED=False):
            self.assertEqual(self.post(self.orders, **self.payload).status_code, 200)
            self.assertEqual(self.initiate().status_code, 403)
            self.assertEqual(self.observe("AUTHORIZED").data["order_payment_status"], "PENDING")
            self.assertEqual(self.observe("CAPTURED").data["order_payment_status"], "PAID")
            self.assertEqual(self.post(self.url + "verify/", **self.callback).data["status"], "CAPTURED")
        self.assertEqual(self.payment.attempts.filter(is_settlement=True).count(), 1)
        self.assertEqual(StockReservation.objects.get().status, "CONSUMED")

    def test_failed_only_retry_and_expiration(self):
        self.online()
        self.initiate()
        self.assertTrue(self.observe("FAILED").data["retry_eligible"])
        with patch.object(RazorpayGateway, "list_payment_ids", return_value=("pay_One",)):
            reply = self.post(self.url + "retry/", idempotency_key="retry")
            self.assertEqual(reply.data["gateway_order_id"], "order_Example")
        with patch("payments.gateway_orders.timezone.now", return_value=self.payment.expires_at + timedelta(seconds=1)):
            self.assertEqual(self.post(self.url + "retry/", idempotency_key="retry").status_code, 409)
        self.create.assert_called_once()

    def test_unknown_creation_and_recovery(self):
        self.online()
        self.create.side_effect = GatewayError("gateway_unavailable")
        self.assertEqual(self.initiate().status_code, 503)
        self.assertEqual(self.initiate().status_code, 409)
        self.assertEqual(self.post(self.url + "retry/", idempotency_key="again").status_code, 409)
        self.create.assert_called_once()
        self.client.force_authenticate(self.actor)
        p = self.payment
        remote = GatewayOrder("order_Example", p.amount_minor, p.currency, "mm_" + p.pk.hex, "CREATED", 0, p.amount_minor)
        with patch.object(RazorpayGateway, "fetch_order", return_value=remote):
            result = self.post(self.root + f"admin/{p.pk}/recover/", gateway_order_id=remote.order_id)
            self.assertEqual(result.status_code, 200)

    def test_scope_and_strict_fields(self):
        self.online()
        self.assertEqual(self.post(self.root + "initiate/", **self.start, amount=1).status_code, 400)
        self.assertEqual(self.post(self.url + "verify/", **self.callback, status="PAID").status_code, 400)
        self.assertEqual(self.client.get(self.root + "?method=ONLINE").data["count"], 1)
        self.assertNotIn("gateway_order_id", self.client.get(self.url).data)
        self.client.force_authenticate(self.reviewer)
        self.assertEqual(self.client.get(self.root).data["count"], 0)
        for response in (self.client.get(self.url), self.initiate(), self.post(self.url + "verify/", **self.callback),
                         self.post(self.url + "retry/", idempotency_key="review")):
            self.assertEqual(response.status_code, 404)
        self.create.assert_not_called()
        self.grant("payment.view")
        self.assertEqual(self.client.get(self.root + "admin/").status_code, 200)
        self.assertEqual(self.client.get(self.root + f"admin/{self.payment.pk}/").status_code, 403)

    def test_cod_separation_and_reconciliation(self):
        order = self.delivered()
        url = self.root + f"admin/{order.payment.pk}/cod/"
        self.client.force_authenticate(self.actor)
        fields = dict(collected_amount=str(order.grand_total), currency=order.currency, collection_method="CASH",
                      collector_type="STAFF", idempotency_key="record")
        first = self.post(url + "record/", **fields)
        self.assertEqual(first.data["id"], self.post(url + "record/", **fields).data["id"])
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "UNPAID")
        self.assertEqual(self.post(url + "verify/").status_code, 403)
        self.grant("cod.verify", "cod.reconcile", "cod.view")
        self.client.force_authenticate(self.reviewer)
        self.assertEqual(self.post(url + "verify/").data["status"], "VERIFIED")
        self.assertEqual(self.post(url + "reconcile/").data["status"], "RECONCILED")
        self.assertEqual(self.client.get(url).data["status"], "RECONCILED")

    def test_webhook_view_and_retry_permissions(self):
        event = PaymentWebhookEvent(gateway="razorpay", gateway_mode="TEST", gateway_event_id="evt_One",
                                    event_type="payment.captured", status="DEAD_LETTER",
                                    payload_digest=token_hex(32), signature_verified_at=timezone.now())
        event._save_financial_state()
        url = self.root + f"admin/webhooks/{event.pk}/"
        self.grant("webhook.view")
        self.client.force_authenticate(self.reviewer)
        detail = self.client.get(url)
        self.assertEqual(detail.status_code, 200)
        self.assertNotIn("event_data", detail.data)
        self.assertNotIn("payload_digest", detail.data)
        self.assertEqual(self.post(url + "retry/").status_code, 403)
        self.client.force_authenticate(self.actor)
        self.assertEqual(self.post(url + "retry/").data["status"], "RETRY_PENDING")
