from datetime import datetime
from django.utils.crypto import salted_hmac
from django.db.models import Case, F, Q, When
from urllib.parse import quote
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


# Record Login Failure
def record_login_failure(user):
    now = timezone.now()
    # Count parallel failures in the database. Start a fresh window after lockout.
    User.objects.filter(Q(locked_until__isnull=True) | Q(locked_until__lte=now), pk=user.pk).update(
        failed_login_attempts=Case(
            When(locked_until__lte=now, then=1),
            default=F("failed_login_attempts") + 1,
            output_field=User._meta.get_field("failed_login_attempts"),
        ),
        locked_until=Case(
            When(locked_until__isnull=True, failed_login_attempts__gte=4,
                 then=now + timezone.timedelta(minutes=15)),
            default=None, output_field=User._meta.get_field("locked_until"),
        ),
        updated_at=now,
    )


# Require Dev SMS
def require_dev_sms():
    # A configuration flag alone is not a delivery adapter.
    if not (settings.DEBUG and settings.DEV_AUTH_ENABLED) or settings.SMS_GATEWAY_CONFIGURED:
        raise ValidationError("SMS service is unavailable.")


# Phone Challenge Channel
def _phone_challenge_channel(user):
    channel = getattr(settings, "COM_PHONE_OTP_CHANNEL", None)
    if channel and getattr(settings, "COM_NOTIFICATION_DELIVERY_ENABLED", False):
        if channel == "SMS":
            return channel
        if channel == "WHATSAPP" and user.pk in settings.COM_NOTIFICATION_PROVIDERS.get("whatsapp_consent_user_ids", ()):
            return channel
        raise ValidationError("Phone verification delivery is unavailable.")
    require_dev_sms()
    return None


# Require Phone Challenge Channel
def _require_phone_challenge_channel(data):
    if not data.get("provider_channel"):
        require_dev_sms()
    elif not getattr(settings, "COM_NOTIFICATION_DELIVERY_ENABLED", False):
        raise ValidationError("Phone verification delivery is unavailable.")


# Phone Delivery
def _phone_delivery(*, channel, phone, code, cache_key):
    if channel is None:
        return {"delivered": False, "message": "Development code only. No SMS sent.", "dev_otp": code}
    from notifications.delivery import send_phone_otp
    from notifications.providers import DeliveryUnavailable

    try:
        send_phone_otp(channel=channel, recipient=phone, code=code)
    except DeliveryUnavailable:
        cache.delete(cache_key)
        raise ValidationError("Phone verification delivery is unavailable.") from None
    return {"delivered": False, "message": "Verification code submitted."}


# Remaining Lifetime
def remaining_lifetime(data, lifetime):
    age = (timezone.now() - datetime.fromisoformat(data["created_at"])).total_seconds()
    if age < 0 or age >= lifetime:
        raise ValidationError("Verification code expired.")
    return lifetime - age


# Claim Code
def claim_code(key, data, digest, limit, lifetime):
    # Atomic add reserves one attempt without refreshing the original cache TTL.
    remaining_lifetime(data, lifetime)
    prefix = f"{key}:{data['created_at']}"
    for attempt in range(1, limit + 1):
        if cache.add(f"{prefix}:try:{attempt}", True, timeout=lifetime):
            break
    else:
        raise ValidationError("Maximum verification attempts exceeded.")
    if not secrets.compare_digest(data["otp_hash"], digest):
        if attempt == limit:
            cache.delete(key)
            raise ValidationError("Maximum verification attempts exceeded. Please request a new code.")
        raise ValidationError(f"Invalid OTP code. {limit - attempt} attempt(s) remaining.")
    consume_version(key, data, lifetime)


# Consume Version
def consume_version(key, data, lifetime):
    # A resend and successful verification cannot both consume the same code.
    marker = f"{key}:{data['created_at']}:{data['otp_hash']}:used"
    if not cache.add(marker, True, timeout=lifetime) or cache.get(key) != data:
        raise ValidationError("Expired or already used code.")
    cache.delete(key)


# Activate Verified Email
def activate_verified_email(user):
    pending_customer = (user.status == User.AccountStatus.INACTIVE and not user.is_active
                        and not user.is_staff and not user.is_superuser)
    if not pending_customer and not (user.is_active and user.status == User.AccountStatus.ACTIVE):
        raise ValidationError("Account unavailable.")
    if not User.objects.filter(
        pk=user.pk, email=user.email, email_verified=False, is_active=user.is_active,
        status=user.status, is_staff=user.is_staff, is_superuser=user.is_superuser,
    ).update(email_verified=True, is_active=True, status=User.AccountStatus.ACTIVE, updated_at=timezone.now()):
        raise ValidationError("Account unavailable or already verified.")
    user.email_verified = user.is_active = True
    user.status = User.AccountStatus.ACTIVE
    return user


# Email Verification Service
class EmailVerificationService:
    """
    Handles secure email verification via 6-digit numeric OTP codes sent to Gmail
    or cryptographic tamper-proof tokens.
    """

    @staticmethod
    def mark_registration(user):
        # Resends may replace the code, but cannot start or extend auto-login.
        cache.set(f"accounts:registration:{user.pk}", user.updated_at, EMAIL_TOKEN_MAX_AGE_SECONDS)

    @staticmethod
    def is_pending_registration(user):
        return (
            not user.email_verified and not user.is_active
            and user.status == User.AccountStatus.INACTIVE
            and not user.is_staff and not user.is_superuser
            and not user.last_login and user.has_usable_password()
            and cache.get(f"accounts:registration:{user.pk}") == user.updated_at
        )

    @classmethod
    def _otp_key(cls, user_id: int) -> str:
        return f"{EMAIL_OTP_CACHE_PREFIX}:{user_id}"

    @classmethod
    def _cooldown_key(cls, user_id: int) -> str:
        return f"{EMAIL_OTP_COOLDOWN_PREFIX}:{user_id}"

    @classmethod
    def _hash_otp(cls, otp: str, user_id: int) -> str:
        return salted_hmac(cls.__name__, f"{user_id}:{otp}", algorithm="sha256").hexdigest()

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
        if not cache.add(cooldown_key, True, timeout=EMAIL_OTP_COOLDOWN_SECONDS):
            raise ValidationError(
                f"Please wait {EMAIL_OTP_COOLDOWN_SECONDS} seconds before requesting another verification code."
            )

        otp_number = secrets.randbelow(900000) + 100000
        otp_code = str(otp_number)

        otp_data = {
            "otp_hash": cls._hash_otp(otp_code, user.id),
            "email": user.email,
            "created_at": timezone.now().isoformat(),
        }
        cache.set(cls._otp_key(user.id), otp_data, timeout=EMAIL_OTP_EXPIRY_SECONDS)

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
            if not send_mail(
                subject=subject,
                message=message,
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@example.com"),
                recipient_list=[user.email],
                fail_silently=False,
            ):
                raise ValidationError("Email delivery unavailable.")
        except Exception as exc:
            # Never log SMTP replies, recipients, credentials or verification codes.
            code = getattr(exc, "smtp_code", None)
            logger.warning("Registration OTP delivery failed (%s, SMTP %s)",
                           type(exc).__name__, code if isinstance(code, int) else "unknown")
            cache.delete(cls._otp_key(user.id))
            raise ValidationError("Email delivery unavailable.") from exc

        result = {
            "delivered": True,
            "message": "A 6-digit verification code has been sent to your Gmail inbox.",
            "cooldown_seconds": EMAIL_OTP_COOLDOWN_SECONDS,
        }
        return result

    # OTP Verification & Attempt Limits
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

        if otp_data["email"] != user.email or user.email_verified:
            raise ValidationError("Verification code is no longer valid.")
        claim_code(otp_key, otp_data, cls._hash_otp(otp_code.strip(), user.id),
                   MAX_EMAIL_OTP_ATTEMPTS, EMAIL_OTP_EXPIRY_SECONDS)
        return activate_verified_email(user)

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

        return activate_verified_email(user)

    @classmethod
    def send_verification_email(cls, user, request=None) -> bool:
        if user.email_verified:
            return False

        #Dispatch 6-digit numeric OTP directly to Gmail
        try:
            cls.send_verification_otp(user)
        except ValidationError:
            return False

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
            except Exception:
                logger.warning("Verification link delivery failed.")
        return True


# Phone OTP Service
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
        return salted_hmac(cls.__name__, f"{user_id}:{otp}", algorithm="sha256").hexdigest()

    @classmethod
    def send_otp(cls, user, phone: str = None) -> dict:
        target_phone = phone or user.phone
        if not target_phone:
            raise ValidationError("No phone number associated with this account.")

        channel = _phone_challenge_channel(user)
        cooldown_key = cls._get_cooldown_cache_key(user.id)
        if not cache.add(cooldown_key, True, timeout=OTP_COOLDOWN_SECONDS):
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
            "provider_channel": channel,
            "created_at": timezone.now().isoformat(),
        }
        cache.set(otp_key, otp_data, timeout=OTP_EXPIRY_SECONDS)

        return {
            "cooldown_seconds": OTP_COOLDOWN_SECONDS,
            **_phone_delivery(channel=channel, phone=target_phone, code=otp_code, cache_key=otp_key),
        }

    @classmethod
    def verify_otp(cls, user, otp_code: str) -> bool:
        if not otp_code or len(otp_code.strip()) != 6:
            raise ValidationError("A valid 6-digit OTP code is required.")

        otp_key = cls._get_otp_cache_key(user.id)
        otp_data = cache.get(otp_key)

        if not otp_data:
            raise ValidationError("OTP has expired or was not requested. Please request a new OTP.")

        _require_phone_challenge_channel(otp_data)
        claim_code(otp_key, otp_data, cls._hash_otp(otp_code.strip(), user.id),
                   MAX_OTP_ATTEMPTS, OTP_EXPIRY_SECONDS)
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


# Google Auth Service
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

        url = GOOGLE_TOKENINFO_URL + quote(id_token.strip(), safe="")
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
            logger.error("Google OAuth communication failed.")
            raise ValidationError("Unable to communicate with Google authentication service.")

        # Validate Issuer
        iss = data.get("iss", "")
        if iss not in GOOGLE_ISSUERS:
            raise ValidationError("Invalid Google token issuer.")

        # Require a configured audience outside the opt-in development playground.
        expected_client_id = getattr(settings, "GOOGLE_CLIENT_ID", "")
        allowed_audiences = {expected_client_id} if expected_client_id else set()
        if settings.DEBUG and settings.DEV_AUTH_ENABLED:
            # Allow Google OAuth Playground client ID for local development and testing
            allowed_audiences.add("407408718192.apps.googleusercontent.com")
        if not allowed_audiences or data.get("aud") not in allowed_audiences:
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
            if user.is_account_locked:
                raise ValidationError("Account is temporarily locked.")
            # Enforce account lifecycle status
            if user.status == User.AccountStatus.SUSPENDED:
                raise ValidationError("Your account has been suspended. Please contact customer support.")
            elif user.status == User.AccountStatus.BLOCKED:
                raise ValidationError("Your account has been blocked due to policy violations.")
            elif user.status != User.AccountStatus.ACTIVE or not user.is_active:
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

            if not (user.phone and user.phone_verified):
                user.failed_login_attempts = 0
                user.locked_until = None
                user.last_login = timezone.now()
                update_fields.extend(["failed_login_attempts", "locked_until", "last_login"])
                if client_ip:
                    user.last_login_ip = client_ip
                    update_fields.append("last_login_ip")
            if update_fields:
                user.save(update_fields=[*update_fields, "updated_at"])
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


# Mask Phone Number
def mask_phone_number(phone: str) -> str:
    """Masks all but the last 3 or 4 digits of a phone number."""
    if not phone or len(phone) < 4:
        return "****"
    return f"{phone[:3]}******{phone[-3:]}"


# Mask Email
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


# Two Step Login Service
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
        return salted_hmac(cls.__name__, f"{user_id}:{otp}", algorithm="sha256").hexdigest()

    @classmethod
    def create_challenge(cls, user, client_ip: str = None) -> dict:
        # User must have a verified phone number
        if not user.phone or not user.phone_verified:
            raise ValidationError(
                "Two-step verification requires a verified phone number on your account. "
                "Please verify your phone number in account settings."
            )

        channel = _phone_challenge_channel(user)
        # Enforce 60-second resend cooldown per user
        cooldown_key = cls._cooldown_key(user.id)
        if not cache.add(cooldown_key, True, timeout=TWO_STEP_COOLDOWN_SECONDS):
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
            "provider_channel": channel,
            "created_at": timezone.now().isoformat(),
            "client_ip": client_ip,
            "session": user.get_session_auth_hash(),
        }

        cache.set(cls._challenge_key(challenge_id), challenge_data, timeout=TWO_STEP_EXPIRY_SECONDS)

        return {
            "challenge_id": challenge_id,
            "expires_in": TWO_STEP_EXPIRY_SECONDS,
            "resend_cooldown": TWO_STEP_COOLDOWN_SECONDS,
            "masked_phone": mask_phone_number(user.phone),
            **_phone_delivery(channel=channel, phone=user.phone, code=otp_code,
                              cache_key=cls._challenge_key(challenge_id)),
        }

    @classmethod
    def create_email_challenge(cls, user, client_ip: str = None) -> dict:
        """
        Generates an OTP challenge and dispatches the 6-digit code to the user's Gmail address.
        Used for Google Login verification or email-based 2FA.
        """
        cooldown_key = cls._cooldown_key(user.id)
        if not cache.add(cooldown_key, True, timeout=TWO_STEP_COOLDOWN_SECONDS):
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
            "created_at": timezone.now().isoformat(),
            "client_ip": client_ip,
            "session": user.get_session_auth_hash(),
        }

        cache.set(cls._challenge_key(challenge_id), challenge_data, timeout=TWO_STEP_EXPIRY_SECONDS)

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
            if not send_mail(
                subject=subject,
                message=message,
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@example.com"),
                recipient_list=[user.email],
                fail_silently=False,
            ):
                raise ValidationError("Email delivery unavailable.")
        except Exception as exc:
            cache.delete(cls._challenge_key(challenge_id))
            raise ValidationError("Email delivery unavailable.") from exc

        masked = mask_email(user.email)
        res = {
            "requires_otp": True,
            "challenge_id": challenge_id,
            "message": f"A 6-digit OTP code has been sent to your Gmail inbox ({masked}).",
            "expires_in": TWO_STEP_EXPIRY_SECONDS,
            "resend_cooldown": TWO_STEP_COOLDOWN_SECONDS,
            "masked_email": masked,
        }
        return res

    @classmethod
    def verify_challenge(cls, challenge_id: str, otp_code: str, client_ip: str = None) -> User:
        if not challenge_id or not otp_code or len(otp_code.strip()) != 6:
            raise ValidationError("A valid challenge ID and 6-digit OTP code are required.")

        key = cls._challenge_key(challenge_id)
        challenge_data = cache.get(key)

        if not challenge_data or "session" not in challenge_data:
            raise ValidationError("OTP challenge has expired or is invalid. Please log in again.")

        user_id = challenge_data["user_id"]
        if "phone" in challenge_data:
            _require_phone_challenge_channel(challenge_data)
        claim_code(key, challenge_data, cls._hash_otp(otp_code.strip(), user_id),
                   MAX_TWO_STEP_ATTEMPTS, TWO_STEP_EXPIRY_SECONDS)

        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            raise ValidationError("User account not found.")

        if (user.is_account_locked or challenge_data.get("session") != user.get_session_auth_hash()
                or ("phone" in challenge_data and (not user.phone_verified or user.phone != challenge_data["phone"]))
                or ("email" in challenge_data and user.email != challenge_data["email"])):
            raise ValidationError("Login challenge is no longer valid.")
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

        if not challenge_data or "session" not in challenge_data:
            raise ValidationError("OTP challenge has expired or is invalid. Please log in again.")

        user_id = challenge_data["user_id"]
        if "phone" in challenge_data:
            _require_phone_challenge_channel(challenge_data)
        user = User.objects.filter(pk=user_id, is_active=True, status=User.AccountStatus.ACTIVE).first()
        if (not user or user.is_account_locked or challenge_data.get("session") != user.get_session_auth_hash()
                or ("phone" in challenge_data and (not user.phone_verified or user.phone != challenge_data["phone"]))
                or ("email" in challenge_data and user.email != challenge_data["email"])):
            raise ValidationError("Login challenge is no longer valid.")
        if not cache.add(cls._cooldown_key(user_id), True, timeout=TWO_STEP_COOLDOWN_SECONDS):
            raise ValidationError("Please wait before requesting another OTP.")

        ttl = remaining_lifetime(challenge_data, TWO_STEP_EXPIRY_SECONDS)
        consume_version(key, challenge_data, TWO_STEP_EXPIRY_SECONDS)
        otp_code = str(secrets.randbelow(900000) + 100000)
        challenge_data["otp_hash"] = cls._hash_otp(otp_code, user_id)
        cache.set(key, challenge_data, timeout=ttl)
        result = {
            "challenge_id": challenge_id,
            "expires_in": int(ttl),
            "resend_cooldown": TWO_STEP_COOLDOWN_SECONDS,
        }
        if "email" in challenge_data:
            try:
                if not send_mail(
                    "Login verification code", f"Your new login code is {otp_code}.",
                    settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False,
                ):
                    raise ValidationError("Email delivery unavailable.")
            except Exception as exc:
                cache.delete(key)
                raise ValidationError("Email delivery unavailable.") from exc
            result.update(masked_email=mask_email(user.email), message="New verification code sent.")
        else:
            result.update(masked_phone=mask_phone_number(user.phone), **_phone_delivery(
                channel=challenge_data.get("provider_channel"), phone=user.phone, code=otp_code, cache_key=key,
            ))
        return result
