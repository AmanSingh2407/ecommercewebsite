"""Internal finance commands. No payment signals or public write endpoints."""
import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone

from catalog.models import validate_iso_4217_currency
from orders.marketplace_services import _require_admin_perm
from orders.models import OrderItem, OrderScope, VendorSubOrder

from .models import (
    CODE, MAX_MINOR, CommissionRule, CommissionRuleVersion, CommissionSnapshot,
    FinancialTransaction, LedgerAccount, LedgerEntry, Side,
)

RULE_MANAGE = "finance.rule.manage"


def _code(value):
    if not isinstance(value, str) or not re.fullmatch(CODE, value):
        raise ValidationError("Expected a normalized finance code.")
    return value


# UUID
def _uuid(value):
    try:
        return UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Invalid finance reference.") from exc


# Amount To Minor
def amount_to_minor(value):
    """Convert supported two-decimal amounts without rounding or binary floats."""
    if not isinstance(value, (Decimal, str, int)) or isinstance(value, bool):
        raise ValidationError("Use a Decimal amount.")
    try:
        amount = Decimal(value)
        if not amount.is_finite() or not Decimal("0.01") <= amount <= Decimal(MAX_MINOR).scaleb(-2):
            raise InvalidOperation
        numerator, denominator = amount.as_integer_ratio()
        minor, remainder = divmod(numerator * 100, denominator)
        if remainder:
            raise InvalidOperation
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError("Amount must be positive and exactly representable in minor units.") from exc
    return minor


# Validate Posting
def validate_posting(*, vendor_id, entity_code, currency, lines):
    """Validate explicit account, side and amount tuples before creating a journal."""
    legs = []
    seller_leg = False
    for account, side, amount in lines:
        if (account.currency != currency or account.entity_code != entity_code
                or account.vendor_id not in (None, vendor_id)):
            raise ValidationError("Ledger account is outside the transaction scope.")
        if side not in Side.values:
            raise ValidationError("Invalid ledger side.")
        legs.append((account.pk, side, amount_to_minor(amount)))
        seller_leg |= account.vendor_id == vendor_id

    if len({leg[0] for leg in legs}) < 2 or not seller_leg:
        raise ValidationError("Posting requires distinct accounts and a seller leg.")
    net = sum(minor if side == Side.DEBIT else -minor for _, side, minor in legs)
    if net:
        raise ValidationError("Debits and credits must balance.")
    return sorted(legs)


# Post Transaction
@transaction.atomic
def post_transaction(*, vendor_id, entity_code, currency, source_domain, source_id, effect,
                     revision, effective_at, lines, suborder_id=None):
    """Store already-authorized legs. No business event is authorized by FIN-1."""
    if not getattr(settings, "SELLER_FINANCE_INTERNAL_POSTING_ENABLED", False):
        raise ValidationError("Seller finance posting is disabled.")
    if connection.vendor != "postgresql":
        raise ValidationError("Seller finance posting requires PostgreSQL guards.")
    vendor_id, source_id = _uuid(vendor_id), _uuid(source_id)
    entity_code = _code(entity_code)
    currency = validate_iso_4217_currency(currency)
    if type(revision) is not int or not 0 < revision <= 2147483647:
        raise ValidationError("Invalid event revision.")
    if not isinstance(effective_at, datetime) or timezone.is_naive(effective_at):
        raise ValidationError("An aware effective timestamp is required.")
    suborder_id = _uuid(suborder_id) if suborder_id is not None else None
    if suborder_id and not VendorSubOrder.objects.filter(
        pk=suborder_id, vendor_id=vendor_id, currency=currency, order__currency=currency,
        order__order_scope=OrderScope.MARKETPLACE,
    ).exists():
        raise ValidationError("Suborder is outside the transaction scope.")

    # Re-read persistent account lineage rather than trusting caller-supplied models.
    source_lines = [(_uuid(account_id), side, amount) for account_id, side, amount in lines]
    accounts = LedgerAccount.objects.in_bulk({account_id for account_id, _, _ in source_lines})
    if any(account_id not in accounts for account_id, _, _ in source_lines):
        raise ValidationError("Ledger account unavailable.")
    legs = validate_posting(
        vendor_id=vendor_id, currency=currency, entity_code=entity_code,
        lines=[(accounts[account_id], side, amount) for account_id, side, amount in source_lines],
    )
    digest = hashlib.sha256(json.dumps([
        entity_code, currency, str(suborder_id), effective_at.astimezone(UTC).isoformat(),
        [(str(account_id), side, minor) for account_id, side, minor in legs],
    ], separators=(",", ":")).encode()).hexdigest()
    header, created = FinancialTransaction.objects.get_or_create(
        vendor_id=vendor_id, source_domain=_code(source_domain),
        source_id=source_id, effect=_code(effect), revision=revision,
        defaults=dict(entity_code=entity_code, currency=currency, suborder_id=suborder_id,
                      effective_at=effective_at, fingerprint=digest),
    )
    if not created:
        if not header.sealed or header.fingerprint != digest:
            raise ValidationError("Financial event replay conflicts with the original posting.")
        return header

    LedgerEntry.objects.bulk_create([
        LedgerEntry(transaction=header, account_id=account_id, sequence=sequence,
                    side=side, amount_minor=minor)
        for sequence, (account_id, side, minor) in enumerate(legs, 1)
    ])
    FinancialTransaction.objects.filter(pk=header.pk, sealed=False).update(sealed=True)
    header.sealed = True
    return header


# Create Commission Rule
def create_commission_rule(*, actor, code, currency, vendor_id=None):
    _require_admin_perm(actor, RULE_MANAGE)
    rule = CommissionRule(code=_code(code), currency=validate_iso_4217_currency(currency), vendor_id=vendor_id)
    rule.full_clean()
    rule.save()
    return rule


# Record Draft Rule Version
@transaction.atomic
def record_draft_rule_version(*, actor, rule_id, effective_from, agreement_reference,
                              effective_until=None, percentage=None, fixed_minor=None,
                              basis_code="", fixed_unit_code=""):
    operator = _require_admin_perm(actor, RULE_MANAGE)
    rule = CommissionRule.objects.select_for_update().get(pk=_uuid(rule_id))
    dates = [effective_from] if effective_until is None else [effective_from, effective_until]
    if any(not isinstance(value, datetime) or timezone.is_naive(value) for value in dates):
        raise ValidationError("Commission terms require aware effective timestamps.")
    if isinstance(percentage, (float, bool)):
        raise ValidationError("Use a Decimal commission percentage.")
    if fixed_minor is not None and type(fixed_minor) is not int:
        raise ValidationError("Use integer minor units for the fixed commission amount.")
    latest = rule.versions.order_by("-version").values_list("version", flat=True).first()
    row = CommissionRuleVersion(
        rule=rule, version=(latest or 0) + 1, recorded_by=operator, effective_from=effective_from,
        effective_until=effective_until, percentage=percentage, fixed_minor=fixed_minor,
        basis_code=basis_code, fixed_unit_code=fixed_unit_code, agreement_reference=agreement_reference,
    )
    row.full_clean()
    row.save()
    return row


SNAPSHOT_AMOUNTS = ("unit_mrp", "unit_selling_price", "unit_base_price", "unit_tax_amount",
                    "line_subtotal", "line_discount", "line_tax", "line_total", "coupon_discount")


# Record Commission Snapshot
def record_commission_snapshot(*, actor, order_item_id):
    """Freeze known commercial inputs without binding an unapproved commission rule."""
    operator = _require_admin_perm(actor, RULE_MANAGE)
    item = OrderItem.objects.select_related("order", "suborder").filter(
        pk=_uuid(order_item_id), order__order_scope=OrderScope.MARKETPLACE,
    ).first()
    if (not item or not item.suborder or item.suborder.order_id != item.order_id
            or item.suborder.currency != item.order.currency):
        raise ValidationError("Marketplace order line evidence is unavailable.")
    sub = item.suborder
    inputs = {field: format(getattr(item, field), ".2f") for field in SNAPSHOT_AMOUNTS}
    inputs.update(
        quantity=item.quantity, is_tax_inclusive=item.is_tax_inclusive,
        tax_percentage=format(item.tax_percentage, ".2f"), tax_rate_code=item.tax_rate_code,
        coupon_funding_source=item.coupon_funding_source,
        coupon_funded_by_vendor_id=str(item.coupon_funded_by_vendor_id) if item.coupon_funded_by_vendor_id else None,
        commercial_snapshot_version=1,
    )
    snapshot, _ = CommissionSnapshot.objects.get_or_create(
        order_item=item, defaults=dict(suborder=sub, vendor_id=sub.vendor_id, currency=sub.currency,
                                      placed_at=item.order.placed_at, inputs=inputs, recorded_by=operator),
    )
    return snapshot
