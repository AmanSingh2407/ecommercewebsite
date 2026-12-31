from django.conf import settings
from rest_framework.permissions import BasePermission

from . import return_access as access


# Return Access
class ReturnAccess(BasePermission):
    # Permission Check
    def has_permission(self, request, view):
        if view.mode != "admin" and not settings.MARKETPLACE_RETURNS_ENABLED:
            raise access.ReturnError("marketplace_returns_disabled")
        if view.mode == "customer":
            access.customer(request.user)
        elif view.mode == "vendor":
            access.vendor_id(request.user)
        else:
            access.admin(request.user, view.operation.permission)
        return True
