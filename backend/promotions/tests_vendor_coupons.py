"""Focused PostgreSQL tests for SPA-8 Seller Discounts & Coupons Management."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4

from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from promotions.models import (
    Coupon,
    CouponRedemption,
    CouponRedemptionStatus,
    DiscountType,
    PromotionFundingSource,
    PromotionOwnerType,
)
from vendors.models import VendorEvent, VendorStatus, VendorStatusHistory
from vendors.services import add_vendor_staff, register_vendor

_ALL_GATES_ON = {
    "MARKETPLACE_PUBLIC_CATALOG_ENABLED": True,
    "MARKETPLACE_CART_ENABLED": True,
    "MARKETPLACE_CHECKOUT_ENABLED": True,
    "MARKETPLACE_ORDERS_ENABLED": True,
    "MARKETPLACE_PAYMENTS_ENABLED": True,
    "MARKETPLACE_SHIPPING_ENABLED": True,
    "MARKETPLACE_FULFILLMENT_ENABLED": True,
    "MARKETPLACE_PROMOTIONS_ENABLED": True,
    "CACHES": {"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
}


# Vendor Coupons Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity constraints")
@override_settings(**_ALL_GATES_ON)
class VendorCouponsTests(TestCase):
    base_url = "/api/v1/vendor/coupons/"
    summary_url = "/api/v1/vendor/coupons/summary/"

    @classmethod
    def setUpTestData(cls):
        cls.owner1 = User.objects.create_user(email="cpn_o1@example.invalid", password=uuid4().hex, status="active")
        cls.owner2 = User.objects.create_user(email="cpn_o2@example.invalid", password=uuid4().hex, status="active")
        cls.staff1 = User.objects.create_user(email="cpn_s1@example.invalid", password=uuid4().hex, status="active")
        cls.cust1 = User.objects.create_user(email="cpn_c1@example.invalid", password=uuid4().hex, status="active")
        cls.v1 = register_vendor(user=cls.owner1, store_name="Coupon One", slug="coupon-one", commission_rate=Decimal("10.00")).vendor
        cls.v2 = register_vendor(user=cls.owner2, store_name="Coupon Two", slug="coupon-two", commission_rate=Decimal("10.00")).vendor
        add_vendor_staff(actor=cls.owner1, vendor_id=cls.v1.pk, staff_user=cls.staff1)
        with connection.cursor() as cur:
            cur.execute("UPDATE vendors_vendor SET status='ACTIVE' WHERE id IN (%s, %s)", [cls.v1.pk, cls.v2.pk])

        now = timezone.now()
        cls.platform_coupon = Coupon.objects.create(
            code="PLATFORM10",
            name="Platform Ten",
            owner_type=PromotionOwnerType.PLATFORM,
            vendor=None,
            funding_source=PromotionFundingSource.PLATFORM,
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=10),
            is_active=True,
        )
        cls.v2_coupon = Coupon.objects.create(
            code="OTHERVENDOR",
            name="Other Vendor Deal",
            owner_type=PromotionOwnerType.VENDOR,
            vendor=cls.v2,
            funding_source=PromotionFundingSource.VENDOR,
            discount_type=DiscountType.FIXED_AMOUNT,
            discount_value=Decimal("50.00"),
            currency="INR",
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=10),
            is_active=True,
        )

    def _client(self, user):
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(user)))
        return api

    def test_feature_gate_and_rbac_boundaries(self):
        with override_settings(MARKETPLACE_PROMOTIONS_ENABLED=False):
            r = self._client(self.owner1).get(self.base_url)
            self.assertEqual(r.status_code, 404)
            self.assertEqual(r.json()["error_code"], "marketplace_promotions_disabled")
            self.assertEqual(self._client(self.owner1).get(self.summary_url).status_code, 404)

        self.assertEqual(APIClient().get(self.base_url).status_code, 401)
        self.assertEqual(APIClient().get(self.summary_url).status_code, 401)
        self.assertEqual(self._client(self.staff1).get(self.base_url).status_code, 403)
        self.assertEqual(self._client(self.staff1).get(self.summary_url).status_code, 403)
        self.assertEqual(self._client(self.staff1).post(self.base_url, {}, format="json").status_code, 403)
        # Cross-vendor and platform coupons masked as 404
        self.assertEqual(self._client(self.owner1).get(f"{self.base_url}{self.v2_coupon.pk}/").status_code, 404)
        self.assertEqual(self._client(self.owner1).get(f"{self.base_url}{self.platform_coupon.pk}/").status_code, 404)
        self.assertEqual(self._client(self.owner1).patch(f"{self.base_url}{self.v2_coupon.pk}/", {"name": "X"}, format="json").status_code, 404)
        self.assertEqual(self._client(self.owner1).post(f"{self.base_url}{self.v2_coupon.pk}/deactivate/", {}, format="json").status_code, 404)
        self.assertEqual(self._client(self.owner1).delete(f"{self.base_url}{self.v2_coupon.pk}/").status_code, 405)

    def test_crud_lifecycle_audit_filters_and_summary(self):
        api1 = self._client(self.owner1)
        now = timezone.now()
        # Create active coupon
        r_create = api1.post(
            self.base_url,
            {
                "code": "save15",
                "name": "Save Fifteen Percent",
                "discount_type": "PERCENTAGE",
                "discount_value": "15.00",
                "currency": "INR",
                "min_purchase_amount": "500.00",
                "max_discount_amount": "200.00",
                "starts_at": (now - timedelta(hours=1)).isoformat(),
                "ends_at": (now + timedelta(days=7)).isoformat(),
                "is_active": True,
                "global_usage_limit": 100,
                "per_customer_usage_limit": 2,
            },
            format="json",
        )
        self.assertEqual(r_create.status_code, 201, r_create.content)
        self.assertEqual(r_create["Cache-Control"], "private, no-store")
        c1 = r_create.json()
        self.assertEqual(c1["code"], "SAVE15")
        self.assertEqual(c1["owner_type"], "VENDOR")
        self.assertEqual(c1["funding_source"], "VENDOR")
        self.assertEqual(c1["effective_status"], "ACTIVE")
        self.assertEqual(c1["allowed_actions"], ["update", "deactivate"])
        c1_id = c1["id"]

        # Create scheduled INR fixed coupon & expired USD fixed coupon
        r_sched = api1.post(
            self.base_url,
            {
                "code": "FUTURE100",
                "name": "Upcoming Flat 100",
                "discount_type": "FIXED_AMOUNT",
                "discount_value": "100.00",
                "currency": "INR",
                "starts_at": (now + timedelta(days=2)).isoformat(),
                "ends_at": (now + timedelta(days=10)).isoformat(),
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(r_sched.status_code, 201, r_sched.content)
        self.assertEqual(r_sched.json()["effective_status"], "SCHEDULED")

        exp_coupon = Coupon.objects.create(
            code="OLDUSD5",
            name="Expired USD",
            owner_type=PromotionOwnerType.VENDOR,
            vendor=self.v1,
            funding_source=PromotionFundingSource.VENDOR,
            discount_type=DiscountType.FIXED_AMOUNT,
            discount_value=Decimal("5.00"),
            currency="USD",
            starts_at=now - timedelta(days=10),
            ends_at=now - timedelta(days=1),
            is_active=False,
        )

        # Update allowed field + verify audit event
        r_upd = api1.patch(f"{self.base_url}{c1_id}/", {"name": "Updated Save 15"}, format="json")
        self.assertEqual(r_upd.status_code, 200, r_upd.content)
        self.assertEqual(r_upd.json()["name"], "Updated Save 15")

        # Deactivate & idempotent repeat
        r_deact = api1.post(f"{self.base_url}{c1_id}/deactivate/", {}, format="json")
        self.assertEqual(r_deact.status_code, 200)
        self.assertEqual(r_deact.json()["effective_status"], "INACTIVE")
        self.assertEqual(r_deact.json()["allowed_actions"], ["update", "activate"])
        api1.post(f"{self.base_url}{c1_id}/deactivate/", {}, format="json")

        # Re-activate
        r_act = api1.post(f"{self.base_url}{c1_id}/activate/", {}, format="json")
        self.assertEqual(r_act.status_code, 200)
        self.assertEqual(r_act.json()["effective_status"], "ACTIVE")

        # Expired coupon cannot be activated by vendor
        self.assertEqual(api1.post(f"{self.base_url}{exp_coupon.pk}/activate/", {}, format="json").status_code, 400)

        # Verify audit events written (no duplicate from idempotent deactivate)
        self.assertEqual(VendorStatusHistory.objects.filter(vendor=self.v1, event=VendorEvent.COUPON_CREATED).count(), 2)
        self.assertEqual(VendorStatusHistory.objects.filter(vendor=self.v1, event=VendorEvent.COUPON_UPDATED).count(), 1)
        self.assertEqual(VendorStatusHistory.objects.filter(vendor=self.v1, event=VendorEvent.COUPON_DEACTIVATED).count(), 1)
        self.assertEqual(VendorStatusHistory.objects.filter(vendor=self.v1, event=VendorEvent.COUPON_ACTIVATED).count(), 1)

        # List filters: search, currency, effective_status, ordering & isolation (never includes v2/platform)
        r_list = api1.get(self.base_url, {"ordering": "code"})
        self.assertEqual(r_list.status_code, 200)
        codes = [item["code"] for item in r_list.json()["results"]]
        self.assertEqual(codes, ["FUTURE100", "OLDUSD5", "SAVE15"])
        self.assertEqual(
            [item["code"] for item in api1.get(self.base_url, {"search": "upcoming"}).json()["results"]],
            ["FUTURE100"],
        )
        self.assertEqual(
            [item["code"] for item in api1.get(self.base_url, {"currency": "USD"}).json()["results"]],
            ["OLDUSD5"],
        )
        self.assertEqual(
            [item["code"] for item in api1.get(self.base_url, {"effective_status": "SCHEDULED"}).json()["results"]],
            ["FUTURE100"],
        )
        self.assertEqual(api1.get(self.base_url, {"ordering": "invalid"}).status_code, 400)
        self.assertEqual(api1.get(self.base_url, {"vendor_id": str(self.v2.pk)}).status_code, 400)

        # Summary with multi-currency confirmed redemptions (never summed across currencies)
        CouponRedemption.objects.create(
            coupon_id=c1_id,
            customer=self.cust1,
            idempotency_key="k-inr-1",
            request_fingerprint="a" * 64,
            status=CouponRedemptionStatus.REDEEMED,
            currency="INR",
            discount_amount=Decimal("120.50"),
            funding_source=PromotionFundingSource.VENDOR,
            reserved_at=now,
            redeemed_at=now,
        )
        CouponRedemption.objects.create(
            coupon=exp_coupon,
            customer=self.cust1,
            idempotency_key="k-usd-1",
            request_fingerprint="b" * 64,
            status=CouponRedemptionStatus.REDEEMED,
            currency="USD",
            discount_amount=Decimal("5.00"),
            funding_source=PromotionFundingSource.VENDOR,
            reserved_at=now,
            redeemed_at=now,
        )
        r_sum = api1.get(self.summary_url)
        self.assertEqual(r_sum.status_code, 200, r_sum.content)
        self.assertEqual(r_sum["Cache-Control"], "private, no-store")
        sd = r_sum.json()
        self.assertEqual(sd["total_coupons"], 3)
        self.assertEqual(sd["active_coupons"], 1)
        self.assertEqual(sd["scheduled_coupons"], 1)
        self.assertEqual(sd["expired_coupons"], 1)
        self.assertEqual(sd["inactive_coupons"], 0)
        self.assertEqual(sd["redeemed_count"], 2)
        self.assertFalse(sd["redemption_analytics_available"])
        self.assertFalse(sd["checkout_application_enabled"])
        self.assertEqual(
            sd["redeemed_discount_by_currency"],
            [
                {"currency": "INR", "redemption_count": 1, "total_discount": "120.50"},
                {"currency": "USD", "redemption_count": 1, "total_discount": "5.00"},
            ],
        )

    def test_validation_protected_fields_and_suspended_vendor(self):
        api1 = self._client(self.owner1)
        now = timezone.now()
        # Duplicate code conflict, invalid discount, missing currency, bogus target product, protected fields
        for payload, expected_status in (
            (
                {
                    "code": "PLATFORM10",
                    "name": "Duplicate",
                    "discount_type": "PERCENTAGE",
                    "discount_value": "10.00",
                    "starts_at": now.isoformat(),
                },
                409,
            ),
            (
                {
                    "code": "BADPCT",
                    "name": "Over 100",
                    "discount_type": "PERCENTAGE",
                    "discount_value": "150.00",
                    "starts_at": now.isoformat(),
                },
                409,
            ),
            (
                {
                    "code": "NOCURR",
                    "name": "Missing Currency",
                    "discount_type": "FIXED_AMOUNT",
                    "discount_value": "20.00",
                    "starts_at": now.isoformat(),
                },
                409,
            ),
            (
                {
                    "code": "BADDATE",
                    "name": "Bad Dates",
                    "discount_type": "PERCENTAGE",
                    "discount_value": "10.00",
                    "starts_at": (now + timedelta(days=5)).isoformat(),
                    "ends_at": now.isoformat(),
                },
                409,
            ),
            (
                {
                    "code": "BADPROD",
                    "name": "Missing Product",
                    "discount_type": "PERCENTAGE",
                    "discount_value": "10.00",
                    "starts_at": now.isoformat(),
                    "target_product_ids": [str(uuid4())],
                },
                400,
            ),
            (
                {
                    "code": "SPOOF",
                    "name": "Spoof Owner",
                    "discount_type": "PERCENTAGE",
                    "discount_value": "10.00",
                    "starts_at": now.isoformat(),
                    "owner_type": "PLATFORM",
                    "funding_source": "PLATFORM",
                    "vendor_id": str(self.v2.pk),
                },
                400,
            ),
        ):
            r = api1.post(self.base_url, payload, format="json")
            self.assertEqual(r.status_code, expected_status, f"{payload['code']} -> {r.status_code} {r.content}")

        c = Coupon.objects.create(
            code="SUSPTEST",
            name="Susp Test",
            owner_type=PromotionOwnerType.VENDOR,
            vendor=self.v1,
            funding_source=PromotionFundingSource.VENDOR,
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
            starts_at=now - timedelta(hours=1),
            ends_at=now + timedelta(days=2),
            is_active=True,
        )
        # Protected field rejection on PATCH
        self.assertEqual(
            api1.patch(f"{self.base_url}{c.pk}/", {"code": "NEWCODE"}, format="json").status_code,
            400,
        )
        self.assertEqual(
            api1.patch(f"{self.base_url}{c.pk}/", {"funding_source": "PLATFORM"}, format="json").status_code,
            400,
        )
        # Suspend vendor: GET still readable with allowed_actions=[]; mutations denied 403
        with connection.cursor() as cur:
            cur.execute("UPDATE vendors_vendor SET status=%s WHERE id=%s", [VendorStatus.SUSPENDED, self.v1.pk])
        detail = api1.get(f"{self.base_url}{c.pk}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["allowed_actions"], [])
        self.assertEqual(api1.get(self.summary_url).json()["vendor_status"], "SUSPENDED")
        self.assertEqual(
            api1.post(
                self.base_url,
                {
                    "code": "BLOCKED",
                    "name": "Blocked",
                    "discount_type": "PERCENTAGE",
                    "discount_value": "10.00",
                    "starts_at": now.isoformat(),
                },
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(api1.patch(f"{self.base_url}{c.pk}/", {"name": "Blocked"}, format="json").status_code, 403)
        self.assertEqual(api1.post(f"{self.base_url}{c.pk}/deactivate/", {}, format="json").status_code, 403)
