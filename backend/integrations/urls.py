from django.urls import path
from .views import IntegrationsIndexView

app_name = "integrations"

urlpatterns = [
    path("", IntegrationsIndexView.as_view(), name="integrations-index"),
]
