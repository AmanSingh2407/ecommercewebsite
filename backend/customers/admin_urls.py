"""URL patterns for global Admin Customer Management APIs (FE-1B)."""

from django.urls import path

from customers.admin_views import (
    AdminCustomerBlockView,
    AdminCustomerDetailView,
    AdminCustomerListView,
    AdminCustomerStatsView,
    AdminCustomerUnblockView,
)

admin_customer_urlpatterns = [
    path("", AdminCustomerListView.as_view(), name="admin-customers-list"),
    path("stats/", AdminCustomerStatsView.as_view(), name="admin-customers-stats"),
    path("<int:customer_id>/", AdminCustomerDetailView.as_view(), name="admin-customers-detail"),
    path("<int:customer_id>/block/", AdminCustomerBlockView.as_view(), name="admin-customers-block"),
    path("<int:customer_id>/unblock/", AdminCustomerUnblockView.as_view(), name="admin-customers-unblock"),
]
