from django.urls import path
from .views import WarehousesIndexView

app_name = "warehouses"

urlpatterns = [
    path("", WarehousesIndexView.as_view(), name="warehouses-index"),
]
