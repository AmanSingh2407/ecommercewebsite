from django.urls import path
from .views import ShippingIndexView

app_name = "shipping"

urlpatterns = [
    path("", ShippingIndexView.as_view(), name="shipping-index"),
]
