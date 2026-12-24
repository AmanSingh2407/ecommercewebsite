"""Submitted orders and purchase-time snapshots. Checkout itself is stateless."""

from decimal import Decimal
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Greatest, Round
from django.utils import timezone

from catalog.models import validate_iso_4217_currency
from core.models import BaseModel


def generate_order_number():
    return f"ORD-{uuid4().hex.upper()}"


def _money(**kwargs):
    return models.DecimalField(max_digits=18, decimal_places=2, **kwargs)


class OrderStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    CONFIRMED = "CONFIRMED", "Confirmed"
    PROCESSING = "PROCESSING", "Processing"
    PACKED = "PACKED", "Packed"
    SHIPPED = "SHIPPED", "Shipped"
    DELIVERED = "DELIVERED", "Delivered"
    CANCELLED = "CANCELLED", "Cancelled"
    EXPIRED = "EXPIRED", "Expired"


class PaymentStatus(models.TextChoices):
    UNPAID = "UNPAID", "Unpaid"
    PENDING = "PENDING", "Pending"
    PAID = "PAID", "Paid"
    FAILED = "FAILED", "Failed"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED", "Partially refunded"
    REFUNDED = "REFUNDED", "Refunded"


class PaymentMethod(models.TextChoices):
    COD = "COD", "Cash on delivery"
    ONLINE = "ONLINE", "Online"


# Order identity, lifecycle and financial snapshot

class Order(BaseModel):
    Status = OrderStatus
    PaymentStatus = PaymentStatus
    PaymentMethod = PaymentMethod

    order_number = models.CharField(
        max_length=50, unique=True, default=generate_order_number, editable=False,
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders", db_index=False,
    )
    customer_email = models.EmailField()
    idempotency_key = models.CharField(max_length=128)
    request_fingerprint = models.CharField(
        max_length=64, validators=[RegexValidator(r"\A[0-9a-fA-F]{64}\Z", "Expected a SHA-256 hex digest.")],
    )
    customer_note = models.TextField(blank=True)

    status = models.CharField(max_length=32, choices=Status.choices, default=Status.PENDING)
    payment_status = models.CharField(
        max_length=32, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID,
    )
    payment_method = models.CharField(max_length=32, choices=PaymentMethod.choices)
    placed_at = models.DateTimeField(default=timezone.now)
    payment_expires_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True)

    # Merchandise and delivery charges are net of discounts and exclude their taxes.
    # Savings against MRP and shipping discounts are informational, never deducted twice.
    currency = models.CharField(max_length=3)
    mrp_total = _money()
    subtotal = _money()
    discount_total = _money(default=0)
    tax_total = _money(default=0)
    shipping_charge = _money(default=0)
    shipping_discount = _money(default=0)
    shipping_tax = _money(default=0)
    cod_fee = _money(default=0)
    cod_tax = _money(default=0)
    grand_total = _money()

    shipping_method = models.ForeignKey(
        "shipping.ShippingMethod", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="orders",
    )
    shipping_method_code = models.CharField(max_length=64)
    shipping_method_name = models.CharField(max_length=120)
    carrier_name = models.CharField(max_length=100, blank=True)
    estimated_min_days = models.PositiveIntegerField()
    estimated_max_days = models.PositiveIntegerField()
    shipping_snapshot = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-placed_at", "-id"]
        indexes = [
            models.Index(fields=["customer", "-placed_at"], name="ord_customer_placed_idx"),
            models.Index(fields=["status", "-placed_at"], name="ord_status_placed_idx"),
            models.Index(fields=["payment_status", "-placed_at"], name="ord_payment_placed_idx"),
            models.Index(fields=["status", "payment_expires_at"], name="ord_status_expiry_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["customer", "idempotency_key"], name="ord_customer_key_uniq"),
            models.CheckConstraint(
                condition=~Q(idempotency_key="") & ~Q(order_number="") & ~Q(request_fingerprint=""),
                name="ord_identity_present",
            ),
            models.CheckConstraint(
                condition=Q(status__in=OrderStatus.values, payment_status__in=PaymentStatus.values,
                            payment_method__in=PaymentMethod.values),
                name="ord_valid_states",
            ),
            models.CheckConstraint(condition=Q(currency__regex=r"^[A-Z]{3}$"), name="ord_currency_format"),
            models.CheckConstraint(
                condition=Q(estimated_max_days__gte=F("estimated_min_days")), name="ord_delivery_days",
            ),
            models.CheckConstraint(
                condition=Q(mrp_total__gte=0, subtotal__gte=0, discount_total__gte=0, tax_total__gte=0,
                            shipping_charge__gte=0, shipping_discount__gte=0, shipping_tax__gte=0,
                            cod_fee__gte=0, cod_tax__gte=0, grand_total__gte=0),
                name="ord_nonnegative_amounts",
            ),
            models.CheckConstraint(
                condition=Q(grand_total=Round(
                    F("subtotal") + F("tax_total") + F("shipping_charge") + F("shipping_tax")
                    + F("cod_fee") + F("cod_tax"), 2,
                )),
                name="ord_grand_total_balanced",
            ),
            models.CheckConstraint(
                condition=Q(discount_total=Greatest(
                    Round(F("mrp_total") - F("subtotal") - F("tax_total"), 2), Decimal("0.00"),
                )),
                name="ord_savings_balanced",
            ),
        ]

    # Only lifecycle fields can change after placement, even on a full model save.
    _mutable_fields = {
        "status", "payment_status", "payment_expires_at", "confirmed_at", "cancelled_at",
        "delivered_at", "cancellation_reason", "updated_at",
    }

    def clean(self):
        super().clean()
        if not isinstance(self.shipping_snapshot, dict):
            raise ValidationError({"shipping_snapshot": "Expected a JSON object."})
        if self._state.adding:
            self.idempotency_key = (self.idempotency_key or "").strip()
            if not self.idempotency_key:
                raise ValidationError({"idempotency_key": "A submission key is required."})
            try:
                self.currency = validate_iso_4217_currency(self.currency)
            except ValidationError as exc:
                raise ValidationError({"currency": exc.messages}) from exc
        else:
            fields = [f.attname for f in self._meta.concrete_fields if f.name not in self._mutable_fields]
            stored = type(self).objects.values(*fields).get(pk=self.pk)
            changed = [key for key in fields if stored[key] != getattr(self, key)]
            if changed:
                raise ValidationError({key: "Placed order values are immutable." for key in changed})

    def _save_payment_status(self):
        """Payment service only, with the order and its evidence locked."""
        self.full_clean()
        super().save(update_fields={"payment_status", "updated_at"})

    def save(self, **kwargs):
        self.full_clean()
        if self._state.adding:
            expected = PaymentStatus.UNPAID if self.payment_method == PaymentMethod.COD else PaymentStatus.PENDING
            if self.payment_status != expected:
                raise ValidationError("New orders cannot be settled.")
        else:
            fields = kwargs.get("update_fields")
            if fields is None:
                fields = self._mutable_fields - {"payment_status"}
            if ("payment_status" in fields or
                    not type(self).objects.filter(pk=self.pk, payment_status=self.payment_status).exists()):
                raise ValidationError("Use the payment service to change financial status.")
            fields = set(fields)
            if not fields:
                return
            if not fields.issubset(self._mutable_fields):
                raise ValidationError("Only order lifecycle fields can be updated.")
            kwargs["update_fields"] = set(fields) | {"updated_at"}
        super().save(**kwargs)

    def delete(self, **kwargs):
        raise ValidationError("Cancel an order instead of deleting it.")

    def __str__(self):
        return self.order_number


# Order lines, addresses and history are insert-only through model saves.

class _ImmutableSnapshot:
    def save(self, **kwargs):
        if not self._state.adding:
            raise ValidationError("Order snapshots and history cannot be edited.")
        self.full_clean()
        super().save(**kwargs)

    def delete(self, **kwargs):
        raise ValidationError("Order snapshots and history cannot be deleted.")


class OrderItem(_ImmutableSnapshot, BaseModel):
    """All amounts use the parent order currency. Live catalog links are optional after purchase."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        "catalog.Product", on_delete=models.SET_NULL, related_name="order_items", null=True,
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant", on_delete=models.SET_NULL, related_name="order_items",
        null=True, blank=True,
    )
    stock_reservation = models.OneToOneField(
        "inventory.StockReservation", on_delete=models.PROTECT, related_name="order_item",
        null=True, blank=True,
    )
    quantity = models.PositiveIntegerField()
    product_name = models.CharField(max_length=255)
    product_sku = models.CharField(max_length=100)
    variant_sku = models.CharField(max_length=100, blank=True)
    variant_attributes = models.JSONField(default=dict, blank=True)
    product_image = models.CharField(max_length=500, blank=True)
    brand_name = models.CharField(max_length=255, blank=True)

    # Preserve the original Catalog pricing inputs and Cart rounding per unit.
    unit_mrp = _money()
    unit_selling_price = _money()
    unit_base_price = _money()
    unit_tax_amount = _money(default=0)
    tax_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tax_rate_code = models.CharField(max_length=60, blank=True)
    hsn_sac_code = models.CharField(max_length=20, blank=True)
    is_tax_inclusive = models.BooleanField()
    line_subtotal = _money()
    line_discount = _money(default=0)
    line_tax = _money(default=0)
    line_total = _money()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=1), name="ord_item_positive_qty"),
            models.CheckConstraint(
                condition=Q(tax_percentage__range=(0, 100)), name="ord_item_tax_range",
            ),
            models.CheckConstraint(
                condition=Q(unit_mrp__gte=0, unit_selling_price__gte=0, unit_base_price__gte=0,
                            unit_tax_amount__gte=0, line_subtotal__gte=0, line_discount__gte=0,
                            line_tax__gte=0, line_total__gte=0),
                name="ord_item_nonnegative_amounts",
            ),
            models.CheckConstraint(
                condition=Q(line_subtotal=Round(F("unit_base_price") * F("quantity"), 2),
                            line_tax=Round(F("unit_tax_amount") * F("quantity"), 2),
                            line_total=Round(F("line_subtotal") + F("line_tax"), 2)),
                name="ord_item_balanced",
            ),
            models.CheckConstraint(
                condition=Q(line_discount=Greatest(
                    Round(F("unit_mrp") * F("quantity") - F("line_total"), 2), Decimal("0.00"),
                )),
                name="ord_item_savings_balanced",
            ),
        ]

    def clean(self):
        super().clean()
        if not isinstance(self.variant_attributes, dict):
            raise ValidationError({"variant_attributes": "Expected a JSON object."})
        if self.variant_id:
            if not self.variant_sku:
                raise ValidationError({"variant_sku": "Snapshot the selected variant SKU."})
            variant_model = self._meta.get_field("variant").related_model
            if not variant_model.objects.filter(pk=self.variant_id, product_id=self.product_id).exists():
                raise ValidationError({"variant": "The variant must belong to the selected product."})
        if self.stock_reservation_id and isinstance(self.quantity, int):
            reservation_model = self._meta.get_field("stock_reservation").related_model
            if not reservation_model.objects.filter(
                pk=self.stock_reservation_id, quantity=self.quantity,
                inventory__product_id=self.product_id, inventory__variant_id=self.variant_id,
            ).exists():
                raise ValidationError({"stock_reservation": "Reservation target or quantity differs."})

    def __str__(self):
        return f"{self.variant_sku or self.product_sku} ? {self.quantity}"


# Delivery and billing snapshots

class OrderAddress(_ImmutableSnapshot, BaseModel):
    """An absent billing row means the shipping snapshot also serves as billing."""

    class AddressType(models.TextChoices):
        SHIPPING = "SHIPPING", "Shipping"
        BILLING = "BILLING", "Billing"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="addresses", db_index=False)
    address_type = models.CharField(max_length=16, choices=AddressType.choices)
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=16)
    address_line_1 = models.CharField(max_length=255)
    address_line_2 = models.CharField(max_length=255, blank=True)
    landmark = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=20)
    country = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["order", "address_type"], name="ord_address_type_uniq"),
            models.CheckConstraint(
                condition=Q(address_type__in=["SHIPPING", "BILLING"]), name="ord_address_type_valid",
            ),
        ]


# Append-only lifecycle events

class OrderStatusHistory(_ImmutableSnapshot, BaseModel):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="status_history", db_index=False)
    previous_status = models.CharField(max_length=32, choices=OrderStatus.choices, null=True, blank=True)
    new_status = models.CharField(max_length=32, choices=OrderStatus.choices)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="order_status_changes",
    )
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["order", "created_at"], name="ord_history_timeline_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(new_status__in=OrderStatus.values) & (
                    Q(previous_status__isnull=True)
                    | (Q(previous_status__in=OrderStatus.values) & ~Q(previous_status=F("new_status")))
                ),
                name="ord_history_valid_change",
            ),
            models.UniqueConstraint(
                fields=["order"], condition=Q(previous_status__isnull=True), name="ord_history_one_initial",
            ),
        ]
