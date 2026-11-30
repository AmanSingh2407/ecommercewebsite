from django.urls import path
from .views import NotificationsIndexView

app_name = "notifications"

urlpatterns = [
    path("", NotificationsIndexView.as_view(), name="notifications-index"),
]
