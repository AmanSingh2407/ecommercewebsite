"""URL routing for feature-gated Marketplace Order REST APIs (MV-1F.11C)."""

from django.urls import path

from .marketplace_views import (
    AdminMarketplaceOrderCancelView,
    AdminMarketplaceOrderDetailView,
    AdminMarketplaceOrderListView,
    AdminSubOrderCancelView,
    AdminSubOrderDetailView,
    AdminSubOrderHistoryView,
    AdminSubOrderListView,
    AdminSubOrderTransitionView,
    CustomerMarketplaceOrderCancelView,
    CustomerMarketplaceOrderDetailView,
    CustomerMarketplaceOrderHistoryView,
    CustomerMarketplaceOrderListCreateView,
    CustomerMarketplaceOrderSubOrdersView,
    VendorSubOrderCancelView,
    VendorSubOrderDetailView,
    VendorSubOrderHistoryView,
    VendorSubOrderItemsView,
    VendorSubOrderListView,
    VendorSubOrderTransitionView,
)

customer_marketplace_order_urlpatterns = [
    path("", CustomerMarketplaceOrderListCreateView.as_view(), name="mkt-orders-list-create"),
    path("<uuid:order_id>/", CustomerMarketplaceOrderDetailView.as_view(), name="mkt-orders-detail"),
    path("<uuid:order_id>/suborders/", CustomerMarketplaceOrderSubOrdersView.as_view(), name="mkt-orders-suborders"),
    path("<uuid:order_id>/history/", CustomerMarketplaceOrderHistoryView.as_view(), name="mkt-orders-history"),
    path("<uuid:order_id>/cancel/", CustomerMarketplaceOrderCancelView.as_view(), name="mkt-orders-cancel"),
]

vendor_order_urlpatterns = [
    path("", VendorSubOrderListView.as_view(), name="vendor-orders-list"),
    path("<uuid:suborder_id>/", VendorSubOrderDetailView.as_view(), name="vendor-orders-detail"),
    path("<uuid:suborder_id>/items/", VendorSubOrderItemsView.as_view(), name="vendor-orders-items"),
    path("<uuid:suborder_id>/history/", VendorSubOrderHistoryView.as_view(), name="vendor-orders-history"),
    path("<uuid:suborder_id>/transition/", VendorSubOrderTransitionView.as_view(), name="vendor-orders-transition"),
    path("<uuid:suborder_id>/cancel/", VendorSubOrderCancelView.as_view(), name="vendor-orders-cancel"),
]

admin_marketplace_order_urlpatterns = [
    path("", AdminMarketplaceOrderListView.as_view(), name="admin-mkt-orders-list"),
    path("suborders/", AdminSubOrderListView.as_view(), name="admin-mkt-suborders-list"),
    path("suborders/<uuid:suborder_id>/", AdminSubOrderDetailView.as_view(), name="admin-mkt-suborders-detail"),
    path("suborders/<uuid:suborder_id>/history/", AdminSubOrderHistoryView.as_view(), name="admin-mkt-suborders-history"),
    path("suborders/<uuid:suborder_id>/transition/", AdminSubOrderTransitionView.as_view(), name="admin-mkt-suborders-transition"),
    path("suborders/<uuid:suborder_id>/cancel/", AdminSubOrderCancelView.as_view(), name="admin-mkt-suborders-cancel"),
    path("<uuid:order_id>/", AdminMarketplaceOrderDetailView.as_view(), name="admin-mkt-orders-detail"),
    path("<uuid:order_id>/cancel/", AdminMarketplaceOrderCancelView.as_view(), name="admin-mkt-orders-cancel"),
]
