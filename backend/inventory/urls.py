"""URL routing for inventory endpoints."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from inventory.views import InventoryViewSet, PublicAvailabilityView


app_name = "inventory"

router = DefaultRouter()
router.register("", InventoryViewSet, basename="inventory")

# Inventory URL Routes
urlpatterns = [
    path(
        "availability/",
        PublicAvailabilityView.as_view(),
        name="public-availability",
    ),
    path("", include(router.urls)),
]
