from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from django.urls import resolve
from rest_framework.test import APIClient

from accounts.models import User
from . import invoice_services as svc
from .invoice_serializers import InvoiceFilters, PrepareInvoice
from .models import Invoice, InvoiceStatus


# Invoice Boundary Tests
class InvoiceBoundaryTests(SimpleTestCase):
    def setUp(self):
        self.user = User(pk=12, email="buyer@example.invalid")
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    @override_settings(MARKETPLACE_INVOICES_ENABLED=False)
    def test_disabled_surfaces_and_legacy_routes(self):
        for prefix in ("orders/marketplace", "vendor"):
            url = f"/api/v1/{prefix}/invoices/"
            self.assertEqual(self.api.get(url).status_code, 404)
            self.assertEqual(self.api.get(f"{url}{uuid4()}/download/").status_code, 404)
        self.assertEqual(resolve("/api/v1/orders/").url_name, "list")

    def test_prepare_and_filters_allowlist(self):
        for key in ("supplier_state", "tax_total", "vendor_id", "status", "invoice_number"):
            self.assertFalse(PrepareInvoice(data={"suborder_id": str(uuid4()), key: "1"}).is_valid())
        for data in ({"page_size": 51}, {"vendor_id": str(uuid4())}, {"order__customer_id": 1},
                     {"date_from": "2026-02-01", "date_to": "2026-01-01"}):
            self.assertFalse(InvoiceFilters(data=data).is_valid())

    def test_customer_requires_ownership_and_visibility(self):
        with patch.object(svc, "_require_customer", return_value=self.user):
            with patch("django.db.models.QuerySet.filter", autospec=True) as query:
                query.return_value = Invoice.objects.all()
                svc.scoped_invoices(self.user, "customer")
                self.assertEqual(query.call_args.kwargs, {
                    "order__customer_id": self.user.pk, "status": InvoiceStatus.ISSUED,
                    "is_legal_tax_invoice": True, "issue_date__isnull": False,
                })

    def test_no_admin_bypass(self):
        with patch.object(svc, "_require_customer", return_value=self.user):
            self.user.is_superuser = True
            self.assertEqual(self.api.get("/api/v1/admin/invoices/").status_code, 403)
            self.user.is_superuser = False
            with patch.object(svc.VendorMembership.objects, "filter") as memberships:
                memberships.return_value.exists.return_value = True
                self.assertEqual(self.api.post("/api/v1/admin/invoices/prepare/", {}, format="json").status_code, 403)

    @override_settings(MARKETPLACE_INVOICES_ENABLED=True, MARKETPLACE_GST_ENABLED=True)
    def test_issuance_and_legal_numbers_stay_disabled(self):
        for fn in (svc.issue_invoice, svc.next_invoice_number):
            with self.assertRaises(svc.TaxInvoiceError) as error:
                fn(actor=self.user, invoice_id=uuid4())
            self.assertEqual(error.exception.code, "invoice_issuance_disabled")
