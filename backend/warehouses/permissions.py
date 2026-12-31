"""Warehouse access uses the signed-in user's current vendor membership."""

from rest_framework.permissions import SAFE_METHODS, BasePermission

from vendors.permissions import IsActiveVendorMember, IsActiveVendorOwner


# Warehouse Permission
class WarehousePermission(BasePermission):
    # Permission Check
    def has_permission(self, request, view) -> bool:
        permission = IsActiveVendorMember if request.method in SAFE_METHODS else IsActiveVendorOwner
        return permission().has_permission(request, view)
