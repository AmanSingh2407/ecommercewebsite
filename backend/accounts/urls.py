from django.urls import path

from .views import (
    RegisterView,
    LoginView,
    GoogleLoginView,
    LoginOTPChallengeView,
    LoginOTPVerifyView,
    LoginOTPResendView,
    TokenRefreshView,
    LogoutView,
    ProfileView,
    AccountProfilePictureView,
    AccountProfilePictureContentView,
    ChangePasswordView,
    ForgotPasswordView,
    ResetPasswordView,
    VerifyEmailView,
    ResendEmailVerificationView,
    SendPhoneOTPView,
    VerifyPhoneOTPView,
    AddressListCreateView,
    AddressDetailView,
    StaffListCreateView,
    StaffDetailView,
)

app_name = "accounts"

# Authentication, OTP, Password & Profile Routes
urlpatterns = [
    # Authentication & JWT Lifecycle
    path("register/", RegisterView.as_view(), name="register"),
    path("login/", LoginView.as_view(), name="login"),
    path("google/", GoogleLoginView.as_view(), name="google-login"),
    path("login/otp/", LoginOTPChallengeView.as_view(), name="login-otp-challenge"),
    path("login/otp/verify/", LoginOTPVerifyView.as_view(), name="login-otp-verify"),
    path("login/otp/resend/", LoginOTPResendView.as_view(), name="login-otp-resend"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("logout/", LogoutView.as_view(), name="logout"),

    # Password Management
    path("forgot-password/", ForgotPasswordView.as_view(), name="forgot-password"),
    path("reset-password/", ResetPasswordView.as_view(), name="reset-password"),
    path("change-password/", ChangePasswordView.as_view(), name="change-password"),

    # Email Verification
    path("verify-email/", VerifyEmailView.as_view(), name="verify-email"),
    path("resend-verification/", ResendEmailVerificationView.as_view(), name="resend-verification"),

    # Phone OTP Verification
    path("otp/send/", SendPhoneOTPView.as_view(), name="otp-send"),
    path("otp/verify/", VerifyPhoneOTPView.as_view(), name="otp-verify"),

    # Current User Profile & Personal Profile Picture (SPA-12F)
    path("profile/", ProfileView.as_view(), name="profile"),
    path("profile-picture/", AccountProfilePictureView.as_view(), name="profile-picture"),
    path("profile-picture/content/", AccountProfilePictureContentView.as_view(), name="profile-picture-content"),

    # Customer Address Book
    path("addresses/", AddressListCreateView.as_view(), name="address-list-create"),
    path("addresses/<int:pk>/", AddressDetailView.as_view(), name="address-detail"),

    # Staff Management (Integrated with Authorization RBAC)
    path("staff/", StaffListCreateView.as_view(), name="staff-list-create"),
    path("staff/<int:pk>/", StaffDetailView.as_view(), name="staff-detail"),
]
