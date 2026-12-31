"""Focused PostgreSQL review API checks with synthetic purchase evidence."""
from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, connection, transaction
from django.db.models import QuerySet
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from catalog.models import VendorOffer
from shipping.models import Shipment, ShipmentEvent, ShipmentItem
from vendors.models import Vendor, VendorMembership
from .models import Order, OrderItem, VendorSubOrder
from .return_models import ReturnItem
from .review_models import ProductReview, ReviewModerationHistory, ReviewReplyHistory
from .tests_vendor_customers import fixture


@skipUnless(connection.vendor == "postgresql", "Marketplace evidence guards require PostgreSQL")
@override_settings(MARKETPLACE_REVIEWS_ENABLED=True, MARKETPLACE_REVIEW_WINDOW_DAYS=30,
                   MARKETPLACE_REVIEW_MODERATION_ENABLED=True, MARKETPLACE_REVIEW_REPEAT_PURCHASES=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
# Review Tests
class ReviewTests(TestCase):
    base = "/api/v1/vendor/reviews/"
    submit = "/api/v1/catalog/marketplace/reviews/"
    mine = "/api/v1/catalog/marketplace/my-reviews/"
    eligible = "/api/v1/orders/marketplace/reviewable-items/"

    @classmethod
    def setUpTestData(cls):
        # Isolate the fixtures from live checkout constraints. Copy the migrated review
        # tables with their indexes/checks and install the same guard in the temporary schema.
        migration = import_module("orders.migrations.0007_marketplace_product_reviews")
        with connection.cursor() as cursor:
            for model in (User, Role, RolePermission, Permission, UserRoleAssignment,
                          Vendor, VendorMembership, Order, VendorSubOrder, OrderItem,
                          VendorOffer, Shipment, ShipmentEvent, ShipmentItem, ReturnItem):
                cols = ", ".join(f'"{f.column}" {f.db_type(connection)}' for f in model._meta.local_fields)
                cursor.execute(f'CREATE TEMP TABLE "{model._meta.db_table}" ({cols}) ON COMMIT DROP')
            cursor.execute(migration.GUARDS.replace("public.", "pg_temp."))
            for table in migration.TABLES:
                cursor.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL) ON COMMIT DROP")
                cursor.execute(f"CREATE TRIGGER review_evidence BEFORE INSERT OR UPDATE OR DELETE ON pg_temp.{table} "
                               "FOR EACH ROW EXECUTE FUNCTION pg_temp.review_guard()")
        cls.customer, cls.owner, cls.staff, cls.other, cls.admin = [
            fixture(User, id=i, email=f"user{i}@example.invalid", is_active=True, status="active")
            for i in range(1, 6)]
        cls.vendor = fixture(Vendor, status="ACTIVE")
        role = fixture(Role, code="test_moderator", is_active=True)
        for actor in (cls.admin, cls.customer, cls.owner):
            fixture(UserRoleAssignment, user=actor, role=role)
        for code in ("reviews.admin.view", "reviews.admin.moderate"):
            permission = fixture(Permission, code=code, is_active=True)
            fixture(RolePermission, role=role, permission=permission)
        cls.foreign = fixture(Vendor, status="ACTIVE")
        fixture(VendorMembership, user=cls.owner, vendor=cls.vendor, role="OWNER")
        fixture(VendorMembership, user=cls.staff, vendor=cls.vendor, role="STAFF")
        fixture(VendorMembership, user=cls.other, vendor=cls.foreign, role="OWNER")
        cls.offer = fixture(VendorOffer, vendor=cls.vendor, product_id=uuid4(), seller_sku="CUP-BLUE")
        order = fixture(Order, customer=cls.customer, order_scope="MARKETPLACE", payment_status="PAID")
        day = timezone.now() - timedelta(days=1)
        sub = fixture(VendorSubOrder, vendor=cls.vendor, order=order, status="DELIVERED",
                      confirmed_at=day - timedelta(days=1), delivered_at=day)
        cls.item = fixture(OrderItem, order=order, suborder=sub, product_id=cls.offer.product_id,
                           product_name="Sample cup", seller_sku="CUP-BLUE", offer=cls.offer, quantity=2)
        shipment = fixture(Shipment, suborder=sub, status="DELIVERED", delivered_at=day)
        fixture(ShipmentItem, shipment=shipment, order_item=cls.item, quantity=2)
        fixture(ShipmentEvent, shipment=shipment, event_source="CARRIER_API", new_status="DELIVERED",
                carrier_verified=True, occurred_at=day)

    def setUp(self):
        self.api = APIClient()
        self.data = dict(order_item_id=str(self.item.pk), rating=4, title="Nice cup", content="Good fit.")

    def call(self, user, url, body=None, code=200, method=None):
        self.api.credentials(HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(user)))
        if body is None:
            response = self.api.get(url)
        else:
            response = getattr(self.api, method or "post")(url, body, format="json")
        self.assertEqual(response.status_code, code, response.content)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        return response.json()

    def create(self):
        row = self.call(self.customer, self.submit, self.data, 201)
        self.assertEqual(row["status"], "PENDING")
        self.detail = self.base + row["id"] + "/"
        self.decision = "/api/v1/admin/reviews/" + row["id"] + "/"
        self.review_id = row["id"]

    def moderate(self, action, actor=None, code=200):
        return self.call(actor or self.admin, self.decision + action + "/", {"reason": "Manual check"}, code)

    def test_purchase(self):
        self.assertEqual(self.call(self.customer, self.eligible)["count"], 1)
        self.call(self.admin, self.submit, self.data, 404)
        for fields in ({"rating": 0}, {"rating": 6}, {"rating": 1.5}, {"verified_purchase": True},
                       {"status": "PUBLISHED"}, {"content": " "}, {"title": "<script>"}):
            self.call(self.customer, self.submit, self.data | fields, 400)
        self.create()
        self.assertEqual(self.call(self.customer, self.eligible)["count"], 0)
        self.call(self.customer, self.submit, self.data, 409)
        self.call(self.admin, self.mine + self.review_id + "/", code=404)
        self.assertEqual(self.call(self.customer, self.mine)["count"], 1)
        self.call(self.customer, self.mine + self.review_id + "/", {}, 405, "patch")

    def test_evidence(self):
        with override_settings(MARKETPLACE_REVIEW_WINDOW_DAYS=0):
            self.call(self.customer, self.submit, self.data, 409)
        QuerySet(ShipmentEvent).update(carrier_verified=False)
        self.call(self.customer, self.submit, self.data, 409)
        with self.assertRaises(IntegrityError), transaction.atomic():
            fixture(ProductReview, **self.data)
        QuerySet(ShipmentEvent).update(carrier_verified=True)
        QuerySet(ShipmentItem).update(quantity=1)
        self.call(self.customer, self.submit, self.data, 409)
        QuerySet(ShipmentItem).update(quantity=2)
        QuerySet(Order).update(payment_status="REFUNDED")
        self.call(self.customer, self.submit, self.data, 409)
        QuerySet(Order).update(payment_status="PAID")
        fixture(ReturnItem, order_item=self.item)
        self.call(self.customer, self.submit, self.data, 409)

    def test_seller(self):
        self.create()
        self.assertIsNone(self.call(self.owner, self.base + "summary/")["average_rating"])
        self.call(self.owner, self.detail, code=404)
        self.moderate("approve")
        self.call(self.staff, self.base, code=403)
        self.call(self.other, self.detail, code=404)
        self.call(self.other, self.detail + "reply/", {"reply": "test"}, 404)
        row = self.call(self.owner, self.detail)
        self.assertFalse(set(row) & {"order_item_id", "order_id", "status", "customer_id", "phone", "email"})
        self.assertEqual(row["allowed_actions"], ["reply"])
        self.assertEqual(self.call(self.owner, self.base + "?search=cup&rating=4&has_reply=false")["count"], 1)
        reply = self.detail + "reply/"
        for bad in ({"rating": 1}, {"reply": "  "}, {"reply": "<b>Hi</b>"}, {"reply": "a", "vendor_id": "x"}):
            self.call(self.owner, reply, bad, 400)
        self.call(self.owner, self.detail, {"rating": 1}, 405, "patch")
        self.call(self.owner, reply, {"reply": " Thank you. "}, 201)
        self.call(self.owner, reply, {"reply": "Duplicate"}, 409)
        edited = self.call(self.owner, reply, {"reply": "Thank you for your feedback."}, method="patch")
        self.assertEqual(edited["allowed_actions"], ["edit_reply"])
        self.assertEqual(ReviewReplyHistory.objects.get(version=1).reply, "Thank you.")
        summary = self.call(self.owner, self.base + "summary/")
        self.assertEqual((summary["average_rating"], summary["reply_rate"]), ("4.00", "100.00"))
        self.assertEqual(summary["distribution"][1]["count"], 1)
        self.assertEqual(summary["total_reviews"], 1)
        self.moderate("hide")
        self.assertEqual(self.call(self.owner, self.base)["count"], 0)
        self.call(self.owner, reply, {"reply": "test"}, 404, "patch")
        self.moderate("restore")
        self.assertEqual(self.call(self.owner, self.base)["count"], 1)
        for model in (ProductReview, ReviewReplyHistory, ReviewModerationHistory):
            with self.assertRaises(IntegrityError), transaction.atomic():
                model.objects.update(updated_at=timezone.now())
        QuerySet(Vendor).filter(pk=self.vendor.pk).update(status="SUSPENDED")
        self.call(self.owner, reply, {"reply": "test"}, 403, "patch")

    def test_moderation_and_flags(self):
        self.assertEqual(APIClient().get(self.base).status_code, 401)
        with override_settings(MARKETPLACE_REVIEWS_ENABLED=False):
            self.call(self.owner, self.base, code=404)
        self.create()
        self.moderate("approve", self.owner, 403)
        self.moderate("approve", self.customer, 404)
        with override_settings(MARKETPLACE_REVIEW_MODERATION_ENABLED=False):
            self.moderate("approve", code=403)
        self.moderate("reject")
        self.moderate("restore", code=409)
        self.assertEqual(self.call(self.owner, self.base + "summary/")["total_reviews"], 0)

    @override_settings(MARKETPLACE_PUBLIC_CATALOG_ENABLED=True)
    def test_public(self):
        self.create()
        prefix = f"/api/v1/catalog/marketplace/products/{self.offer.product_id}/"
        catalog = SimpleNamespace(offers=[SimpleNamespace(offer_id=self.offer.pk)])
        with patch("orders.review_services.get_customer_product_detail", return_value=catalog):
            self.assertEqual(self.api.get(prefix + "reviews/?currency=INR").json()["count"], 0)
            self.moderate("approve")
            self.assertEqual(self.api.get(prefix + "rating-summary/?currency=INR").json()["total_reviews"], 1)
            catalog.offers = []
            self.assertEqual(self.api.get(prefix + "reviews/?currency=INR").json()["count"], 0)
