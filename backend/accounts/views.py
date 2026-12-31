from django.core.exceptions import ValidationError as DomainValidationError
from contextlib import contextmanager
from django.contrib.auth import get_user_model, authenticate
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.password_validation import validate_password
from django.core.mail import send_mail
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode

from drf_spectacular.utils import extend_schema, OpenApiResponse, inline_serializer
from rest_framework import generics, status, permissions, serializers
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken

from .models import Address
from .serializers import (
    RegisterSerializer,
    CustomTokenObtainPairSerializer,
    UserProfileSerializer,
    ProfilePictureStatusSerializer,
    ProfilePictureUploadSerializer,
    ProfilePictureErrorSerializer,
    ChangePasswordSerializer,
    ForgotPasswordSerializer,
    ResetPasswordSerializer,
    VerifyEmailSerializer,
    ResendEmailVerificationSerializer,
    SendPhoneOTPSerializer,
    VerifyPhoneOTPSerializer,
    GoogleAuthSerializer,
    LoginOTPChallengeInputSerializer,
    LoginOTPChallengeResponseSerializer,
    LoginOTPVerifySerializer,
    LoginOTPResendSerializer,
    AddressSerializer,
    StaffUserSerializer,
    StaffCreateSerializer,
    StaffUpdateSerializer,
    get_client_ip,
)
from .services import (
    EmailVerificationService, PhoneOTPService, GoogleAuthService, TwoStepLoginService,
    record_login_failure,
)
from .throttles import (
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
from authorization.models import UserRoleAssignment
from authorization.services import (
    get_user_roles,
    assign_role_to_user,
    remove_role_from_user,
    has_permission,
    lock_access,
    protect_last_owner,
)

User = get_user_model()


# Blacklist User Tokens
def blacklist_user_tokens(user):
    """Safely blacklists all outstanding JWT tokens for a user."""
    outstanding_tokens = OutstandingToken.objects.filter(user=user)
    for token in outstanding_tokens:
        BlacklistedToken.objects.get_or_create(token=token)


# Build JWT Response For User
def build_jwt_response_for_user(user):
    """
    Generates standard SimpleJWT tokens and user profile payload with dynamic roles.
    """
    if not user.is_active or user.status != User.AccountStatus.ACTIVE or user.is_account_locked:
        raise ValidationError("Account unavailable.")
    refresh = RefreshToken.for_user(user)
    refresh["email"] = user.email
    refresh["first_name"] = user.first_name
    refresh["last_name"] = user.last_name
    refresh["status"] = user.status
    refresh["is_staff"] = user.is_staff
    refresh["is_superuser"] = user.is_superuser
    refresh["roles"] = [r.code for r in get_user_roles(user)]

    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
        "user": {
            "id": user.id,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "status": user.status,
            "roles": [r.code for r in get_user_roles(user)],
        }
    }


# Is Store Admin
class IsStoreAdmin(permissions.BasePermission):
    """Allows access only to authenticated store administrators or staff."""
    message = "Only store administrators and staff can perform this action."

    # Permission Check
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_active
            and (request.user.is_staff or request.user.is_superuser)
        )


# 1. Customer Registration
@extend_schema(tags=["Accounts - Authentication"], responses={
    201: inline_serializer("RegistrationResult", fields={
        "message": serializers.CharField(), "email": serializers.EmailField(),
        "email_verified": serializers.BooleanField(),
    })
})
# Customer Registration
class RegisterView(generics.CreateAPIView):
    """
    Public customer registration endpoint.
    Creates a new customer identity without multi-tenant constraints.
    Dispatches email verification token upon creation.
    """
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]
    throttle_classes = [RegisterRateThrottle]

    # Create Operation
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        EmailVerificationService.mark_registration(user)
        sent = EmailVerificationService.send_verification_email(user, request=request)
        response_data = {
            "message": "Registration successful. A 6-digit verification code has been sent to your Gmail inbox." if sent else "Registered. Request a new verification code.",
            "email": user.email,
            "email_verified": False,
        }
        return Response(response_data, status=status.HTTP_201_CREATED)


# JWT Login View
@extend_schema(tags=["Accounts - Authentication"], responses={
    200: inline_serializer("CustomerLoginResult", fields={
        "access": serializers.CharField(), "refresh": serializers.CharField(),
        "user": inline_serializer("LoginUserSummary", fields={
            "id": serializers.IntegerField(), "email": serializers.EmailField(),
            "first_name": serializers.CharField(), "last_name": serializers.CharField(),
            "status": serializers.CharField(), "roles": serializers.ListField(child=serializers.CharField()),
        }),
    })
})
# JWT Authentication
class LoginView(TokenObtainPairView):
    """
    Authenticates user with email and password.
    Enforces account status (active/suspended/blocked) and temporary lockout.
    Returns access token, refresh token, and user roles.
    """
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]
    serializer_class = CustomTokenObtainPairSerializer


# Google OAuth 2.0 Login View
@extend_schema(
    tags=["Accounts - Authentication"],
    request=GoogleAuthSerializer,
    responses={
        200: OpenApiResponse(description="Google authentication successful. Returns JWT access & refresh tokens."),
        400: OpenApiResponse(description="Invalid or expired Google ID token."),
    }
)
# Google OAuth Sign-In
class GoogleLoginView(APIView):
    """
    Authenticates or registers a customer using Google OAuth 2.0 ID Token.
    Validates token signature and issuer against Google's tokeninfo endpoint,
    links existing accounts safely by verified email, and returns MindManthan JWT tokens.
    """
    permission_classes = [AllowAny]
    throttle_classes = [GoogleRateThrottle]

    # POST Handler
    def post(self, request):
        serializer = GoogleAuthSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        id_token = serializer.validated_data["id_token"]
        google_payload = GoogleAuthService.verify_id_token(id_token)

        client_ip = get_client_ip(request)
        user = GoogleAuthService.authenticate_or_register_user(google_payload, client_ip=client_ip)

        # If user has a verified phone number, enforce Two-Step Login (2FA) challenge
        if user.phone and user.phone_verified:
            challenge_result = TwoStepLoginService.create_challenge(user=user, client_ip=client_ip)
            return Response(challenge_result, status=status.HTTP_200_OK)

        # Otherwise issue JWT tokens directly
        response_data = build_jwt_response_for_user(user)
        return Response(response_data, status=status.HTTP_200_OK)


# Two-Step (2FA) Password + OTP Login Views
@extend_schema(
    tags=["Accounts - Two-Step Login"],
    request=LoginOTPChallengeInputSerializer,
    responses={
        200: OpenApiResponse(response=LoginOTPChallengeResponseSerializer, description="OTP challenge generated. Enter OTP in Step 2."),
        400: OpenApiResponse(description="Invalid credentials or phone not verified."),
    }
)
# Login OTP Challenge Endpoint
class LoginOTPChallengeView(APIView):
    """
    Step 1 of Two-Step Login: Verifies email & password credentials,
    validates that the user holds a verified phone number, and dispatches a 6-digit OTP challenge.
    Does NOT issue final JWT tokens.
    """
    permission_classes = [AllowAny]
    throttle_classes = [LoginOTPChallengeRateThrottle]

    # POST Handler
    def post(self, request):
        serializer = LoginOTPChallengeInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data["email"].strip().lower()
        password = serializer.validated_data["password"]

        user = User.objects.filter(email__iexact=email).first()

        if user:
            if user.is_account_locked:
                raise ValidationError("Account is temporarily locked due to multiple failed login attempts. Please try again later.")
            if not user.email_verified:
                raise ValidationError("Your email address has not been verified. Please verify your email with the OTP sent to your inbox.")
            if user.status == User.AccountStatus.SUSPENDED:
                raise ValidationError("Your account has been suspended. Please contact customer support.")
            elif user.status == User.AccountStatus.BLOCKED:
                raise ValidationError("Your account has been blocked due to policy violations.")
            elif user.status == User.AccountStatus.DELETED or not user.is_active:
                raise ValidationError("Account is inactive or has been deleted.")

        authenticated_user = authenticate(request=request, email=email, password=password)
        if not authenticated_user:
            if user:
                record_login_failure(user)
            raise ValidationError("Invalid email or password.")

        client_ip = get_client_ip(request)
        if authenticated_user.status != User.AccountStatus.ACTIVE or authenticated_user.is_account_locked or not authenticated_user.email_verified:
            raise ValidationError("Account unavailable.")
        challenge_result = TwoStepLoginService.create_challenge(user=authenticated_user, client_ip=client_ip)
        return Response(challenge_result, status=status.HTTP_200_OK)


@extend_schema(
    tags=["Accounts - Two-Step Login"],
    request=LoginOTPVerifySerializer,
    responses={
        200: OpenApiResponse(description="OTP verified successfully. Final JWT access and refresh tokens returned."),
        400: OpenApiResponse(description="Invalid OTP code or expired challenge."),
    }
)
# Two-Step OTP Login Verification
class LoginOTPVerifyView(APIView):
    """
    Step 2 of Two-Step Login: Validates the 6-digit OTP code against the active challenge.
    Enforces maximum 5 attempts. Issues final JWT access and refresh tokens upon success.
    """
    permission_classes = [AllowAny]
    throttle_classes = [LoginOTPVerifyRateThrottle]

    # POST Handler
    def post(self, request):
        serializer = LoginOTPVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        challenge_id = serializer.validated_data["challenge_id"]
        otp = serializer.validated_data["otp"]

        client_ip = get_client_ip(request)
        user = TwoStepLoginService.verify_challenge(challenge_id=challenge_id, otp_code=otp, client_ip=client_ip)

        response_data = build_jwt_response_for_user(user)
        return Response(response_data, status=status.HTTP_200_OK)


@extend_schema(
    tags=["Accounts - Two-Step Login"],
    request=LoginOTPResendSerializer,
    responses={
        200: OpenApiResponse(response=LoginOTPChallengeResponseSerializer, description="New OTP dispatched to verified phone."),
        400: OpenApiResponse(description="Cooldown active or challenge expired."),
    }
)
# Login OTP Resend Endpoint
class LoginOTPResendView(APIView):
    """
    Resends a new 6-digit OTP code for an active login challenge.
    Enforces a strict 60-second cooldown between resend requests.
    """
    permission_classes = [AllowAny]
    throttle_classes = [LoginOTPChallengeRateThrottle]

    # POST Handler
    def post(self, request):
        serializer = LoginOTPResendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        challenge_id = serializer.validated_data["challenge_id"]
        result = TwoStepLoginService.resend_challenge_otp(challenge_id)
        return Response(result, status=status.HTTP_200_OK)


# JWT Refresh View
@extend_schema(tags=["Accounts - Authentication"])
class TokenRefreshView(TokenRefreshView):
    """
    Refreshes an expired JWT access token using a valid refresh token.
    """
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle]


# JWT Logout View
@extend_schema(
    tags=["Accounts - Authentication"],
    request={"application/json": {"type": "object", "properties": {"refresh": {"type": "string"}}, "required": ["refresh"]}},
    responses={200: OpenApiResponse(description="Logout successful.")}
)
# JWT Logout & Token Blacklist
class LogoutView(APIView):
    """
    Logs out the user by blacklisting their provided refresh token.
    """
    permission_classes = [IsAuthenticated]

    # POST Handler
    def post(self, request):
        refresh_token = request.data.get("refresh")
        if not refresh_token:
            return Response(
                {"detail": "Refresh token is required."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            token = RefreshToken(refresh_token)
            if str(token.get("user_id")) != str(request.user.id):
                return Response(
                    {"detail": "Invalid token owner."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            token.blacklist()
            return Response(
                {"message": "Logout successful."},
                status=status.HTTP_200_OK
            )
        except (TokenError, KeyError):
            return Response(
                {"detail": "Invalid or expired refresh token."},
                status=status.HTTP_400_BAD_REQUEST
            )


# User Profile View
# Account Profile Management
@extend_schema(tags=["Accounts - Profile"])
class ProfileView(generics.RetrieveUpdateAPIView):
    """
    Retrieves or updates the authenticated user's profile.
    Returns contact details and active assigned roles.
    """
    serializer_class = UserProfileSerializer
    permission_classes = [IsAuthenticated]

    # Fetch Target Record
    def get_object(self):
        return self.request.user


from media_assets.http import (
    media_error_response as _media_error_response,
    streaming_image_response as _streaming_image_response,
)


# Account Profile Picture Endpoint
class AccountProfilePictureView(APIView):
    """Account-scoped profile picture metadata, upload/replace, and removal (SPA-12F)."""

    permission_classes = [IsAuthenticated]

    def get_parsers(self):
        from rest_framework.parsers import MultiPartParser

        return [MultiPartParser()]

    def get_throttles(self):
        from rest_framework.throttling import ScopedRateThrottle

        self.throttle_scope = "profile_media_read" if self.request.method == "GET" else "profile_media_write"
        return [ScopedRateThrottle()]

    def finalize_response(self, request, response, *args, **kwargs):
        resp = super().finalize_response(request, response, *args, **kwargs)
        resp["Cache-Control"] = "private, no-store"
        resp["X-Content-Type-Options"] = "nosniff"
        return resp

    @extend_schema(
        operation_id="accounts_profile_picture_retrieve",
        tags=["Accounts - Profile"],
        summary="Get account profile picture metadata and capabilities",
        responses={
            200: ProfilePictureStatusSerializer,
            400: OpenApiResponse(ProfilePictureErrorSerializer, description="Unsupported query parameter"),
            401: OpenApiResponse(ProfilePictureErrorSerializer, description="Authentication required"),
        },
    )
    # GET Handler
    def get(self, request):
        from .profile_picture_services import get_profile_picture_status

        if request.query_params:
            return Response(
                {"code": "INVALID_QUERY", "detail": "Query parameters are not supported."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user = User.objects.select_related("profile_picture_asset").get(pk=request.user.pk)
        return Response(ProfilePictureStatusSerializer(get_profile_picture_status(user=user)).data)

    @extend_schema(
        operation_id="accounts_profile_picture_upload",
        tags=["Accounts - Profile"],
        summary="Upload or replace account profile picture",
        description=(
            "Accepts multipart/form-data with a single 'file' field. Executes quarantine-first "
            "validation, malware scanning, metadata-stripping image re-encoding, and rescanning. "
            "Fails closed with 503 when storage, malware scanner, or media policy limits are unconfigured."
        ),
        request={"multipart/form-data": ProfilePictureUploadSerializer},
        responses={
            200: ProfilePictureStatusSerializer,
            400: OpenApiResponse(ProfilePictureErrorSerializer, description="Invalid image or unexpected fields"),
            401: OpenApiResponse(ProfilePictureErrorSerializer, description="Authentication required"),
            413: OpenApiResponse(ProfilePictureErrorSerializer, description="Uploaded file exceeds configured size limit"),
            415: OpenApiResponse(ProfilePictureErrorSerializer, description="Unsupported media type"),
            422: OpenApiResponse(ProfilePictureErrorSerializer, description="Rejected by malware scanner"),
            503: OpenApiResponse(ProfilePictureErrorSerializer, description="Media storage, scanner, or policy unavailable"),
        },
    )
    # POST Handler
    def post(self, request):
        from media_assets.profile_store_media import MediaPipelineError
        from .profile_picture_services import upload_profile_picture

        serializer = ProfilePictureUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        uploaded = serializer.validated_data["file"]
        try:
            payload = upload_profile_picture(
                user=request.user,
                stream=uploaded.file if hasattr(uploaded, "file") else uploaded,
                declared_content_type=getattr(uploaded, "content_type", None),
            )
        except MediaPipelineError as exc:
            return _media_error_response(exc)
        return Response(ProfilePictureStatusSerializer(payload).data, status=status.HTTP_200_OK)

    @extend_schema(
        operation_id="accounts_profile_picture_delete",
        tags=["Accounts - Profile"],
        summary="Remove active account profile picture association",
        description=(
            "Detaches the user's current profile picture and transitions the previous asset to "
            "DISPOSAL_PENDING without permanently deleting stored bytes (M07 unresolved)."
        ),
        responses={
            200: ProfilePictureStatusSerializer,
            401: OpenApiResponse(ProfilePictureErrorSerializer, description="Authentication required"),
        },
    )
    # Delete Enforcement
    def delete(self, request):
        from media_assets.profile_store_media import MediaPipelineError
        from .profile_picture_services import remove_profile_picture

        try:
            payload = remove_profile_picture(user=request.user)
        except MediaPipelineError as exc:
            return _media_error_response(exc)
        return Response(ProfilePictureStatusSerializer(payload).data, status=status.HTTP_200_OK)


# Account Profile Picture Content Endpoint
class AccountProfilePictureContentView(APIView):
    """Authorized streaming download for the authenticated user's own profile picture."""

    permission_classes = [IsAuthenticated]

    def get_throttles(self):
        from rest_framework.throttling import ScopedRateThrottle

        self.throttle_scope = "profile_media_read"
        return [ScopedRateThrottle()]

    @extend_schema(
        operation_id="accounts_profile_picture_content",
        tags=["Accounts - Profile"],
        summary="Stream authenticated user's own profile picture",
        responses={
            200: OpenApiResponse(description="Sanitized image bytes (inline, private, no-store, nosniff)"),
            401: OpenApiResponse(description="Authentication required"),
            404: OpenApiResponse(description="No eligible profile picture set"),
            503: OpenApiResponse(description="Media storage unavailable"),
        },
    )
    # GET Handler
    def get(self, request):
        from media_assets.profile_store_media import MediaPipelineError
        from .profile_picture_services import stream_profile_picture

        try:
            stream_res = stream_profile_picture(user=request.user)
        except MediaPipelineError as exc:
            return _media_error_response(exc)
        return _streaming_image_response(stream_res)


# Change Password View
@extend_schema(
    tags=["Accounts - Password Management"],
    request=ChangePasswordSerializer,
    responses={200: OpenApiResponse(description="Password changed successfully.")}
)
# Authenticated Password Change
class ChangePasswordView(APIView):
    """
    Allows an authenticated user to change their password.
    Invalidates outstanding JWT sessions upon successful update.
    """
    permission_classes = [IsAuthenticated]

    # POST Handler
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = request.user
        old_password = serializer.validated_data["old_password"]
        new_password = serializer.validated_data["new_password"]

        if not user.check_password(old_password):
            return Response(
                {"old_password": "Incorrect current password."},
                status=status.HTTP_400_BAD_REQUEST
            )

        validate_password(new_password, user)
        user.set_password(new_password)
        user.password_changed_at = timezone.now()
        user.save(update_fields=["password", "password_changed_at", "updated_at"])

        blacklist_user_tokens(user)

        return Response(
            {"message": "Password changed successfully. Please log in again with your new password."},
            status=status.HTTP_200_OK
        )


# Forgot Password View
@extend_schema(
    tags=["Accounts - Password Management"],
    request=ForgotPasswordSerializer,
    responses={200: OpenApiResponse(description="If an active account exists with that email, a password reset link has been sent.")}
)
# Password Reset Request
class ForgotPasswordView(APIView):
    """
    Generates a secure password reset token and dispatches reset instructions.
    Prevents email enumeration by returning a generic success message.
    """
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    # POST Handler
    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data["email"]
        user = User.objects.filter(email__iexact=email, is_active=True).first()

        if user and user.status == User.AccountStatus.ACTIVE:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)

            frontend_url = getattr(settings, "PASSWORD_RESET_FRONTEND_URL", "")
            if frontend_url:
                reset_link = f"{frontend_url}?uid={uid}&token={token}"
                send_mail(
                    subject="Reset Your Password",
                    message=f"Reset your password using this link: {reset_link}",
                    from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "webmaster@localhost"),
                    recipient_list=[user.email],
                    fail_silently=True,
                )

        return Response(
            {"message": "If an active account exists with that email, a password reset link has been sent."},
            status=status.HTTP_200_OK
        )


# Reset Password View
@extend_schema(
    tags=["Accounts - Password Management"],
    request=ResetPasswordSerializer,
    responses={200: OpenApiResponse(description="Password reset successful.")}
)
# Password Reset Confirmation
class ResetPasswordView(APIView):
    """
    Validates a cryptographic reset token and sets a new password.
    """
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    # POST Handler
    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        uid = serializer.validated_data["uid"]
        token = serializer.validated_data["token"]
        new_password = serializer.validated_data["new_password"]

        try:
            user_id = urlsafe_base64_decode(uid).decode()
            user = User.objects.get(pk=user_id, is_active=True)
        except (TypeError, ValueError, UnicodeDecodeError, OverflowError, User.DoesNotExist):
            return Response(
                {"detail": "Invalid or expired reset link."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not default_token_generator.check_token(user, token):
            return Response(
                {"detail": "Invalid or expired reset token."},
                status=status.HTTP_400_BAD_REQUEST
            )

        validate_password(new_password, user)
        user.set_password(new_password)
        user.failed_login_attempts = 0
        user.locked_until = None
        user.password_changed_at = timezone.now()
        user.save(update_fields=["password", "failed_login_attempts", "locked_until", "password_changed_at", "updated_at"])

        blacklist_user_tokens(user)

        return Response(
            {"message": "Password reset successful. You may now log in with your new password."},
            status=status.HTTP_200_OK
        )


#  Email Verification Views
# Email Verification
@extend_schema(tags=["Accounts - Email Verification"])
class VerifyEmailView(APIView):
    """POST a registration OTP for verification and login. Signed links only verify."""
    permission_classes = [AllowAny]
    throttle_classes = [EmailVerifyRateThrottle]
    serializer_class = VerifyEmailSerializer

    # POST Handler
    def post(self, request):
        serializer = VerifyEmailSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        otp = serializer.validated_data.get("otp")
        token = serializer.validated_data.get("token")
        email = serializer.validated_data.get("email")

        session = {}
        if otp:
            target_email = email or (request.user.email if request.user and request.user.is_authenticated else None)
            with transaction.atomic():
                account = User.objects.select_for_update().filter(email__iexact=target_email.strip()).first()
                if not account or account.is_account_locked:
                    raise ValidationError("Account unavailable.")
                registration = EmailVerificationService.is_pending_registration(account)
                user = EmailVerificationService.verify_otp(email=target_email, otp_code=otp)
                if registration and user.pk == account.pk and not get_user_roles(user).exists():
                    session = build_jwt_response_for_user(user)
        else:
            user = EmailVerificationService.verify_token(token)

        return Response(
            {"message": f"Email '{user.email}' verified successfully.", "email_verified": True, **session},
            status=status.HTTP_200_OK
        )

    # GET Handler
    def get(self, request):
        token = request.query_params.get("token")
        if not token:
            return Response({"detail": "Token query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        user = EmailVerificationService.verify_token(token)
        return Response(
            {"message": f"Email '{user.email}' verified successfully.", "email_verified": True},
            status=status.HTTP_200_OK
        )


# Resend Email Verification Endpoint
@extend_schema(tags=["Accounts - Email Verification"])
class ResendEmailVerificationView(APIView):
    """
    Dispatches a new email verification link to an unverified user.
    Always returns 200 OK with a generic message to prevent account enumeration.
    """
    permission_classes = [AllowAny]
    throttle_classes = [EmailVerifyRateThrottle]
    serializer_class = ResendEmailVerificationSerializer

    # POST Handler
    def post(self, request):
        serializer = ResendEmailVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        user = User.objects.filter(email__iexact=email).exclude(status__in=[User.AccountStatus.DELETED, User.AccountStatus.BLOCKED]).first()
        if user and not user.email_verified:
            EmailVerificationService.send_verification_email(user, request=request)

        return Response(
            {"message": "If an unverified account exists with that email, a verification code has been sent."},
            status=status.HTTP_200_OK
        )


# Phone OTP Verification Views
@extend_schema(tags=["Accounts - Phone OTP Verification"])
class SendPhoneOTPView(APIView):
    """
    Generates and dispatches a 6-digit numeric OTP code to the user's phone.
    Enforces a strict 60-second cooldown between requests.
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [OTPSendRateThrottle]
    serializer_class = SendPhoneOTPSerializer

    # POST Handler
    def post(self, request):
        serializer = SendPhoneOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data.get("phone")

        result = PhoneOTPService.send_otp(user=request.user, phone=phone)
        return Response(result, status=status.HTTP_200_OK)


# Verify Phone OTP Endpoint
@extend_schema(tags=["Accounts - Phone OTP Verification"])
class VerifyPhoneOTPView(APIView):
    """
    Validates a 6-digit OTP code against the secure hashed cache.
    Enforces a maximum of 3 failed attempts before token invalidation.
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [OTPVerifyRateThrottle]
    serializer_class = VerifyPhoneOTPSerializer

    # POST Handler
    def post(self, request):
        serializer = VerifyPhoneOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        otp = serializer.validated_data["otp"]

        PhoneOTPService.verify_otp(user=request.user, otp_code=otp)
        return Response(
            {"message": "Phone number verified successfully.", "phone_verified": True},
            status=status.HTTP_200_OK
        )


# Address List & Create View
# Customer Address Book
@extend_schema(tags=["Accounts - Addresses"])
class AddressListCreateView(generics.ListCreateAPIView):
    """
    Lists all saved addresses for the authenticated user, or creates a new one.
    Ownership is strictly enforced from request.user.
    """
    serializer_class = AddressSerializer
    permission_classes = [IsAuthenticated]

    # Filter Queryset
    def get_queryset(self):
        return Address.objects.filter(user=self.request.user)

    # Create Record
    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


# Address Retrieve, Update & Delete View
@extend_schema(tags=["Accounts - Addresses"])
class AddressDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Retrieves, updates, or deletes a specific address owned by the authenticated user.
    """
    serializer_class = AddressSerializer
    permission_classes = [IsAuthenticated]

    # Filter Queryset
    def get_queryset(self):
        return Address.objects.filter(user=self.request.user)


# Staff Access
class StaffAccess(IsStoreAdmin):
    actions = {"GET": "view", "HEAD": "view", "OPTIONS": "view", "POST": "create",
               "PATCH": "update", "DELETE": "deactivate"}

    # Permission Check
    def has_permission(self, request, view):
        action = self.actions.get(request.method)
        return bool(action and super().has_permission(request, view)
                    and has_permission(request.user, f"accounts.staff.{action}", request=request))


# Staff Write
@contextmanager
def staff_write(request, action, target=None):
    try:
        with transaction.atomic():
            actor, target, roles = lock_access(request.user, f"accounts.staff.{action}", target)
            if not (actor.is_staff or actor.is_superuser) or (target and not target.is_staff):
                raise PermissionDenied("Staff access required.")
            yield actor, target, {role.code: role for role in roles.values()}
    except DomainValidationError as exc:
        raise ValidationError(exc.messages) from exc


# Sync Staff Roles
def sync_staff_roles(actor, user, roles, codes):
    desired = {code.strip().lower() for code in codes}
    if len(desired) != len(codes) or any(code not in roles or not roles[code].is_active for code in desired):
        raise ValidationError({"role_codes": "Invalid, duplicate or inactive roles."})
    current = set(get_user_roles(user).values_list("code", flat=True))
    for code in sorted(current - desired):
        remove_role_from_user(user, roles[code], removed_by=actor)
    for code in sorted(desired - current):
        assign_role_to_user(user, roles[code], assigned_by=actor)


#Staff Management Views (Integrated with Dynamic RBAC)
class StaffListCreateView(APIView):
    """
    List all staff members or onboard a new staff user with assigned dynamic roles.
    Restricted to Store Administrators.
    """
    permission_classes = [IsAuthenticated, StaffAccess]

    @extend_schema(
        tags=["Accounts - Staff Management"],
        responses={200: StaffUserSerializer(many=True)},
        operation_id="v1_accounts_staff_list"
    )
    # GET Handler
    def get(self, request):
        staff_users = User.objects.filter(is_staff=True).order_by("-created_at")
        serializer = StaffUserSerializer(staff_users, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Accounts - Staff Management"],
        request=StaffCreateSerializer,
        responses={201: StaffUserSerializer},
        operation_id="v1_accounts_staff_create"
    )
    # POST Handler
    def post(self, request):
        serializer = StaffCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        role_codes = data.pop("role_codes")

        with staff_write(request, "create") as (actor, _, roles):
            # Create staff user
            staff_user = User.objects.create_user(
                email=data["email"],
                first_name=data["first_name"],
                last_name=data.get("last_name", ""),
                phone=data.get("phone", ""),
                password=data["password"],
                is_staff=True,
                status=User.AccountStatus.ACTIVE,
            )
            sync_staff_roles(actor, staff_user, roles, role_codes)

        return Response(
            StaffUserSerializer(staff_user).data,
            status=status.HTTP_201_CREATED
        )


# Staff Detail Endpoint
class StaffDetailView(APIView):
    """
    Retrieve, update, or soft-deactivate a staff member.
    Enforces Store Owner protection rules.
    """
    permission_classes = [IsAuthenticated, StaffAccess]

    # Fetch Target Record
    def get_object(self, pk):
        try:
            return User.objects.get(pk=pk, is_staff=True)
        except User.DoesNotExist:
            raise ValidationError("Staff user not found.")

    @extend_schema(
        tags=["Accounts - Staff Management"],
        responses={200: StaffUserSerializer},
        operation_id="v1_accounts_staff_member_retrieve"
    )
    # GET Handler
    def get(self, request, pk):
        staff_user = self.get_object(pk)
        return Response(StaffUserSerializer(staff_user).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Accounts - Staff Management"],
        request=StaffUpdateSerializer,
        responses={200: StaffUserSerializer},
        operation_id="v1_accounts_staff_member_update"
    )
    # PATCH Handler
    def patch(self, request, pk):
        staff_user = self.get_object(pk)

        with staff_write(request, "update", staff_user) as (actor, staff_user, roles):
            flags = {"status", "is_active", "is_superuser", "is_staff", "email_verified", "phone_verified"}
            if not hasattr(request.data, "keys") or flags.intersection(request.data):
                raise ValidationError("Account flags cannot be changed here. Use DELETE for deactivation.")
            serializer = StaffUpdateSerializer(staff_user, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            codes = serializer.validated_data.pop("role_codes", None)
            if codes is not None:
                sync_staff_roles(actor, staff_user, roles, codes)
            if serializer.validated_data.get("phone", staff_user.phone) != staff_user.phone:
                staff_user.phone_verified = False
            serializer.save()

        return Response(StaffUserSerializer(staff_user).data, status=status.HTTP_200_OK)

    @extend_schema(
        tags=["Accounts - Staff Management"],
        responses={200: OpenApiResponse(description="Staff user deactivated.")},
        operation_id="v1_accounts_staff_member_delete"
    )
    # Delete Enforcement
    def delete(self, request, pk):
        staff_user = self.get_object(pk)

        if staff_user.id == request.user.id:
            raise PermissionDenied("You cannot deactivate your own staff account.")

        with staff_write(request, "deactivate", staff_user) as (actor, staff_user, _):
            protect_last_owner(staff_user)
            # Soft deactivation
            staff_user.is_active = False
            staff_user.status = User.AccountStatus.INACTIVE
            staff_user.save(update_fields=["is_active", "status", "updated_at"])

            # Deactivate role assignments
            UserRoleAssignment.objects.filter(user=staff_user, is_active=True).update(is_active=False)
            blacklist_user_tokens(staff_user)

        return Response(
            {"message": f"Staff user '{staff_user.email}' deactivated successfully."},
            status=status.HTTP_200_OK
        )
