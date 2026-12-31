"""PostgreSQL offer boundaries. No real merchant or verification data."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import ProtectedError
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from vendors import tests_admin_api as onboarding
from vendors.services import VendorConflictError, VendorPermissionError, register_vendor
from vendors.tests_rbac_audit import _grant_permission

from . import offer_services as offers
from .models import Category, Product, ProductPrice, ProductVariant, VendorOffer, VendorOfferReview
from .serializers import ProductSerializer


# Vendor Offer Tests
@skipUnless(connection.vendor == "postgresql", "Requires offer integrity triggers")
class VendorOfferTests(TransactionTestCase):
    def setUp(self):
        self.a, self.b, self.admin = [
            User.objects.create_user(email=f"{name}@example.invalid", password=uuid4().hex, status="active")
            for name in ("alpha", "beta", "reviewer")
        ]
        self.va, self.vb = [
            register_vendor(user=user, store_name=name, commission_rate=Decimal("10.00")).vendor
            for user, name in ((self.a, "Alpha"), (self.b, "Beta"))
        ]
        category = Category.objects.create(name="Books", slug="books")
        self.product = Product.objects.create(category=category, name="Book", sku="BOOK")
        self.other = Product.objects.create(category=category, name="Atlas", sku="ATLAS")
        self.variant = ProductVariant.objects.create(
            product=self.product, sku="BOOK-H", attributes={"cover": "hard"},
        )
        self.owner = dict(actor=self.a, vendor_id=self.va.pk)
        self.offer = offers.create_draft(**self.owner, product_id=self.product.pk,
                                         variant_id=self.variant.pk, seller_sku=" local-1 ")

    def pending(self):
        return VendorOfferReview.objects.create(offer=self.offer, revision=1, submitted_by=self.a)

    def denied_sql(self, action):
        with self.assertRaises(IntegrityError), transaction.atomic():
            action()

    def test_shared_target_and_private_scope(self):
        second = offers.create_draft(actor=self.b, vendor_id=self.vb.pk, product_id=self.product.pk,
                                     variant_id=self.variant.pk, seller_sku="LOCAL-1")
        self.assertEqual(self.offer.seller_sku, second.seller_sku)
        self.assertEqual(self.offer.seller_sku, "LOCAL-1")
        with self.assertRaises(VendorPermissionError):
            offers.owner_offers(actor=self.b, vendor_id=self.va.pk)
        with self.assertRaises(VendorPermissionError):
            offers.create_draft(actor=self.a, vendor_id=self.vb.pk, product_id=self.other.pk, seller_sku="BAD")
        self.assertEqual(list(offers.owner_offers(**self.owner)), [self.offer])
        with self.assertRaises(VendorOffer.DoesNotExist):
            offers.submit_offer(**self.owner, offer_id=second.pk)

    def test_immutable_identity_and_fk(self):
        for change in (dict(vendor_id=self.vb.pk), dict(product_id=self.other.pk),
                       dict(variant_id=None), dict(seller_sku="NEW")):
            self.denied_sql(lambda: VendorOffer.objects.filter(pk=self.offer.pk).update(**change))
        self.denied_sql(lambda: VendorOffer.objects.filter(pk=self.offer.pk).delete())
        for target in (self.product, self.variant):
            with self.assertRaises(ProtectedError):
                target.delete()
        with self.assertRaisesMessage(ValidationError, "Close vendors"):
            self.va.delete()
        with connection.cursor() as cursor:
            self.denied_sql(lambda: cursor.execute("DELETE FROM vendors_vendor WHERE id=%s", [self.va.pk]))

    def test_invalid_vendor_and_mismatched_variant(self):
        self.denied_sql(lambda: VendorOffer.objects.create(
            vendor_id=uuid4(), product=self.other, seller_sku="ORPHAN"))
        self.denied_sql(lambda: VendorOffer.objects.create(
            vendor=self.va, product=self.other, variant=self.variant, seller_sku="BAD"))
        with self.assertRaises(ValidationError):
            offers.create_draft(**self.owner, product_id=self.other.pk, variant_id=self.variant.pk, seller_sku="BAD")

    def test_canonical_identifiers(self):
        for sku in ("local-1", "LOWER ", "", "\t"):
            self.denied_sql(lambda: VendorOffer.objects.bulk_create([
                VendorOffer(vendor=self.va, product=self.other, seller_sku=sku)]))
        self.denied_sql(lambda: VendorOffer.objects.create(
            vendor=self.va, product=self.other, seller_sku="local-1"))
        self.denied_sql(lambda: Product.objects.filter(pk=self.other.pk).update(slug=self.product.slug))
        self.denied_sql(lambda: Product.objects.filter(pk=self.other.pk).update(sku=self.product.sku))
        self.denied_sql(lambda: ProductVariant.objects.create(
            product=self.other, sku=self.variant.sku, attributes={"cover": "soft"}))

    def test_legacy_catalog_and_price_unchanged(self):
        price = ProductPrice.objects.create(product=self.product, variant=self.variant,
                                             currency="INR", mrp=Decimal("100"), selling_price=Decimal("80"))
        original = ProductSerializer(self.product).data
        self.pending()
        self.product.refresh_from_db()
        self.assertEqual(ProductSerializer(self.product).data, original)
        self.assertNotIn(self.offer.seller_sku, str(original))
        self.assertNotIn(str(self.va.pk), str(original))
        price.refresh_from_db()
        self.assertEqual((price.variant_id, price.selling_price), (self.variant.pk, Decimal("80")))

    def test_concurrent_duplicate_creation(self):
        barrier = Barrier(2)

        def insert(_):
            try:
                barrier.wait(timeout=10)
                VendorOffer.objects.create(vendor_id=self.va.pk, product_id=self.other.pk, seller_sku="RACE")
                return "created"
            except IntegrityError as exc:
                return exc.__cause__.diag.constraint_name
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(insert, range(2)), ["created", "offer_vendor_sku_uniq"])

    def test_existing_catalog_deletion_conflicts(self):
        _grant_permission(self.admin, "catalog.product.delete")
        client = APIClient()
        client.force_authenticate(user=self.admin)
        for resource, target in (("products", self.product), ("variants", self.variant)):
            response = client.delete(f"/api/v1/catalog/{resource}/{target.pk}/")
            self.assertEqual(response.status_code, 409, response.data)
            self.assertNotIn(self.offer.seller_sku, str(response.data))

    def test_pending_vendor_cannot_submit(self):
        with self.assertRaises(VendorConflictError):
            offers.submit_offer(**self.owner, offer_id=self.offer.pk)
        self.assertFalse(self.offer.reviews.exists())

    def test_submission_integrity(self):
        for fields in (dict(submitted_by=self.b), dict(status="APPROVED"),
                       dict(reviewed_by=self.admin), dict(revision=2)):
            data = dict(offer=self.offer, submitted_by=self.a, revision=1)
            self.denied_sql(lambda: VendorOfferReview.objects.create(**(data | fields)))
        self.pending()
        self.denied_sql(lambda: VendorOfferReview.objects.create(
            offer=self.offer, submitted_by=self.a, revision=2))

    def test_review_metadata_and_self_approval(self):
        review = self.pending()
        valid = dict(status="APPROVED", reviewed_by=self.admin, reviewed_at=timezone.now())
        for invalid in (dict(reviewed_by=None), dict(reviewed_by=self.a), dict(reviewed_at=None),
                        dict(reviewed_at=review.submitted_at - timedelta(seconds=1)),
                        dict(rejection_reason="extra"), dict(status="REJECTED"),
                        dict(status="REJECTED", rejection_reason=" \t "), dict(revision=3)):
            self.denied_sql(lambda: self.offer.reviews.update(**(valid | invalid)))
        _grant_permission(self.a, offers.REVIEW_OFFER)
        for actor in (self.a, self.b):
            with self.assertRaises(VendorPermissionError):
                offers.decide_offer(actor=actor, vendor_id=self.va.pk, offer_id=self.offer.pk,
                                    review_id=review.pk, decision="APPROVED")

    def test_review_history_and_status_projection(self):
        _grant_permission(self.admin, offers.REVIEW_OFFER)
        target = dict(actor=self.admin, vendor_id=self.va.pk, offer_id=self.offer.pk)
        first = self.pending()
        with self.assertRaises(ValidationError):
            offers.decide_offer(**target, review_id=first.pk, decision="REJECTED", rejection_reason="  ")
        offers.decide_offer(**target, review_id=first.pk, decision="REJECTED", rejection_reason="Wrong edition")
        self.denied_sql(lambda: self.offer.reviews.update(rejection_reason="changed"))
        self.denied_sql(lambda: self.offer.reviews.all().delete())
        with patch.object(offers.lifecycle, "can_vendor_sell") as eligibility:
            eligibility.return_value.can_sell = True
            second = offers.submit_offer(**self.owner, offer_id=self.offer.pk)
            eligibility.assert_called_once_with(self.va.pk)
        self.assertEqual(second.revision, 2)
        result = offers.decide_offer(**target, review_id=second.pk, decision="APPROVED")
        self.assertEqual(result.reviewed_by, self.admin)
        self.assertIsNotNone(result.reviewed_at)
        first.refresh_from_db()
        self.assertEqual(first.rejection_reason, "Wrong edition")
        offers.create_draft(**self.owner, product_id=self.other.pk, seller_sku="ATLAS")
        with self.assertNumQueries(1):
            states = list(VendorOffer.objects.with_review_status().values_list("review_status", flat=True))
        self.assertCountEqual(states, ["APPROVED", "DRAFT"])


# Offer Eligibility Tests
@skipUnless(connection.vendor == "postgresql", "Requires vendor lifecycle triggers")
class OfferEligibilityTests(TransactionTestCase):
    databases = onboarding.AdminTests.databases

    def test_real_activation_and_suspension_gate(self):
        # Reuse existing synthetic identity/bank fixtures, with real lifecycle and eligibility queries.
        fixture = onboarding.AdminTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.eligible()
        fixture.call("activate/", {})
        category = Category.objects.create(name="Paper", slug="paper")
        product = Product.objects.create(category=category, name="Notebook", sku="NOTEBOOK")
        owner = dict(actor=fixture.owner, vendor_id=fixture.vendor.pk)
        first = offers.create_draft(**owner, product_id=product.pk, seller_sku="NB")
        pending = offers.submit_offer(**owner, offer_id=first.pk)
        self.assertEqual(pending.status, "PENDING_REVIEW")
        fixture.call("suspend/", onboarding.REASON)
        second = offers.create_draft(**owner, product_id=product.pk, seller_sku="NB2")
        with self.assertRaises(VendorConflictError):
            offers.submit_offer(**owner, offer_id=second.pk)


# Offer Migration Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL DDL")
class OfferMigrationTests(TransactionTestCase):
    def test_round_trip_preserves_existing_catalog(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_has_role(relowner, 'USAGE') FROM pg_class WHERE oid = 'catalog_vendoroffer'::regclass")
            if not cursor.fetchone()[0]:
                self.skipTest("Run separately as the isolated migration role")
        latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        previous = [("catalog", "0006_catalog_hardening_and_search_optimization")]
        state = MigrationExecutor(connection).migrate(previous)
        self.assertNotIn("catalog_vendoroffer", connection.introspection.table_names())
        category = state.apps.get_model("catalog", "Category").objects.create(name="Legacy", slug="legacy")
        product = state.apps.get_model("catalog", "Product").objects.create(
            category=category, name="Legacy", sku="OLD", slug="old")
        variant = state.apps.get_model("catalog", "ProductVariant").objects.create(
            product=product, sku="OLD-V", attributes={}, combination_key="")
        price = state.apps.get_model("catalog", "ProductPrice").objects.create(
            product=product, variant=variant, currency="INR", selling_price=10, mrp=15)
        MigrationExecutor(connection).migrate(latest)
        self.assertFalse(VendorOffer.objects.exists())
        self.assertEqual(Product.objects.get(pk=product.pk).slug, "old")
        self.assertEqual(ProductVariant.objects.get(pk=variant.pk).sku, "OLD-V")
        self.assertEqual(ProductPrice.objects.get(pk=price.pk).selling_price, 10)
        owner = User.objects.create_user(email="legacy@example.invalid", password=uuid4().hex, status="active")
        vendor = register_vendor(user=owner, store_name="Legacy", commission_rate=Decimal("10.00")).vendor
        offer = VendorOffer.objects.create(vendor=vendor, product_id=product.pk, seller_sku="OWN")
        with self.assertRaisesMessage(RuntimeError, "Cannot reverse catalog 0007"):
            MigrationExecutor(connection).migrate(previous)
        self.assertTrue(VendorOffer.objects.filter(pk=offer.pk).exists())
