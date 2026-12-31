"""Persisted Marketplace Checkout models (MV-1F.10A).

Legacy single-store checkout in ``checkout.services`` remains stateless.
These models own 15-minute checkout stock holds and immutable financial/address
snapshots once a session transitions to ``RESERVED``.

All monetary shipping/COD amounts are stored net of tax (matching ``orders.Order``)
so ``grand_total = subtotal + tax_total + shipping_charge + shipping_tax + cod_fee + cod_tax - coupon_discount_total``
reconciles consistently without double-counting tax-inclusive prices or discounts.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Greatest, Round

from core.models import BaseModel


# Money
def _money(*, default=None):
    kw = dict(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.00"))])
    if default is not None:
        kw["default"] = Decimal(str(default))
    return models.DecimalField(**kw)


_SHA256_VALIDATOR = RegexValidator(r"\A[0-9a-fA-F]{64}\Z", "Expected a SHA-256 hex digest.")


# Marketplace Checkout Status
class MarketplaceCheckoutStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    RESERVED = "RESERVED", "Reserved"
    CONVERTED = "CONVERTED", "Converted"
    EXPIRED = "EXPIRED", "Expired"
    CANCELLED = "CANCELLED", "Cancelled"


# Marketplace Payment Method
class MarketplacePaymentMethod(models.TextChoices):
    COD = "COD", "Cash on Delivery"
    ONLINE = "ONLINE", "Online Payment"


TERMINAL_CHECKOUT_STATUSES = frozenset({
    MarketplaceCheckoutStatus.CONVERTED,
    MarketplaceCheckoutStatus.EXPIRED,
    MarketplaceCheckoutStatus.CANCELLED,
})


# Persisted Marketplace Checkout Session
class MarketplaceCheckoutSession(BaseModel):
    """Customer-owned persisted marketplace checkout session."""

    Status = MarketplaceCheckoutStatus
    PaymentMethod = MarketplacePaymentMethod

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="marketplace_checkouts", db_index=False,
    )
    cart = models.ForeignKey(
        "cart.Cart", on_delete=models.PROTECT, related_name="marketplace_checkouts", db_index=False,
    )
    idempotency_key = models.CharField(max_length=128)
    request_fingerprint = models.CharField(max_length=64, validators=[_SHA256_VALIDATOR])
    cart_fingerprint = models.CharField(max_length=64, validators=[_SHA256_VALIDATOR])
    status = models.CharField(
        max_length=16, choices=MarketplaceCheckoutStatus.choices, default=MarketplaceCheckoutStatus.OPEN,
    )
    expires_at = models.DateTimeField(null=True, blank=True)
    currency = models.CharField(max_length=3)
    payment_method = models.CharField(max_length=16, choices=MarketplacePaymentMethod.choices)
    shipping_address_snapshot = models.JSONField(default=dict)
    billing_address_snapshot = models.JSONField(default=dict)

    mrp_total = _money(default="0.00")
    subtotal = _money(default="0.00")
    tax_total = _money(default="0.00")
    discount_total = _money(default="0.00")
    coupon_discount_total = _money(default="0.00")
    shipping_charge = _money(default="0.00")
    shipping_discount = _money(default="0.00")
    shipping_tax = _money(default="0.00")
    cod_fee = _money(default="0.00")
    cod_tax = _money(default="0.00")
    grand_total = _money(default="0.00")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["customer", "idempotency_key"], name="mco_customer_idem_uniq"),
            models.UniqueConstraint(
                fields=["cart"], condition=Q(status="RESERVED"), name="mco_one_reserved_per_cart",
            ),
            models.CheckConstraint(
                condition=Q(status__in=MarketplaceCheckoutStatus.values)
                & Q(payment_method__in=MarketplacePaymentMethod.values),
                name="mco_valid_states",
            ),
            models.CheckConstraint(condition=Q(currency__regex=r"^[A-Z]{3}$"), name="mco_currency_format"),
            models.CheckConstraint(condition=~Q(idempotency_key=""), name="mco_idem_nonblank"),
            models.CheckConstraint(
                condition=~Q(status="RESERVED") | Q(expires_at__isnull=False),
                name="mco_reserved_expiry",
            ),
            models.CheckConstraint(
                condition=Q(
                    mrp_total__gte=0, subtotal__gte=0, tax_total__gte=0, discount_total__gte=0,
                    coupon_discount_total__gte=0, shipping_charge__gte=0, shipping_discount__gte=0,
                    shipping_tax__gte=0, cod_fee__gte=0, cod_tax__gte=0, grand_total__gte=0,
                ),
                name="mco_nonneg_amounts",
            ),
            models.CheckConstraint(
                condition=Q(
                    grand_total=Round(
                        F("subtotal") + F("tax_total") + F("shipping_charge") + F("shipping_tax")
                        + F("cod_fee") + F("cod_tax") - F("coupon_discount_total"),
                        2,
                    )
                ),
                name="mco_grand_total_balanced",
            ),
            models.CheckConstraint(
                condition=Q(
                    discount_total=Greatest(
                        Round(F("mrp_total") - F("subtotal") - F("tax_total"), 2), Decimal("0.00"),
                    )
                ),
                name="mco_discount_balanced",
            ),
        ]
        indexes = [
            models.Index(fields=["customer", "-created_at"], name="mco_customer_created_idx"),
            models.Index(fields=["status", "expires_at"], name="mco_status_expiry_idx"),
        ]

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Checkout sessions cannot be deleted; cancel or expire them instead.")

    def __str__(self) -> str:
        return f"MarketplaceCheckoutSession({self.pk}, {self.status})"


# Vendor & Warehouse Fulfillment Group Snapshot
class MarketplaceCheckoutFulfillmentGroup(BaseModel):
    """Per-(session, vendor, warehouse) fulfillment and shipping quote snapshot."""

    session = models.ForeignKey(
        MarketplaceCheckoutSession, on_delete=models.PROTECT, related_name="fulfillment_groups", db_index=False,
    )
    vendor = models.ForeignKey(
        "vendors.Vendor", on_delete=models.PROTECT, related_name="checkout_groups", db_index=False,
    )
    warehouse = models.ForeignKey(
        "warehouses.Warehouse", on_delete=models.PROTECT, related_name="checkout_groups", db_index=False,
    )
    shipping_method = models.ForeignKey(
        "shipping.ShippingMethod", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    shipping_method_code = models.CharField(max_length=64)
    shipping_method_name = models.CharField(max_length=120)
    carrier_name = models.CharField(max_length=100, blank=True, default="")
    estimated_min_days = models.PositiveIntegerField()
    estimated_max_days = models.PositiveIntegerField()

    mrp_total = _money(default="0.00")
    subtotal = _money(default="0.00")
    tax_total = _money(default="0.00")
    discount_total = _money(default="0.00")
    coupon_discount_total = _money(default="0.00")
    coupon_funding_source = models.CharField(max_length=16, blank=True, default="")
    shipping_charge = _money(default="0.00")
    shipping_discount = _money(default="0.00")
    shipping_tax = _money(default="0.00")
    cod_fee = _money(default="0.00")
    cod_tax = _money(default="0.00")
    grand_total = _money(default="0.00")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "vendor", "warehouse"], name="mco_group_uniq",
            ),
            models.CheckConstraint(
                condition=Q(estimated_max_days__gte=F("estimated_min_days")), name="mco_group_days",
            ),
            models.CheckConstraint(
                condition=Q(
                    mrp_total__gte=0, subtotal__gte=0, tax_total__gte=0, discount_total__gte=0,
                    coupon_discount_total__gte=0,
                    shipping_charge__gte=0, shipping_discount__gte=0, shipping_tax__gte=0,
                    cod_fee__gte=0, cod_tax__gte=0, grand_total__gte=0,
                ),
                name="mco_group_nonneg",
            ),
            models.CheckConstraint(
                condition=Q(
                    grand_total=Round(
                        F("subtotal") + F("tax_total") + F("shipping_charge") + F("shipping_tax")
                        + F("cod_fee") + F("cod_tax") - F("coupon_discount_total"),
                        2,
                    )
                ),
                name="mco_group_balanced",
            ),
            models.CheckConstraint(
                condition=Q(coupon_funding_source__in=["", "PLATFORM", "VENDOR"])
                & (Q(coupon_discount_total=Decimal("0.00")) | ~Q(coupon_funding_source="")),
                name="mco_group_funding_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    discount_total=Greatest(
                        Round(F("mrp_total") - F("subtotal") - F("tax_total"), 2), Decimal("0.00"),
                    )
                ),
                name="mco_group_discount_balanced",
            ),
        ]
        indexes = [
            models.Index(fields=["session", "vendor"], name="mco_group_session_vendor_idx"),
        ]

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Checkout fulfillment groups cannot be deleted.")


# Immutable Checkout Line Item Snapshot
class MarketplaceCheckoutItem(BaseModel):
    """Per-(session, offer) immutable line item snapshot linked to its StockReservation."""

    session = models.ForeignKey(
        MarketplaceCheckoutSession, on_delete=models.PROTECT, related_name="items", db_index=False,
    )
    group = models.ForeignKey(
        MarketplaceCheckoutFulfillmentGroup, on_delete=models.PROTECT, related_name="items", db_index=False,
    )
    offer = models.ForeignKey(
        "catalog.VendorOffer", on_delete=models.PROTECT, related_name="checkout_items", db_index=False,
    )
    product = models.ForeignKey(
        "catalog.Product", on_delete=models.PROTECT, related_name="+", db_index=False,
    )
    variant = models.ForeignKey(
        "catalog.ProductVariant", on_delete=models.PROTECT, null=True, blank=True, related_name="+", db_index=False,
    )
    stock_reservation = models.OneToOneField(
        "inventory.StockReservation", on_delete=models.PROTECT, null=True, blank=True,
        related_name="marketplace_checkout_item",
    )
    seller_sku = models.CharField(max_length=100)
    product_name = models.CharField(max_length=255)
    product_sku = models.CharField(max_length=100)
    variant_sku = models.CharField(max_length=100, blank=True, default="")
    variant_attributes = models.JSONField(default=dict, blank=True)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    unit_mrp = _money()
    unit_selling_price = _money()
    unit_base_price = _money()
    unit_tax_amount = _money(default="0.00")
    tax_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    tax_rate_code = models.CharField(max_length=60, blank=True, default="")
    hsn_sac_code = models.CharField(max_length=20, blank=True, default="")
    is_tax_inclusive = models.BooleanField(default=False)
    line_subtotal = _money()
    line_tax = _money(default="0.00")
    line_discount = _money(default="0.00")
    coupon_discount = _money(default="0.00")
    coupon_funding_source = models.CharField(max_length=16, blank=True, default="")
    line_total = _money()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "offer"], name="mco_item_uniq_offer"),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="mco_item_qty_pos"),
            models.CheckConstraint(condition=Q(tax_percentage__range=(0, 100)), name="mco_item_tax_range"),
            models.CheckConstraint(
                condition=Q(
                    unit_mrp__gte=0, unit_selling_price__gte=0, unit_base_price__gte=0,
                    unit_tax_amount__gte=0, line_subtotal__gte=0, line_tax__gte=0,
                    line_discount__gte=0, coupon_discount__gte=0, line_total__gte=0,
                ),
                name="mco_item_nonneg",
            ),
            models.CheckConstraint(
                condition=Q(coupon_discount__lte=F("line_total")),
                name="mco_item_coupon_le_total",
            ),
            models.CheckConstraint(
                condition=Q(coupon_funding_source__in=["", "PLATFORM", "VENDOR"])
                & (Q(coupon_discount=Decimal("0.00")) | ~Q(coupon_funding_source="")),
                name="mco_item_funding_valid",
            ),
            models.CheckConstraint(
                condition=Q(line_total=Round(F("line_subtotal") + F("line_tax"), 2)),
                name="mco_item_balanced",
            ),
            models.CheckConstraint(
                condition=Q(
                    line_discount=Greatest(
                        Round(F("unit_mrp") * F("quantity") - F("line_total"), 2), Decimal("0.00"),
                    )
                ),
                name="mco_item_discount_balanced",
            ),
        ]
        indexes = [
            models.Index(fields=["session", "group"], name="mco_item_session_group_idx"),
        ]

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Checkout items cannot be deleted.")
