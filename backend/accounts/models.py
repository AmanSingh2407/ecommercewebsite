from django.db import models, transaction
from django.db.models import Q
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.utils import timezone

# USER MANAGER
# Custom Email-Based User Manager
class UserManager(BaseUserManager):

    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):

        if not email:
            raise ValueError("Email address is required.")

        email = self.normalize_email(email).strip().lower()

        if not password:
            raise ValueError("Password is required.")

        user = self.model(
            email=email,
            **extra_fields
        )

        user.set_password(password)
        user.save(using=self._db)

        return user

    def create_superuser(self, email, password=None, **extra_fields):

        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("email_verified", True)
        extra_fields.setdefault("status", "active")

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")

        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(
            email=email,
            password=password,
            **extra_fields
        )


# CUSTOM USER MODEL
# Core User Account Entity (db_table: accounts_user)
class User(AbstractUser):

    class AccountStatus(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"
        SUSPENDED = "suspended", "Suspended"
        BLOCKED = "blocked", "Blocked"
        DELETED = "deleted", "Deleted"

    username = None

    email = models.EmailField(
        unique=True,
        db_index=True
    )

    first_name = models.CharField(
        max_length=100
    )

    last_name = models.CharField(
        max_length=100,
        blank=True
    )

    phone = models.CharField(
        max_length=16,
        blank=True
    )

    # Account status
    status = models.CharField(
        max_length=20,
        choices=AccountStatus.choices,
        default=AccountStatus.ACTIVE,
        db_index=True
    )

    # Verification
    email_verified = models.BooleanField(default=False)
    phone_verified = models.BooleanField(default=False)

    # Login security
    failed_login_attempts = models.PositiveSmallIntegerField(
        default=0
    )

    locked_until = models.DateTimeField(
        null=True,
        blank=True
    )

    last_login_ip = models.GenericIPAddressField(
        null=True,
        blank=True
    )

    # Security timestamps
    password_changed_at = models.DateTimeField(
        null=True,
        blank=True
    )

    # Account-scoped personal profile picture (SPA-12F — never vendor storefront media).
    profile_picture_asset = models.ForeignKey(
        "media_assets.MediaAsset",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="profile_picture_users",
    )
    profile_picture_updated_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    last_activity_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        db_table = "accounts_user"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "created_at"],
                name="user_status_created_idx"
            ),
        ]

    def __str__(self):
        return self.email

    @property
    def is_account_locked(self):
        return bool(
            self.locked_until
            and self.locked_until > timezone.now()
        )

    def unlock_account(self):
        self.failed_login_attempts = 0
        self.locked_until = None
        self.save(
            update_fields=[
                "failed_login_attempts",
                "locked_until",
                "updated_at",
            ]
        )


# CUSTOMER ADDRESS MODEL
class Address(models.Model):

    class AddressType(models.TextChoices):
        HOME = "home", "Home"
        WORK = "work", "Work"
        OTHER = "other", "Other"

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="addresses"
    )

    address_type = models.CharField(
        max_length=10,
        choices=AddressType.choices,
        default=AddressType.HOME
    )

    full_name = models.CharField(
        max_length=150
    )

    phone = models.CharField(
        max_length=16
    )

    address_line_1 = models.CharField(
        max_length=255
    )

    address_line_2 = models.CharField(
        max_length=255,
        blank=True
    )

    landmark = models.CharField(
        max_length=255,
        blank=True
    )

    city = models.CharField(
        max_length=100
    )

    state = models.CharField(
        max_length=100
    )

    postal_code = models.CharField(
        max_length=20
    )

    country = models.CharField(
        max_length=100,
        default="India"
    )

    is_default = models.BooleanField(
        default=False
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        db_table = "accounts_address"
        ordering = ["-is_default", "-created_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(is_default=True),
                name="unique_default_address_per_user"
            )
        ]

        indexes = [
            models.Index(
                fields=["user", "-created_at"],
                name="address_user_created_idx"
            )
        ]

    # Save Enforcement
    def save(self, *args, **kwargs):

        with transaction.atomic():

            if self.is_default:
                Address.objects.filter(
                    user=self.user,
                    is_default=True
                ).exclude(
                    pk=self.pk
                ).update(
                    is_default=False
                )

            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.full_name} - {self.city}"


USER_ACCOUNT_STATUS_CHOICES = User.AccountStatus.choices
