from django.db import DatabaseError
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.renderers import JSONRenderer
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.viewsets import ViewSet

from accounts.authentication import AccountJWTAuthentication
from . import invoice_serializers as ser, invoice_services as svc
from .invoice_pdf import render_draft
from .invoice_permissions import InvoiceAccess


# PDF Renderer
class PDFRenderer(JSONRenderer):
    # Successful downloads are binary HttpResponses. Errors retain JSON semantics.
    media_type = "application/pdf"
    format = "pdf"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        renderer_context["response"]["Content-Type"] = "application/json"
        return super().render(data, accepted_media_type, renderer_context)


# Invoice Views
class InvoiceViews(ViewSet):
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsAuthenticated, InvoiceAccess]
    parser_classes = [JSONParser]
    throttle_classes = [*ViewSet.throttle_classes, ScopedRateThrottle]
    throttle_scope = "marketplace_read"
    mode = None
    filters = ser.InvoiceFilters

    def get_renderers(self):
        renderers = super().get_renderers()
        if getattr(self, "action", None) == "download":
            renderers.append(PDFRenderer())
        return renderers

    def handle_exception(self, exc):
        if isinstance(exc, svc.TaxInvoiceError):
            status = {"not_found": 404, "access_denied": 403, "owner_required": 403,
                      "inactive_customer": 403, "authentication_required": 401}.get(exc.code, 409)
            return Response({"error_code": exc.code}, status=status)
        if isinstance(exc, DatabaseError):
            return Response({"error_code": "invoice_unavailable"}, status=503)
        return super().handle_exception(exc)

    def finalize_response(self, *args, **kwargs):
        response = super().finalize_response(*args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def query(self, schema):
        data = self.request.query_params
        if any(len(values) != 1 for _, values in data.lists()):
            raise ValidationError("Duplicate query parameter.")
        params = schema(data=data.dict())
        params.is_valid(raise_exception=True)
        return params.validated_data

    def invoice(self, invoice_id):
        return svc.get_invoice(actor=self.request.user, invoice_id=invoice_id, mode=self.mode)

    # List Endpoint
    def list(self, request):
        page = svc.invoice_page(request.user, self.mode, **self.query(self.filters))
        return Response(ser.InvoicePage(page).data)

    # Detail Endpoint
    def retrieve(self, request, invoice_id):
        self.query(ser._StrictOrderInputSerializer)
        return Response(ser.InvoiceSnapshot(self.invoice(invoice_id)).data)

    @action(detail=True, methods=['get'])
    def items(self, request, invoice_id):
        params = self.query(ser.InvoicePagination)
        page = svc._paginate(self.invoice(invoice_id).items.order_by("id"), **params)
        return Response(ser.InvoiceLinePage(page).data)

    @action(detail=True, methods=['get'])
    def download(self, request, invoice_id):
        self.query(ser._StrictOrderInputSerializer)
        invoice = self.invoice(invoice_id)
        if invoice.status != "DRAFT" or invoice.is_legal_tax_invoice or invoice.issue_date:
            return Response({"error_code": "draft_unavailable"}, status=409)
        try:
            pdf = render_draft(ser.InvoiceSnapshot(invoice).data,
                               ser.InvoiceLine(invoice.items.order_by("id"), many=True).data)
        except Exception:
            return Response({"error_code": "draft_unavailable"}, status=503)
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="draft-{invoice.pk}.pdf"'
        return response

    @action(detail=False, methods=['post'])
    def prepare(self, request):
        self.query(ser._StrictOrderInputSerializer)
        body = ser.PrepareInvoice(data=request.data)
        body.is_valid(raise_exception=True)
        invoice = svc.prepare_invoice(actor=request.user, admin_mode=True, **body.validated_data)
        return Response(ser.InvoiceSnapshot(invoice).data)


# Invoice Views
def invoice_views(mode):
    filters = ser.AdminInvoiceFilters if mode == "admin" else ser.InvoiceFilters
    access = {
        "customer": "Active parent-order owner. Only issued legal records. Drafts hidden.",
        "vendor": "Active vendor OWNER. Only this vendor's invoices.",
        "admin": "Unaffiliated non-superuser with orders.invoice.view or orders.invoice.manage for prepare.",
    }[mode]
    if mode != "admin":
        access += " Requires marketplace order gates, GST and invoices enabled."

    def operation(action, output, query=None):
        return extend_schema(
            operation_id=f"{mode}_invoice_{action}", tags=["Marketplace invoices"],
            description=access + " Draft PDFs only. Legal issuance disabled.",
            parameters=[query] if query else [],
            request=ser.PrepareInvoice if action == "prepare" else None,
            responses={
                (200, "application/pdf") if action == "download" else 200: output,
                400: OpenApiResponse(description="Invalid input"),
                401: OpenApiResponse(description="JWT required"),
                403: OpenApiResponse(description="Access denied"),
                404: OpenApiResponse(description="Disabled or unavailable"),
                409: OpenApiResponse(description="Missing trusted context or unavailable draft"),
                429: OpenApiResponse(description="Throttled"),
                503: OpenApiResponse(description="Temporarily unavailable"),
            },
        )

    @extend_schema_view(
        list=operation("list", ser.InvoicePage, filters),
        retrieve=operation("detail", ser.InvoiceSnapshot),
        items=operation("items", ser.InvoiceLinePage, ser.InvoicePagination),
        download=operation("download", OpenApiTypes.BINARY),
        prepare=operation("prepare", ser.InvoiceSnapshot),
    )
    class ScopedInvoices(InvoiceViews):
        pass

    ScopedInvoices.mode = mode
    ScopedInvoices.filters = filters
    return ScopedInvoices
