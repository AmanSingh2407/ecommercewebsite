"""MV-1F.7B.1 operational tests on isolated PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.db import IntegrityError, ProgrammingError, connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from accounts.models import User
from vendors import tests_admin_api as onboarding
from vendors.services import (
    VendorConflictError, VendorNotFoundError, VendorPermissionError, VendorValidationError,
    add_vendor_staff, register_vendor,
)
from vendors.tests_postgres import execute
from vendors.tests_rbac_audit import _grant_permission

from . import offer_services as service
from .models import Brand, Category, Product, ProductVariant, VendorOffer, VendorOfferEvent, VendorOfferReview


# Lifecycle Migration Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL")
class LifecycleMigrationTests(TransactionTestCase):
    def test_existing_rows_and_protected_reverse(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_has_role(relowner,'USAGE') FROM pg_class WHERE oid='catalog_vendoroffer'::regclass")
            if not cursor.fetchone()[0]:
                self.skipTest("Requires isolated migration owner")
        latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        old = [("catalog", "0007_vendor_offers")]
        MigrationExecutor(connection).migrate(old)
        owner = User.objects.create_user(email="legacy@example.invalid", password=uuid4().hex, status="active")
        vendor = register_vendor(user=owner, store_name="Legacy", commission_rate=Decimal("10")).vendor
        category = Category.objects.create(name="Paper", slug="paper")
        master = Product.objects.create(name="Book", sku="MASTER", category=category)
        offer = VendorOffer.objects.create(vendor=vendor, product=master, seller_sku="LEGACY")
        review = VendorOfferReview.objects.create(offer=offer, revision=1, submitted_by=owner)
        original = VendorOffer.objects.values().get()
        submission = VendorOfferReview.objects.values().get()
        for target in (latest, old, latest):
            MigrationExecutor(connection).migrate(target)
            self.assertEqual(VendorOffer.objects.values().get(), original)
            self.assertEqual(VendorOfferReview.objects.values().get(), submission)
        self.assertFalse(VendorOfferEvent.objects.exists())
        service.withdraw_vendor_offer(actor=owner, offer_id=offer.pk)
        with self.assertRaisesMessage(RuntimeError, "Cannot reverse catalog 0008"):
            MigrationExecutor(connection).migrate(old)
        review.refresh_from_db()
        self.assertEqual(review.status, "WITHDRAWN")
        self.assertEqual(VendorOfferEvent.objects.get().withdrawal_id, review.pk)


# Lifecycle Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL")
class LifecycleTests(TransactionTestCase):
    databases = onboarding.AdminTests.databases

    def setUp(self):
        fixture = self.fixture = onboarding.AdminTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.eligible()
        fixture.call("activate/", {})
        self.owner, self.admin = fixture.owner, fixture.staff
        _grant_permission(self.admin, service.REVIEW_OFFER)
        _grant_permission(self.admin, service.SUSPEND_OFFER)
        _grant_permission(self.admin, service.UNSUSPEND_OFFER)
        self.category = Category.objects.create(name="Books", slug="books")
        self.brand = Brand.objects.create(name="Publisher")
        self.product = Product.objects.create(name="Book", sku="BOOK", category=self.category, brand=self.brand)
        self.variant = ProductVariant.objects.create(product=self.product, sku="BOOK-H", attributes={"cover": "hard"})
        self.target = dict(product_id=self.product.pk, variant_id=self.variant.pk, seller_sku="LOCAL")
        self.draft = service.create_vendor_offer(actor=self.owner, **self.target)
        self.args = dict(actor=self.owner, offer_id=self.draft.offer_id)
        self.management = dict(actor=self.admin, vendor_id=self.draft.vendor_id, offer_id=self.draft.offer_id)
        service.submit_vendor_offer(**self.args)
        self.review = VendorOfferReview.objects.get()

    def approve(self):
        return service.decide_offer(**self.management, review_id=self.review.pk, decision="APPROVED")

    def withdraw(self):
        return service.withdraw_vendor_offer(**self.args)

    def disable(self):
        return service.deactivate_vendor_offer(**self.args)

    def enable(self):
        return service.reactivate_vendor_offer(**self.args)

    def test_withdraw_and_resubmit(self):
        before = self.review.submitted_at
        result = self.withdraw()
        self.assertEqual((result.status, result.available_actions), ("WITHDRAWN", ("resubmit",)))
        self.review.refresh_from_db()
        self.assertEqual(self.review.submitted_at, before)
        self.assertIsNone(self.review.reviewed_at)
        self.assertIsNone(self.review.reviewed_by_id)
        self.assertIsNone(self.review.rejection_reason)
        self.assertEqual(VendorOfferEvent.objects.get().actor, self.owner)
        for fn in (self.withdraw, self.approve, self.enable, self.disable):
            with self.assertRaises(VendorConflictError):
                fn()
        second = service.resubmit_vendor_offer(**self.args)
        self.assertEqual([row.status for row in second.review_history], ["PENDING_REVIEW", "WITHDRAWN"])
        self.assertEqual(second.latest_submission.revision, 2)

    def test_approved_availability_and_history(self):
        self.approve()
        decision = VendorOfferReview.objects.values().get()
        original = VendorOffer.objects.values().get()
        for fn in (self.withdraw, self.enable):
            with self.assertRaises(VendorConflictError):
                fn()
        off = self.disable()
        self.assertTrue(off.seller_disabled)
        self.assertEqual(off.available_actions, ("reactivate",))
        with self.assertRaises(VendorConflictError):
            self.disable()
        on = self.enable()
        self.assertFalse(on.seller_disabled)
        self.assertEqual(on.available_actions, ("deactivate",))
        self.assertEqual(VendorOfferReview.objects.values().get(), decision)
        self.assertEqual(VendorOffer.objects.values().get(), original)
        self.assertEqual(list(VendorOfferEvent.objects.order_by("sequence").values_list("action", flat=True)),
                         ["DEACTIVATE", "REACTIVATE"])

    def test_vendor_and_master_revalidation(self):
        self.approve()
        self.disable()
        for obj in (self.product, self.variant, self.brand, self.category):
            qs = type(obj).objects.filter(pk=obj.pk)
            qs.update(is_active=False)
            with self.assertRaises(VendorValidationError):
                self.enable()
            qs.update(is_active=True)
        self.fixture.call("suspend/", onboarding.REASON)
        with self.assertRaises(VendorConflictError):
            self.enable()
        self.assertEqual(VendorOfferEvent.objects.count(), 1)

    def test_admin_hold_independent(self):
        self.approve()
        service.set_offer_suspension(**self.management, suspended=True, reason="Policy review")
        self.assertTrue(self.disable().admin_suspended)
        with self.assertRaises(VendorConflictError):
            self.enable()
        _grant_permission(self.owner, service.SUSPEND_OFFER)
        _grant_permission(self.owner, service.UNSUSPEND_OFFER)
        with self.assertRaises(VendorPermissionError):
            service.set_offer_suspension(**(self.management | {"actor": self.owner}), suspended=False, reason="Self lift")
        service.set_offer_suspension(**self.management, suspended=False, reason="Hold cleared")
        self.assertTrue(service.get_vendor_offer(**self.args).seller_disabled)
        self.assertFalse(self.enable().seller_disabled)

    def test_scope_and_immutable_identity(self):
        staff = User.objects.create_user(email="staff@example.invalid", password=uuid4().hex, status="active")
        add_vendor_staff(actor=self.owner, vendor_id=self.draft.vendor_id, staff_user=staff)
        for fn in (service.withdraw_vendor_offer, service.deactivate_vendor_offer, service.reactivate_vendor_offer):
            with self.assertRaises(VendorPermissionError):
                fn(actor=staff, offer_id=self.draft.offer_id)
            with self.assertRaises(VendorNotFoundError):
                fn(actor=self.fixture.other, offer_id=self.draft.offer_id)
        for field in ("seller_sku", "vendor_id", "variant_id", "reviewed_by", "status", "created_at"):
            with self.assertRaises(VendorConflictError):
                service.update_vendor_offer(**self.args, changes={field: "forged"})
        self.assertFalse(VendorOfferEvent.objects.exists())

    def test_trigger_protections(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            VendorOfferReview.objects.update(status="WITHDRAWN")
        self.withdraw()
        for sql in ("DELETE FROM catalog_vendorofferevent",
                    "UPDATE catalog_vendorofferevent SET action='LIFT'",
                    "UPDATE catalog_vendorofferreview SET status='APPROVED'",
                    "UPDATE catalog_vendoroffer SET created_at=now()",
                    "UPDATE catalog_vendoroffer SET id=gen_random_uuid()"):
            with self.assertRaises(IntegrityError), transaction.atomic():
                execute(sql)

    def test_withdrawal_rollback(self):
        with patch.object(service, "_summaries", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                self.withdraw()
        self.assertFalse(VendorOfferEvent.objects.exists())
        self.review.refresh_from_db()
        self.assertEqual(self.review.status, "PENDING_REVIEW")

    def race(self, left, right):
        barrier = Barrier(2)

        def worker(fn):
            try:
                barrier.wait(timeout=15)
                fn()
                return True
            except VendorConflictError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(worker, (left, right)), [True, False])

    def test_concurrent_availability(self):
        self.approve()
        self.race(self.disable, self.disable)
        self.race(self.enable, self.enable)
        self.assertEqual(VendorOfferEvent.objects.count(), 2)

    def test_concurrent_decision_vs_withdrawal(self):
        self.race(self.withdraw, self.approve)
        self.review.refresh_from_db()
        self.assertIn(self.review.status, ("APPROVED", "WITHDRAWN"))
        self.assertEqual(VendorOfferEvent.objects.exists(), self.review.status == "WITHDRAWN")

    @contextmanager
    def role(self, role):
        original = connections["default"]
        db = original.copy()
        db.settings_dict["USER"] = role
        connections["default"] = db
        try:
            with db.cursor() as cursor:
                cursor.execute("""SELECT current_user, rolsuper, rolbypassrls, pg_has_role(relowner,'USAGE')
                                  FROM pg_roles, pg_class WHERE rolname=current_user
                                  AND pg_class.oid='catalog_vendorofferevent'::regclass""")
                self.assertEqual(cursor.fetchone(), (role, False, False, False))
            yield
        finally:
            db.close()
            connections["default"] = original

    def test_restricted_database_roles(self):
        seller = getattr(settings, "OFFER_TEST_ROLE", None)
        reviewer = getattr(settings, "OFFER_REVIEW_TEST_ROLE", None)
        if not (seller and reviewer):
            self.skipTest("Dedicated test roles required")
        with self.role(seller):
            with self.assertRaises(IntegrityError), transaction.atomic():
                execute("SELECT public.catalog_seller_event(%s,%s,'WITHDRAW',%s)",
                        [self.draft.offer_id, self.fixture.other.pk, self.review.pk])
            self.withdraw()
            service.resubmit_vendor_offer(**self.args)
            self.review = VendorOfferReview.objects.get(revision=2)
        with self.role(reviewer):
            self.approve()
            service.set_offer_suspension(**self.management, suspended=True, reason="Policy review")
            with self.assertRaises(ProgrammingError), transaction.atomic():
                execute("SELECT public.catalog_seller_event(%s,%s,'DEACTIVATE',NULL)",
                        [self.draft.offer_id, self.owner.pk])
        with self.role(seller):
            self.disable()
            with self.assertRaises(VendorConflictError):
                self.enable()
            with self.assertRaises(IntegrityError), transaction.atomic():
                execute("SELECT public.catalog_seller_event(%s,%s,'REACTIVATE',NULL)",
                        [self.draft.offer_id, self.owner.pk])
            for sql in ("UPDATE catalog_vendoroffer SET seller_sku='Y'",
                        "UPDATE catalog_vendorofferreview SET status='APPROVED'",
                        "DELETE FROM catalog_vendorofferevent",
                        "SELECT public.catalog_admin_event(NULL,1,'LIFT','x')"):
                with self.assertRaises(ProgrammingError) as error, transaction.atomic():
                    execute(sql)
                self.assertEqual(error.exception.__cause__.sqlstate, "42501")
        with self.role(reviewer):
            service.set_offer_suspension(**self.management, suspended=False, reason="Hold cleared")
        with self.role(seller):
            self.assertFalse(self.enable().seller_disabled)
