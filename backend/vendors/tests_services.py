"""Focused unit and PostgreSQL integration tests for vendors/services.py (MV-1F.1)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import connection, connections, transaction
from django.test import SimpleTestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import User
from vendors.models import (
    MembershipRole,
    SellerAgreement,
    SellerAgreementAcceptance,
    Vendor,
    VendorEvent,
    VendorMembership,
    VendorStatus,
    VendorStatusHistory,
)
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorValidationError,
    _validate_commission_rate,
    accept_seller_agreement,
    add_vendor_staff,
    get_current_seller_agreement,
    get_current_vendor_membership,
    get_vendor_members,
    get_vendor_profile,
    has_accepted_current_agreement,
    register_vendor,
    revoke_vendor_staff,
    update_vendor_profile,
)


# Vendor Service Validation Unit Tests
class VendorServiceValidationUnitTests(SimpleTestCase):
    def test_commission_rate_validation_no_default(self):
        self.assertEqual(_validate_commission_rate(Decimal("0.00")), Decimal("0.00"))
        self.assertEqual(_validate_commission_rate(Decimal("12.50")), Decimal("12.50"))
        self.assertEqual(_validate_commission_rate(Decimal("100.00")), Decimal("100.00"))
        for bad in (None, Decimal("-0.01"), Decimal("100.01"), 12.5, True, Decimal("12.345"), "abc"):
            with self.subTest(bad=bad):
                with self.assertRaises(VendorValidationError):
                    _validate_commission_rate(bad)

    def test_vendor_save_rejects_commission_rate_update_field(self):
        v = Vendor(id=uuid4(), store_name="Test", slug="test", commission_rate=Decimal("10.00"))
        v._state.adding = False
        with self.assertRaises(ValidationError):
            v.save(update_fields=["commission_rate"])


# Vendor Onboarding Postgres Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity migrations")
class VendorOnboardingPostgresTests(TransactionTestCase):
    def setUp(self):
        self.owner_a = User.objects.create_user(email="f1_owner_a@example.invalid", password="x", status="active")
        self.owner_b = User.objects.create_user(email="f1_owner_b@example.invalid", password="x", status="active")
        self.staff_1 = User.objects.create_user(email="f1_staff1@example.invalid", password="x", status="active")
        self.staff_2 = User.objects.create_user(email="f1_staff2@example.invalid", password="x", status="active")
        self.inactive_user = User.objects.create_user(email="f1_inactive@example.invalid", password="x", status="inactive")

    def test_register_vendor_idempotency_slug_commission_and_rollback(self):
        op_id = uuid4()
        res = register_vendor(
            user=self.owner_a,
            store_name="  MindManthan Demo Store  ",
            slug="  MindManthan-Demo-Store  ",
            commission_rate=Decimal("12.50"),
            operation_id=op_id,
        )
        self.assertFalse(res.was_duplicate)
        self.assertEqual(res.vendor.status, VendorStatus.PENDING)
        self.assertEqual(res.vendor.store_name, "MindManthan Demo Store")
        self.assertEqual(res.vendor.slug, "mindmanthan-demo-store")
        self.assertEqual(res.vendor.commission_rate, Decimal("12.50"))
        self.assertEqual(res.owner_membership.role, MembershipRole.OWNER)
        self.assertEqual(res.history_event.event, VendorEvent.REGISTERED)
        self.assertEqual(res.history_event.sequence, 1)

        # Idempotent replay with same operation_id returns existing vendor.
        replay = register_vendor(
            user=self.owner_a,
            store_name="MindManthan Demo Store",
            slug="mindmanthan-demo-store",
            commission_rate=Decimal("12.50"),
            operation_id=op_id,
        )
        self.assertTrue(replay.was_duplicate)
        self.assertEqual(replay.vendor.pk, res.vendor.pk)

        # Different operation_id for same user fails with ACTIVE_AFFILIATION_EXISTS.
        with self.assertRaises(VendorConflictError) as aff_err:
            register_vendor(user=self.owner_a, store_name="Second Store", commission_rate=Decimal("10.00"))
        self.assertEqual(aff_err.exception.code, "ACTIVE_AFFILIATION_EXISTS")

        # Duplicate slug by another user fails with DUPLICATE_SLUG.
        with self.assertRaises(VendorConflictError) as slug_err:
            register_vendor(
                user=self.owner_b,
                store_name="Other Store",
                slug="mindmanthan-demo-store",
                commission_rate=Decimal("10.00"),
            )
        self.assertEqual(slug_err.exception.code, "DUPLICATE_SLUG")

        # Ineligible user rejected.
        with self.assertRaises(VendorPermissionError):
            register_vendor(user=self.inactive_user, store_name="Blocked", commission_rate=Decimal("5.00"))

        # Transaction rollback leaves zero partial rows.
        try:
            with transaction.atomic():
                register_vendor(
                    user=self.owner_b,
                    store_name="Rollback Store",
                    slug="rollback-store-f1",
                    commission_rate=Decimal("8.00"),
                )
                raise RuntimeError("force_rollback")
        except RuntimeError:
            pass
        self.assertFalse(Vendor.objects.filter(slug="rollback-store-f1").exists())
        self.assertIsNone(get_current_vendor_membership(user=self.owner_b))

    def test_membership_staff_last_owner_cross_vendor_and_profile(self):
        reg_a = register_vendor(user=self.owner_a, store_name="Store A", slug="store-a-f1", commission_rate=Decimal("10.00"))
        reg_b = register_vendor(user=self.owner_b, store_name="Store B", slug="store-b-f1", commission_rate=Decimal("15.00"))

        # Add staff (owner only).
        staff_m = add_vendor_staff(actor=self.owner_a, vendor_id=reg_a.vendor.pk, staff_user=self.staff_1)
        self.assertEqual(staff_m.role, MembershipRole.STAFF)
        self.assertEqual(len(get_vendor_members(actor=self.owner_a, vendor_id=reg_a.vendor.pk)), 2)

        # Self-add, staff-adding-staff, and cross-vendor access denied.
        with self.assertRaises(VendorConflictError):
            add_vendor_staff(actor=self.owner_a, vendor_id=reg_a.vendor.pk, staff_user=self.owner_a)
        with self.assertRaises(VendorPermissionError):
            add_vendor_staff(actor=self.staff_1, vendor_id=reg_a.vendor.pk, staff_user=self.staff_2)
        with self.assertRaises(VendorPermissionError):
            add_vendor_staff(actor=self.owner_b, vendor_id=reg_a.vendor.pk, staff_user=self.staff_2)
        with self.assertRaises(VendorConflictError):
            add_vendor_staff(actor=self.owner_b, vendor_id=reg_b.vendor.pk, staff_user=self.staff_1)

        # Cannot revoke OWNER (last owner protection).
        with self.assertRaises(VendorPermissionError) as last_err:
            revoke_vendor_staff(actor=self.owner_a, vendor_id=reg_a.vendor.pk, membership_id=reg_a.owner_membership.pk)
        self.assertEqual(last_err.exception.code, "LAST_OWNER_PROTECTED")

        # Cross-vendor revoke denied.
        with self.assertRaises(VendorPermissionError):
            revoke_vendor_staff(actor=self.owner_b, vendor_id=reg_a.vendor.pk, membership_id=staff_m.pk)

        # Owner revokes staff -> MEMBER_REVOKED recorded, staff loses access.
        revoked = revoke_vendor_staff(actor=self.owner_a, vendor_id=reg_a.vendor.pk, membership_id=staff_m.pk)
        self.assertIsNotNone(revoked.revoked_at)
        with self.assertRaises(VendorConflictError):
            revoke_vendor_staff(actor=self.owner_a, vendor_id=reg_a.vendor.pk, membership_id=staff_m.pk)
        with self.assertRaises(VendorPermissionError):
            get_vendor_profile(actor=self.staff_1, vendor_id=reg_a.vendor.pk)

        # Profile read/update allowed for approved fields only; forbidden fields rejected.
        prof = update_vendor_profile(
            actor=self.owner_a,
            vendor_id=reg_a.vendor.pk,
            updates={"store_name": "  Store A Updated  ", "slug": "store-a-updated"},
        )
        self.assertEqual(prof.store_name, "Store A Updated")
        self.assertEqual(prof.slug, "store-a-updated")
        self.assertEqual(prof.commission_rate, Decimal("10.00"))

        for bad_update in (
            {"commission_rate": Decimal("1.00")},
            {"status": VendorStatus.ACTIVE},
            {"store_name": "Hack", "commission_rate": Decimal("0.00")},
            {"owner": self.owner_b.pk},
        ):
            with self.subTest(bad_update=bad_update):
                with self.assertRaises(VendorPermissionError):
                    update_vendor_profile(actor=self.owner_a, vendor_id=reg_a.vendor.pk, updates=bad_update)

        # History sequence is strictly contiguous across REGISTERED -> MEMBER_GRANTED -> MEMBER_REVOKED.
        events = list(
            VendorStatusHistory.objects.filter(vendor_id=reg_a.vendor.pk)
            .order_by("sequence")
            .values_list("sequence", "event")
        )
        self.assertEqual(
            events,
            [(1, VendorEvent.REGISTERED), (2, VendorEvent.MEMBER_GRANTED), (3, VendorEvent.MEMBER_REVOKED)],
        )

    def test_seller_agreement_acceptance_and_duplicate_protection(self):
        reg = register_vendor(user=self.owner_a, store_name="Agree Store", slug="agree-store-f1", commission_rate=Decimal("10.00"))
        add_vendor_staff(actor=self.owner_a, vendor_id=reg.vendor.pk, staff_user=self.staff_1)

        t1 = timezone.now() + timedelta(seconds=10)
        t2 = t1 + timedelta(minutes=5)
        ag_old = SellerAgreement.objects.create(version="v1.0", object_ref=f"agr_{uuid4().hex}", digest="1" * 64, effective_at=t1)
        ag_cur = SellerAgreement.objects.create(version="v2.0", object_ref=f"agr_{uuid4().hex}", digest="2" * 64, effective_at=t2)
        as_of = t2 + timedelta(seconds=10)

        self.assertEqual(get_current_seller_agreement(as_of=as_of).pk, ag_cur.pk)
        self.assertFalse(has_accepted_current_agreement(vendor_id=reg.vendor.pk, as_of=as_of))

        # Staff cannot accept agreement.
        with self.assertRaises(VendorPermissionError):
            accept_seller_agreement(actor=self.staff_1, vendor_id=reg.vendor.pk, as_of=as_of)

        # Outdated agreement cannot be accepted.
        with self.assertRaises(VendorValidationError):
            accept_seller_agreement(actor=self.owner_a, vendor_id=reg.vendor.pk, agreement_id=ag_old.pk, as_of=as_of)

        # Owner accepts current agreement.
        acc = accept_seller_agreement(actor=self.owner_a, vendor_id=reg.vendor.pk, agreement_version="v2.0", as_of=as_of)
        self.assertEqual(acc.agreement_id, ag_cur.pk)
        self.assertTrue(has_accepted_current_agreement(vendor_id=reg.vendor.pk, as_of=as_of))

        # Duplicate acceptance rejected.
        with self.assertRaises(VendorConflictError) as dup_err:
            accept_seller_agreement(actor=self.owner_a, vendor_id=reg.vendor.pk, as_of=as_of)
        self.assertEqual(dup_err.exception.code, "DUPLICATE_ACCEPTANCE")
        self.assertEqual(SellerAgreementAcceptance.objects.filter(membership_id=reg.owner_membership.pk).count(), 1)

    def test_concurrent_registration_and_history_sequencing(self):
        # 4 threads racing same user -> exactly 1 succeeds, 3 fail with ACTIVE_AFFILIATION_EXISTS.
        barrier_u = Barrier(4)
        def race_user(idx):
            try:
                barrier_u.wait(timeout=10)
                register_vendor(user=self.owner_a, store_name=f"Race {idx}", slug=f"race-u-{idx}", commission_rate=Decimal("10.00"))
                return "OK"
            except VendorConflictError as exc:
                return exc.code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as pool:
            res_u = list(pool.map(race_user, range(4)))
        self.assertEqual(res_u.count("OK"), 1)
        self.assertEqual(res_u.count("ACTIVE_AFFILIATION_EXISTS"), 3)

        # 2 threads racing same vendor adding different staff -> contiguous unique sequences (2, 3).
        vendor_id = Vendor.objects.get().pk
        barrier_s = Barrier(2)
        def add_one(u):
            try:
                barrier_s.wait(timeout=10)
                add_vendor_staff(actor=self.owner_a, vendor_id=vendor_id, staff_user=u)
                return "OK"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            res_s = list(pool.map(add_one, [self.staff_1, self.staff_2]))
        self.assertEqual(res_s, ["OK", "OK"])
        seqs = list(VendorStatusHistory.objects.filter(vendor_id=vendor_id).order_by("sequence").values_list("sequence", flat=True))
        self.assertEqual(seqs, [1, 2, 3])
