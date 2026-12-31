from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from core.models import UUIDModel

MAX_MINOR = 10**18 - 1
CODE = r"^[a-z][a-z0-9_.-]{0,63}$"
CURRENCY = r"^[A-Z]{3}$"


# Immutable Finance Record
class ImmutableFinanceRecord(UUIDModel):
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True

    # Save Enforcement
    def save(self, **kwargs):
        if not self._state.adding:
            raise ValidationError("Financial evidence is immutable.")
        kwargs["force_insert"] = True
        super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Financial evidence cannot be deleted.")


# Commission Rule Identity
class CommissionRule(ImmutableFinanceRecord):
    """Stable identifier for a draft configuration series."""

    code = models.CharField(max_length=64, unique=True)
    vendor = models.ForeignKey("vendors.Vendor", models.PROTECT, null=True, blank=True)
    currency = models.CharField(max_length=3)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(code__regex=CODE, currency__regex=CURRENCY),
                                   name="fin_valid_commission_rule"),
        ]


# Immutable Versioned Commission Terms
class CommissionRuleVersion(ImmutableFinanceRecord):
    """Append-only draft terms. The foundation has no publishing or activation path."""

    rule = models.ForeignKey(CommissionRule, models.PROTECT, related_name="versions")
    version = models.PositiveIntegerField()
    effective_from = models.DateTimeField()
    effective_until = models.DateTimeField(null=True, blank=True)
    percentage = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    fixed_minor = models.BigIntegerField(null=True, blank=True)
    basis_code = models.CharField(max_length=64, blank=True)
    fixed_unit_code = models.CharField(max_length=64, blank=True)
    agreement_reference = models.CharField(max_length=128)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["rule", "version"], name="fin_rule_version_once"),
            models.CheckConstraint(condition=Q(version__gt=0, agreement_reference__regex=r"\S")
                                   & (Q(effective_until__isnull=True) | Q(effective_until__gt=F("effective_from"))),
                                   name="fin_rule_version_dates"),
            models.CheckConstraint(condition=(
                (Q(percentage__isnull=True, basis_code="") | Q(percentage__isnull=False, percentage__range=(0, 100), basis_code__regex=CODE))
                & (Q(fixed_minor__isnull=True, fixed_unit_code="")
                   | Q(fixed_minor__isnull=False, fixed_minor__range=(0, MAX_MINOR), fixed_unit_code__regex=CODE))
                & (Q(percentage__isnull=False) | Q(fixed_minor__isnull=False))
            ), name="fin_draft_terms_shape"),
        ]


# Frozen Order-Item Commission Snapshot
class CommissionSnapshot(ImmutableFinanceRecord):
    """Original order-line inputs for future assessment. No calculated charge."""

    order_item = models.OneToOneField("orders.OrderItem", models.PROTECT, related_name="commission_snapshot")
    suborder = models.ForeignKey("orders.VendorSubOrder", models.PROTECT)
    vendor = models.ForeignKey("vendors.Vendor", models.PROTECT)
    currency = models.CharField(max_length=3)
    placed_at = models.DateTimeField()
    inputs = models.JSONField()
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)

    class Meta:
        indexes = [models.Index(fields=["vendor", "currency", "placed_at"], name="fin_snapshot_vendor_time")]
        constraints = [
            models.CheckConstraint(condition=Q(currency__regex=CURRENCY), name="fin_snapshot_currency"),
        ]


# Side
class Side(models.TextChoices):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"


# Currency- & Entity-Scoped Ledger Account
class LedgerAccount(ImmutableFinanceRecord):
    entity_code = models.CharField(max_length=64)
    code = models.CharField(max_length=64)
    vendor = models.ForeignKey("vendors.Vendor", models.PROTECT, null=True, blank=True)
    currency = models.CharField(max_length=3)
    normal_side = models.CharField(max_length=6, choices=Side)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["entity_code", "code", "vendor", "currency"],
                                    condition=Q(vendor__isnull=False), name="fin_account_identity"),
            models.UniqueConstraint(fields=["entity_code", "code", "currency"],
                                    condition=Q(vendor__isnull=True), name="fin_platform_account_identity"),
            models.CheckConstraint(condition=Q(entity_code__regex=CODE, code__regex=CODE,
                                               currency__regex=CURRENCY, normal_side__in=Side.values),
                                   name="fin_account_shape"),
        ]


# Sealed Double-Entry Journal Header
class FinancialTransaction(ImmutableFinanceRecord):
    vendor = models.ForeignKey("vendors.Vendor", models.PROTECT)
    entity_code = models.CharField(max_length=64)
    currency = models.CharField(max_length=3)
    suborder = models.ForeignKey("orders.VendorSubOrder", models.PROTECT, null=True, blank=True)
    source_domain = models.CharField(max_length=64)
    source_id = models.UUIDField()
    effect = models.CharField(max_length=64)
    revision = models.PositiveIntegerField()
    effective_at = models.DateTimeField()
    fingerprint = models.CharField(max_length=64, editable=False)
    sealed = models.BooleanField(default=False, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["vendor", "source_domain", "source_id",
                                            "effect", "revision"], name="fin_event_once"),
            models.CheckConstraint(condition=Q(entity_code__regex=CODE, currency__regex=CURRENCY,
                                               source_domain__regex=CODE, effect__regex=CODE, revision__gt=0,
                                               fingerprint__regex=r"^[0-9a-f]{64}$"), name="fin_event_shape"),
        ]
        indexes = [
            models.Index(fields=["vendor", "-recorded_at", "-id"], name="fin_journal_vendor_time"),
            models.Index(fields=["-recorded_at", "-id"], name="fin_journal_time"),
        ]


# Immutable Double-Entry Journal Line
class LedgerEntry(ImmutableFinanceRecord):
    transaction = models.ForeignKey(FinancialTransaction, models.PROTECT, related_name="entries")
    account = models.ForeignKey(LedgerAccount, models.PROTECT, related_name="entries")
    sequence = models.PositiveIntegerField()
    side = models.CharField(max_length=6, choices=Side)
    amount_minor = models.BigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["transaction", "sequence"], name="fin_entry_sequence"),
            models.CheckConstraint(condition=Q(amount_minor__range=(1, MAX_MINOR), sequence__gt=0,
                                               side__in=Side.values), name="fin_entry_shape"),
        ]

# Balance Bucket
class BalanceBucket(models.TextChoices):
    PENDING = "PENDING"
    AVAILABLE = "AVAILABLE"
    ON_HOLD = "ON_HOLD"
    SETTLED = "SETTLED"


# Ledger Balance Classification
class LedgerBalanceClassification(ImmutableFinanceRecord):
    """Explicit chart mapping. Accounts without evidence remain unclassified."""

    account = models.OneToOneField(LedgerAccount, models.PROTECT, related_name="balance_classification")
    bucket = models.CharField(max_length=10, choices=BalanceBucket)
    decision_reference = models.CharField(max_length=128)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(bucket__in=BalanceBucket.values, decision_reference__regex=r"\S"),
                                   name="fin_balance_classification"),
        ]


# Settlement Status
class SettlementStatus(models.TextChoices):
    DRAFT = "DRAFT"
    IN_REVIEW = "IN_REVIEW"
    CANCELLED = "CANCELLED"


# Settlement Draft & Review Record
class SellerSettlement(ImmutableFinanceRecord):
    vendor = models.ForeignKey("vendors.Vendor", models.PROTECT)
    entity_code = models.CharField(max_length=64)
    currency = models.CharField(max_length=3)
    cycle_id = models.UUIDField()
    period_start = models.DateTimeField()
    cutoff = models.DateTimeField()
    status = models.CharField(max_length=10, choices=SettlementStatus, default=SettlementStatus.DRAFT)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)
    change_reason = models.CharField(max_length=160)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["vendor", "cycle_id"], name="fin_settlement_cycle_once"),
            models.CheckConstraint(condition=Q(currency__regex=CURRENCY, entity_code__regex=CODE,
                                               cutoff__gt=F("period_start"), status__in=SettlementStatus.values,
                                               change_reason__regex=r"\S"), name="fin_settlement_shape"),
        ]
        indexes = [models.Index(fields=["vendor", "-recorded_at", "-id"], name="fin_settlement_seller_time")]


# Settlement Item
class SettlementItem(ImmutableFinanceRecord):
    settlement = models.ForeignKey(SellerSettlement, models.PROTECT, related_name="items")
    entry = models.ForeignKey(LedgerEntry, models.PROTECT)
    suborder = models.ForeignKey("orders.VendorSubOrder", models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["settlement", "entry"], name="fin_settlement_entry_once"),
        ]


# Settlement Status History
class SettlementStatusHistory(ImmutableFinanceRecord):
    settlement = models.ForeignKey(SellerSettlement, models.PROTECT, related_name="history")
    status = models.CharField(max_length=10, choices=SettlementStatus)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)
    reason = models.CharField(max_length=160)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["settlement", "status"], name="fin_settlement_status_once"),
            models.CheckConstraint(condition=Q(status__in=SettlementStatus.values, reason__regex=r"\S"),
                                   name="fin_settlement_history_shape"),
        ]


# Prepared Payout Draft (Execution Disabled)
class PayoutRequest(ImmutableFinanceRecord):
    """Draft preparation evidence. It represents no reserved or transferred money."""

    vendor = models.ForeignKey("vendors.Vendor", models.PROTECT)
    bank_account = models.ForeignKey("vendors.VendorBankAccount", models.PROTECT)
    entity_code = models.CharField(max_length=64)
    currency = models.CharField(max_length=3)
    amount_minor = models.BigIntegerField()
    intent_id = models.UUIDField()
    idempotency_key = models.CharField(max_length=128)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["vendor", "intent_id"], name="fin_payout_intent_once"),
            models.UniqueConstraint(fields=["vendor", "idempotency_key"], name="fin_payout_request_once"),
            models.CheckConstraint(condition=Q(amount_minor__range=(1, MAX_MINOR), currency__regex=CURRENCY,
                                               entity_code__regex=CODE, idempotency_key__regex=r"\S"),
                                   name="fin_payout_shape"),
        ]
        indexes = [models.Index(fields=["vendor", "-recorded_at", "-id"], name="fin_payout_seller_time")]


# Payout Attempt
class PayoutAttempt(ImmutableFinanceRecord):
    """Single prepared dispatch identity. FIN-2 never submits it."""

    payout = models.OneToOneField(PayoutRequest, models.PROTECT, related_name="attempt")
    submission_key = models.UUIDField(unique=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)


# Payout Reconciliation
class PayoutReconciliation(ImmutableFinanceRecord):
    """UTR evidence is an observation and has no financial side effect."""

    attempt = models.ForeignKey(PayoutAttempt, models.PROTECT, related_name="observations")
    evidence_id = models.UUIDField(unique=True)
    utr = models.CharField(max_length=64)
    observed_at = models.DateTimeField()
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(utr__regex=r"^[A-Z0-9][A-Z0-9-]{0,63}$"),
                                   name="fin_payout_utr_shape"),
        ]
