"""Administrative access must be granted by effective, explicit RBAC assignments."""

from rest_framework.permissions import BasePermission

from authorization.services import get_user_permissions
from vendors.models import VendorMembership
from vendors.permissions import IsEligibleAuthenticatedUser

VIEW_MEMBERS = "vendors.view_members"
VIEW_HISTORY = "vendors.view_history"
VERIFY_DOCUMENT = "vendors.verify_document"


# Vendor Admin Permission
class VendorAdminPermission(BasePermission):
    """Reject wildcard access, missing grants and conflicted decision makers."""

    # Permission Check
    def has_permission(self, request, view) -> bool:
        if not IsEligibleAuthenticatedUser().has_permission(request, view) or request.user.is_superuser:
            return False
        handler = getattr(view, getattr(view, "action", "") or "", None)
        required = getattr(handler, "required_codes", ())
        if not required or not set(required).issubset(get_user_permissions(request.user, request)):
            return False
        vendor_id = view.kwargs.get("vendor_id")
        if vendor_id and (request.method == "POST" or getattr(handler, "sensitive", False)):
            return not VendorMembership.objects.filter(vendor_id=vendor_id, user_id=request.user.pk).exists()
        return True
