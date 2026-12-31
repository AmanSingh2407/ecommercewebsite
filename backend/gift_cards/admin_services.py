"""Admin Gift Card Management & Read-Only Reconciliation Services (FE-1F Phase 3).

Strict unaffiliated non-superuser RBAC (zero superuser bypass, zero vendor
affiliation). Reuses Phase 1 ``gift_cards.models`` & ``gift_cards.services``,
plus ``django.contrib.admin.models.LogEntry`` for append-only admin audit logs.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from uuid import UUID

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Count, Q, Sum

from accounts.models import User
from authorization.services import has_permission
from gift_cards import services as gc
from gift_cards.models import (
    GiftCard,
    GiftCardPurchase,
    GiftCardPurchaseStatus,
    GiftCardStatus,
    GiftCardTransaction,
)
from vendors.models import VendorMembership

PERM_GC_VIEW = "gift_cards.card.view"
PERM_GC_MANAGE = "gift_cards.card.manage"
PERM_GC_RECONCILE = "gift_cards.reconciliation.view"
AUDIT_MODULE = "admin_gift_cards"

CARD_ORDERINGS = {
    "created_at": ("created_at", "id"),
    "-created_at": ("-created_at", "-id"),
    "expires_at": ("expires_at", "id"),
    "-expires_at": ("-expires_at", "-id"),
    "available_balance_minor": ("available_balance_minor", "id"),
    "-available_balance_minor": ("-available_balance_minor", "-id"),
    "status": ("status", "id"),
    "-status": ("-status", "-id"),
}

PURCHASE_ORDERINGS = {
    "created_at": ("created_at", "id"),
    "-created_at": ("-created_at", "-id"),
    "amount_minor": ("amount_minor", "id"),
    "-amount_minor": ("-amount_minor", "-id"),
    "status": ("status", "id"),
    "-status": ("-status", "-id"),
}


# Require Gift Card Admin Perm
def require_gift_card_admin_perm(actor, perm_code: str) -> User:
    """Enforce unaffiliated active non-superuser RBAC admin access."""
    if not actor or not getattr(actor, "is_authenticated", False):
        raise gc.GiftCardError("Authentication required.", code="auth_required")
    db_actor = User.objects.filter(pk=actor.pk).first()
    if (
        db_actor is None
        or not db_actor.is_active
        or db_actor.status != User.AccountStatus.ACTIVE
    ):
        raise gc.GiftCardError("Active administrator account required.", code="access_denied")
    if db_actor.is_superuser:
        raise gc.GiftCardError(
            "Superuser bypass is not allowed for gift card administration.",
            code="access_denied",
        )
    if VendorMembership.objects.filter(user_id=db_actor.pk, revoked_at__isnull=True).exists():
        raise gc.GiftCardError(
            "Vendor-affiliated accounts cannot access gift card administration.",
            code="access_denied",
        )
    if not has_permission(db_actor, perm_code):
        raise gc.GiftCardError(
            "Missing required gift card administration permission.",
            code="access_denied",
        )
    return db_actor


# Date Bounds
def _date_bounds(date_from: date | None, date_to: date | None):
    from django.utils import timezone

    tz = timezone.get_current_timezone()
    start_dt = (
        timezone.make_aware(datetime.combine(date_from, time.min), tz)
        if date_from is not None
        else None
    )
    end_dt = (
        timezone.make_aware(datetime.combine(date_to + timedelta(days=1), time.min), tz)
        if date_to is not None
        else None
    )
    return start_dt, end_dt


# Record Audit Log
def _record_audit_log(
    *,
    actor: User,
    card: GiftCard,
    action: str,
    previous_status: str,
    new_status: str,
    reason: str,
) -> None:
    payload = {
        "module": AUDIT_MODULE,
        "action": action,
        "previous_status": previous_status,
        "new_status": new_status,
        "reason": reason,
    }
    LogEntry.objects.create(
        user_id=actor.pk,
        content_type=ContentType.objects.get_for_model(GiftCard),
        object_id=str(card.pk),
        object_repr=card.serial_number,
        action_flag=CHANGE,
        change_message=json.dumps(payload, separators=(",", ":")),
    )


# Get Audit History
def _get_audit_history(card_id: UUID) -> list[dict]:
    ct = ContentType.objects.get_for_model(GiftCard)
    entries = (
        LogEntry.objects.filter(content_type=ct, object_id=str(card_id))
        .order_by("-action_time", "-id")[:50]
    )
    history = []
    for entry in entries:
        try:
            data = json.loads(entry.change_message)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict) and data.get("module") == AUDIT_MODULE:
            history.append({
                "action": data.get("action", ""),
                "previous_status": data.get("previous_status", ""),
                "new_status": data.get("new_status", ""),
                "reason": data.get("reason", ""),
                "actor_id": entry.user_id,
                "acted_at": entry.action_time,
            })
    return history


# Serialize Card Summary
def _serialize_card_summary(card: GiftCard) -> dict:
    return {
        "id": card.pk,
        "serial_number": card.serial_number,
        "masked_code": card.masked_code,
        "currency": card.currency,
        "initial_amount_minor": card.initial_amount_minor,
        "available_balance_minor": card.available_balance_minor,
        "reserved_balance_minor": card.reserved_balance_minor,
        "status": card.status,
        "purchase_id": card.purchase_id,
        "original_purchaser_id": card.original_purchaser_id,
        "claimed_by_id": card.claimed_by_id,
        "claimed_at": card.claimed_at,
        "activated_at": card.activated_at,
        "expires_at": card.expires_at,
        "suspended_at": card.suspended_at,
        "suspension_reason": card.suspension_reason,
        "has_pin": bool(card.pin_hash),
        "created_at": card.created_at,
        "updated_at": card.updated_at,
    }


def _serialize_card_detail(card: GiftCard) -> dict:
    payload = _serialize_card_summary(card)
    payload["audit_history"] = _get_audit_history(card.pk)
    return payload


# Serialize Purchase
def _serialize_purchase(purchase: GiftCardPurchase, *, include_card: bool = False) -> dict:
    data = {
        "id": purchase.pk,
        "purchase_number": purchase.purchase_number,
        "purchaser_id": purchase.purchaser_id,
        "payment_id": purchase.payment_id,
        "currency": purchase.currency,
        "amount_minor": purchase.amount_minor,
        "delivery_mode": purchase.delivery_mode,
        "recipient_email": purchase.recipient_email,
        "status": purchase.status,
        "expires_at": purchase.expires_at,
        "activated_at": purchase.activated_at,
        "cancelled_at": purchase.cancelled_at,
        "created_at": purchase.created_at,
        "updated_at": purchase.updated_at,
    }
    if include_card:
        card = GiftCard.objects.filter(purchase_id=purchase.pk).first()
        data["gift_card"] = _serialize_card_summary(card) if card is not None else None
    return data


# Serialize Tx
def _serialize_tx(tx: GiftCardTransaction) -> dict:
    return {
        "id": tx.pk,
        "sequence": tx.sequence,
        "tx_type": tx.tx_type,
        "currency": tx.currency,
        "amount_minor": tx.amount_minor,
        "available_delta_minor": tx.available_delta_minor,
        "reserved_delta_minor": tx.reserved_delta_minor,
        "available_after_minor": tx.available_after_minor,
        "reserved_after_minor": tx.reserved_after_minor,
        "source_domain": tx.source_domain,
        "source_id": tx.source_id,
        "actor_id": tx.actor_id,
        "reason": tx.reason,
        "recorded_at": tx.recorded_at,
    }


# List Admin Gift Cards
def list_admin_gift_cards(actor, filters: dict) -> dict:
    require_gift_card_admin_perm(actor, PERM_GC_VIEW)
    qs = GiftCard.objects.select_related("original_purchaser", "claimed_by")

    if status_filter := filters.get("status"):
        qs = qs.filter(status=status_filter)
    if currency := filters.get("currency"):
        qs = qs.filter(currency=currency.upper())
    if customer_id := filters.get("customer_id"):
        qs = qs.filter(Q(claimed_by_id=customer_id) | Q(original_purchaser_id=customer_id))
    if search := (filters.get("search") or "").strip():
        qs = qs.filter(
            Q(serial_number__icontains=search)
            | Q(code_last4__iexact=search)
            | Q(claimed_by__email__icontains=search)
            | Q(original_purchaser__email__icontains=search)
        )
    start_dt, end_dt = _date_bounds(filters.get("created_from"), filters.get("created_to"))
    if start_dt is not None:
        qs = qs.filter(created_at__gte=start_dt)
    if end_dt is not None:
        qs = qs.filter(created_at__lt=end_dt)

    ordering = filters.get("ordering") or "-created_at"
    qs = qs.order_by(*CARD_ORDERINGS.get(ordering, ("-created_at", "-id")))

    page = filters["page"]
    page_size = filters["page_size"]
    total = qs.count()
    offset = (page - 1) * page_size
    rows = list(qs[offset : offset + page_size])
    return {
        "count": total,
        "page": page,
        "page_size": page_size,
        "results": [_serialize_card_summary(c) for c in rows],
    }


# Get Admin Gift Card Detail
def get_admin_gift_card_detail(actor, card_id: UUID) -> dict:
    require_gift_card_admin_perm(actor, PERM_GC_VIEW)
    card = GiftCard.objects.filter(pk=card_id).first()
    if card is None:
        raise gc.GiftCardError("Gift card not found.", code="card_not_found")
    return _serialize_card_detail(card)


# List Admin Gift Card Transactions
def list_admin_gift_card_transactions(actor, card_id: UUID, filters: dict) -> dict:
    require_gift_card_admin_perm(actor, PERM_GC_VIEW)
    if not GiftCard.objects.filter(pk=card_id).exists():
        raise gc.GiftCardError("Gift card not found.", code="card_not_found")
    qs = GiftCardTransaction.objects.filter(gift_card_id=card_id).order_by("-sequence")
    page = filters["page"]
    page_size = filters["page_size"]
    total = qs.count()
    offset = (page - 1) * page_size
    rows = list(qs[offset : offset + page_size])
    return {
        "count": total,
        "page": page,
        "page_size": page_size,
        "results": [_serialize_tx(t) for t in rows],
    }


# List Admin Gift Card Purchases
def list_admin_gift_card_purchases(actor, filters: dict) -> dict:
    require_gift_card_admin_perm(actor, PERM_GC_VIEW)
    qs = GiftCardPurchase.objects.select_related("purchaser")

    if status_filter := filters.get("status"):
        qs = qs.filter(status=status_filter)
    if currency := filters.get("currency"):
        qs = qs.filter(currency=currency.upper())
    if customer_id := filters.get("customer_id"):
        qs = qs.filter(purchaser_id=customer_id)
    if search := (filters.get("search") or "").strip():
        qs = qs.filter(
            Q(purchase_number__icontains=search)
            | Q(purchaser__email__icontains=search)
            | Q(recipient_email__icontains=search)
        )
    start_dt, end_dt = _date_bounds(filters.get("created_from"), filters.get("created_to"))
    if start_dt is not None:
        qs = qs.filter(created_at__gte=start_dt)
    if end_dt is not None:
        qs = qs.filter(created_at__lt=end_dt)

    ordering = filters.get("ordering") or "-created_at"
    qs = qs.order_by(*PURCHASE_ORDERINGS.get(ordering, ("-created_at", "-id")))

    page = filters["page"]
    page_size = filters["page_size"]
    total = qs.count()
    offset = (page - 1) * page_size
    rows = list(qs[offset : offset + page_size])
    return {
        "count": total,
        "page": page,
        "page_size": page_size,
        "results": [_serialize_purchase(p) for p in rows],
    }


# Get Admin Gift Card Purchase Detail
def get_admin_gift_card_purchase_detail(actor, purchase_id: UUID) -> dict:
    require_gift_card_admin_perm(actor, PERM_GC_VIEW)
    purchase = GiftCardPurchase.objects.filter(pk=purchase_id).first()
    if purchase is None:
        raise gc.GiftCardError("Gift card purchase not found.", code="purchase_not_found")
    return _serialize_purchase(purchase, include_card=True)


# Get Admin Gift Card Stats
def get_admin_gift_card_stats(actor, filters: dict) -> dict:
    require_gift_card_admin_perm(actor, PERM_GC_RECONCILE)
    qs = GiftCard.objects.all()
    if currency := filters.get("currency"):
        qs = qs.filter(currency=currency.upper())

    counts = qs.aggregate(
        total_cards=Count("id"),
        pending_activation_cards=Count("id", filter=Q(status=GiftCardStatus.PENDING_ACTIVATION)),
        active_cards=Count("id", filter=Q(status=GiftCardStatus.ACTIVE)),
        depleted_cards=Count("id", filter=Q(status=GiftCardStatus.DEPLETED)),
        suspended_cards=Count("id", filter=Q(status=GiftCardStatus.SUSPENDED)),
        expired_cards=Count("id", filter=Q(status=GiftCardStatus.EXPIRED)),
        cancelled_cards=Count("id", filter=Q(status=GiftCardStatus.CANCELLED)),
        refunded_cards=Count("id", filter=Q(status=GiftCardStatus.REFUNDED)),
    )

    by_currency = [
        {
            "currency": row["currency"],
            "card_count": row["card_count"],
            "initial_total_minor": row["initial_total"] or 0,
            "available_total_minor": row["available_total"] or 0,
            "reserved_total_minor": row["reserved_total"] or 0,
        }
        for row in (
            qs.values("currency")
            .annotate(
                card_count=Count("id"),
                initial_total=Sum("initial_amount_minor"),
                available_total=Sum("available_balance_minor"),
                reserved_total=Sum("reserved_balance_minor"),
            )
            .order_by("currency")
        )
    ]

    purchase_counts = GiftCardPurchase.objects.aggregate(
        total_purchases=Count("id"),
        pending_payment_purchases=Count("id", filter=Q(status=GiftCardPurchaseStatus.PENDING_PAYMENT)),
        activated_purchases=Count("id", filter=Q(status=GiftCardPurchaseStatus.ACTIVATED)),
    )

    return {
        **counts,
        **purchase_counts,
        "balances_by_currency": by_currency,
    }


# Admin Suspend Gift Card
def admin_suspend_gift_card(actor, card_id: UUID, reason: str) -> dict:
    clean_reason = (reason or "").strip()
    if len(clean_reason) < 5:
        raise gc.GiftCardError("A suspension reason of at least 5 characters is required.", code="invalid_request")
    with transaction.atomic():
        db_actor = require_gift_card_admin_perm(actor, PERM_GC_MANAGE)
        card = GiftCard.objects.select_for_update().filter(pk=card_id).first()
        if card is None:
            raise gc.GiftCardError("Gift card not found.", code="card_not_found")
        previous_status = card.status
        updated = gc.suspend_gift_card(card_id=card_id, reason=clean_reason, actor=db_actor)
        _record_audit_log(
            actor=db_actor,
            card=updated,
            action="suspend",
            previous_status=previous_status,
            new_status=updated.status,
            reason=clean_reason,
        )
        return _serialize_card_detail(updated)


# Admin Reactivate Gift Card
def admin_reactivate_gift_card(actor, card_id: UUID, reason: str) -> dict:
    clean_reason = (reason or "").strip()
    if len(clean_reason) < 5:
        raise gc.GiftCardError("A reactivation reason of at least 5 characters is required.", code="invalid_request")
    with transaction.atomic():
        db_actor = require_gift_card_admin_perm(actor, PERM_GC_MANAGE)
        card = GiftCard.objects.select_for_update().filter(pk=card_id).first()
        if card is None:
            raise gc.GiftCardError("Gift card not found.", code="card_not_found")
        previous_status = card.status
        updated = gc.reactivate_gift_card(card_id=card_id)
        _record_audit_log(
            actor=db_actor,
            card=updated,
            action="reactivate",
            previous_status=previous_status,
            new_status=updated.status,
            reason=clean_reason,
        )
        return _serialize_card_detail(updated)


# Get Admin Gift Card Reconciliation
def get_admin_gift_card_reconciliation(actor, filters: dict) -> dict:
    """Read-only verification comparing every card's stored balances against its immutable ledger."""
    require_gift_card_admin_perm(actor, PERM_GC_RECONCILE)
    qs = GiftCard.objects.all().order_by("created_at", "id")
    if currency := filters.get("currency"):
        qs = qs.filter(currency=currency.upper())
    if card_id := filters.get("card_id"):
        qs = qs.filter(pk=card_id)

    mismatches_only = bool(filters.get("mismatches_only", False))
    checked_cards = list(qs)
    entries = []
    currency_totals: dict[str, dict] = {}
    balanced_count = 0
    mismatch_count = 0

    for card in checked_cards:
        rec = gc.reconcile_gift_card_balance(card.pk)
        rec["serial_number"] = card.serial_number
        rec["masked_code"] = card.masked_code
        rec["status"] = card.status
        if rec["balanced"]:
            balanced_count += 1
        else:
            mismatch_count += 1

        ct = currency_totals.setdefault(
            card.currency,
            {
                "currency": card.currency,
                "card_count": 0,
                "card_available_minor": 0,
                "card_reserved_minor": 0,
                "ledger_available_minor": 0,
                "ledger_reserved_minor": 0,
                "balanced": True,
            },
        )
        ct["card_count"] += 1
        ct["card_available_minor"] += rec["card_available_minor"]
        ct["card_reserved_minor"] += rec["card_reserved_minor"]
        ct["ledger_available_minor"] += rec["ledger_available_minor"]
        ct["ledger_reserved_minor"] += rec["ledger_reserved_minor"]
        if not rec["balanced"]:
            ct["balanced"] = False

        if not mismatches_only or not rec["balanced"]:
            entries.append(rec)

    page = filters["page"]
    page_size = filters["page_size"]
    offset = (page - 1) * page_size
    return {
        "all_balanced": mismatch_count == 0,
        "checked_count": len(checked_cards),
        "balanced_count": balanced_count,
        "mismatch_count": mismatch_count,
        "currency_totals": [currency_totals[k] for k in sorted(currency_totals)],
        "count": len(entries),
        "page": page,
        "page_size": page_size,
        "results": entries[offset : offset + page_size],
    }
