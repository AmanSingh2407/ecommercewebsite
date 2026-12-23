from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication


def account_can_authenticate(user):
    return bool(user and user.is_active and user.status == user.AccountStatus.ACTIVE)


class AccountJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not account_can_authenticate(user):
            raise AuthenticationFailed("Account unavailable.")
        return user
