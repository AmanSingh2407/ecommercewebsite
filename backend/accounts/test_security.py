from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from .services import (
    EmailVerificationService, GoogleAuthService, PhoneOTPService,
    TwoStepLoginService, record_login_failure,
)
from .throttles import LoginRateThrottle


User = get_user_model()


# Authentication Security Tests
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class AuthenticationSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create(email="security@example.org", phone="1234567890",
                                        phone_verified=True, is_staff=True)
        self.client = APIClient()

    def test_disabled_staff_cannot_reactivate_by_link(self):
        token = EmailVerificationService.generate_token(self.user)
        self.user.is_active = False
        self.user.status = User.AccountStatus.INACTIVE
        self.user.save()
        with self.assertRaises(ValidationError):
            EmailVerificationService.verify_token(token)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_blocked_user_cannot_use_access_or_refresh(self):
        token = RefreshToken.for_user(self.user)
        self.user.status = User.AccountStatus.BLOCKED
        self.user.save()
        result = self.client.post("/api/v1/accounts/token/refresh/", {"refresh": str(token)})
        self.assertEqual(result.status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
        self.assertEqual(self.client.get("/api/v1/accounts/profile/").status_code, 401)

    @override_settings(DEBUG=False, SMS_GATEWAY_CONFIGURED=True)
    def test_gateway_flag_does_not_simulate_delivery(self):
        with self.assertRaises(ValidationError):
            PhoneOTPService.send_otp(self.user)
        with self.assertRaises(ValidationError):
            TwoStepLoginService.create_challenge(self.user)
        self.assertIsNone(cache.get(PhoneOTPService._get_otp_cache_key(self.user.pk)))

    @override_settings(DEBUG=True, DEV_AUTH_ENABLED=False)
    def test_debug_alone_does_not_expose_codes(self):
        with self.assertRaises(ValidationError):
            PhoneOTPService.send_otp(self.user)

    @override_settings(DEBUG=True, DEV_AUTH_ENABLED=True, SMS_GATEWAY_CONFIGURED=False)
    def test_resend_keeps_deadline_and_attempt_budget(self):
        challenge = TwoStepLoginService.create_challenge(self.user)
        cid = challenge["challenge_id"]
        key = TwoStepLoginService._challenge_key(cid)
        before = cache.get(key)
        for _ in range(4):
            with self.assertRaises(ValidationError):
                TwoStepLoginService.verify_challenge(cid, "000000")
        cache.delete(TwoStepLoginService._cooldown_key(self.user.pk))
        TwoStepLoginService.resend_challenge_otp(cid)
        self.assertEqual(cache.get(key)["created_at"], before["created_at"])
        with self.assertRaisesRegex(ValidationError, "Maximum verification"):
            TwoStepLoginService.verify_challenge(cid, "000000")
        self.assertIsNone(cache.get(key))

    @override_settings(DEBUG=True, DEV_AUTH_ENABLED=True, SMS_GATEWAY_CONFIGURED=False)
    def test_expired_or_password_changed_challenge_rejected(self):
        data = TwoStepLoginService.create_challenge(self.user)
        cid = data["challenge_id"]
        with patch("accounts.services.timezone.now", return_value=timezone.now() + timedelta(minutes=6)):
            with self.assertRaises(ValidationError):
                TwoStepLoginService.verify_challenge(cid, data["dev_otp"])
        self.user.set_unusable_password()
        self.user.save()
        with self.assertRaises(ValidationError):
            TwoStepLoginService.verify_challenge(cid, data["dev_otp"])

    def test_five_failures_lock_google_and_reset_after_expiry(self):
        for _ in range(5):
            record_login_failure(self.user)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_account_locked)
        with self.assertRaises(ValidationError):
            GoogleAuthService.authenticate_or_register_user({"email": self.user.email})
        self.user.locked_until = timezone.now() - timedelta(seconds=1)
        self.user.save()
        record_login_failure(self.user)
        self.user.refresh_from_db()
        self.assertEqual(self.user.failed_login_attempts, 1)

    @patch("accounts.services.send_mail", return_value=0)
    def test_no_delivery_does_not_leave_valid_code(self, send_mail):
        with self.assertRaises(ValidationError):
            EmailVerificationService.send_verification_otp(self.user)
        self.assertIsNone(cache.get(EmailVerificationService._otp_key(self.user.pk)))

    @override_settings(TRUST_NGINX_PROXY=False)
    def test_throttle_enforced_without_view_scope(self):
        with patch.object(LoginRateThrottle, "rate", "1/minute", create=True):
            url = "/api/v1/accounts/login/"
            self.assertEqual(self.client.post(url, {}).status_code, 400)
            self.assertEqual(self.client.post(url, {}, HTTP_X_FORWARDED_FOR="192.0.2.1").status_code, 429)
