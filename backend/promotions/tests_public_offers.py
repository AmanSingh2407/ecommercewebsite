"""Targeted PostgreSQL tests for FE-1C Public Offers & Coupons discovery APIs."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4

from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from catalog.models import Category, Product
from promotions.models import (
    Coupon,
    CouponRedemption,
    CouponRedemptionStatus,
    DiscountType,
    PromotionFundingSource,
    PromotionOwnerType,
)
from vendors.services import register_vendor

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

OFFERS_URL = "/api/v1/promotions/marketplace/offers/"


# Public Offers Feature Gate Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity constraints")
class PublicOffersFeatureGateTests(TestCase):
    def test_public_offers_return_404_when_feature_flags_disabled(self):
        client = APIClient()
        self.assertEqual(client.get(OFFERS_URL).status_code, 404)
        self.assertEqual(client.get(f"{OFFERS_URL}SAVE10/").status_code, 404)


# Public Offers Discovery Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity constraints")
@override_settings(**_ALL_GATES_ON)
class PublicOffersDiscoveryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner_active = User.objects.create_user(
            email="pub_v1@example.invalid", password=uuid4().hex, status="active"
        )
        cls.owner_suspended = User.objects.create_user(
            email="pub_v2@example.invalid", password=uuid4().hex, status="active"
        )
        cls.cust = User.objects.create_user(
            email="pub_cust@example.invalid", password=uuid4().hex, status="active"
        )

        cls.v_active = register_vendor(
            user=cls.owner_active,
            store_name="Active Public Store",
            slug="active-public-store",
            commission_rate=Decimal("10.00"),
        ).vendor
        cls.v_suspended = register_vendor(
            user=cls.owner_suspended,
            store_name="Suspended Store",
            slug="suspended-store",
            commission_rate=Decimal("10.00"),
        ).vendor

        with connection.cursor() as cur:
            cur.execute("UPDATE vendors_vendor SET status='ACTIVE' WHERE id = %s", [cls.v_active.pk])
            cur.execute("UPDATE vendors_vendor SET status='SUSPENDED' WHERE id = %s", [cls.v_suspended.pk])

        cls.cat_books = Category.objects.create(name="Books", slug="pub-books", is_active=True)
        cls.cat_games = Category.objects.create(name="Games", slug="pub-games", is_active=True)
        cls.prod_book = Product.objects.create(
            name="Clean Code",
            slug="pub-clean-code",
            sku="PUB-BOOK-01",
            category=cls.cat_books,
            is_active=True,
        )
        cls.prod_game = Product.objects.create(
            name="Chess Set",
            slug="pub-chess-set",
            sku="PUB-GAME-01",
            category=cls.cat_games,
            is_active=True,
        )

        now = timezone.now()

        # 1. Valid published platform offer (untargeted)
        cls.c_platform = Coupon.objects.create(
            code="PLAT10",
            name="Platform 10 Percent",
            description="Platform-wide festive discount",
            public_terms="Minimum cart value INR 500.",
            owner_type=PromotionOwnerType.PLATFORM,
            vendor=None,
            funding_source=PromotionFundingSource.PLATFORM,
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
            currency="INR",
            min_purchase_amount=Decimal("500.00"),
            max_discount_amount=Decimal("200.00"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=10),
            is_active=True,
            is_public=True,
        )

        # 2. Valid published active-vendor offer (targeted to prod_book & cat_books)
        cls.c_vendor = Coupon.objects.create(
            code="BOOK100",
            name="Books Flat 100",
            description="Vendor book offer",
            public_terms="Valid on Clean Code only.",
            owner_type=PromotionOwnerType.VENDOR,
            vendor=cls.v_active,
            funding_source=PromotionFundingSource.VENDOR,
            discount_type=DiscountType.FIXED_AMOUNT,
            discount_value=Decimal("100.00"),
            currency="INR",
            min_purchase_amount=Decimal("400.00"),
            starts_at=now - timedelta(hours=12),
            ends_at=now + timedelta(days=5),
            is_active=True,
            is_public=True,
        )
        cls.c_vendor.target_products.add(cls.prod_book)
        cls.c_vendor.target_categories.add(cls.cat_books)

        # 3. Excluded: private (is_public=False)
        cls.c_private = Coupon.objects.create(
            code="SECRET50",
            name="Private VIP Offer",
            owner_type=PromotionOwnerType.PLATFORM,
            funding_source=PromotionFundingSource.PLATFORM,
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("50.00"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=5),
            is_active=True,
            is_public=False,
        )

        # 4. Excluded: inactive
        cls.c_inactive = Coupon.objects.create(
            code="OFF20",
            name="Inactive Offer",
            owner_type=PromotionOwnerType.PLATFORM,
            funding_source=PromotionFundingSource.PLATFORM,
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("20.00"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=5),
            is_active=False,
            is_public=True,
        )

        # 5. Excluded: expired
        cls.c_expired = Coupon.objects.create(
            code="OLD15",
            name="Expired Offer",
            owner_type=PromotionOwnerType.PLATFORM,
            funding_source=PromotionFundingSource.PLATFORM,
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("15.00"),
            starts_at=now - timedelta(days=10),
            ends_at=now - timedelta(minutes=1),
            is_active=True,
            is_public=True,
        )

        # 6. Excluded: scheduled (future starts_at)
        cls.c_future = Coupon.objects.create(
            code="SOON25",
            name="Future Offer",
            owner_type=PromotionOwnerType.PLATFORM,
            funding_source=PromotionFundingSource.PLATFORM,
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("25.00"),
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=10),
            is_active=True,
            is_public=True,
        )

        # 7. Excluded: suspended vendor
        cls.c_susp_vendor = Coupon.objects.create(
            code="SUSP10",
            name="Suspended Vendor Offer",
            owner_type=PromotionOwnerType.VENDOR,
            vendor=cls.v_suspended,
            funding_source=PromotionFundingSource.VENDOR,
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=5),
            is_active=True,
            is_public=True,
        )

        # 8. Excluded: customer-specific / unresolved first_order_only
        cls.c_first_order = Coupon.objects.create(
            code="FIRST50",
            name="First Order Offer",
            owner_type=PromotionOwnerType.PLATFORM,
            funding_source=PromotionFundingSource.PLATFORM,
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("50.00"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=5),
            is_active=True,
            is_public=True,
            first_order_only=True,
        )

        # 9. Excluded: policy-unresolved FREE_SHIPPING
        cls.c_free_ship = Coupon.objects.create(
            code="FREESHIP",
            name="Free Shipping Offer",
            owner_type=PromotionOwnerType.PLATFORM,
            funding_source=PromotionFundingSource.PLATFORM,
            discount_type=DiscountType.FREE_SHIPPING,
            discount_value=Decimal("0.00"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=5),
            is_active=True,
            is_public=True,
        )

        # 10. Excluded: globally exhausted coupon
        cls.c_exhausted = Coupon.objects.create(
            code="MAXED10",
            name="Exhausted Offer",
            owner_type=PromotionOwnerType.PLATFORM,
            funding_source=PromotionFundingSource.PLATFORM,
            discount_type=DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=5),
            is_active=True,
            is_public=True,
            global_usage_limit=1,
        )
        CouponRedemption.objects.create(
            coupon=cls.c_exhausted,
            customer=cls.cust,
            idempotency_key="exhaust-1",
            request_fingerprint="a" * 64,
            status=CouponRedemptionStatus.REDEEMED,
            currency="INR",
            discount_amount=Decimal("50.00"),
            funding_source=PromotionFundingSource.PLATFORM,
            reserved_at=now - timedelta(hours=2),
            redeemed_at=now - timedelta(hours=1),
        )

    def test_list_returns_only_valid_published_offers_and_hides_internal_fields(self):
        client = APIClient()
        resp = client.get(OFFERS_URL)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Cache-Control"], "private, no-store")
        self.assertTrue(resp.data["discovery_only"])
        self.assertFalse(resp.data["tax_policy_resolved"])
        self.assertFalse(resp.data["checkout_application_enabled"])

        codes = {row["code"] for row in resp.data["results"]}
        self.assertEqual(codes, {"PLAT10", "BOOK100"})

        forbidden_keys = {
            "id",
            "created_by",
            "created_by_id",
            "funding_source",
            "is_active",
            "is_public",
            "global_usage_limit",
            "per_customer_usage_limit",
            "redemptions",
            "commission_rate",
        }
        for row in resp.data["results"]:
            self.assertTrue(forbidden_keys.isdisjoint(set(row.keys())))
            self.assertTrue(row["discovery_only"])
            self.assertFalse(row["tax_policy_resolved"])
            self.assertFalse(row["checkout_application_enabled"])

    def test_filters_vendor_isolation_targeting_search_pagination_and_validation(self):
        client = APIClient()

        # Platform scope isolation
        plat = client.get(f"{OFFERS_URL}?scope=PLATFORM")
        self.assertEqual(plat.status_code, 200)
        self.assertEqual([r["code"] for r in plat.data["results"]], ["PLAT10"])

        # Vendor slug & ID isolation
        by_slug = client.get(f"{OFFERS_URL}?vendor_slug=active-public-store")
        self.assertEqual([r["code"] for r in by_slug.data["results"]], ["BOOK100"])
        by_susp = client.get(f"{OFFERS_URL}?vendor_slug=suspended-store")
        self.assertEqual(by_susp.data["count"], 0)

        # Product/category targeting: untargeted PLAT10 + matching BOOK100 for prod_book,
        # but only untargeted PLAT10 for prod_game.
        for_book = client.get(f"{OFFERS_URL}?product_id={self.prod_book.pk}&category_id={self.cat_books.pk}")
        self.assertEqual({r["code"] for r in for_book.data["results"]}, {"PLAT10", "BOOK100"})
        for_game = client.get(f"{OFFERS_URL}?product_id={self.prod_game.pk}&category_id={self.cat_games.pk}")
        self.assertEqual({r["code"] for r in for_game.data["results"]}, {"PLAT10"})

        # Search, discount_type, currency, ordering, pagination
        searched = client.get(f"{OFFERS_URL}?search=Clean%20Code")
        self.assertEqual([r["code"] for r in searched.data["results"]], ["BOOK100"])
        fixed_only = client.get(f"{OFFERS_URL}?discount_type=FIXED_AMOUNT&currency=INR")
        self.assertEqual([r["code"] for r in fixed_only.data["results"]], ["BOOK100"])
        paged = client.get(f"{OFFERS_URL}?ordering=code&page=1&page_size=1")
        self.assertEqual(paged.data["count"], 2)
        self.assertEqual([r["code"] for r in paged.data["results"]], ["BOOK100"])

        # Invalid/unsupported/repeated query params rejected with 400
        self.assertEqual(client.get(f"{OFFERS_URL}?unknown=1").status_code, 400)
        self.assertEqual(client.get(f"{OFFERS_URL}?scope=PLATFORM&scope=VENDOR").status_code, 400)
        self.assertEqual(client.get(f"{OFFERS_URL}?discount_type=FREE_SHIPPING").status_code, 400)
        self.assertEqual(client.get(f"{OFFERS_URL}?page_size=100").status_code, 400)

    def test_detail_by_normalized_code_and_masked_404_for_hidden_coupons(self):
        client = APIClient()

        # Case-insensitive lookup works for valid published offer
        resp = client.get(f"{OFFERS_URL}book100/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["code"], "BOOK100")
        self.assertEqual(resp.data["scope"], "VENDOR")
        self.assertEqual(resp.data["vendor"]["slug"], "active-public-store")
        self.assertFalse(resp.data["eligibility_scope"]["applies_to_all_products"])
        self.assertEqual(resp.data["eligibility_scope"]["products"][0]["slug"], "pub-clean-code")
        self.assertEqual(resp.data["eligibility_scope"]["categories"][0]["slug"], "pub-books")
        self.assertTrue(resp.data["discovery_only"])
        self.assertFalse(resp.data["tax_policy_resolved"])
        self.assertFalse(resp.data["checkout_application_enabled"])

        # All hidden/invalid/expired/private/missing codes return identical masked 404
        for code in (
            "SECRET50",
            "OFF20",
            "OLD15",
            "SOON25",
            "SUSP10",
            "FIRST50",
            "FREESHIP",
            "MAXED10",
            "DOESNOTEXIST",
        ):
            r = client.get(f"{OFFERS_URL}{code}/")
            self.assertEqual(r.status_code, 404, f"Expected 404 for {code}")
            self.assertEqual(r.data["error_code"], "offer_not_found")
