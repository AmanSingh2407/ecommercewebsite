from django.urls import path

from .invoice_views import invoice_views


# Orders URL Routes
urlpatterns = []
for mode, prefix in (("customer", "orders/marketplace"), ("vendor", "vendor"), ("admin", "admin")):
    views = invoice_views(mode)
    routes = {"": "list", "<uuid:invoice_id>/": "retrieve",
              "<uuid:invoice_id>/items/": "items", "<uuid:invoice_id>/download/": "download"}
    if mode == "admin":
        routes["prepare/"] = "prepare"
    for suffix, action in routes.items():
        method = "post" if action == "prepare" else "get"
        urlpatterns.append(path(f"{prefix}/invoices/{suffix}", views.as_view({method: action}),
                                name=f"{mode}-invoice-{action}"))
