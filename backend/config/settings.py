from django.core.exceptions import ImproperlyConfigured
import sys
from datetime import timedelta
from pathlib import Path

import environ


BASE_DIR = Path(__file__).resolve().parent.parent


# ENVIRONMENT CONFIGURATION
env = environ.Env()
if env("APP_ENV", default="development") == "development" and (BASE_DIR / ".env").exists():
    environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
APP_ENV = env("APP_ENV", default="development")
if APP_ENV not in {"development", "production"}:
    raise ImproperlyConfigured("APP_ENV must be development or production.")
if not SECRET_KEY.strip() or not env("DB_PASSWORD").strip():
    raise ImproperlyConfigured("SECRET_KEY and DB_PASSWORD are required.")
if APP_ENV == "production":
    if DEBUG or len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5 or SECRET_KEY.startswith("django-insecure-"):
        raise ImproperlyConfigured("Production requires DEBUG off and a strong external SECRET_KEY.")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

DEV_AUTH_ENABLED = APP_ENV == "development" and DEBUG and env.bool("DEV_AUTH_ENABLED", default=False)
TRUST_NGINX_PROXY = env.bool("TRUST_NGINX_PROXY", default=False)
if env("CACHE_URL", default="") and "test" not in sys.argv:
    CACHES = {"default": env.cache("CACHE_URL")}

ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])



# INSTALLED APPLICATIONS
INSTALLED_APPS = [
    # Django Built-in Apps
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",

    # Third-Party Packages
    "rest_framework",
    "drf_spectacular",
    "rest_framework_simplejwt.token_blacklist",

    # Core & Identity
    "core",
    "store",
    "tenants",
    "accounts",
    "authorization",

    # Catalog & Supply Chain
    "catalog",
    "inventory",
    "warehouses",
    "vendors",

    # Sales & Commerce Flow
    "cart",
    "checkout",
    "orders",
    "payments",
    "shipping",
    "customers",

    # Marketing, Content & Communications
    "promotions",
    "content",
    "notifications",
    "reports",
    "integrations",
]


AUTH_USER_MODEL = "accounts.User"



# MIDDLEWARE
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


ROOT_URLCONF = "config.urls"



# TEMPLATES
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


WSGI_APPLICATION = "config.wsgi.application"



# DATABASE CONFIGURATION
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("DB_NAME"),
        "USER": env("DB_USER"),
        "PASSWORD": env("DB_PASSWORD"),
        "HOST": env("DB_HOST", default="localhost"),
        "PORT": env("DB_PORT", default="5432"),
    }
}


# In-memory SQLite for automated tests
if "test" in sys.argv:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    }



# SIMPLE JWT CONFIGURATION
SIMPLE_JWT = {
    "USER_AUTHENTICATION_RULE": "accounts.authentication.account_can_authenticate",
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
}



# PASSWORD VALIDATION
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# INTERNATIONALIZATION
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True


# STATIC & MEDIA FILES
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"



# DJANGO REST FRAMEWORK
REST_FRAMEWORK = {
    "NUM_PROXIES": 1 if TRUST_NGINX_PROXY else 0,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",

    "DEFAULT_AUTHENTICATION_CLASSES": [
        "accounts.authentication.AccountJWTAuthentication",
    ],

    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],

    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],

    "DEFAULT_THROTTLE_RATES": {
        "checkout_read": env("CHECKOUT_READ_RATE", default="60/minute"),
        "checkout_preview": env("CHECKOUT_PREVIEW_RATE", default="20/minute"),
        "orders_read": env("ORDERS_READ_RATE", default="120/minute"),
        "orders_write": env("ORDERS_WRITE_RATE", default="10/minute"),
        "cart_write": env("CART_WRITE_RATE", default="60/minute"),
        "cart_guest_token": env("CART_GUEST_TOKEN_RATE", default="30/minute"),
        "cart_create": env("CART_CREATE_RATE", default="10/minute"),
        "cart_merge": env("CART_MERGE_RATE", default="10/minute"),
        "anon": env("THROTTLE_RATE_ANON", default="100/minute"),
        "user": env("THROTTLE_RATE_USER", default="1000/minute"),
        "auth_login": env("THROTTLE_RATE_LOGIN", default="10/minute"),
        "auth_register": env("THROTTLE_RATE_REGISTER", default="5/minute"),
        "auth_password_reset": env(
            "THROTTLE_RATE_PASSWORD_RESET", default="5/minute"
        ),
        "auth_email_verify": env(
            "THROTTLE_RATE_EMAIL_VERIFY", default="10/minute"
        ),
        "auth_otp_send": env("THROTTLE_RATE_OTP_SEND", default="3/minute"),
        "auth_otp_verify": env("THROTTLE_RATE_OTP_VERIFY", default="5/minute"),
        "auth_google": env("THROTTLE_RATE_GOOGLE", default="10/minute"),
        "auth_login_otp_challenge": env(
            "THROTTLE_RATE_LOGIN_OTP_CHALLENGE", default="5/minute"
        ),
        "auth_login_otp_verify": env(
            "THROTTLE_RATE_LOGIN_OTP_VERIFY", default="5/minute"
        ),
    },
}



# FRONTEND INTEGRATION
PASSWORD_RESET_FRONTEND_URL = env(
    "PASSWORD_RESET_FRONTEND_URL",
    default="",
)

EMAIL_VERIFICATION_FRONTEND_URL = env(
    "EMAIL_VERIFICATION_FRONTEND_URL",
    default="",
)



# EMAIL / GMAIL SMTP CONFIGURATION
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"

EMAIL_HOST = env("EMAIL_HOST", default="smtp.gmail.com")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)

EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=False)

EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")

EMAIL_TIMEOUT = 20

DEFAULT_FROM_EMAIL = env(
    "DEFAULT_FROM_EMAIL",
    default=EMAIL_HOST_USER or "noreply@example.com",
)



# SMS CONFIGURATION
SMS_GATEWAY_CONFIGURED = env.bool(
    "SMS_GATEWAY_CONFIGURED",
    default=False,
)



# GOOGLE OAUTH CONFIGURATION
GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", default="")
GOOGLE_CLIENT_SECRET = env("GOOGLE_CLIENT_SECRET", default="")
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin-allow-popups"



# DRF SPECTACULAR / OPENAPI
SPECTACULAR_SETTINGS = {
    "TITLE": "MindManthan Universal E-Commerce API",
    "DESCRIPTION": "API documentation for the MindManthan Universal E-Commerce Backend.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "OrderStatusEnum": "orders.models.OrderStatus",
        "OrderPaymentMethodEnum": "orders.models.PaymentMethod",
        "CustomerPlacementMethodEnum": ["COD"],
        "UserAccountStatusEnum": "accounts.models.USER_ACCOUNT_STATUS_CHOICES",
        "TenantStatusEnum": "tenants.models.TENANT_STATUS_CHOICES",
    },
}

CART_GUEST_TTL_DAYS = env.int("CART_GUEST_TTL_DAYS", default=30)
CART_MAX_UNIQUE_ITEMS = env.int("CART_MAX_UNIQUE_ITEMS", default=50)
MAX_CART_ITEM_QUANTITY = env.int("MAX_CART_ITEM_QUANTITY", default=100)
