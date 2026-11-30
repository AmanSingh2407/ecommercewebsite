from django.urls import path
from .views import VendorsIndexView

app_name = "vendors"

urlpatterns = [
    path("", VendorsIndexView.as_view(), name="vendors-index"),
]
