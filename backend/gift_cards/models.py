"""Platform-issued Gift Card stored-value models (FE-1F Phase 1).

Gift cards are a prepaid financial liability / payment tender — NEVER a coupon
or price discount. All balances are tracked in integer minor units (e.g., paise)
and backed by the append-only ``GiftCardTransaction`` ledger protected by a
PostgreSQL immutability trigger.
"""

from __future__ import annotations

import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q

from core.models import BaseModel, UUIDModel

MAX_MINOR = 10**15
_CURRENCY_RE = r"^[A-Z]{3}$"
_HEX64 = RegexValidator(r"\A[0-9a-f]{64}\Z", "Expected a lowercase SHA-256 hex digest.")
_CODE_LAST4 = RegexValidator(r"\A[0-9A-HJKMNP-TV-Z]{4}\Z", "Expected 4 uppercase Crockford Base32 chars.")


# Generate Purchase Number
def generate_purchase_number() -> str:
    return f"GCP-{secrets.token_hex(6).upper()}"


# Generate Card Serial
def generate_card_serial() -> str:
    return f"GC-{secrets.token_hex(6).upper()}"


# Gift Card Purchase Status
class GiftCardPurchaseStatus(models.TextChoices):
    PENDING_PAYMENT = "PENDING_PAYMENT", "Pending Payment"
    ACTIVATED = "ACTIVATED", "Activated"
    FAILED = "FAILED", "Failed"
    EXPIRED = "EXPIRED", "Expired"
    CANCELLED = "CANCELLED", "Cancelled"
    REFUNDED = "REFUNDED", "Refunded"


# Gift Card Delivery Mode
class GiftCardDeliveryMode(models.TextChoices):
    SELF = "SELF", "Self"
    GIFT = "GIFT", "Gift"


# Gift Card Status
class GiftCardStatus(models.TextChoices):
    PENDING_ACTIVATION = "PENDING_ACTIVATION", "Pending Activation"
    ACTIVE = "ACTIVE", "Active"
    DEPLETED = "DEPLETED", "Depleted"
    SUSPENDED = "SUSPENDED", "Suspended"
    EXPIRED = "EXPIRED", "Expired"
    CANCELLED = "CANCELLED", "Cancelled"
    REFUNDED = "REFUNDED", "Refunded"


# Gift Card Transaction Type
class GiftCardTransactionType(models.TextChoices):
    ISSUE_ACTIVATE = "ISSUE_ACTIVATE", "Issue & Activate"
    RESERVE = "RESERVE", "Reserve for Checkout"
    RESERVE_RELEASE = "RESERVE_RELEASE", "Release Reservation"
    RESERVE_EXPIRE = "RESERVE_EXPIRE", "Expire Reservation"
    REDEEM_CAPTURE = "REDEEM_CAPTURE", "Redeem Capture"
    REFUND_RESTORE = "REFUND_RESTORE", "Restore from Refund"
    CANCEL_REVERSAL = "CANCEL_REVERSAL", "Cancel / Chargeback Reversal"
    EXPIRY_WRITE_OFF = "EXPIRY_WRITE_OFF", "Expiry Write-Off"
    ADMIN_ADJUST = "ADMIN_ADJUST", "Admin Adjustment"


# Gift Card Reservation Status
class GiftCardReservationStatus(models.TextChoices):
    RESERVED = "RESERVED", "Reserved"
    CONSUMED = "CONSUMED", "Consumed"
    RELEASED = "RELEASED", "Released"
    EXPIRED = "EXPIRED", "Expired"


# Gift Card Purchase Record (Prepaid Liability)
class GiftCardPurchase(BaseModel):
    """Non-vendor purchase order for a platform-issued gift card.

    Activation is strictly prohibited until the linked ``payments.Payment``
    reaches verified ``CAPTURED`` state with matching currency and amount.
    """

    Status = GiftCardPurchaseStatus
    DeliveryMode = GiftCardDeliveryMode

    purchase_number = models.CharField(
        max_length=32, unique=True, default=generate_purchase_number, editable=False,
    )
    purchaser = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="gift_card_purchases",
        db_index=False,
    )
    payment = models.OneToOneField(
        "payments.Payment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="gift_card_purchase",
    )
    currency = models.CharField(max_length=3)
    amount_minor = models.BigIntegerField(validators=[MinValueValidator(1)])
    delivery_mode = models.CharField(
        max_length=12,
        choices=GiftCardDeliveryMode.choices,
        default=GiftCardDeliveryMode.SELF,
    )
    recipient_email = models.EmailField(max_length=254, blank=True, default="")
    status = models.CharField(
        max_length=24,
        choices=GiftCardPurchaseStatus.choices,
        default=GiftCardPurchaseStatus.PENDING_PAYMENT,
    )
    idempotency_key = models.CharField(max_length=128)
    request_fingerprint = models.CharField(max_length=64, validators=[_HEX64])
    expires_at = models.DateTimeField()
    activated_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["purchaser", "-created_at"], name="gcp_purchaser_created_idx"),
            models.Index(fields=["status", "expires_at"], name="gcp_status_expiry_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["purchaser", "idempotency_key"],
                name="gcp_purchaser_idem_uniq",
            ),
            models.CheckConstraint(
                condition=Q(status__in=GiftCardPurchaseStatus.values)
                & Q(delivery_mode__in=GiftCardDeliveryMode.values),
                name="gcp_valid_enums",
            ),
            models.CheckConstraint(condition=Q(currency__regex=_CURRENCY_RE), name="gcp_currency_fmt"),
            models.CheckConstraint(
                condition=Q(amount_minor__gt=0, amount_minor__lte=MAX_MINOR),
                name="gcp_amount_positive",
            ),
            models.CheckConstraint(
                condition=~Q(idempotency_key="") & ~Q(purchase_number=""),
                name="gcp_identity_present",
            ),
            models.CheckConstraint(
                condition=~Q(status="ACTIVATED") | Q(activated_at__isnull=False),
                name="gcp_activated_ts",
            ),
            models.CheckConstraint(
                condition=~Q(delivery_mode="GIFT") | ~Q(recipient_email=""),
                name="gcp_gift_email_req",
            ),
        ]

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Gift card purchase records cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.purchase_number} [{self.status}]"


# Stored-Value Gift Card Balance Entity
class GiftCard(BaseModel):
    """Platform-issued stored-value gift card instrument.

    Never stores plaintext redemption code or PIN — only the versioned HMAC-SHA256
    blind index, trailing 4 display characters, and optional salted PIN hash.
    """

    Status = GiftCardStatus

    serial_number = models.CharField(
        max_length=32, unique=True, default=generate_card_serial, editable=False,
    )
    code_blind_index = models.BinaryField(max_length=36, unique=True)
    code_key_version = models.PositiveSmallIntegerField()
    code_last4 = models.CharField(max_length=4, validators=[_CODE_LAST4])
    pin_hash = models.CharField(max_length=255, blank=True, default="")

    currency = models.CharField(max_length=3)
    initial_amount_minor = models.BigIntegerField(validators=[MinValueValidator(1)])
    available_balance_minor = models.BigIntegerField(validators=[MinValueValidator(0)])
    reserved_balance_minor = models.BigIntegerField(default=0, validators=[MinValueValidator(0)])

    status = models.CharField(
        max_length=24,
        choices=GiftCardStatus.choices,
        default=GiftCardStatus.PENDING_ACTIVATION,
    )
    purchase = models.OneToOneField(
        GiftCardPurchase,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="gift_card",
    )
    original_purchaser = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="purchased_gift_cards",
        db_index=False,
    )
    claimed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="claimed_gift_cards",
        db_index=False,
    )
    claimed_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspension_reason = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["claimed_by", "status"], name="gc_owner_status_idx"),
            models.Index(fields=["status", "expires_at"], name="gc_status_expiry_idx"),
            models.Index(fields=["original_purchaser", "-created_at"], name="gc_purchaser_created_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(status__in=GiftCardStatus.values), name="gc_valid_status"),
            models.CheckConstraint(condition=Q(currency__regex=_CURRENCY_RE), name="gc_currency_fmt"),
            models.CheckConstraint(condition=Q(code_key_version__gte=1), name="gc_key_ver_pos"),
            models.CheckConstraint(
                condition=Q(initial_amount_minor__gt=0, initial_amount_minor__lte=MAX_MINOR)
                & Q(available_balance_minor__gte=0)
                & Q(reserved_balance_minor__gte=0)
                & Q(available_balance_minor__lte=F("initial_amount_minor"))
                & Q(reserved_balance_minor__lte=F("initial_amount_minor")),
                name="gc_balance_bounds",
            ),
            models.CheckConstraint(
                condition=Q(available_balance_minor__lte=F("initial_amount_minor") - F("reserved_balance_minor")),
                name="gc_total_balance_cap",
            ),
            models.CheckConstraint(
                condition=~Q(status="ACTIVE") | Q(activated_at__isnull=False),
                name="gc_active_ts",
            ),
            models.CheckConstraint(
                condition=~Q(status="SUSPENDED") | (Q(suspended_at__isnull=False) & ~Q(suspension_reason="")),
                name="gc_suspended_reason_req",
            ),
            models.CheckConstraint(
                condition=~Q(status="DEPLETED") | (Q(available_balance_minor=0) & Q(reserved_balance_minor=0)),
                name="gc_depleted_zero_bal",
            ),
        ]

    @property
    def masked_code(self) -> str:
        return f"XXXX-XXXX-XXXX-{self.code_last4}"

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Gift cards cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.serial_number} ({self.currency} {self.available_balance_minor}) [{self.status}]"


# Append-Only Gift Card Balance Ledger
class GiftCardTransaction(UUIDModel):
    """Append-only immutable gift card balance ledger.

    Enforced both in Python (``save``/``delete``) and at the PostgreSQL layer
    via ``BEFORE UPDATE OR DELETE`` trigger ``gc_tx_immutable()``.
    """

    Type = GiftCardTransactionType

    gift_card = models.ForeignKey(
        GiftCard,
        on_delete=models.PROTECT,
        related_name="transactions",
        db_index=False,
    )
    sequence = models.PositiveIntegerField()
    tx_type = models.CharField(max_length=24, choices=GiftCardTransactionType.choices)
    currency = models.CharField(max_length=3)
    amount_minor = models.BigIntegerField(validators=[MinValueValidator(1)])
    available_delta_minor = models.BigIntegerField()
    reserved_delta_minor = models.BigIntegerField()
    available_after_minor = models.BigIntegerField(validators=[MinValueValidator(0)])
    reserved_after_minor = models.BigIntegerField(validators=[MinValueValidator(0)])
    source_domain = models.CharField(max_length=64)
    source_id = models.CharField(max_length=128)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="gift_card_transactions",
        db_index=False,
    )
    reason = models.CharField(max_length=500, blank=True, default="")
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-recorded_at", "-sequence"]
        indexes = [
            models.Index(fields=["gift_card", "sequence"], name="gc_tx_card_seq_idx"),
            models.Index(fields=["tx_type", "-recorded_at"], name="gc_tx_type_time_idx"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["gift_card", "sequence"], name="gc_tx_seq_uniq"),
            models.UniqueConstraint(
                fields=["gift_card", "tx_type", "source_domain", "source_id"],
                name="gc_tx_idempotency_uniq",
            ),
            models.CheckConstraint(condition=Q(tx_type__in=GiftCardTransactionType.values), name="gc_tx_valid_type"),
            models.CheckConstraint(condition=Q(currency__regex=_CURRENCY_RE), name="gc_tx_currency_fmt"),
            models.CheckConstraint(
                condition=Q(sequence__gt=0, amount_minor__gt=0, amount_minor__lte=MAX_MINOR),
                name="gc_tx_amount_seq_pos",
            ),
            models.CheckConstraint(
                condition=Q(available_after_minor__gte=0, reserved_after_minor__gte=0),
                name="gc_tx_after_nonneg",
            ),
            models.CheckConstraint(
                condition=~Q(source_domain="") & ~Q(source_id=""),
                name="gc_tx_source_present",
            ),
        ]

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Gift card ledger transactions are immutable.")
        self.full_clean()
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Gift card ledger transactions cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.gift_card_id}#{self.sequence} {self.tx_type} {self.amount_minor}"


# Checkout Gift Card Hold Record
class GiftCardReservation(BaseModel):
    """Temporary balance hold against a gift card during checkout."""

    Status = GiftCardReservationStatus

    gift_card = models.ForeignKey(
        GiftCard,
        on_delete=models.PROTECT,
        related_name="reservations",
        db_index=False,
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="gift_card_reservations",
        db_index=False,
    )
    checkout_session = models.ForeignKey(
        "checkout.MarketplaceCheckoutSession",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="gift_card_reservations",
        db_index=False,
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="gift_card_reservations",
        db_index=False,
    )
    external_ref = models.CharField(max_length=128, blank=True, default="")
    currency = models.CharField(max_length=3)
    amount_minor = models.BigIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(
        max_length=16,
        choices=GiftCardReservationStatus.choices,
        default=GiftCardReservationStatus.RESERVED,
    )
    idempotency_key = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    released_at = models.DateTimeField(null=True, blank=True)
    release_reason = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["gift_card", "status"], name="gc_res_card_status_idx"),
            models.Index(fields=["status", "expires_at"], name="gc_res_status_expiry_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["gift_card", "idempotency_key"],
                name="gc_res_card_idem_uniq",
            ),
            models.UniqueConstraint(
                fields=["checkout_session", "gift_card"],
                condition=Q(checkout_session__isnull=False, status="RESERVED"),
                name="gc_res_active_session_uniq",
            ),
            models.CheckConstraint(condition=Q(status__in=GiftCardReservationStatus.values), name="gc_res_valid_status"),
            models.CheckConstraint(condition=Q(currency__regex=_CURRENCY_RE), name="gc_res_currency_fmt"),
            models.CheckConstraint(
                condition=Q(amount_minor__gt=0, amount_minor__lte=MAX_MINOR),
                name="gc_res_amount_pos",
            ),
            models.CheckConstraint(condition=~Q(idempotency_key=""), name="gc_res_idem_present"),
            models.CheckConstraint(
                condition=~Q(status="CONSUMED") | Q(consumed_at__isnull=False),
                name="gc_res_consumed_ts",
            ),
            models.CheckConstraint(
                condition=~Q(status__in=["RELEASED", "EXPIRED"]) | Q(released_at__isnull=False),
                name="gc_res_released_ts",
            ),
        ]

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Gift card reservations cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.gift_card_id}:{self.amount_minor} [{self.status}]"


# Order Tender Type
class OrderTenderType(models.TextChoices):
    GIFT_CARD = "GIFT_CARD", "Gift Card"
    ONLINE = "ONLINE", "Online Payment"
    COD = "COD", "Cash on Delivery"


# Multi-Tender Order Payment Allocation
class OrderTenderAllocation(BaseModel):
    """Records exact payment-tender split on a parent Order (FE-1F Phase 4).

    Preserves ``Order.grand_total``, ``VendorSubOrder.grand_total``, and taxable
    product values untouched — gift cards are a payment tender, never a discount.
    """

    TenderType = OrderTenderType

    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        related_name="tender_allocations",
        db_index=False,
    )
    suborder = models.ForeignKey(
        "orders.VendorSubOrder",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="tender_allocations",
        db_index=False,
    )
    tender_type = models.CharField(max_length=16, choices=OrderTenderType.choices)
    currency = models.CharField(max_length=3)
    amount_minor = models.BigIntegerField(validators=[MinValueValidator(1)])
    refunded_minor = models.BigIntegerField(default=0, validators=[MinValueValidator(0)])
    gift_card_reservation = models.OneToOneField(
        GiftCardReservation,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="tender_allocation",
    )
    payment = models.ForeignKey(
        "payments.Payment",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="tender_allocations",
        db_index=False,
    )
    idempotency_key = models.CharField(max_length=128)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["order", "tender_type"], name="gc_ta_order_type_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "idempotency_key"],
                name="gc_ta_order_idem_uniq",
            ),
            models.CheckConstraint(
                condition=Q(tender_type__in=OrderTenderType.values),
                name="gc_ta_valid_type",
            ),
            models.CheckConstraint(
                condition=Q(currency__regex=_CURRENCY_RE),
                name="gc_ta_currency_fmt",
            ),
            models.CheckConstraint(
                condition=Q(amount_minor__gt=0, amount_minor__lte=MAX_MINOR),
                name="gc_ta_amount_pos",
            ),
            models.CheckConstraint(
                condition=Q(refunded_minor__gte=0, refunded_minor__lte=F("amount_minor")),
                name="gc_ta_refund_bounds",
            ),
            models.CheckConstraint(
                condition=~Q(tender_type="GIFT_CARD") | Q(gift_card_reservation__isnull=False),
                name="gc_ta_gc_res_req",
            ),
            models.CheckConstraint(condition=~Q(idempotency_key=""), name="gc_ta_idem_present"),
        ]

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Order tender allocations cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.order_id}:{self.tender_type} {self.currency} {self.amount_minor}"
