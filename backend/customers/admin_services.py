"""Domain services for global Admin Customer Management (FE-1B).

Reuses ``accounts.User``, ``authorization.services.has_permission``,
``vendors.models.VendorMembership``, ``orders.models.Order``,
``payments.models.Payment``, ``rest_framework_simplejwt.token_blacklist``,
and ``django.contrib.admin.models.LogEntry`` without introducing duplicate
customer models or migrations.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Sum, Value
from django.db.models.functions import Concat
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)

from accounts.models import User
from authorization.models import UserRoleAssignment
from authorization.services import has_permission
from orders.models import Order, OrderStatus
from payments.models import Payment, PaymentStatus as GatewayPaymentStatus
from vendors.models import VendorMembership

PERM_CUSTOMER_VIEW = "customers.customer.view"
PERM_CUSTOMER_MANAGE = "customers.customer.manage"
AUDIT_MODULE = "admin_customers"

_CAPTURED_PAYMENT_STATUSES = (
    GatewayPaymentStatus.CAPTURED,
    GatewayPaymentStatus.PARTIALLY_REFUNDED,
    GatewayPaymentStatus.REFUNDED,
)

_ORDERING_MAP = {
    "created_at": ("created_at", "id"),
    "-created_at": ("-created_at", "-id"),
    "email": ("email", "id"),
    "-email": ("-email", "-id"),
    "first_name": ("first_name", "last_name", "id"),
    "-first_name": ("-first_name", "-last_name", "-id"),
    "last_login": ("last_login", "id"),
    "-last_login": ("-last_login", "-id"),
    "status": ("status", "id"),
    "-status": ("-status", "-id"),
    "order_count": ("order_count", "id"),
    "-order_count": ("-order_count", "-id"),
}

ALLOWED_ORDERINGS = frozenset(_ORDERING_MAP.keys())


# Admin Customer Error
class AdminCustomerError(Exception):
    """Domain error mapped cleanly to HTTP responses by admin customer views."""

    def __init__(self, message: str, *, code: str):
        super().__init__(message)
        self.message = message
        self.code = code


# Require Admin Perm
def _require_admin_perm(actor, perm_code: str) -> User:
    """Require unaffiliated active non-superuser admin with explicit RBAC permission."""
    if not actor or not getattr(actor, "is_authenticated", False):
        raise AdminCustomerError("Authentication required.", code="auth_required")
    db_actor = User.objects.filter(pk=actor.pk).first()
    if (
        db_actor is None
        or not db_actor.is_active
        or db_actor.status != User.AccountStatus.ACTIVE
    ):
        raise AdminCustomerError("Active administrator account required.", code="access_denied")
    if db_actor.is_superuser:
        raise AdminCustomerError(
            "Superuser bypass is not allowed for admin customer operations.",
            code="access_denied",
        )
    if VendorMembership.objects.filter(user_id=db_actor.pk, revoked_at__isnull=True).exists():
        raise AdminCustomerError(
            "Vendor-affiliated accounts cannot access admin customer operations.",
            code="access_denied",
        )
    if not has_permission(db_actor, perm_code):
        raise AdminCustomerError(
            "Missing required customer administration permission.",
            code="access_denied",
        )
    return db_actor


# Non Customer Role Subquery
def _non_customer_role_subquery(now):
    return UserRoleAssignment.objects.filter(
        user_id=OuterRef("pk"),
        is_active=True,
        role__is_active=True,
    ).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    ).exclude(
        role__code="customer",
    )


# Active Vendor Subquery
def _active_vendor_subquery():
    return VendorMembership.objects.filter(
        user_id=OuterRef("pk"),
        revoked_at__isnull=True,
    )


# Customer Queryset
def customer_queryset(*, now=None):
    """Base queryset strictly scoped to non-staff, non-admin, non-vendor customers."""
    ts = now or timezone.now()
    return (
        User.objects.filter(is_staff=False, is_superuser=False)
        .annotate(
            _has_active_vendor=Exists(_active_vendor_subquery()),
            _has_non_customer_role=Exists(_non_customer_role_subquery(ts)),
        )
        .filter(_has_active_vendor=False, _has_non_customer_role=False)
    )


# Is In Customer Scope
def _is_in_customer_scope(user: User, *, now=None) -> bool:
    if user.is_staff or user.is_superuser:
        return False
    ts = now or timezone.now()
    if VendorMembership.objects.filter(user_id=user.pk, revoked_at__isnull=True).exists():
        return False
    if (
        UserRoleAssignment.objects.filter(
            user_id=user.pk,
            is_active=True,
            role__is_active=True,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=ts))
        .exclude(role__code="customer")
        .exists()
    ):
        return False
    return True


# Date Bounds
def _date_bounds(date_from: date | None, date_to: date | None):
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


def _money_str(value: Decimal | None) -> str:
    return f"{(value or Decimal('0.00')).quantize(Decimal('0.01'))}"


# Serialize Customer Summary
def _serialize_customer_summary(user: User, order_count: int) -> dict:
    full_name = f"{user.first_name} {user.last_name}".strip()
    return {
        "id": user.pk,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "full_name": full_name,
        "email": user.email,
        "phone": user.phone,
        "status": user.status,
        "email_verified": user.email_verified,
        "phone_verified": user.phone_verified,
        "is_active": user.is_active,
        "order_count": order_count,
        "last_login": user.last_login,
        "registered_at": user.created_at,
    }


# Record Audit Log
def _record_audit_log(
    *,
    actor: User,
    target: User,
    action: str,
    previous_status: str,
    new_status: str,
    reason: str,
    revoked_tokens: int = 0,
) -> None:
    payload = {
        "module": AUDIT_MODULE,
        "action": action,
        "previous_status": previous_status,
        "new_status": new_status,
        "reason": reason,
        "revoked_tokens": revoked_tokens,
    }
    LogEntry.objects.create(
        user_id=actor.pk,
        content_type=ContentType.objects.get_for_model(User),
        object_id=str(target.pk),
        object_repr=f"Customer #{target.pk}",
        action_flag=CHANGE,
        change_message=json.dumps(payload, separators=(",", ":")),
    )


# Get Last Status Action
def _get_last_status_action(customer_id: int) -> dict | None:
    ct = ContentType.objects.get_for_model(User)
    entries = (
        LogEntry.objects.filter(content_type=ct, object_id=str(customer_id))
        .order_by("-action_time", "-id")[:10]
    )
    for entry in entries:
        try:
            data = json.loads(entry.change_message)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict) and data.get("module") == AUDIT_MODULE:
            return {
                "action": data.get("action", ""),
                "previous_status": data.get("previous_status", ""),
                "new_status": data.get("new_status", ""),
                "reason": data.get("reason", ""),
                "actor_id": entry.user_id,
                "acted_at": entry.action_time,
            }
    return None


# Blacklist Outstanding Tokens
def _blacklist_outstanding_tokens(user: User) -> int:
    """Blacklist all currently outstanding JWT refresh tokens for the user."""
    tokens = list(OutstandingToken.objects.filter(user=user))
    newly_blacklisted = 0
    for token in tokens:
        _, created = BlacklistedToken.objects.get_or_create(token=token)
        if created:
            newly_blacklisted += 1
    return newly_blacklisted


# Build Customer Detail Payload
def _build_customer_detail_payload(user: User) -> dict:
    order_qs = Order.objects.filter(customer_id=user.pk)
    order_count = order_qs.count()

    status_counts_raw = order_qs.values("status").annotate(cnt=Count("id"))
    order_summary = {code: 0 for code in OrderStatus.values}
    for row in status_counts_raw:
        if row["status"] in order_summary:
            order_summary[row["status"]] = row["cnt"]

    orders_by_currency = {
        row["currency"]: row["order_count"]
        for row in order_qs.values("currency").annotate(order_count=Count("id"))
    }
    payments_by_currency = {
        row["currency"]: (
            row["captured_total"] or Decimal("0.00"),
            row["refunded_total"] or Decimal("0.00"),
        )
        for row in (
            Payment.objects.filter(
                order__customer_id=user.pk,
                status__in=_CAPTURED_PAYMENT_STATUSES,
            )
            .values("currency")
            .annotate(
                captured_total=Sum("captured_amount"),
                refunded_total=Sum("refunded_amount"),
            )
        )
    }
    all_currencies = sorted(set(orders_by_currency) | set(payments_by_currency))
    financial_aggregates = []
    for currency in all_currencies:
        captured, refunded = payments_by_currency.get(
            currency, (Decimal("0.00"), Decimal("0.00"))
        )
        net_paid = captured - refunded
        financial_aggregates.append(
            {
                "currency": currency,
                "order_count": orders_by_currency.get(currency, 0),
                "captured_payment_total": _money_str(captured),
                "refunded_total": _money_str(refunded),
                "net_paid_total": _money_str(net_paid),
            }
        )

    recent_orders = [
        {
            "id": order.pk,
            "order_number": order.order_number,
            "order_scope": order.order_scope,
            "status": order.status,
            "payment_status": order.payment_status,
            "payment_method": order.payment_method,
            "currency": order.currency,
            "grand_total": _money_str(order.grand_total),
            "placed_at": order.placed_at,
        }
        for order in order_qs.order_by("-placed_at", "-id")[:5]
    ]

    payload = _serialize_customer_summary(user, order_count)
    payload.update(
        {
            "order_summary": order_summary,
            "financial_aggregates": financial_aggregates,
            "recent_orders": recent_orders,
            "last_status_action": _get_last_status_action(user.pk),
            "updated_at": user.updated_at,
        }
    )
    return payload


# Admin Customer Directory (Excludes Staff & Vendor-Only Accounts)
def list_customers(actor, filters: dict) -> dict:
    """Return a paginated, filtered, sorted list of global customers."""
    _require_admin_perm(actor, PERM_CUSTOMER_VIEW)

    qs = customer_queryset().annotate(
        order_count=Count("orders", distinct=True),
        _full_name_search=Concat(F("first_name"), Value(" "), F("last_name")),
    )

    if status_filter := filters.get("status"):
        qs = qs.filter(status=status_filter)

    if search := (filters.get("search") or "").strip():
        qs = qs.filter(
            Q(email__icontains=search)
            | Q(phone__icontains=search)
            | Q(first_name__icontains=search)
            | Q(last_name__icontains=search)
            | Q(_full_name_search__icontains=search)
        )

    start_dt, end_dt = _date_bounds(
        filters.get("registered_from"),
        filters.get("registered_to"),
    )
    if start_dt is not None:
        qs = qs.filter(created_at__gte=start_dt)
    if end_dt is not None:
        qs = qs.filter(created_at__lt=end_dt)

    ordering = filters.get("ordering") or "-created_at"
    order_fields = _ORDERING_MAP.get(ordering, ("-created_at", "-id"))
    qs = qs.order_by(*order_fields)

    page = filters.get("page", 1)
    page_size = filters.get("page_size", 20)
    total = qs.count()
    offset = (page - 1) * page_size
    rows = list(qs[offset : offset + page_size])

    return {
        "count": total,
        "page": page,
        "page_size": page_size,
        "results": [_serialize_customer_summary(u, u.order_count) for u in rows],
    }


# Get Customer Stats
def get_customer_stats(actor, filters: dict) -> dict:
    """Return aggregate global customer counts and new registrations in date range."""
    _require_admin_perm(actor, PERM_CUSTOMER_VIEW)

    base_qs = customer_queryset()
    counts = base_qs.aggregate(
        total_customers=Count("id"),
        active_customers=Count("id", filter=Q(status=User.AccountStatus.ACTIVE)),
        inactive_customers=Count("id", filter=Q(status=User.AccountStatus.INACTIVE)),
        blocked_customers=Count("id", filter=Q(status=User.AccountStatus.BLOCKED)),
        suspended_customers=Count("id", filter=Q(status=User.AccountStatus.SUSPENDED)),
        deleted_customers=Count("id", filter=Q(status=User.AccountStatus.DELETED)),
    )

    today = timezone.localdate()
    date_from = filters.get("registered_from") or (today - timedelta(days=29))
    date_to = filters.get("registered_to") or today
    if date_from > date_to:
        raise AdminCustomerError(
            "registered_from must be on or before registered_to.",
            code="invalid_request",
        )

    start_dt, end_dt = _date_bounds(date_from, date_to)
    new_count = base_qs.filter(created_at__gte=start_dt, created_at__lt=end_dt).count()

    return {
        "total_customers": counts["total_customers"],
        "active_customers": counts["active_customers"],
        "inactive_customers": counts["inactive_customers"],
        "blocked_customers": counts["blocked_customers"],
        "suspended_customers": counts["suspended_customers"],
        "deleted_customers": counts["deleted_customers"],
        "new_registrations": {
            "date_from": date_from,
            "date_to": date_to,
            "count": new_count,
        },
    }


# Get Customer Detail
def get_customer_detail(actor, customer_id: int) -> dict:
    """Return customer profile, order summary, and currency-separated payment aggregates."""
    _require_admin_perm(actor, PERM_CUSTOMER_VIEW)
    customer = customer_queryset().filter(pk=customer_id).first()
    if customer is None:
        raise AdminCustomerError("Customer not found.", code="customer_not_found")
    return _build_customer_detail_payload(customer)


# Admin Customer Block & Token Blacklisting
def block_customer(actor, customer_id: int, reason: str) -> dict:
    """Block a customer account atomically, revoke refresh tokens, and record audit."""
    clean_reason = (reason or "").strip()
    if len(clean_reason) < 5:
        raise AdminCustomerError(
            "A block reason of at least 5 characters is required.",
            code="invalid_request",
        )

    with transaction.atomic():
        db_actor = _require_admin_perm(actor, PERM_CUSTOMER_MANAGE)
        if db_actor.pk == customer_id:
            raise AdminCustomerError(
                "You cannot block your own account.",
                code="invalid_status_transition",
            )

        target = User.objects.select_for_update().filter(pk=customer_id).first()
        if target is None or not _is_in_customer_scope(target):
            raise AdminCustomerError("Customer not found.", code="customer_not_found")

        previous_status = target.status
        if previous_status == User.AccountStatus.BLOCKED:
            raise AdminCustomerError(
                "Customer account is already blocked.",
                code="already_blocked",
            )
        if previous_status not in (
            User.AccountStatus.ACTIVE,
            User.AccountStatus.INACTIVE,
        ):
            raise AdminCustomerError(
                f"Cannot block a customer account in status '{previous_status}'.",
                code="invalid_status_transition",
            )

        target.status = User.AccountStatus.BLOCKED
        target.save(update_fields=["status", "updated_at"])

        revoked_tokens = _blacklist_outstanding_tokens(target)
        _record_audit_log(
            actor=db_actor,
            target=target,
            action="block",
            previous_status=previous_status,
            new_status=User.AccountStatus.BLOCKED,
            reason=clean_reason,
            revoked_tokens=revoked_tokens,
        )
        payload = _build_customer_detail_payload(target)
        payload["revoked_tokens"] = revoked_tokens
        return payload


# Admin Customer Unblock (Rejects Suspended Accounts)
def unblock_customer(actor, customer_id: int, reason: str = "") -> dict:
    """Unblock a previously BLOCKED customer account only (never unblocks SUSPENDED)."""
    clean_reason = (reason or "").strip()

    with transaction.atomic():
        db_actor = _require_admin_perm(actor, PERM_CUSTOMER_MANAGE)
        target = User.objects.select_for_update().filter(pk=customer_id).first()
        if target is None or not _is_in_customer_scope(target):
            raise AdminCustomerError("Customer not found.", code="customer_not_found")

        previous_status = target.status
        if previous_status == User.AccountStatus.SUSPENDED:
            raise AdminCustomerError(
                "Suspended accounts cannot be unblocked through the unblock endpoint.",
                code="suspended_cannot_unblock",
            )
        if previous_status != User.AccountStatus.BLOCKED:
            raise AdminCustomerError(
                f"Only blocked customer accounts can be unblocked (current status: '{previous_status}').",
                code="invalid_status_transition",
            )
        if not target.is_active:
            raise AdminCustomerError(
                "Account is marked inactive and cannot be automatically reactivated.",
                code="account_inactive",
            )

        target.status = User.AccountStatus.ACTIVE
        target.save(update_fields=["status", "updated_at"])

        _record_audit_log(
            actor=db_actor,
            target=target,
            action="unblock",
            previous_status=previous_status,
            new_status=User.AccountStatus.ACTIVE,
            reason=clean_reason,
            revoked_tokens=0,
        )
        return _build_customer_detail_payload(target)
