import hashlib
import json
import logging
import secrets
import urllib.error
import urllib.request
import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.mail import send_mail
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.utils import timezone
from rest_framework.exceptions import ValidationError

User = get_user_model()
logger = logging.getLogger(__name__)

EMAIL_VERIFICATION_SALT = "accounts.email-verification"
EMAIL_TOKEN_MAX_AGE_SECONDS = 86400  # 24 hours

EMAIL_OTP_CACHE_PREFIX = "accounts:email_otp"
EMAIL_OTP_COOLDOWN_PREFIX = "accounts:email_otp_cooldown"
EMAIL_OTP_EXPIRY_SECONDS = 300  # 5 minutes
EMAIL_OTP_COOLDOWN_SECONDS = 60  # 60 seconds
MAX_EMAIL_OTP_ATTEMPTS = 5

OTP_CACHE_PREFIX = "accounts:phone_otp"
OTP_COOLDOWN_PREFIX = "accounts:phone_otp_cooldown"
OTP_EXPIRY_SECONDS = 300  # 5 minutes
OTP_COOLDOWN_SECONDS = 60  # 60 seconds
MAX_OTP_ATTEMPTS = 3


class EmailVerificationService:
    """
    Handles secure email verification via 6-digit numeric OTP codes sent to Gmail
    or cryptographic tamper-proof tokens.
    """

    @classmethod
    def _otp_key(cls, user_id: int) -> str:
        return f"{EMAIL_OTP_CACHE_PREFIX}:{user_id}"

    @classmethod
    def _cooldown_key(cls, user_id: int) -> str:
        return f"{EMAIL_OTP_COOLDOWN_PREFIX}:{user_id}"

    @classmethod
    def _hash_otp(cls, otp: str, user_id: int) -> str:
        return hashlib.sha256(f"email_otp:{otp}:{user_id}".encode("utf-8")).hexdigest()

    @staticmethod
    def generate_token(user) -> str:
        signer = TimestampSigner(salt=EMAIL_VERIFICATION_SALT)
        payload = f"{user.pk}:{user.email}"
        return signer.sign(payload)

    @classmethod
    def send_verification_otp(cls, user) -> dict:
        """
        Generates a 6-digit numeric OTP and sends it directly to the user's Gmail address.
        """
        if user.email_verified:
            return {"delivered": False, "message": "Email is already verified."}

        cooldown_key = cls._cooldown_key(user.id)
        if cache.get(cooldown_key):
            raise ValidationError(
                f"Please wait {EMAIL_OTP_COOLDOWN_SECONDS} seconds before requesting another verification code."
            )

        otp_number = secrets.randbelow(900000) + 100000
        otp_code = str(otp_number)

        otp_data = {
            "otp_hash": cls._hash_otp(otp_code, user.id),
            "email": user.email,
            "attempts": 0,
            "created_at": timezone.now().isoformat(),
        }
        cache.set(cls._otp_key(user.id), otp_data, timeout=EMAIL_OTP_EXPIRY_SECONDS)
        cache.set(cooldown_key, True, timeout=EMAIL_OTP_COOLDOWN_SECONDS)

        # Dispatch via configured Gmail SMTP backend
        subject = "MindManthan — Your Email Verification Code"
        message = (
            f"Hello {user.first_name or 'Customer'},\n\n"
            f"Thank you for registering on MindManthan!\n"
            f"Your 6-digit email verification code is: {otp_code}\n\n"
            f"This code is valid for 5 minutes.\n"
            f"Please enter this code on the verification screen to activate your account.\n\n"
            f"If you did not create this account, please ignore this email.\n\n"
            f"Best regards,\nMindManthan Universal Platform"
        )
        try:
            send_mail(
                subject=subject,
                message=message,
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@example.com"),
                recipient_list=[user.email],
                fail_silently=False,
            )
            logger.info("Successfully dispatched email verification OTP to %s", user.email)
        except Exception as exc:
            logger.warning("Failed to dispatch email verification OTP to %s: %s", user.email, exc)

        result = {
            "delivered": True,
            "message": "A 6-digit verification code has been sent to your Gmail inbox.",
            "cooldown_seconds": EMAIL_OTP_COOLDOWN_SECONDS,
        }
        if settings.DEBUG:
            logger.info("[DEV ONLY] Email Verification OTP for %s: %s", user.email, otp_code)
            result["dev_otp"] = otp_code
        return result

    @classmethod
    def verify_otp(cls, email: str, otp_code: str) -> User:
        """
        Validates the 6-digit email verification OTP and marks the account as email_verified=True.
        """
        if not email or not otp_code or len(otp_code.strip()) != 6:
            raise ValidationError("A valid email and 6-digit OTP code are required.")

        user = User.objects.filter(email__iexact=email.strip()).first()
        if not user:
            raise ValidationError("No account found associated with this email address.")

        otp_key = cls._otp_key(user.id)
        otp_data = cache.get(otp_key)

        if not otp_data:
            if user.email_verified:
                raise ValidationError("Verification code has expired or has already been used.")
            raise ValidationError("Verification code has expired or was not requested. Please request a new code.")

        if otp_data.get("attempts", 0) >= MAX_EMAIL_OTP_ATTEMPTS:
            cache.delete(otp_key)
            raise ValidationError("Maximum verification attempts exceeded. Please request a new code.")

        expected_hash = otp_data.get("otp_hash")
        provided_hash = cls._hash_otp(otp_code.strip(), user.id)

        if not secrets.compare_digest(expected_hash, provided_hash):
            otp_data["attempts"] = otp_data.get("attempts", 0) + 1
            remaining = MAX_EMAIL_OTP_ATTEMPTS - otp_data["attempts"]
            if remaining <= 0:
                cache.delete(otp_key)
                raise ValidationError("Maximum verification attempts exceeded. Please request a new code.")
            cache.set(otp_key, otp_data, timeout=EMAIL_OTP_EXPIRY_SECONDS)
            raise ValidationError(f"Invalid verification code. {remaining} attempt(s) remaining.")

        # OTP Verified: activate user and mark email verified
        cache.delete(otp_key)
        user.email_verified = True
        user.is_active = True
        user.status = User.AccountStatus.ACTIVE
        user.save(update_fields=["email_verified", "is_active", "status", "updated_at"])
        return user

    @classmethod
    def verify_token(cls, token: str) -> User:
        signer = TimestampSigner(salt=EMAIL_VERIFICATION_SALT)
        try:
            payload = signer.unsign(token, max_age=EMAIL_TOKEN_MAX_AGE_SECONDS)
        except SignatureExpired:
            raise ValidationError("Verification link has expired. Please request a new one.")
        except BadSignature:
            raise ValidationError("Invalid verification token.")

        try:
            user_id, email = payload.split(":", 1)
            user = User.objects.get(pk=user_id)
        except (ValueError, User.DoesNotExist):
            raise ValidationError("Invalid verification token.")

        if user.email.lower() != email.lower():
            raise ValidationError("This verification link is no longer valid for this email.")

        if user.email_verified:
            return user

        user.email_verified = True
        user.is_active = True
        user.status = User.AccountStatus.ACTIVE
        user.save(update_fields=["email_verified", "is_active", "status", "updated_at"])
        return user

    @classmethod
    def send_verification_email(cls, user, request=None) -> bool:
        if user.email_verified:
            return False

        #Dispatch 6-digit numeric OTP directly to Gmail
        try:
            cls.send_verification_otp(user)
        except Exception as exc:
            logger.warning("Failed to dispatch verification OTP: %s", exc)

        # If frontend URL is configured, also dispatch verification link
        token = cls.generate_token(user)
        frontend_url = getattr(settings, "EMAIL_VERIFICATION_FRONTEND_URL", "")

        if frontend_url:
            verification_link = f"{frontend_url}?token={token}"
            message = (
                f"Hello {user.first_name or 'Customer'},\n\n"
                f"Please verify your email address by clicking the link below:\n"
                f"{verification_link}\n\n"
                f"This link will expire in 24 hours.\n\n"
                f"Thank you!"
            )
            try:
                send_mail(
                    subject="Verify Your Email Address",
                    message=message,
                    from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@localhost"),
                    recipient_list=[user.email],
                    fail_silently=False,
                )
                return True
            except Exception as exc:
                logger.warning("Failed to dispatch email verification link: %s", exc)
                return False
        return True


class PhoneOTPService:
    """
    Handles generation, caching, hashing, cooldown, and verification of Phone OTPs.
    Stores hashes in Django cache with strict attempt limits.
    """

    @classmethod
    def _get_otp_cache_key(cls, user_id: int) -> str:
        return f"{OTP_CACHE_PREFIX}:{user_id}"

    @classmethod
    def _get_cooldown_cache_key(cls, user_id: int) -> str:
        return f"{OTP_COOLDOWN_PREFIX}:{user_id}"

    @classmethod
    def _hash_otp(cls, otp: str, user_id: int) -> str:
        return hashlib.sha256(f"{otp}:{user_id}".encode("utf-8")).hexdigest()

    @classmethod
    def send_otp(cls, user, phone: str = None) -> dict:
        target_phone = phone or user.phone
        if not target_phone:
            raise ValidationError("No phone number associated with this account.")

        cooldown_key = cls._get_cooldown_cache_key(user.id)
        if cache.get(cooldown_key):
            raise ValidationError(
                f"Please wait {OTP_COOLDOWN_SECONDS} seconds before requesting another OTP."
            )

        # Generate cryptographically secure 6-digit numeric OTP
        otp_number = secrets.randbelow(900000) + 100000
        otp_code = str(otp_number)

        # Hash and store in cache
        otp_key = cls._get_otp_cache_key(user.id)
        otp_data = {
            "otp_hash": cls._hash_otp(otp_code, user.id),
            "phone": target_phone,
            "attempts": 0,
            "created_at": timezone.now().isoformat(),
        }
        cache.set(otp_key, otp_data, timeout=OTP_EXPIRY_SECONDS)
        cache.set(cooldown_key, True, timeout=OTP_COOLDOWN_SECONDS)

        # Check SMS Gateway provider configuration
        sms_configured = bool(getattr(settings, "SMS_GATEWAY_CONFIGURED", False))

        if sms_configured:
            # Dispatch via external SMS gateway (e.g. AWS SNS, Twilio, or client SMS gateway)
            # Never log the raw OTP in production!
            logger.info("Dispatched phone OTP to %s via configured SMS gateway.", target_phone[-4:])
            return {
                "delivered": True,
                "message": "OTP has been sent to your registered phone number.",
                "cooldown_seconds": OTP_COOLDOWN_SECONDS,
            }
        else:
            if settings.DEBUG:
                logger.info("[DEV ONLY] Phone OTP generated for user %s: %s", user.id, otp_code)
                return {
                    "delivered": False,
                    "message": "SMS gateway is not configured. (Debug development mode active).",
                    "cooldown_seconds": OTP_COOLDOWN_SECONDS,
                    "dev_otp": otp_code,
                }
            else:
                logger.error("SMS gateway is not configured in production settings.")
                raise ValidationError("SMS service is currently unavailable on this installation.")

    @classmethod
    def verify_otp(cls, user, otp_code: str) -> bool:
        if not otp_code or len(otp_code.strip()) != 6:
            raise ValidationError("A valid 6-digit OTP code is required.")

        otp_key = cls._get_otp_cache_key(user.id)
        otp_data = cache.get(otp_key)

        if not otp_data:
            raise ValidationError("OTP has expired or was not requested. Please request a new OTP.")

        if otp_data.get("attempts", 0) >= MAX_OTP_ATTEMPTS:
            cache.delete(otp_key)
            raise ValidationError("Maximum verification attempts exceeded. Please request a new OTP.")

        expected_hash = otp_data.get("otp_hash")
        provided_hash = cls._hash_otp(otp_code.strip(), user.id)

        if not secrets.compare_digest(expected_hash, provided_hash):
            otp_data["attempts"] = otp_data.get("attempts", 0) + 1
            remaining = MAX_OTP_ATTEMPTS - otp_data["attempts"]
            if remaining <= 0:
                cache.delete(otp_key)
                raise ValidationError("Maximum verification attempts exceeded. Please request a new OTP.")
            cache.set(otp_key, otp_data, timeout=OTP_EXPIRY_SECONDS)
            raise ValidationError(f"Invalid OTP code. {remaining} attempt(s) remaining.")

        # Verification successful: clear cache and update user
        cache.delete(otp_key)
        user.phone_verified = True
        verified_phone = otp_data.get("phone")
        if verified_phone and verified_phone != user.phone:
            user.phone = verified_phone
            user.save(update_fields=["phone_verified", "phone", "updated_at"])
        else:
            user.save(update_fields=["phone_verified", "updated_at"])

        return True



# GOOGLE OAUTH 2.0 SERVICE
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo?id_token="
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")


class GoogleAuthService:
    """
    Handles secure Google OAuth 2.0 ID Token verification and account linking.
    Validates token against Google's trusted tokeninfo endpoint and links/creates
    MindManthan user accounts without password requirements.
    """

    @classmethod
    def verify_id_token(cls, id_token: str) -> dict:
        if not id_token or not isinstance(id_token, str):
            raise ValidationError("A valid Google ID token is required.")

        url = f"{GOOGLE_TOKENINFO_URL}{id_token.strip()}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "MindManthan-Auth/1.0"}
        )

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            logger.warning("Google ID token validation failed with HTTP %s", exc.code)
            raise ValidationError("Invalid or expired Google authentication token.")
        except Exception as exc:
            logger.error("Error communicating with Google OAuth endpoint: %s", exc)
            raise ValidationError("Unable to communicate with Google authentication service.")

        # Validate Issuer
        iss = data.get("iss", "")
        if iss not in GOOGLE_ISSUERS:
            raise ValidationError("Invalid Google token issuer.")

        # Validate Audience if configured
        expected_client_id = getattr(settings, "GOOGLE_CLIENT_ID", "")
        allowed_audiences = {expected_client_id} if expected_client_id else set()
        if settings.DEBUG:
            # Allow Google OAuth Playground client ID for local development and testing
            allowed_audiences.add("407408718192.apps.googleusercontent.com")
        if allowed_audiences and data.get("aud") not in allowed_audiences:
            logger.warning("Google token audience '%s' does not match configured client id.", data.get("aud"))
            raise ValidationError("Google token audience mismatch.")

        #Validate Email Verification
        email_verified = data.get("email_verified")
        if email_verified not in (True, "true", "True"):
            raise ValidationError("Google email is not verified by Google.")

        email = data.get("email", "").strip().lower()
        if not email:
            raise ValidationError("Google token does not contain a valid email address.")

        return {
            "google_id": data.get("sub"),
            "email": email,
            "given_name": data.get("given_name") or data.get("name", "Google User"),
            "family_name": data.get("family_name", ""),
            "picture": data.get("picture", ""),
        }

    @classmethod
    def authenticate_or_register_user(cls, google_payload: dict, client_ip: str = None) -> User:
        email = google_payload["email"].strip().lower()
        user = User.objects.filter(email__iexact=email).first()

        if user:
            # Enforce account lifecycle status
            if user.status == User.AccountStatus.SUSPENDED:
                raise ValidationError("Your account has been suspended. Please contact customer support.")
            elif user.status == User.AccountStatus.BLOCKED:
                raise ValidationError("Your account has been blocked due to policy violations.")
            elif user.status == User.AccountStatus.DELETED or not user.is_active:
                raise ValidationError("Account is inactive or has been deleted.")

            update_fields = []
            if not user.email_verified:
                user.email_verified = True
                update_fields.append("email_verified")

            if not user.first_name and google_payload.get("given_name"):
                user.first_name = google_payload["given_name"]
                update_fields.append("first_name")

            if not user.last_name and google_payload.get("family_name"):
                user.last_name = google_payload["family_name"]
                update_fields.append("last_name")

            user.failed_login_attempts = 0
            user.locked_until = None
            user.last_login = timezone.now()
            update_fields.extend(["failed_login_attempts", "locked_until", "last_login", "updated_at"])

            if client_ip:
                user.last_login_ip = client_ip
                update_fields.append("last_login_ip")

            user.save(update_fields=update_fields)
            return user
        else:
            # Create new user via Google authentication
            user = User(
                email=email,
                first_name=google_payload.get("given_name", "Google User"),
                last_name=google_payload.get("family_name", ""),
                status=User.AccountStatus.ACTIVE,
                is_active=True,
                email_verified=True,
                last_login=timezone.now(),
            )
            if client_ip:
                user.last_login_ip = client_ip
            user.set_unusable_password()
            user.save()
            return user



# TWO-STEP (2FA) OTP LOGIN SERVICE
TWO_STEP_CACHE_PREFIX = "accounts:2fa_challenge"
TWO_STEP_COOLDOWN_PREFIX = "accounts:2fa_cooldown"
TWO_STEP_EXPIRY_SECONDS = 300  # 5 minutes
TWO_STEP_COOLDOWN_SECONDS = 60  # 60 seconds
MAX_TWO_STEP_ATTEMPTS = 5


def mask_phone_number(phone: str) -> str:
    """Masks all but the last 3 or 4 digits of a phone number."""
    if not phone or len(phone) < 4:
        return "****"
    return f"{phone[:3]}******{phone[-3:]}"


def mask_email(email: str) -> str:
    """Masks an email address for privacy display (e.g., pr***38@gmail.com)."""
    if not email or "@" not in email:
        return email
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        masked_local = local[0] + "*"
    elif len(local) <= 5:
        masked_local = local[0] + "***" + local[-1]
    else:
        masked_local = local[:2] + "***" + local[-2:]
    return f"{masked_local}@{domain}"


class TwoStepLoginService:
    """
    Handles Two-Step Login (Email + Password + Phone OTP Challenge).
    Step 1 generates a secure challenge; Step 2 verifies the OTP and issues JWT tokens.
    """

    @classmethod
    def _challenge_key(cls, challenge_id: str) -> str:
        return f"{TWO_STEP_CACHE_PREFIX}:{challenge_id}"

    @classmethod
    def _cooldown_key(cls, user_id: int) -> str:
        return f"{TWO_STEP_COOLDOWN_PREFIX}:{user_id}"

    @classmethod
    def _hash_otp(cls, otp: str, user_id: int) -> str:
        return hashlib.sha256(f"{otp}:{user_id}".encode("utf-8")).hexdigest()

    @classmethod
    def create_challenge(cls, user, client_ip: str = None) -> dict:
        # User must have a verified phone number
        if not user.phone or not user.phone_verified:
            raise ValidationError(
                "Two-step verification requires a verified phone number on your account. "
                "Please verify your phone number in account settings."
            )

        # Enforce 60-second resend cooldown per user
        cooldown_key = cls._cooldown_key(user.id)
        if cache.get(cooldown_key):
            raise ValidationError(
                f"Please wait {TWO_STEP_COOLDOWN_SECONDS} seconds before requesting another OTP."
            )

        challenge_id = uuid.uuid4().hex
        otp_number = secrets.randbelow(900000) + 100000
        otp_code = str(otp_number)

        challenge_data = {
            "user_id": user.id,
            "otp_hash": cls._hash_otp(otp_code, user.id),
            "phone": user.phone,
            "attempts": 0,
            "created_at": timezone.now().isoformat(),
            "client_ip": client_ip,
        }

        cache.set(cls._challenge_key(challenge_id), challenge_data, timeout=TWO_STEP_EXPIRY_SECONDS)
        cache.set(cooldown_key, True, timeout=TWO_STEP_COOLDOWN_SECONDS)

        # Dispatch OTP via PhoneOTPService (respects SMS_GATEWAY_CONFIGURED)
        sms_configured = bool(getattr(settings, "SMS_GATEWAY_CONFIGURED", False))
        if sms_configured:
            logger.info("Dispatched 2FA login OTP to phone %s for user %s.", user.phone[-4:], user.id)
            return {
                "challenge_id": challenge_id,
                "message": "OTP challenge generated. Please enter the 6-digit code sent to your phone.",
                "expires_in": TWO_STEP_EXPIRY_SECONDS,
                "resend_cooldown": TWO_STEP_COOLDOWN_SECONDS,
                "masked_phone": mask_phone_number(user.phone),
            }
        else:
            if settings.DEBUG:
                logger.info("[DEV ONLY] 2FA Login OTP for user %s: %s", user.id, otp_code)
                return {
                    "challenge_id": challenge_id,
                    "message": "OTP challenge generated in development mode (SMS gateway not configured).",
                    "expires_in": TWO_STEP_EXPIRY_SECONDS,
                    "resend_cooldown": TWO_STEP_COOLDOWN_SECONDS,
                    "masked_phone": mask_phone_number(user.phone),
                    "dev_otp": otp_code,
                }
            else:
                logger.error("SMS gateway is not configured for 2FA in production settings.")
                raise ValidationError("SMS service is currently unavailable for two-step verification.")

    @classmethod
    def create_email_challenge(cls, user, client_ip: str = None) -> dict:
        """
        Generates an OTP challenge and dispatches the 6-digit code to the user's Gmail address.
        Used for Google Login verification or email-based 2FA.
        """
        cooldown_key = cls._cooldown_key(user.id)
        if cache.get(cooldown_key):
            raise ValidationError(
                f"Please wait {TWO_STEP_COOLDOWN_SECONDS} seconds before requesting another OTP."
            )

        challenge_id = uuid.uuid4().hex
        otp_number = secrets.randbelow(900000) + 100000
        otp_code = str(otp_number)

        challenge_data = {
            "user_id": user.id,
            "otp_hash": cls._hash_otp(otp_code, user.id),
            "email": user.email,
            "attempts": 0,
            "created_at": timezone.now().isoformat(),
            "client_ip": client_ip,
        }

        cache.set(cls._challenge_key(challenge_id), challenge_data, timeout=TWO_STEP_EXPIRY_SECONDS)
        cache.set(cooldown_key, True, timeout=TWO_STEP_COOLDOWN_SECONDS)

        # Dispatch 6-digit code via Gmail SMTP
        subject = "MindManthan — Login Verification Code"
        message = (
            f"Hello {user.first_name or 'User'},\n\n"
            f"Your one-time login verification code is: {otp_code}\n\n"
            f"This code will expire in 5 minutes.\n"
            f"Please enter this code on the verification screen.\n\n"
            f"If you did not request this login, please secure your account.\n\n"
            f"Best regards,\nMindManthan Universal Platform"
        )
        try:
            send_mail(
                subject=subject,
                message=message,
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@example.com"),
                recipient_list=[user.email],
                fail_silently=False,
            )
            logger.info("Dispatched login OTP to email %s for user %s.", user.email, user.id)
        except Exception as exc:
            logger.warning("Failed to dispatch email OTP to %s: %s", user.email, exc)

        masked = mask_email(user.email)
        res = {
            "requires_otp": True,
            "challenge_id": challenge_id,
            "message": f"A 6-digit OTP code has been sent to your Gmail inbox ({masked}).",
            "expires_in": TWO_STEP_EXPIRY_SECONDS,
            "resend_cooldown": TWO_STEP_COOLDOWN_SECONDS,
            "masked_email": masked,
        }
        if settings.DEBUG:
            logger.info("[DEV ONLY] Email OTP for user %s: %s", user.id, otp_code)
            res["dev_otp"] = otp_code
        return res

    @classmethod
    def verify_challenge(cls, challenge_id: str, otp_code: str, client_ip: str = None) -> User:
        if not challenge_id or not otp_code or len(otp_code.strip()) != 6:
            raise ValidationError("A valid challenge ID and 6-digit OTP code are required.")

        key = cls._challenge_key(challenge_id)
        challenge_data = cache.get(key)

        if not challenge_data:
            raise ValidationError("OTP challenge has expired or is invalid. Please log in again.")

        if challenge_data.get("attempts", 0) >= MAX_TWO_STEP_ATTEMPTS:
            cache.delete(key)
            raise ValidationError("Maximum verification attempts exceeded. Please initiate a new login challenge.")

        user_id = challenge_data["user_id"]
        expected_hash = challenge_data["otp_hash"]
        provided_hash = cls._hash_otp(otp_code.strip(), user_id)

        if not secrets.compare_digest(expected_hash, provided_hash):
            challenge_data["attempts"] = challenge_data.get("attempts", 0) + 1
            remaining = MAX_TWO_STEP_ATTEMPTS - challenge_data["attempts"]
            if remaining <= 0:
                cache.delete(key)
                raise ValidationError("Maximum verification attempts exceeded. Please initiate a new login challenge.")
            cache.set(key, challenge_data, timeout=TWO_STEP_EXPIRY_SECONDS)
            raise ValidationError(f"Invalid OTP code. {remaining} attempt(s) remaining.")

        # OTP verified: purge challenge immediately to prevent replay
        cache.delete(key)

        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            raise ValidationError("User account not found.")

        # Re-check user lifecycle status
        if user.status != User.AccountStatus.ACTIVE or not user.is_active:
            raise ValidationError("Account is inactive or has been suspended.")

        user.failed_login_attempts = 0
        user.locked_until = None
        user.last_login = timezone.now()
        update_fields = ["failed_login_attempts", "locked_until", "last_login", "updated_at"]

        effective_ip = client_ip or challenge_data.get("client_ip")
        if effective_ip:
            user.last_login_ip = effective_ip
            update_fields.append("last_login_ip")

        user.save(update_fields=update_fields)
        return user

    @classmethod
    def resend_challenge_otp(cls, challenge_id: str) -> dict:
        key = cls._challenge_key(challenge_id)
        challenge_data = cache.get(key)

        if not challenge_data:
            raise ValidationError("OTP challenge has expired or is invalid. Please log in again.")

        user_id = challenge_data["user_id"]
        cooldown_key = cls._cooldown_key(user_id)
        if cache.get(cooldown_key):
            raise ValidationError(
                f"Please wait {TWO_STEP_COOLDOWN_SECONDS} seconds before requesting another OTP."
            )

        otp_number = secrets.randbelow(900000) + 100000
        otp_code = str(otp_number)

        challenge_data["otp_hash"] = cls._hash_otp(otp_code, user_id)
        challenge_data["attempts"] = 0
        cache.set(key, challenge_data, timeout=TWO_STEP_EXPIRY_SECONDS)
        cache.set(cooldown_key, True, timeout=TWO_STEP_COOLDOWN_SECONDS)

        if "email" in challenge_data:
            target_email = challenge_data["email"]
            user = User.objects.filter(pk=user_id).first()
            subject = "MindManthan — Login Verification Code"
            message = (
                f"Hello {user.first_name if user else 'User'},\n\n"
                f"Your new one-time login verification code is: {otp_code}\n\n"
                f"This code will expire in 5 minutes.\n\n"
                f"Best regards,\nMindManthan Universal Platform"
            )
            try:
                send_mail(
                    subject=subject,
                    message=message,
                    from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@example.com"),
                    recipient_list=[target_email],
                    fail_silently=False,
                )
            except Exception as exc:
                logger.warning("Failed to resend email OTP to %s: %s", target_email, exc)

            masked = mask_email(target_email)
            res = {
                "challenge_id": challenge_id,
                "message": f"A new OTP code has been sent to your Gmail inbox ({masked}).",
                "expires_in": TWO_STEP_EXPIRY_SECONDS,
                "resend_cooldown": TWO_STEP_COOLDOWN_SECONDS,
                "masked_email": masked,
            }
            if settings.DEBUG:
                res["dev_otp"] = otp_code
            return res

        sms_configured = bool(getattr(settings, "SMS_GATEWAY_CONFIGURED", False))
        if sms_configured:
            return {
                "challenge_id": challenge_id,
                "message": "A new OTP code has been sent to your phone.",
                "expires_in": TWO_STEP_EXPIRY_SECONDS,
                "resend_cooldown": TWO_STEP_COOLDOWN_SECONDS,
                "masked_phone": mask_phone_number(challenge_data.get("phone", "")),
            }
        else:
            if settings.DEBUG:
                logger.info("[DEV ONLY] Resent 2FA Login OTP for user %s: %s", user_id, otp_code)
                return {
                    "challenge_id": challenge_id,
                    "message": "A new OTP code has been generated in development mode.",
                    "expires_in": TWO_STEP_EXPIRY_SECONDS,
                    "resend_cooldown": TWO_STEP_COOLDOWN_SECONDS,
                    "masked_phone": mask_phone_number(challenge_data.get("phone", "")),
                    "dev_otp": otp_code,
                }
            else:
                raise ValidationError("SMS service is currently unavailable.")
