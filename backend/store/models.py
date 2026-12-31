import uuid
import zoneinfo
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import models, transaction


# Global Storefront Identity & Contact Settings
class StoreProfile(models.Model):
    """
    Store Profile for MindManthan White-Label E-Commerce.
    Represents the public business identity, branding, and contact details
    of this independent installation.
    """

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Unique identifier for the store profile."
    )

    name = models.CharField(
        max_length=150,
        default="My Store",
        help_text="Public brand name of the store."
    )

    slug = models.SlugField(
        max_length=150,
        blank=True,
        help_text="URL-friendly brand slug."
    )

    description = models.TextField(
        blank=True,
        help_text="Short store tagline or business summary."
    )

    logo = models.ImageField(
        upload_to="store/logos/",
        blank=True,
        null=True,
        help_text="Primary store logo."
    )

    favicon = models.ImageField(
        upload_to="store/favicons/",
        blank=True,
        null=True,
        help_text="Store favicon (browser tab icon)."
    )

    contact_email = models.EmailField(
        blank=True,
        help_text="Public customer support email address."
    )

    contact_phone = models.CharField(
        max_length=20,
        blank=True,
        help_text="Customer support phone number."
    )

    address = models.TextField(
        blank=True,
        help_text="Physical or registered business address."
    )

    website_url = models.URLField(
        blank=True,
        help_text="Public storefront URL."
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Store Profile"
        verbose_name_plural = "Store Profile"

    def __str__(self):
        return self.name

    # Model Validation
    def clean(self):
        super().clean()
        # Enforce singleton pattern: Only one StoreProfile per installation
        existing = StoreProfile.objects.exclude(pk=self.pk)
        if existing.exists():
            raise ValidationError("Only one StoreProfile instance is allowed per installation.")

    # Save Enforcement
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        """
        Retrieves the single active StoreProfile or creates a default one.
        """
        instance = cls.objects.first()
        if not instance:
            instance = cls.objects.create(name="My Store")
        return instance


# Validate Timezone
def validate_timezone(value):
    """Validates that the provided timezone string is a recognized IANA timezone."""
    if value not in zoneinfo.available_timezones():
        raise ValidationError(f"'{value}' is not a valid IANA timezone.")


# Store Currency, Tax & Delivery Configuration
class StoreConfig(models.Model):
    """
    Store Business Configuration.
    Controls regional settings, theme, dynamic vendor modes, and feature modules.
    Only one active configuration exists per client installation.
    """

    class VendorMode(models.TextChoices):
        SINGLE_VENDOR = "single_vendor", "Single-Vendor"
        MULTI_VENDOR = "multi_vendor", "Multi-Vendor"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Unique identifier for store configuration."
    )

    currency = models.CharField(
        max_length=3,
        default="INR",
        help_text="Three-letter ISO 4217 currency code (e.g. INR, USD, EUR, GBP)."
    )

    timezone = models.CharField(
        max_length=50,
        default="Asia/Kolkata",
        validators=[validate_timezone],
        help_text="IANA timezone identifier (e.g. Asia/Kolkata, UTC, America/New_York)."
    )

    theme = models.JSONField(
        default=dict,
        blank=True,
        help_text="UI branding theme settings (primary_color, secondary_color, fonts, etc.)."
    )

    vendor_mode = models.CharField(
        max_length=20,
        choices=VendorMode.choices,
        default=VendorMode.SINGLE_VENDOR,
        db_index=True,
        help_text="Operational commerce mode: single-vendor or multi-vendor marketplace."
    )

    enabled_modules = models.JSONField(
        default=list,
        blank=True,
        help_text="List of dynamically enabled feature modules (e.g. ['catalog', 'promotions', 'reviews'])."
    )

    tax_configuration = models.JSONField(
        default=dict,
        blank=True,
        help_text="Tax configuration (prices_include_tax, tax_id, default_rate, etc.)."
    )

    delivery_configuration = models.JSONField(
        default=dict,
        blank=True,
        help_text="Delivery configuration (free_shipping_threshold, cod_enabled, default_carrier, etc.)."
    )

    is_maintenance_mode = models.BooleanField(
        default=False,
        help_text="When enabled, storefront displays a maintenance message to customers."
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Store Configuration"
        verbose_name_plural = "Store Configuration"

    def __str__(self):
        return f"Store Config ({self.currency}, {self.vendor_mode})"

    @property
    def is_multi_vendor(self) -> bool:
        """Convenience helper to check if multi-vendor marketplace mode is active."""
        return self.vendor_mode == self.VendorMode.MULTI_VENDOR

    # Model Validation
    def clean(self):
        super().clean()
        # Enforce singleton pattern: Only one StoreConfig per installation
        existing = StoreConfig.objects.exclude(pk=self.pk)
        if existing.exists():
            raise ValidationError("Only one StoreConfig instance is allowed per installation.")

        # Currency code validation (ISO 4217 3-letter)
        if self.currency:
            self.currency = self.currency.strip().upper()
            if not self.currency.isalpha() or len(self.currency) != 3:
                raise ValidationError({"currency": "Currency must be a valid 3-letter ISO code (e.g., INR, USD)."})

        if apps.is_installed("catalog"):
            from catalog.pricing import (
                parse_store_pricing_settings,
                validate_active_prices_for_tax_or_store_change,
            )

            parsed_settings = parse_store_pricing_settings(
                self.currency, self.tax_configuration
            )
            validate_active_prices_for_tax_or_store_change(
                store_settings=parsed_settings, lock=False
            )

    # Save Enforcement
    def save(self, *args, **kwargs):
        with transaction.atomic():
            if apps.is_installed("catalog"):
                from catalog.models import ProductPrice, VendorOfferBulkPriceTier, VendorOfferPrice
                from catalog.pricing import acquire_store_config_lock

                acquire_store_config_lock(exclusive=True)
                StoreConfig.objects.select_for_update().order_by("id").first()
                list(
                    ProductPrice.objects.select_for_update(of=("self",))
                    .filter(is_active=True)
                    .order_by("pk")
                    .values_list("pk", flat=True)
                )
                list(
                    VendorOfferPrice.objects.select_for_update(of=("self",))
                    .filter(is_active=True)
                    .order_by("pk")
                    .values_list("pk", flat=True)
                )
                list(
                    VendorOfferBulkPriceTier.objects.select_for_update(of=("self",))
                    .filter(offer_price__is_active=True, is_active=True)
                    .order_by("pk")
                    .values_list("pk", flat=True)
                )
            else:
                StoreConfig.objects.select_for_update().order_by("id").first()
            self.full_clean()
            super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        """
        Retrieves the single active StoreConfig or creates a default one safely.
        """
        instance = cls.objects.first()
        if instance is not None:
            return instance
        with transaction.atomic():
            if apps.is_installed("catalog"):
                from catalog.pricing import acquire_store_config_lock

                acquire_store_config_lock(exclusive=True)
            instance = cls.objects.first()
            if instance is not None:
                return instance
            return cls.objects.create(
                currency="INR",
                timezone="Asia/Kolkata",
                vendor_mode=cls.VendorMode.SINGLE_VENDOR,
            )
