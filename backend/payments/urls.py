from django.urls import path
from .api import Admin, Customer, Events
from .refund_api import AdminRefunds, CustomerRefunds
from .views import RazorpayWebhookView

app_name = "payments"

# Legacy Payment, COD, Refund & Webhook Routes
urlpatterns = [
    path("refunds/", CustomerRefunds.as_view({"get": "list"}), name="refund-list"),
    path("refunds/<uuid:id>/", CustomerRefunds.as_view({"get": "retrieve"}), name="refund-detail"),
    path("admin/refunds/", AdminRefunds.as_view({"get": "list", "post": "create"}), name="admin-refunds"),
    path("admin/refunds/<uuid:id>/", AdminRefunds.as_view({"get": "retrieve"}), name="admin-refund"),
    *[path(f"admin/refunds/<uuid:id>/{action}/", AdminRefunds.as_view({"post": action}),
           name=f"refund-{action}") for action in ("approve", "reject", "cancel", "execute", "reconcile")],
    path("webhooks/razorpay/", RazorpayWebhookView.as_view(), name="razorpay-webhook"),
    path("", Customer.as_view({"get": "list"}), name="payments-index"),
    path("initiate/", Customer.as_view({"post": "initiate"}), name="initiate"),
    path("<uuid:id>/", Customer.as_view({"get": "retrieve"}), name="detail"),
    path("<uuid:id>/verify/", Customer.as_view({"post": "verify"}), name="verify"),
    path("<uuid:id>/retry/", Customer.as_view({"post": "retry"}), name="retry"),
    path("admin/", Admin.as_view({"get": "list"}), name="admin-list"),
    path("admin/<uuid:id>/", Admin.as_view({"get": "retrieve"}), name="admin-detail"),
    path("admin/<uuid:id>/reconcile/", Admin.as_view({"post": "reconcile"}), name="reconcile"),
    path("admin/<uuid:id>/recover/", Admin.as_view({"post": "recover"}), name="recover"),
    path("admin/<uuid:id>/cod/", Admin.as_view({"get": "cod"}), name="cod"),
    path("admin/<uuid:id>/cod/record/", Admin.as_view({"post": "record"}), name="cod-record"),
    path("admin/<uuid:id>/cod/verify/", Admin.as_view({"post": "verify"}), name="cod-verify"),
    path("admin/<uuid:id>/cod/reconcile/", Admin.as_view({"post": "remit"}), name="cod-reconcile"),
    path("admin/<uuid:id>/cod/dispute/", Admin.as_view({"post": "dispute"}), name="cod-dispute"),
    path("admin/<uuid:id>/cod/reject/", Admin.as_view({"post": "reject"}), name="cod-reject"),
    path("admin/webhooks/", Events.as_view({"get": "list"}), name="events"),
    path("admin/webhooks/<uuid:id>/", Events.as_view({"get": "retrieve"}), name="event"),
    path("admin/webhooks/<uuid:id>/retry/", Events.as_view({"post": "retry"}), name="event-retry"),
]
