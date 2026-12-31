from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower, Now, Trim

from core.models import BaseModel
from vendors.models import ProtectedQuerySet, SensitiveSchemaOnly


COUNTRY_ISO2_PATTERN = r"^[A-Z]{2}$"


# Warehouse State
class WarehouseState(models.TextChoices):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    REJECTED = "REJECTED"


# Vendor Warehouse Entity (Encrypted Contact/Address Columns)
class Warehouse(SensitiveSchemaOnly, BaseModel):
    """Seller fulfillment/return site.

    courier_location_ref holds at most one optional opaque provider reference.
    When multi-provider courier integrations are introduced, move provider
    mappings to a dedicated WarehouseCourierMapping(warehouse, provider_code,
    location_ref) table instead of adding per-provider columns here.

    Note: The country CHECK constraint verifies two uppercase ASCII letters
    only; actual ISO 3166-1 alpha-2 membership must be validated in the
    application/service layer.
    """

    created_at = models.DateTimeField(auto_now_add=True, db_default=Now())
    updated_at = models.DateTimeField(auto_now=True, db_default=Now())
    vendor = models.ForeignKey(
        "vendors.Vendor", models.PROTECT, related_name="warehouses", db_index=False,
    )
    label = models.CharField(max_length=80)
    contact_name = models.BinaryField()
    contact_phone = models.BinaryField()
    address_line1 = models.BinaryField()
    address_line2 = models.BinaryField(null=True, blank=True)
    city = models.CharField(max_length=100)
    region = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=16)
    country = models.CharField(
        max_length=2,
        validators=[RegexValidator(r"\A[A-Z]{2}\Z", "Use a two-letter uppercase ASCII country code.")],
    )
    courier_location_ref = models.CharField(max_length=150, null=True, blank=True)
    pickup = models.BooleanField(default=False)
    returns = models.BooleanField(default=False)
    default_pickup = models.BooleanField(default=False)
    default_return = models.BooleanField(default=False)
    state = models.CharField(max_length=10, choices=WarehouseState, default=WarehouseState.PENDING)

    objects = ProtectedQuerySet.as_manager()

    class Meta:
        base_manager_name = "objects"
        constraints = [
            models.UniqueConstraint(
                fields=["vendor"], condition=Q(default_pickup=True), name="warehouse_default_pickup",
            ),
            models.UniqueConstraint(
                fields=["vendor"], condition=Q(default_return=True), name="warehouse_default_return",
            ),
            models.UniqueConstraint(
                "vendor",
                Lower(Trim(F("label"))),
                condition=Q(state=WarehouseState.ACTIVE),
                name="warehouse_active_label_unique",
                violation_error_message="Duplicate warehouse name.",
            ),
            models.CheckConstraint(condition=Q(state__in=WarehouseState.values), name="warehouse_state"),
            models.CheckConstraint(condition=Q(pickup=True) | Q(returns=True), name="warehouse_purpose"),
            models.CheckConstraint(
                condition=Q(default_pickup=False) | Q(pickup=True, state=WarehouseState.ACTIVE),
                name="warehouse_pickup_active",
            ),
            models.CheckConstraint(
                condition=Q(default_return=False) | Q(returns=True, state=WarehouseState.ACTIVE),
                name="warehouse_return_active",
            ),
            models.CheckConstraint(
                condition=Q(country__regex=COUNTRY_ISO2_PATTERN),
                name="warehouse_country_iso2",
            ),
            models.CheckConstraint(
                condition=Q(label__regex=r"\S"),
                name="warehouse_label_nonblank",
            ),
        ]
        indexes = [models.Index(fields=["vendor", "state"], name="warehouse_vendor_state")]

    # Model Validation
    def clean(self):
        if self.label is None or not str(self.label).strip():
            raise ValidationError({"label": "Blank values are not allowed."})
        if self.country is None or not isinstance(self.country, str) or len(self.country) != 2 or not (
            self.country.isascii() and self.country.isalpha() and self.country.isupper()
        ):
            raise ValidationError({"country": "Use a two-letter uppercase ASCII country code."})
        if not self.pickup and not self.returns:
            raise ValidationError("A warehouse needs at least one purpose.")
        if self.default_pickup and (not self.pickup or self.state != WarehouseState.ACTIVE):
            raise ValidationError("Default pickup requires an active pickup site.")
        if self.default_return and (not self.returns or self.state != WarehouseState.ACTIVE):
            raise ValidationError("Default returns require an active return site.")
        if self.state == WarehouseState.ACTIVE and self.vendor_id:
            normalized = self.label.strip().lower()
            conflict = (
                Warehouse.objects.annotate(_norm_label=Lower(Trim(F("label"))))
                .filter(vendor_id=self.vendor_id, state=WarehouseState.ACTIVE, _norm_label=normalized)
                .exclude(pk=self.pk)
                .exists()
            )
            if conflict:
                raise ValidationError({"label": "Duplicate warehouse name."})
        if not self._state.adding:
            previous = Warehouse.objects.get(pk=self.pk)
            if previous.vendor_id != self.vendor_id:
                raise ValidationError("Warehouse ownership cannot change.")
            if previous.state != WarehouseState.PENDING:
                address = ("address_line1", "address_line2", "city", "region", "postal_code", "country")
                if any(getattr(previous, key) != getattr(self, key) for key in address):
                    raise ValidationError("Replace verified sites rather than changing their address.")
