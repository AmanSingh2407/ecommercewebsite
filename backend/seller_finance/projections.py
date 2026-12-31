"""Read-only projections of sealed seller-owned ledger entries."""
from datetime import UTC, datetime, time, timedelta

from django.db.models import F, Q, Sum
from rest_framework.exceptions import ValidationError

from .models import LedgerEntry, Side

STATEMENT_LIMIT = 2000


# Minor Display
def minor_display(value):
    value = int(value)
    major, minor = divmod(abs(value), 100)
    return f"{'-' if value < 0 else ''}{major}.{minor:02d}"


# Sealed Seller-Scoped Ledger Query
def seller_entries(vendor_id):
    return LedgerEntry.objects.filter(
        transaction__sealed=True, transaction__vendor_id=vendor_id, account__vendor_id=vendor_id,
        transaction__currency=F("account__currency"), transaction__entity_code=F("account__entity_code"),
    )


# Multi-Currency Balance Bucket Projection
def project_balances(*, vendor_id, currency=None):
    entries = seller_entries(vendor_id)
    if currency:
        entries = entries.filter(account__currency=currency)
    rows = entries.values(
        "account_id", "account__currency", "account__entity_code", "account__code",
        "account__normal_side", "account__balance_classification__bucket",
    ).annotate(
        debit_minor=Sum("amount_minor", filter=Q(side=Side.DEBIT), default=0),
        credit_minor=Sum("amount_minor", filter=Q(side=Side.CREDIT), default=0),
    ).order_by("account__entity_code", "account__currency", "account__code", "account_id")
    grouped = {}
    for row in rows:
        entity, curr = row["account__entity_code"], row["account__currency"]
        group = grouped.setdefault((entity, curr), dict(entity_code=entity, currency=curr, accounts=[], buckets={}))
        debit, credit = int(row["debit_minor"]), int(row["credit_minor"])
        normal_side = row["account__normal_side"]
        net = credit - debit if normal_side == Side.CREDIT else debit - credit
        bucket = row["account__balance_classification__bucket"]
        group["accounts"].append(dict(code=row["account__code"], normal_side=normal_side, bucket=bucket,
                                      debits=minor_display(debit), credits=minor_display(credit),
                                      recorded_balance=minor_display(net)))
        if bucket is not None:
            group["buckets"][bucket] = group["buckets"].get(bucket, 0) + net
    for group in grouped.values():
        group["buckets"] = {bucket: minor_display(total) for bucket, total in group["buckets"].items()}
    return dict(basis="SEALED_LEDGER", payable_available=False, results=list(grouped.values()))


# UTC Date-Range Ledger Statement Builder
def statement(*, vendor_id, currency, date_from, date_to):
    start = datetime.combine(date_from, time.min, UTC)
    end = datetime.combine(date_to + timedelta(days=1), time.min, UTC)
    rows = list(seller_entries(vendor_id).filter(
        account__currency=currency, transaction__recorded_at__gte=start, transaction__recorded_at__lt=end,
    ).order_by("transaction__recorded_at", "transaction_id", "sequence").values(
        "id", "side", "amount_minor", "transaction_id", "transaction__recorded_at",
        "account__entity_code", "account__code",
    )[:STATEMENT_LIMIT + 1])
    if len(rows) > STATEMENT_LIMIT:
        raise ValidationError("Statement exceeds 2,000 entries. Request a shorter date range.")
    entries, totals = [], {}
    for row in rows:
        entity = row["account__entity_code"]
        turnover = totals.setdefault(entity, {Side.DEBIT: 0, Side.CREDIT: 0})
        turnover[row["side"]] += row["amount_minor"]
        entries.append(dict(
            entry_id=row["id"], transaction_id=row["transaction_id"], entity_code=entity,
            account_code=row["account__code"], recorded_at=row["transaction__recorded_at"].astimezone(UTC),
            side=row["side"], amount=minor_display(row["amount_minor"]),
        ))
    return dict(
        basis="SEALED_LEDGER", payable_available=False, currency=currency, date_from=date_from, date_to=date_to,
        totals=[dict(entity_code=entity, debits=minor_display(values[Side.DEBIT]),
                     credits=minor_display(values[Side.CREDIT])) for entity, values in sorted(totals.items())],
        entries=entries,
    )

