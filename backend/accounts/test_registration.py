import re
from datetime import timedelta
from smtplib import SMTPAuthenticationError
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from .models import User
from .services import EmailVerificationService as Verification


# Registration Session Tests
@override_settings(EMAIL_VERIFICATION_FRONTEND_URL="", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class RegistrationSessionTests(TestCase):
    base = "/api/v1/accounts/"
    email = "pending@example.com"
    password = "Test-only-password-42!"

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        response = self.client.post(self.base + "register/", {
            "email": self.email, "first_name": "Test",
            "password": self.password, "password2": self.password,
        })
        self.assertEqual(response.status_code, 201)
        self.user = User.objects.get(email=self.email)
        self.code = re.search(r"\b\d{6}\b", mail.outbox[0].body).group()

    def verify(self, code=None):
        return self.client.post(self.base + "verify-email/", {"email": self.email, "otp": code or self.code})

    def test_one_session_then_normal_login(self):
        self.assertEqual(self.verify("000000").status_code, 400)
        response = self.verify()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["email_verified"])
        for name, token in (("access", AccessToken), ("refresh", RefreshToken)):
            self.assertEqual(str(token(response.data[name])["user_id"]), str(self.user.pk))
        self.assertEqual(self.verify().status_code, 400)
        self.client.post(self.base + "resend-verification/", {"email": self.email})
        self.assertEqual(len(mail.outbox), 1)
        login = self.client.post(self.base + "login/", {"email": self.email, "password": self.password})
        self.assertEqual(login.status_code, 200)

    def test_expired(self):
        with patch("accounts.services.timezone.now", return_value=timezone.now() + timedelta(seconds=301)):
            self.assertEqual(self.verify().status_code, 400)

    def test_restricted_accounts(self):
        for status in ("suspended", "blocked", "deleted"):
            User.objects.filter(pk=self.user.pk).update(status=status)
            self.assertEqual(self.verify().status_code, 400)
        User.objects.filter(pk=self.user.pk).update(status="inactive", locked_until=timezone.now()+timedelta(minutes=5))
        self.assertEqual(self.verify().status_code, 400)

    def test_non_registration_and_link_never_login(self):
        cache.delete(f"accounts:registration:{self.user.pk}")
        self.assertNotIn("access", self.verify().data)
        token = Verification.generate_token(self.user)
        self.assertNotIn("refresh", self.client.post(self.base + "verify-email/", {"token": token}).data)

    def test_resend(self):
        url = self.base + "resend-verification/"
        self.client.post(url, {"email": self.email})
        self.assertEqual(len(mail.outbox), 1)
        cache.delete(Verification._cooldown_key(self.user.pk))
        self.client.post(url, {"email": self.email})
        code = re.search(r"\b\d{6}\b", mail.outbox[-1].body).group()
        self.assertIn("refresh", self.verify(code).data)

    @patch("accounts.services.send_mail", side_effect=SMTPAuthenticationError(535, b"private"))
    def test_failed_send_is_redacted(self, send):
        cache.delete(Verification._cooldown_key(self.user.pk))
        with self.assertLogs("accounts.services", "WARNING") as logs:
            self.assertFalse(Verification.send_verification_email(self.user))
        self.assertIn("535", logs.output[0])
        self.assertNotIn("private", logs.output[0])
        self.assertIsNone(cache.get(Verification._otp_key(self.user.pk)))

    def test_staff_cannot_auto_login(self):
        User.objects.filter(pk=self.user.pk).update(is_staff=True)
        self.assertEqual(self.verify().status_code, 400)

    def test_account_changed_after_registration_cannot_auto_login(self):
        self.user.save()
        result = self.verify()
        self.assertNotIn("access", result.data)
        self.assertNotIn("refresh", result.data)

    def test_signed_link_only_verifies_even_on_first_use(self):
        token = Verification.generate_token(self.user)
        for _ in range(2):
            result = self.client.post(self.base + "verify-email/", {"token": token})
            self.assertEqual(result.status_code, 200)
            self.assertNotIn("access", result.data)
            self.assertNotIn("refresh", result.data)
        self.assertEqual(self.verify().status_code, 400)
