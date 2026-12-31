from django.urls import path
from .views import ContentIndexView

app_name = "content"

# Content URL Routes
urlpatterns = [
    path("", ContentIndexView.as_view(), name="content-index"),
]
