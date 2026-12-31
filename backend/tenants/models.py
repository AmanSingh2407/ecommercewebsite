import uuid

from django.db import models


# Tenant Administration Record
class Tenant(models.Model):

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        INACTIVE = "inactive", "Inactive"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )

    name = models.CharField(max_length=150)

    slug = models.SlugField(unique=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


# Domain
class Domain(models.Model):

    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name="domains"
    )

    domain = models.CharField(
        max_length=255,
        unique=True
    )

    is_primary = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)

    def __str__(self):
        return self.domain


# Store Settings
class StoreSettings(models.Model):

    tenant = models.OneToOneField(
        Tenant,
        on_delete=models.CASCADE,
        related_name="settings"
    )

    logo = models.ImageField(
        upload_to="store_logos/",
        blank=True,
        null=True
    )

    currency = models.CharField(
        max_length=10,
        default="INR"
    )

    theme = models.JSONField(default=dict)
    enabled_modules = models.JSONField(default=list)

    def __str__(self):
        return f"{self.tenant.name} Settings"


TENANT_STATUS_CHOICES = Tenant.Status.choices
