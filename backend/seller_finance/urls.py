from django.urls import path

from . import evidence_views as evidence
from .views import AdminJournalView, AdminLedgerFilters, LedgerFilters, SellerJournalView

# Seller Finance URL Routes
urlpatterns = []
for scope, view in (("vendor", SellerJournalView), ("admin", AdminJournalView)):
    prefix = f"{scope}/finance/transactions/"
    urlpatterns.extend([
        path(prefix, view.as_view({"get": "list"}), name=f"{scope}-finance-transactions"),
        path(prefix + "<uuid:transaction_id>/", view.as_view({"get": "retrieve"}),
             name=f"{scope}-finance-transaction"),
    ])
for scope in ("vendor", "admin"):
    admin = scope == "admin"
    common = AdminLedgerFilters if admin else LedgerFilters
    statement = evidence.AdminStatementFilters if admin else evidence.StatementFilters
    for suffix, base, action, name, query, output, mime in (
        ("balances/", evidence.BalanceView, "balance", "balances",
         evidence.AdminBalanceFilters if admin else evidence.BalanceFilters, evidence.BalanceResponse, None),
        ("settlements/", evidence.SettlementView, "list", "settlements", common, evidence.SettlementPage, None),
        ("settlements/<uuid:record_id>/", evidence.SettlementView, "retrieve", "settlement",
         None, evidence.SettlementDetail, None),
        ("payouts/", evidence.PayoutView, "list", "payouts", common, evidence.PayoutPage, None),
        ("payouts/<uuid:record_id>/", evidence.PayoutView, "retrieve", "payout", None, evidence.PayoutRow, None),
        ("statements/", evidence.StatementView, "read", "statement", statement, evidence.StatementResponse, None),
        ("statements/csv/", evidence.StatementView, "csv", "statement_csv", statement, None, "text/csv"),
        ("statements/pdf/", evidence.StatementView, "pdf", "statement_pdf", statement, None, "application/pdf"),
    ):
        urlpatterns.append(path(
            f"{scope}/finance/{suffix}",
            evidence.documented_view(base, scope=scope, action=action, operation=name,
                                     query=query, output=output, mime=mime),
            name=f"{scope}-finance-{name.replace('_', '-')}",
        ))
