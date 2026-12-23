from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = 'accounts'

    def ready(self):
        from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme

        class AccountJWTScheme(SimpleJWTScheme):
            target_class = "accounts.authentication.AccountJWTAuthentication"
