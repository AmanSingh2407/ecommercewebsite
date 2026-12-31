from django.conf import settings
from django.contrib.auth import get_user_model, authenticate
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import Address
from .profile_picture_services import get_profile_picture_status
from .services import record_login_failure
from authorization.models import Role
from authorization.services import get_user_roles

User = get_user_model()


# Get Client Ip
def get_client_ip(request):
    """
    Utility to extract client IP address from HTTP request.
    """
    if not request:
        return None
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if settings.TRUST_NGINX_PROXY and x_forwarded_for:
        return x_forwarded_for.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR")


# Customer Registration Serializer
class RegisterSerializer(serializers.ModelSerializer):
    """
    Customer registration serializer with password complexity validation.
    """
    password = serializers.CharField(write_only=True, min_length=8)
    password2 = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "password",
            "password2",
        ]
        read_only_fields = ["id"]

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("This email is already registered.")
        return value

    # Input Validation
    def validate(self, data):
        if data["password"] != data["password2"]:
            raise serializers.ValidationError({"password2": "Passwords do not match."})
        validate_password(data["password"])
        return data

    # Create Operation
    def create(self, validated_data):
        validated_data.pop("password2")
        password = validated_data.pop("password")
        return User.objects.create_user(
            password=password,
            is_active=False,
            status=User.AccountStatus.INACTIVE,
            email_verified=False,
            **validated_data
        )


# Login & JWT Token Serializer with Account Status Enforcement
class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Custom JWT login serializer with strict account status and lockout enforcement.
    Embeds user profile and dynamic roles in the JWT payload.
    """

    # Input Validation
    def validate(self, attrs):
        email = attrs.get(self.username_field, "").strip().lower()
        password = attrs.get("password")
        request = self.context.get("request")

        # Look up user by email
        user = User.objects.filter(email__iexact=email).first()

        if user:
            # Check temporary account lockout
            if user.is_account_locked:
                raise serializers.ValidationError(
                    "Account is temporarily locked due to multiple failed login attempts. Please try again later."
                )

            # Check account lifecycle status
            if user.status == User.AccountStatus.SUSPENDED:
                raise serializers.ValidationError("Your account has been suspended. Please contact customer support.")
            elif user.status == User.AccountStatus.BLOCKED:
                raise serializers.ValidationError("Your account has been blocked due to policy violations.")
            elif user.status == User.AccountStatus.DELETED:
                raise serializers.ValidationError("Account is inactive or has been deleted.")

            # Check email verification status
            if not user.email_verified or not user.is_active:
                raise serializers.ValidationError(
                    "Your email address has not been verified. Please verify your email with the OTP sent to your inbox."
                )

        # Validate credentials via Django authenticate
        authenticated_user = authenticate(
            request=request,
            email=email,
            password=password
        )

        if not authenticated_user:
            if user:
                # Track failed attempt and trigger lockout if threshold is exceeded
                record_login_failure(user)

            raise serializers.ValidationError("Invalid email or password.")

        if authenticated_user.status != User.AccountStatus.ACTIVE or authenticated_user.is_account_locked or not authenticated_user.email_verified:
            raise serializers.ValidationError("Account unavailable.")

        #Successful authentication: Reset failed counters and log IP
        authenticated_user.failed_login_attempts = 0
        authenticated_user.locked_until = None
        authenticated_user.last_login = timezone.now()

        client_ip = get_client_ip(request)
        update_fields = ["failed_login_attempts", "locked_until", "last_login", "updated_at"]
        if client_ip:
            authenticated_user.last_login_ip = client_ip
            update_fields.append("last_login_ip")

        authenticated_user.save(update_fields=update_fields)

        # Generate JWT tokens
        self.user = authenticated_user
        refresh = self.get_token(self.user)

        data = {
            "refresh": str(refresh),
            "access": str(refresh.access_token),
            "user": {
                "id": self.user.id,
                "email": self.user.email,
                "first_name": self.user.first_name,
                "last_name": self.user.last_name,
                "status": self.user.status,
                "roles": [r.code for r in get_user_roles(self.user)],
            }
        }
        return data

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["email"] = user.email
        token["first_name"] = user.first_name
        token["last_name"] = user.last_name
        token["status"] = user.status
        token["is_staff"] = user.is_staff
        token["is_superuser"] = user.is_superuser
        token["roles"] = [r.code for r in get_user_roles(user)]
        return token


# 3. User Profile Serializer
class RoleSummarySerializer(serializers.Serializer):
    name = serializers.CharField()
    code = serializers.CharField()


# Profile Picture Status Serializer
class ProfilePictureStatusSerializer(serializers.Serializer):
    """Account-scoped profile picture metadata and capabilities (SPA-9 + SPA-12F)."""

    scope = serializers.CharField(read_only=True)
    asset_id = serializers.UUIDField(read_only=True, allow_null=True)
    profile_picture_url = serializers.CharField(read_only=True, allow_null=True)
    has_profile_picture = serializers.BooleanField(read_only=True)
    processing_status = serializers.CharField(read_only=True, allow_null=True)
    availability_status = serializers.CharField(read_only=True)
    content_type = serializers.CharField(read_only=True, allow_null=True)
    width = serializers.IntegerField(read_only=True, allow_null=True)
    height = serializers.IntegerField(read_only=True, allow_null=True)
    byte_size = serializers.IntegerField(read_only=True, allow_null=True)
    default_avatar_mode = serializers.CharField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True, allow_null=True)
    upload_enabled = serializers.BooleanField(read_only=True)
    replace_enabled = serializers.BooleanField(read_only=True)
    remove_enabled = serializers.BooleanField(read_only=True)
    allowed_actions = serializers.ListField(child=serializers.CharField(), read_only=True)
    unavailable_reason = serializers.CharField(read_only=True, allow_null=True)
    infrastructure_blockers = serializers.ListField(child=serializers.CharField(), read_only=True)
    allowed_content_types = serializers.ListField(child=serializers.CharField(), read_only=True)
    max_bytes = serializers.IntegerField(read_only=True, allow_null=True)
    max_width = serializers.IntegerField(read_only=True, allow_null=True)
    max_height = serializers.IntegerField(read_only=True, allow_null=True)
    max_pixels = serializers.IntegerField(read_only=True, allow_null=True)
    scope_isolation_note = serializers.CharField(read_only=True)


# Profile Picture Upload Serializer
class ProfilePictureUploadSerializer(serializers.Serializer):
    """Strict multipart image upload serializer (rejects client-controlled metadata)."""

    file = serializers.FileField(write_only=True)

    def to_internal_value(self, data):
        unexpected = sorted(set(data.keys()) - {"file"}) if hasattr(data, "keys") else []
        if unexpected:
            raise serializers.ValidationError(
                {"unexpected_fields": [f"Field '{name}' is not allowed." for name in unexpected]}
            )
        return super().to_internal_value(data)


# Profile Picture Error Serializer
class ProfilePictureErrorSerializer(serializers.Serializer):
    code = serializers.CharField(read_only=True)
    detail = serializers.CharField(read_only=True)
    blockers = serializers.ListField(child=serializers.CharField(), read_only=True, required=False)


# Account Profile Response & Update Validation
class UserProfileSerializer(serializers.ModelSerializer):
    """
    User Profile Serializer with dynamic roles integration.
    """
    roles = serializers.SerializerMethodField()
    profile_picture = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "status",
            "email_verified",
            "phone_verified",
            "roles",
            "profile_picture",
            "last_login",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "email",
            "status",
            "email_verified",
            "phone_verified",
            "roles",
            "profile_picture",
            "last_login",
            "created_at",
            "updated_at",
        ]

    @extend_schema_field(RoleSummarySerializer(many=True))
    def get_roles(self, obj):
        return [
            {"name": r.name, "code": r.code}
            for r in get_user_roles(obj)
        ]

    @extend_schema_field(ProfilePictureStatusSerializer)
    def get_profile_picture(self, obj):
        return get_profile_picture_status(user=obj)

    # Update Operation
    def update(self, instance, validated_data):
        new_phone = validated_data.get("phone")
        if new_phone is not None and new_phone != instance.phone:
            validated_data["phone_verified"] = False
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save(update_fields=[*validated_data, "updated_at"])
        return instance


# Password Management Serializers
class ChangePasswordSerializer(serializers.Serializer):
    """
    Authenticated change password serializer.
    """
    old_password = serializers.CharField(write_only=True, required=True)
    new_password = serializers.CharField(write_only=True, required=True, min_length=8)
    new_password_confirm = serializers.CharField(write_only=True, required=True)

    # Input Validation
    def validate(self, data):
        if data["new_password"] != data["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": "New passwords do not match."})
        validate_password(data["new_password"])
        return data


# Forgot Password Serializer
class ForgotPasswordSerializer(serializers.Serializer):
    """
    Public forgot password request serializer.
    """
    email = serializers.EmailField(required=True)

    def validate_email(self, value):
        return value.strip().lower()


# Reset Password Serializer
class ResetPasswordSerializer(serializers.Serializer):
    """
    Public reset password submission serializer.
    """
    uid = serializers.CharField(required=True)
    token = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True, min_length=8)
    new_password_confirm = serializers.CharField(required=True)

    # Input Validation
    def validate(self, data):
        if data["new_password"] != data["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": "Passwords do not match."})
        validate_password(data["new_password"])
        return data


# Email & Phone Verification Serializers
class VerifyEmailSerializer(serializers.Serializer):
    """
    Email verification serializer supporting 6-digit OTP code or cryptographic token.
    """
    email = serializers.EmailField(required=False, help_text="Email address to verify (when using OTP code).")
    otp = serializers.CharField(required=False, min_length=6, max_length=6, help_text="6-digit verification code sent to Gmail.")
    token = serializers.CharField(required=False, help_text="Cryptographic token from verification link.")

    # Input Validation
    def validate(self, data):
        if not data.get("otp") and not data.get("token"):
            raise serializers.ValidationError("Either a 6-digit 'otp' code or 'token' is required.")
        if data.get("otp") and not data.get("email"):
            request = self.context.get("request")
            if not request or not request.user or not request.user.is_authenticated:
                raise serializers.ValidationError({"email": "Email address is required when verifying with an OTP code."})
        return data


# Resend Email Verification Serializer
class ResendEmailVerificationSerializer(serializers.Serializer):
    """
    Serializer to request a new email verification token.
    """
    email = serializers.EmailField(required=True)

    def validate_email(self, value):
        return value.strip().lower()


# Send Phone OTP Serializer
class SendPhoneOTPSerializer(serializers.Serializer):
    """
    Serializer to trigger a Phone OTP verification code.
    """
    phone = serializers.CharField(required=False, allow_blank=True, max_length=16)

    def validate_phone(self, value):
        if value:
            return value.strip()
        return value


# Verify Phone OTP Serializer
class VerifyPhoneOTPSerializer(serializers.Serializer):
    """
    Serializer to verify a 6-digit phone OTP code.
    """
    otp = serializers.CharField(required=True, min_length=6, max_length=6)

    def validate_otp(self, value):
        value = value.strip()
        if not value.isdigit() or len(value) != 6:
            raise serializers.ValidationError("OTP must be exactly 6 digits.")
        return value


# Google OAuth & Two-Step Login Serializers

# Google Auth Serializer
class GoogleAuthSerializer(serializers.Serializer):
    """
    Serializer for Google OAuth 2.0 ID Token verification.
    """
    id_token = serializers.CharField(
        required=True,
        help_text="Google OAuth 2.0 ID token received by the frontend."
    )


# Login OTP Challenge Input Serializer
class LoginOTPChallengeInputSerializer(serializers.Serializer):
    """
    Step 1: Credential verification for Two-Step (2FA) Login.
    """
    email = serializers.EmailField(required=True)
    password = serializers.CharField(required=True, write_only=True)


# Login OTP Challenge Response Serializer
class LoginOTPChallengeResponseSerializer(serializers.Serializer):
    """
    Response structure for Step 1 challenge creation.
    """
    challenge_id = serializers.CharField()
    message = serializers.CharField()
    expires_in = serializers.IntegerField()
    resend_cooldown = serializers.IntegerField()
    masked_phone = serializers.CharField()


# Login OTP Verify Serializer
class LoginOTPVerifySerializer(serializers.Serializer):
    """
    Step 2: OTP verification for Two-Step (2FA) Login.
    """
    challenge_id = serializers.RegexField(
        regex=r"^[0-9a-f]{32}$", required=True,
        help_text="Temporary challenge identifier received from Step 1."
    )
    otp = serializers.CharField(
        required=True,
        min_length=6,
        max_length=6,
        help_text="6-digit OTP code sent to user's verified phone."
    )

    def validate_otp(self, value):
        val = value.strip()
        if not val.isdigit() or len(val) != 6:
            raise serializers.ValidationError("OTP must be exactly 6 digits.")
        return val


# Login OTP Resend Serializer
class LoginOTPResendSerializer(serializers.Serializer):
    """
    Resend OTP for an existing active Two-Step Login challenge.
    """
    challenge_id = serializers.RegexField(
        regex=r"^[0-9a-f]{32}$", required=True,
        help_text="Temporary challenge identifier received from Step 1."
    )


# Customer Address Serializer

# Address Serializer
class AddressSerializer(serializers.ModelSerializer):
    """
    Customer Address Serializer directly connected to User without tenant coupling.
    """

    class Meta:
        model = Address
        fields = [
            "id",
            "address_type",
            "full_name",
            "phone",
            "address_line_1",
            "address_line_2",
            "landmark",
            "city",
            "state",
            "postal_code",
            "country",
            "is_default",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_phone(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Phone number is required.")
        return value


# Staff Management Serializers (Integrated with Dynamic RBAC)

# Staff User Serializer
class StaffUserSerializer(serializers.ModelSerializer):
    """
    Staff user presentation serializer showing assigned dynamic roles.
    """
    roles = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "status",
            "is_active",
            "is_staff",
            "roles",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "roles"]

    @extend_schema_field(RoleSummarySerializer(many=True))
    def get_roles(self, obj):
        return [
            {"id": str(r.id), "name": r.name, "code": r.code}
            for r in get_user_roles(obj)
        ]


# Staff Create Serializer
class StaffCreateSerializer(serializers.Serializer):
    """
    Serializer to onboard a staff member and assign their initial dynamic roles.
    """
    email = serializers.EmailField(required=True)
    first_name = serializers.CharField(max_length=100, required=True)
    last_name = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    phone = serializers.CharField(max_length=16, required=False, allow_blank=True, default="")
    password = serializers.CharField(write_only=True, required=True, min_length=8)
    role_codes = serializers.ListField(
        child=serializers.CharField(),
        required=True,
        help_text="List of role codes to assign (e.g. ['store_manager', 'catalog_manager'])."
    )

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email address already exists.")
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate_role_codes(self, value):
        if not value:
            raise serializers.ValidationError("At least one role code must be provided.")
        roles = Role.objects.filter(code__in=[c.strip().lower() for c in value], is_active=True)
        if len(roles) != len(value):
            found_codes = set(roles.values_list("code", flat=True))
            missing = set(value) - found_codes
            raise serializers.ValidationError(f"Invalid or inactive role codes: {list(missing)}")
        return value


# Staff Update Serializer
class StaffUpdateSerializer(serializers.ModelSerializer):
    """
    Serializer to update staff information and modify role assignments.
    """
    role_codes = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        help_text="Optional updated list of role codes."
    )

    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "phone",
            "role_codes",
        ]
