"""Seller-facing offer commands on disposable PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.db import ProgrammingError, connection, connections, transaction
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext

from accounts.models import User
from vendors import tests_admin_api as onboarding
from vendors.services import (
    VendorConflictError, VendorNotFoundError, VendorPermissionError, VendorValidationError,
    add_vendor_staff, register_vendor,
)
from vendors.tests_postgres import execute
from vendors.tests_rbac_audit import _grant_permission

from . import offer_services as service
from .models import Brand, Category, Product, ProductVariant, VendorOffer, VendorOfferReview


# Offer Services Tests
@skipUnless(connection.vendor == "postgresql", "Requires offer triggers")
class OfferServicesTests(TransactionTestCase):
    def setUp(self):
        self.owner, self.other, self.staff, self.reviewer = [
            User.objects.create_user(email=f"{name}@example.invalid", password=uuid4().hex, status="active")
            for name in ("owner", "other", "staff", "reviewer")
        ]
        self.vendor, self.second = [
            register_vendor(user=user, store_name=name, commission_rate=Decimal("10.00")).vendor
            for user, name in ((self.owner, "East"), (self.other, "West"))
        ]
        self.root = Category.objects.create(name="Home", slug="home")
        self.category = Category.objects.create(name="Mugs", slug="mugs", parent=self.root)
        self.brand = Brand.objects.create(name="Stone")
        self.product = Product.objects.create(category=self.category, brand=self.brand, name="Cup", sku="CUP")
        self.variant = ProductVariant.objects.create(product=self.product, sku="RED", attributes={"color": "red"})
        self.target = dict(product_id=self.product.pk, variant_id=self.variant.pk)
        # Isolate offer behavior. A separate integration test exercises the full real gate.
        self.gate = self.enterContext(patch.object(service.lifecycle, "can_vendor_sell"))
        self.gate.return_value.can_sell = True

    def create(self, sku=" local ", actor=None):
        return service.create_vendor_offer(actor=actor or self.owner, seller_sku=sku, **self.target)

    def test_shared_variant_per_seller_and_sku(self):
        first, second = self.create(), self.create(actor=self.other)
        self.assertEqual(first.vendor_id, self.vendor.pk)
        self.assertEqual(second.vendor_id, self.second.pk)
        self.assertNotEqual(first.offer_id, second.offer_id)
        self.assertEqual(first.seller_sku, "LOCAL")
        self.assertEqual(first.status, "DRAFT")
        self.assertEqual(first.available_actions, ("submit",))
        with self.assertRaises(VendorConflictError) as error:
            self.create("local")
        self.assertEqual(error.exception.code, "DUPLICATE_VENDOR_SKU")
        self.assertEqual(service.list_vendor_offers(actor=self.owner), (first,))

    def test_invalid_targets_and_sku(self):
        other = Product.objects.create(category=self.category, name="Glass", sku="GLASS")
        for invalid in (dict(product_id=uuid4()), dict(variant_id=uuid4()), dict(product_id=other.pk),
                        dict(product_id="bad"), dict(seller_sku="  "), dict(seller_sku=1),
                        dict(seller_sku="x"*101), dict(seller_sku="x\x00")):
            with self.subTest(invalid=invalid), self.assertRaises(VendorValidationError):
                service.create_vendor_offer(actor=self.owner, **(self.target | {"seller_sku": "X"} | invalid))
        self.assertFalse(VendorOffer.objects.exists())

    def test_discovery_and_visibility_recheck(self):
        draft = self.create()
        args = dict(actor=self.owner, product_id=self.product.pk)
        rows = service.search_available_master_products(actor=self.owner, search="cuP")
        self.assertEqual([r["id"] for r in rows], [self.product.pk])
        self.assertNotIn("LOCAL", str(service.get_master_product_details(**args)))
        self.assertEqual(service.list_available_product_variants(**args)[0]["id"], self.variant.pk)
        for record in (self.variant, self.product, self.brand, self.category, self.root):
            qs = type(record).objects.filter(pk=record.pk)
            qs.update(is_active=False)
            if record is self.variant:
                self.assertEqual(service.list_available_product_variants(**args), ())
            else:
                self.assertEqual(service.search_available_master_products(actor=self.owner), ())
                with self.assertRaises(VendorNotFoundError):
                    service.get_master_product_details(**args)
            with self.assertRaises(VendorValidationError):
                self.create("BLOCKED")
            with self.assertRaises(VendorValidationError):
                service.submit_vendor_offer(actor=self.owner, offer_id=draft.offer_id)
            self.assertFalse(service.get_vendor_offer(actor=self.owner, offer_id=draft.offer_id).available_actions)
            qs.update(is_active=True)
        self.assertFalse(VendorOfferReview.objects.exists())

    def test_isolation_and_staff(self):
        draft = self.create()
        self.staff.is_staff = True
        self.staff.save(update_fields=["is_staff"])
        add_vendor_staff(actor=self.owner, vendor_id=self.vendor.pk, staff_user=self.staff)
        _grant_permission(self.staff, "catalog.product.update")
        for user in (self.staff, self.reviewer):
            with self.assertRaises(VendorPermissionError):
                self.create(actor=user)
            with self.assertRaises(VendorPermissionError):
                service.search_available_master_products(actor=user)
        with self.assertRaises(VendorPermissionError):
            service.create_vendor_offer(actor=self.owner, vendor_id=self.second.pk, seller_sku="X", **self.target)
        for action in (service.get_vendor_offer, service.get_vendor_offer_review_history,
                       service.submit_vendor_offer, service.resubmit_vendor_offer):
            with self.assertRaises(VendorNotFoundError):
                action(actor=self.other, offer_id=draft.offer_id)

    def test_protected_fields_and_unsupported_transitions(self):
        draft = self.create()
        args = dict(actor=self.owner, offer_id=draft.offer_id)
        for field in ("seller_sku", "product_id", "variant_id", "vendor_id", "status", "reviewed_by",
                      "submitted_at", "reviewed_at", "rejection_reason"):
            with self.assertRaises(VendorConflictError):
                service.update_vendor_offer(**args, changes={field: "forged"})
        for action in (service.withdraw_vendor_offer, service.deactivate_vendor_offer,
                       service.reactivate_vendor_offer, service.resubmit_vendor_offer):
            with self.assertRaises(VendorConflictError):
                action(**args)
        self.assertEqual(service.get_vendor_offer_status(**args), draft)

    def test_submission_rejection_and_resubmission(self):
        draft = self.create()
        args = dict(actor=self.owner, offer_id=draft.offer_id)
        pending = service.submit_vendor_offer(**args)
        self.assertEqual(pending.status, "PENDING_REVIEW")
        self.assertEqual(pending.available_actions, ("withdraw",))
        with self.assertRaises(VendorConflictError):
            service.submit_vendor_offer(**args)
        _grant_permission(self.reviewer, service.REVIEW_OFFER)
        def decide(decision, reason=None):
            row = VendorOfferReview.objects.get(status="PENDING_REVIEW")
            service.decide_offer(actor=self.reviewer, vendor_id=self.vendor.pk, offer_id=draft.offer_id,
                                 review_id=row.pk, decision=decision, rejection_reason=reason)
        decide("REJECTED", "Incorrect edition")
        rejected = service.get_vendor_offer_status(**args)
        self.assertEqual(rejected.available_actions, ("resubmit",))
        self.assertEqual(rejected.latest_submission.rejection_reason, "Incorrect edition")
        self.assertNotIn("reviewed_by", str(asdict(rejected)))
        with self.assertRaises(VendorConflictError):
            service.submit_vendor_offer(**args)
        resubmitted = service.resubmit_vendor_offer(**args)
        self.assertEqual(resubmitted.latest_submission.revision, 2)
        decide("APPROVED")
        history = service.get_vendor_offer_review_history(**args)
        self.assertEqual([r.status for r in history], ["APPROVED", "REJECTED"])
        self.assertEqual(history[-1], rejected.latest_submission)
        for command in (service.submit_vendor_offer, service.resubmit_vendor_offer):
            with self.assertRaises(VendorConflictError):
                command(**args)

    def test_suspended_and_closed(self):
        draft = self.create()
        self.gate.side_effect = self._real_gate
        for status in ("SUSPENDED", "CLOSED"):
            execute("UPDATE vendors_vendor SET status=%s WHERE id=%s", [status, self.vendor.pk])
            with self.assertRaises(VendorConflictError):
                self.create("X")
            with self.assertRaises(VendorConflictError):
                service.submit_vendor_offer(actor=self.owner, offer_id=draft.offer_id)
            self.assertFalse(service.list_vendor_offers(actor=self.owner)[0].available_actions)

    _real_gate = staticmethod(service.lifecycle.can_vendor_sell)

    def test_sensitive_rejection_is_omitted(self):
        draft = self.create()
        args = dict(actor=self.owner, offer_id=draft.offer_id)
        service.submit_vendor_offer(**args)
        _grant_permission(self.reviewer, service.REVIEW_OFFER)
        service.decide_offer(actor=self.reviewer, vendor_id=self.vendor.pk, offer_id=draft.offer_id,
                             review_id=VendorOfferReview.objects.get().pk, decision="REJECTED",
                             rejection_reason="Contact 1234567890")
        self.assertIsNone(service.get_vendor_offer_review_history(**args)[0].rejection_reason)

    def test_batched_list(self):
        first = self.create()
        service.submit_vendor_offer(actor=self.owner, offer_id=first.offer_id)
        with CaptureQueriesContext(connection) as one:
            service.list_vendor_offers(actor=self.owner)
        for index in range(5):
            self.create(str(index))
        self.gate.reset_mock()
        with CaptureQueriesContext(connection) as many:
            self.assertEqual(len(service.list_vendor_offers(actor=self.owner)), 6)
        self.assertEqual(len(one), len(many))
        self.gate.assert_called_once_with(self.vendor.pk)

    def test_rollback_after_insert(self):
        with patch.object(service, "_summary", side_effect=RuntimeError("interrupt")):
            with self.assertRaises(RuntimeError):
                self.create()
        self.assertFalse(VendorOffer.objects.exists())
        draft = self.create()
        with patch.object(service, "_summary", side_effect=RuntimeError("interrupt")):
            with self.assertRaises(RuntimeError):
                service.submit_vendor_offer(actor=self.owner, offer_id=draft.offer_id)
        self.assertFalse(VendorOfferReview.objects.exists())

    def race(self, fn):
        barrier = Barrier(2)
        def worker(_):
            try:
                barrier.wait(timeout=10)
                return fn().status
            except VendorConflictError as exc:
                return exc.code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(2) as pool:
            return list(pool.map(worker, range(2)))

    def test_concurrent_creation(self):
        self.assertCountEqual(self.race(self.create), ["DRAFT", "DUPLICATE_VENDOR_SKU"])
        self.assertEqual(VendorOffer.objects.count(), 1)

    def test_concurrent_submission(self):
        draft = self.create()
        self.assertCountEqual(self.race(lambda: service.submit_vendor_offer(
            actor=self.owner, offer_id=draft.offer_id)), ["PENDING_REVIEW", "REVIEW_PENDING"])
        self.assertEqual(VendorOfferReview.objects.count(), 1)


# Restricted Offer Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL")
class RestrictedOfferTests(TransactionTestCase):
    databases = onboarding.AdminTests.databases

    def test_real_eligibility_and_separate_seller_role(self):
        role = getattr(settings, "OFFER_TEST_ROLE", None)
        if not role:
            self.skipTest("Set OFFER_TEST_ROLE in isolated settings for column-grant verification")
        fixture = onboarding.AdminTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.eligible()
        fixture.call("activate/", {})
        category = Category.objects.create(name="Books", slug="books")
        product = Product.objects.create(category=category, name="Novel", sku="NOVEL")
        original = connections["default"]
        writer = original.copy()
        writer.settings_dict["USER"] = role
        connections["default"] = writer
        try:
            with writer.cursor() as cursor:
                cursor.execute("""SELECT current_user, rolsuper, rolbypassrls, pg_has_role(relowner, 'USAGE')
                                  FROM pg_roles, pg_class WHERE rolname=current_user
                                  AND pg_class.oid = 'catalog_vendoroffer'::regclass""")
                self.assertEqual(cursor.fetchone(), (role, False, False, False))
            draft = service.create_vendor_offer(actor=fixture.owner, product_id=product.pk, seller_sku="BOOK")
            args = dict(actor=fixture.owner, offer_id=draft.offer_id)
            self.assertEqual(service.submit_vendor_offer(**args).status, "PENDING_REVIEW")
            self.assertEqual(service.get_vendor_offer(**args).latest_submission.revision, 1)
            for sql in ("UPDATE catalog_vendoroffer SET vendor_id=NULL",
                        "UPDATE catalog_vendorofferreview SET status='APPROVED'",
                        "DELETE FROM catalog_vendorofferreview", "UPDATE catalog_product SET is_active=false"):
                with self.assertRaises(ProgrammingError) as error, transaction.atomic():
                    execute(sql + " WHERE false")
                self.assertEqual(error.exception.__cause__.sqlstate, "42501")
        finally:
            writer.close()
            connections["default"] = original
