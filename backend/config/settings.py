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
    "media_assets",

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
    "gift_cards",
    "seller_finance",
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

DATABASE_ROUTERS = ["config.db_routers.AuditAliasRouter"]

# Dedicated independent audit database alias (MV-1E.5 — disabled by default).
AUDIT_DB_ENABLED = env.bool("AUDIT_DB_ENABLED", default=False)
if AUDIT_DB_ENABLED and "test" not in sys.argv:
    from config.db_routers import AUDIT_DB_ALIAS, build_audit_database_config

    _audit_cfg = build_audit_database_config(
        enabled=True,
        business_db=DATABASES["default"],
        audit_user=env("AUDIT_DB_USER", default=""),
        audit_password=env("AUDIT_DB_PASSWORD", default=""),
        audit_name=env("AUDIT_DB_NAME", default=""),
        audit_host=env("AUDIT_DB_HOST", default=""),
        audit_port=env("AUDIT_DB_PORT", default=""),
        conn_max_age=env.int("AUDIT_DB_CONN_MAX_AGE", default=0),
    )
    if _audit_cfg is not None:
        DATABASES[AUDIT_DB_ALIAS] = _audit_cfg
    del _audit_cfg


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
        "marketplace_checkout_read": env("MARKETPLACE_CHECKOUT_READ_RATE", default="60/minute"),
        "marketplace_checkout_preview": env("MARKETPLACE_CHECKOUT_PREVIEW_RATE", default="20/minute"),
        "marketplace_checkout_reserve": env("MARKETPLACE_CHECKOUT_RESERVE_RATE", default="10/minute"),
        "marketplace_checkout_cancel": env("MARKETPLACE_CHECKOUT_CANCEL_RATE", default="20/minute"),
        "payments_read": env("PAYMENTS_READ_RATE", default="90/minute"),
        "payments_start": env("PAYMENTS_START_RATE", default="5/minute"),
        "payments_verify": env("PAYMENTS_VERIFY_RATE", default="15/minute"),
        "payments_admin": env("PAYMENTS_ADMIN_RATE", default="30/minute"),
        "mkt_payments_read": env("MKT_PAYMENTS_READ_RATE", default="60/minute"),
        "mkt_payments_initiate": env("MKT_PAYMENTS_INITIATE_RATE", default="10/minute"),
        "mkt_payments_verify": env("MKT_PAYMENTS_VERIFY_RATE", default="15/minute"),
        "mkt_payments_admin": env("MKT_PAYMENTS_ADMIN_RATE", default="60/minute"),
        "mkt_payments_reconcile": env("MKT_PAYMENTS_RECONCILE_RATE", default="20/minute"),
        "mkt_shipments_read": env("MKT_SHIPMENTS_READ_RATE", default="60/minute"),
        "mkt_shipments_write": env("MKT_SHIPMENTS_WRITE_RATE", default="20/minute"),
        "mkt_shipments_admin": env("MKT_SHIPMENTS_ADMIN_RATE", default="60/minute"),
        "mkt_promotions_read": env("MKT_PROMOTIONS_READ_RATE", default="60/minute"),
        "mkt_promotions_write": env("MKT_PROMOTIONS_WRITE_RATE", default="20/minute"),
        "mkt_promotions_admin": env("MKT_PROMOTIONS_ADMIN_RATE", default="60/minute"),
        "orders_read": env("ORDERS_READ_RATE", default="120/minute"),
        "orders_write": env("ORDERS_WRITE_RATE", default="10/minute"),
        "marketplace_returns_read": env("RETURNS_READ_RATE", default="60/minute"),
        "marketplace_returns_write": env("RETURNS_WRITE_RATE", default="20/minute"),
        "marketplace_return_evidence": env("RETURN_EVIDENCE_RATE", default="10/minute"),
        "vendor_returns_read": env("VENDOR_RETURNS_READ_RATE", default="60/minute"),
        "admin_returns_read": env("ADMIN_RETURNS_READ_RATE", default="60/minute"),
        "admin_returns_write": env("ADMIN_RETURNS_WRITE_RATE", default="20/minute"),
        "admin_return_inspection": env("ADMIN_RETURN_INSPECTION_RATE", default="20/minute"),
        "mkt_orders_read": env("MKT_ORDERS_READ_RATE", default="60/minute"),
        "reviews_read": env("REVIEWS_READ_RATE", default="60/minute"),
        "reviews_write": env("REVIEWS_WRITE_RATE", default="10/minute"),
        "mkt_orders_convert": env("MKT_ORDERS_CONVERT_RATE", default="10/minute"),
        "mkt_orders_write": env("MKT_ORDERS_WRITE_RATE", default="20/minute"),
        "mkt_orders_admin": env("MKT_ORDERS_ADMIN_RATE", default="60/minute"),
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
        "vendors_register": env("THROTTLE_RATE_VENDORS_REGISTER", default="5/minute"),
        "vendors_read": env("THROTTLE_RATE_VENDORS_READ", default="60/minute"),
        "vendors_write": env("THROTTLE_RATE_VENDORS_WRITE", default="20/minute"),
        "offers_read": env("THROTTLE_RATE_OFFERS_READ", default="60/minute"),
        "offers_write": env("THROTTLE_RATE_OFFERS_WRITE", default="30/minute"),
        "offers_admin": env("THROTTLE_RATE_OFFERS_ADMIN", default="60/minute"),
        "support_read": "60/minute",
        "support_write": "15/minute",
        "marketplace_read": env("THROTTLE_RATE_MARKETPLACE_READ", default="120/minute"),
        "vendor_inventory_read": env("THROTTLE_RATE_VENDOR_INVENTORY_READ", default="60/minute"),
        "vendor_inventory_write": env("THROTTLE_RATE_VENDOR_INVENTORY_WRITE", default="30/minute"),
        "admin_inventory": env("THROTTLE_RATE_ADMIN_INVENTORY", default="60/minute"),
        "admin_customers_read": env("THROTTLE_RATE_ADMIN_CUSTOMERS_READ", default="60/minute"),
        "admin_customers_write": env("THROTTLE_RATE_ADMIN_CUSTOMERS_WRITE", default="20/minute"),
        "contact_submit": env("THROTTLE_RATE_CONTACT_SUBMIT", default="5/minute"),
        "admin_contact_read": env("THROTTLE_RATE_ADMIN_CONTACT_READ", default="60/minute"),
        "admin_contact_write": env("THROTTLE_RATE_ADMIN_CONTACT_WRITE", default="20/minute"),
        "gift_cards_read": env("THROTTLE_RATE_GIFT_CARDS_READ", default="60/minute"),
        "gift_cards_write": env("THROTTLE_RATE_GIFT_CARDS_WRITE", default="15/minute"),
        "gift_cards_lookup": env("THROTTLE_RATE_GIFT_CARDS_LOOKUP", default="5/minute"),
        "admin_gift_cards_read": env("THROTTLE_RATE_ADMIN_GIFT_CARDS_READ", default="60/minute"),
        "admin_gift_cards_write": env("THROTTLE_RATE_ADMIN_GIFT_CARDS_WRITE", default="20/minute"),
        "profile_media_read": env("THROTTLE_RATE_PROFILE_MEDIA_READ", default="60/minute"),
        "profile_media_write": env("THROTTLE_RATE_PROFILE_MEDIA_WRITE", default="10/minute"),
        "store_media_read": env("THROTTLE_RATE_STORE_MEDIA_READ", default="60/minute"),
        "store_media_write": env("THROTTLE_RATE_STORE_MEDIA_WRITE", default="10/minute"),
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
    "DESCRIPTION": (
        "Development integration checkpoint. Use COD checkout. Online payments and refund "
        "execution are disabled pending financial hardening and testing. Provider webhooks "
        "are for signed events only. Returns are gated. Exchanges and manual COD refunds are pending."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "ProductReviewStatusEnum": "orders.review_models.ReviewStatus",
        "OrderStatusEnum": "orders.models.OrderStatus",
        "OrderPaymentMethodEnum": "orders.models.PaymentMethod",
        "MarketplaceCheckoutStatusEnum": "checkout.models.MarketplaceCheckoutStatus",
        "MarketplacePaymentMethodEnum": "checkout.models.MarketplacePaymentMethod",
        "SupportTicketStatusEnum": "notifications.models.TicketStatus",
        "SupportTicketCategoryEnum": "notifications.models.TicketCategory",
        "ContactMessageStatusEnum": "content.models.ContactMessageStatus",
        "GiftCardStatusEnum": "gift_cards.models.GiftCardStatus",
        "GiftCardPurchaseStatusEnum": "gift_cards.models.GiftCardPurchaseStatus",
        "GiftCardDeliveryModeEnum": "gift_cards.models.GiftCardDeliveryMode",
        "GiftCardTransactionTypeEnum": "gift_cards.models.GiftCardTransactionType",
        "ShipmentStatusEnum": "shipping.models.ShipmentStatus",
        "ShipmentEventSourceEnum": "shipping.models.ShipmentEventSource",
        "PromotionOwnerTypeEnum": "promotions.models.PromotionOwnerType",
        "DiscountTypeEnum": "promotions.models.DiscountType",
        "CouponRedemptionStatusEnum": "promotions.models.CouponRedemptionStatus",
        "RefundStatusEnum": "payments.models.RefundStatus",
        "PaymentLedgerStatusEnum": "payments.models.PaymentStatus",
        "PaymentAttemptStatusEnum": "payments.models.AttemptStatus",
        "PaymentCollectionStatusEnum": "payments.models.CollectionStatus",
        "PaymentEventStatusEnum": "payments.models.EventStatus",
        "OrderFinancialStatusEnum": "orders.models.PaymentStatus",
        "UserAccountStatusEnum": "accounts.models.USER_ACCOUNT_STATUS_CHOICES",
        "TenantStatusEnum": "tenants.models.TENANT_STATUS_CHOICES",
    },
}

try:
    CHECKOUT_QUOTE_TTL_SECONDS = env.int("CHECKOUT_QUOTE_TTL_SECONDS", default=300)
except (ValueError, TypeError):
    # Let quotation operations fail closed without taking unrelated APIs offline.
    CHECKOUT_QUOTE_TTL_SECONDS = 0
CHECKOUT_QUOTE_SIGNING_KEY = env("CHECKOUT_QUOTE_SIGNING_KEY", default="")

# Invalid gateway settings must not prevent COD startup.
PAYMENTS_ONLINE_ENABLED = env("PAYMENTS_ONLINE_ENABLED", default="False").strip().lower() == "true"
PAYMENTS_REFUNDS_ENABLED = env("PAYMENTS_REFUNDS_ENABLED", default="False").strip().lower() == "true"
PAYMENTS_VERIFICATION_ENABLED = env("PAYMENTS_VERIFICATION_ENABLED", default="True").strip().lower() == "true"


# Payment Limit
def _payment_limit(name, default, maximum):
    try:
        value = env.int(name, default=default)
    except (ValueError, TypeError):
        return default
    return value if 0 < value <= maximum else default


PAYMENTS_WEBHOOK_MAX_BYTES = _payment_limit("PAYMENTS_WEBHOOK_MAX_BYTES", 262144, 1048576)
PAYMENTS_WEBHOOK_MAX_TRIES = _payment_limit("PAYMENTS_WEBHOOK_MAX_TRIES", 8, 20)
PAYMENTS_WEBHOOK_BACKOFF_SECONDS = _payment_limit("PAYMENTS_WEBHOOK_BACKOFF_SECONDS", 30, 3600)
PAYMENTS_WEBHOOK_LEASE_SECONDS = _payment_limit("PAYMENTS_WEBHOOK_LEASE_SECONDS", 300, 3600)
PAYMENTS_RECONCILIATION_BATCH_SIZE = _payment_limit("PAYMENTS_RECONCILIATION_BATCH_SIZE", 50, 500)
PAYMENTS_DEFAULT_GATEWAY = env("PAYMENTS_DEFAULT_GATEWAY", default="razorpay").strip().lower()
RAZORPAY_MODE = env("RAZORPAY_MODE", default="test").strip().lower()
RAZORPAY_KEY_ID = env("RAZORPAY_KEY_ID", default="")
RAZORPAY_KEY_SECRET = env("RAZORPAY_KEY_SECRET", default="")
RAZORPAY_WEBHOOK_SECRET = env("RAZORPAY_WEBHOOK_SECRET", default="")
RAZORPAY_PREVIOUS_WEBHOOK_SECRET = env("RAZORPAY_PREVIOUS_WEBHOOK_SECRET", default="")
RAZORPAY_ACCOUNT_ID = env("RAZORPAY_ACCOUNT_ID", default="")
try:
    RAZORPAY_CONNECT_TIMEOUT_SECONDS = env.int("RAZORPAY_CONNECT_TIMEOUT_SECONDS", default=5)
    RAZORPAY_READ_TIMEOUT_SECONDS = env.int("RAZORPAY_READ_TIMEOUT_SECONDS", default=15)
except (ValueError, TypeError):
    RAZORPAY_CONNECT_TIMEOUT_SECONDS = RAZORPAY_READ_TIMEOUT_SECONDS = 0

CART_GUEST_TTL_DAYS = env.int("CART_GUEST_TTL_DAYS", default=30)
CART_MAX_UNIQUE_ITEMS = env.int("CART_MAX_UNIQUE_ITEMS", default=50)
MAX_CART_ITEM_QUANTITY = env.int("MAX_CART_ITEM_QUANTITY", default=100)


# VENDOR SECURITY SERVICES (MV-1E.2 / MV-1F.4 — disabled by default)
VENDOR_CRYPTO_ENABLED = env.bool("VENDOR_CRYPTO_ENABLED", default=False)
# Explicit gate for controlled PostgreSQL repositories (never disables SensitiveSchemaOnly).
VENDOR_SENSITIVE_WRITES_ENABLED = env.bool("VENDOR_SENSITIVE_WRITES_ENABLED", default=False)
# Trusted platform commission rate policy (empty = fail closed; never hardcoded).
VENDOR_DEFAULT_COMMISSION_RATE = env("VENDOR_DEFAULT_COMMISSION_RATE", default="").strip()
# Marketplace customer catalog, cart, and checkout routes remain disabled until approved rollout.
MARKETPLACE_PUBLIC_CATALOG_ENABLED = env.bool("MARKETPLACE_PUBLIC_CATALOG_ENABLED", default=False)
MARKETPLACE_CART_ENABLED = env.bool("MARKETPLACE_CART_ENABLED", default=False)
MARKETPLACE_CHECKOUT_ENABLED = env.bool("MARKETPLACE_CHECKOUT_ENABLED", default=False)
MARKETPLACE_ORDERS_ENABLED = env.bool("MARKETPLACE_ORDERS_ENABLED", default=False)
MARKETPLACE_REVIEWS_ENABLED = env.bool("MARKETPLACE_REVIEWS_ENABLED", default=False)
MARKETPLACE_REVIEW_MODERATION_ENABLED = env.bool("MARKETPLACE_REVIEW_MODERATION_ENABLED", default=False)
MARKETPLACE_REVIEW_WINDOW_DAYS = env.int("MARKETPLACE_REVIEW_WINDOW_DAYS", default=0)
MARKETPLACE_REVIEW_REPEAT_PURCHASES = env.bool("MARKETPLACE_REVIEW_REPEAT_PURCHASES", default=False)
MARKETPLACE_REPLY_MAX_LENGTH = env.int("MARKETPLACE_REPLY_MAX_LENGTH", default=2000)
VENDOR_ANALYTICS_MAX_DAYS = env.int("VENDOR_ANALYTICS_MAX_DAYS", default=366)
MARKETPLACE_PAYMENTS_ENABLED = env.bool("MARKETPLACE_PAYMENTS_ENABLED", default=False)
MARKETPLACE_SHIPPING_ENABLED = env.bool("MARKETPLACE_SHIPPING_ENABLED", default=False)
MARKETPLACE_FULFILLMENT_ENABLED = env.bool("MARKETPLACE_FULFILLMENT_ENABLED", default=False)
MARKETPLACE_PROMOTIONS_ENABLED = env.bool("MARKETPLACE_PROMOTIONS_ENABLED", default=False)
MARKETPLACE_GST_ENABLED = env.bool("MARKETPLACE_GST_ENABLED", default=False)
MARKETPLACE_RETURNS_ENABLED = env.bool("MARKETPLACE_RETURNS_ENABLED", default=False)
MARKETPLACE_INVOICES_ENABLED = env.bool("MARKETPLACE_INVOICES_ENABLED", default=False)
# Empty = fail closed. Supported conservative value: "single_eligible_only".
MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY = env("MARKETPLACE_WAREHOUSE_ALLOCATION_POLICY", default="").strip().lower()
VENDOR_KMS_PROVIDER = env("VENDOR_KMS_PROVIDER", default="").strip().lower()
VENDOR_KMS_DEV_KEYS = env("VENDOR_KMS_DEV_KEYS", default="")
VENDOR_KMS_ACTIVE_VERSION = env.int("VENDOR_KMS_ACTIVE_VERSION", default=1)

# Separate keyed HMAC-SHA256 blind-index keys (must never reuse KEKs).
VENDOR_LOOKUP_PAN_KEYS = env("VENDOR_LOOKUP_PAN_KEYS", default="")
VENDOR_LOOKUP_PAN_ACTIVE_VERSION = env.int("VENDOR_LOOKUP_PAN_ACTIVE_VERSION", default=1)
VENDOR_LOOKUP_BANK_KEYS = env("VENDOR_LOOKUP_BANK_KEYS", default="")
VENDOR_LOOKUP_BANK_ACTIVE_VERSION = env.int("VENDOR_LOOKUP_BANK_ACTIVE_VERSION", default=1)

# Private document storage (strictly outside public MEDIA_ROOT).
PRIVATE_STORAGE_BACKEND = env("PRIVATE_STORAGE_BACKEND", default="").strip().lower()
PRIVATE_STORAGE_ROOT = env("PRIVATE_STORAGE_ROOT", default="")
PRIVATE_UPLOAD_MAX_BYTES = env.int("PRIVATE_UPLOAD_MAX_BYTES", default=10 * 1024 * 1024)
PRIVATE_UPLOAD_ALLOWED_TYPES = tuple(
    item.strip().lower()
    for item in env.list(
        "PRIVATE_UPLOAD_ALLOWED_TYPES",
        default=["application/pdf", "image/jpeg", "image/png"],
    )
    if item.strip()
)

# Malware scanning (fail-closed: disabled scanner always returns UNSCANNED).
AV_SCANNER_ENABLED = env.bool("AV_SCANNER_ENABLED", default=False)
AV_SCANNER_BACKEND = env("AV_SCANNER_BACKEND", default="disabled").strip().lower()

# Shared media pipeline settings (SPA-12F — policy-neutral, fail-closed defaults).
# Unresolved SPA-12A policies (M01-M08) remain unset/0 by default; never hardcoded.
MEDIA_STORAGE_BACKEND = env("MEDIA_STORAGE_BACKEND", default="").strip().lower()
PUBLIC_MEDIA_STORAGE_ROOT = env("PUBLIC_MEDIA_STORAGE_ROOT", default="")
MEDIA_DIRECT_PUBLIC_DELIVERY_ENABLED = env.bool("MEDIA_DIRECT_PUBLIC_DELIVERY_ENABLED", default=False)
MEDIA_ALLOWED_IMAGE_TYPES = tuple(
    item.strip().lower()
    for item in env.list("MEDIA_ALLOWED_IMAGE_TYPES", default=[])
    if item.strip()
)
MEDIA_SCAN_TIMEOUT_SECONDS = env.int("MEDIA_SCAN_TIMEOUT_SECONDS", default=0)
MEDIA_JPEG_QUALITY = env.int("MEDIA_JPEG_QUALITY", default=90)
MEDIA_PROFILE_PICTURE_MAX_BYTES = env.int("MEDIA_PROFILE_PICTURE_MAX_BYTES", default=0)
MEDIA_PROFILE_PICTURE_MAX_WIDTH = env.int("MEDIA_PROFILE_PICTURE_MAX_WIDTH", default=0)
MEDIA_PROFILE_PICTURE_MAX_HEIGHT = env.int("MEDIA_PROFILE_PICTURE_MAX_HEIGHT", default=0)
MEDIA_PROFILE_PICTURE_MAX_PIXELS = env.int("MEDIA_PROFILE_PICTURE_MAX_PIXELS", default=0)
MEDIA_STORE_LOGO_MAX_BYTES = env.int("MEDIA_STORE_LOGO_MAX_BYTES", default=0)
MEDIA_STORE_LOGO_MAX_WIDTH = env.int("MEDIA_STORE_LOGO_MAX_WIDTH", default=0)
MEDIA_STORE_LOGO_MAX_HEIGHT = env.int("MEDIA_STORE_LOGO_MAX_HEIGHT", default=0)
MEDIA_STORE_LOGO_MAX_PIXELS = env.int("MEDIA_STORE_LOGO_MAX_PIXELS", default=0)
MEDIA_STORE_BANNER_MAX_BYTES = env.int("MEDIA_STORE_BANNER_MAX_BYTES", default=0)
MEDIA_STORE_BANNER_MAX_WIDTH = env.int("MEDIA_STORE_BANNER_MAX_WIDTH", default=0)
MEDIA_STORE_BANNER_MAX_HEIGHT = env.int("MEDIA_STORE_BANNER_MAX_HEIGHT", default=0)
MEDIA_STORE_BANNER_MAX_PIXELS = env.int("MEDIA_STORE_BANNER_MAX_PIXELS", default=0)
# SPA-12G policy-neutral settings (M02/M03/M04/M11 remain unresolved; fail closed by default).
MEDIA_REVIEW_IMAGE_MAX_BYTES = env.int("MEDIA_REVIEW_IMAGE_MAX_BYTES", default=0)
MEDIA_REVIEW_IMAGE_MAX_WIDTH = env.int("MEDIA_REVIEW_IMAGE_MAX_WIDTH", default=0)
MEDIA_REVIEW_IMAGE_MAX_HEIGHT = env.int("MEDIA_REVIEW_IMAGE_MAX_HEIGHT", default=0)
MEDIA_REVIEW_IMAGE_MAX_PIXELS = env.int("MEDIA_REVIEW_IMAGE_MAX_PIXELS", default=0)
MEDIA_REVIEW_MAX_IMAGES_PER_REVIEW = env.int("MEDIA_REVIEW_MAX_IMAGES_PER_REVIEW", default=0)
MEDIA_WAREHOUSE_DOCUMENTS_POLICY_APPROVED = env.bool("MEDIA_WAREHOUSE_DOCUMENTS_POLICY_APPROVED", default=False)

if VENDOR_CRYPTO_ENABLED:
    from core.security.config import validate_vendor_security_settings

    class _VendorSecuritySettingsView:
        pass

    _vs = _VendorSecuritySettingsView()
    _vs.APP_ENV = APP_ENV
    _vs.MEDIA_ROOT = MEDIA_ROOT
    _vs.VENDOR_CRYPTO_ENABLED = VENDOR_CRYPTO_ENABLED
    _vs.VENDOR_KMS_PROVIDER = VENDOR_KMS_PROVIDER
    _vs.VENDOR_KMS_DEV_KEYS = VENDOR_KMS_DEV_KEYS
    _vs.VENDOR_KMS_ACTIVE_VERSION = VENDOR_KMS_ACTIVE_VERSION
    _vs.VENDOR_LOOKUP_PAN_KEYS = VENDOR_LOOKUP_PAN_KEYS
    _vs.VENDOR_LOOKUP_PAN_ACTIVE_VERSION = VENDOR_LOOKUP_PAN_ACTIVE_VERSION
    _vs.VENDOR_LOOKUP_BANK_KEYS = VENDOR_LOOKUP_BANK_KEYS
    _vs.VENDOR_LOOKUP_BANK_ACTIVE_VERSION = VENDOR_LOOKUP_BANK_ACTIVE_VERSION
    _vs.PRIVATE_STORAGE_BACKEND = PRIVATE_STORAGE_BACKEND
    _vs.PRIVATE_STORAGE_ROOT = PRIVATE_STORAGE_ROOT
    _vs.AV_SCANNER_ENABLED = AV_SCANNER_ENABLED
    _vs.AV_SCANNER_BACKEND = AV_SCANNER_BACKEND
    validate_vendor_security_settings(_vs)
    del _vs, _VendorSecuritySettingsView

# Configure account aliases and secrets in approved deployment settings.
SHIPROCKET_TRACKING_ENABLED = env.bool("SHIPROCKET_TRACKING_ENABLED", default=False)
SHIPROCKET_ACCOUNTS = {}

# External notifications require explicit deployment approval and provider settings.
COM_NOTIFICATION_DELIVERY_ENABLED = False
COM_NOTIFICATION_PROVIDERS = {}
COM_PHONE_OTP_CHANNEL = None

# Gift Cards (FE-1F) — all execution gates default False pending legal, GST, and finance sign-off.
GIFT_CARDS_ENABLED = env.bool("GIFT_CARDS_ENABLED", default=False)
GIFT_CARD_LIVE_PURCHASE_ENABLED = env.bool("GIFT_CARD_LIVE_PURCHASE_ENABLED", default=False)
GIFT_CARD_LIVE_REDEMPTION_ENABLED = env.bool("GIFT_CARD_LIVE_REDEMPTION_ENABLED", default=False)
GIFT_CARD_LOOKUP_KEYS = env("GIFT_CARD_LOOKUP_KEYS", default="")
GIFT_CARD_LOOKUP_ACTIVE_VERSION = env.int("GIFT_CARD_LOOKUP_ACTIVE_VERSION", default=1)
