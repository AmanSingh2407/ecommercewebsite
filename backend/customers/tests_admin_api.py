"""Targeted PostgreSQL API and concurrency tests for FE-1B Admin Customer Management."""

from __future__ import annotations

import json
import threading
from datetime import timedelta
from decimal import Decimal

from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db import close_old_connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import User
from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from customers.admin_services import (
    AUDIT_MODULE,
    PERM_CUSTOMER_MANAGE,
    PERM_CUSTOMER_VIEW,
)
from orders.models import Order, OrderScope, OrderStatus, PaymentMethod, PaymentStatus
from payments.models import GatewayOrderState, Payment, PaymentStatus as GatewayPaymentStatus
from vendors.models import MembershipRole, Vendor, VendorMembership

PASSWORD = "TestPassword!234"
BASE_URL = "/api/v1/admin/customers/"
PROFILE_URL = "/api/v1/accounts/profile/"
LOGIN_URL = "/api/v1/accounts/login/"


def _make_role_with_perms(code: str, perm_codes: list[str]) -> Role:
    role, _ = Role.objects.get_or_create(
        code=code,
        defaults={"name": code.replace("_", " ").title(), "is_system_role": False, "is_active": True},
    )
    for perm_code in perm_codes:
        module, action = perm_code.split(".", 1)
        perm, _ = Permission.objects.get_or_create(
            code=perm_code,
            defaults={"name": perm_code, "module": module, "action": action, "is_active": True},
        )
        RolePermission.objects.get_or_create(role=role, permission=perm)
    return role


def _assign_role(user: User, role: Role, *, is_active: bool = True, expires_at=None) -> UserRoleAssignment:
    return UserRoleAssignment.objects.create(
        user=user,
        role=role,
        is_active=is_active,
        expires_at=expires_at,
    )


def _auth_client(user: User) -> tuple[APIClient, str, str]:
    refresh = RefreshToken.for_user(user)
    access = str(refresh.access_token)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return client, access, str(refresh)


def _make_user(email: str, *, first_name="Asha", last_name="Verma", phone="+919876543210", **extra) -> User:
    return User.objects.create_user(
        email=email,
        password=PASSWORD,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        email_verified=True,
        **extra,
    )


def _make_vendor_membership(user: User, slug: str, *, role=MembershipRole.OWNER, revoked=False):
    vendor = Vendor.objects.create(
        store_name=f"Store {slug}",
        slug=slug,
        commission_rate=Decimal("10.00"),
    )
    membership = VendorMembership.objects.create(
        vendor=vendor,
        user=user,
        role=role,
    )
    if revoked:
        membership.revoked_at = timezone.now() + timedelta(seconds=1)
        membership.save(update_fields=["revoked_at", "updated_at"])
    return membership


def _make_order_and_payment(
    customer: User,
    *,
    key: str,
    currency: str,
    amount: Decimal,
    order_status: str = OrderStatus.DELIVERED,
    order_payment_status: str = PaymentStatus.PAID,
    payment_status: str | None = GatewayPaymentStatus.CAPTURED,
    refunded_amount: Decimal = Decimal("0.00"),
):
    order = Order.objects.create(
        order_scope=OrderScope.LEGACY,
        customer=customer,
        customer_email=customer.email,
        idempotency_key=key,
        request_fingerprint="a" * 64,
        status=order_status,
        payment_status=PaymentStatus.UNPAID,
        payment_method=PaymentMethod.COD,
        currency=currency,
        mrp_total=amount,
        subtotal=amount,
        grand_total=amount,
        shipping_method_code="STD",
        shipping_method_name="Standard",
        estimated_min_days=2,
        estimated_max_days=5,
    )
    if order_payment_status != PaymentStatus.UNPAID:
        Order.objects.filter(pk=order.pk).update(payment_status=order_payment_status)
        order.payment_status = order_payment_status
    payment = None
    if payment_status is not None:
        captured = amount if payment_status in (
            GatewayPaymentStatus.CAPTURED,
            GatewayPaymentStatus.PARTIALLY_REFUNDED,
            GatewayPaymentStatus.REFUNDED,
        ) else Decimal("0.00")
        payment = Payment(
            order=order,
            method=PaymentMethod.COD,
            gateway_order_state=GatewayOrderState.NOT_REQUIRED,
            status=payment_status,
            currency=currency,
            amount=amount,
            amount_minor=int(amount * 100),
            captured_amount=captured,
            refunded_amount=refunded_amount,
            captured_at=timezone.now() if captured > 0 else None,
        )
        payment._save_financial_state()
    return order, payment


# Admin Customer API Tests
class AdminCustomerAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.view_role = _make_role_with_perms("cust_viewer", [PERM_CUSTOMER_VIEW])
        cls.manage_role = _make_role_with_perms(
            "cust_manager", [PERM_CUSTOMER_VIEW, PERM_CUSTOMER_MANAGE]
        )
        cls.customer_role = _make_role_with_perms("customer", ["catalog.product.view"])

        cls.admin_viewer = _make_user("viewer@admin.test", first_name="View", last_name="Admin")
        _assign_role(cls.admin_viewer, cls.view_role)

        cls.admin_manager = _make_user("manager@admin.test", first_name="Manage", last_name="Admin")
        _assign_role(cls.admin_manager, cls.manage_role)

        cls.superuser = User.objects.create_superuser("root@admin.test", PASSWORD, first_name="Root")
        cls.staff_user = _make_user("staff@admin.test", first_name="Staff", is_staff=True)
        cls.vendor_user = _make_user("owner@vendor.test", first_name="VendorOwner")
        vendor_one = _make_vendor_membership(cls.vendor_user, "vendor-one").vendor

        cls.vendor_admin = _make_user("vendadmin@vendor.test", first_name="VendorAdmin")
        _assign_role(cls.vendor_admin, cls.manage_role)
        _make_vendor_membership(cls.vendor_admin, "vendor-two")

        cls.revoked_vendor_customer = _make_user(
            "exvendor@cust.test", first_name="Former", last_name="Seller", phone="+919000000009"
        )
        revoked_staff = VendorMembership.objects.create(
            vendor=vendor_one,
            user=cls.revoked_vendor_customer,
            role=MembershipRole.STAFF,
        )
        revoked_staff.revoked_at = timezone.now() + timedelta(seconds=1)
        revoked_staff.save(update_fields=["revoked_at", "updated_at"])

        cls.c_active = _make_user(
            "asha.verma@cust.test", first_name="Asha", last_name="Verma", phone="+919111111111"
        )
        _assign_role(cls.c_active, cls.customer_role)

        cls.c_blocked = _make_user(
            "bharat.rao@cust.test",
            first_name="Bharat",
            last_name="Rao",
            phone="+919222222222",
            status=User.AccountStatus.BLOCKED,
        )
        cls.c_suspended = _make_user(
            "charu.nair@cust.test",
            first_name="Charu",
            last_name="Nair",
            phone="+919333333333",
            status=User.AccountStatus.SUSPENDED,
        )
        cls.c_inactive = _make_user(
            "deep.sen@cust.test",
            first_name="Deep",
            last_name="Sen",
            phone="+919444444444",
            status=User.AccountStatus.INACTIVE,
        )
        cls.c_deleted = _make_user(
            "ekta.das@cust.test",
            first_name="Ekta",
            last_name="Das",
            phone="+919555555555",
            status=User.AccountStatus.DELETED,
        )

        old_ts = timezone.now() - timedelta(days=45)
        User.objects.filter(pk=cls.c_deleted.pk).update(created_at=old_ts)

        # Orders & payments for c_active across two currencies (must never be summed together).
        cls.inr_order, cls.inr_payment = _make_order_and_payment(
            cls.c_active,
            key="k-inr-1",
            currency="INR",
            amount=Decimal("500.00"),
            order_status=OrderStatus.DELIVERED,
            order_payment_status=PaymentStatus.PARTIALLY_REFUNDED,
            payment_status=GatewayPaymentStatus.PARTIALLY_REFUNDED,
            refunded_amount=Decimal("100.00"),
        )
        _make_order_and_payment(
            cls.c_active,
            key="k-inr-unpaid",
            currency="INR",
            amount=Decimal("300.00"),
            order_status=OrderStatus.PENDING,
            order_payment_status=PaymentStatus.UNPAID,
            payment_status=GatewayPaymentStatus.PENDING,
        )
        _make_order_and_payment(
            cls.c_active,
            key="k-usd-1",
            currency="USD",
            amount=Decimal("40.00"),
            order_status=OrderStatus.CONFIRMED,
            order_payment_status=PaymentStatus.PAID,
            payment_status=GatewayPaymentStatus.CAPTURED,
        )

    def test_rbac_rejects_anonymous_customer_superuser_and_vendor_admin(self):
        anon = APIClient()
        self.assertEqual(anon.get(BASE_URL).status_code, 401)

        cust_client, _, _ = _auth_client(self.c_active)
        self.assertEqual(cust_client.get(BASE_URL).status_code, 403)
        self.assertEqual(cust_client.get(f"{BASE_URL}stats/").status_code, 403)

        super_client, _, _ = _auth_client(self.superuser)
        self.assertEqual(super_client.get(BASE_URL).status_code, 403)
        self.assertEqual(
            super_client.post(f"{BASE_URL}{self.c_active.pk}/block/", {"reason": "Attempt bypass"}, format="json").status_code,
            403,
        )

        vend_admin_client, _, _ = _auth_client(self.vendor_admin)
        self.assertEqual(vend_admin_client.get(BASE_URL).status_code, 403)

        viewer_client, _, _ = _auth_client(self.admin_viewer)
        self.assertEqual(viewer_client.get(BASE_URL).status_code, 200)
        self.assertEqual(
            viewer_client.post(f"{BASE_URL}{self.c_active.pk}/block/", {"reason": "Missing manage"}, format="json").status_code,
            403,
        )

    def test_list_excludes_staff_admin_vendor_and_supports_filters_and_pagination(self):
        client, _, _ = _auth_client(self.admin_viewer)
        resp = client.get(f"{BASE_URL}?page_size=50")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Cache-Control"], "private, no-store")
        emails = {row["email"] for row in resp.data["results"]}
        expected = {
            self.c_active.email,
            self.c_blocked.email,
            self.c_suspended.email,
            self.c_inactive.email,
            self.c_deleted.email,
            self.revoked_vendor_customer.email,
        }
        self.assertEqual(emails, expected)
        for excluded in (
            self.admin_viewer.email,
            self.admin_manager.email,
            self.superuser.email,
            self.staff_user.email,
            self.vendor_user.email,
            self.vendor_admin.email,
        ):
            self.assertNotIn(excluded, emails)

        # Full name search
        by_name = client.get(f"{BASE_URL}?search=Asha%20Verma")
        self.assertEqual(by_name.status_code, 200)
        self.assertEqual([r["email"] for r in by_name.data["results"]], [self.c_active.email])

        # Phone search
        by_phone = client.get(f"{BASE_URL}?search=9222222222")
        self.assertEqual(by_phone.status_code, 200)
        self.assertEqual([r["email"] for r in by_phone.data["results"]], [self.c_blocked.email])

        # Status filter + ordering + pagination
        blocked_resp = client.get(f"{BASE_URL}?status=blocked")
        self.assertEqual(blocked_resp.data["count"], 1)
        self.assertEqual(blocked_resp.data["results"][0]["email"], self.c_blocked.email)

        ordered = client.get(f"{BASE_URL}?ordering=-order_count&page_size=2")
        self.assertEqual(ordered.status_code, 200)
        self.assertEqual(ordered.data["results"][0]["email"], self.c_active.email)
        self.assertEqual(ordered.data["results"][0]["order_count"], 3)
        self.assertEqual(len(ordered.data["results"]), 2)

        # Date range filter excludes older deleted user
        today = timezone.localdate().isoformat()
        recent_only = client.get(f"{BASE_URL}?registered_from={today}&registered_to={today}")
        self.assertEqual(recent_only.status_code, 200)
        self.assertNotIn(self.c_deleted.email, {r["email"] for r in recent_only.data["results"]})

        # Reject unknown, repeated, and reversed date params
        self.assertEqual(client.get(f"{BASE_URL}?unknown=1").status_code, 400)
        self.assertEqual(client.get(f"{BASE_URL}?status=active&status=blocked").status_code, 400)
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.assertEqual(client.get(f"{BASE_URL}?registered_from={tomorrow}&registered_to={today}").status_code, 400)

    def test_stats_counts_and_registration_window(self):
        client, _, _ = _auth_client(self.admin_viewer)
        resp = client.get(f"{BASE_URL}stats/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["total_customers"], 6)
        self.assertEqual(resp.data["active_customers"], 2)
        self.assertEqual(resp.data["blocked_customers"], 1)
        self.assertEqual(resp.data["suspended_customers"], 1)
        self.assertEqual(resp.data["inactive_customers"], 1)
        self.assertEqual(resp.data["deleted_customers"], 1)
        # c_deleted was created 45 days ago so outside the default 30-day window.
        self.assertEqual(resp.data["new_registrations"]["count"], 5)

        past_from = (timezone.localdate() - timedelta(days=60)).isoformat()
        today = timezone.localdate().isoformat()
        wider = client.get(f"{BASE_URL}stats/?registered_from={past_from}&registered_to={today}")
        self.assertEqual(wider.status_code, 200)
        self.assertEqual(wider.data["new_registrations"]["count"], 6)

    def test_detail_currency_aggregates_and_no_sensitive_fields(self):
        client, _, _ = _auth_client(self.admin_viewer)
        resp = client.get(f"{BASE_URL}{self.c_active.pk}/")
        self.assertEqual(resp.status_code, 200)
        data = resp.data
        self.assertEqual(data["order_count"], 3)
        self.assertEqual(data["order_summary"]["DELIVERED"], 1)
        self.assertEqual(data["order_summary"]["PENDING"], 1)
        self.assertEqual(data["order_summary"]["CONFIRMED"], 1)

        agg = {row["currency"]: row for row in data["financial_aggregates"]}
        self.assertEqual(set(agg.keys()), {"INR", "USD"})
        self.assertEqual(agg["INR"]["order_count"], 2)
        self.assertEqual(agg["INR"]["captured_payment_total"], "500.00")
        self.assertEqual(agg["INR"]["refunded_total"], "100.00")
        self.assertEqual(agg["INR"]["net_paid_total"], "400.00")
        self.assertEqual(agg["USD"]["order_count"], 1)
        self.assertEqual(agg["USD"]["captured_payment_total"], "40.00")
        self.assertEqual(agg["USD"]["refunded_total"], "0.00")
        self.assertEqual(agg["USD"]["net_paid_total"], "40.00")

        forbidden_keys = {
            "password",
            "last_login_ip",
            "failed_login_attempts",
            "locked_until",
            "is_staff",
            "is_superuser",
            "otp",
            "access",
            "refresh",
        }
        self.assertTrue(forbidden_keys.isdisjoint(set(data.keys())))

        # Excluded accounts return 404 (no identity enumeration).
        for excluded_id in (self.staff_user.pk, self.superuser.pk, self.vendor_user.pk, self.admin_manager.pk):
            self.assertEqual(client.get(f"{BASE_URL}{excluded_id}/").status_code, 404)

    def test_block_revokes_tokens_blocks_access_preserves_orders_and_audits(self):
        cust_client, _, cust_refresh = _auth_client(self.c_active)
        self.assertEqual(cust_client.get(PROFILE_URL).status_code, 200)

        mgr_client, _, _ = _auth_client(self.admin_manager)

        # Validation: blank/short reason rejected
        self.assertEqual(
            mgr_client.post(f"{BASE_URL}{self.c_active.pk}/block/", {"reason": "no"}, format="json").status_code,
            400,
        )
        # Reject unknown field
        self.assertEqual(
            mgr_client.post(
                f"{BASE_URL}{self.c_active.pk}/block/",
                {"reason": "Chargeback fraud", "extra": True},
                format="json",
            ).status_code,
            400,
        )
        # Block succeeds
        reason = "Repeated fraudulent chargeback disputes."
        resp = mgr_client.post(f"{BASE_URL}{self.c_active.pk}/block/", {"reason": reason}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], User.AccountStatus.BLOCKED)
        self.assertGreaterEqual(resp.data["revoked_tokens"], 1)
        self.assertEqual(resp.data["last_status_action"]["action"], "block")
        self.assertEqual(resp.data["last_status_action"]["reason"], reason)

        # Existing access token immediately rejected
        self.assertEqual(cust_client.get(PROFILE_URL).status_code, 401)

        # Refresh token blacklisted
        tok = OutstandingToken.objects.get(token=cust_refresh)
        self.assertTrue(BlacklistedToken.objects.filter(token=tok).exists())

        # Login rejected while blocked
        login_resp = APIClient().post(
            LOGIN_URL,
            {"email": self.c_active.email, "password": PASSWORD},
            format="json",
        )
        self.assertEqual(login_resp.status_code, 400)

        # Orders & payments preserved untouched
        self.assertTrue(Order.objects.filter(pk=self.inr_order.pk).exists())
        self.assertTrue(Payment.objects.filter(pk=self.inr_payment.pk, captured_amount=Decimal("500.00")).exists())

        # Double-block, suspended-block, deleted-block, staff/vendor-block, self-block rejected
        self.assertEqual(
            mgr_client.post(f"{BASE_URL}{self.c_active.pk}/block/", {"reason": reason}, format="json").status_code,
            409,
        )
        self.assertEqual(
            mgr_client.post(f"{BASE_URL}{self.c_suspended.pk}/block/", {"reason": reason}, format="json").status_code,
            409,
        )
        self.assertEqual(
            mgr_client.post(f"{BASE_URL}{self.c_deleted.pk}/block/", {"reason": reason}, format="json").status_code,
            409,
        )
        self.assertEqual(
            mgr_client.post(f"{BASE_URL}{self.admin_manager.pk}/block/", {"reason": reason}, format="json").status_code,
            409,
        )
        self.assertEqual(
            mgr_client.post(f"{BASE_URL}{self.vendor_user.pk}/block/", {"reason": reason}, format="json").status_code,
            404,
        )
        self.assertEqual(
            mgr_client.post(f"{BASE_URL}{self.staff_user.pk}/block/", {"reason": reason}, format="json").status_code,
            404,
        )

    def test_unblock_only_allows_blocked_and_never_unblocks_suspended(self):
        mgr_client, _, _ = _auth_client(self.admin_manager)

        # Suspended must NOT be unblocked implicitly
        susp_resp = mgr_client.post(
            f"{BASE_URL}{self.c_suspended.pk}/unblock/",
            {"reason": "Trying to unblock suspended"},
            format="json",
        )
        self.assertEqual(susp_resp.status_code, 409)
        self.assertEqual(susp_resp.data["error_code"], "suspended_cannot_unblock")
        self.c_suspended.refresh_from_db()
        self.assertEqual(self.c_suspended.status, User.AccountStatus.SUSPENDED)

        # Deleted, inactive, active rejected
        for u in (self.c_deleted, self.c_inactive, self.c_active):
            r = mgr_client.post(f"{BASE_URL}{u.pk}/unblock/", {}, format="json")
            self.assertEqual(r.status_code, 409)

        # Blocked -> Active succeeds and audits
        ok_resp = mgr_client.post(
            f"{BASE_URL}{self.c_blocked.pk}/unblock/",
            {"reason": "Identity verified after dispute."},
            format="json",
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertEqual(ok_resp.data["status"], User.AccountStatus.ACTIVE)
        self.assertEqual(ok_resp.data["last_status_action"]["action"], "unblock")
        self.c_blocked.refresh_from_db()
        self.assertEqual(self.c_blocked.status, User.AccountStatus.ACTIVE)


# Admin Customer Concurrency Tests
class AdminCustomerConcurrencyTests(TransactionTestCase):
    def setUp(self):
        role = _make_role_with_perms("conc_mgr", [PERM_CUSTOMER_VIEW, PERM_CUSTOMER_MANAGE])
        self.manager = _make_user("conc-mgr@admin.test", first_name="Conc", last_name="Admin")
        _assign_role(self.manager, role)
        self.target = _make_user("conc-cust@cust.test", first_name="Target", last_name="Cust")

    def _fixture_teardown(self):
        # PostgreSQL `fin_immutable()` trigger rejects TRUNCATE during Django's default
        # TransactionTestCase flush, and Django's ORM collector checks StockMovement on
        # User.delete(). Delete only this test's rows via direct SQL instead.
        from django.db import connection

        uids = (self.manager.pk, self.target.pk)
        with connection.cursor() as cur:
            cur.execute(
                "DELETE FROM django_admin_log WHERE object_id = ANY(%s) OR user_id = ANY(%s)",
                [[str(u) for u in uids], list(uids)],
            )
            cur.execute(
                "DELETE FROM token_blacklist_blacklistedtoken WHERE token_id IN "
                "(SELECT id FROM token_blacklist_outstandingtoken WHERE user_id = ANY(%s))",
                [list(uids)],
            )
            cur.execute("DELETE FROM token_blacklist_outstandingtoken WHERE user_id = ANY(%s)", [list(uids)])
            cur.execute("DELETE FROM authorization_userroleassignment WHERE user_id = ANY(%s)", [list(uids)])
            cur.execute("DELETE FROM accounts_user WHERE id = ANY(%s)", [list(uids)])
            cur.execute(
                "DELETE FROM authorization_rolepermission WHERE role_id IN "
                "(SELECT id FROM authorization_role WHERE code = %s)",
                ["conc_mgr"],
            )
            cur.execute("DELETE FROM authorization_role WHERE code = %s", ["conc_mgr"])

    def test_concurrent_block_allows_exactly_one_transition_and_one_audit(self):
        _, admin_access, _ = _auth_client(self.manager)
        barrier = threading.Barrier(2)
        results: list[int] = []
        errors: list[Exception] = []

        def worker():
            close_old_connections()
            try:
                client = APIClient()
                client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_access}")
                barrier.wait(timeout=5)
                resp = client.post(
                    f"{BASE_URL}{self.target.pk}/block/",
                    {"reason": "Concurrent fraud investigation block."},
                    format="json",
                )
                results.append(resp.status_code)
            except Exception as exc:  # pragma: no cover
                errors.append(exc)
            finally:
                close_old_connections()

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        self.assertEqual(errors, [])
        self.assertEqual(sorted(results), [200, 409])
        self.target.refresh_from_db()
        self.assertEqual(self.target.status, User.AccountStatus.BLOCKED)

        ct = ContentType.objects.get_for_model(User)
        audit_entries = [
            e for e in LogEntry.objects.filter(content_type=ct, object_id=str(self.target.pk))
            if json.loads(e.change_message).get("module") == AUDIT_MODULE
        ]
        self.assertEqual(len(audit_entries), 1)
