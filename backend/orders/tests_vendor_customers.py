"""Read-side PostgreSQL tests. Temporary projections avoid writing real checkout or payment records."""
from datetime import datetime, timezone
from unittest import skipUnless
from uuid import uuid4

from django.db import connection
from django.db.models import QuerySet
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from payments.models import Payment, Refund, RefundAllocation
from shipping.models import Shipment, ShipmentItem
from vendors.models import Vendor, VendorMembership
from .models import Order, OrderItem, VendorSubOrder
from .return_models import ReturnInspection, ReturnItem, ReturnRequest


def fixture(model, **fields):
    obj = model(**fields)
    QuerySet(model).bulk_create([obj])
    return obj


@skipUnless(connection.vendor == "postgresql", "PostgreSQL purchase projections")
@override_settings(MARKETPLACE_PUBLIC_CATALOG_ENABLED=True, MARKETPLACE_CART_ENABLED=True,
                   MARKETPLACE_CHECKOUT_ENABLED=True, MARKETPLACE_ORDERS_ENABLED=True,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
# Customer Read Tests
class CustomerReadTests(TestCase):
    base = "/api/v1/vendor/customers/"

    @classmethod
    def setUpTestData(cls):
        # Only the model columns are needed for the read API. PostgreSQL shadows
        # the original tables for this connection until TestCase rolls back.
        with connection.cursor() as cursor:
            for model in (User, Vendor, VendorMembership, Order, VendorSubOrder, OrderItem,
                          Payment, Refund, RefundAllocation, ReturnRequest, ReturnItem,
                          ReturnInspection, Shipment, ShipmentItem):
                cols = ", ".join(f'"{f.column}" {f.db_type(connection)}' for f in model._meta.local_fields)
                cursor.execute(f'CREATE TEMP TABLE "{model._meta.db_table}" ({cols}) ON COMMIT DROP')
        cls.owner = fixture(User, id=1, is_active=True, status="active", email="private@example.invalid")
        cls.vendor = fixture(Vendor, status="ACTIVE")
        cls.other = fixture(Vendor, status="ACTIVE")
        fixture(VendorMembership, user=cls.owner, vendor=cls.vendor, role="OWNER")
        cls.first = cls.purchase(71, "P-001", 1)
        cls.split = fixture(VendorSubOrder, order=cls.first.order, vendor=cls.vendor,
                            status="CONFIRMED", confirmed_at=cls.first.confirmed_at,
                            currency="INR", grand_total=50, suborder_number="SECOND-WAREHOUSE")
        cls.foreign = fixture(VendorSubOrder, order=cls.first.order, vendor=cls.other,
                              status="CONFIRMED", confirmed_at=cls.first.confirmed_at,
                              currency="INR", grand_total=999, suborder_number="FOREIGN")
        cls.usd = cls.purchase(71, "P-002", 2, currency="USD", payment="REFUNDED")
        cls.single = cls.purchase(72, "P-003", 3)
        cls.purchase(71, "P-004", 4, status="CANCELLED", payment="UNPAID")
        cls.purchase(73, "P-005", 5, payment="FAILED")
        cls.purchase(74, "P-006", 6, payment="PENDING")
        cls.purchase(75, "P-007", 7, scope="LEGACY")
        cls.purchase(76, "P-008", 8, status="EXPIRED")
        cls.purchase(77, "P-009", 9, status="CANCELLED")
        cls.purchase(78, "P-010", 10, status="PENDING")
        ledger = fixture(Payment, order=cls.first.order)
        for status in ("PENDING", "PROCESSED"):
            refund = fixture(Refund, payment=ledger, status=status, source_type="RETURN", currency="INR")
            fixture(RefundAllocation, refund=refund, suborder=cls.first, amount=10)
            fixture(RefundAllocation, refund=refund, suborder=cls.foreign, amount=35)
        line = OrderItem.objects.filter(suborder=cls.first).first()
        request = fixture(ReturnRequest, suborder=cls.first)
        item = fixture(ReturnItem, request=request, order_item=line)
        fixture(ReturnInspection, item=item, accepted_quantity=1)
        shipment = fixture(Shipment, suborder=cls.first, status="DELIVERED")
        fixture(ShipmentItem, shipment=shipment, order_item=line, quantity=1)

    @classmethod
    def purchase(cls, buyer, number, day, *, status="CONFIRMED", payment="PAID", currency="INR",
                 scope="MARKETPLACE"):
        date = datetime(2026, 6, day, tzinfo=timezone.utc)
        order = fixture(Order, customer_id=buyer, order_number=number, placed_at=date, order_scope=scope,
                        payment_status=payment, customer_email="secret@example.invalid", grand_total=9999)
        sub = fixture(VendorSubOrder, order=order, vendor=cls.vendor, confirmed_at=date, status=status,
                      currency=currency, grand_total=100, suborder_number="SUB-" + number)
        for qty in (1, 2):
            fixture(OrderItem, order=order, suborder=sub, quantity=qty)
        return sub

    def setUp(self):
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(self.owner)))
        self.anchor = min(self.first.pk, self.split.pk)
        self.detail = self.base + str(self.anchor) + "/"

    def read(self, path, **params):
        response = self.api.get(path, params)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        for forbidden in (b"email", b"phone", b"address", b"vendor_id", b"FOREIGN", b"9999.00", b"account"):
            self.assertNotIn(forbidden, response.content)
        return response.json()

    def test_purchases(self):
        self.assertEqual(self.read(self.base)["count"], 2)
        result = self.read(self.base, repeat_customer="true", search="SECOND-WAREHOUSE")
        self.assertEqual(result["count"], 1)
        row = result["results"][0]
        self.assertEqual(row["total_orders"], 2)
        self.assertEqual(row["total_quantity"], 6)
        self.assertEqual(row["purchase_totals"], [
            {"currency": "INR", "gross_amount": "150.00", "refunded_amount": "10.00"},
            {"currency": "USD", "gross_amount": "100.00", "refunded_amount": "0.00"},
        ])
        self.assertEqual(self.read(self.base, search=row["display_name"])["results"], [row])
        self.assertEqual(self.read(self.base, search="P-002", min_orders=2)["results"], [row])
        self.assertEqual(self.read(self.base, date_to="2026-06-02")["results"], [row])
        self.assertEqual(self.read(self.base, page=2, page_size=1)["results"], [row])
        self.assertEqual(self.read(self.base, search="FOREIGN")["count"], 0)

    def test_history(self):
        detail = self.read(self.detail)
        self.assertEqual(detail["cancelled_orders"], 1)
        self.assertEqual(detail["returned_quantity"], 1)
        history = self.read(self.detail + "orders/")
        self.assertEqual(history["count"], 4)
        self.assertEqual(history["results"], detail["recent_orders"])
        row = self.read(self.detail + "orders/", search="SUB-P-001", payment_status="PAID")["results"][0]
        self.assertEqual(row["total_quantity"], 3)
        self.assertEqual(row["fulfillment"]["delivered_qty"], 1)
        self.assertEqual(row["returned_quantity"], 1)
        self.assertEqual(self.read(self.detail + "orders/", status="CANCELLED")["count"], 1)

    def test_scope(self):
        for key in (uuid4(), self.foreign.pk, self.usd.pk):
            for suffix in ("/", "/orders/"):
                self.assertEqual(self.api.get(self.base + str(key) + suffix).status_code, 404)
        QuerySet(VendorMembership).update(vendor=self.other)
        self.assertEqual(self.api.get(self.detail).status_code, 404)
        self.assertEqual(self.read(self.base)["results"][0]["customer_id"], str(self.foreign.pk))

    def test_access(self):
        self.assertEqual(APIClient().get(self.base).status_code, 401)
        with override_settings(MARKETPLACE_ORDERS_ENABLED=False):
            self.assertEqual(self.api.get(self.base).status_code, 404)
        for path in (self.base, self.detail, self.detail + "orders/"):
            for method in ("post", "put", "patch", "delete"):
                self.assertEqual(getattr(self.api, method)(path).status_code, 405)
        QuerySet(Vendor).filter(pk=self.vendor.pk).update(status="SUSPENDED")
        self.assertEqual(self.api.get(self.base).status_code, 403)
        QuerySet(VendorMembership).update(role="STAFF", vendor=self.other)
        self.assertEqual(self.api.get(self.base).status_code, 403)

    def test_validation(self):
        for query in ("vendor_id=xyz", "page=0", "page_size=51", "min_orders=-1", "ordering=email",
                      "date_from=2026-02-30", "date_from=2026-04-01&date_to=2026-03-01",
                      "min_orders=3&max_orders=2", "repeat_customer=x", "page=1&page=2"):
            self.assertEqual(self.api.get(self.base + "?" + query).status_code, 400)

