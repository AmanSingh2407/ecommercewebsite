from django.urls import path
from rest_framework.parsers import JSONParser, MultiPartParser

from .ticket_views import ticket_views

# Notifications URL Routes
urlpatterns = []
for mode, prefix in (("customer", "support"), ("vendor", "vendor/support"), ("admin", "admin/support")):
    view = ticket_views(mode)
    base = f"{prefix}/tickets/"
    detail = base + "<uuid:ticket_id>/"
    routes = [
        (base, {"get": "list"} if mode == "admin" else {"get": "list", "post": "create"}, "list"),
        (detail, {"get": "retrieve"}, "detail"),
        (detail + "messages/", {"get": "messages", "post": "post_reply"}, "messages"),
        (detail + "attachments/", {"get": "attachments"} if mode == "admin"
         else {"get": "attachments", "post": "upload"}, "attachments"),
        (detail + "attachments/<uuid:attachment_id>/download/", {"get": "download"}, "download"),
    ]
    if mode == "admin":
        routes.append((detail + "status/", {"post": "status"}, "status"))
    for url, actions, name in routes:
        parsers = [MultiPartParser] if name == "attachments" and mode != "admin" else [JSONParser]
        urlpatterns.append(path(url, view.as_view(actions, parser_classes=parsers), name=f"{mode}-support-{name}"))
