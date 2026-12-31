from django.urls import path

from .vendor_customer_views import CustomerDetail, CustomerHistory, CustomerList

# Orders URL Routes
urlpatterns = [
    path("", CustomerList.as_view(), name="vendor-customers-list"),
    path("<uuid:customer_id>/", CustomerDetail.as_view(), name="vendor-customers-detail"),
    path("<uuid:customer_id>/orders/", CustomerHistory.as_view(), name="vendor-customers-orders"),
]
