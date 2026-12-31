from django.conf import settings
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import BasePermission

from . import invoice_services as svc
from .marketplace_permissions import marketplace_orders_disabled_response


# Invoice Access
class InvoiceAccess(BasePermission):
    # Permission Check
    def has_permission(self, request, view):
        if view.mode != "admin" and (
            not settings.MARKETPLACE_INVOICES_ENABLED or not settings.MARKETPLACE_GST_ENABLED
            or marketplace_orders_disabled_response() is not None
        ):
            raise NotFound("Marketplace invoices are disabled.", code="marketplace_invoices_disabled")
        try:
            if view.mode == "admin":
                permission = svc.PERM_INVOICE_MANAGE if view.action == "prepare" else svc.PERM_INVOICE_VIEW
                svc._require_admin_perm(request.user, permission)
            elif view.mode == "vendor":
                svc._require_vendor_owner(request.user)
            else:
                svc._require_customer(request.user)
        except svc.TaxInvoiceError as exc:
            raise PermissionDenied() from exc
        return True
