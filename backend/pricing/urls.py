from django.urls import path
from .views import PricingIndexView

app_name = "pricing"

urlpatterns = [
    path("", PricingIndexView.as_view(), name="pricing-index"),
]
