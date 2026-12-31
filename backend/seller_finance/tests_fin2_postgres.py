"""Focused FIN-2 database enforcement tests with synthetic records."""
from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from cart.models import Cart
from checkout.models import MarketplaceCheckoutFulfillmentGroup, MarketplaceCheckoutSession
from orders.models import Order, VendorSubOrder
from vendors.models import Vendor, VendorBankAccount, VendorKYC, VendorMembership
from vendors.tests_postgres import insert
from warehouses.models import Warehouse

from . import projections, workflows
from .models import LedgerAccount, PayoutReconciliation, PayoutRequest, SellerSettlement, SettlementItem
from .services import post_transaction


# Finance Workflow Database Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL finance guards")
@override_settings(SELLER_FINANCE_INTERNAL_POSTING_ENABLED=True)
class FinanceWorkflowDatabaseTests(TestCase):
    databases = {"default"} if connection.vendor == "postgresql" else set()

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create(email="finance2-owner@example.invalid", email_verified=True, status="active")
        cls.actor = User.objects.create(email="finance2-admin@example.invalid", email_verified=True, status="active")
        cls.vendor = Vendor.objects.create(store_name="Finance 2 fixture", slug="fin2-fixture",
                                           commission_rate=Decimal("0"))
        VendorMembership.objects.create(vendor=cls.vendor, user=cls.owner, role="OWNER")
        cls.seller = LedgerAccount.objects.create(vendor=cls.vendor, entity_code="testing", currency="INR",
                                                 code="seller", normal_side="CREDIT")
        cls.platform = LedgerAccount.objects.create(entity_code="testing", currency="INR",
                                                   code="clearing", normal_side="DEBIT")

    def suborder(self):
        warehouse = insert(Warehouse, vendor_id=self.vendor.pk, label="Fixture warehouse",
                           contact_name=bytes(32), contact_phone=bytes(32), address_line1=bytes(32),
                           city="Fixture city", region="Fixture region", country="IN", postal_code="000001",
                           pickup=True, returns=False, default_pickup=False, default_return=False, state="PENDING")
        session = MarketplaceCheckoutSession.objects.create(
            customer=self.owner, cart=Cart.objects.create(user=self.owner), idempotency_key="fixture",
            request_fingerprint="a"*64, cart_fingerprint="b"*64, currency="INR", payment_method="COD")
        shipping = dict(shipping_method_code="fixture", shipping_method_name="Fixture",
                        estimated_min_days=1, estimated_max_days=1)
        group = MarketplaceCheckoutFulfillmentGroup.objects.create(
            session=session, vendor=self.vendor, warehouse_id=warehouse, **shipping)
        MarketplaceCheckoutSession.objects.filter(pk=session.pk).update(
            status="RESERVED", expires_at=timezone.now() + timedelta(hours=1))
        amounts = dict(mrp_total=Decimal("0"), subtotal=Decimal("0"), grand_total=Decimal("0"))
        order = Order.objects.create(
            order_scope="MARKETPLACE", checkout_session=session, customer=self.owner, currency="INR",
            payment_method="COD", customer_email=self.owner.email, idempotency_key="fixture-order",
            request_fingerprint="c"*64, **shipping, **amounts)
        return VendorSubOrder.objects.create(order=order, vendor=self.vendor, warehouse_id=warehouse,
                                            fulfillment_group=group, currency="INR", **shipping, **amounts)

    def post(self, suborder_id=None):
        return post_transaction(
            vendor_id=self.vendor.pk, entity_code="testing", currency="INR",
            source_domain="fixture", source_id=uuid4(), effect="fixture", revision=1,
            effective_at=timezone.now(), suborder_id=suborder_id,
            lines=[(self.platform.pk, "DEBIT", "1.01"), (self.seller.pk, "CREDIT", "1.01")],
        )

    def test_balance_and_statement_read_exact_sealed_evidence(self):
        header = self.post()
        with patch.object(workflows, "_require_admin_perm", return_value=self.actor):
            workflows.classify_balance_account(
                actor=self.actor, account_id=self.seller.pk, bucket="ON_HOLD", decision_reference="fixture")
        result = projections.project_balances(vendor_id=self.vendor.pk)
        self.assertEqual(result["results"][0]["buckets"], {"ON_HOLD": "1.01"})
        self.assertEqual(projections.project_balances(vendor_id=uuid4())["results"], [])
        self.assertEqual(projections.project_balances(vendor_id=self.vendor.pk, currency="USD")["results"], [])
        day = header.recorded_at.date()
        statement = projections.statement(vendor_id=self.vendor.pk, currency="INR", date_from=day, date_to=day)
        self.assertEqual([entry["amount"] for entry in statement["entries"]], ["1.01"])

    def test_settlement_claim_is_unique_until_draft_is_cancelled(self):
        sub = self.suborder()
        header = self.post(sub.pk)
        entry = header.entries.get(account=self.seller)
        args = dict(actor=self.actor, vendor_id=self.vendor.pk, entity_code="testing", currency="INR",
                    period_start=header.recorded_at - timedelta(minutes=1), cutoff=header.recorded_at + timedelta(minutes=1),
                    entry_ids=[entry.pk], reason="Fixture")
        with patch.object(workflows, "_require_admin_perm", return_value=self.actor):
            cycle = uuid4()
            first = workflows.prepare_settlement_draft(**args, cycle_id=cycle)
            self.assertEqual(workflows.prepare_settlement_draft(**args, cycle_id=cycle).pk, first.pk)
            with self.assertRaisesMessage(IntegrityError, "already claimed"):
                workflows.prepare_settlement_draft(**args, cycle_id=uuid4())
            workflows.transition_settlement(actor=self.actor, settlement_id=first.pk, target="IN_REVIEW", reason="Review")
            with self.assertRaises(IntegrityError), transaction.atomic():
                SellerSettlement.objects.filter(pk=first.pk).update(status="POSTED")
            workflows.transition_settlement(actor=self.actor, settlement_id=first.pk, target="CANCELLED", reason="Cancel")
            replacement = workflows.prepare_settlement_draft(**args, cycle_id=uuid4())
        self.assertNotEqual(replacement.pk, first.pk)
        self.assertEqual(set(first.history.values_list("status", flat=True)), {"DRAFT", "IN_REVIEW", "CANCELLED"})
        with self.assertRaises(IntegrityError), transaction.atomic():
            SettlementItem.objects.filter(settlement=first).delete()

    def _make_kyc_and_bank(
        self,
        *,
        vendor_id=None,
        vendor_status="ACTIVE",
        kyc_state="APPROVED",
        bank_state="VERIFIED",
        valid_until=None,
        revision=1,
    ):
        vid = vendor_id or self.vendor.pk
        with connection.cursor() as cur:
            cur.execute("UPDATE vendors_vendor SET status = %s WHERE id = %s", [vendor_status, vid])
        kyc = insert(
            VendorKYC,
            vendor_id=vid,
            revision=revision,
            state="DRAFT",
            legal_name=b"synthetic-legal-name",
            constitution="PROPRIETORSHIP",
            pan_cipher=bytes(32),
            pan_match=bytes(32),
            tax_path="EXEMPT",
            identity_check="PENDING",
        )
        bank = insert(
            VendorBankAccount,
            kyc_id=kyc,
            state="PENDING",
            holder_cipher=bytes(32),
            number_cipher=bytes(32),
            routing_cipher=bytes(32),
            number_match=bytes(32),
        )
        submitted_at = timezone.now() - timedelta(days=10)
        with connection.cursor() as cur:
            cur.execute(
                "UPDATE vendors_vendorkyc SET state = 'SUBMITTED', submitted_at = %s WHERE id = %s",
                [submitted_at, kyc],
            )
            cur.execute(
                "UPDATE vendors_vendorkyc SET state = 'REVIEWING', reviewer_id = %s WHERE id = %s",
                [self.actor.pk, kyc],
            )
            if bank_state != "PENDING":
                cur.execute(
                    "UPDATE vendors_vendorbankaccount SET state = %s, checked_at = %s, evidence_ref = %s WHERE id = %s",
                    [bank_state, timezone.now(), f"bank-ev-{uuid4().hex[:12]}", bank],
                )
            if kyc_state == "APPROVED":
                cur.execute(
                    "UPDATE vendors_vendorkyc SET state = 'APPROVED', identity_check = 'PASS', valid_until = %s WHERE id = %s",
                    [valid_until, kyc],
                )
        return kyc, bank

    def test_payout_identity_attempt_and_private_utr_are_immutable(self):
        _, bank = self._make_kyc_and_bank(
            vendor_status="ACTIVE",
            kyc_state="APPROVED",
            bank_state="VERIFIED",
            valid_until=timezone.now() + timedelta(days=30),
        )
        params = dict(actor=self.actor, vendor_id=self.vendor.pk, bank_account_id=bank, entity_code="testing",
                      intent_id=uuid4(), idempotency_key="fixture", currency="INR", amount="1.01")
        with patch.object(workflows, "_require_admin_perm", return_value=self.actor):
            payout = workflows.prepare_payout(**params)
            self.assertEqual(workflows.prepare_payout(**params).pk, payout.pk)
            key = uuid4()
            attempt = workflows.prepare_payout_attempt(actor=self.actor, payout_id=payout.pk, submission_key=key)
            self.assertEqual(workflows.prepare_payout_attempt(actor=self.actor, payout_id=payout.pk,
                                                             submission_key=key).pk, attempt.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            PayoutRequest.objects.create(
                vendor=self.vendor, bank_account_id=bank, intent_id=payout.intent_id, idempotency_key="other",
                amount_minor=101, currency="INR", entity_code="testing", recorded_by=self.actor)
        payload = dict(actor=self.actor, attempt_id=attempt.pk, evidence_id=uuid4(),
                       utr="synthetic-01", observed_at=timezone.now())
        with patch.object(workflows, "_require_admin_perm", return_value=self.actor):
            observation = workflows.record_payout_utr(**payload)
            self.assertEqual(workflows.record_payout_utr(**payload).pk, observation.pk)
        self.assertEqual(observation.utr, "SYNTHETIC-01")
        # Confirm UTR observation never creates a SETTLED status on PayoutRequest.
        from .evidence_views import PayoutRow
        payout.attempt_prepared = True
        payout.utr_evidence_recorded = True
        self.assertEqual(PayoutRow(payout).data["status"], "DRAFT")
        self.assertTrue(PayoutRow(payout).data["utr_evidence_recorded"])
        with self.assertRaises(IntegrityError), transaction.atomic():
            PayoutReconciliation.objects.filter(pk=observation.pk).update(utr="SYNTHETIC-02")

    def test_fin_gap_01_payout_bank_kyc_vendor_guard_and_direct_sql(self):
        other_owner = User.objects.create(
            email=f"other-owner-{uuid4().hex[:8]}@example.invalid", email_verified=True, status="active"
        )
        other_vendor = Vendor.objects.create(
            store_name="Other Vendor", slug=f"other-{uuid4().hex[:8]}", commission_rate=Decimal("0")
        )
        VendorMembership.objects.create(vendor=other_vendor, user=other_owner, role="OWNER")
        # 1. Cross-vendor bank rejected (service + direct SQL)
        _, other_bank = self._make_kyc_and_bank(
            vendor_id=other_vendor.pk, vendor_status="ACTIVE", kyc_state="APPROVED", bank_state="VERIFIED",
        )
        with patch.object(workflows, "_require_admin_perm", return_value=self.actor):
            with self.assertRaises(Exception):
                workflows.prepare_payout(
                    actor=self.actor, vendor_id=self.vendor.pk, bank_account_id=other_bank,
                    entity_code="testing", intent_id=uuid4(), idempotency_key="x-vend",
                    currency="INR", amount="1.00",
                )
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO seller_finance_payoutrequest "
                    "(id, recorded_at, vendor_id, bank_account_id, intent_id, idempotency_key, entity_code, currency, amount_minor, recorded_by_id) "
                    "VALUES (%s, now(), %s, %s, %s, %s, 'testing', 'INR', 100, %s)",
                    [uuid4(), self.vendor.pk, other_bank, uuid4(), "sql-xvend", self.actor.pk],
                )

        # 2. Unverified bank rejected (direct SQL bypass blocked)
        _, unverified_bank = self._make_kyc_and_bank(
            vendor_status="ACTIVE", kyc_state="APPROVED", bank_state="PENDING", revision=2,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO seller_finance_payoutrequest "
                    "(id, recorded_at, vendor_id, bank_account_id, intent_id, idempotency_key, entity_code, currency, amount_minor, recorded_by_id) "
                    "VALUES (%s, now(), %s, %s, %s, %s, 'testing', 'INR', 100, %s)",
                    [uuid4(), self.vendor.pk, unverified_bank, uuid4(), "sql-unver", self.actor.pk],
                )

        # 3. Expired KYC rejected (direct SQL bypass blocked)
        _, exp_kyc_bank = self._make_kyc_and_bank(
            vendor_status="ACTIVE",
            kyc_state="APPROVED",
            bank_state="VERIFIED",
            valid_until=timezone.now() - timedelta(minutes=1),
            revision=3,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO seller_finance_payoutrequest "
                    "(id, recorded_at, vendor_id, bank_account_id, intent_id, idempotency_key, entity_code, currency, amount_minor, recorded_by_id) "
                    "VALUES (%s, now(), %s, %s, %s, %s, 'testing', 'INR', 100, %s)",
                    [uuid4(), self.vendor.pk, exp_kyc_bank, uuid4(), "sql-expkyc", self.actor.pk],
                )

        # 4. Inactive / HOLD vendor rejected (direct SQL bypass blocked)
        _, hold_bank = self._make_kyc_and_bank(
            vendor_status="HOLD", kyc_state="APPROVED", bank_state="VERIFIED", revision=4,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO seller_finance_payoutrequest "
                    "(id, recorded_at, vendor_id, bank_account_id, intent_id, idempotency_key, entity_code, currency, amount_minor, recorded_by_id) "
                    "VALUES (%s, now(), %s, %s, %s, %s, 'testing', 'INR', 100, %s)",
                    [uuid4(), self.vendor.pk, hold_bank, uuid4(), "sql-hold", self.actor.pk],
                )

        # 5. Unapproved (REVIEWING) KYC rejected (last because kyc_one_open allows 1 open KYC per vendor)
        _, draft_kyc_bank = self._make_kyc_and_bank(
            vendor_status="ACTIVE", kyc_state="REVIEWING", bank_state="VERIFIED", revision=5,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO seller_finance_payoutrequest "
                    "(id, recorded_at, vendor_id, bank_account_id, intent_id, idempotency_key, entity_code, currency, amount_minor, recorded_by_id) "
                    "VALUES (%s, now(), %s, %s, %s, %s, 'testing', 'INR', 100, %s)",
                    [uuid4(), self.vendor.pk, draft_kyc_bank, uuid4(), "sql-unapp", self.actor.pk],
                )

    def test_statement_csv_formula_injection_defense(self):
        from .statement_exports import sanitize_csv_text, statement_csv

        for evil in ("=CMD|' /C calc'!A0", "+1+1", "-2+3", "@SUM(A1:A2)", "\t=1", "  =SUM(1,2)"):
            self.assertTrue(sanitize_csv_text(evil).startswith("'"), f"Failed to neutralize {evil!r}")
        self.assertEqual(sanitize_csv_text("INR"), "INR")
        self.assertEqual(sanitize_csv_text(""), "")

        now = timezone.now()
        csv_out = statement_csv({
            "basis": "=EVIL",
            "currency": "INR",
            "date_from": "2026-12-01",
            "date_to": "2026-12-30",
            "entries": [{
                "entity_code": "+PLATFORM",
                "recorded_at": now,
                "transaction_id": "tx-1",
                "entry_id": "en-1",
                "account_code": "@seller",
                "side": "CREDIT",
                "amount": "123.45",
            }],
        })
        lines = csv_out.splitlines()
        self.assertTrue(lines[0].startswith("record_type,basis,currency,"))
        self.assertIn("'=EVIL", lines[1])
        self.assertIn("'+PLATFORM", lines[2])
        self.assertIn("'@seller", lines[2])
        self.assertIn(",123.45,false", lines[2])  # Numeric amount preserved untouched!
