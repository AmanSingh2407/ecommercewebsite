"""URL routes for Customer Gift Card REST APIs (FE-1F Phase 2)."""

from django.urls import path

from gift_cards.views import (
    CustomerGiftCardBalanceCheckView,
    CustomerGiftCardDetailView,
    CustomerGiftCardListView,
    CustomerGiftCardPurchaseCreateView,
    CustomerGiftCardPurchaseDetailView,
    CustomerGiftCardPurchaseListView,
    CustomerGiftCardRedeemView,
    CustomerGiftCardTransactionsView,
)

app_name = "gift_cards"

# Gift Cards URL Routes
urlpatterns = [
    path("", CustomerGiftCardListView.as_view(), name="gift-cards-list"),
    path("purchase/", CustomerGiftCardPurchaseCreateView.as_view(), name="gift-cards-purchase-create"),
    path("purchases/", CustomerGiftCardPurchaseListView.as_view(), name="gift-cards-purchases-list"),
    path("purchases/<uuid:purchase_id>/", CustomerGiftCardPurchaseDetailView.as_view(), name="gift-cards-purchases-detail"),
    path("balance/", CustomerGiftCardBalanceCheckView.as_view(), name="gift-cards-balance-check"),
    path("redeem/", CustomerGiftCardRedeemView.as_view(), name="gift-cards-redeem"),
    path("<uuid:card_id>/", CustomerGiftCardDetailView.as_view(), name="gift-cards-detail"),
    path("<uuid:card_id>/transactions/", CustomerGiftCardTransactionsView.as_view(), name="gift-cards-transactions"),
]
