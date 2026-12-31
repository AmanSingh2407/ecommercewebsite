"""Run against a disposable PostgreSQL database in the final testing phase."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from secrets import token_urlsafe
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import IntegrityError, connection, connections, transaction
from django.test import TransactionTestCase, override_settings

from accounts.models import User
from checkout import tests_marketplace_api as checkout_fixture
from vendors.tests_rbac_audit import _grant_permission

from . import invoice_services as svc
from .marketplace_services import convert_checkout_to_order
from .models import Invoice, InvoiceItem, InvoiceNumberSequence, VendorSubOrder


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL invoice triggers and advisory locks")
@override_settings(
    MARKETPLACE_PUBLIC_CATALOG_ENABLED=True,
    MARKETPLACE_CART_ENABLED=True,
    MARKETPLACE_CHECKOUT_ENABLED=True,
    MARKETPLACE_SHIPPING_ENABLED=True,
    MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY="single_eligible_only",
    PAYMENTS_ONLINE_ENABLED=False,
    PAYMENTS_REFUNDS_ENABLED=False,
)
# Postgres Invoice Tests
class PostgresInvoiceTests(TransactionTestCase):
    databases = checkout_fixture.MarketplaceCheckoutAPITests.databases if connection.vendor == "postgresql" else set()

    def setUp(self):
        fixture = checkout_fixture.MarketplaceCheckoutAPITests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        reserved = fixture.reserve()
        self.assertEqual(reserved.status_code, 201, reserved.data)
        order, _ = convert_checkout_to_order(
            user=fixture.customer, checkout_session_id=reserved.data["id"], idempotency_key="invoice-test",
        )
        self.sub = order.suborders.get()
        self.owner = fixture.owner
        self.buyer = fixture.customer
        self.actor = User.objects.create_user(
            email="invoice-admin@example.invalid", password=token_urlsafe(24),
            status="active", email_verified=True,
        )
        _grant_permission(self.actor, svc.PERM_INVOICE_MANAGE)
        self.enterContext(override_settings(INVOICE_DRAFT_CONTEXTS={
            str(self.sub.pk): {
                "vendor_id": str(self.sub.vendor_id),
                "supplier_legal_name": "Synthetic Supplier",
                "supplier_state": "Goa",
                "place_of_supply_state": "Goa",
                "supplier_is_gst_registered": False,
                "is_union_territory": False,
            },
        }))

    def prepare(self):
        return svc.prepare_invoice(actor=self.actor, suborder_id=self.sub.pk, admin_mode=True)

    def test_simultaneous_preparations_return_one_immutable_draft(self):
        ready = Barrier(2, timeout=10)

        def prepare_in_worker():
            try:
                ready.wait()
                return self.prepare().pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            ids = list(pool.map(lambda _: prepare_in_worker(), range(2)))
        self.assertEqual(ids[0], ids[1])
        draft = Invoice.objects.get(suborder=self.sub)
        self.assertEqual(draft.items.get().order_item_id, self.sub.items.get().pk)
        self.assertEqual(draft.grand_total, self.sub.grand_total)
        self.assertFalse(InvoiceNumberSequence.objects.exists())
        self.assertEqual(svc.get_invoice(actor=self.owner, invoice_id=draft.pk).pk, draft.pk)
        with self.assertRaises(svc.TaxInvoiceError) as error:
            svc.get_invoice(actor=self.buyer, invoice_id=draft.pk, mode="customer")
        self.assertEqual(error.exception.code, "not_found")

    def test_postgres_rejects_direct_writes(self):
        invoice = self.prepare()
        item = invoice.items.get()
        for mutation, message in (
            (lambda: Invoice.objects.filter(pk=invoice.pk).delete(), "Invoices cannot be deleted"),
            (lambda: InvoiceItem.objects.filter(pk=item.pk).update(product_name="changed"),
             "Invoice items are immutable"),
            (lambda: Invoice.objects.filter(pk=invoice.pk).update(status="ISSUED"),
             "Only draft preparation is enabled"),
            (lambda: InvoiceNumberSequence.objects.bulk_create([
                InvoiceNumberSequence(vendor_id=invoice.vendor_id, financial_year=invoice.financial_year),
            ]), "Only draft preparation is enabled"),
        ):
            with self.subTest(message=message):
                with self.assertRaisesMessage(IntegrityError, message), transaction.atomic():
                    mutation()

    def test_rejects_an_inconsistent_snapshot_and_coupon_before_insert(self):
        # Inject invalid read evidence without modifying the guarded source tables.
        for field, code in (("grand_total", "reconciliation_mismatch"),
                            ("coupon_discount_total", "coupon_tax_policy_unresolved")):
            source = VendorSubOrder.objects.select_related("order").get(pk=self.sub.pk)
            setattr(source, field, getattr(source, field) + Decimal("0.01"))
            with self.subTest(field=field), patch.object(VendorSubOrder.objects, "select_related") as suborders:
                suborders.return_value.filter.return_value.first.return_value = source
                with self.assertRaises(svc.TaxInvoiceError) as error:
                    self.prepare()
                self.assertEqual(error.exception.code, code)
            self.assertFalse(Invoice.objects.filter(suborder=self.sub).exists())
