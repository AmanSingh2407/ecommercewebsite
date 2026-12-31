from django.urls import path
from .views import PromotionsIndexView

app_name = "promotions"

# Promotions URL Routes
urlpatterns = [
    path("", PromotionsIndexView.as_view(), name="promotions-index"),
]
