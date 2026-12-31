"""Financial evidence only. No gateway calls, Order projections or inventory side effects."""
from decimal import Decimal
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Round
from django.utils import timezone

from catalog.models import validate_iso_4217_currency
from core.models import BaseModel
from orders.models import Order, PaymentMethod


# Gateway Mode
class GatewayMode(models.TextChoices):
    TEST = "TEST"
    LIVE = "LIVE"


# Payment Status
class PaymentStatus(models.TextChoices):
    PENDING = "PENDING"
    AUTHORIZED = "AUTHORIZED"
    CAPTURED = "CAPTURED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"
    REFUNDED = "REFUNDED"


# Gateway Order State
class GatewayOrderState(models.TextChoices):
    NOT_REQUIRED = "NOT_REQUIRED"
    NOT_STARTED = "NOT_STARTED"
    CREATING = "CREATING"
    CREATED = "CREATED"
    UNKNOWN = "UNKNOWN"
    FAILED = "FAILED"


# Attempt Status
class AttemptStatus(models.TextChoices):
    CREATED = "CREATED"
    PENDING = "PENDING"
    AUTHORIZED = "AUTHORIZED"
    CAPTURED = "CAPTURED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


# Verification Source
class VerificationSource(models.TextChoices):
    CALLBACK = "CALLBACK"
    WEBHOOK = "WEBHOOK"
    RECONCILIATION = "RECONCILIATION"


# Event Status
class EventStatus(models.TextChoices):
    RECEIVED = "RECEIVED"
    PROCESSING = "PROCESSING"
    PROCESSED = "PROCESSED"
    IGNORED = "IGNORED"
    RETRY_PENDING = "RETRY_PENDING"
    DEAD_LETTER = "DEAD_LETTER"


# Collection Status
class CollectionStatus(models.TextChoices):
    RECORDED = "RECORDED"
    VERIFIED = "VERIFIED"
    RECONCILED = "RECONCILED"
    DISPUTED = "DISPUTED"
    REJECTED = "REJECTED"


# Refund Status
class RefundStatus(models.TextChoices):
    REQUESTED = "REQUESTED"
    APPROVED = "APPROVED"
    PROCESSING = "PROCESSING"
    PENDING = "PENDING"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


# Refund Channel
class RefundChannel(models.TextChoices):
    ORIGINAL_GATEWAY = "ORIGINAL_GATEWAY"
    MANUAL = "MANUAL"


def _money(**kwargs):
    return models.DecimalField(max_digits=18, decimal_places=2,
                               validators=[MinValueValidator(Decimal("0"))], **kwargs)


def _optional(size=100):
    return models.CharField(max_length=size, null=True, blank=True)


def _time():
    return models.DateTimeField(null=True, blank=True)


def _check(name, condition):
    return models.CheckConstraint(name=name, condition=condition)


def _external_unique(name, field):
    return models.UniqueConstraint(fields=["gateway", "gateway_mode", field],
                                   condition=Q(**{field + "__isnull": False}), name=name)


def _minor(name):
    # Stored amounts have two decimal places. Round the scaled value for SQLite test portability.
    return _check(name, Q(amount_minor=Round(F("amount") * 100, 0)))


# Present
def _present(*fields):
    condition = Q()
    for field in fields:
        condition &= Q(**{field + "__isnull": False})
    return condition


def _require(condition, message):
    if not condition:
        raise ValidationError(message)


_digest = RegexValidator(r"^[0-9a-f]{64}\Z", "Expected a lowercase SHA-256 digest.")
_code = RegexValidator(r"^[A-Za-z0-9_.:-]+\Z", "Only a normalized code is permitted.")
_gateway = _present("gateway", "gateway_mode") & ~Q(gateway="") & Q(gateway_mode__in=GatewayMode.values)


# Evidence
class _Evidence(BaseModel):
    """Normal saves validate snapshots. Bulk writes and raw SQL bypass these Python guards."""
    frozen = ()
    write_once = ()

    class Meta:
        abstract = True

    # Field Validation
    def clean_fields(self, exclude=None):
        for field in self._meta.fields:
            if field.name in (exclude or ()):
                continue
            value = getattr(self, field.attname)
            if isinstance(field, models.DecimalField) and isinstance(value, float):
                raise ValidationError({field.name: "Use Decimal amounts."})
            if isinstance(field, models.BigIntegerField) and value is not None and type(value) is not int:
                raise ValidationError({field.name: "Use integer minor units."})
            if isinstance(field, models.CharField) and isinstance(value, str):
                if field.name in ("currency", "observed_currency"):
                    setattr(self, field.name, validate_iso_4217_currency(value))
                elif (field.null or not field.blank) and not value.strip():
                    raise ValidationError({field.name: "Blank identifier or code."})
        super().clean_fields(exclude=exclude)

    # Model Validation
    def clean(self):
        super().clean()
        if hasattr(self, "amount_minor"):
            _require(isinstance(self.amount, Decimal) and self.amount.is_finite()
                     and self.amount * 100 == self.amount_minor, "Invalid minor-unit amount.")
        if not self._state.adding:
            fields = ("created_at",) + self.frozen + self.write_once
            old = type(self).objects.values(*fields).get(pk=self.pk)
            for field in fields:
                if field == "created_at" or field in self.frozen or old[field] is not None:
                    _require(old[field] == getattr(self, field), f"{field} is immutable.")

    # Save Enforcement
    def save(self, **kwargs):
        if self._state.adding:
            kwargs["force_insert"] = True
        self.full_clean()
        if not self._state.adding:
            fields = {f.name for f in self._meta.concrete_fields
                      if not f.primary_key and f.attname not in self.frozen and f.name != "created_at"}
            requested = kwargs.get("update_fields")
            if requested is not None:
                if not set(requested).issubset(fields):
                    raise ValidationError("Cannot update immutable fields.")
                fields = set(requested) | {"updated_at"}
            kwargs["update_fields"] = fields
        return super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Financial evidence cannot be deleted.")


# Request Evidence
class _RequestEvidence(_Evidence):
    idempotency_key = models.CharField(max_length=128)
    request_fingerprint = models.CharField(max_length=64, validators=[_digest])
    frozen = ("idempotency_key", "request_fingerprint")

    class Meta:
        abstract = True


# Authoritative Payment Obligation (One Per Order)
class Payment(_Evidence):
    Status = PaymentStatus
    order = models.OneToOneField(Order, on_delete=models.PROTECT, related_name="payment")
    method = models.CharField(max_length=16, choices=PaymentMethod.choices)
    gateway = _optional(32)
    gateway_mode = models.CharField(max_length=8, choices=GatewayMode.choices, null=True, blank=True)
    status = models.CharField(max_length=32, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    currency = models.CharField(max_length=3)
    amount = _money()
    amount_minor = models.BigIntegerField()
    captured_amount = _money(default=Decimal("0"))
    refunded_amount = _money(default=Decimal("0"))
    gateway_order_id = _optional()
    gateway_receipt = _optional(40)
    gateway_order_state = models.CharField(max_length=24, choices=GatewayOrderState.choices,
                                           default=GatewayOrderState.NOT_REQUIRED)
    expires_at = _time()
    captured_at = _time()
    cancelled_at = _time()
    last_reconciled_at = _time()
    reconciliation_required = models.BooleanField(default=False)
    reconciliation_reason = models.CharField(max_length=100, blank=True, validators=[_code])

    frozen = ("order_id", "method", "gateway", "gateway_mode", "currency", "amount", "amount_minor", "expires_at")
    write_once = ("gateway_order_id", "gateway_receipt", "captured_at", "cancelled_at")

    class Meta:
        indexes = [
            models.Index(fields=["status", "expires_at"]),
            models.Index(fields=["method", "status"]),
            models.Index(fields=["gateway", "gateway_mode", "status"]),
            models.Index(fields=["reconciliation_required", "updated_at"]),
            models.Index(fields=["created_at"]),
        ]
        constraints = [
            _external_unique("pay_provider_order_uniq", "gateway_order_id"),
            _external_unique("pay_provider_receipt_uniq", "gateway_receipt"),
            _minor("pay_minor_exact"),
            _check("pay_balance", Q(refunded_amount__gte=0, captured_amount__gte=F("refunded_amount"),
                                    amount__gte=F("captured_amount"))),
            _check("pay_valid_states", Q(status__in=PaymentStatus.values,
                                         gateway_order_state__in=GatewayOrderState.values)),
            _check("pay_method_config",
                   Q(method="COD", gateway__isnull=True, gateway_mode__isnull=True,
                     gateway_receipt__isnull=True, gateway_order_id__isnull=True,
                     gateway_order_state="NOT_REQUIRED", expires_at__isnull=True) & ~Q(status="AUTHORIZED")
                   | (_gateway & Q(method="ONLINE", amount__gt=0, expires_at__isnull=False)
                      & ~Q(gateway_order_state="NOT_REQUIRED"))),
            _check("pay_gateway_created",
                   (_present("gateway_order_id", "gateway_receipt") & Q(gateway_order_state="CREATED")
                    & ~Q(gateway_order_id="") & ~Q(gateway_receipt=""))
                   | (Q(gateway_order_id__isnull=True) & ~Q(gateway_order_state="CREATED"))),
            _check("pay_gateway_evidence", Q(method="COD") | Q(gateway_order_state="CREATED")
                   | ~Q(status__in=["AUTHORIZED", "CAPTURED", "PARTIALLY_REFUNDED", "REFUNDED"])),
            _check("pay_capture_state",
                   (Q(status__in=["CAPTURED", "PARTIALLY_REFUNDED", "REFUNDED"],
                      captured_amount=F("amount"), captured_at__isnull=False))
                   | (~Q(status__in=["CAPTURED", "PARTIALLY_REFUNDED", "REFUNDED"])
                      & Q(captured_amount=0, captured_at__isnull=True))),
            _check("pay_refund_state",
                   Q(status="REFUNDED", refunded_amount=F("amount"), refunded_amount__gt=0)
                   | Q(status="PARTIALLY_REFUNDED", refunded_amount__gt=0, refunded_amount__lt=F("amount"))
                   | (Q(refunded_amount=0) & ~Q(status__in=["REFUNDED", "PARTIALLY_REFUNDED"]))),
            _check("pay_creation_receipt", Q(gateway_order_state__in=["NOT_REQUIRED", "NOT_STARTED"])
                   | (_present("gateway_receipt") & ~Q(gateway_receipt=""))),
            _check("pay_unknown_review", ~Q(gateway_order_state="UNKNOWN") | Q(reconciliation_required=True)),
            _check("pay_cancel_time", ~Q(status="CANCELLED") | _present("cancelled_at")),
            _check("pay_review_reason", Q(reconciliation_required=False) | ~Q(reconciliation_reason="")),
        ]

    # Save Enforcement
    def save(self, **kwargs):
        raise ValidationError("Use the payment service for financial changes.")

    def _save_financial_state(self):
        return super().save()

    # Model Validation
    def clean(self):
        super().clean()
        if self.order_id:
            order = Order.objects.filter(pk=self.order_id).first()
            _require(order and (self.method, self.currency, self.amount) ==
                     (order.payment_method, order.currency, order.grand_total), "Payment does not match order.")
            if self.method == PaymentMethod.ONLINE and (self._state.adding or order.payment_expires_at):
                _require(self.expires_at == order.payment_expires_at, "Order deadline mismatch.")


def _linked_payment(obj):
    payment = Payment.objects.filter(pk=obj.payment_id).first()
    _require(payment is not None, "Payment unavailable.")
    return payment


def _match_gateway(obj, payment):
    _require(payment.method == PaymentMethod.ONLINE and
             (obj.gateway, obj.gateway_mode) == (payment.gateway, payment.gateway_mode),
             "Gateway or mode mismatch.")


# Provider Payment Attempt & Verification Evidence
class PaymentAttempt(_RequestEvidence):
    """Discovered attempts use a stable provider-derived request identity."""
    Status = AttemptStatus
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="attempts")
    attempt_number = models.PositiveIntegerField()
    gateway = models.CharField(max_length=32)
    gateway_mode = models.CharField(max_length=8, choices=GatewayMode.choices)
    gateway_payment_id = _optional()
    status = models.CharField(max_length=32, choices=AttemptStatus.choices, default=AttemptStatus.CREATED)
    amount = _money()
    amount_minor = models.BigIntegerField()
    currency = models.CharField(max_length=3)
    observed_amount_minor = models.BigIntegerField(null=True, blank=True)
    observed_currency = _optional(3)
    signature_verified_at = _time()
    gateway_verified_at = _time()
    verification_source = models.CharField(max_length=24, choices=VerificationSource.choices, null=True, blank=True)
    payment_instrument = models.CharField(max_length=32, blank=True, choices=[
        (v, v) for v in ("UPI", "CARD", "NETBANKING", "WALLET", "EMI", "BANK_TRANSFER", "OTHER")
    ])
    failure_code = models.CharField(max_length=100, blank=True, validators=[_code])
    authorized_at = _time()
    captured_at = _time()
    failed_at = _time()
    is_settlement = models.BooleanField(default=False)
    reconciliation_required = models.BooleanField(default=False)

    frozen = _RequestEvidence.frozen + ("payment_id", "attempt_number", "gateway", "gateway_mode",
                                        "amount", "amount_minor", "currency")
    write_once = ("gateway_payment_id", "observed_amount_minor", "observed_currency", "captured_at",
                  "signature_verified_at", "authorized_at", "failed_at", "gateway_verified_at", "verification_source")

    class Meta:
        indexes = [
            models.Index(fields=["payment", "status"]),
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["gateway", "gateway_mode", "status"]),
            models.Index(fields=["reconciliation_required", "updated_at"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["payment", "attempt_number"], name="attempt_sequence_uniq"),
            models.UniqueConstraint(fields=["payment", "idempotency_key"], name="attempt_request_uniq"),
            models.UniqueConstraint(fields=["payment", "id"], name="pay_attempt_pair_uniq"),
            models.UniqueConstraint(fields=["payment"], condition=Q(is_settlement=True), name="attempt_winner_uniq"),
            _external_unique("attempt_provider_id_uniq", "gateway_payment_id"),
            _minor("attempt_minor_exact"),
            _check("attempt_valid", _gateway & Q(status__in=AttemptStatus.values, attempt_number__gt=0,
                   amount__gt=0) & ~Q(idempotency_key="") & ~Q(request_fingerprint="") & ~Q(gateway_payment_id="")),
            _check("attempt_observation", Q(observed_amount_minor__isnull=True, observed_currency__isnull=True)
                   | (_present("observed_currency", "observed_amount_minor") & Q(observed_amount_minor__gte=0))),
            _check("attempt_verified", Q(verification_source__isnull=True, gateway_verified_at__isnull=True)
                   | (_present("verification_source", "gateway_verified_at", "gateway_payment_id")
                      & Q(verification_source__in=VerificationSource.values))),
            _check("attempt_signature_id", Q(signature_verified_at__isnull=True) | _present("gateway_payment_id")),
            _check("attempt_callback", ~Q(verification_source="CALLBACK") | _present("signature_verified_at")),
            _check("attempt_capture", (Q(status="CAPTURED", observed_amount_minor__gt=0)
                   & _present("observed_amount_minor", "captured_at", "gateway_verified_at"))
                   | (~Q(status="CAPTURED") & Q(captured_at__isnull=True, is_settlement=False))),
            _check("attempt_winner_amount", Q(is_settlement=False)
                   | Q(observed_amount_minor=F("amount_minor"), observed_currency=F("currency"))),
            _check("attempt_auth_time", ~Q(status="AUTHORIZED") | _present("authorized_at", "gateway_payment_id")),
            _check("attempt_fail_time", ~Q(status="FAILED") | _present("failed_at")),
        ]

    # Save Enforcement
    def save(self, **kwargs):
        raise ValidationError("Use the trusted payment evidence service.")

    def _save_financial_state(self):
        return super().save()

    # Model Validation
    def clean(self):
        super().clean()
        payment = _linked_payment(self)
        _match_gateway(self, payment)
        _require((self.amount, self.currency) == (payment.amount, payment.currency), "Expected amount mismatch.")
        if self.status in (AttemptStatus.CAPTURED, AttemptStatus.AUTHORIZED):
            _require(payment.gateway_order_id, "Missing provider order.")
        if self.is_settlement:
            _require(self.observed_amount_minor == payment.amount_minor and self.observed_currency == payment.currency,
                     "Settlement must match the obligation.")
        elif self.status == AttemptStatus.CAPTURED and not self.reconciliation_required:
            _require(not self._state.adding and type(self).objects.filter(
                pk=self.pk, status=AttemptStatus.CAPTURED).exists(), "Unallocated capture requires review.")
        if not self._state.adding and not self.is_settlement:
            _require(not type(self).objects.filter(pk=self.pk, is_settlement=True).exists(),
                     "Cannot withdraw accepted settlement.")


# Deduplicated Signed Webhook Inbox (No Raw Bodies)
class PaymentWebhookEvent(_Evidence):
    """Only normalized operational facts, never raw provider JSON."""
    Status = EventStatus
    gateway = models.CharField(max_length=32)
    gateway_mode = models.CharField(max_length=8, choices=GatewayMode.choices)
    gateway_event_id = models.CharField(max_length=150)
    event_type = models.CharField(max_length=100, validators=[_code])
    gateway_order_id = _optional()
    gateway_payment_id = _optional()
    gateway_refund_id = _optional()
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, null=True, blank=True, related_name="events")
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT, null=True, blank=True, related_name="events")
    payload_digest = models.CharField(max_length=64, validators=[_digest])
    event_data = models.JSONField(default=dict, blank=True)
    signature_verified_at = models.DateTimeField()
    gateway_created_at = _time()
    received_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=24, choices=EventStatus.choices, default=EventStatus.RECEIVED)
    processing_attempts = models.PositiveIntegerField(default=0)
    next_retry_at = _time()
    processing_started_at = _time()
    processed_at = _time()
    error_code = models.CharField(max_length=100, blank=True, validators=[_code])

    frozen = ("gateway", "gateway_mode", "gateway_event_id", "event_type", "gateway_order_id",
              "gateway_payment_id", "gateway_refund_id", "payload_digest", "event_data",
              "signature_verified_at", "gateway_created_at", "received_at")
    write_once = ("payment_id", "attempt_id")

    class Meta:
        indexes = [
            models.Index(fields=["status", "next_retry_at"]),
            models.Index(fields=["gateway_payment_id"]),
            models.Index(fields=["gateway_order_id"]),
            models.Index(fields=["gateway_refund_id"]),
            models.Index(fields=["payment", "received_at"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["gateway", "gateway_mode", "gateway_event_id"], name="event_provider_uniq"),
            _check("event_valid", _gateway & Q(status__in=EventStatus.values)
                   & ~Q(gateway_event_id="") & ~Q(event_type="") & ~Q(payload_digest="")),
            _check("event_processed", (Q(status="PROCESSED") & _present("processed_at"))
                   | (Q(processed_at__isnull=True) & ~Q(status="PROCESSED"))),
            _check("event_started", ~Q(status="PROCESSING") | _present("processing_started_at")),
            _check("event_retry", ~Q(status="RETRY_PENDING") | _present("next_retry_at")),
            _check("event_parent", Q(attempt__isnull=True) | _present("payment")),
        ]

    # Save Enforcement
    def save(self, **kwargs):
        raise ValidationError("Use the trusted payment evidence service.")

    def _save_financial_state(self):
        return super().save()

    # Model Validation
    def clean(self):
        super().clean()
        data = self.event_data
        _require(isinstance(data, dict) and data.keys() <= {"amount_minor", "currency", "captured"},
                 "Only normalized webhook facts are allowed.")
        if "amount_minor" in data:
            _require(type(data["amount_minor"]) is int and 0 <= data["amount_minor"] < 10**18,
                     "Invalid event amount.")
        if "captured" in data:
            _require(type(data["captured"]) is bool, "Invalid capture flag.")
        if "currency" in data:
            _require(validate_iso_4217_currency(data["currency"]) == data["currency"], "Invalid currency.")
        if self.payment_id:
            payment = _linked_payment(self)
            _match_gateway(self, payment)
            if self.gateway_order_id:
                _require(self.gateway_order_id == payment.gateway_order_id, "Gateway order mismatch.")
        if self.attempt_id:
            attempt = PaymentAttempt.objects.filter(pk=self.attempt_id, payment_id=self.payment_id).first()
            _require(attempt and (not self.gateway_payment_id or attempt.gateway_payment_id == self.gateway_payment_id),
                     "Attempt mismatch.")


# Cash-on-Delivery Collection & Verification Evidence
class CODCollection(_RequestEvidence):
    """Preserve original collection even when disputed. Corrections need a separate audited workflow."""
    Status = CollectionStatus
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, related_name="cod_collection")
    collection_number = models.CharField(max_length=40, unique=True)
    expected_amount = _money()
    collected_amount = _money()
    currency = models.CharField(max_length=3)
    collection_method = models.CharField(max_length=24, choices=[("CASH", "Cash"), ("DIGITAL", "Digital")])
    collector_type = models.CharField(max_length=24, choices=[("STAFF", "Staff"), ("COURIER", "Courier")])
    courier_name = models.CharField(max_length=100, blank=True)
    courier_reference = _optional()
    remittance_reference = _optional()
    status = models.CharField(max_length=32, choices=CollectionStatus.choices, default=CollectionStatus.RECORDED)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cod_recorded")
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cod_verified",
                                    null=True, blank=True)
    collected_at = models.DateTimeField()
    verified_at = _time()
    reconciled_at = _time()
    discrepancy_reason = models.CharField(max_length=255, blank=True)

    frozen = _RequestEvidence.frozen + ("payment_id", "collection_number", "expected_amount", "collected_amount",
                                        "currency", "collection_method", "collector_type", "courier_name",
                                        "courier_reference", "recorded_by_id", "collected_at")
    write_once = ("verified_by_id", "verified_at", "reconciled_at", "remittance_reference")

    class Meta:
        indexes = [
            models.Index(fields=["status", "collected_at"]),
            models.Index(fields=["courier_name", "status"]),
            models.Index(fields=["remittance_reference"]),
            models.Index(fields=["recorded_by", "collected_at"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["recorded_by", "idempotency_key"], name="cod_recorder_request_uniq"),
            models.UniqueConstraint(fields=["courier_name", "courier_reference"],
                                    condition=_present("courier_reference"), name="cod_courier_ref_uniq"),
            _check("cod_valid", Q(status__in=CollectionStatus.values, expected_amount__gte=0, collected_amount__gte=0,
                                  collection_method__in=["CASH", "DIGITAL"], collector_type__in=["STAFF", "COURIER"])
                   & ~Q(collection_number="") & ~Q(idempotency_key="") & ~Q(request_fingerprint="")),
            _check("cod_courier", ~Q(collector_type="COURIER") | (~Q(courier_name="") & _present("courier_reference"))),
            _check("cod_verified", ~Q(status__in=["VERIFIED", "RECONCILED"])
                   | (_present("verified_by", "verified_at") & Q(collected_amount=F("expected_amount")))),
            _check("cod_verification_pair", Q(verified_by__isnull=True, verified_at__isnull=True)
                   | (_present("verified_by", "verified_at") & Q(verified_at__gte=F("collected_at")))),
            _check("cod_reconciled", ~Q(status="RECONCILED")
                   | (_present("reconciled_at") & Q(reconciled_at__gte=F("verified_at"))
                      & (Q(collector_type="STAFF") | _present("remittance_reference")))),
            _check("cod_dispute_reason", ~Q(status__in=["DISPUTED", "REJECTED"]) | ~Q(discrepancy_reason="")),
        ]

    # Save Enforcement
    def save(self, **kwargs):
        raise ValidationError("Use the COD collection service.")

    def _save_financial_state(self):
        return super().save()

    # Model Validation
    def clean(self):
        super().clean()
        payment = _linked_payment(self)
        _require(payment.method == PaymentMethod.COD and self.expected_amount == payment.amount
                 and self.currency == payment.currency, "Collection does not match COD payment.")
        if self.status == CollectionStatus.RECORDED:
            _require(not self.verified_at and not self.reconciled_at, "Recorded collection cannot be verified.")
        if self.status == CollectionStatus.VERIFIED:
            _require(not self.reconciled_at, "Unexpected reconciliation timestamp.")


# Refund Source
class RefundSource(models.TextChoices):
    RETURN = "RETURN"
    ORDER_CANCELLATION = "ORDER_CANCELLATION"
    PARTIAL_CANCELLATION = "PARTIAL_CANCELLATION"
    EXTRA_CAPTURE = "EXTRA_CAPTURE"  # includes duplicate captures
    LATE_CAPTURE = "LATE_CAPTURE"
    PAYMENT_RECONCILIATION = "PAYMENT_RECONCILIATION"


# Refund Reference
def refund_reference():
    return "mmr_" + uuid4().hex


# Refund Request & Immutable Financial Ledger Entry
class Refund(_RequestEvidence):
    """Shared ledger. Marketplace amounts reserve a verified capture at insert.

    Source references are canonical UUIDs of the return, cancelled order or
    cancelled suborder, or the non-settling capture under reconciliation.
    COD needs separate verified collection and payout evidence before support.
    """
    Status = RefundStatus
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT, related_name="refunds",
                                null=True, blank=True)
    refund_number = models.CharField(max_length=40, unique=True, default=refund_reference, editable=False)
    return_request = models.ForeignKey("orders.ReturnRequest", models.PROTECT, null=True, blank=True,
                                       related_name="refunds")
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, null=True, blank=True,
                                  related_name="+")
    closure_reason = models.CharField(max_length=255, null=True, blank=True)

    # Approval is for this exact immutable request. Smaller amounts need a new request.
    @property
    def approved_amount(self):
        return self.amount if self.approved_at else None

    @property
    def successfully_refunded_amount(self):
        return self.amount if self.status == RefundStatus.PROCESSED else Decimal("0.00")

    channel = models.CharField(max_length=24, choices=RefundChannel.choices)
    gateway = _optional(32)
    gateway_mode = models.CharField(max_length=8, choices=GatewayMode.choices, null=True, blank=True)
    gateway_refund_id = _optional()
    amount = _money()
    amount_minor = models.BigIntegerField()
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=32, choices=RefundStatus.choices, default=RefundStatus.REQUESTED)
    reason_code = models.CharField(max_length=50, validators=[_code])
    reason = models.TextField()
    source_type = models.CharField(max_length=32, validators=[_code])
    source_reference = models.CharField(max_length=100)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                     related_name="requested_refunds")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="approved_refunds")
    requested_at = models.DateTimeField()
    approved_at = _time()
    processed_at = _time()
    failed_at = _time()
    reconciliation_required = models.BooleanField(default=False)

    frozen = _RequestEvidence.frozen + ("payment_id", "attempt_id", "return_request_id", "refund_number", "channel", "gateway",
                                        "gateway_mode", "amount", "amount_minor", "currency", "reason_code",
                                        "reason", "source_type", "source_reference", "requested_by_id", "requested_at")
    write_once = ("closed_by_id", "closure_reason", "gateway_refund_id", "approved_by_id", "approved_at", "processed_at", "failed_at")

    class Meta:
        indexes = [
            models.Index(fields=["payment", "status"]),
            models.Index(fields=["attempt", "status"]),
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["source_type", "source_reference"]),
            models.Index(fields=["reconciliation_required", "updated_at"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["payment", "idempotency_key"], name="refund_request_uniq"),
            _external_unique("refund_provider_id_uniq", "gateway_refund_id"),
            _minor("refund_minor_exact"),
            _check("refund_valid", Q(status__in=RefundStatus.values, amount__gt=0)
                   & ~Q(refund_number="") & ~Q(idempotency_key="") & ~Q(request_fingerprint="")),
            _check("refund_channel", (_gateway & Q(channel="ORIGINAL_GATEWAY", attempt__isnull=False))
                   | Q(channel="MANUAL", gateway__isnull=True, gateway_mode__isnull=True,
                       gateway_refund_id__isnull=True, attempt__isnull=True)),
            _check("refund_approval", (Q(approved_at__isnull=True, approved_by__isnull=True)
                   & Q(status__in=["REQUESTED", "CANCELLED", "REJECTED"]))
                   | (_present("approved_at", "approved_by") & Q(approved_at__gte=F("requested_at"))
                      & ~Q(status__in=["REQUESTED", "REJECTED"]))),
            _check("refund_processed", (~Q(status="PROCESSED") & Q(processed_at__isnull=True))
                   | (Q(status="PROCESSED", processed_at__gte=F("approved_at")) & _present("processed_at")
                      & (Q(channel="MANUAL") | _present("gateway_refund_id")))),
            _check("refund_failed", (Q(status="FAILED") & _present("failed_at"))
                   | (Q(failed_at__isnull=True) & ~Q(status="FAILED"))),
            _check("refund_unknown", ~Q(status="UNKNOWN") | Q(reconciliation_required=True)),
        ]

    # Model Validation
    def clean(self):
        super().clean()
        payment = _linked_payment(self)
        if payment.order.order_scope == Order.Scope.MARKETPLACE:
            _require(self.channel == RefundChannel.ORIGINAL_GATEWAY and self.source_type in RefundSource.values,
                     "Marketplace refunds require a supported online source.")
            _require((self.source_type == RefundSource.RETURN) == bool(self.return_request_id),
                     "Return linkage must match the refund source.")
            _require(self.currency == payment.currency, "Refund currency mismatch.")
            source_id = {
                RefundSource.RETURN: self.return_request_id,
                RefundSource.ORDER_CANCELLATION: payment.order_id,
            }.get(self.source_type, self.attempt_id)
            if self.source_type != RefundSource.PARTIAL_CANCELLATION:
                _require(self.source_reference == str(source_id), "Refund source reference mismatch.")
            if self._state.adding:
                _require(self.status == RefundStatus.REQUESTED, "Refund must start as requested.")
        if self.channel == RefundChannel.ORIGINAL_GATEWAY:
            _match_gateway(self, payment)
            capture = PaymentAttempt.objects.filter(pk=self.attempt_id, payment=payment,
                                                    status=AttemptStatus.CAPTURED).first()
            _require(capture and capture.gateway_verified_at and capture.observed_currency == self.currency
                     and isinstance(self.amount_minor, int) and self.amount_minor <= capture.observed_amount_minor,
                     "Refund must match a verified capture and its observed value.")
            if payment.order.order_scope == Order.Scope.MARKETPLACE:
                recovery = self.source_type in (
                    RefundSource.EXTRA_CAPTURE, RefundSource.LATE_CAPTURE, RefundSource.PAYMENT_RECONCILIATION,
                )
                _require(capture.is_settlement != recovery and (not recovery or capture.reconciliation_required),
                         "Refund source does not match the capture role.")
        else:
            _require(payment.method == PaymentMethod.COD and self.currency == payment.currency
                     and isinstance(self.amount, Decimal) and self.amount <= payment.captured_amount, "Invalid manual COD refund.")


# Refund Record
class _RefundRecord(_Evidence):
    """Append-only marketplace refund evidence."""

    class Meta:
        abstract = True

    # Save Enforcement
    def save(self, **kwargs):
        if not self._state.adding:
            raise ValidationError("Refund evidence is append-only.")
        super().save(**kwargs)


# Seller- & Item-Level Refund Attribution
class RefundAllocation(_RefundRecord):
    """Seller attribution in the parent refund currency. No live catalog lookups."""
    refund = models.ForeignKey(Refund, models.PROTECT, related_name="allocations", db_index=False)
    suborder = models.ForeignKey("orders.VendorSubOrder", models.PROTECT, related_name="refund_allocations")
    order_item = models.ForeignKey("orders.OrderItem", models.PROTECT, null=True, blank=True,
                                   related_name="refund_allocations")
    return_item = models.ForeignKey("orders.ReturnItem", models.PROTECT, null=True, blank=True,
                                    related_name="refund_allocations")
    quantity = models.PositiveIntegerField(default=0)
    product_amount = _money(default=Decimal("0"))
    tax_amount = _money(default=Decimal("0"))
    shipping_amount = _money(default=Decimal("0"))
    shipping_tax = _money(default=Decimal("0"))
    coupon_discount = _money(default=Decimal("0"))
    amount = _money()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["refund", "order_item"], name="rf_line_once"),
            models.UniqueConstraint(fields=["refund", "suborder"], condition=Q(order_item__isnull=True),
                                    name="rf_shipping_once"),
            _check("rf_allocation_nonnegative", Q(product_amount__gte=0, tax_amount__gte=0,
                   shipping_amount__gte=0, shipping_tax__gte=0, coupon_discount__gte=0, amount__gt=0)),
            _check("rf_allocation_kind",
                   Q(order_item__isnull=True, return_item__isnull=True, quantity=0, product_amount=0,
                     tax_amount=0, coupon_discount=0)
                   | Q(order_item__isnull=False, quantity__gt=0, shipping_amount=0, shipping_tax=0)),
            _check("rf_allocation_total", Q(amount=Round(F("product_amount") + F("tax_amount")
                   + F("shipping_amount") + F("shipping_tax") - F("coupon_discount"), 2))),
        ]


# Single Dispatch Intent Per Refund Authorization
class RefundAttempt(_RefundRecord):
    """One dispatch intent per authorization. Transport retries reuse this identity.

    Gateway, payment identifier, currency and amount derive from refund.attempt
    and refund. A confirmed failure requires a fresh authorization to try again.
    """
    refund = models.OneToOneField(Refund, models.PROTECT, related_name="dispatch")
    account_ref = models.CharField(max_length=80, validators=[_code])
    provider_key = models.CharField(max_length=128, null=True, blank=True, validators=[_code])
    request_fingerprint = models.CharField(max_length=64, validators=[_digest])
    initiated_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    initiated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["refund", "id"], name="rf_attempt_pair_uniq"),
            models.UniqueConstraint(fields=["account_ref", "provider_key"], condition=Q(provider_key__isnull=False),
                                    name="rf_provider_request_once"),
            _check("rf_intent_identity", Q(request_fingerprint__regex=r"^[0-9a-f]{64}$",
                   account_ref__regex=r"^[A-Za-z0-9_.:-]+$")
                   & (Q(provider_key__isnull=True) | Q(provider_key__regex=r"^[A-Za-z0-9_.:-]+$"))),
        ]

    @property
    def status(self):
        return self.refund.status


# Append-Only Provider Refund Observations
class RefundReconciliation(_RefundRecord):
    """Normalized observations. Only verified provider reads can finalize an intent."""
    class Source(models.TextChoices):
        PROVIDER_READ = "PROVIDER_READ"
        SUBMISSION = "SUBMISSION"
        TRANSPORT = "TRANSPORT"
        WEBHOOK = "WEBHOOK"

    attempt = models.ForeignKey(RefundAttempt, models.PROTECT, related_name="observations", db_index=False)
    event_reference = models.CharField(max_length=128, validators=[_code])
    source = models.CharField(max_length=20, choices=Source)
    outcome = models.CharField(max_length=16, choices=[(x, x) for x in ("UNKNOWN", "PENDING", "FAILED", "PROCESSED")])
    observed_payment_id = _optional()
    observed_amount_minor = models.PositiveBigIntegerField(null=True, blank=True)
    observed_currency = _optional(3)
    gateway_refund_id = _optional()
    failure_code = models.CharField(max_length=100, blank=True, validators=[_code])
    observed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["attempt", "event_reference"], name="rf_observation_once"),
            _check("rf_observation_data", Q(source__in=["PROVIDER_READ", "SUBMISSION", "TRANSPORT", "WEBHOOK"],
                   outcome__in=["UNKNOWN", "PENDING", "FAILED", "PROCESSED"],
                   event_reference__regex=r"^[A-Za-z0-9_.:-]+$", failure_code__regex=r"^[A-Za-z0-9_.:-]*$")
                   & (Q(gateway_refund_id__isnull=True) | Q(gateway_refund_id__regex=r"^[A-Za-z0-9_.:-]+$"))),
            _check("rf_confirm_final", Q(outcome__in=["UNKNOWN", "PENDING"])
                   | Q(source="PROVIDER_READ", gateway_refund_id__isnull=False)),
            _check("rf_transport_unknown", ~Q(source="TRANSPORT") | Q(outcome="UNKNOWN")),
            _check("rf_failure_reason", ~Q(outcome="FAILED") | ~Q(failure_code="")),
        ]
        indexes = [models.Index(fields=["attempt", "-observed_at"], name="rf_latest_observation")]


# Trigger-Generated Refund Status Audit Trail
class RefundStatusHistory(_RefundRecord):
    """Written only by the PostgreSQL status trigger."""
    refund = models.ForeignKey(Refund, models.PROTECT, related_name="history", db_index=False)
    attempt = models.ForeignKey(RefundAttempt, models.PROTECT, related_name="history", null=True, blank=True)
    previous_status = models.CharField(max_length=32, blank=True, choices=RefundStatus)
    new_status = models.CharField(max_length=32, choices=RefundStatus)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, null=True, blank=True, related_name="+")
    reason = models.CharField(max_length=255)
    event_source = models.CharField(max_length=24)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["refund", "created_at", "id"], name="rf_history_time")]

    # Save Enforcement
    def save(self, **kwargs):
        raise ValidationError("Refund history is generated by the database.")
