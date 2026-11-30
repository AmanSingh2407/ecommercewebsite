from django.urls import path
from .views import CartIndexView

app_name = "cart"

urlpatterns = [
    path("", CartIndexView.as_view(), name="cart-index"),
]
