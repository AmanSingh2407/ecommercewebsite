from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from secrets import token_urlsafe
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import IntegrityError, connection, connections
from django.test import TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from accounts.models import Address, User
from cart.marketplace_services import add_offer_to_cart
from catalog import offer_services
from catalog.models import Category, Product, VendorOfferPrice, VendorOfferReview
from inventory.models import Inventory, StockMovement, StockReservation
from inventory.offer_inventory import create_offer_inventory, remove_offer_stock
from shipping.models import ShippingMethod, ShippingRate, ShippingZone, ShippingZoneRule
from store.models import StoreConfig
from vendors import tests_admin_api as onboarding
from vendors.tests_kyc_api import authenticated
from vendors.tests_rbac_audit import _grant_permission
from warehouses.models import Warehouse

from . import marketplace_services as checkout
from .models import MarketplaceCheckoutFulfillmentGroup, MarketplaceCheckoutItem, MarketplaceCheckoutSession


@skipUnless(connection.vendor == "postgresql", "Requires real PostgreSQL checkout locks and eligibility fixtures")
@override_settings(
    MARKETPLACE_PUBLIC_CATALOG_ENABLED=True,
    MARKETPLACE_CART_ENABLED=True,
    MARKETPLACE_CHECKOUT_ENABLED=True,
    MARKETPLACE_SHIPPING_ENABLED=True,
    MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY="single_eligible_only",
    PAYMENTS_ONLINE_ENABLED=False,
    PAYMENTS_REFUNDS_ENABLED=False,
)
# Marketplace Checkout API Tests
class MarketplaceCheckoutAPITests(TransactionTestCase):
    databases = onboarding.AdminTests.databases
    root = "/api/v1/checkout/marketplace/"

    def setUp(self):
        self.enterContext(override_settings(CHECKOUT_QUOTE_SIGNING_KEY=token_urlsafe(48)))
        # Reuse the repository's synthetic onboarding fixture and run actual seller eligibility checks.
        fixture = onboarding.AdminTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.eligible()
        fixture.call("activate/", {})
        self.vendor = fixture.vendor
        self.owner = fixture.owner
        self.warehouse = Warehouse.objects.get(vendor=self.vendor, state="ACTIVE", pickup=True)
        self.store = StoreConfig.objects.create(
            currency="INR", delivery_configuration={"cod_enabled": True},
            tax_configuration={"allowed_currencies": ["INR", "USD"]},
        )
        zone = ShippingZone.objects.create(name="Domestic", code="domestic")
        ShippingZoneRule.objects.create(
            zone=zone, country="India", match_type=ShippingZoneRule.MatchType.COUNTRY_STATE,
        )
        self.method = ShippingMethod.objects.create(code="ground", name="Ground")
        for currency in ("INR", "USD"):
            ShippingRate.objects.create(
                zone=zone, shipping_method=self.method, currency=currency,
                rate_type=ShippingRate.RateType.ORDER_VALUE_SLAB,
                base_charge=Decimal("10"), min_order_value=Decimal("0"), max_order_value=Decimal("10000"),
            )
        category = Category.objects.create(name="Checkout", slug="checkout")
        product = Product.objects.create(category=category, name="Checkout item", sku="CHECKOUT-ITEM")
        draft = offer_services.create_vendor_offer(actor=self.owner, product_id=product.pk, seller_sku="CHECKOUT-1")
        self.offer_id = draft.offer_id
        offer_services.submit_vendor_offer(actor=self.owner, offer_id=self.offer_id)
        _grant_permission(fixture.staff, offer_services.REVIEW_OFFER)
        offer_services.decide_offer(
            actor=fixture.staff, vendor_id=self.vendor.pk, offer_id=self.offer_id,
            review_id=VendorOfferReview.objects.get(offer_id=self.offer_id).pk, decision="APPROVED",
        )
        for currency in ("INR", "USD"):
            VendorOfferPrice.objects.create(
                offer_id=self.offer_id, currency=currency, mrp=Decimal("110"), selling_price=Decimal("100"),
            )
        self.stock_id = create_offer_inventory(
            actor=self.owner, offer_id=self.offer_id, warehouse_id=self.warehouse.pk, initial_quantity=1,
        ).id
        self.customer, self.address = self.shopper("first")
        self.api = authenticated(self.customer)

    def shopper(self, name):
        user = User.objects.create_user(
            email=f"checkout-{name}@example.invalid", password=token_urlsafe(24),
            status="active", email_verified=True,
        )
        address = Address.objects.create(
            user=user, full_name="Checkout Shopper", phone="9990000000", address_line_1="1 Test Street",
            city="Panaji", state="Goa", postal_code="403001", country="India",
        )
        add_offer_to_cart(user=user, offer_id=self.offer_id)
        return user, address

    def payload(self, address=None):
        return {
            "shipping_address_id": (address or self.address).pk,
            "payment_method": "COD",
            "shipping_method_selections": [
                {"vendor_id": str(self.vendor.pk), "shipping_method_id": str(self.method.pk)},
            ],
        }

    def quote(self, api=None, address=None):
        response = (api or self.api).post(self.root + "preview/", self.payload(address), format="json")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def reserve(self, quote=None, *, api=None, address=None, key="checkout-test"):
        if quote is None:
            quote = self.quote(api, address)
        return (api or self.api).post(
            self.root + "reserve/",
            {**self.payload(address), "idempotency_key": key, "quotation_token": quote["quotation_token"]},
            format="json",
        )

    def assert_stock(self, *, on_hand, reserved):
        inventory = Inventory.objects.get(pk=self.stock_id)
        self.assertEqual((inventory.quantity, inventory.reserved_quantity), (on_hand, reserved))

    def test_preview_uses_owned_destination_and_store_currency_without_locks_or_holds(self):
        self.store.currency = "USD"
        self.store.save()
        with (
            patch.object(checkout, "resolve_trusted_fulfillment_allocations",
                         wraps=checkout.resolve_trusted_fulfillment_allocations) as allocate,
            CaptureQueriesContext(connection) as queries,
        ):
            quote = self.quote()
        self.assertEqual(quote["currency"], "USD")
        self.assertEqual(quote["totals"]["grand_total"], "110.00")
        self.assertEqual(quote["fulfillment_groups"][0]["shipping_method_id"], str(self.method.pk))
        self.assertNotIn("warehouse_id", quote["fulfillment_groups"][0])
        self.assertTrue(quote["quotation_token"])
        self.assertEqual(allocate.call_args.kwargs["destination_address"], self.address)
        self.assertEqual(allocate.call_args.kwargs["currency"], "USD")
        self.assertTrue(allocate.call_args.kwargs["is_cod"])
        self.assertFalse(any("FOR UPDATE" in query["sql"].upper() for query in queries))
        self.assertFalse(MarketplaceCheckoutSession.objects.exists())
        self.assertFalse(StockReservation.objects.exists())

    def test_reservation_returns_full_snapshot_and_replays_with_no_free_stock(self):
        quote = self.quote()
        created = self.reserve(quote)
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["status"], "RESERVED")
        self.assertTrue(created.data["is_reservation_valid"])
        self.assertEqual(created.data["grand_total"], quote["totals"]["grand_total"])
        self.assertEqual(created.data["shipping_address_snapshot"]["postal_code"], self.address.postal_code)
        self.assertEqual(created.data["fulfillment_groups"][0]["items"][0]["quantity"], 1)
        self.assertNotIn("warehouse_id", created.data["fulfillment_groups"][0])
        self.assert_stock(on_hand=1, reserved=1)
        replay = self.reserve(quote)
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertEqual(replay.data, created.data)
        changed = {**self.payload(), "billing_address_id": self.address.pk + 1,
                   "idempotency_key": "checkout-test", "quotation_token": quote["quotation_token"]}
        conflict = self.api.post(self.root + "reserve/", changed, format="json")
        self.assertEqual((conflict.status_code, conflict.data["error_code"]), (409, "idempotency_conflict"))
        self.assertEqual(MarketplaceCheckoutFulfillmentGroup.objects.get().warehouse_id, self.warehouse.pk)
        self.assertEqual(StockReservation.objects.get().status, StockReservation.Status.ACTIVE)
        self.assertEqual(MarketplaceCheckoutSession.objects.count(), 1)
        self.assert_stock(on_hand=1, reserved=1)

    def test_rejects_foreign_address_client_currency_and_client_warehouse(self):
        _, other_address = self.shopper("second")
        with patch.object(checkout, "resolve_trusted_fulfillment_allocations") as allocate:
            rejected = self.api.post(self.root + "preview/", self.payload(other_address), format="json")
            self.assertEqual((rejected.status_code, rejected.data["error_code"]), (404, "invalid_address"))
            for extra in ({"currency": "USD"}, {"warehouse_id": str(self.warehouse.pk)}):
                rejected = self.api.post(self.root + "preview/", {**self.payload(), **extra}, format="json")
                self.assertEqual(rejected.status_code, 400, rejected.data)
            allocate.assert_not_called()

    def test_policy_and_customer_guards(self):
        guest = APIClient().post(self.root + "preview/", self.payload(), format="json")
        self.assertEqual(guest.status_code, 401)
        with self.settings(MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY=""):
            response = self.api.post(self.root + "preview/", self.payload(), format="json")
        self.assertEqual((response.status_code, response.data["error_code"]), (503, "allocation_policy_unavailable"))
        self.assertFalse(StockReservation.objects.exists())

    def test_insufficient_stock_does_not_create_a_session(self):
        quote = self.quote()
        remove_offer_stock(actor=self.owner, offer_id=self.offer_id, inventory_id=self.stock_id, quantity=1)
        response = self.reserve(quote)
        self.assertEqual((response.status_code, response.data["error_code"]), (409, "insufficient_stock"))
        self.assertFalse(MarketplaceCheckoutSession.objects.exists())
        self.assertFalse(StockReservation.objects.exists())
        self.assert_stock(on_hand=0, reserved=0)

    def test_stock_and_snapshots_roll_back_if_item_write_fails(self):
        quote = self.quote()
        movement_count = StockMovement.objects.count()
        with patch.object(MarketplaceCheckoutItem.objects, "create", side_effect=IntegrityError):
            response = self.reserve(quote)
        self.assertEqual((response.status_code, response.data["error_code"]), (503, "checkout_unavailable"))
        self.assertFalse(MarketplaceCheckoutSession.objects.exists())
        self.assertFalse(MarketplaceCheckoutFulfillmentGroup.objects.exists())
        self.assertFalse(StockReservation.objects.exists())
        self.assertEqual(StockMovement.objects.count(), movement_count)
        self.assert_stock(on_hand=1, reserved=0)
        self.assertEqual(self.reserve(quote).status_code, 201)

    def test_two_customers_contend_for_the_last_unit(self):
        other, other_address = self.shopper("second")
        first_quote = self.quote()
        second_quote = self.quote(authenticated(other), other_address)
        barrier = Barrier(2)
        plan_checkout = checkout._plan_checkout

        def plan_before_competing_for_stock(**kwargs):
            plan = plan_checkout(**kwargs)
            barrier.wait(timeout=15)
            return plan

        def reserve_for(user, address, quote):
            try:
                response = self.reserve(quote, api=authenticated(user), address=address)
                return response.status_code, response.data.get("error_code")
            finally:
                connections.close_all()

        with patch.object(checkout, "_plan_checkout", side_effect=plan_before_competing_for_stock):
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(reserve_for, self.customer, self.address, first_quote)
                second = pool.submit(reserve_for, other, other_address, second_quote)
                self.assertCountEqual(
                    [first.result(timeout=30), second.result(timeout=30)],
                    [(201, None), (409, "insufficient_stock")],
                )
        self.assertEqual(MarketplaceCheckoutSession.objects.count(), 1)
        self.assertEqual(StockReservation.objects.count(), 1)
        self.assert_stock(on_hand=1, reserved=1)

    def test_expiry_releases_stock_and_is_idempotent(self):
        response = self.reserve()
        self.assertEqual(response.status_code, 201, response.data)
        session = MarketplaceCheckoutSession.objects.get(pk=response.data["id"])
        after_expiry = session.expires_at + timedelta(seconds=1)
        checkout.expire_marketplace_checkout(session_id=session.pk, now=after_expiry)
        movement_count = StockMovement.objects.count()
        checkout.expire_marketplace_checkout(session_id=session.pk, now=after_expiry)
        session.refresh_from_db()
        self.assertEqual(session.status, "EXPIRED")
        self.assertEqual(StockReservation.objects.get().status, StockReservation.Status.EXPIRED)
        self.assertEqual(StockMovement.objects.count(), movement_count)
        self.assert_stock(on_hand=1, reserved=0)
