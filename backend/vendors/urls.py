from django.urls import include, path

from warehouses.urls import vendor_patterns

from . import views
from .views import (
    AcceptSellerAgreementView,
    CurrentSellerAgreementView,
    SellerAgreementStatusView,
    VendorEligibilityView,
    VendorMemberListCreateView,
    VendorMemberRevokeView,
    VendorOnboardingProgressView,
    VendorProfileView,
    VendorRegisterView,
    VendorsIndexView,
)

app_name = "vendors"

# Vendor Onboarding, KYC, Bank & Store Profile Routes
urlpatterns = [
    path("warehouses/", include((vendor_patterns, "warehouses"))),
    path("", VendorsIndexView.as_view(), name="vendors-index"),
    path("register/", VendorRegisterView.as_view(), name="vendor-register"),
    path("me/", VendorProfileView.as_view(), name="vendor-profile"),
    path("onboarding-progress/", VendorOnboardingProgressView.as_view(), name="vendor-onboarding-progress"),
    path("eligibility/", VendorEligibilityView.as_view(), name="vendor-eligibility"),
    path("members/", VendorMemberListCreateView.as_view(), name="vendor-members"),
    path("members/<uuid:membership_id>/revoke/", VendorMemberRevokeView.as_view(), name="vendor-member-revoke"),
    path("agreements/current/", CurrentSellerAgreementView.as_view(), name="vendor-agreement-current"),
    path("agreements/accept/", AcceptSellerAgreementView.as_view(), name="vendor-agreement-accept"),
    path("agreements/status/", SellerAgreementStatusView.as_view(), name="vendor-agreement-status"),
    path("kyc/draft/", views.KYCDraftView.as_view(), name="vendor-kyc-draft"),
    path("kyc/current/", views.KYCCurrentView.as_view(), name="vendor-kyc-current"),
    path("kyc/submit/", views.KYCSubmitView.as_view(), name="vendor-kyc-submit"),
    path("kyc/withdraw/", views.KYCWithdrawView.as_view(), name="vendor-kyc-withdraw"),
    path("kyc/resubmit/", views.KYCResubmitView.as_view(), name="vendor-kyc-resubmit"),
    path("kyc/status/", views.KYCStatusView.as_view(), name="vendor-kyc-status"),
    path("kyc/history/", views.KYCHistoryView.as_view(), name="vendor-kyc-history"),
    path("kyc/documents/", views.KYCDocumentsView.as_view(), name="vendor-kyc-documents"),
    path("kyc/documents/<uuid:document_id>/", views.KYCDocumentView.as_view(), name="vendor-kyc-document"),
    path("kyc/documents/<uuid:document_id>/replace/", views.KYCReplaceView.as_view(), name="vendor-kyc-replace"),
    path("kyc/bank-account/", views.BankAccountView.as_view(), name="vendor-bank-account"),
    path("kyc/bank-account/status/", views.BankStatusView.as_view(), name="vendor-bank-status"),
    path("kyc/bank-account/submit-verification/", views.BankVerificationView.as_view(),
         name="vendor-bank-submit-verification"),
]
