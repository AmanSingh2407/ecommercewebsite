from datetime import UTC, date

from django.db.models import Count, Exists, OuterRef, Prefetch
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

from orders.marketplace_serializers import _StrictOrderInputSerializer

from .models import PayoutAttempt, PayoutReconciliation, PayoutRequest, SellerSettlement, SettlementItem, SettlementStatusHistory
from .projections import minor_display, project_balances, statement
from .statement_exports import statement_csv, statement_pdf
from .views import AdminLedgerFilters, JournalView, LedgerFilters, finance_vendor_scope


# Balance Filters
class BalanceFilters(_StrictOrderInputSerializer):
    currency = serializers.CharField(max_length=3, required=False)
    validate_currency = LedgerFilters.validate_currency


# Admin Balance Filters
class AdminBalanceFilters(BalanceFilters):
    vendor_id = serializers.UUIDField()


# Statement Filters
class StatementFilters(BalanceFilters):
    currency = serializers.CharField(max_length=3)
    date_from = serializers.DateField()
    date_to = serializers.DateField()

    # Input Validation
    def validate(self, attrs):
        start, end = attrs["date_from"], attrs["date_to"]
        if end < start or (end - start).days >= 366 or end == date.max:
            raise ValidationError("Choose an increasing UTC date range of at most 366 days.")
        return attrs


# Admin Statement Filters
class AdminStatementFilters(StatementFilters):
    vendor_id = serializers.UUIDField()


# Balance Account
class BalanceAccount(serializers.Serializer):
    code = serializers.CharField()
    normal_side = serializers.CharField()
    bucket = serializers.CharField(allow_null=True)
    debits = serializers.CharField()
    credits = serializers.CharField()
    recorded_balance = serializers.CharField()


# Balance Group
class BalanceGroup(serializers.Serializer):
    entity_code = serializers.CharField()
    currency = serializers.CharField()
    accounts = BalanceAccount(many=True)
    buckets = serializers.DictField(child=serializers.CharField())


# Balance Response
class BalanceResponse(serializers.Serializer):
    basis = serializers.CharField()
    payable_available = serializers.BooleanField()
    results = BalanceGroup(many=True)


# Statement Entry
class StatementEntry(serializers.Serializer):
    entry_id = serializers.UUIDField()
    transaction_id = serializers.UUIDField()
    recorded_at = serializers.DateTimeField(default_timezone=UTC)
    entity_code = serializers.CharField()
    account_code = serializers.CharField()
    side = serializers.CharField()
    amount = serializers.CharField()


# Statement Total
class StatementTotal(serializers.Serializer):
    entity_code = serializers.CharField()
    debits = serializers.CharField()
    credits = serializers.CharField()


# Statement Response
class StatementResponse(serializers.Serializer):
    basis = serializers.CharField()
    payable_available = serializers.BooleanField()
    currency = serializers.CharField()
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    totals = StatementTotal(many=True)
    entries = StatementEntry(many=True)


# Settlement Row
class SettlementRow(serializers.Serializer):
    id = serializers.UUIDField()
    vendor_id = serializers.UUIDField()
    entity_code = serializers.CharField()
    currency = serializers.CharField()
    status = serializers.CharField()
    period_start = serializers.DateTimeField()
    cutoff = serializers.DateTimeField()
    recorded_at = serializers.DateTimeField()
    item_count = serializers.IntegerField()


# Settlement Line
class SettlementLine(serializers.Serializer):
    id = serializers.UUIDField()
    entry_id = serializers.UUIDField()
    suborder_id = serializers.UUIDField()
    side = serializers.CharField(source="entry.side")
    amount = serializers.SerializerMethodField()

    def get_amount(self, obj) -> str:
        return minor_display(obj.entry.amount_minor)


# Settlement Event
class SettlementEvent(serializers.Serializer):
    status = serializers.CharField()
    recorded_at = serializers.DateTimeField()


# Settlement Detail
class SettlementDetail(SettlementRow):
    items = SettlementLine(many=True)
    history = SettlementEvent(many=True)


# Payout Row
class PayoutRow(serializers.Serializer):
    id = serializers.UUIDField()
    vendor_id = serializers.UUIDField()
    entity_code = serializers.CharField()
    currency = serializers.CharField()
    recorded_at = serializers.DateTimeField()
    amount = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    attempt_prepared = serializers.BooleanField()
    utr_evidence_recorded = serializers.BooleanField()

    def get_amount(self, obj) -> str:
        return minor_display(obj.amount_minor)

    def get_status(self, obj) -> str:
        return "DRAFT"


# Settlement Page
class SettlementPage(serializers.Serializer):
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    results = SettlementRow(many=True)


# Payout Page
class PayoutPage(SettlementPage):
    results = PayoutRow(many=True)


# Evidence Endpoint
class EvidenceView(JournalView):
    """Share FIN-1 authentication, throttling, error and cache boundaries."""

    seller_permission = ""
    admin_permission = ""

    def scope(self):
        return finance_vendor_scope(self.request.user, admin=self.admin, seller_permission=self.seller_permission,
                                    admin_permission=self.admin_permission)


# Balance Endpoint
class BalanceView(EvidenceView):
    seller_permission = "finance.balance.read"
    admin_permission = "finance.balance.view"

    def balance(self, request):
        vendor = self.scope()
        params = self.query(AdminBalanceFilters if self.admin else BalanceFilters)
        vendor_id = params.pop("vendor_id") if self.admin else vendor
        return Response(BalanceResponse(project_balances(vendor_id=vendor_id, **params)).data)


# Record Endpoint
class RecordView(EvidenceView):
    # List Endpoint
    def list(self, request):
        vendor = self.scope()
        params = self.query(AdminLedgerFilters if self.admin else LedgerFilters)
        page, size = params.pop("page"), params.pop("page_size")
        lookups = {"date_from": "recorded_at__date__gte", "date_to": "recorded_at__date__lte"}
        rows = self.rows(vendor).filter(**{lookups.get(key, key): value for key, value in params.items()})
        offset = (page - 1) * size
        return Response(dict(count=rows.count(), page=page, page_size=size,
                             results=self.row_serializer(rows[offset:offset + size], many=True).data))

    # Detail Endpoint
    def retrieve(self, request, record_id):
        vendor = self.scope()
        self.query(_StrictOrderInputSerializer)
        row = self.rows(vendor).filter(pk=record_id).first()
        if row is None:
            raise NotFound()
        return Response(self.detail_serializer(row).data)


# Settlement Endpoint
class SettlementView(RecordView):
    seller_permission = "finance.settlement.read"
    admin_permission = "finance.settlement.view"
    row_serializer, detail_serializer = SettlementRow, SettlementDetail

    def rows(self, vendor):
        rows = SellerSettlement.objects.annotate(item_count=Count("items")).order_by("-recorded_at", "-id")
        if self.action == "retrieve":
            rows = rows.prefetch_related(
                Prefetch("items", queryset=SettlementItem.objects.select_related("entry").order_by("id")),
                Prefetch("history", queryset=SettlementStatusHistory.objects.order_by("recorded_at", "id")),
            )
        return rows.filter(vendor_id=vendor) if vendor is not None else rows


# Payout Endpoint
class PayoutView(RecordView):
    seller_permission = "finance.payout.read"
    admin_permission = "finance.payout.view"
    row_serializer = detail_serializer = PayoutRow

    def rows(self, vendor):
        attempts = PayoutAttempt.objects.filter(payout_id=OuterRef("pk"))
        observations = PayoutReconciliation.objects.filter(attempt__payout_id=OuterRef("pk"))
        rows = PayoutRequest.objects.annotate(attempt_prepared=Exists(attempts),
                                             utr_evidence_recorded=Exists(observations)).order_by("-recorded_at", "-id")
        return rows.filter(vendor_id=vendor) if vendor is not None else rows


# Export Renderer
class ExportRenderer(JSONRenderer):
    def render(self, data, accepted_media_type=None, renderer_context=None):
        renderer_context["response"]["Content-Type"] = "application/json"
        return super().render(data, accepted_media_type, renderer_context)


# CSV Renderer
class CSVRenderer(ExportRenderer):
    media_type = "text/csv"
    format = "csv"


# PDF Renderer
class PDFRenderer(ExportRenderer):
    media_type = "application/pdf"
    format = "pdf"


# Statement Endpoint
class StatementView(EvidenceView):
    seller_permission = "finance.statement.read"
    admin_permission = "finance.statement.view"

    def get_renderers(self):
        renderers = super().get_renderers()
        if self.action == "csv":
            renderers.append(CSVRenderer())
        if self.action == "pdf":
            renderers.append(PDFRenderer())
        return renderers

    def data(self, *, download=False):
        vendor = self.scope()
        if download:
            finance_vendor_scope(self.request.user, admin=self.admin, seller_permission="finance.statement.download",
                                 admin_permission="finance.statement.export")
        params = self.query(AdminStatementFilters if self.admin else StatementFilters)
        vendor_id = params.pop("vendor_id") if self.admin else vendor
        return statement(vendor_id=vendor_id, **params)

    def read(self, request):
        return Response(StatementResponse(self.data()).data)

    def csv(self, request):
        return self.attachment(statement_csv(self.data(download=True)), "text/csv; charset=utf-8", "csv")

    def pdf(self, request):
        return self.attachment(statement_pdf(self.data(download=True)), "application/pdf", "pdf")

    def attachment(self, content, mime, extension):
        response = HttpResponse(content, content_type=mime)
        response["Content-Disposition"] = f'attachment; filename="seller-ledger-statement.{extension}"'
        response["X-Content-Type-Options"] = "nosniff"
        return response


# Documented View
def documented_view(base, *, scope, action, operation, query=None, output=None, mime=None):
    """Install response schemas once per route without coupling seller and admin inputs."""
    description = {
        "balances": "Sealed seller ledger balances. Only explicitly classified accounts contribute to buckets.",
        "settlements": "Draft and review evidence. Settlement release is disabled.",
        "settlement": "Original ledger entry claims and status history. Settlement release is disabled.",
        "payouts": "Prepared payout evidence. No payment has been submitted by this workflow.",
        "payout": "Prepared payout evidence with private bank identifiers and UTR omitted.",
        "statement": "Recorded ledger activity for an inclusive UTC date range. Payable earnings are unavailable.",
        "statement_csv": "CSV of recorded ledger activity. Requires an additional statement export permission.",
        "statement_pdf": "PDF of recorded ledger activity. Requires an additional statement export permission.",
    }[operation]

    @extend_schema(
        operation_id=f"{scope}_finance_{operation}", tags=["Seller Finance" if scope == "vendor" else "Admin Finance"],
        description=description, parameters=[query] if query else [],
        responses={(200, mime): OpenApiTypes.BINARY} if mime else {200: output},
    )
    def handler(self, request, **kwargs):
        return getattr(base, action)(self, request, **kwargs)

    return type(f"{scope.title()}{operation.title().replace('_', '')}View", (base,),
                {action: handler, "admin": scope == "admin"}).as_view({"get": action})

