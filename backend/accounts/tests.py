import django
django.setup()
import json
import re
from unittest.mock import MagicMock, patch
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.signing import TimestampSigner
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIRequestFactory

from accounts.models import Address
from accounts.serializers import (
    RegisterSerializer,
    CustomTokenObtainPairSerializer,
    UserProfileSerializer,
    ChangePasswordSerializer,
    ForgotPasswordSerializer,
    ResetPasswordSerializer,
    VerifyEmailSerializer,
    ResendEmailVerificationSerializer,
    SendPhoneOTPSerializer,
    VerifyPhoneOTPSerializer,
    GoogleAuthSerializer,
    LoginOTPChallengeInputSerializer,
    LoginOTPVerifySerializer,
    LoginOTPResendSerializer,
    AddressSerializer,
    StaffCreateSerializer,
    StaffUpdateSerializer,
)
from accounts.services import (
    EmailVerificationService,
    PhoneOTPService,
    GoogleAuthService,
    TwoStepLoginService,
    EMAIL_VERIFICATION_SALT,
)
from accounts.throttles import (
    LoginRateThrottle,
    RegisterRateThrottle,
    PasswordResetRateThrottle,
    EmailVerifyRateThrottle,
    OTPSendRateThrottle,
    OTPVerifyRateThrottle,
    GoogleRateThrottle,
    LoginOTPChallengeRateThrottle,
    LoginOTPVerifyRateThrottle,
)
from accounts.views import (
    IsStoreAdmin,
    RegisterView,
    LoginView,
    GoogleLoginView,
    LoginOTPChallengeView,
    LoginOTPVerifyView,
    LoginOTPResendView,
    ForgotPasswordView,
    ResetPasswordView,
    VerifyEmailView,
    ResendEmailVerificationView,
    SendPhoneOTPView,
    VerifyPhoneOTPView,
    ProfileView,
)
from authorization.models import Role

User = get_user_model()


# Account Authentication, OTP & Profile Test Suite
class RegisterSerializerUnitTestCase(SimpleTestCase):
    """
    Tests for RegisterSerializer validation rules.
    """

    @patch("django.db.models.query.QuerySet.exists", return_value=False)
    def test_password_mismatch_raises_validation_error(self, mock_exists):
        data = {
            "email": "test@example.com",
            "first_name": "Test",
            "password": "Password123!",
            "password2": "DifferentPassword123!",
        }
        serializer = RegisterSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn("password2", serializer.errors)

    @patch("django.db.models.query.QuerySet.exists", return_value=True)
    def test_duplicate_email_rejected(self, mock_exists):
        data = {
            "email": "duplicate@example.com",
            "first_name": "Existing",
            "password": "Password123!",
            "password2": "Password123!",
        }
        serializer = RegisterSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn("email", serializer.errors)


# Login Token Serializer Unit Test Case
class LoginTokenSerializerUnitTestCase(SimpleTestCase):
    """
    Tests for CustomTokenObtainPairSerializer account status enforcement and token claims.
    """

    def setUp(self):
        self.serializer = CustomTokenObtainPairSerializer()

    def test_locked_account_rejected(self):
        user = User(
            id=1,
            email="locked@example.com",
            is_active=True,
            status=User.AccountStatus.ACTIVE,
            failed_login_attempts=5,
            locked_until=timezone.now() + timezone.timedelta(minutes=15),
        )
        with patch("accounts.serializers.User.objects.filter") as mock_filter:
            mock_filter.return_value.first.return_value = user
            with self.assertRaises(ValidationError) as ctx:
                self.serializer.validate({"email": "locked@example.com", "password": "any"})
            self.assertIn("temporarily locked", str(ctx.exception))

    def test_suspended_account_rejected(self):
        user = User(
            id=2,
            email="suspended@example.com",
            is_active=True,
            status=User.AccountStatus.SUSPENDED,
        )
        with patch("accounts.serializers.User.objects.filter") as mock_filter:
            mock_filter.return_value.first.return_value = user
            with self.assertRaises(ValidationError) as ctx:
                self.serializer.validate({"email": "suspended@example.com", "password": "any"})
            self.assertIn("suspended", str(ctx.exception))

    def test_blocked_account_rejected(self):
        user = User(
            id=3,
            email="blocked@example.com",
            is_active=True,
            status=User.AccountStatus.BLOCKED,
        )
        with patch("accounts.serializers.User.objects.filter") as mock_filter:
            mock_filter.return_value.first.return_value = user
            with self.assertRaises(ValidationError) as ctx:
                self.serializer.validate({"email": "blocked@example.com", "password": "any"})
            self.assertIn("blocked", str(ctx.exception))

    @patch("accounts.serializers.get_user_roles")
    @patch("rest_framework_simplejwt.tokens.OutstandingToken.objects.create")
    def test_jwt_custom_claims_embedded(self, mock_create, mock_roles):
        mock_roles.return_value = [
            Role(name="Store Owner", code="store_owner"),
            Role(name="Order Manager", code="order_manager"),
        ]
        user = User(
            id=10,
            email="owner@store.com",
            first_name="Admin",
            last_name="Owner",
            status=User.AccountStatus.ACTIVE,
            is_staff=True,
            is_superuser=True,
        )
        token = CustomTokenObtainPairSerializer.get_token(user)
        self.assertEqual(token["email"], "owner@store.com")
        self.assertEqual(token["first_name"], "Admin")
        self.assertTrue(token["is_staff"])
        self.assertIn("store_owner", token["roles"])
        self.assertIn("order_manager", token["roles"])


# Password Management Serializers Unit Test Case
class PasswordManagementSerializersUnitTestCase(SimpleTestCase):
    """
    Tests for ChangePasswordSerializer, ForgotPasswordSerializer, and ResetPasswordSerializer.
    """

    def test_change_password_mismatch(self):
        data = {
            "old_password": "OldPassword123!",
            "new_password": "NewPassword123!",
            "new_password_confirm": "MismatchPassword123!",
        }
        serializer = ChangePasswordSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn("new_password_confirm", serializer.errors)

    def test_forgot_password_email_normalization(self):
        data = {"email": "  USER@EXAMPLE.COM  "}
        serializer = ForgotPasswordSerializer(data=data)
        self.assertTrue(serializer.is_valid())
        self.assertEqual(serializer.validated_data["email"], "user@example.com")

    def test_reset_password_mismatch(self):
        data = {
            "uid": "MQ",
            "token": "valid-token",
            "new_password": "NewPassword123!",
            "new_password_confirm": "Mismatch123!",
        }
        serializer = ResetPasswordSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn("new_password_confirm", serializer.errors)


# Email Verification Service Test Case
class EmailVerificationServiceTestCase(SimpleTestCase):
    """
    Unit tests for EmailVerificationService cryptographic token handling.
    """

    def test_generate_and_verify_token_success(self):
        user = User(id=42, email="verify@example.com", email_verified=False)
        token = EmailVerificationService.generate_token(user)
        self.assertIsInstance(token, str)

        with patch("accounts.services.User.objects.get", return_value=user), \
             patch("accounts.services.User.objects.filter") as mock_filter:
            verified_user = EmailVerificationService.verify_token(token)
            self.assertEqual(verified_user.id, 42)
            self.assertTrue(verified_user.email_verified)
            mock_filter.return_value.update.assert_called_once()

    def test_tampered_token_rejected(self):
        tampered_token = "invalid:token:signature"
        with self.assertRaises(ValidationError) as ctx:
            EmailVerificationService.verify_token(tampered_token)
        self.assertIn("Invalid verification token", str(ctx.exception))

    def test_expired_token_rejected(self):
        user = User(id=42, email="verify@example.com", email_verified=False)
        signer = TimestampSigner(salt=EMAIL_VERIFICATION_SALT)
        # Sign with past timestamp
        old_token = signer.sign("42:verify@example.com")
        with patch("django.core.signing.TimestampSigner.unsign", side_effect=django.core.signing.SignatureExpired):
            with self.assertRaises(ValidationError) as ctx:
                EmailVerificationService.verify_token(old_token)
            self.assertIn("expired", str(ctx.exception))

    def test_email_mismatch_rejected(self):
        user = User(id=42, email="new_email@example.com", email_verified=False)
        # Token was signed for old_email@example.com
        signer = TimestampSigner(salt=EMAIL_VERIFICATION_SALT)
        token = signer.sign("42:old_email@example.com")
        with patch("accounts.services.User.objects.get", return_value=user):
            with self.assertRaises(ValidationError) as ctx:
                EmailVerificationService.verify_token(token)
            self.assertIn("no longer valid", str(ctx.exception))

    def test_already_verified_returns_gracefully(self):
        user = User(id=42, email="verify@example.com", email_verified=True)
        token = EmailVerificationService.generate_token(user)
        with patch("accounts.services.User.objects.get", return_value=user), \
             patch.object(user, "save") as mock_save:
            verified_user = EmailVerificationService.verify_token(token)
            self.assertEqual(verified_user.id, 42)
            mock_save.assert_not_called()


# Phone OTP Service Test Case
@override_settings(DEBUG=True, DEV_AUTH_ENABLED=True, SMS_GATEWAY_CONFIGURED=False)
class PhoneOTPServiceTestCase(SimpleTestCase):
    """
    Unit tests for PhoneOTPService OTP generation, cache hashing, and verification.
    """

    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_send_otp_success_in_dev_mode(self):
        user = User(id=101, phone="+919876543210")
        with patch("accounts.services.settings.SMS_GATEWAY_CONFIGURED", False), \
             patch("accounts.services.settings.DEBUG", True):
            result = PhoneOTPService.send_otp(user)
            self.assertFalse(result["delivered"])
            self.assertIn("dev_otp", result)
            self.assertEqual(len(result["dev_otp"]), 6)

    def test_send_otp_cooldown_enforced(self):
        user = User(id=102, phone="+919876543210")
        with patch("accounts.services.settings.SMS_GATEWAY_CONFIGURED", False), \
             patch("accounts.services.settings.DEBUG", True):
            PhoneOTPService.send_otp(user)
            with self.assertRaises(ValidationError) as ctx:
                PhoneOTPService.send_otp(user)
            self.assertIn("Please wait", str(ctx.exception))

    def test_verify_otp_success(self):
        user = User(id=103, phone="+919876543210", phone_verified=False)
        with patch("accounts.services.settings.SMS_GATEWAY_CONFIGURED", False), \
             patch("accounts.services.settings.DEBUG", True):
            result = PhoneOTPService.send_otp(user)
            otp_code = result["dev_otp"]

        with patch.object(user, "save") as mock_save:
            success = PhoneOTPService.verify_otp(user, otp_code)
            self.assertTrue(success)
            self.assertTrue(user.phone_verified)
            mock_save.assert_called_once_with(update_fields=["phone_verified", "updated_at"])

    def test_verify_otp_invalid_code_decrements_attempts(self):
        user = User(id=104, phone="+919876543210", phone_verified=False)
        with patch("accounts.services.settings.SMS_GATEWAY_CONFIGURED", False), \
             patch("accounts.services.settings.DEBUG", True):
            PhoneOTPService.send_otp(user)

        with self.assertRaises(ValidationError) as ctx:
            PhoneOTPService.verify_otp(user, "000000")
        self.assertIn("2 attempt(s) remaining", str(ctx.exception))

    def test_verify_otp_max_attempts_exceeded(self):
        user = User(id=105, phone="+919876543210", phone_verified=False)
        with patch("accounts.services.settings.SMS_GATEWAY_CONFIGURED", False), \
             patch("accounts.services.settings.DEBUG", True):
            PhoneOTPService.send_otp(user)

        for _ in range(2):
            try:
                PhoneOTPService.verify_otp(user, "000000")
            except ValidationError:
                pass

        with self.assertRaises(ValidationError) as ctx:
            PhoneOTPService.verify_otp(user, "000000")
        self.assertIn("Maximum verification attempts exceeded", str(ctx.exception))

    def test_verify_otp_missing_or_expired(self):
        user = User(id=106, phone="+919876543210")
        with self.assertRaises(ValidationError) as ctx:
            PhoneOTPService.verify_otp(user, "123456")
        self.assertIn("expired or was not requested", str(ctx.exception))


# User Profile Serializer Test Case
class UserProfileSerializerTestCase(SimpleTestCase):
    """
    Tests for UserProfileSerializer and phone verification reset.
    """

    def test_phone_change_resets_phone_verified(self):
        user = User(
            id=50,
            email="user@test.com",
            first_name="John",
            last_name="Doe",
            phone="+919876543210",
            phone_verified=True,
        )
        serializer = UserProfileSerializer(instance=user, data={"phone": "+911234567890"}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with patch.object(user, "save"):
            updated_user = serializer.save()
            self.assertFalse(updated_user.phone_verified)


# Throttling Configuration Test Case
class ThrottlingConfigurationTestCase(SimpleTestCase):
    """
    Validates that DRF rate throttles are configured across sensitive auth endpoints.
    """

    def test_throttles_assigned_to_views(self):
        self.assertIn(RegisterRateThrottle, RegisterView.throttle_classes)
        self.assertIn(LoginRateThrottle, LoginView.throttle_classes)
        self.assertIn(PasswordResetRateThrottle, ForgotPasswordView.throttle_classes)
        self.assertIn(PasswordResetRateThrottle, ResetPasswordView.throttle_classes)
        self.assertIn(EmailVerifyRateThrottle, VerifyEmailView.throttle_classes)
        self.assertIn(EmailVerifyRateThrottle, ResendEmailVerificationView.throttle_classes)
        self.assertIn(OTPSendRateThrottle, SendPhoneOTPView.throttle_classes)
        self.assertIn(OTPVerifyRateThrottle, VerifyPhoneOTPView.throttle_classes)


# Address Serializer Unit Test Case
class AddressSerializerUnitTestCase(SimpleTestCase):
    """
    Tests for AddressSerializer fields and validation.
    """

    def test_address_serializer_fields(self):
        addr = Address(
            id=1,
            address_type="home",
            full_name="Delivery Recipient",
            phone="+919876543210",
            address_line_1="Flat 401, Tech Residency",
            landmark="Near Metro Station",
            city="Bengaluru",
            state="Karnataka",
            postal_code="560001",
            country="India",
            is_default=True,
        )
        serializer = AddressSerializer(addr)
        self.assertEqual(serializer.data["full_name"], "Delivery Recipient")
        self.assertEqual(serializer.data["city"], "Bengaluru")
        self.assertTrue(serializer.data["is_default"])
        self.assertNotIn("tenant", serializer.data)


# Staff Serializers Unit Test Case
class StaffSerializersUnitTestCase(SimpleTestCase):
    """
    Tests for staff creation and dynamic role validation.
    """

    @patch("accounts.serializers.User.objects.filter")
    @patch("accounts.serializers.Role.objects.filter")
    def test_staff_create_serializer_valid(self, mock_role_filter, mock_user_filter):
        mock_user_filter.return_value.exists.return_value = False
        mock_role_filter.return_value = [
            Role(name="Store Manager", code="store_manager", is_active=True)
        ]
        data = {
            "email": "newstaff@store.com",
            "first_name": "Alice",
            "last_name": "Smith",
            "password": "StrongPassword123!",
            "role_codes": ["store_manager"],
        }
        serializer = StaffCreateSerializer(data=data)
        self.assertTrue(serializer.is_valid(), serializer.errors)

    @patch("django.db.models.query.QuerySet.exists", return_value=False)
    def test_staff_create_serializer_empty_roles_rejected(self, mock_exists):
        data = {
            "email": "newstaff@store.com",
            "first_name": "Alice",
            "password": "StrongPassword123!",
            "role_codes": [],
        }
        serializer = StaffCreateSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn("role_codes", serializer.errors)


# Is Store Admin Permission Unit Test Case
class IsStoreAdminPermissionUnitTestCase(SimpleTestCase):
    """
    Tests for IsStoreAdmin permission guard.
    """

    def setUp(self):
        self.permission = IsStoreAdmin()
        self.mock_view = MagicMock()
        self.mock_request = MagicMock()

    def test_anonymous_user_denied(self):
        self.mock_request.user.is_authenticated = False
        self.assertFalse(self.permission.has_permission(self.mock_request, self.mock_view))

    def test_regular_customer_denied(self):
        self.mock_request.user.is_authenticated = True
        self.mock_request.user.is_active = True
        self.mock_request.user.is_staff = False
        self.mock_request.user.is_superuser = False
        self.assertFalse(self.permission.has_permission(self.mock_request, self.mock_view))

    def test_staff_member_allowed(self):
        self.mock_request.user.is_authenticated = True
        self.mock_request.user.is_active = True
        self.mock_request.user.is_staff = True
        self.mock_request.user.is_superuser = False
        self.assertTrue(self.permission.has_permission(self.mock_request, self.mock_view))


# Google Auth Service Test Case
class GoogleAuthServiceTestCase(SimpleTestCase):
    """
    Unit tests for GoogleAuthService OAuth 2.0 token verification and account linking.
    """

    @patch("accounts.services.urllib.request.urlopen")
    def test_verify_id_token_valid(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({
            "iss": "https://accounts.google.com",
            "sub": "google-user-123",
            "email": "googleuser@example.com",
            "email_verified": "true",
            "given_name": "Google",
            "family_name": "User",
            "aud": "valid-client-id",
        }).encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        with patch("accounts.services.settings.GOOGLE_CLIENT_ID", "valid-client-id"):
            payload = GoogleAuthService.verify_id_token("mock-google-jwt-token")
            self.assertEqual(payload["email"], "googleuser@example.com")
            self.assertEqual(payload["google_id"], "google-user-123")
            self.assertEqual(payload["given_name"], "Google")

    @patch("accounts.services.urllib.request.urlopen")
    def test_verify_id_token_invalid_issuer_rejected(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({
            "iss": "https://attacker-issuer.com",
            "sub": "bad-user",
            "email": "user@attacker.com",
            "email_verified": True,
        }).encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        with self.assertRaises(ValidationError) as ctx:
            GoogleAuthService.verify_id_token("bad-token")
        self.assertIn("Invalid Google token issuer", str(ctx.exception))

    @patch("accounts.services.urllib.request.urlopen")
    def test_verify_id_token_unverified_email_rejected(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({
            "iss": "https://accounts.google.com",
            "sub": "user-456",
            "email": "unverified@example.com",
            "email_verified": False,
            "aud": "valid-client-id",
        }).encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        with patch("accounts.services.settings.GOOGLE_CLIENT_ID", "valid-client-id"):
            with self.assertRaises(ValidationError) as ctx:
                GoogleAuthService.verify_id_token("unverified-token")
            self.assertIn("not verified by Google", str(ctx.exception))

    @patch("accounts.services.urllib.request.urlopen")
    def test_verify_id_token_audience_mismatch_rejected(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({
            "iss": "https://accounts.google.com",
            "sub": "user-789",
            "email": "user@example.com",
            "email_verified": True,
            "aud": "foreign-client-id",
        }).encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_resp

        with patch("accounts.services.settings.GOOGLE_CLIENT_ID", "my-expected-client-id"):
            with self.assertRaises(ValidationError) as ctx:
                GoogleAuthService.verify_id_token("token-with-wrong-aud")
            self.assertIn("audience mismatch", str(ctx.exception))

    @patch("accounts.services.User.objects.filter")
    @patch.object(User, "save")
    def test_authenticate_existing_user_linked(self, mock_save, mock_filter):
        existing_user = User(
            id=5,
            email="existing@example.com",
            first_name="OldName",
            status=User.AccountStatus.ACTIVE,
            is_active=True,
            email_verified=False,
        )
        mock_filter.return_value.first.return_value = existing_user

        payload = {
            "email": "existing@example.com",
            "google_id": "google-sub-555",
            "given_name": "NewGoogleName",
            "family_name": "",
        }
        user = GoogleAuthService.authenticate_or_register_user(payload)
        self.assertEqual(user.id, 5)
        self.assertTrue(user.email_verified)
        mock_save.assert_called_once()

    @patch("accounts.services.User.objects.filter")
    def test_authenticate_suspended_user_rejected(self, mock_filter):
        suspended_user = User(
            id=6,
            email="suspended@example.com",
            status=User.AccountStatus.SUSPENDED,
            is_active=True,
        )
        mock_filter.return_value.first.return_value = suspended_user

        payload = {"email": "suspended@example.com", "google_id": "google-sub-666"}
        with self.assertRaises(ValidationError) as ctx:
            GoogleAuthService.authenticate_or_register_user(payload)
        self.assertIn("suspended", str(ctx.exception))


# Two Step Login Service Test Case
@override_settings(DEBUG=True, DEV_AUTH_ENABLED=True, SMS_GATEWAY_CONFIGURED=False)
class TwoStepLoginServiceTestCase(SimpleTestCase):
    """
    Unit tests for TwoStepLoginService (2FA Password + Phone OTP).
    """

    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_create_challenge_unverified_phone_rejected(self):
        user = User(id=20, phone="+919876543210", phone_verified=False)
        with self.assertRaises(ValidationError) as ctx:
            TwoStepLoginService.create_challenge(user)
        self.assertIn("verified phone number", str(ctx.exception))

    def test_create_challenge_success(self):
        user = User(id=21, phone="+919876543210", phone_verified=True)
        with patch("accounts.services.settings.SMS_GATEWAY_CONFIGURED", False), \
             patch("accounts.services.settings.DEBUG", True):
            challenge = TwoStepLoginService.create_challenge(user)
            self.assertIn("challenge_id", challenge)
            self.assertEqual(challenge["expires_in"], 300)
            self.assertEqual(challenge["resend_cooldown"], 60)
            self.assertIn("dev_otp", challenge)

    def test_create_challenge_cooldown_enforced(self):
        user = User(id=22, phone="+919876543210", phone_verified=True)
        with patch("accounts.services.settings.SMS_GATEWAY_CONFIGURED", False), \
             patch("accounts.services.settings.DEBUG", True):
            TwoStepLoginService.create_challenge(user)
            with self.assertRaises(ValidationError) as ctx:
                TwoStepLoginService.create_challenge(user)
            self.assertIn("Please wait", str(ctx.exception))

    def test_verify_challenge_success(self):
        user = User(id=23, phone="+919876543210", phone_verified=True, status=User.AccountStatus.ACTIVE, is_active=True)
        with patch("accounts.services.settings.SMS_GATEWAY_CONFIGURED", False), \
             patch("accounts.services.settings.DEBUG", True):
            challenge = TwoStepLoginService.create_challenge(user)
            cid = challenge["challenge_id"]
            otp = challenge["dev_otp"]

        with patch("accounts.services.User.objects.get", return_value=user), \
             patch.object(user, "save") as mock_save:
            verified_user = TwoStepLoginService.verify_challenge(challenge_id=cid, otp_code=otp)
            self.assertEqual(verified_user.id, 23)
            mock_save.assert_called_once()

    def test_verify_challenge_replay_prevented(self):
        user = User(id=24, phone="+919876543210", phone_verified=True, status=User.AccountStatus.ACTIVE, is_active=True)
        with patch("accounts.services.settings.SMS_GATEWAY_CONFIGURED", False), \
             patch("accounts.services.settings.DEBUG", True):
            challenge = TwoStepLoginService.create_challenge(user)
            cid = challenge["challenge_id"]
            otp = challenge["dev_otp"]

        with patch("accounts.services.User.objects.get", return_value=user), \
             patch.object(user, "save"):
            TwoStepLoginService.verify_challenge(challenge_id=cid, otp_code=otp)

        # Second attempt with same challenge ID must be rejected
        with self.assertRaises(ValidationError) as ctx:
            TwoStepLoginService.verify_challenge(challenge_id=cid, otp_code=otp)
        self.assertIn("expired or is invalid", str(ctx.exception))

    def test_verify_challenge_incorrect_otp(self):
        user = User(id=25, phone="+919876543210", phone_verified=True)
        with patch("accounts.services.settings.SMS_GATEWAY_CONFIGURED", False), \
             patch("accounts.services.settings.DEBUG", True):
            challenge = TwoStepLoginService.create_challenge(user)
            cid = challenge["challenge_id"]

        with self.assertRaises(ValidationError) as ctx:
            TwoStepLoginService.verify_challenge(challenge_id=cid, otp_code="000000")
        self.assertIn("4 attempt(s) remaining", str(ctx.exception))

    def test_verify_challenge_max_attempts_exceeded(self):
        user = User(id=26, phone="+919876543210", phone_verified=True)
        with patch("accounts.services.settings.SMS_GATEWAY_CONFIGURED", False), \
             patch("accounts.services.settings.DEBUG", True):
            challenge = TwoStepLoginService.create_challenge(user)
            cid = challenge["challenge_id"]

        for _ in range(4):
            try:
                TwoStepLoginService.verify_challenge(challenge_id=cid, otp_code="000000")
            except ValidationError:
                pass

        with self.assertRaises(ValidationError) as ctx:
            TwoStepLoginService.verify_challenge(challenge_id=cid, otp_code="000000")
        self.assertIn("Maximum verification attempts exceeded", str(ctx.exception))


# Google And Two Step Views Test Case
class GoogleAndTwoStepViewsTestCase(SimpleTestCase):
    """
    Tests for GoogleLoginView, LoginOTPChallengeView, LoginOTPVerifyView, and LoginOTPResendView.
    """

    def test_throttles_attached_to_new_views(self):
        self.assertIn(GoogleRateThrottle, GoogleLoginView.throttle_classes)
        self.assertIn(LoginOTPChallengeRateThrottle, LoginOTPChallengeView.throttle_classes)
        self.assertIn(LoginOTPVerifyRateThrottle, LoginOTPVerifyView.throttle_classes)
        self.assertIn(LoginOTPChallengeRateThrottle, LoginOTPResendView.throttle_classes)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEBUG=False,
)
# Registration Email OTP Test Case
class RegistrationEmailOTPTestCase(SimpleTestCase):
    """
    Comprehensive tests for Customer Registration Mandatory Email OTP Verification.
    """

    def setUp(self):
        cache.clear()
        mail.outbox.clear()

    def tearDown(self):
        cache.clear()
        mail.outbox.clear()

    def _extract_otp_from_outbox(self) -> str:
        self.assertGreaterEqual(len(mail.outbox), 1)
        match = re.search(r"\b(\d{6})\b", mail.outbox[-1].body)
        self.assertIsNotNone(match, "Expected 6-digit OTP code in email body.")
        return match.group(1)

    @patch("django.db.models.query.QuerySet.exists", return_value=False)
    def test_registration_creates_inactive_unverified_account(self, mock_exists):
        data = {
            "email": "pending@example.com",
            "first_name": "Pending",
            "last_name": "User",
            "phone": "+919876543210",
            "password": "StrongPassword123!",
            "password2": "StrongPassword123!",
        }
        serializer = RegisterSerializer(data=data)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with patch("accounts.serializers.User.objects.create_user") as mock_create:
            mock_create.return_value = User(
                id=99,
                email=data["email"],
                first_name=data["first_name"],
                is_active=False,
                status=User.AccountStatus.INACTIVE,
                email_verified=False,
            )
            user = serializer.save()
            self.assertFalse(user.is_active)
            self.assertFalse(user.email_verified)
            self.assertEqual(user.status, User.AccountStatus.INACTIVE)
            mock_create.assert_called_once_with(
                password="StrongPassword123!",
                is_active=False,
                status=User.AccountStatus.INACTIVE,
                email_verified=False,
                email="pending@example.com",
                first_name="Pending",
                last_name="User",
                phone="+919876543210",
            )

    def test_unverified_account_login_rejected(self):
        unverified_user = User(
            id=100,
            email="unverified@example.com",
            email_verified=False,
            is_active=False,
            status=User.AccountStatus.INACTIVE,
        )
        with patch("accounts.serializers.User.objects.filter") as mock_filter:
            mock_filter.return_value.first.return_value = unverified_user
            serializer = CustomTokenObtainPairSerializer(data={
                "email": "unverified@example.com",
                "password": "Password123!",
            })
            with self.assertRaises(ValidationError) as ctx:
                serializer.is_valid(raise_exception=True)
            self.assertIn("email address has not been verified", str(ctx.exception))

    def test_send_email_verification_otp_success(self):
        user = User(id=101, email="otpuser@example.com", first_name="OTPUser", email_verified=False)
        res = EmailVerificationService.send_verification_otp(user)
        self.assertTrue(res["delivered"])
        self.assertNotIn("dev_otp", res)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["otpuser@example.com"])
        otp_code = self._extract_otp_from_outbox()
        self.assertEqual(len(otp_code), 6)

    def test_send_email_verification_otp_cooldown_enforced(self):
        user = User(id=102, email="cooldown@example.com", email_verified=False)
        EmailVerificationService.send_verification_otp(user)
        with self.assertRaises(ValidationError) as ctx:
            EmailVerificationService.send_verification_otp(user)
        self.assertIn("Please wait", str(ctx.exception))

    def test_verify_email_otp_success_activates_account(self):
        user = User(id=103, email="verify@example.com", email_verified=False, is_active=False, status=User.AccountStatus.INACTIVE)
        res = EmailVerificationService.send_verification_otp(user)
        self.assertNotIn("dev_otp", res)
        otp_code = self._extract_otp_from_outbox()

        with patch("accounts.services.User.objects.filter") as mock_filter, \
             patch.object(user, "save") as mock_save:
            mock_filter.return_value.first.return_value = user
            verified_user = EmailVerificationService.verify_otp(email="verify@example.com", otp_code=otp_code)
            self.assertTrue(verified_user.email_verified)
            self.assertTrue(verified_user.is_active)
            self.assertEqual(verified_user.status, User.AccountStatus.ACTIVE)
            mock_filter.return_value.update.assert_called_once()

    def test_verify_email_otp_wrong_code_decrements_attempts(self):
        user = User(id=104, email="wrong@example.com", email_verified=False)
        EmailVerificationService.send_verification_otp(user)

        with patch("accounts.services.User.objects.filter") as mock_filter:
            mock_filter.return_value.first.return_value = user
            with self.assertRaises(ValidationError) as ctx:
                EmailVerificationService.verify_otp(email="wrong@example.com", otp_code="000000")
            self.assertIn("4 attempt(s) remaining", str(ctx.exception))

    def test_verify_email_otp_max_attempts_exceeded_purges_cache(self):
        user = User(id=105, email="maxattempts@example.com", email_verified=False)
        EmailVerificationService.send_verification_otp(user)

        with patch("accounts.services.User.objects.filter") as mock_filter:
            mock_filter.return_value.first.return_value = user
            for _ in range(4):
                try:
                    EmailVerificationService.verify_otp(email="maxattempts@example.com", otp_code="000000")
                except ValidationError:
                    pass

            with self.assertRaises(ValidationError) as ctx:
                EmailVerificationService.verify_otp(email="maxattempts@example.com", otp_code="000000")
            self.assertIn("Maximum verification attempts exceeded", str(ctx.exception))

    def test_reused_email_otp_rejected(self):
        user = User(id=106, email="reuse@example.com", email_verified=False, is_active=False, status=User.AccountStatus.INACTIVE)
        res = EmailVerificationService.send_verification_otp(user)
        self.assertNotIn("dev_otp", res)
        otp_code = self._extract_otp_from_outbox()

        with patch("accounts.services.User.objects.filter") as mock_filter, \
             patch.object(user, "save"):
            mock_filter.return_value.first.return_value = user
            EmailVerificationService.verify_otp(email="reuse@example.com", otp_code=otp_code)

            # Second attempt with same OTP must fail
            with self.assertRaises(ValidationError) as ctx:
                EmailVerificationService.verify_otp(email="reuse@example.com", otp_code=otp_code)
            self.assertIn("has already been used", str(ctx.exception))
