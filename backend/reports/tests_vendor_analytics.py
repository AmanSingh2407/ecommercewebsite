"""Focused PostgreSQL projections. Only connection-local temporary tables are populated."""
from datetime import datetime, timedelta, timezone
from unittest import skipUnless
from uuid import uuid4

from django.db import connection
from django.db.models import QuerySet
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from catalog.models import VendorOffer, VendorOfferEvent, VendorOfferReview
from inventory.models import Inventory, StockReservation
from orders.models import Order, OrderItem, VendorSubOrder
from orders.return_models import ReturnInspection, ReturnItem, ReturnReason, ReturnRequest, ReturnStatusHistory
from orders.tests_vendor_customers import fixture
from payments.models import Payment, Refund, RefundAllocation
from vendors.models import Vendor, VendorMembership
from warehouses.models import Warehouse
from .vendor_analytics_periods import TZ, windows

DAY = timedelta(days=1)
START = datetime(2026, 6, 1, tzinfo=timezone.utc)


@skipUnless(connection.vendor == "postgresql", "PostgreSQL report queries")
@override_settings(MARKETPLACE_PUBLIC_CATALOG_ENABLED=True, MARKETPLACE_CART_ENABLED=True,
                   MARKETPLACE_CHECKOUT_ENABLED=True, MARKETPLACE_ORDERS_ENABLED=True,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                                       "LOCATION": "seller-analytics-tests"}})
# Analytics Tests
class AnalyticsTests(TestCase):
    base = "/api/v1/vendor/analytics/"
    custom = dict(period="custom", date_from="2026-06-01", date_to="2026-06-03")

    @classmethod
    def setUpTestData(cls):
        with connection.cursor() as cursor:
            for model in (User, Vendor, VendorMembership, Order, OrderItem, VendorSubOrder, ReturnRequest,
                          ReturnInspection, ReturnItem, ReturnReason, ReturnStatusHistory, Refund, RefundAllocation, Payment,
                          Warehouse, Inventory, StockReservation, VendorOffer, VendorOfferReview, VendorOfferEvent):
                cols = ", ".join(f'"{f.column}" {f.db_type(connection)}' for f in model._meta.local_fields)
                cursor.execute(f'CREATE TEMP TABLE "{model._meta.db_table}" ({cols}) ON COMMIT DROP')
        cls.owner = fixture(User, id=1, is_active=True, status="active")
        cls.vendor = fixture(Vendor, status="ACTIVE")
        cls.other = fixture(Vendor, status="ACTIVE")
        fixture(VendorMembership, user=cls.owner, vendor=cls.vendor, role="OWNER")
        cls.site = fixture(Warehouse, vendor=cls.vendor, state="ACTIVE", pickup=True)
        cls.second = fixture(Warehouse, vendor=cls.vendor, state="ACTIVE", pickup=True)
        cls.foreign = fixture(Warehouse, vendor=cls.other, state="ACTIVE", pickup=True)
        cls.offer = fixture(VendorOffer, vendor=cls.vendor, product_id=uuid4(), seller_sku="CUP")
        cls.alt = fixture(VendorOffer, vendor=cls.vendor, product_id=uuid4(), seller_sku="BAG")
        fixture(VendorOfferReview, offer=cls.offer, status="APPROVED", revision=1)
        inv = fixture(Inventory, offer=cls.offer, warehouse=cls.site, quantity=10,
                      reserved_quantity=8, low_stock_threshold=5, track_inventory=True, is_active=True)
        fixture(StockReservation, inventory=inv, status="ACTIVE", quantity=3, expires_at=START)
        fixture(Inventory, offer=cls.alt, warehouse=cls.second, quantity=0,
                reserved_quantity=0, track_inventory=True, is_active=True)

        def sale(buyer, date, amount, currency="INR", payment="PAID", site=cls.site, parent=None, offer=cls.offer):
            parent = parent or fixture(Order, customer_id=buyer, order_scope="MARKETPLACE", currency=currency,
                                       payment_status=payment, grand_total=9999)
            sub = fixture(VendorSubOrder, vendor=site.vendor, warehouse=site, order=parent,
                          status="DELIVERED" if payment == "PAID" else "PENDING",
                          confirmed_at=date if payment == "PAID" else None,
                          shipped_at=date + DAY if payment == "PAID" else None,
                          delivered_at=date + DAY * 2 if payment == "PAID" else None,
                          currency=currency, grand_total=amount, subtotal=amount)
            QuerySet(VendorSubOrder).filter(pk=sub.pk).update(created_at=date)
            line = fixture(OrderItem, order=parent, suborder=sub, product_id=offer.product_id,
                           product_name=offer.seller_sku, seller_sku=offer.seller_sku, offer=offer,
                           line_total=amount, quantity=2)
            return sub, line

        sale(7, START - DAY, 50)
        first, line = sale(7, START, 100)
        split, _ = sale(7, START, 60, site=cls.second, parent=first.order, offer=cls.alt)
        foreign, _ = sale(7, START, 900, site=cls.foreign, parent=first.order)
        sale(7, START + 2 * DAY, 40)
        sale(8, START, 10, currency="USD")
        sale(9, START, 500, payment="FAILED")
        payment = fixture(Payment, order=first.order)
        for status in ("PROCESSED", "PENDING", "UNKNOWN"):
            refund = fixture(Refund, payment=payment, currency="INR", status=status,
                             processed_at=START + DAY, source_type="RETURN")
            for sub in (first, split, foreign):
                fixture(RefundAllocation, refund=refund, suborder=sub, amount=5)
        reason = fixture(ReturnReason, code="DAMAGED")
        request = fixture(ReturnRequest, suborder=first, requested_at=START + DAY,
                          status="PARTIALLY_ACCEPTED", approved_at=START + DAY, reason=reason)
        item = fixture(ReturnItem, order_item=line, request=request, requested_quantity=2)
        fixture(ReturnInspection, item=item, inspected_at=START + 2 * DAY,
                received_quantity=2, accepted_quantity=1, rejected_quantity=1)

    def setUp(self):
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(self.owner)))

    def read(self, route, **filters):
        params = {} if route == "inventory" else self.custom
        response = self.api.get(self.base + route + "/", {**params, **filters})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertNotIn(b"customer_id", response.content)
        return response.json()

    def test_summary(self):
        data = self.read("summary")
        self.assertFalse(data["conversion"]["available"])
        self.assertIsNone(data["conversion"]["conversion_rate"])
        current = data["current"]
        self.assertEqual(current["qualifying_orders"], 3)
        self.assertEqual(current["products_sold"], 8)
        self.assertEqual(current["customers"], 2)
        for key in ("new_customers", "returning_customers", "repeat_customers"):
            self.assertEqual(current[key], 1)
        inr, usd = current["sales"]
        self.assertEqual((inr["gross_sales"], usd["gross_sales"]), ("200.00", "10.00"))
        self.assertEqual(inr["refunded_amount"], "10.00")
        self.assertEqual(inr["average_order_value"], "100.00")
        prior, new = data["comparison"]["gross_sales"]
        self.assertEqual(prior["percentage"], "300.00")
        self.assertEqual(new["direction"], "new")
        self.assertIsNone(new["percentage"])
        orders = self.read("orders")
        self.assertEqual(orders["suborders"], 5)
        self.assertEqual(orders["delivery"], {"samples": 4, "average_seconds": 86400.0})
        self.assertEqual(self.read("customers", warehouse_id=self.second.pk)["current"]["new_customers"], 0)

    def test_series(self):
        points = self.read("sales", currency="INR")["points"]
        self.assertEqual([p["gross_sales"] for p in points], ["160.00", "0.00", "40.00"])
        self.assertEqual(points[1]["refunded_amount"], "0.00")
        self.assertEqual(points[0]["orders"], 1)
        for interval in ("weekly", "monthly", "yearly"):
            self.assertEqual(len(self.read("sales", interval=interval)["points"]), 2)
        now = datetime(2026, 6, 3, 12, tzinfo=TZ)
        current, previous = windows({"period": "this_week"}, now)
        self.assertEqual(previous[0], current[0] - 7 * DAY)
        self.assertEqual(previous[1], now - 7 * DAY)

    def test_rank_and_returns(self):
        report = self.read("top-products", ordering="-gross_sales", page_size=1)
        self.assertEqual(report["count"], 3)
        top = report["results"][0]
        self.assertEqual(top["gross_sales"], "140.00")
        self.assertEqual(top["returned_quantity"], 1)
        self.assertEqual(top["return_rate"], "25.00")
        variant = self.read("top-products", group_by="variant", product_id=self.offer.product_id)
        self.assertEqual(variant["results"][0]["seller_sku"], "CUP")
        with override_settings(MARKETPLACE_RETURNS_ENABLED=False):
            self.assertEqual(self.api.get(self.base + "returns/").status_code, 404)
        with override_settings(MARKETPLACE_RETURNS_ENABLED=True):
            result = self.read("returns")
        self.assertEqual(result["cohort"]["return_rate"], "12.50")
        self.assertEqual(result["inspections"]["partially_accepted_quantity"], 1)
        self.assertEqual(result["refunds"], [{"currency": "INR", "refund_count": 1, "refunded_amount": "10.00"}])

    def test_inventory(self):
        data = self.read("inventory")
        self.assertEqual(data["active_offers"], 1)
        self.assertEqual(data["available_quantity"], 5)
        self.assertEqual(data["low_stock_offers"], 1)
        self.assertEqual(data["out_of_stock_offers"], 1)
        self.assertEqual(Inventory.objects.get(offer=self.offer).reserved_quantity, 8)

    def test_access(self):
        url = self.base + "summary/"
        self.assertEqual(APIClient().get(url).status_code, 401)
        self.assertEqual(self.api.get(url, {"warehouse_id": self.foreign.pk}).status_code, 404)
        for query in ("vendor_id=x", "currency=XYZ", "warehouse_id=x", "period=bad",
                      "period=custom&date_from=2026-06-03&date_to=2026-06-01",
                      "period=custom&date_from=2022-01-01&date_to=2026-01-01"):
            self.assertEqual(self.api.get(url + "?" + query).status_code, 400)
        for method in ("post", "put", "patch", "delete"):
            self.assertEqual(getattr(self.api, method)(url).status_code, 405)
        with override_settings(MARKETPLACE_ORDERS_ENABLED=False):
            self.assertEqual(self.api.get(url).status_code, 404)
        QuerySet(VendorMembership).update(role="STAFF")
        self.assertEqual(self.api.get(url).status_code, 403)
