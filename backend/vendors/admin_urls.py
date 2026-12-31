from django.urls import path

from vendors.admin_views import AdminVendorViewSet

app_name = "admin_vendors"


# Route
def route(pattern, method, action):
    return path(pattern, AdminVendorViewSet.as_view({method: action}), name=action)


# Vendors URL Routes
urlpatterns = [
    route("", "get", "directory"),
    route("<uuid:vendor_id>/", "get", "profile"),
    route("<uuid:vendor_id>/eligibility/", "get", "eligibility"),
    route("<uuid:vendor_id>/onboarding-progress/", "get", "progress"),
    route("<uuid:vendor_id>/members/", "get", "members"),
    route("<uuid:vendor_id>/history/", "get", "history"),
    route("<uuid:vendor_id>/kyc/", "get", "current_kyc"),
    route("<uuid:vendor_id>/kyc/history/", "get", "kyc_history"),
    route("<uuid:vendor_id>/kyc/<uuid:kyc_id>/start-review/", "post", "start_review"),
    route("<uuid:vendor_id>/kyc/<uuid:kyc_id>/approve/", "post", "approve_kyc"),
    route("<uuid:vendor_id>/kyc/<uuid:kyc_id>/reject/", "post", "reject_kyc"),
    route("<uuid:vendor_id>/kyc/<uuid:kyc_id>/request-changes/", "post", "request_changes"),
    route("<uuid:vendor_id>/documents/", "get", "documents"),
    route("<uuid:vendor_id>/documents/<uuid:document_id>/", "get", "document"),
    route("<uuid:vendor_id>/documents/<uuid:document_id>/verify/", "post", "verify_document"),
    route("<uuid:vendor_id>/documents/<uuid:document_id>/reject/", "post", "reject_document"),
    route("<uuid:vendor_id>/bank-account/", "get", "bank"),
    route("<uuid:vendor_id>/bank-account/status/", "get", "bank_status"),
    route("<uuid:vendor_id>/bank-account/reject/", "post", "reject_bank"),
    route("<uuid:vendor_id>/warehouses/", "get", "warehouses"),
    route("<uuid:vendor_id>/warehouses/<uuid:warehouse_id>/", "get", "warehouse"),
    route("<uuid:vendor_id>/warehouses/<uuid:warehouse_id>/activate/", "post", "activate_site"),
    route("<uuid:vendor_id>/warehouses/<uuid:warehouse_id>/reject/", "post", "reject_site"),
    route("<uuid:vendor_id>/warehouses/<uuid:warehouse_id>/deactivate/", "post", "deactivate_site"),
    route("<uuid:vendor_id>/activate/", "post", "activate"),
    route("<uuid:vendor_id>/suspend/", "post", "suspend"),
    route("<uuid:vendor_id>/reactivate/", "post", "reactivate"),
]
