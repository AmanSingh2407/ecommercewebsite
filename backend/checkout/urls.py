from django.urls import path
from .views import CheckoutIndexView

app_name = "checkout"

urlpatterns = [
    path("", CheckoutIndexView.as_view(), name="checkout-index"),
]
