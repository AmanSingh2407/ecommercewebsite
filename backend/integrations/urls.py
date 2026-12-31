from django.urls import path
from .views import IntegrationsIndexView

app_name = "integrations"

# Integrations URL Routes
urlpatterns = [
    path("", IntegrationsIndexView.as_view(), name="integrations-index"),
]
