from rest_framework.throttling import ScopedRateThrottle


class LoginRateThrottle(ScopedRateThrottle):
    scope = "auth_login"


class RegisterRateThrottle(ScopedRateThrottle):
    scope = "auth_register"


class PasswordResetRateThrottle(ScopedRateThrottle):
    scope = "auth_password_reset"


class EmailVerifyRateThrottle(ScopedRateThrottle):
    scope = "auth_email_verify"


class OTPSendRateThrottle(ScopedRateThrottle):
    scope = "auth_otp_send"


class OTPVerifyRateThrottle(ScopedRateThrottle):
    scope = "auth_otp_verify"


class GoogleRateThrottle(ScopedRateThrottle):
    scope = "auth_google"


class LoginOTPChallengeRateThrottle(ScopedRateThrottle):
    scope = "auth_login_otp_challenge"


class LoginOTPVerifyRateThrottle(ScopedRateThrottle):
    scope = "auth_login_otp_verify"
