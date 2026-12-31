"""Deferred API coverage for the store-wide Orders endpoints."""
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core.cache.backends.locmem import LocMemCache
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.tokens import AccessToken

from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from inventory.models import StockMovement, StockReservation
from .tests import Fixtures


# Admin Orders API
class AdminOrdersAPI(Fixtures, APITestCase):
    root = "/api/v1/orders/admin/"

    def setUp(self):
        super().setUp()
        throttle = patch.object(SimpleRateThrottle, "cache", LocMemCache(str(uuid4()), {}))
        throttle.start()
        self.addCleanup(throttle.stop)
        self.actor.is_superuser = False
        self.actor.is_staff = True
        self.actor.save()
        self.role = Role.objects.create(name="Order operator", code="test_order_operator")
        self.assignment = UserRoleAssignment.objects.create(user=self.actor, role=self.role)
        self.order = self.place(customer_note="Doorbell")
        self.url = f"{self.root}{self.order.pk}/"
        self.login_as(self.actor)

    def login_as(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")

    def grant(self, action):
        permission, _ = Permission.objects.get_or_create(
            code=f"orders.order.{action}", defaults=dict(name=action, module="orders", action=action),
        )
        RolePermission.objects.create(role=self.role, permission=permission)

    def command(self, action, **kwargs):
        return self.client.post(f"{self.url}{action}/", kwargs, format="json")

    def test_staff_flag_and_order_ownership_do_not_grant_access(self):
        self.assertEqual(self.client.get(self.root).status_code, 403)
        self.login_as(self.customer)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.command("cancel", reason="Owner").status_code, 403)
        self.client.credentials()
        self.assertEqual(self.client.get(self.root).status_code, 401)
        self.assertEqual(self.command("confirm").status_code, 401)

    def test_inactive_assignment_and_locked_user(self):
        self.grant("view")
        self.assignment.expires_at = timezone.now() - timedelta(minutes=1)
        self.assignment.save()
        self.assertEqual(self.client.get(self.root).status_code, 403)
        self.assignment.expires_at = None
        self.assignment.save()
        self.actor.locked_until = timezone.now() + timedelta(minutes=10)
        self.actor.save()
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_read_only_filters_pagination_and_customer_isolation(self):
        self.grant("view")
        result = self.client.get(self.root, {"customer_id": self.customer.pk, "status": "PENDING",
                                           "payment_method": "COD", "page_size": 1})
        self.assertEqual(result.data["count"], 1)
        self.assertEqual(result.data["results"][0]["customer_email"], self.customer.email)
        self.assertEqual(self.client.get(self.root, {"customer_id": self.actor.pk}).data["count"], 0)
        self.assertEqual(self.client.get(self.root, {"ordering": "customer__password"}).status_code, 400)
        self.assertEqual(self.client.get("/api/v1/orders/").data["count"], 0)
        detail = self.client.get(self.url)
        self.assertEqual(detail.data["customer_note"], "Doorbell")
        self.assertEqual(detail.data["items"][0]["product_sku"], self.simple_product.sku)
        self.assertNotIn("request_fingerprint", detail.data)
        self.assertEqual(self.client.get(f"{self.root}{uuid4()}/").status_code, 404)
        self.assertEqual(self.command("confirm").status_code, 403)
        self.assertEqual(self.command("cancel", reason="Denied").status_code, 403)
        self.assertEqual(self.client.patch(self.url, {"status": "PAID"}).status_code, 405)
        self.assertEqual(self.client.delete(self.url).status_code, 405)

    def test_fulfillment_and_history(self):
        self.grant("update")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.command("pack").status_code, 409)
        self.assertEqual(self.command("confirm", payment_status="PAID").status_code, 400)
        self.assertEqual(self.command("cancel", reason="Denied").status_code, 403)
        for action, target in (("confirm", "CONFIRMED"), ("process", "PROCESSING"),
                               ("pack", "PACKED"), ("ship", "SHIPPED"), ("deliver", "DELIVERED")):
            response = self.command(action)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data["status"], target)
            self.assertEqual(response.data["payment_status"], "UNPAID")
            self.assertNotIn("shipping_address", response.data)
        self.assertEqual(self.command("deliver").status_code, 409)
        self.assertEqual(StockMovement.objects.count(), 1)
        self.grant("view")
        events = self.client.get(self.url + "history/").data
        self.assertEqual(len(events), 6)
        self.assertEqual(events[-1]["changed_by_id"], self.actor.pk)
        self.login_as(self.customer)
        public = self.client.get(f"/api/v1/orders/{self.order.pk}/history/").data
        self.assertNotIn("changed_by_id", public[-1])
        self.assertNotIn("reason", public[-1])

    def test_pending_release_and_duplicate_cancellation(self):
        self.grant("cancel")
        self.assertEqual(self.command("confirm").status_code, 403)
        self.assertEqual(self.command("cancel").status_code, 400)
        self.assertEqual(self.command("cancel", reason="Stop", refund=True).status_code, 400)
        self.assertEqual(self.command("cancel", reason="Stop").status_code, 200)
        self.assertEqual(self.command("cancel", reason="Stop").status_code, 409)
        self.assertEqual(StockReservation.objects.get().status, StockReservation.Status.RELEASED)
        self.assertEqual(self.order.status_history.count(), 2)

    def test_confirmed_cod_restored_once(self):
        self.grant("update")
        self.grant("cancel")
        self.assertEqual(self.command("confirm").status_code, 200)
        self.assertEqual(self.command("cancel", reason="Stop").status_code, 200)
        self.assertEqual(self.command("cancel", reason="Stop").status_code, 409)
        self.simple_inventory.refresh_from_db()
        self.assertEqual(self.simple_inventory.quantity, 10)
        self.assertEqual(StockMovement.objects.filter(reference_type="order_cancel").count(), 1)
