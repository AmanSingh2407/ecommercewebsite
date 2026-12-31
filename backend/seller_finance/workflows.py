"""Internal preparation commands. Release, payout approval and dispatch stay disabled."""
import re
from datetime import datetime

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from catalog.models import validate_iso_4217_currency
from orders.marketplace_services import _require_admin_perm
from vendors.models import BankState, KYCState, Vendor, VendorBankAccount, VendorStatus

from .models import (
    LedgerAccount, LedgerBalanceClassification, LedgerEntry, PayoutAttempt, PayoutReconciliation, PayoutRequest,
    SellerSettlement, SettlementItem, SettlementStatus, Side,
)
from .services import _code, _uuid, amount_to_minor


def _require_guards():
    if connection.vendor != "postgresql":
        raise ValidationError("FIN-2 preparation requires PostgreSQL guards.")


def _reason(value, limit=160):
    if not isinstance(value, str) or not value.strip() or not value.strip().isprintable() or len(value.strip()) > limit:
        raise ValidationError("A normalized reason or reference is required.")
    return value.strip()


# Classify Balance Account
def classify_balance_account(*, actor, account_id, bucket, decision_reference):
    operator = _require_admin_perm(actor, "finance.balance.classify")
    _require_guards()
    row = LedgerBalanceClassification(
        account=LedgerAccount.objects.get(pk=_uuid(account_id), vendor_id__isnull=False, normal_side=Side.CREDIT),
        bucket=bucket, decision_reference=_reason(decision_reference, 128), recorded_by=operator,
    )
    row.full_clean()
    row.save()
    return row


# Prepare Settlement Draft
@transaction.atomic
def prepare_settlement_draft(*, actor, vendor_id, cycle_id, entity_code, currency,
                             period_start, cutoff, entry_ids, reason):
    operator = _require_admin_perm(actor, "finance.settlement.prepare")
    _require_guards()
    vendor_id, cycle_id = _uuid(vendor_id), _uuid(cycle_id)
    entity_code, currency = _code(entity_code), validate_iso_4217_currency(currency)
    if (any(not isinstance(value, datetime) or timezone.is_naive(value) for value in (period_start, cutoff))
            or cutoff <= period_start):
        raise ValidationError("An aware, increasing settlement period is required.")
    entry_ids = [_uuid(value) for value in entry_ids]
    if not entry_ids or len(set(entry_ids)) != len(entry_ids):
        raise ValidationError("Supply distinct original ledger entries.")
    draft, created = SellerSettlement.objects.get_or_create(
        vendor_id=vendor_id, cycle_id=cycle_id,
        defaults=dict(entity_code=entity_code, currency=currency, period_start=period_start, cutoff=cutoff,
                      changed_by=operator, change_reason=_reason(reason)),
    )
    if not created:
        if ((draft.entity_code, draft.currency, draft.period_start, draft.cutoff) !=
                (entity_code, currency, period_start, cutoff)
                or set(draft.items.values_list("entry_id", flat=True)) != set(entry_ids)):
            raise ValidationError("Settlement cycle replay conflicts with its original draft.")
        return draft
    entries = LedgerEntry.objects.filter(
        pk__in=entry_ids, account__vendor_id=vendor_id, transaction__vendor_id=vendor_id,
        transaction__sealed=True, transaction__suborder_id__isnull=False,
        transaction__entity_code=entity_code, transaction__currency=currency,
        transaction__recorded_at__gte=period_start, transaction__recorded_at__lt=cutoff,
    ).order_by("pk").values_list("pk", "transaction__suborder_id")
    items = [SettlementItem(settlement=draft, entry_id=entry_id, suborder_id=suborder_id)
             for entry_id, suborder_id in entries]
    if len(items) != len(entry_ids):
        raise ValidationError("One or more source entries are outside the draft's scope.")
    SettlementItem.objects.bulk_create(items)
    return draft


# Transition Settlement
@transaction.atomic
def transition_settlement(*, actor, settlement_id, target, reason):
    operator = _require_admin_perm(actor, "finance.settlement.review")
    # Keep approval/release disabled until management signs off FIN-3 through FIN-6 policies.
    if target not in (SettlementStatus.IN_REVIEW, SettlementStatus.CANCELLED):
        raise ValidationError("Settlement approval and release are disabled.")
    _require_guards()
    reason = _reason(reason)
    row = SellerSettlement.objects.select_for_update().get(pk=_uuid(settlement_id))
    if row.status == target:
        if row.changed_by_id != operator.pk or row.change_reason != reason:
            raise ValidationError("Settlement transition replay conflicts with the original decision.")
        return row
    if (row.status not in (SettlementStatus.DRAFT, SettlementStatus.IN_REVIEW)
            or (target == SettlementStatus.IN_REVIEW and not row.items.exists())):
        raise ValidationError("Settlement transition is unavailable.")
    SellerSettlement.objects.filter(pk=row.pk).update(status=target, changed_by=operator, change_reason=reason)
    row.refresh_from_db()
    return row


# Validate Payout Eligibility
def validate_payout_eligibility(*, vendor_id, bank_account_id, now=None):
    """Verify payout beneficiary eligibility (FIN-GAP-01).

    Reused at draft preparation AND required to be revalidated immediately
    before any future payout execution. Does not execute payouts.
    """
    ts = now or timezone.now()
    eligible = (
        VendorBankAccount.objects.filter(
            pk=bank_account_id,
            kyc__vendor_id=vendor_id,
            state=BankState.VERIFIED,
            kyc__state=KYCState.APPROVED,
            kyc__vendor__status=VendorStatus.ACTIVE,
        )
        .filter(Q(kyc__valid_until__isnull=True) | Q(kyc__valid_until__gt=ts))
        .exists()
    )
    if not eligible:
        raise ValidationError(
            "Payout requires an ACTIVE vendor, APPROVED non-expired KYC, and VERIFIED vendor-owned bank account."
        )


# Prepare Payout
@transaction.atomic
def prepare_payout(*, actor, vendor_id, intent_id, idempotency_key, bank_account_id, entity_code, currency, amount):
    operator = _require_admin_perm(actor, "finance.payout.prepare")
    _require_guards()
    vendor_id, intent_id, bank_account_id = map(_uuid, (vendor_id, intent_id, bank_account_id))
    key = _reason(idempotency_key, 128)
    entity_code, currency, minor = _code(entity_code), validate_iso_4217_currency(currency), amount_to_minor(amount)
    Vendor.objects.select_for_update().get(pk=vendor_id)
    prior = list(PayoutRequest.objects.filter(vendor_id=vendor_id).filter(
        Q(intent_id=intent_id) | Q(idempotency_key=key))[:2])
    if prior:
        saved = prior[0]
        if (len(prior) != 1 or
                (saved.intent_id, saved.idempotency_key, saved.bank_account_id, saved.entity_code,
                 saved.currency, saved.amount_minor) != (intent_id, key, bank_account_id, entity_code, currency, minor)):
            raise ValidationError("Payout replay conflicts with the original draft.")
        return saved
    # Block payout preparation unless the vendor is ACTIVE, KYC is APPROVED and
    # non-expired, and the bank account is VERIFIED and owned by that vendor.
    validate_payout_eligibility(vendor_id=vendor_id, bank_account_id=bank_account_id)
    return PayoutRequest.objects.create(
        vendor_id=vendor_id, intent_id=intent_id, idempotency_key=key, bank_account_id=bank_account_id,
        entity_code=entity_code, currency=currency, amount_minor=minor, recorded_by=operator,
    )


# Prepare Payout Attempt
@transaction.atomic
def prepare_payout_attempt(*, actor, payout_id, submission_key):
    operator = _require_admin_perm(actor, "finance.payout.prepare")
    _require_guards()
    key = _uuid(submission_key)
    row, created = PayoutAttempt.objects.get_or_create(
        payout_id=_uuid(payout_id), defaults=dict(submission_key=key, recorded_by=operator),
    )
    if not created and row.submission_key != key:
        raise ValidationError("A prepared payout attempt already exists.")
    return row

# Record Payout UTR
def record_payout_utr(*, actor, attempt_id, evidence_id, utr, observed_at):
    """Attach a trace reference without treating it as proof of transfer."""
    operator = _require_admin_perm(actor, "finance.payout.evidence.record")
    _require_guards()
    reference = _reason(utr, 64).upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{0,63}", reference):
        raise ValidationError("Invalid UTR reference.")
    if not isinstance(observed_at, datetime) or timezone.is_naive(observed_at):
        raise ValidationError("An aware observation timestamp is required.")
    attempt_id = _uuid(attempt_id)
    row, created = PayoutReconciliation.objects.get_or_create(
        evidence_id=_uuid(evidence_id),
        defaults=dict(attempt_id=attempt_id, utr=reference, observed_at=observed_at, recorded_by=operator),
    )
    if not created and (row.attempt_id, row.utr, row.observed_at) != (attempt_id, reference, observed_at):
        raise ValidationError("Payout observation replay conflicts with the original evidence.")
    return row
