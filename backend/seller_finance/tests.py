from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from orders.marketplace_services import MarketplaceOrderError

from . import services, views
from .models import CommissionRule, CommissionRuleVersion, CommissionSnapshot, FinancialTransaction, LedgerAccount, LedgerEntry


# Ledger Posting Tests
class LedgerPostingTests(SimpleTestCase):
    def setUp(self):
        self.vendor = uuid4()
        self.platform = LedgerAccount(code="clearing", currency="INR", entity_code="test")
        self.seller = LedgerAccount(code="seller", currency="INR", entity_code="test", vendor_id=self.vendor)
        self.explicit_lines = [(self.platform, "DEBIT", "0.10"), (self.seller, "CREDIT", Decimal("0.10"))]

    def validate(self, lines):
        return services.validate_posting(vendor_id=self.vendor, currency="INR", entity_code="test", lines=lines)

    def test_balancing_uses_exact_minor_units(self):
        self.assertEqual([leg[2] for leg in self.validate(self.explicit_lines)], [10, 10])
        with self.assertRaisesMessage(ValidationError, "Debits and credits must balance"):
            self.validate([(self.platform, "DEBIT", "0.11"), self.explicit_lines[1]])
        with self.assertRaisesMessage(ValidationError, "distinct accounts"):
            self.validate([(self.seller, "DEBIT", "0.10"), self.explicit_lines[1]])

    def test_exact_amount_rejects_rounding_and_floats(self):
        self.assertEqual(services.amount_to_minor(Decimal("9999999999999999.99")), 10**18 - 1)
        for value in (1.1, True, 0, -1, "0.011", "NaN", "Infinity", "1e-1000000", "10000000000000000"):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                services.amount_to_minor(value)

    def test_account_scope_requires_same_currency_entity_and_vendor(self):
        for field, value in (("currency", "USD"), ("vendor_id", uuid4()), ("entity_code", "foreign")):
            with self.subTest(field=field), patch.object(self.seller, field, value):
                with self.assertRaisesMessage(ValidationError, "outside the transaction scope"):
                    self.validate(self.explicit_lines)

    def test_posting_defaults_to_disabled(self):
        with self.assertRaisesMessage(ValidationError, "posting is disabled"):
            services.post_transaction.__wrapped__(
                vendor_id=self.vendor, currency="INR", entity_code="test", source_domain="test",
                source_id=uuid4(), effect="test", revision=1, effective_at=timezone.now(), lines=[],
            )

    @override_settings(SELLER_FINANCE_INTERNAL_POSTING_ENABLED=True)
    def test_event_replay_is_order_independent_and_changed_amount_conflicts(self):
        def create_header(defaults, **identity):
            self.assertNotIn("currency", identity)
            return FinancialTransaction(**identity, **defaults), True

        kwargs = dict(vendor_id=self.vendor, entity_code="test", currency="INR", source_domain="test",
                      source_id=uuid4(), effect="test", revision=1, effective_at=timezone.now())
        lines = [(account.pk, side, amount) for account, side, amount in self.explicit_lines]
        with (
            patch.object(services.connection, "vendor", "postgresql"),
            patch.object(LedgerAccount.objects, "in_bulk", return_value={
                self.platform.pk: self.platform, self.seller.pk: self.seller,
            }),
            patch.object(FinancialTransaction.objects, "get_or_create", side_effect=create_header) as insert,
            patch.object(FinancialTransaction.objects, "filter") as seal,
            patch.object(LedgerEntry.objects, "bulk_create") as write,
        ):
            original = services.post_transaction.__wrapped__(**kwargs, lines=lines)
            self.assertTrue(original.sealed)
            seal.return_value.update.assert_called_once_with(sealed=True)
            insert.side_effect = None
            insert.return_value = original, False
            replay = services.post_transaction.__wrapped__(**kwargs, lines=list(reversed(lines)))
            self.assertIs(replay, original)
            changed = [(account_id, side, "0.20") for account_id, side, _ in lines]
            with self.assertRaisesMessage(ValidationError, "replay conflicts"):
                services.post_transaction.__wrapped__(**kwargs, lines=changed)
            write.assert_called_once()

    def test_financial_models_deny_changes_and_delete(self):
        for cls in (CommissionRule, CommissionRuleVersion, CommissionSnapshot,
                    FinancialTransaction, LedgerAccount, LedgerEntry):
            row = cls()
            row._state.adding = False
            with self.subTest(model=cls.__name__):
                with self.assertRaises(ValidationError):
                    row.save()
                with self.assertRaises(ValidationError):
                    row.delete()


# Ledger Read Tests
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class LedgerReadTests(SimpleTestCase):
    def setUp(self):
        self.user = User(pk=9)
        self.vendor = SimpleNamespace(vendor_id=uuid4(), vendor=SimpleNamespace(status="ACTIVE"))
        self.client_api = APIClient()
        self.client_api.force_authenticate(self.user)

    def test_seller_scope_filters_headers_and_entries(self):
        with patch.object(views, "_require_vendor_owner", return_value=(self.user, self.vendor)),              patch.object(views, "has_permission", return_value=True) as permission:
            headers, entries = views.ledger_scope(self.user, admin=False)
        permission.assert_called_once_with(self.user, views.SELLER_READ)
        for qs in (headers, entries):
            sql, params = qs.query.sql_with_params()
            self.assertIn("vendor_id", sql)
            normalized = [p.hex if isinstance(p, UUID) else p for p in params]
            self.assertIn(self.vendor.vendor_id.hex, normalized)
        self.assertIn("EXISTS", headers.query.sql_with_params()[0])

    def test_seller_rejects_vendor_filter_and_masks_foreign_id(self):
        with patch.object(views, "_require_vendor_owner", return_value=(self.user, self.vendor)),              patch.object(views, "has_permission", return_value=True),              patch("django.db.models.QuerySet.first", return_value=None):
            base = "/api/v1/vendor/finance/transactions/"
            self.assertEqual(self.client_api.get(base, {"vendor_id": uuid4()}).status_code, 400)
            response = self.client_api.get(f"{base}{uuid4()}/")
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_admin_requires_explicit_finance_permission(self):
        with patch.object(views, "_require_admin_perm", side_effect=MarketplaceOrderError("Denied")) as guard:
            result = self.client_api.get("/api/v1/admin/finance/transactions/")
        guard.assert_called_once_with(self.user, views.ADMIN_READ)
        self.assertEqual(result.status_code, 403)

    def test_entry_projection_exposes_decimal_string(self):
        account = LedgerAccount(code="seller", vendor_id=self.vendor.vendor_id)
        entry = LedgerEntry(account=account, sequence=2, amount_minor=101, side="CREDIT")
        seller = views.JournalEntry(entry).data
        self.assertEqual(seller["amount"], "1.01")
        self.assertNotIn("sequence", seller)
        self.assertNotIn("vendor_id", seller)
        self.assertEqual(views.AdminJournalEntry(entry).data["sequence"], 2)
