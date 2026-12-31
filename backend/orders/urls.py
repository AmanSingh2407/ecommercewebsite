from django.urls import path

from . import admin_views, views

app_name = "orders"
# Orders URL Routes
urlpatterns = [
    path("admin/", admin_views.AdminOrderList.as_view(), name="admin-list"),
    path("admin/<uuid:id>/", admin_views.AdminOrderDetail.as_view(), name="admin-detail"),
    path("admin/<uuid:id>/history/", admin_views.AdminOrderHistory.as_view(), name="admin-history"),
    path("admin/<uuid:id>/confirm/", admin_views.ConfirmOrder.as_view(), name="admin-confirm"),
    path("admin/<uuid:id>/process/", admin_views.ProcessOrder.as_view(), name="admin-process"),
    path("admin/<uuid:id>/pack/", admin_views.PackOrder.as_view(), name="admin-pack"),
    path("admin/<uuid:id>/ship/", admin_views.ShipOrder.as_view(), name="admin-ship"),
    path("admin/<uuid:id>/deliver/", admin_views.DeliverOrder.as_view(), name="admin-deliver"),
    path("admin/<uuid:id>/cancel/", admin_views.CancelOrder.as_view(), name="admin-cancel"),
    path("", views.CustomerOrdersView.as_view(), name="list"),
    path("<uuid:id>/", views.CustomerOrderView.as_view(), name="detail"),
    path("<uuid:id>/cancel/", views.CustomerCancelView.as_view(), name="cancel"),
    path("<uuid:id>/history/", views.CustomerHistoryView.as_view(), name="history"),
]
