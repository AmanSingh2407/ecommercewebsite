from django.urls import path
from .views import ReportsIndexView

app_name = "reports"

# Reports URL Routes
urlpatterns = [
    path("", ReportsIndexView.as_view(), name="reports-index"),
]
