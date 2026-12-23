from rest_framework.throttling import UserRateThrottle


class LoginRateThrottle(UserRateThrottle):
    scope = "auth_login"


class RegisterRateThrottle(UserRateThrottle):
    scope = "auth_register"


class PasswordResetRateThrottle(UserRateThrottle):
    scope = "auth_password_reset"


class EmailVerifyRateThrottle(UserRateThrottle):
    scope = "auth_email_verify"


class OTPSendRateThrottle(UserRateThrottle):
    scope = "auth_otp_send"


class OTPVerifyRateThrottle(UserRateThrottle):
    scope = "auth_otp_verify"


class GoogleRateThrottle(UserRateThrottle):
    scope = "auth_google"


class LoginOTPChallengeRateThrottle(UserRateThrottle):
    scope = "auth_login_otp_challenge"


class LoginOTPVerifyRateThrottle(UserRateThrottle):
    scope = "auth_login_otp_verify"
