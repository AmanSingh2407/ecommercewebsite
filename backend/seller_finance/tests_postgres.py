"""Focused PostgreSQL trigger checks on synthetic finance records."""
from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from vendors.models import Vendor, VendorMembership

from .models import CommissionRule, CommissionRuleVersion, FinancialTransaction, LedgerAccount, LedgerEntry
from .services import post_transaction


# Journal Database Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL financial guards")
@override_settings(SELLER_FINANCE_INTERNAL_POSTING_ENABLED=True)
class JournalDatabaseTests(TestCase):
    databases = {"default"} if connection.vendor == "postgresql" else set()

    @classmethod
    def setUpTestData(cls):
        cls.vendor = Vendor.objects.create(store_name="Finance fixture", slug="fin-fixture",
                                           commission_rate=Decimal("0.00"))
        cls.owner = User.objects.create(email="finance-fixture@example.invalid", email_verified=True, status="active")
        VendorMembership.objects.create(vendor=cls.vendor, user=cls.owner, role="OWNER")
        cls.seller = LedgerAccount.objects.create(vendor=cls.vendor, entity_code="test", code="seller",
                                                 currency="INR", normal_side="CREDIT")
        cls.platform = LedgerAccount.objects.create(entity_code="test", code="clearing",
                                                   currency="INR", normal_side="DEBIT")

    def sources(self):
        return dict(vendor=self.vendor, entity_code="test", currency="INR", effective_at=timezone.now(),
                    source_domain="fixture", source_id=uuid4(), effect="fixture", revision=1)

    def check_posting(self):
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS fin_posting_balanced IMMEDIATE")
            cursor.execute("SET CONSTRAINTS fin_posting_balanced DEFERRED")

    def test_balance_guard_rejects_unsealed_and_unbalanced_journals(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            FinancialTransaction.objects.create(**self.sources(), fingerprint="a" * 64)
            self.check_posting()

        with self.assertRaises(IntegrityError), transaction.atomic():
            header = FinancialTransaction.objects.create(**self.sources(), fingerprint="a" * 64)
            LedgerEntry.objects.bulk_create([
                LedgerEntry(transaction=header, account=self.platform, side="DEBIT", sequence=1, amount_minor=101),
                LedgerEntry(transaction=header, account=self.seller, side="CREDIT", sequence=2, amount_minor=100),
            ])
            FinancialTransaction.objects.filter(pk=header.pk).update(sealed=True)
            self.check_posting()

    def test_sealed_journal_replays_and_rejects_mutations(self):
        args = self.sources()
        args["vendor_id"] = args.pop("vendor").pk
        legs = [(self.platform.pk, "DEBIT", "1.01"), (self.seller.pk, "CREDIT", "1.01")]
        header = post_transaction(**args, lines=legs)
        self.check_posting()
        self.assertEqual(post_transaction(**args, lines=list(reversed(legs))).pk, header.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            LedgerEntry.objects.create(transaction=header, account=self.seller,
                                       side="CREDIT", sequence=3, amount_minor=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            header.entries.update(amount_minor=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            FinancialTransaction.objects.filter(pk=header.pk).update(sealed=False)

    def test_database_rejects_foreign_currency_account(self):
        foreign = LedgerAccount.objects.create(entity_code="test", code="other", currency="USD",
                                               normal_side="DEBIT")
        with self.assertRaises(IntegrityError), transaction.atomic():
            header = FinancialTransaction.objects.create(**self.sources(), fingerprint="a" * 64)
            LedgerEntry.objects.create(transaction=header, account=foreign,
                                       side="DEBIT", sequence=1, amount_minor=100)


    def test_draft_commission_terms_require_explicit_inputs_and_are_immutable(self):
        rule = CommissionRule.objects.create(code="fixture", currency="INR", vendor=self.vendor)
        fields = dict(rule=rule, version=1, effective_from=timezone.now(),
                      agreement_reference="fixture-agreement", recorded_by=self.owner)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CommissionRuleVersion.objects.create(**fields, percentage=Decimal("1.125"))
        version = CommissionRuleVersion.objects.create(**fields, percentage=Decimal("1.125"),
                                                        basis_code="synthetic")
        with self.assertRaises(IntegrityError), transaction.atomic():
            CommissionRuleVersion.objects.filter(pk=version.pk).update(percentage=Decimal("0"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            CommissionRuleVersion.objects.create(**fields, percentage=Decimal("1.125"),
                                                 basis_code="synthetic")
