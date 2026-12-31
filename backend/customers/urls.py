from django.urls import path
from .views import CustomersIndexView

app_name = "customers"

# Customers URL Routes
urlpatterns = [
    path("", CustomersIndexView.as_view(), name="customers-index"),
]
