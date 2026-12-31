"""Marketplace Coupon, Promotion, Redemption & Funding Allocation models (MV-1F.14A).

Financial boundary note:
- ``checkout.MarketplaceCheckoutFulfillmentGroup`` and ``orders.Order`` do not
  yet carry ``coupon_discount_total`` (only ``MarketplaceCheckoutSession`` and
  ``VendorSubOrder`` do), and tax treatment of platform- vs vendor-funded
  discounts is not yet approved.
- Therefore these models and services store authoritative promotion rules,
  redemptions, and immutable allocation evidence independently while keeping
  live checkout/order coupon application fail-closed.
"""

from __future__ import annotations

from decimal import Decimal
import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Trim, Upper

from core.models import BaseModel

_CODE_RE = re.compile(r"\A[A-Z0-9][A-Z0-9_-]{2,63}\Z")
_HEX64 = RegexValidator(r"\A[0-9a-f]{64}\Z", "Expected a lowercase SHA-256 hex digest.")


# Money
def _money(*, default=None, null=False, blank=False):
    kw: dict = dict(
        max_digits=12,
        decimal_places=2,
        null=null,
        blank=blank,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    if default is not None:
        kw["default"] = Decimal(str(default))
    return models.DecimalField(**kw)


# Promotion Owner Type
class PromotionOwnerType(models.TextChoices):
    PLATFORM = "PLATFORM", "Platform"
    VENDOR = "VENDOR", "Vendor"


# Promotion Funding Source
class PromotionFundingSource(models.TextChoices):
    PLATFORM = "PLATFORM", "Platform"
    VENDOR = "VENDOR", "Vendor"


# Discount Type
class DiscountType(models.TextChoices):
    PERCENTAGE = "PERCENTAGE", "Percentage"
    FIXED_AMOUNT = "FIXED_AMOUNT", "Fixed Amount"
    FREE_SHIPPING = "FREE_SHIPPING", "Free Shipping"


# Coupon Redemption Status
class CouponRedemptionStatus(models.TextChoices):
    RESERVED = "RESERVED", "Reserved"
    REDEEMED = "REDEEMED", "Redeemed"
    RELEASED = "RELEASED", "Released"
    EXPIRED = "EXPIRED", "Expired"


# Platform / Vendor Coupon Definition
class Coupon(BaseModel):
    """Platform- or vendor-owned promotional coupon configuration."""

    OwnerType = PromotionOwnerType
    FundingSource = PromotionFundingSource
    DiscountType = DiscountType

    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True, default="")
    owner_type = models.CharField(max_length=16, choices=PromotionOwnerType.choices)
    vendor = models.ForeignKey(
        "vendors.Vendor",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="coupons",
        db_index=False,
    )
    funding_source = models.CharField(max_length=16, choices=PromotionFundingSource.choices)
    discount_type = models.CharField(max_length=20, choices=DiscountType.choices)
    discount_value = _money(default="0.00")
    currency = models.CharField(max_length=3, blank=True, default="")
    min_purchase_amount = _money(default="0.00")
    max_discount_amount = _money(null=True, blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=False)
    is_public = models.BooleanField(
        default=False,
        help_text="Explicitly publish this coupon in public customer offer discovery (defaults private).",
    )
    public_terms = models.TextField(
        blank=True,
        default="",
        help_text="Optional public terms and conditions shown in customer offer discovery.",
    )
    global_usage_limit = models.PositiveIntegerField(null=True, blank=True)
    per_customer_usage_limit = models.PositiveIntegerField(null=True, blank=True)
    first_order_only = models.BooleanField(default=False)

    target_products = models.ManyToManyField(
        "catalog.Product", blank=True, related_name="targeted_coupons",
    )
    target_categories = models.ManyToManyField(
        "catalog.Category", blank=True, related_name="targeted_coupons",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_coupons",
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["owner_type", "is_active", "starts_at"], name="promo_cpn_own_act_idx"),
            models.Index(fields=["vendor", "is_active"], name="promo_cpn_ven_act_idx"),
            models.Index(fields=["is_active", "ends_at"], name="promo_cpn_act_end_idx"),
            models.Index(fields=["is_public", "is_active", "starts_at"], name="promo_cpn_pub_act_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(code=Upper(Trim("code"))) & ~Q(code=""),
                name="promo_cpn_code_norm",
            ),
            models.CheckConstraint(
                condition=Q(owner_type__in=PromotionOwnerType.values)
                & Q(funding_source__in=PromotionFundingSource.values)
                & Q(discount_type__in=DiscountType.values),
                name="promo_cpn_valid_enums",
            ),
            models.CheckConstraint(
                condition=(Q(owner_type="PLATFORM", vendor__isnull=True))
                | (Q(owner_type="VENDOR", vendor__isnull=False)),
                name="promo_cpn_owner_vendor_pair",
            ),
            models.CheckConstraint(
                condition=Q(owner_type="PLATFORM") | Q(funding_source="VENDOR"),
                name="promo_cpn_vendor_funding_chk",
            ),
            models.CheckConstraint(
                condition=(
                    Q(discount_type="PERCENTAGE", discount_value__gt=Decimal("0.00"), discount_value__lte=Decimal("100.00"))
                    | Q(discount_type="FIXED_AMOUNT", discount_value__gt=Decimal("0.00"))
                    | Q(discount_type="FREE_SHIPPING", discount_value=Decimal("0.00"))
                ),
                name="promo_cpn_value_bounds",
            ),
            models.CheckConstraint(
                condition=Q(currency="") | Q(currency__regex=r"^[A-Z]{3}$"),
                name="promo_cpn_currency_fmt",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(discount_type="FIXED_AMOUNT") & Q(min_purchase_amount=Decimal("0.00")) & Q(max_discount_amount__isnull=True)
                )
                | ~Q(currency=""),
                name="promo_cpn_currency_req",
            ),
            models.CheckConstraint(
                condition=Q(min_purchase_amount__gte=Decimal("0.00"))
                & (Q(max_discount_amount__isnull=True) | Q(max_discount_amount__gt=Decimal("0.00"))),
                name="promo_cpn_amounts_chk",
            ),
            models.CheckConstraint(
                condition=Q(ends_at__isnull=True) | Q(ends_at__gt=F("starts_at")),
                name="promo_cpn_window_chk",
            ),
            models.CheckConstraint(
                condition=(Q(global_usage_limit__isnull=True) | Q(global_usage_limit__gte=1))
                & (Q(per_customer_usage_limit__isnull=True) | Q(per_customer_usage_limit__gte=1))
                & (
                    Q(global_usage_limit__isnull=True)
                    | Q(per_customer_usage_limit__isnull=True)
                    | Q(per_customer_usage_limit__lte=F("global_usage_limit"))
                ),
                name="promo_cpn_usage_limits_chk",
            ),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()
        self.code = (self.code or "").strip().upper()
        self.name = (self.name or "").strip()
        self.currency = (self.currency or "").strip().upper()
        if not self.code or not _CODE_RE.match(self.code):
            raise ValidationError({"code": "Invalid normalized coupon code (3-64 chars: A-Z, 0-9, _, -)."})
        if not self.name:
            raise ValidationError({"name": "Coupon name is required."})
        if self.owner_type == PromotionOwnerType.PLATFORM and self.vendor_id is not None:
            raise ValidationError({"vendor": "Platform coupons cannot specify a vendor."})
        if self.owner_type == PromotionOwnerType.VENDOR:
            if self.vendor_id is None:
                raise ValidationError({"vendor": "Vendor coupons require a vendor."})
            if self.funding_source != PromotionFundingSource.VENDOR:
                raise ValidationError({"funding_source": "Vendor-owned coupons must be vendor-funded."})
        if self.discount_type == DiscountType.PERCENTAGE:
            if not (Decimal("0.00") < self.discount_value <= Decimal("100.00")):
                raise ValidationError({"discount_value": "Percentage must be between 0.01 and 100.00."})
        elif self.discount_type == DiscountType.FIXED_AMOUNT:
            if self.discount_value <= Decimal("0.00"):
                raise ValidationError({"discount_value": "Fixed discount must be positive."})
            if not self.currency:
                raise ValidationError({"currency": "Currency is required for fixed-amount coupons."})
        elif self.discount_type == DiscountType.FREE_SHIPPING:
            if self.discount_value != Decimal("0.00"):
                raise ValidationError({"discount_value": "Free shipping coupons must have discount_value = 0.00."})
        if (self.min_purchase_amount > Decimal("0.00") or self.max_discount_amount is not None) and not self.currency:
            raise ValidationError({"currency": "Currency is required when monetary thresholds or caps are configured."})
        if self.max_discount_amount is not None and self.max_discount_amount <= Decimal("0.00"):
            raise ValidationError({"max_discount_amount": "max_discount_amount must be > 0."})
        if self.ends_at is not None and self.starts_at is not None and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "ends_at must be strictly after starts_at."})
        if (
            self.global_usage_limit is not None
            and self.per_customer_usage_limit is not None
            and self.per_customer_usage_limit > self.global_usage_limit
        ):
            raise ValidationError({"per_customer_usage_limit": "Cannot exceed global_usage_limit."})

    # Save Enforcement
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Deactivate a coupon instead of deleting it.")

    def __str__(self) -> str:
        return self.code


# Recorded Coupon Usage Entry
class CouponRedemption(BaseModel):
    """Lifecycle-controlled coupon usage reservation / redemption record."""

    Status = CouponRedemptionStatus

    coupon = models.ForeignKey(
        Coupon, on_delete=models.PROTECT, related_name="redemptions", db_index=False,
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="coupon_redemptions", db_index=False,
    )
    checkout_session = models.ForeignKey(
        "checkout.MarketplaceCheckoutSession",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="coupon_redemptions",
        db_index=False,
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="coupon_redemptions",
        db_index=False,
    )
    idempotency_key = models.CharField(max_length=128)
    request_fingerprint = models.CharField(max_length=64, validators=[_HEX64])
    status = models.CharField(
        max_length=16, choices=CouponRedemptionStatus.choices, default=CouponRedemptionStatus.RESERVED,
    )
    currency = models.CharField(max_length=3)
    discount_amount = _money(default="0.00")
    funding_source = models.CharField(max_length=16, choices=PromotionFundingSource.choices)
    reserved_at = models.DateTimeField()
    expires_at = models.DateTimeField(null=True, blank=True)
    redeemed_at = models.DateTimeField(null=True, blank=True)
    released_at = models.DateTimeField(null=True, blank=True)
    release_reason = models.CharField(max_length=255, blank=True, default="")

    _mutable_fields = frozenset({
        "order", "status", "expires_at", "redeemed_at", "released_at", "release_reason", "updated_at",
    })

    class Meta:
        ordering = ["-reserved_at", "-id"]
        indexes = [
            models.Index(fields=["coupon", "status", "expires_at"], name="promo_red_cpn_st_idx"),
            models.Index(fields=["coupon", "customer", "status"], name="promo_red_cpn_cust_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["coupon", "customer", "idempotency_key"],
                name="promo_red_idem_uniq",
            ),
            models.CheckConstraint(
                condition=Q(status__in=CouponRedemptionStatus.values),
                name="promo_red_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(funding_source__in=PromotionFundingSource.values),
                name="promo_red_valid_funding",
            ),
            models.CheckConstraint(
                condition=Q(currency__regex=r"^[A-Z]{3}$"),
                name="promo_red_currency_fmt",
            ),
            models.CheckConstraint(
                condition=Q(discount_amount__gte=Decimal("0.00")),
                name="promo_red_nonneg_amt",
            ),
            models.CheckConstraint(
                condition=~Q(status="RESERVED") | Q(expires_at__isnull=False),
                name="promo_red_reserved_exp",
            ),
            models.CheckConstraint(
                condition=~Q(idempotency_key="") & ~Q(request_fingerprint=""),
                name="promo_red_identity_present",
            ),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()
        self.currency = (self.currency or "").strip().upper()
        if self._state.adding:
            self.idempotency_key = (self.idempotency_key or "").strip()
            if not self.idempotency_key:
                raise ValidationError({"idempotency_key": "An idempotency key is required."})
        else:
            fields = [f.attname for f in self._meta.concrete_fields if f.name not in self._mutable_fields]
            stored = type(self).objects.values(*fields).get(pk=self.pk)
            changed = [k for k in fields if stored[k] != getattr(self, k)]
            if changed:
                raise ValidationError({k: "Redemption identity and financial snapshots are immutable." for k in changed})

    # Save Enforcement
    def save(self, *args, **kwargs):
        self.full_clean()
        if not self._state.adding:
            fields = kwargs.get("update_fields")
            if fields is not None:
                fields = set(fields)
                if not fields.issubset(self._mutable_fields):
                    raise ValidationError("Only redemption lifecycle fields can be updated.")
                kwargs["update_fields"] = fields | {"updated_at"}
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Coupon redemptions cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.coupon_id}:{self.customer_id} [{self.status}]"


# Coupon Discount Allocation
class CouponDiscountAllocation(BaseModel):
    """Immutable per-line discount allocation & funding attribution evidence."""

    redemption = models.ForeignKey(
        CouponRedemption, on_delete=models.PROTECT, related_name="allocations", db_index=False,
    )
    vendor = models.ForeignKey(
        "vendors.Vendor", on_delete=models.PROTECT, related_name="+", db_index=False,
    )
    offer = models.ForeignKey(
        "catalog.VendorOffer", on_delete=models.PROTECT, related_name="+", db_index=False,
    )
    fulfillment_group = models.ForeignKey(
        "checkout.MarketplaceCheckoutFulfillmentGroup",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_index=False,
    )
    suborder = models.ForeignKey(
        "orders.VendorSubOrder",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_index=False,
    )
    order_item = models.ForeignKey(
        "orders.OrderItem",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_index=False,
    )
    currency = models.CharField(max_length=3)
    eligible_amount = _money()
    allocated_discount = _money()
    funding_source = models.CharField(max_length=16, choices=PromotionFundingSource.choices)
    funded_by_vendor = models.ForeignKey(
        "vendors.Vendor",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        db_index=False,
    )

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["redemption"], name="promo_alloc_red_idx"),
            models.Index(fields=["vendor", "funding_source"], name="promo_alloc_ven_fund_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(eligible_amount__gte=Decimal("0.00"))
                & Q(allocated_discount__gte=Decimal("0.00"))
                & Q(allocated_discount__lte=F("eligible_amount")),
                name="promo_alloc_bounds_chk",
            ),
            models.CheckConstraint(
                condition=Q(currency__regex=r"^[A-Z]{3}$"),
                name="promo_alloc_currency_fmt",
            ),
            models.CheckConstraint(
                condition=Q(funding_source__in=PromotionFundingSource.values),
                name="promo_alloc_valid_funding",
            ),
            models.CheckConstraint(
                condition=(Q(funding_source="PLATFORM", funded_by_vendor__isnull=True))
                | (Q(funding_source="VENDOR", funded_by_vendor__isnull=False, funded_by_vendor=F("vendor"))),
                name="promo_alloc_funding_pair",
            ),
        ]

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Coupon discount allocations are immutable.")
        self.full_clean()
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Coupon discount allocations cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.redemption_id}:{self.offer_id} -{self.allocated_discount}"
