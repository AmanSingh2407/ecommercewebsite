from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import PropertyMock, patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from reportlab import rl_config
from rest_framework.test import APIClient

from accounts.models import User

from . import invoice_services as svc
from .invoice_pdf import paragraph, render_draft
from .invoice_serializers import InvoiceLine, InvoiceSnapshot
from .models import Invoice, InvoiceItem, Order, OrderItem, VendorSubOrder


def source_line(*, inclusive):
    # Synthetic rate chosen to exercise unit rounding and a one-cent component remainder.
    return OrderItem(
        quantity=3, unit_mrp=Decimal("1.10"), unit_selling_price=Decimal("1.00" if inclusive else "0.93"),
        unit_base_price=Decimal("0.93"), unit_tax_amount=Decimal("0.07"),
        is_tax_inclusive=inclusive, tax_percentage=Decimal("7.25"), line_subtotal=Decimal("2.79"),
        line_tax=Decimal("0.21"), line_total=Decimal("3.00"), line_discount=Decimal("0.30"),
        product_name="Synthetic item", hsn_sac_code="001234",
    )


# Invoice Evidence Tests
class InvoiceEvidenceTests(SimpleTestCase):
    def test_gstin_format_checksum_and_mask(self):
        context = {"supplier_is_gst_registered": True, "supplier_gstin": " 27abcde1234f1z0 "}
        self.assertEqual(svc.supplier_gstin_snapshot(context), "************1Z0")
        for invalid in ("", "27ABCDE1234F1Z1", "invalid"):
            with self.subTest(invalid=invalid), self.assertRaises(svc.TaxInvoiceError):
                svc.supplier_gstin_snapshot({**context, "supplier_gstin": invalid})
        with self.assertRaises(svc.TaxInvoiceError):
            svc.supplier_gstin_snapshot({**context, "supplier_is_gst_registered": False})
        with self.assertRaises(svc.TaxInvoiceError):
            svc.supplier_gstin_snapshot({**context, "supplier_gstin_masked": "27ABCDE1234F1Z0"})

    def test_hsn_sac_syntax_and_optional_blank(self):
        for code in ("", "0012", " 001234 ", "00123456"):
            self.assertEqual(svc.validate_hsn_sac(code), code.strip())
        for code in ("１２３４", "12A4", "12345", "12 34"):
            with self.assertRaises(svc.TaxInvoiceError):
                svc.validate_hsn_sac(code)

    def test_inclusive_and_exclusive_snapshots_split_captured_tax(self):
        for inclusive in (True, False):
            line = source_line(inclusive=inclusive)
            self.assertEqual(svc.reconcile_order_line(line), Decimal("3.30"))
            for supplier, destination, ut, expected in (
                ("A", "A", False, ("0.11", "0.10", "0.00", "0.00")),
                ("A", "B", False, ("0.00", "0.00", "0.21", "0.00")),
                ("A", "A", True, ("0.11", "0.00", "0.00", "0.10")),
            ):
                context = svc.resolve_invoice_tax_context(
                    vendor_id=uuid4(), supplier_state=supplier, place_of_supply_state=destination,
                    is_union_territory=ut, is_gst_registered=True,
                )
                breakdown = svc.calculate_tax_breakdown(
                    taxable_value=line.line_subtotal, tax_percentage=line.tax_percentage,
                    supply_type=context["supply_type"], tax_amount_override=line.line_tax,
                )
                self.assertEqual(tuple(breakdown[f"{key}_amount"] for key in ("cgst", "sgst", "igst", "utgst")),
                                 tuple(map(Decimal, expected)))
                self.assertEqual(breakdown["line_total"], line.line_total)

    def test_rejects_conflicting_rate_and_amount_evidence(self):
        line = source_line(inclusive=True)
        line.line_tax += Decimal("0.01")
        with self.assertRaises(svc.TaxInvoiceError):
            svc.reconcile_order_line(line)
        for registered, supply in ((False, "INTER_STATE"), (True, "EXEMPT"), (True, "INTER_STATE")):
            with self.assertRaises(svc.TaxInvoiceError):
                svc.calculate_tax_breakdown(taxable_value="10.00", tax_percentage="0",
                                            supply_type=supply, is_gst_registered=registered,
                                            tax_amount_override="0.01")

    def test_vendor_lookup_carries_tenant_filter(self):
        vendor_id = uuid4()
        actor = User(pk=1)
        with (
            patch.object(svc, "_require_vendor_owner", return_value=(actor, SimpleNamespace(vendor_id=vendor_id))),
            patch("django.db.models.QuerySet.first", return_value=None),
        ):
            with self.assertRaises(svc.TaxInvoiceError) as error:
                svc.get_invoice(actor=actor, invoice_id=uuid4())
            self.assertEqual(error.exception.code, "not_found")
        # Evaluate the actual query shape without using a database.
        with patch.object(svc, "_require_vendor_owner", return_value=(actor, SimpleNamespace(vendor_id=vendor_id))):
            sql, params = svc.scoped_invoices(actor, "vendor").query.sql_with_params()
        self.assertIn('"orders_invoice"."vendor_id" = %s', sql)
        self.assertIn(vendor_id.hex, params)

    def test_two_seller_drafts_use_only_their_suborder_items(self):
        order = Order(order_scope="MARKETPLACE", currency="INR")
        address = SimpleNamespace(full_name="Buyer", address_line_1="Street", address_line_2="",
                                  city="City", state="A", postal_code="000001", country="IN")
        for inclusive in (True, False):
            sub = VendorSubOrder(order=order, vendor_id=uuid4(), currency="INR", mrp_total=Decimal("3.30"),
                                 discount_total=Decimal("0.30"), subtotal=Decimal("2.79"),
                                 tax_total=Decimal("0.21"), grand_total=Decimal("3.00"))
            line = source_line(inclusive=inclusive)
            line.order, line.suborder = order, sub
            context = dict(vendor_id=str(sub.vendor_id), supplier_legal_name="Seller", supplier_state="A",
                           place_of_supply_state="A", supplier_is_gst_registered=True,
                           supplier_gstin_masked="************1Z0", is_union_territory=False)
            with (
                self.settings(INVOICE_DRAFT_CONTEXTS={str(sub.pk): context}),
                patch.object(svc, "_require_admin_perm"),
                patch.object(svc.connection, "vendor", "sqlite"),
                patch.object(svc.VendorSubOrder.objects, "select_related") as suborders,
                patch.object(svc.OrderItem.objects, "filter") as items,
                patch.object(svc.OrderAddress.objects, "filter") as addresses,
                patch.object(svc.Invoice.objects, "filter") as existing,
                patch.object(svc.Invoice.objects, "create", side_effect=Invoice) as create,
                patch.object(svc.InvoiceItem.objects, "create") as create_line,
            ):
                suborders.return_value.filter.return_value.first.return_value = sub
                existing.return_value.exclude.return_value.first.return_value = None
                addresses.return_value.first.return_value = address
                items.return_value.order_by.return_value = [line]
                kwargs = dict(suborder_id=sub.pk, actor=None, admin_mode=True)
                draft = svc.prepare_invoice.__wrapped__(**kwargs)
                self.assertEqual(draft.vendor_id, sub.vendor_id)
                self.assertEqual(draft.grand_total, Decimal("3.00"))
                self.assertEqual(draft.coupon_discount_total, Decimal("0.00"))
                items.assert_called_once_with(suborder=sub)
                self.assertEqual(create_line.call_args.kwargs["order_item"], line)
                existing.return_value.exclude.return_value.first.return_value = draft
                self.assertIs(svc.prepare_invoice.__wrapped__(**kwargs), draft)
                create.assert_called_once()


# Draft PDF Tests
class DraftPDFTests(SimpleTestCase):
    def setUp(self):
        self.invoice = Invoice(order=Order(), suborder=VendorSubOrder(), vendor_id=uuid4(),
                               status="DRAFT", invoice_number="DRAFT-SYNTHETIC",
                               supplier_legal_name="<Seller> & Co", buyer_name="Buyer",
                               currency="INR", created_at=svc.timezone.now())
        self.line = InvoiceItem(product_name="<Product> & Co", quantity=3)

    def test_escaped_text_and_repeated_page_labels(self):
        self.assertEqual(paragraph("<Product> & Co").getPlainText(), "<Product> & Co")
        with patch.object(rl_config, "pageCompression", 0):
            pdf = render_draft(InvoiceSnapshot(self.invoice).data, [InvoiceLine(self.line).data] * 100)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        pages = pdf.count(b"/Type /Page\n")
        self.assertGreater(pages, 1)
        self.assertEqual(pdf.count(b"DRAFT "), pages)
        self.assertEqual(pdf.count(b"Product / SKU / HSN or SAC"), pages)
        self.assertTrue(b"(<) Tj (Product) Tj (> & Co)" in pdf)

    @override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
    def test_download_is_private_and_only_serves_drafts(self):
        api = APIClient()
        api.force_authenticate(User(pk=1))
        url = f"/api/v1/admin/invoices/{self.invoice.pk}/download/"
        with patch.object(svc, "_require_admin_perm"), patch.object(svc, "get_invoice", return_value=self.invoice):
            with patch.object(Invoice, "items", new_callable=PropertyMock) as items:
                items.return_value.order_by.return_value = [self.line]
                response = api.get(url, HTTP_ACCEPT="application/pdf")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Cache-Control"], "private, no-store")
            self.assertEqual(response["Content-Type"], "application/pdf")
            self.assertIn("attachment", response["Content-Disposition"])
            self.assertEqual(api.get(url, {"format": "pdf"}).status_code, 400)
            self.invoice.status = "ISSUED"
            response = api.get(url, HTTP_ACCEPT="application/pdf")
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response["Cache-Control"], "private, no-store")
