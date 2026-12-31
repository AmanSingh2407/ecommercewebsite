from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication


# Account Can Authenticate
def account_can_authenticate(user):
    """Return True only when the account exists, is active, and is not blocked/suspended."""
    return bool(user and user.is_active and user.status == user.AccountStatus.ACTIVE)


# Account JWT Authentication
class AccountJWTAuthentication(JWTAuthentication):
    """JWT authentication enforcing live account lifecycle status on every request."""

    # Resolve Authenticated User
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        # Re-check live account status so blocked/suspended users cannot reuse an unexpired access token.
        if not account_can_authenticate(user):
            raise AuthenticationFailed("Account unavailable.")
        return user
