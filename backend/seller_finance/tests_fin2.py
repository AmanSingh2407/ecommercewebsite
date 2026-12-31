from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User

from . import evidence_views, projections, workflows
from .models import (
    LedgerBalanceClassification, PayoutAttempt, PayoutReconciliation, PayoutRequest,
    SellerSettlement, SettlementItem, SettlementStatusHistory,
)
from .statement_exports import statement_csv, statement_pdf


# Finance Projection Tests
class FinanceProjectionTests(SimpleTestCase):
    def test_balance_math_keeps_unknown_accounts_and_currencies_separate(self):
        base = {"account__entity_code": "test", "account__code": "pending",
                "account__normal_side": "CREDIT", "account__balance_classification__bucket": "PENDING"}
        rows = [
            {**base, "account__currency": "INR", "debit_minor": 30, "credit_minor": 101},
            {**base, "account__currency": "USD", "debit_minor": 100, "credit_minor": 0,
             "account__balance_classification__bucket": None},
        ]
        vendor = uuid4()
        with patch.object(projections, "seller_entries") as scope:
            scope.return_value.values.return_value.annotate.return_value.order_by.return_value = rows
            result = projections.project_balances(vendor_id=vendor)
        scope.assert_called_once_with(vendor)
        self.assertFalse(result["payable_available"])
        inr, usd = result["results"]
        self.assertEqual((inr["currency"], inr["buckets"]), ("INR", {"PENDING": "0.71"}))
        self.assertEqual((usd["currency"], usd["buckets"]), ("USD", {}))
        self.assertEqual(usd["accounts"][0]["recorded_balance"], "-1.00")

    def test_scope_requires_both_seller_keys_and_sealed_journal(self):
        vendor = uuid4()
        sql, params = projections.seller_entries(vendor).query.sql_with_params()
        self.assertIn('"seller_finance_ledgeraccount"."vendor_id"', sql)
        self.assertIn('"seller_finance_financialtransaction"."vendor_id"', sql)
        self.assertIn('"seller_finance_financialtransaction"."sealed"', sql)
        normalized = [p.hex if isinstance(p, UUID) else p for p in params]
        self.assertEqual(normalized.count(vendor.hex), 2)

    def test_statements_use_utc_range_and_same_exact_export_values(self):
        start = date(2026, 1, 1)
        row = dict(id=uuid4(), transaction_id=uuid4(), side="CREDIT", amount_minor=301,
                   transaction__recorded_at=datetime(2026, 1, 1, tzinfo=UTC),
                   account__entity_code="test", account__code="seller")
        with patch.object(projections, "seller_entries") as scope:
            scope.return_value.filter.return_value.order_by.return_value.values.return_value = [row]
            data = projections.statement(vendor_id=uuid4(), currency="INR", date_from=start, date_to=start)
        self.assertEqual(scope.return_value.filter.call_args.kwargs["transaction__recorded_at__lt"],
                         datetime(2026, 1, 2, tzinfo=UTC))
        self.assertEqual(data["totals"], [{"entity_code": "test", "debits": "0.00", "credits": "3.01"}])
        self.assertEqual(data["entries"][0]["amount"], "3.01")
        self.assertIn("seller,CREDIT,3.01", statement_csv(data))
        self.assertTrue(statement_pdf(data).startswith(b"%PDF-"))

    def test_no_rows_provide_no_opening_balance(self):
        with patch.object(projections, "seller_entries") as scope:
            scope.return_value.values.return_value.annotate.return_value.order_by.return_value = []
            self.assertEqual(projections.project_balances(vendor_id=uuid4())["results"], [])


# Finance Preparation Tests
class FinancePreparationTests(SimpleTestCase):
    def test_release_is_blocked_before_any_database_write(self):
        with patch.object(workflows, "_require_admin_perm"), patch.object(workflows, "_require_guards") as guard:
            with self.assertRaisesMessage(ValidationError, "approval and release are disabled"):
                workflows.transition_settlement.__wrapped__(
                    actor=object(), settlement_id=uuid4(), target="POSTED", reason="fixture")
        guard.assert_not_called()

    def test_duplicate_entries_in_settlement_draft_rejected(self):
        with patch.object(workflows, "_require_admin_perm"), patch.object(workflows, "_require_guards"):
            entry = uuid4()
            with self.assertRaisesMessage(ValidationError, "distinct original ledger entries"):
                workflows.prepare_settlement_draft.__wrapped__(
                    actor=object(), vendor_id=uuid4(), cycle_id=uuid4(), entity_code="fixture", currency="INR",
                    period_start=datetime(2026, 1, 1, tzinfo=UTC), cutoff=datetime(2026, 1, 2, tzinfo=UTC),
                    entry_ids=[entry, entry], reason="fixture",
                )

    def test_duplicate_payout_returns_same_draft_and_rejects_changed_amount(self):
        args = dict(vendor_id=uuid4(), bank_account_id=uuid4(), intent_id=uuid4(), idempotency_key="fixture",
                    entity_code="test", currency="INR")
        prior = PayoutRequest(**args, amount_minor=101)
        with (
            patch.object(workflows, "_require_admin_perm"),
            patch.object(workflows, "_require_guards"),
            patch.object(workflows.Vendor.objects, "select_for_update"),
            patch.object(PayoutRequest.objects, "filter") as rows,
        ):
            rows.return_value.filter.return_value = [prior]
            self.assertIs(workflows.prepare_payout.__wrapped__(actor=object(), amount="1.01", **args), prior)
            with self.assertRaisesMessage(ValidationError, "replay conflicts"):
                workflows.prepare_payout.__wrapped__(actor=object(), amount="1.02", **args)

    def test_evidence_models_forbid_mutation(self):
        for model in (LedgerBalanceClassification, SellerSettlement, SettlementItem, SettlementStatusHistory,
                      PayoutRequest, PayoutAttempt, PayoutReconciliation):
            row = model()
            row._state.adding = False
            with self.subTest(model=model.__name__), self.assertRaises(ValidationError):
                row.save()
            with self.assertRaises(ValidationError):
                row.delete()


# Finance Evidence API Tests
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class FinanceEvidenceAPITests(SimpleTestCase):
    def setUp(self):
        self.api = APIClient()
        self.user = User(pk=1)
        self.api.force_authenticate(self.user)

    def test_balance_has_no_admin_or_superuser_bypass(self):
        self.user.is_superuser = True
        with patch("orders.marketplace_services._require_customer", return_value=self.user):
            response = self.api.get("/api/v1/admin/finance/balances/", {"vendor_id": uuid4()})
        self.assertEqual(response.status_code, 403)

    def test_seller_scope_and_admin_filters(self):
        vendor_id = uuid4()
        with patch.object(evidence_views, "finance_vendor_scope", return_value=vendor_id),              patch.object(evidence_views, "project_balances", return_value={
                 "basis": "SEALED_LEDGER", "payable_available": False, "results": [],
             }) as project:
            prefix = "/api/v1/vendor/finance/balances/"
            self.assertEqual(self.api.get(prefix, {"vendor_id": uuid4()}).status_code, 400)
            self.assertEqual(self.api.get(prefix, {"currency": "INR"}).status_code, 200)
            project.assert_called_once_with(vendor_id=vendor_id, currency="INR")
        with patch.object(evidence_views, "finance_vendor_scope", return_value=None):
            self.assertEqual(self.api.get("/api/v1/admin/finance/balances/").status_code, 400)

    def test_payout_and_settlement_are_read_only(self):
        for mode in ("vendor", "admin"):
            for resource in ("payouts", "settlements"):
                self.assertEqual(self.api.post(f"/api/v1/{mode}/finance/{resource}/", {}).status_code, 405)

    def test_exports_require_explicit_scope(self):
        vendor = uuid4()
        params = dict(currency="INR", date_from="2026-01-01", date_to="2026-01-02")
        data = dict(basis="SEALED_LEDGER", payable_available=False, totals=[], entries=[],
                    currency="INR", date_from=date(2026, 1, 1), date_to=date(2026, 1, 2))
        with patch.object(evidence_views, "finance_vendor_scope", return_value=vendor) as authorize,              patch.object(evidence_views, "statement", return_value=data):
            response = self.api.get("/api/v1/vendor/finance/statements/csv/", params, HTTP_ACCEPT="text/csv")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertIn(b"STATEMENT,SEALED_LEDGER,INR", response.content)
        self.assertEqual([call.kwargs["seller_permission"] for call in authorize.call_args_list],
                         ["finance.statement.read", "finance.statement.download"])
