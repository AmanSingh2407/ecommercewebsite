"""Django Admin configuration for the inventory module.

All create/configuration mutations and bulk actions route through
``inventory.services`` so audit logs, reservation guards, and invariants
cannot be bypassed through admin forms.
"""

from __future__ import annotations

from django.contrib import admin, messages
from django.http import HttpResponseRedirect
from django.utils import timezone

from inventory import services
from inventory.models import Inventory, StockMovement, StockReservation


# No Delete Admin Mixin
class NoDeleteAdminMixin:
    """Prevent hard deletions from Django Admin to preserve audit integrity."""

    def has_delete_permission(self, request, obj=None) -> bool:
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions


def _sync_instance_from_saved(target, saved) -> None:
    """Synchronize form model instance attributes after delegating persistence to services."""
    for field in target._meta.concrete_fields:
        setattr(target, field.attname, getattr(saved, field.attname))


# Inventory Admin
@admin.register(Inventory)
class InventoryAdmin(NoDeleteAdminMixin, admin.ModelAdmin):
    """Admin interface for inventory configuration and monitoring."""

    list_display = (
        "id",
        "product",
        "variant",
        "quantity",
        "reserved_quantity",
        "display_available_quantity",
        "low_stock_threshold",
        "track_inventory",
        "is_active",
        "display_stock_status",
        "updated_at",
    )
    list_filter = ("is_active", "track_inventory", "created_at", "updated_at")
    search_fields = ("product__name", "product__sku", "variant__sku", "product__slug")
    raw_id_fields = ("product", "variant")
    actions = ("deactivate_selected_inventory",)

    @admin.display(description="Available")
    def display_available_quantity(self, obj: Inventory) -> int:
        return obj.available_quantity

    @admin.display(description="Stock Status")
    def display_stock_status(self, obj: Inventory) -> str:
        return obj.stock_status

    def get_readonly_fields(self, request, obj=None):
        base_readonly = (
            "reserved_quantity",
            "display_available_quantity",
            "display_stock_status",
            "created_at",
            "updated_at",
        )
        if obj is not None:
            return ("product", "variant", "quantity") + base_readonly
        return base_readonly

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        """Convert concurrent service-layer InventoryError during admin submit into clean banner errors."""
        try:
            return super().changeform_view(
                request, object_id=object_id, form_url=form_url, extra_context=extra_context
            )
        except services.InventoryError as exc:
            detail = exc.messages[0] if hasattr(exc, "messages") else str(exc)
            self.message_user(request, detail, level=messages.ERROR)
            return HttpResponseRedirect(request.get_full_path())

    def save_model(self, request, obj, form, change) -> None:
        if not change:
            created = services.create_inventory(
                product=obj.product,
                variant=obj.variant,
                initial_quantity=obj.quantity,
                low_stock_threshold=obj.low_stock_threshold,
                track_inventory=obj.track_inventory,
                is_active=obj.is_active,
                reason="Created via Django Admin",
                reference_type="ADMIN",
                changed_by=request.user,
            )
            _sync_instance_from_saved(obj, created)
        else:
            updated = services.update_inventory_configuration(
                inventory=obj,
                low_stock_threshold=obj.low_stock_threshold,
                track_inventory=obj.track_inventory,
                is_active=obj.is_active,
            )
            _sync_instance_from_saved(obj, updated)

    @admin.action(description="Deactivate selected inventory records")
    def deactivate_selected_inventory(self, request, queryset):
        deactivated = 0
        skipped = 0
        for inv in queryset.order_by("pk"):
            try:
                services.update_inventory_configuration(inventory=inv, is_active=False)
                deactivated += 1
            except services.InventoryError as exc:
                skipped += 1
                self.message_user(
                    request,
                    f"Skipped {inv.pk}: {exc.messages[0] if hasattr(exc, 'messages') else exc}",
                    level=messages.WARNING,
                )

        if deactivated:
            self.message_user(
                request,
                f"Deactivated {deactivated} inventory record(s).",
                level=messages.SUCCESS,
            )
        elif not skipped:
            self.message_user(
                request,
                "No inventory records were selected.",
                level=messages.INFO,
            )


# Stock Movement Admin
@admin.register(StockMovement)
class StockMovementAdmin(NoDeleteAdminMixin, admin.ModelAdmin):
    """Strictly read-only admin view for physical stock movement audit history."""

    list_display = (
        "id",
        "inventory",
        "movement_type",
        "quantity",
        "previous_quantity",
        "new_quantity",
        "reference_type",
        "reference_id",
        "changed_by",
        "created_at",
    )
    list_filter = ("movement_type", "reference_type", "created_at")
    search_fields = (
        "inventory__product__name",
        "inventory__product__sku",
        "inventory__variant__sku",
        "reference_id",
        "reason",
    )
    readonly_fields = (
        "id",
        "inventory",
        "movement_type",
        "quantity",
        "previous_quantity",
        "new_quantity",
        "reference_type",
        "reference_id",
        "reason",
        "changed_by",
        "created_at",
    )

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False


# Stock Reservation Admin
@admin.register(StockReservation)
class StockReservationAdmin(NoDeleteAdminMixin, admin.ModelAdmin):
    """Read-only admin view for stock reservations with safe expiry action."""

    list_display = (
        "id",
        "inventory",
        "quantity",
        "status",
        "reference_type",
        "reference_id",
        "expires_at",
        "created_at",
    )
    list_filter = ("status", "reference_type", "expires_at", "created_at")
    search_fields = (
        "inventory__product__name",
        "inventory__product__sku",
        "inventory__variant__sku",
        "reference_id",
        "idempotency_key",
    )
    readonly_fields = (
        "id",
        "inventory",
        "quantity",
        "reference_type",
        "reference_id",
        "idempotency_key",
        "status",
        "expires_at",
        "created_at",
        "updated_at",
    )
    actions = ("expire_selected_due_reservations",)

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    @admin.action(description="Expire selected due active reservations")
    def expire_selected_due_reservations(self, request, queryset):
        now = timezone.now()
        expired = 0
        skipped = 0
        for reservation in queryset.order_by("inventory_id", "pk"):
            try:
                if (
                    reservation.status == StockReservation.Status.ACTIVE
                    and reservation.expires_at <= now
                ):
                    services.expire_reservation(reservation=reservation, now=now)
                    expired += 1
                else:
                    skipped += 1
            except services.InventoryError as exc:
                skipped += 1
                self.message_user(
                    request,
                    f"Skipped reservation {reservation.pk}: "
                    f"{exc.messages[0] if hasattr(exc, 'messages') else exc}",
                    level=messages.WARNING,
                )

        if expired:
            self.message_user(
                request,
                f"Expired {expired} due reservation(s).",
                level=messages.SUCCESS,
            )
        if skipped and not expired:
            self.message_user(
                request,
                f"Skipped {skipped} reservation(s) that were not due or not active.",
                level=messages.INFO,
            )
