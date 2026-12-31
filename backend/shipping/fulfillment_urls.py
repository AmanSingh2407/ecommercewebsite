"""URL routes for Marketplace Shipment & Fulfillment REST APIs (MV-1F.13C)."""

from django.urls import path

from shipping.courier_views import (
    AdminCourierBinding, AdminCourierNotices, AdminCourierSync, AdminPackingSlip, VendorPackingSlip,
)
from shipping.fulfillment_views import (
    AdminShipmentAssignTrackingView,
    AdminShipmentCancelView,
    AdminShipmentDetailView,
    AdminShipmentListCreateView,
    AdminShipmentReadyView,
    AdminShipmentTrackingView,
    AdminShipmentTransitionView,
    CustomerShipmentDetailView,
    CustomerShipmentListView,
    CustomerShipmentTrackingView,
    VendorShipmentAssignTrackingView,
    VendorShipmentCancelView,
    VendorShipmentDetailView,
    VendorShipmentListCreateView,
    VendorShipmentReadyView,
    VendorShipmentTrackingView,
    VendorShipmentTransitionView,
)

customer_marketplace_shipment_urlpatterns = [
    path("", CustomerShipmentListView.as_view(), name="mkt-customer-shipment-list"),
    path("<uuid:shipment_id>/", CustomerShipmentDetailView.as_view(), name="mkt-customer-shipment-detail"),
    path("<uuid:shipment_id>/tracking/", CustomerShipmentTrackingView.as_view(), name="mkt-customer-shipment-tracking"),
]

vendor_shipment_urlpatterns = [
    path("", VendorShipmentListCreateView.as_view(), name="mkt-vendor-shipment-list-create"),
    path("<uuid:shipment_id>/", VendorShipmentDetailView.as_view(), name="mkt-vendor-shipment-detail"),
    path("<uuid:shipment_id>/assign-tracking/", VendorShipmentAssignTrackingView.as_view(), name="mkt-vendor-shipment-assign-tracking"),
    path("<uuid:shipment_id>/ready/", VendorShipmentReadyView.as_view(), name="mkt-vendor-shipment-ready"),
    path("<uuid:shipment_id>/transition/", VendorShipmentTransitionView.as_view(), name="mkt-vendor-shipment-transition"),
    path("<uuid:shipment_id>/cancel/", VendorShipmentCancelView.as_view(), name="mkt-vendor-shipment-cancel"),
    path("<uuid:shipment_id>/tracking/", VendorShipmentTrackingView.as_view(), name="mkt-vendor-shipment-tracking"),
]

admin_marketplace_shipment_urlpatterns = [
    path("", AdminShipmentListCreateView.as_view(), name="mkt-admin-shipment-list-create"),
    path("<uuid:shipment_id>/", AdminShipmentDetailView.as_view(), name="mkt-admin-shipment-detail"),
    path("<uuid:shipment_id>/assign-tracking/", AdminShipmentAssignTrackingView.as_view(), name="mkt-admin-shipment-assign-tracking"),
    path("<uuid:shipment_id>/ready/", AdminShipmentReadyView.as_view(), name="mkt-admin-shipment-ready"),
    path("<uuid:shipment_id>/transition/", AdminShipmentTransitionView.as_view(), name="mkt-admin-shipment-transition"),
    path("<uuid:shipment_id>/cancel/", AdminShipmentCancelView.as_view(), name="mkt-admin-shipment-cancel"),
    path("<uuid:shipment_id>/tracking/", AdminShipmentTrackingView.as_view(), name="mkt-admin-shipment-tracking"),
]

vendor_shipment_urlpatterns.append(
    path("<uuid:shipment_id>/packing-slip/", VendorPackingSlip.as_view(), name="mkt-vendor-packing-slip"),
)
admin_marketplace_shipment_urlpatterns.extend([
    path("<uuid:shipment_id>/packing-slip/", AdminPackingSlip.as_view(), name="mkt-admin-packing-slip"),
    path("<uuid:shipment_id>/courier-binding/", AdminCourierBinding.as_view(), name="mkt-admin-courier-binding"),
    path("<uuid:shipment_id>/courier-notices/", AdminCourierNotices.as_view(), name="mkt-admin-courier-notices"),
    path("<uuid:shipment_id>/courier-sync/", AdminCourierSync.as_view(), name="mkt-admin-courier-sync"),
])
