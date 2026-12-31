from django.apps import AppConfig


# Accounts Config
class AccountsConfig(AppConfig):
    name = 'accounts'

    # App Initialization
    def ready(self):
        from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme

        class AccountJWTScheme(SimpleJWTScheme):
            target_class = "accounts.authentication.AccountJWTAuthentication"
