from rest_framework.throttling import UserRateThrottle


# Login Rate Throttle
class LoginRateThrottle(UserRateThrottle):
    scope = "auth_login"


# Register Rate Throttle
class RegisterRateThrottle(UserRateThrottle):
    scope = "auth_register"


# Password Reset Rate Throttle
class PasswordResetRateThrottle(UserRateThrottle):
    scope = "auth_password_reset"


# Email Verify Rate Throttle
class EmailVerifyRateThrottle(UserRateThrottle):
    scope = "auth_email_verify"


# OTP Send Rate Throttle
class OTPSendRateThrottle(UserRateThrottle):
    scope = "auth_otp_send"


# OTP Verify Rate Throttle
class OTPVerifyRateThrottle(UserRateThrottle):
    scope = "auth_otp_verify"


# Google Rate Throttle
class GoogleRateThrottle(UserRateThrottle):
    scope = "auth_google"


# Login OTP Challenge Rate Throttle
class LoginOTPChallengeRateThrottle(UserRateThrottle):
    scope = "auth_login_otp_challenge"


# Login OTP Verify Rate Throttle
class LoginOTPVerifyRateThrottle(UserRateThrottle):
    scope = "auth_login_otp_verify"
