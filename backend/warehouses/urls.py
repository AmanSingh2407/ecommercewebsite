from django.urls import path

from . import views

app_name = "warehouses"

# Warehouses URL Routes
urlpatterns = [
    path("", views.WarehousesIndexView.as_view(), name="warehouses-index"),
]

vendor_patterns = [
    path("", views.WarehouseCollectionView.as_view(), name="collection"),
    path("default-pickup/", views.DefaultPickupView.as_view(), name="default-pickup"),
    path("default-return/", views.DefaultReturnView.as_view(), name="default-return"),
    path("<uuid:warehouse_id>/", views.WarehouseDetailView.as_view(), name="detail"),
    path("<uuid:warehouse_id>/deactivate/", views.WarehouseDeactivateView.as_view(), name="deactivate"),
    path("<uuid:warehouse_id>/replace/", views.WarehouseReplaceView.as_view(), name="replace"),
    path("<uuid:warehouse_id>/set-default-pickup/", views.SetDefaultPickupView.as_view(), name="set-default-pickup"),
    path("<uuid:warehouse_id>/set-default-return/", views.SetDefaultReturnView.as_view(), name="set-default-return"),
    path("<uuid:warehouse_id>/documents/", views.WarehouseDocumentsCapabilityView.as_view(), name="documents"),
]
