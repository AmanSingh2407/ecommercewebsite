"""Prepared for isolated test databases after MV-1D. No real evidence or provider calls."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db.models.functions import Now
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from accounts.models import User
from .models import (
    SellerAgreement, SellerAgreementAcceptance, Vendor, VendorBankAccount,
    VendorDocument, VendorKYC, VendorMembership, VendorStatusHistory,
)


# Schema Guard Tests
class SchemaGuardTests(SimpleTestCase):
    def test_sensitive_instance_and_bulk_writes_disabled(self):
        for model in (VendorKYC, VendorDocument, VendorBankAccount):
            with self.subTest(model=model.__name__):
                row = model()
                for action in (row.save, row.save_base, row.delete, model.objects.all().delete):
                    with self.assertRaises(ValidationError):
                        action()
                with self.assertRaises(ValidationError):
                    model.objects.bulk_create([row])
                with self.assertRaises(ValidationError):
                    model.objects.update(id=uuid4())
                with self.assertRaises(ValidationError):
                    model.objects.bulk_update([row], ["state"])

    def test_no_admin_or_sensitive_string_representation(self):
        for row in (VendorKYC(trade_name="private-demo"), VendorDocument(object_ref="private-demo"),
                    VendorBankAccount(evidence_ref="private-demo"), VendorStatusHistory(reason="private-demo")):
            self.assertFalse(admin.site.is_registered(type(row)))
            self.assertNotIn("private-demo", str(row))
            self.assertNotIn("private-demo", repr(row))

    def test_document_reference_cannot_be_a_media_url(self):
        field = VendorDocument._meta.get_field("object_ref")
        for ref in ("/media/proof.pdf", "https://example.invalid/private", "../proof"):
            with self.assertRaises(ValidationError):
                field.clean(ref, None)

    def test_invalid_revision(self):
        for number in (0, -1):
            with self.assertRaises(ValidationError):
                VendorKYC(revision=number).clean()

    def test_revision_uniqueness_and_open_slot(self):
        rules = {rule.name: rule for rule in VendorKYC._meta.constraints}
        self.assertEqual(rules["kyc_vendor_revision"].fields, ("vendor", "revision"))
        self.assertEqual(rules["kyc_vendor_id_pair"].fields, ("vendor", "id"))
        self.assertEqual(rules["kyc_one_open"].fields, ("vendor",))
        self.assertEqual(
            set(dict(rules["kyc_one_open"].condition.children)["state__in"]),
            {"DRAFT", "SUBMITTED", "REVIEWING"},
        )

    def test_terminal_decisions_share_one_slot(self):
        rules = {rule.name: rule for rule in VendorStatusHistory._meta.constraints}
        decision = rules["kyc_terminal_event"]
        self.assertEqual(decision.fields, ("kyc",))
        self.assertEqual(
            set(dict(decision.condition.children)["event__in"]),
            {"APPROVED", "REJECTED", "WITHDRAWN", "CHANGES_REQUESTED"},
        )

    def test_reviewed_revision_cannot_be_edited(self):
        frozen = VendorKYC(vendor_id=uuid4(), revision=1, state="APPROVED")
        edited = VendorKYC(pk=frozen.pk, vendor_id=frozen.vendor_id, revision=1, trade_name="Change")
        edited._state.adding = False
        with patch.object(VendorKYC.objects, "get", return_value=frozen):
            with self.assertRaises(ValidationError):
                edited.clean()

    def test_submitted_profile_is_frozen(self):
        prior = VendorKYC(vendor_id=uuid4(), revision=1, state="SUBMITTED")
        edited = VendorKYC(pk=prior.pk, vendor_id=prior.vendor_id, revision=1, trade_name="Change")
        edited._state.adding = False
        with patch.object(VendorKYC.objects, "get", return_value=prior):
            with self.assertRaises(ValidationError):
                edited.clean()

    def test_invalid_status_choices(self):
        for model, name in ((Vendor, "status"), (VendorKYC, "state"), (VendorMembership, "role"),
                            (VendorBankAccount, "state"), (VendorDocument, "state"),
                            (VendorStatusHistory, "event")):
            with self.assertRaises(ValidationError):
                model._meta.get_field(name).clean("UNKNOWN", None)

    def test_private_receipt_writes_disabled(self):
        with self.assertRaises(ValidationError):
            VendorStatusHistory(receipt_ref="private-demo").clean()

    def test_vendor_store_identity_and_commission_validation(self):
        # No hardcoded default commission_rate
        self.assertIsNone(Vendor().commission_rate)
        # Valid normalization
        v = Vendor(store_name="  MindManthan Shop  ", slug="  MindManthan-Shop  ", commission_rate=Decimal("12.50"))
        v.clean()
        self.assertEqual(v.store_name, "MindManthan Shop")
        self.assertEqual(v.slug, "mindmanthan-shop")
        # Boundary commissions allowed
        for rate in (Decimal("0.00"), Decimal("100.00")):
            Vendor(store_name="Shop", slug="shop", commission_rate=rate).clean()
        # Out-of-range commissions rejected
        for rate in (Decimal("-0.01"), Decimal("100.01")):
            with self.assertRaises(ValidationError):
                Vendor(store_name="Shop", slug="shop", commission_rate=rate).clean()
        # Blank store_name / slug rejected
        for bad in ("", "   "):
            with self.assertRaises(ValidationError):
                Vendor(store_name=bad).clean()
            with self.assertRaises(ValidationError):
                Vendor(slug=bad).clean()
        with self.assertRaises(ValidationError):
            Vendor(slug="!!!").clean()

    def test_vendor_document_review_constraints_declared(self):
        names = {c.name for c in VendorDocument._meta.constraints}
        self.assertIn("vendor_doc_rejection_reason", names)
        self.assertIn("vendor_doc_review_audit", names)
        self.assertNotIn("sensitive-text", repr(VendorDocument(rejection_reason="sensitive-text")))

    def test_timestamp_db_defaults_on_all_vendor_models(self):
        for model in (
            Vendor, VendorMembership, VendorKYC, VendorDocument,
            VendorBankAccount, SellerAgreement, SellerAgreementAcceptance, VendorStatusHistory,
        ):
            for fname in ("created_at", "updated_at"):
                field = model._meta.get_field(fname)
                self.assertIsInstance(field.db_default, Now, f"{model.__name__}.{fname} missing Now() db_default")


# Vendor Integrity Tests
class VendorIntegrityTests(TestCase):
    """Requires isolated migrated tables. Owner creation must share the vendor transaction."""

    def setUp(self):
        self.user = User.objects.create(email="owner@example.invalid", email_verified=True)
        self.other = User.objects.create(email="other@example.invalid", email_verified=True)
        self.vendor = Vendor.objects.create(
            store_name="Owner Store", slug="owner-store", commission_rate=Decimal("10.00"),
        )
        self.owner = VendorMembership.objects.create(vendor=self.vendor, user=self.user, role="OWNER")

    def test_identity_and_duplicate_primary_key(self):
        self.assertEqual(self.vendor.status, "PENDING")
        with self.assertRaises(ValidationError):
            Vendor(
                id=self.vendor.id, store_name="Dup Store", slug="dup-store", commission_rate=Decimal("5.00"),
            ).save()

    def test_duplicate_owner(self):
        with self.assertRaises(ValidationError):
            VendorMembership.objects.create(vendor=self.vendor, user=self.other, role="OWNER")

    def test_no_direct_activation(self):
        self.vendor.status = "ACTIVE"
        with self.assertRaises(ValidationError):
            self.vendor.save()

    def test_duplicate_current_affiliation(self):
        second = Vendor.objects.create(
            store_name="Second Store", slug="second-store", commission_rate=Decimal("10.00"),
        )
        VendorMembership.objects.create(vendor=second, user=self.other, role="OWNER")
        for vendor in (self.vendor, second):
            with self.assertRaises(ValidationError):
                VendorMembership.objects.create(vendor=vendor, user=self.user, role="STAFF")

    def test_membership_cannot_change_user(self):
        self.owner.user = self.other
        with self.assertRaises(ValidationError):
            self.owner.save()

    def test_revocation_is_final(self):
        member = VendorMembership.objects.create(vendor=self.vendor, user=self.other, role="STAFF")
        member.revoked_at = timezone.now()
        member.save()
        member.revoked_at = None
        with self.assertRaises(ValidationError):
            member.save()

    def test_agreement_acceptance_unique_and_owner_only(self):
        terms = SellerAgreement.objects.create(
            version="demo", object_ref="demo-terms", digest="a" * 64,
            effective_at=timezone.now() + timedelta(days=1),
        )
        with patch("vendors.models.timezone.now", return_value=terms.effective_at):
            SellerAgreementAcceptance.objects.create(agreement=terms, membership=self.owner)
            with self.assertRaises(ValidationError):
                SellerAgreementAcceptance.objects.create(agreement=terms, membership=self.owner)
            staff = VendorMembership.objects.create(vendor=self.vendor, user=self.other, role="STAFF")
            with self.assertRaises(ValidationError):
                SellerAgreementAcceptance.objects.create(agreement=terms, membership=staff)

    def test_foreign_membership_subject_rejected(self):
        second = Vendor.objects.create(
            store_name="Second Store", slug="second-store", commission_rate=Decimal("10.00"),
        )
        VendorMembership.objects.create(vendor=second, user=self.other, role="OWNER")
        with self.assertRaises(ValidationError):
            VendorStatusHistory(vendor=second, event="MEMBER_GRANTED", subject_id=self.owner.pk).clean()

    def test_history_checks_both_revision_and_vendor(self):
        revision = uuid4()
        history = VendorStatusHistory(vendor=self.vendor, kyc_id=revision, event="REVIEW_STARTED")
        with patch.object(VendorKYC.objects, "filter") as lookup:
            lookup.return_value.exists.return_value = False
            with self.assertRaises(ValidationError):
                history.clean()
            lookup.assert_called_once_with(pk=revision, vendor_id=self.vendor.pk)

    def test_history_append_only_and_unique_sequence(self):
        event = VendorStatusHistory.objects.create(
            vendor=self.vendor, actor=self.user, origin="HUMAN", event="REGISTERED",
            operation_id=uuid4(), sequence=1,
        )
        with self.assertRaises(ValidationError):
            event.save()
        with self.assertRaises(ValidationError):
            event.delete()
        with self.assertRaises(ValidationError):
            VendorStatusHistory.objects.filter(pk=event.pk).update(sequence=2)
        with self.assertRaises(ValidationError):
            VendorStatusHistory.objects.create(
                vendor=self.vendor, actor=self.user, origin="HUMAN", event="MEMBER_GRANTED",
                operation_id=uuid4(), sequence=1,
            )

    def test_system_cannot_reactivate(self):
        with self.assertRaises(ValidationError):
            VendorStatusHistory.objects.create(
                vendor=self.vendor, origin="SYSTEM", event="REACTIVATED", reason="REVIEW",
                operation_id=uuid4(), sequence=1,
            )
