"""Phase 4E regression tests for P4D-DEF-01 (marketplace payment initiation expiry revalidation).

Mocked gateway ONLY — zero external network requests.
Requires PostgreSQL for real SELECT ... FOR UPDATE lock contention tests.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from secrets import token_urlsafe
import threading
import time
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import call_command
from django.db import connection, connections, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from accounts.models import Address, User
from cart.marketplace_services import add_offer_to_cart
from catalog import offer_services
from catalog.models import Category, Product, VendorOfferPrice, VendorOfferReview
from inventory.models import Inventory, StockReservation
from inventory.offer_inventory import create_offer_inventory
from orders.models import Order, OrderItem, OrderStatus, PaymentStatus as OrderPaymentStatus, VendorSubOrder
from payments import marketplace_services as mp
from payments.gateways.base import GatewayOrder, OrderIntent
from payments.models import GatewayOrderState, Payment, PaymentAttempt, PaymentStatus
from payments.services import PaymentError
from shipping.models import ShippingMethod, ShippingRate, ShippingZone, ShippingZoneRule
from store.models import StoreConfig
from vendors import tests_admin_api as onboarding
from vendors.tests_kyc_api import authenticated
from vendors.tests_rbac_audit import _grant_permission
from warehouses.models import Warehouse


# Mock Gateway
class _MockGateway:
    name = "razorpay"
    mode = "TEST"
    currencies = frozenset({"INR"})

    def __init__(self, handler=None):
        self.calls: list[OrderIntent] = []
        self._lock = threading.Lock()
        self._handler = handler

    def public_key_id(self) -> str:
        return "rzp_test_Phase4EMockKey"

    def valid_order_id(self, oid) -> bool:
        return isinstance(oid, str) and oid.startswith("order_") and len(oid) >= 10

    def validate(self, intent: OrderIntent) -> None:
        assert intent.currency == "INR"
        assert type(intent.amount_minor) is int and intent.amount_minor >= 100

    def create_order(self, intent: OrderIntent) -> GatewayOrder:
        with self._lock:
            self.calls.append(intent)
            idx = len(self.calls)
        if self._handler is not None:
            return self._handler(intent, idx)
        return GatewayOrder(
            order_id=f"order_MockP4E{idx:04d}XYZ",
            status="CREATED",
            amount_minor=intent.amount_minor,
            currency=intent.currency,
            receipt=intent.receipt,
        )


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
@override_settings(
    MARKETPLACE_PUBLIC_CATALOG_ENABLED=True,
    MARKETPLACE_CART_ENABLED=True,
    MARKETPLACE_CHECKOUT_ENABLED=True,
    MARKETPLACE_ORDERS_ENABLED=True,
    MARKETPLACE_PAYMENTS_ENABLED=True,
    MARKETPLACE_SHIPPING_ENABLED=True,
    MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY="single_eligible_only",
    PAYMENTS_ONLINE_ENABLED=True,
    PAYMENTS_VERIFICATION_ENABLED=True,
    PAYMENTS_REFUNDS_ENABLED=False,
    PAYMENTS_DEFAULT_GATEWAY="razorpay",
    RAZORPAY_MODE="test",
    VENDOR_DEFAULT_COMMISSION_RATE="10.00",
)
# Marketplace Payment Initiation Expiry Tests
class MarketplacePaymentInitiationExpiryTests(TransactionTestCase):
    databases = onboarding.AdminTests.databases

    def setUp(self):
        self.enterContext(override_settings(CHECKOUT_QUOTE_SIGNING_KEY=token_urlsafe(48)))
        call_command("seed_rbac", verbosity=0)
        fixture = onboarding.AdminTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.eligible()
        fixture.call("activate/", {})
        self.vendor = fixture.vendor
        self.owner = fixture.owner
        self.admin = fixture.staff
        for code in ("payments.marketplace.view", "payments.marketplace.reconcile"):
            _grant_permission(self.admin, code)
        self.admin_api = authenticated(self.admin)

        self.warehouse = Warehouse.objects.get(vendor=self.vendor, state="ACTIVE", pickup=True)
        StoreConfig.objects.create(
            currency="INR",
            delivery_configuration={"cod_enabled": True},
            tax_configuration={"allowed_currencies": ["INR"]},
        )
        zone = ShippingZone.objects.create(name="India", code="p4e-in")
        ShippingZoneRule.objects.create(
            zone=zone, country="India", match_type=ShippingZoneRule.MatchType.COUNTRY_STATE,
        )
        self.method = ShippingMethod.objects.create(code="p4e-ground", name="Ground")
        ShippingRate.objects.create(
            zone=zone, shipping_method=self.method, currency="INR",
            rate_type=ShippingRate.RateType.ORDER_VALUE_SLAB,
            base_charge=Decimal("50.00"), min_order_value=Decimal("0"), max_order_value=Decimal("100000"),
        )
        cat = Category.objects.create(name="P4E", slug="p4e")
        prod = Product.objects.create(category=cat, name="P4E Item", sku="P4E-ITEM")
        draft = offer_services.create_vendor_offer(actor=self.owner, product_id=prod.pk, seller_sku="P4E-SKU-1")
        self.offer_id = draft.offer_id
        offer_services.submit_vendor_offer(actor=self.owner, offer_id=self.offer_id)
        _grant_permission(self.admin, offer_services.REVIEW_OFFER)
        offer_services.decide_offer(
            actor=self.admin, vendor_id=self.vendor.pk, offer_id=self.offer_id,
            review_id=VendorOfferReview.objects.get(offer_id=self.offer_id).pk, decision="APPROVED",
        )
        VendorOfferPrice.objects.create(
            offer_id=self.offer_id, currency="INR", mrp=Decimal("599.00"), selling_price=Decimal("499.00"),
        )
        self.stock_id = create_offer_inventory(
            actor=self.owner, offer_id=self.offer_id, warehouse_id=self.warehouse.pk, initial_quantity=5,
        ).id

    def _create_online_order(self, tag: str):
        buyer = User.objects.create_user(
            email=f"p4e-{tag}@example.invalid",
            password=token_urlsafe(24),
            status="active",
            email_verified=True,
        )
        addr = Address.objects.create(
            user=buyer, full_name="P4E Buyer", phone="9990001111",
            address_line_1="1 Test Rd", city="Panaji", state="Goa", postal_code="403001", country="India",
        )
        add_offer_to_cart(user=buyer, offer_id=self.offer_id)
        api = authenticated(buyer)
        sel = [{"vendor_id": str(self.vendor.pk), "shipping_method_id": str(self.method.pk)}]
        body = {"shipping_address_id": addr.pk, "payment_method": "ONLINE", "shipping_method_selections": sel}
        gw = _MockGateway()
        with patch("payments.marketplace_services.get_gateway", return_value=gw), \
             patch("payments.gateways.registry.get_gateway", return_value=gw):
            pv = api.post("/api/v1/checkout/marketplace/preview/", body, format="json")
            self.assertEqual(pv.status_code, 200, pv.data)
            rv = api.post(
                "/api/v1/checkout/marketplace/reserve/",
                {**body, "idempotency_key": f"p4e-r-{tag}", "quotation_token": pv.data["quotation_token"]},
                format="json",
            )
            self.assertEqual(rv.status_code, 201, rv.data)
            ov = api.post(
                "/api/v1/orders/marketplace/",
                {"checkout_session_id": rv.data["id"], "idempotency_key": f"p4e-o-{tag}", "customer_note": ""},
                format="json",
            )
            self.assertEqual(ov.status_code, 201, ov.data)
        order = Order.objects.get(pk=ov.data["id"])
        item = OrderItem.objects.get(order=order)
        hold = StockReservation.objects.get(pk=item.stock_reservation_id)
        return buyer, api, order, hold

    def _assert_unconfirmed_and_unconsumed(self, order: Order, hold: StockReservation, *, expected_hold_status=StockReservation.Status.ACTIVE, expected_reserved=1):
        order.refresh_from_db()
        hold.refresh_from_db()
        inv = Inventory.objects.get(pk=self.stock_id)
        subs = list(VendorSubOrder.objects.filter(order=order))
        pay = Payment.objects.get(order=order)
        self.assertEqual(order.status, OrderStatus.PENDING)
        self.assertEqual(order.payment_status, OrderPaymentStatus.PENDING)
        self.assertTrue(all(s.status == OrderStatus.PENDING for s in subs))
        self.assertEqual(pay.status, PaymentStatus.PENDING)
        self.assertEqual(pay.captured_amount, Decimal("0.00"))
        self.assertEqual(PaymentAttempt.objects.filter(payment=pay).count(), 0)
        self.assertEqual(hold.status, expected_hold_status)
        self.assertEqual(inv.quantity, 5)
        self.assertEqual(inv.reserved_quantity, expected_reserved)
        return pay

    def test_gateway_response_before_expiry_succeeds_and_replays(self):
        _, api, order, hold = self._create_online_order("before")
        gw = _MockGateway()
        with patch("payments.marketplace_services.get_gateway", return_value=gw), \
             patch("payments.marketplace_views.get_gateway", return_value=gw):
            r1 = api.post("/api/v1/payments/marketplace/initiate/", {"order_id": str(order.pk)}, format="json")
            r2 = api.post("/api/v1/payments/marketplace/initiate/", {"order_id": str(order.pk)}, format="json")
            det = api.get(f"/api/v1/payments/marketplace/{order.pk}/")

        self.assertEqual(r1.status_code, 201, r1.data)
        self.assertFalse(r1.data["reused"])
        self.assertEqual(r1.data["amount_minor"], 54900)
        self.assertEqual(r2.status_code, 200, r2.data)
        self.assertTrue(r2.data["reused"])
        self.assertEqual(r2.data["gateway_order_id"], r1.data["gateway_order_id"])
        self.assertEqual(len(gw.calls), 1)
        self.assertEqual(det.status_code, 200, det.data)
        self.assertEqual(det.data["payment_eligibility_status"], "gateway_order_available")
        self.assertEqual(det.data["gateway_order_id"], r1.data["gateway_order_id"])

        pay = self._assert_unconfirmed_and_unconsumed(order, hold)
        self.assertEqual(pay.gateway_order_state, GatewayOrderState.CREATED)
        self.assertFalse(pay.reconciliation_required)

    def test_gateway_response_at_exact_order_expiry_fails_closed(self):
        buyer, api, order, hold = self._create_online_order("at-order-exp")
        gw = _MockGateway()
        # Hold remains valid slightly past order deadline to isolate Order.payment_expires_at boundary.
        StockReservation.objects.filter(pk=hold.pk).update(expires_at=order.payment_expires_at + timedelta(seconds=30))
        payment, creation = mp._begin_gateway_order(order.pk, buyer, gw, now=order.payment_expires_at - timedelta(seconds=5))
        result = gw.create_order(creation.intent)

        outcome = mp._finish_gateway_order(creation, gw, result, now=order.payment_expires_at)
        self.assertEqual(outcome, {"_blocked": True, "code": "payment_expired"})

        pay = self._assert_unconfirmed_and_unconsumed(order, hold)
        self.assertEqual(pay.gateway_order_state, GatewayOrderState.CREATED)
        self.assertEqual(pay.gateway_order_id, result.order_id)
        self.assertTrue(pay.reconciliation_required)
        self.assertEqual(pay.reconciliation_reason, "ELIGIBILITY_CHANGED_DURING_CREATE")

        det = api.get(f"/api/v1/payments/marketplace/{order.pk}/")
        self.assertEqual(det.status_code, 200)
        self.assertEqual(det.data["payment_eligibility_status"], "reconciliation_required")
        self.assertIsNone(det.data["gateway_order_id"])

        adm = self.admin_api.get(f"/api/v1/admin/payments/marketplace/{pay.pk}/")
        self.assertEqual(adm.status_code, 200)
        self.assertEqual(adm.data["gateway_order_id"], result.order_id)
        self.assertEqual(adm.data["reconciliation_reason"], "ELIGIBILITY_CHANGED_DURING_CREATE")

    def test_gateway_response_at_exact_reservation_expiry_fails_closed(self):
        buyer, _, order, hold = self._create_online_order("at-hold-exp")
        gw = _MockGateway()
        hold_deadline = timezone.now() + timedelta(minutes=5)
        StockReservation.objects.filter(pk=hold.pk).update(expires_at=hold_deadline)
        Order.objects.filter(pk=order.pk).update(payment_expires_at=hold_deadline + timedelta(minutes=1))
        order.refresh_from_db()

        _, creation = mp._begin_gateway_order(order.pk, buyer, gw, now=hold_deadline - timedelta(seconds=10))
        result = gw.create_order(creation.intent)

        outcome = mp._finish_gateway_order(creation, gw, result, now=hold_deadline)
        self.assertEqual(outcome, {"_blocked": True, "code": "reservation_unavailable"})

        pay = self._assert_unconfirmed_and_unconsumed(order, hold)
        self.assertEqual(pay.gateway_order_id, result.order_id)
        self.assertTrue(pay.reconciliation_required)
        self.assertEqual(pay.reconciliation_reason, "ELIGIBILITY_CHANGED_DURING_CREATE")

    def test_gateway_response_after_expiry_fails_closed_via_http_and_ignores_stale_now(self):
        buyer, api, order, hold = self._create_online_order("after-exp")
        soon = timezone.now() + timedelta(milliseconds=600)
        Order.objects.filter(pk=order.pk).update(payment_expires_at=soon)
        StockReservation.objects.filter(pk=hold.pk).update(expires_at=soon)

        def slow_gateway(intent, idx):
            time.sleep(1.0)
            return GatewayOrder(
                order_id=f"order_LateP4E{idx:04d}XYZ",
                status="CREATED",
                amount_minor=intent.amount_minor,
                currency=intent.currency,
                receipt=intent.receipt,
            )

        gw = _MockGateway(handler=slow_gateway)
        with patch("payments.marketplace_services.get_gateway", return_value=gw), \
             patch("payments.marketplace_views.get_gateway", return_value=gw):
            # Via HTTP endpoint
            r1 = api.post("/api/v1/payments/marketplace/initiate/", {"order_id": str(order.pk)}, format="json")
            # Retry must fail with gateway_review_required and make 0 additional gateway calls
            r2 = api.post("/api/v1/payments/marketplace/initiate/", {"order_id": str(order.pk)}, format="json")

        self.assertEqual(r1.status_code, 409, r1.data)
        self.assertEqual(r1.data["error_code"], "payment_expired")
        self.assertNotIn("gateway_order_id", r1.data)
        self.assertEqual(r2.status_code, 409, r2.data)
        self.assertEqual(r2.data["error_code"], "gateway_review_required")
        self.assertEqual(len(gw.calls), 1)

        pay = self._assert_unconfirmed_and_unconsumed(order, hold)
        self.assertEqual(pay.gateway_order_state, GatewayOrderState.CREATED)
        self.assertEqual(pay.gateway_order_id, "order_LateP4E0001XYZ")
        self.assertTrue(pay.reconciliation_required)
        self.assertEqual(pay.reconciliation_reason, "ELIGIBILITY_CHANGED_DURING_CREATE")

        det = api.get(f"/api/v1/payments/marketplace/{order.pk}/")
        self.assertEqual(det.status_code, 200)
        self.assertEqual(det.data["payment_eligibility_status"], "reconciliation_required")
        self.assertIsNone(det.data["gateway_order_id"])

        adm = self.admin_api.get(f"/api/v1/admin/payments/marketplace/{pay.pk}/")
        self.assertEqual(adm.status_code, 200)
        self.assertEqual(adm.data["gateway_order_id"], "order_LateP4E0001XYZ")
        self.assertEqual(adm.data["reconciliation_reason"], "ELIGIBILITY_CHANGED_DURING_CREATE")

        # Also prove passing explicit pre-call `now=` into service cannot bypass Stage C revalidation.
        buyer2, _, order2, hold2 = self._create_online_order("after-exp-svc")
        soon2 = timezone.now() + timedelta(milliseconds=500)
        Order.objects.filter(pk=order2.pk).update(payment_expires_at=soon2)
        StockReservation.objects.filter(pk=hold2.pk).update(expires_at=soon2)
        def slow_gateway2(intent, idx):
            time.sleep(1.0)
            return GatewayOrder(
                order_id=f"order_LateP4E2{idx:03d}XYZ",
                status="CREATED",
                amount_minor=intent.amount_minor,
                currency=intent.currency,
                receipt=intent.receipt,
            )

        gw2 = _MockGateway(handler=slow_gateway2)
        with patch("payments.marketplace_services.get_gateway", return_value=gw2):
            with self.assertRaises(PaymentError) as ctx:
                mp.initiate_marketplace_online_payment(
                    order_id=order2.pk, actor=buyer2, require_gates=True, now=soon2 - timedelta(seconds=60),
                )
        self.assertEqual(ctx.exception.code, "payment_expired")
        pay2 = self._assert_unconfirmed_and_unconsumed(order2, hold2)
        self.assertTrue(pay2.reconciliation_required)
        self.assertEqual(pay2.gateway_order_id, "order_LateP4E2001XYZ")

    def test_payment_deadline_drift_rejected_by_model_and_service(self):
        buyer, _, order, hold = self._create_online_order("pay-drift")
        gw = _MockGateway()
        soon = timezone.now() + timedelta(milliseconds=400)
        Order.objects.filter(pk=order.pk).update(payment_expires_at=soon)
        StockReservation.objects.filter(pk=hold.pk).update(expires_at=timezone.now() + timedelta(minutes=10))
        order.refresh_from_db()
        # Payment is created in Stage A with frozen expires_at=soon (immutable under rf_payment trigger).
        _, creation = mp._begin_gateway_order(order.pk, buyer, gw, now=timezone.now())
        # Simulate unauthorized raw SQL drift where Order.payment_expires_at moves forward while Payment.expires_at stays at `soon`.
        Order.objects.filter(pk=order.pk).update(payment_expires_at=timezone.now() + timedelta(minutes=10))
        result = gw.create_order(creation.intent)
        time.sleep(0.55)

        # Defense-in-depth: Payment.clean() enforces Payment.expires_at == Order.payment_expires_at,
        # so Stage C fails closed and never presents the order as payable.
        with self.assertRaises(PaymentError) as ctx:
            mp._finish_gateway_order(creation, gw, result, now=None)
        self.assertEqual(ctx.exception.code, "payment_conflict")
        pay = self._assert_unconfirmed_and_unconsumed(order, hold)
        self.assertIsNone(pay.gateway_order_id)

    def test_concurrent_reservation_expiry_during_stage_b_fails_closed(self):
        buyer, _, order, hold = self._create_online_order("conc-exp")
        entered_stage_b = threading.Event()
        expiry_done = threading.Event()

        def pausing_gateway(intent, idx):
            entered_stage_b.set()
            assert expiry_done.wait(timeout=10), "Expiry worker never completed"
            return GatewayOrder(
                order_id="order_ConcExp0001XYZ",
                status="CREATED",
                amount_minor=intent.amount_minor,
                currency=intent.currency,
                receipt=intent.receipt,
            )

        gw = _MockGateway(handler=pausing_gateway)

        def run_initiate():
            try:
                with patch("payments.marketplace_services.get_gateway", return_value=gw):
                    try:
                        mp.initiate_marketplace_online_payment(order_id=order.pk, actor=buyer, require_gates=True)
                        return "OK"
                    except PaymentError as exc:
                        return exc.code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(run_initiate)
            self.assertTrue(entered_stage_b.wait(timeout=10))
            # Concurrent expiry worker transitions the hold to EXPIRED while Stage B is in flight.
            with transaction.atomic():
                locked_inv = Inventory.objects.select_for_update().get(pk=self.stock_id)
                locked_hold = StockReservation.objects.select_for_update().get(pk=hold.pk)
                locked_hold.status = StockReservation.Status.EXPIRED
                locked_hold.save(update_fields=["status", "updated_at"])
                locked_inv.reserved_quantity = max(0, locked_inv.reserved_quantity - locked_hold.quantity)
                locked_inv.save(update_fields=["reserved_quantity", "updated_at"])
            expiry_done.set()
            outcome = fut.result(timeout=15)

        self.assertEqual(outcome, "reservation_unavailable")
        pay = self._assert_unconfirmed_and_unconsumed(
            order, hold, expected_hold_status=StockReservation.Status.EXPIRED, expected_reserved=0,
        )
        self.assertEqual(pay.gateway_order_state, GatewayOrderState.CREATED)
        self.assertEqual(pay.gateway_order_id, "order_ConcExp0001XYZ")
        self.assertTrue(pay.reconciliation_required)
        self.assertEqual(pay.reconciliation_reason, "ELIGIBILITY_CHANGED_DURING_CREATE")

    def test_concurrent_lock_wait_crossing_expiry_fails_closed(self):
        buyer, _, order, hold = self._create_online_order("lock-wait-exp")
        soon = timezone.now() + timedelta(milliseconds=500)
        Order.objects.filter(pk=order.pk).update(payment_expires_at=soon)
        StockReservation.objects.filter(pk=hold.pk).update(expires_at=soon)

        lock_held = threading.Event()
        stage_c_started = threading.Event()

        def hold_lock_past_expiry():
            try:
                with transaction.atomic():
                    StockReservation.objects.select_for_update().get(pk=hold.pk)
                    lock_held.set()
                    stage_c_started.wait(timeout=10)
                    # Hold the reservation row lock strictly past `soon` without changing hold.status.
                    time.sleep(0.9)
            finally:
                connections.close_all()

        gw = _MockGateway()
        with patch("payments.marketplace_services.get_gateway", return_value=gw):
            # Complete Stage A & B BEFORE expiry while deadline is still in the future.
            _, creation = mp._begin_gateway_order(order.pk, buyer, gw, now=timezone.now())
            result = gw.create_order(creation.intent)

            with ThreadPoolExecutor(max_workers=1) as pool:
                fut = pool.submit(hold_lock_past_expiry)
                self.assertTrue(lock_held.wait(timeout=10))
                stage_c_started.set()
                # Stage C enters BEFORE expiry, waits on StockReservation row lock, and unblocks AFTER expiry.
                outcome = mp._finish_gateway_order(creation, gw, result, now=None)
                fut.result(timeout=10)

        self.assertTrue(outcome.get("_blocked"), outcome)
        self.assertIn(outcome["code"], ("payment_expired", "reservation_unavailable"))
        pay = self._assert_unconfirmed_and_unconsumed(order, hold)
        self.assertEqual(pay.gateway_order_id, result.order_id)
        self.assertTrue(pay.reconciliation_required)
        self.assertEqual(pay.reconciliation_reason, "ELIGIBILITY_CHANGED_DURING_CREATE")

    def test_expired_created_payment_hidden_from_customer_detail_but_visible_to_admin(self):
        _, api, order, hold = self._create_online_order("hide-expired")
        gw = _MockGateway()
        with patch("payments.marketplace_services.get_gateway", return_value=gw), \
             patch("payments.marketplace_views.get_gateway", return_value=gw):
            r1 = api.post("/api/v1/payments/marketplace/initiate/", {"order_id": str(order.pk)}, format="json")
        self.assertEqual(r1.status_code, 201, r1.data)
        oid_gw = r1.data["gateway_order_id"]

        # Simulate deadline elapsing after initiation without modifying order status yet.
        past = timezone.now() - timedelta(seconds=5)
        Order.objects.filter(pk=order.pk).update(payment_expires_at=past)
        Payment.objects.filter(order=order).update(expires_at=past)

        det = api.get(f"/api/v1/payments/marketplace/{order.pk}/")
        self.assertEqual(det.status_code, 200)
        self.assertEqual(det.data["payment_eligibility_status"], "blocked_expired")
        self.assertIsNone(det.data["gateway_order_id"])

        svc_cust = mp.get_marketplace_payment(order_id=order.pk, actor=order.customer, admin_mode=False)
        self.assertIsNone(svc_cust["gateway_order_id"])

        adm = self.admin_api.get(f"/api/v1/admin/payments/marketplace/{Payment.objects.get(order=order).pk}/")
        self.assertEqual(adm.status_code, 200)
        self.assertEqual(adm.data["gateway_order_id"], oid_gw)
        self._assert_unconfirmed_and_unconsumed(order, hold)
