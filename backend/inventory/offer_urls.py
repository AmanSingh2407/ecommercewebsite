"""URL routing for Vendor & Admin Offer Inventory APIs (MV-1F.8B)."""

from django.urls import path

from .offer_views import (
    AdminInventoryAdjustView,
    AdminInventoryDetailView,
    AdminInventoryListView,
    AdminInventoryMovementsView,
    AdminInventoryReservationsView,
    VendorInventoryAdjustView,
    VendorInventoryDamageView,
    VendorInventoryDetailView,
    VendorInventoryListCreateView,
    VendorInventoryMovementsView,
    VendorInventoryReservationsView,
    VendorInventoryStockInView,
    VendorInventoryStockOutView,
    VendorOfferAvailabilityView,
)

vendor_inventory_urlpatterns = [
    path("", VendorInventoryListCreateView.as_view(), name="vendor-inventory-list-create"),
    path("offers/<uuid:offer_id>/availability/", VendorOfferAvailabilityView.as_view(), name="vendor-offer-availability"),
    path("<uuid:inventory_id>/", VendorInventoryDetailView.as_view(), name="vendor-inventory-detail"),
    path("<uuid:inventory_id>/stock-in/", VendorInventoryStockInView.as_view(), name="vendor-inventory-stock-in"),
    path("<uuid:inventory_id>/stock-out/", VendorInventoryStockOutView.as_view(), name="vendor-inventory-stock-out"),
    path("<uuid:inventory_id>/adjust/", VendorInventoryAdjustView.as_view(), name="vendor-inventory-adjust"),
    path("<uuid:inventory_id>/damage/", VendorInventoryDamageView.as_view(), name="vendor-inventory-damage"),
    path("<uuid:inventory_id>/movements/", VendorInventoryMovementsView.as_view(), name="vendor-inventory-movements"),
    path("<uuid:inventory_id>/reservations/", VendorInventoryReservationsView.as_view(), name="vendor-inventory-reservations"),
]

admin_inventory_urlpatterns = [
    path("", AdminInventoryListView.as_view(), name="admin-inventory-list"),
    path("<uuid:inventory_id>/", AdminInventoryDetailView.as_view(), name="admin-inventory-detail"),
    path("<uuid:inventory_id>/adjust/", AdminInventoryAdjustView.as_view(), name="admin-inventory-adjust"),
    path("<uuid:inventory_id>/movements/", AdminInventoryMovementsView.as_view(), name="admin-inventory-movements"),
    path("<uuid:inventory_id>/reservations/", AdminInventoryReservationsView.as_view(), name="admin-inventory-reservations"),
]
