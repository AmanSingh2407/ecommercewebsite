from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

app_name = "shipping"

router = SimpleRouter()
router.register("zones", views.ShippingZoneViewSet, basename="zone")
router.register("zone-rules", views.ShippingZoneRuleViewSet, basename="zone-rule")
router.register("methods", views.ShippingMethodViewSet, basename="method")
router.register("rates", views.ShippingRateViewSet, basename="rate")

# Shipping URL Routes
urlpatterns = [
    path("", views.ShippingIndexView.as_view(), name="shipping-index"),
    path("serviceability/", views.ShippingServiceabilityView.as_view(), name="serviceability"),
    path("available-methods/", views.ShippingAvailableMethodsView.as_view(), name="available-methods"),
    path("quote/", views.ShippingQuoteView.as_view(), name="quote"),
    *router.urls,
]
