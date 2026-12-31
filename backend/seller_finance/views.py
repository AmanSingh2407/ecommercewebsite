"""Seller and administrator journal reads."""
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Exists, OuterRef, Prefetch
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.viewsets import ViewSet

from accounts.authentication import AccountJWTAuthentication
from authorization.services import has_permission
from catalog.models import validate_iso_4217_currency
from orders.marketplace_serializers import _StrictOrderInputSerializer
from orders.marketplace_services import MarketplaceOrderError, _require_admin_perm, _require_vendor_owner
from vendors.models import VendorStatus
from vendors.services import VendorPermissionError

from .models import FinancialTransaction, LedgerEntry

SELLER_READ = "finance.journal.read"
ADMIN_READ = "finance.ledger.view"


# Ledger Filters
class LedgerFilters(_StrictOrderInputSerializer):
    currency = serializers.CharField(max_length=3, required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    page = serializers.IntegerField(min_value=1, max_value=2147483647, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)

    def validate_currency(self, value):
        try:
            return validate_iso_4217_currency(value)
        except DjangoValidationError as exc:
            raise ValidationError("Unsupported ledger currency.") from exc

    # Input Validation
    def validate(self, attrs):
        if "date_from" in attrs and "date_to" in attrs and attrs["date_from"] > attrs["date_to"]:
            raise ValidationError("Invalid date range.")
        return attrs


# Admin Ledger Filters
class AdminLedgerFilters(LedgerFilters):
    vendor_id = serializers.UUIDField(required=False)


# Journal Row
class JournalRow(serializers.Serializer):
    id = serializers.UUIDField()
    suborder_id = serializers.UUIDField(allow_null=True)
    currency = serializers.CharField()
    effect = serializers.CharField()
    effective_at = serializers.DateTimeField()
    recorded_at = serializers.DateTimeField()


# Admin Journal Row
class AdminJournalRow(JournalRow):
    vendor_id = serializers.UUIDField()
    entity_code = serializers.CharField()
    source_domain = serializers.CharField()
    source_id = serializers.UUIDField()
    revision = serializers.IntegerField()


# Journal Entry
class JournalEntry(serializers.Serializer):
    id = serializers.UUIDField()
    account_code = serializers.CharField(source="account.code")
    side = serializers.CharField()
    amount = serializers.SerializerMethodField()

    def get_amount(self, obj) -> str:
        return format(Decimal(obj.amount_minor).scaleb(-2), ".2f")


# Journal Detail
class JournalDetail(JournalRow):
    entries = JournalEntry(many=True)


# Admin Journal Entry
class AdminJournalEntry(JournalEntry):
    sequence = serializers.IntegerField()
    account_id = serializers.UUIDField()
    vendor_id = serializers.UUIDField(source="account.vendor_id", allow_null=True)


# Admin Journal Detail
class AdminJournalDetail(AdminJournalRow):
    entries = AdminJournalEntry(many=True)


# Journal Page
class JournalPage(serializers.Serializer):
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    results = JournalRow(many=True)


# Admin Journal Page
class AdminJournalPage(JournalPage):
    results = AdminJournalRow(many=True)


# Finance Vendor Scope
def finance_vendor_scope(actor, *, admin, seller_permission, admin_permission):
    """Return the authorized seller ID, or None for a permitted admin."""
    try:
        if admin:
            # Admin finance endpoints require an unaffiliated RBAC operator (no superuser bypass).
            _require_admin_perm(actor, admin_permission)
            return None
        # Restrict seller queries to the authenticated ACTIVE vendor owner holding the explicit permission.
        user, membership = _require_vendor_owner(actor)
        if (user.is_superuser or membership.vendor.status != VendorStatus.ACTIVE
                or not has_permission(user, seller_permission)):
            raise PermissionDenied()
        return membership.vendor_id
    except (MarketplaceOrderError, VendorPermissionError) as exc:
        raise PermissionDenied() from exc


# Ledger Scope
def ledger_scope(actor, *, admin):
    rows = FinancialTransaction.objects.filter(sealed=True)
    entries = LedgerEntry.objects.select_related("account").order_by("sequence")
    vendor_id = finance_vendor_scope(actor, admin=admin, seller_permission=SELLER_READ, admin_permission=ADMIN_READ)
    if vendor_id is not None:
        entries = entries.filter(account__vendor_id=vendor_id)
        rows = rows.filter(Exists(entries.filter(transaction_id=OuterRef("pk"))), vendor_id=vendor_id)
    return rows.order_by("-recorded_at", "-id"), entries

# Journal Endpoint
class JournalView(ViewSet):
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = [*ViewSet.throttle_classes, ScopedRateThrottle]
    throttle_scope = "marketplace_read"
    admin = False

    def finalize_response(self, *args, **kwargs):
        response = super().finalize_response(*args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        code = {
            status.HTTP_400_BAD_REQUEST: "invalid_input",
            status.HTTP_401_UNAUTHORIZED: "authentication_required",
            status.HTTP_403_FORBIDDEN: "access_denied",
            status.HTTP_404_NOT_FOUND: "not_found",
            status.HTTP_429_TOO_MANY_REQUESTS: "throttled",
        }.get(response.status_code)
        if code:
            response.data = {"error_code": code, "detail": str(exc.detail)}
        return response

    def query(self, schema):
        params = self.request.query_params
        if any(len(values) != 1 for _, values in params.lists()):
            raise ValidationError("Duplicate query parameter.")
        form = schema(data=params.dict())
        form.is_valid(raise_exception=True)
        return form.validated_data

    # List Endpoint
    def list(self, request):
        rows, _ = ledger_scope(request.user, admin=self.admin)
        params = self.query(AdminLedgerFilters if self.admin else LedgerFilters)
        page, size = params.pop("page"), params.pop("page_size")
        lookups = {"date_from": "recorded_at__date__gte", "date_to": "recorded_at__date__lte"}
        rows = rows.filter(**{lookups.get(key, key): value for key, value in params.items()})
        row_type = AdminJournalRow if self.admin else JournalRow
        offset = (page - 1) * size
        return Response({
            "count": rows.count(), "page": page, "page_size": size,
            "results": row_type(rows[offset:offset + size], many=True).data,
        })

    # Detail Endpoint
    def retrieve(self, request, transaction_id):
        rows, entries = ledger_scope(request.user, admin=self.admin)
        self.query(_StrictOrderInputSerializer)
        row = rows.prefetch_related(Prefetch("entries", queryset=entries)).filter(pk=transaction_id).first()
        if row is None:
            raise NotFound()
        serializer = AdminJournalDetail if self.admin else JournalDetail
        return Response(serializer(row).data)


@extend_schema_view(
    list=extend_schema(
        operation_id="vendor_finance_transactions", tags=["Seller Finance"], parameters=[LedgerFilters],
        description="Active seller OWNER with finance.journal.read. Lists sealed transactions with seller-owned legs.",
        responses={200: JournalPage, 403: OpenApiResponse(description="Permission required")},
    ),
    retrieve=extend_schema(
        operation_id="vendor_finance_transaction", tags=["Seller Finance"],
        description="Only seller-owned entries are returned. Foreign transactions return 404.",
        responses={200: JournalDetail, 404: OpenApiResponse(description="Unavailable transaction")},
    ),
)
# Seller Journal Endpoint
class SellerJournalView(JournalView):
    pass


@extend_schema_view(
    list=extend_schema(
        operation_id="admin_finance_transactions", tags=["Admin Finance"], parameters=[AdminLedgerFilters],
        description="Unaffiliated active staff with finance.ledger.view. Lists sealed journal headers.",
        responses={200: AdminJournalPage, 403: OpenApiResponse(description="Permission required")},
    ),
    retrieve=extend_schema(
        operation_id="admin_finance_transaction", tags=["Admin Finance"],
        description="Returns all entries in a sealed transaction. Requires finance.ledger.view.",
        responses={200: AdminJournalDetail, 404: OpenApiResponse(description="Unavailable transaction")},
    ),
)
# Admin Journal Endpoint
class AdminJournalView(JournalView):
    admin = True
