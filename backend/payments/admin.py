"""Superuser-only inspection. No admin mutations or bulk actions."""
from django.contrib import admin

from .models import CODCollection, Payment, PaymentAttempt, PaymentWebhookEvent, Refund


# Financial Admin
class FinancialAdmin(admin.ModelAdmin):
    actions = None
    list_select_related = False

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields if field.name not in (self.exclude or ()))


# Payment Admin
@admin.register(Payment)
class PaymentAdmin(FinancialAdmin):
    list_display = ("id", "order_id", "method", "amount", "currency", "status", "reconciliation_required")
    list_filter = ("status", "method", "gateway_mode", "reconciliation_required")
    search_fields = ("=id", "order__order_number", "gateway_order_id", "gateway_receipt")


# Attempt Admin
@admin.register(PaymentAttempt)
class AttemptAdmin(FinancialAdmin):
    list_display = ("id", "payment_id", "attempt_number", "status", "is_settlement", "reconciliation_required")
    list_filter = ("status", "gateway_mode", "is_settlement", "reconciliation_required")
    search_fields = ("=id", "gateway_payment_id", "payment__order__order_number")
    exclude = ("idempotency_key",)


# Event Admin
@admin.register(PaymentWebhookEvent)
class EventAdmin(FinancialAdmin):
    list_display = ("gateway_event_id", "event_type", "status", "processing_attempts", "received_at")
    list_filter = ("status", "gateway_mode", "event_type")
    search_fields = ("gateway_event_id", "gateway_order_id", "gateway_payment_id", "gateway_refund_id")
    exclude = ("event_data",)


# Collection Admin
@admin.register(CODCollection)
class CollectionAdmin(FinancialAdmin):
    list_display = ("collection_number", "status", "collected_amount", "currency", "collected_at")
    list_filter = ("status", "collector_type", "collection_method")
    search_fields = ("collection_number", "courier_reference", "remittance_reference", "payment__order__order_number")
    exclude = ("idempotency_key",)


# Refund Admin
@admin.register(Refund)
class RefundAdmin(FinancialAdmin):
    list_display = ("refund_number", "payment_id", "channel", "amount", "currency", "status", "requested_at")
    list_filter = ("status", "channel", "reconciliation_required")
    search_fields = ("refund_number", "gateway_refund_id", "payment__order__order_number")
    exclude = ("idempotency_key",)
