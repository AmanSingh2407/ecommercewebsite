"""URL routes for Admin Gift Card Management APIs (FE-1F Phase 3)."""

from django.urls import path

from gift_cards.admin_views import (
    AdminGiftCardDetailView,
    AdminGiftCardListView,
    AdminGiftCardPurchaseDetailView,
    AdminGiftCardPurchaseListView,
    AdminGiftCardReactivateView,
    AdminGiftCardReconciliationView,
    AdminGiftCardStatsView,
    AdminGiftCardSuspendView,
    AdminGiftCardTransactionsView,
)

admin_gift_card_urlpatterns = [
    path("", AdminGiftCardListView.as_view(), name="admin-gift-cards-list"),
    path("stats/", AdminGiftCardStatsView.as_view(), name="admin-gift-cards-stats"),
    path("reconciliation/", AdminGiftCardReconciliationView.as_view(), name="admin-gift-cards-reconciliation"),
    path("purchases/", AdminGiftCardPurchaseListView.as_view(), name="admin-gift-cards-purchases-list"),
    path("purchases/<uuid:purchase_id>/", AdminGiftCardPurchaseDetailView.as_view(), name="admin-gift-cards-purchases-detail"),
    path("<uuid:card_id>/", AdminGiftCardDetailView.as_view(), name="admin-gift-cards-detail"),
    path("<uuid:card_id>/transactions/", AdminGiftCardTransactionsView.as_view(), name="admin-gift-cards-transactions"),
    path("<uuid:card_id>/suspend/", AdminGiftCardSuspendView.as_view(), name="admin-gift-cards-suspend"),
    path("<uuid:card_id>/reactivate/", AdminGiftCardReactivateView.as_view(), name="admin-gift-cards-reactivate"),
]
