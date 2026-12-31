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


# Generate Order Number
def generate_order_number():
    return f"ORD-{uuid4().hex.upper()}"


# Generate Suborder Number
def generate_suborder_number():
    return f"SUB-{uuid4().hex.upper()}"


MARKETPLACE_SHIPPING_METHOD_CODE = "MULTI_FULFILLMENT"
MARKETPLACE_SHIPPING_METHOD_NAME = "Marketplace Fulfillment"


# Order Scope
class OrderScope(models.TextChoices):
    LEGACY = "LEGACY", "Legacy"
    MARKETPLACE = "MARKETPLACE", "Marketplace"


def _money(**kwargs):
    return models.DecimalField(max_digits=18, decimal_places=2, **kwargs)


# Order Status
class OrderStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    CONFIRMED = "CONFIRMED", "Confirmed"
    PROCESSING = "PROCESSING", "Processing"
    PACKED = "PACKED", "Packed"
    SHIPPED = "SHIPPED", "Shipped"
    DELIVERED = "DELIVERED", "Delivered"
    CANCELLED = "CANCELLED", "Cancelled"
    EXPIRED = "EXPIRED", "Expired"


# Payment Status
class PaymentStatus(models.TextChoices):
    UNPAID = "UNPAID", "Unpaid"
    PENDING = "PENDING", "Pending"
    PAID = "PAID", "Paid"
    FAILED = "FAILED", "Failed"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED", "Partially refunded"
    REFUNDED = "REFUNDED", "Refunded"


# Payment Method
class PaymentMethod(models.TextChoices):
    COD = "COD", "Cash on delivery"
    ONLINE = "ONLINE", "Online"


# Order identity, lifecycle and financial snapshot

# Parent Order Snapshot (Legacy or Marketplace)
class Order(BaseModel):
    Scope = OrderScope
    Status = OrderStatus
    PaymentStatus = PaymentStatus
    PaymentMethod = PaymentMethod

    order_scope = models.CharField(
        max_length=16, choices=OrderScope.choices, default=OrderScope.LEGACY,
    )
    checkout_session = models.OneToOneField(
        "checkout.MarketplaceCheckoutSession",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="order",
    )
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
    coupon_discount_total = _money(default=0)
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
            models.Index(fields=["customer", "order_scope", "-placed_at"], name="ord_cust_scope_placed_idx"),
            models.Index(fields=["status", "-placed_at"], name="ord_status_placed_idx"),
            models.Index(fields=["payment_status", "-placed_at"], name="ord_payment_placed_idx"),
            models.Index(fields=["status", "payment_expires_at"], name="ord_status_expiry_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["customer", "idempotency_key"], name="ord_customer_key_uniq"),
            models.CheckConstraint(
                condition=Q(order_scope__in=OrderScope.values),
                name="ord_valid_scope",
            ),
            models.CheckConstraint(
                condition=Q(order_scope="LEGACY", checkout_session__isnull=True)
                | Q(order_scope="MARKETPLACE", checkout_session__isnull=False),
                name="ord_scope_checkout_pair",
            ),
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
                condition=Q(mrp_total__gte=0, subtotal__gte=0, discount_total__gte=0,
                            coupon_discount_total__gte=0, tax_total__gte=0,
                            shipping_charge__gte=0, shipping_discount__gte=0, shipping_tax__gte=0,
                            cod_fee__gte=0, cod_tax__gte=0, grand_total__gte=0),
                name="ord_nonnegative_amounts",
            ),
            models.CheckConstraint(
                condition=Q(grand_total=Round(
                    F("subtotal") + F("tax_total") + F("shipping_charge") + F("shipping_tax")
                    + F("cod_fee") + F("cod_tax") - F("coupon_discount_total"), 2,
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

    # Model Validation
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
            if (self.order_scope == OrderScope.LEGACY) != (self.checkout_session_id is None):
                raise ValidationError({"checkout_session": "checkout_session is required iff order_scope is MARKETPLACE."})
            if self.order_scope == OrderScope.MARKETPLACE and self.checkout_session_id:
                sess_model = self._meta.get_field("checkout_session").related_model
                sess_row = sess_model.objects.filter(pk=self.checkout_session_id).values_list(
                    "customer_id", "currency"
                ).first()
                if sess_row is None:
                    raise ValidationError({"checkout_session": "Checkout session not found."})
                if sess_row[0] != self.customer_id or sess_row[1] != self.currency:
                    raise ValidationError({"checkout_session": "Checkout session customer and currency must match order."})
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

    # Save Enforcement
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

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Cancel an order instead of deleting it.")

    def __str__(self):
        return self.order_number


# Order lines, addresses and history are insert-only through model saves.

# Immutable Snapshot
class _ImmutableSnapshot:
    # Save Enforcement
    def save(self, **kwargs):
        if not self._state.adding:
            raise ValidationError("Order snapshots and history cannot be edited.")
        self.full_clean()
        super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Order snapshots and history cannot be deleted.")


# Vendor & Warehouse Suborder Split
class VendorSubOrder(BaseModel):
    """Per-(order, vendor, warehouse) marketplace fulfillment suborder (MV-1F.11A).

    Maps 1:1 to ``checkout.MarketplaceCheckoutFulfillmentGroup``. No commission,
    settlement, or TCS/TDS fields are added before settlement policy approval.
    """

    Status = OrderStatus

    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="suborders", db_index=False,
    )
    vendor = models.ForeignKey(
        "vendors.Vendor", on_delete=models.PROTECT, related_name="suborders", db_index=False,
    )
    warehouse = models.ForeignKey(
        "warehouses.Warehouse", on_delete=models.PROTECT, related_name="suborders", db_index=False,
    )
    fulfillment_group = models.OneToOneField(
        "checkout.MarketplaceCheckoutFulfillmentGroup",
        on_delete=models.PROTECT,
        related_name="suborder",
    )
    suborder_number = models.CharField(
        max_length=50, unique=True, default=generate_suborder_number, editable=False,
    )
    status = models.CharField(max_length=32, choices=OrderStatus.choices, default=OrderStatus.PENDING)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True)

    currency = models.CharField(max_length=3)
    mrp_total = _money()
    subtotal = _money()
    discount_total = _money(default=0)
    coupon_discount_total = _money(default=0)
    tax_total = _money(default=0)
    shipping_charge = _money(default=0)
    shipping_discount = _money(default=0)
    shipping_tax = _money(default=0)
    cod_fee = _money(default=0)
    cod_tax = _money(default=0)
    grand_total = _money()

    shipping_method = models.ForeignKey(
        "shipping.ShippingMethod", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    shipping_method_code = models.CharField(max_length=64)
    shipping_method_name = models.CharField(max_length=120)
    carrier_name = models.CharField(max_length=100, blank=True)
    estimated_min_days = models.PositiveIntegerField()
    estimated_max_days = models.PositiveIntegerField()

    _mutable_fields = {
        "status", "confirmed_at", "shipped_at", "delivered_at",
        "cancelled_at", "cancellation_reason", "updated_at",
    }

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["vendor", "status", "-created_at"], name="ord_sub_vendor_status_idx"),
            models.Index(fields=["vendor", "warehouse", "status"], name="ord_sub_vendor_wh_idx"),
            models.Index(fields=["order", "status"], name="ord_sub_order_status_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "vendor", "warehouse"], name="ord_sub_uniq_ord_ven_wh",
            ),
            models.CheckConstraint(condition=~Q(suborder_number=""), name="ord_sub_identity_present"),
            models.CheckConstraint(condition=Q(status__in=OrderStatus.values), name="ord_sub_valid_status"),
            models.CheckConstraint(condition=Q(currency__regex=r"^[A-Z]{3}$"), name="ord_sub_currency_format"),
            models.CheckConstraint(
                condition=Q(estimated_max_days__gte=F("estimated_min_days")), name="ord_sub_delivery_days",
            ),
            models.CheckConstraint(
                condition=Q(
                    mrp_total__gte=0, subtotal__gte=0, discount_total__gte=0,
                    coupon_discount_total__gte=0, tax_total__gte=0, shipping_charge__gte=0,
                    shipping_discount__gte=0, shipping_tax__gte=0, cod_fee__gte=0,
                    cod_tax__gte=0, grand_total__gte=0,
                ),
                name="ord_sub_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(grand_total=Round(
                    F("subtotal") + F("tax_total") + F("shipping_charge") + F("shipping_tax")
                    + F("cod_fee") + F("cod_tax") - F("coupon_discount_total"),
                    2,
                )),
                name="ord_sub_grand_total_balanced",
            ),
            models.CheckConstraint(
                condition=Q(discount_total=Greatest(
                    Round(F("mrp_total") - F("subtotal") - F("tax_total"), 2), Decimal("0.00"),
                )),
                name="ord_sub_discount_balanced",
            ),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        if self._state.adding:
            try:
                self.currency = validate_iso_4217_currency(self.currency)
            except ValidationError as exc:
                raise ValidationError({"currency": exc.messages}) from exc
        else:
            fields = [f.attname for f in self._meta.concrete_fields if f.name not in self._mutable_fields]
            stored = type(self).objects.values(*fields).get(pk=self.pk)
            changed = [key for key in fields if stored[key] != getattr(self, key)]
            if changed:
                raise ValidationError({key: "Suborder identity and snapshots are immutable." for key in changed})

    # Save Enforcement
    def save(self, **kwargs):
        self.full_clean()
        if not self._state.adding:
            fields = kwargs.get("update_fields")
            if fields is not None:
                fields = set(fields)
                if not fields.issubset(self._mutable_fields):
                    raise ValidationError("Only suborder lifecycle fields can be updated.")
                kwargs["update_fields"] = fields | {"updated_at"}
        super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Cancel a suborder instead of deleting it.")

    def __str__(self):
        return self.suborder_number


# Vendor Sub Order Status History
class VendorSubOrderStatusHistory(_ImmutableSnapshot, BaseModel):
    """Append-only fulfillment lifecycle history for a VendorSubOrder."""

    suborder = models.ForeignKey(
        VendorSubOrder, on_delete=models.PROTECT, related_name="status_history", db_index=False,
    )
    previous_status = models.CharField(max_length=32, choices=OrderStatus.choices, null=True, blank=True)
    new_status = models.CharField(max_length=32, choices=OrderStatus.choices)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="suborder_status_changes",
    )
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["suborder", "created_at"], name="ord_sub_hist_timeline_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(new_status__in=OrderStatus.values) & (
                    Q(previous_status__isnull=True)
                    | (Q(previous_status__in=OrderStatus.values) & ~Q(previous_status=F("new_status")))
                ),
                name="ord_sub_hist_valid_change",
            ),
            models.UniqueConstraint(
                fields=["suborder"], condition=Q(previous_status__isnull=True), name="ord_sub_hist_one_initial",
            ),
        ]


# Immutable Ordered Line Item Snapshot
class OrderItem(_ImmutableSnapshot, BaseModel):
    """All amounts use the parent order currency. Live catalog links are optional after purchase."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    suborder = models.ForeignKey(
        VendorSubOrder, on_delete=models.PROTECT, related_name="items",
        null=True, blank=True, db_index=False,
    )
    offer = models.ForeignKey(
        "catalog.VendorOffer", on_delete=models.PROTECT, related_name="order_items",
        null=True, blank=True, db_index=False,
    )
    seller_sku = models.CharField(max_length=100, blank=True, default="")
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
    coupon_discount = _money(default=0)
    coupon_funding_source = models.CharField(max_length=16, blank=True, default="")
    coupon_funded_by_vendor = models.ForeignKey(
        "vendors.Vendor", on_delete=models.PROTECT, null=True, blank=True,
        related_name="+", db_index=False,
    )
    line_tax = _money(default=0)
    line_total = _money()

    class Meta:
        indexes = [
            models.Index(fields=["suborder"], name="ord_item_suborder_idx"),
            models.Index(fields=["offer"], condition=Q(offer__isnull=False), name="ord_item_offer_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(Q(suborder__isnull=True, offer__isnull=True, seller_sku="")
                           | (Q(suborder__isnull=False, offer__isnull=False) & ~Q(seller_sku=""))),
                name="ord_item_mkt_pair",
            ),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="ord_item_positive_qty"),
            models.CheckConstraint(
                condition=Q(tax_percentage__range=(0, 100)), name="ord_item_tax_range",
            ),
            models.CheckConstraint(
                condition=Q(coupon_discount__gte=0, coupon_discount__lte=F("line_total")),
                name="ord_item_coupon_nonneg_le",
            ),
            models.CheckConstraint(
                condition=(
                    Q(coupon_funding_source="", coupon_discount=Decimal("0.00"), coupon_funded_by_vendor__isnull=True)
                    | Q(coupon_funding_source="PLATFORM", coupon_funded_by_vendor__isnull=True)
                    | Q(coupon_funding_source="VENDOR", coupon_funded_by_vendor__isnull=False)
                ),
                name="ord_item_coupon_funding_pair",
            ),
            models.CheckConstraint(
                condition=Q(unit_mrp__gte=0, unit_selling_price__gte=0, unit_base_price__gte=0,
                            unit_tax_amount__gte=0, line_subtotal__gte=0, line_discount__gte=0,
                            line_tax__gte=0, line_total__gte=0),
                name="ord_item_nonnegative_amounts",
            ),
            models.CheckConstraint(
                condition=(
                    Q(suborder__isnull=True,
                      line_subtotal=Round(F("unit_base_price") * F("quantity"), 2),
                      line_tax=Round(F("unit_tax_amount") * F("quantity"), 2),
                      line_total=Round(F("line_subtotal") + F("line_tax"), 2))
                    | Q(suborder__isnull=False,
                        line_total=Round(F("line_subtotal") + F("line_tax"), 2))
                ),
                name="ord_item_balanced",
            ),
            models.CheckConstraint(
                condition=Q(line_discount=Greatest(
                    Round(F("unit_mrp") * F("quantity") - F("line_total"), 2), Decimal("0.00"),
                )),
                name="ord_item_savings_balanced",
            ),
        ]

    # Model Validation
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

# Frozen Shipping & Billing Address Snapshot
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

# Order Status History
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


# ---------------------------------------------------------------------------
# GST & Seller Invoice Foundation (MV-1F.15A)
# ---------------------------------------------------------------------------


# Invoice Status
class InvoiceStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    ISSUED = "ISSUED", "Issued"
    CANCELLED = "CANCELLED", "Cancelled"


# Invoice Number Sequence
class InvoiceNumberSequence(BaseModel):
    """Per-(vendor, supplier_registration_ref, financial_year) concurrency-safe sequence."""

    vendor = models.ForeignKey(
        "vendors.Vendor", on_delete=models.PROTECT, related_name="invoice_sequences", db_index=False,
    )
    supplier_registration_ref = models.CharField(max_length=64, blank=True, default="")
    financial_year = models.CharField(max_length=16)
    prefix = models.CharField(max_length=32, default="INV")
    last_number = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["vendor", "supplier_registration_ref", "financial_year"],
                name="inv_seq_uniq_scope",
            ),
            models.CheckConstraint(
                condition=~Q(financial_year="") & ~Q(prefix=""),
                name="inv_seq_identity_present",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.prefix}/{self.financial_year}/{self.vendor_id}"


# Seller-Wise GST Invoice Snapshot (Draft-Only)
class Invoice(BaseModel):
    """Seller-scoped invoice snapshot prepared from immutable Order/VendorSubOrder records.

    Separates internal ``DRAFT`` preparation from legal tax invoice issuance
    (``ISSUED`` / ``is_legal_tax_invoice=True`` remains gated off pending approval).
    """

    Status = InvoiceStatus

    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="invoices", db_index=False,
    )
    suborder = models.ForeignKey(
        VendorSubOrder, on_delete=models.PROTECT, related_name="invoices", db_index=False,
    )
    vendor = models.ForeignKey(
        "vendors.Vendor", on_delete=models.PROTECT, related_name="invoices", db_index=False,
    )
    invoice_number = models.CharField(max_length=80, unique=True)
    financial_year = models.CharField(max_length=16)
    status = models.CharField(max_length=16, choices=InvoiceStatus.choices, default=InvoiceStatus.DRAFT)
    is_legal_tax_invoice = models.BooleanField(default=False)
    issue_date = models.DateField(null=True, blank=True)

    supplier_legal_name = models.CharField(max_length=200, blank=True, default="")
    supplier_gstin_masked = models.CharField(max_length=32, blank=True, default="")
    supplier_is_gst_registered = models.BooleanField(default=False)
    supplier_state = models.CharField(max_length=100, blank=True, default="")
    place_of_supply_state = models.CharField(max_length=100, blank=True, default="")
    buyer_name = models.CharField(max_length=150)
    buyer_gstin = models.CharField(max_length=32, blank=True, default="")
    billing_address_snapshot = models.JSONField(default=dict)
    shipping_address_snapshot = models.JSONField(default=dict)

    currency = models.CharField(max_length=3)
    gross_merchandise_total = _money(default=0)
    product_discount_total = _money(default=0)
    coupon_discount_total = _money(default=0)
    taxable_value = _money(default=0)
    cgst_total = _money(default=0)
    sgst_total = _money(default=0)
    igst_total = _money(default=0)
    utgst_total = _money(default=0)
    cess_total = _money(default=0)
    tax_total = _money(default=0)
    shipping_charge = _money(default=0)
    shipping_discount = _money(default=0)
    shipping_tax = _money(default=0)
    cod_fee = _money(default=0)
    cod_tax = _money(default=0)
    grand_total = _money(default=0)

    _mutable_draft_fields = frozenset({"status", "issue_date", "is_legal_tax_invoice", "updated_at"})

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["vendor", "status", "-created_at"], name="inv_vendor_status_idx"),
            models.Index(fields=["order", "status"], name="inv_order_status_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["suborder", "vendor"],
                condition=~Q(status="CANCELLED"),
                name="inv_uniq_active_suborder",
            ),
            models.CheckConstraint(
                condition=Q(status__in=InvoiceStatus.values),
                name="inv_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(currency__regex=r"^[A-Z]{3}$"),
                name="inv_currency_fmt",
            ),
            models.CheckConstraint(
                condition=Q(is_legal_tax_invoice=False) | Q(status="ISSUED"),
                name="inv_legal_status_chk",
            ),
            models.CheckConstraint(
                condition=Q(
                    gross_merchandise_total__gte=0, product_discount_total__gte=0,
                    coupon_discount_total__gte=0, taxable_value__gte=0,
                    cgst_total__gte=0, sgst_total__gte=0, igst_total__gte=0,
                    utgst_total__gte=0, cess_total__gte=0, tax_total__gte=0,
                    shipping_charge__gte=0, shipping_discount__gte=0, shipping_tax__gte=0,
                    cod_fee__gte=0, cod_tax__gte=0, grand_total__gte=0,
                ),
                name="inv_nonneg_amounts",
            ),
            models.CheckConstraint(
                condition=Q(
                    tax_total=Round(
                        F("cgst_total") + F("sgst_total") + F("igst_total") + F("utgst_total") + F("cess_total"),
                        2,
                    )
                ),
                name="inv_tax_components_balanced",
            ),
            models.CheckConstraint(
                condition=Q(
                    grand_total=Round(
                        F("taxable_value") + F("tax_total") + F("shipping_charge") + F("shipping_tax")
                        + F("cod_fee") + F("cod_tax"),
                        2,
                    )
                ),
                name="inv_grand_total_balanced",
            ),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        if self.status != InvoiceStatus.DRAFT or self.is_legal_tax_invoice or self.issue_date:
            raise ValidationError("Only invoice drafts are enabled.")
        if not self._state.adding:
            stored = type(self).objects.values("status").get(pk=self.pk)
            if stored["status"] == InvoiceStatus.ISSUED:
                raise ValidationError("Issued invoices are immutable.")
            fields = [f.attname for f in self._meta.concrete_fields if f.name not in self._mutable_draft_fields]
            old = type(self).objects.values(*fields).get(pk=self.pk)
            changed = [k for k in fields if old[k] != getattr(self, k)]
            if changed:
                raise ValidationError({k: "Invoice identity and financial snapshots are immutable." for k in changed})

    # Save Enforcement
    def save(self, **kwargs):
        self.full_clean()
        if not self._state.adding:
            fields = kwargs.get("update_fields")
            if fields is not None:
                fields = set(fields)
                if not fields.issubset(self._mutable_draft_fields):
                    raise ValidationError("Only draft invoice lifecycle fields can be updated.")
                kwargs["update_fields"] = fields | {"updated_at"}
        super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Invoices cannot be deleted.")

    def __str__(self) -> str:
        return self.invoice_number


# Invoice Line Item Tax Breakdown
class InvoiceItem(_ImmutableSnapshot, BaseModel):
    """Immutable line-item snapshot for a seller Invoice."""

    invoice = models.ForeignKey(
        Invoice, on_delete=models.PROTECT, related_name="items", db_index=False,
    )
    order_item = models.ForeignKey(
        OrderItem, on_delete=models.PROTECT, related_name="invoice_items", db_index=False,
    )
    product_name = models.CharField(max_length=255)
    seller_sku = models.CharField(max_length=100, blank=True, default="")
    variant_sku = models.CharField(max_length=100, blank=True, default="")
    hsn_sac_code = models.CharField(max_length=20, blank=True, default="")
    quantity = models.PositiveIntegerField()

    unit_price = _money(default=0)
    product_discount = _money(default=0)
    coupon_discount = _money(default=0)
    taxable_value = _money(default=0)
    tax_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    cgst_amount = _money(default=0)
    sgst_amount = _money(default=0)
    igst_amount = _money(default=0)
    utgst_amount = _money(default=0)
    cess_amount = _money(default=0)
    tax_amount = _money(default=0)
    line_total = _money(default=0)

    class Meta:
        indexes = [
            models.Index(fields=["invoice"], name="inv_item_inv_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["invoice", "order_item"], name="inv_item_uniq_inv_ord"),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="inv_item_pos_qty"),
            models.CheckConstraint(condition=Q(tax_percentage__range=(0, 100)), name="inv_item_tax_range"),
            models.CheckConstraint(
                condition=Q(
                    unit_price__gte=0, product_discount__gte=0, coupon_discount__gte=0,
                    taxable_value__gte=0, cgst_amount__gte=0, sgst_amount__gte=0,
                    igst_amount__gte=0, utgst_amount__gte=0, cess_amount__gte=0,
                    tax_amount__gte=0, line_total__gte=0,
                ),
                name="inv_item_nonneg",
            ),
            models.CheckConstraint(
                condition=Q(
                    tax_amount=Round(
                        F("cgst_amount") + F("sgst_amount") + F("igst_amount") + F("utgst_amount") + F("cess_amount"),
                        2,
                    )
                ),
                name="inv_item_tax_balanced",
            ),
            models.CheckConstraint(
                condition=Q(line_total=Round(F("taxable_value") + F("tax_amount"), 2)),
                name="inv_item_total_balanced",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.invoice_id}:{self.order_item_id} x {self.quantity}"


# Register marketplace returns alongside the immutable order snapshots.
from .review_models import (  # noqa: E402,F401
    ProductReview, ReviewModerationHistory, ReviewReplyHistory, ReviewStatus,
)
from .return_models import (  # noqa: E402,F401
    Disposition, EvidenceCategory, PickupStatus, ReturnEvidence, ReturnInspection,
    ReturnItem, ReturnReason, ReturnRequest, ReturnStatus, ReturnStatusHistory, ReverseShipment,
)
