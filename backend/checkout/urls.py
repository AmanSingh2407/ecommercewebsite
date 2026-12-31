from django.urls import path
from .views import CheckoutIndexView, CheckoutPreviewView

app_name = "checkout"

# Checkout URL Routes
urlpatterns = [
    path("preview/", CheckoutPreviewView.as_view(), name="checkout-preview"),
    path("", CheckoutIndexView.as_view(), name="checkout-index"),
]
