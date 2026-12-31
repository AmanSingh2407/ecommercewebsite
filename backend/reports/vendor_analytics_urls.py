from django.urls import path

from . import vendor_analytics_views as views

# Reports URL Routes
urlpatterns = [
    path(view.kind + "/", view.as_view(), name="vendor-analytics-" + view.kind)
    for view in (views.Summary, views.Sales, views.Orders, views.Products, views.Customers,
                 views.Returns, views.Inventory)
]
