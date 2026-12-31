"""Read historical order lines and delivered allocations in batches."""
from datetime import datetime

from django.conf import settings
from django.db.models import Case, F, Sum, When
from django.utils import timezone

from shipping.models import ShipmentItem, ShipmentStatus
from .models import OrderItem, OrderScope, ReturnItem, ReturnReason, VendorSubOrder
from .return_access import ReturnError, customer, identifier, one, require


# Owned Suborder
def owned_suborder(owner, suborder_id):
    return one(VendorSubOrder.objects, pk=identifier(suborder_id), order__customer=owner,
               order__order_scope=OrderScope.MARKETPLACE)


# Quantities
def quantities(suborder, ids, at):
    delivered = dict(ShipmentItem.objects.filter(
        order_item_id__in=ids, shipment__suborder=suborder,
        shipment__status=ShipmentStatus.DELIVERED, shipment__delivered_at__lte=at,
    ).values("order_item_id").annotate(total=Sum("quantity")).values_list("order_item_id", "total"))
    # Match 0006. Even after inspection the approved units remain consumed.
    reserved = dict(ReturnItem.objects.filter(order_item_id__in=ids).exclude(
        request__status__in=["REJECTED", "CANCELLED"]
    ).values("order_item_id").annotate(total=Sum(Case(
        When(request__status__in=["REQUESTED", "UNDER_REVIEW"], then=F("requested_quantity")),
        default=F("approved_quantity"),
    ))).values_list("order_item_id", "total"))
    return delivered, reserved


# Historical Policy
def historical_policy(item_id, at):
    # Server-side purchase-time decisions keyed by immutable OrderItem UUID.
    # An explicit null deadline means the approved rule has no expiry.
    policies = getattr(settings, "RETURN_ITEM_POLICIES", {})
    rule = policies.get(str(item_id)) if isinstance(policies, dict) else None
    require(isinstance(rule, dict) and isinstance(rule.get("version"), str) and rule["version"].strip()
            and all(type(rule.get(k)) is bool for k in ("product_allowed", "category_allowed"))
            and isinstance(rule.get("reason_codes"), list)
            and all(isinstance(c, str) and c.strip() for c in rule["reason_codes"])
            and "deadline" in rule, "policy_unavailable")
    deadline = rule["deadline"]
    if deadline is not None:
        try:
            deadline = datetime.fromisoformat(deadline)
        except (ValueError, TypeError) as exc:
            raise ReturnError("policy_unavailable") from exc
        require(timezone.is_aware(deadline), "policy_unavailable")
    snapshot = {k: rule[k] for k in ("version", "product_allowed", "category_allowed", "reason_codes", "deadline")}
    if not rule["product_allowed"] or not rule["category_allowed"]:
        return snapshot, "restricted_item"
    if deadline is not None and at > deadline:
        return snapshot, "window_closed"
    return snapshot, None


# Evaluate Lines
def evaluate_lines(suborder, ids=None, *, at):
    lines = OrderItem.objects.filter(suborder=suborder, order_id=suborder.order_id)
    if ids is not None:
        lines = lines.filter(pk__in=ids)
    ordered = dict(lines.order_by("pk").values_list("pk", "quantity"))
    require(ids is None or set(ids) == set(ordered), "not_found")
    delivered, reserved = quantities(suborder, list(ordered), at)
    rules = {pk: historical_policy(pk, at) for pk in ordered}
    codes = {code for rule, _ in rules.values() for code in rule["reason_codes"]}
    reasons = dict(ReturnReason.objects.filter(code__in=codes).values_list("code", "id"))
    result = {}
    for pk, qty in ordered.items():
        rule, error = rules[pk]
        remaining = max(0, min(qty, delivered.get(pk, 0)) - reserved.get(pk, 0))
        allowed = [reasons[c] for c in rule["reason_codes"] if c in reasons]
        if not remaining:
            error = "no_returnable_quantity"
        elif not error and not allowed:
            error = "no_eligible_reason"
        result[pk] = dict(order_item_id=pk, eligible=not error, error_code=error,
                          returnable_quantity=0 if error else remaining, reason_ids=allowed if not error else [],
                          policy=rule)
    return result


# Evaluate Return Eligibility
def evaluate_return_eligibility(*, user, suborder_id, order_item_id, reason_id=None):
    sub = owned_suborder(customer(user), suborder_id)
    pk = identifier(order_item_id)
    row = evaluate_lines(sub, [pk], at=timezone.now())[pk]
    if row["eligible"] and reason_id is not None and identifier(reason_id) not in row["reason_ids"]:
        row.update(eligible=False, error_code="invalid_reason", returnable_quantity=0)
    return row


# Calculate Returnable Quantity
def calculate_returnable_quantity(*, user, suborder_id, order_item_id):
    return evaluate_return_eligibility(user=user, suborder_id=suborder_id,
                                       order_item_id=order_item_id)["returnable_quantity"]


# Get Available Return Reasons
def get_available_return_reasons(*, user, suborder_id, order_item_id):
    result = evaluate_return_eligibility(user=user, suborder_id=suborder_id, order_item_id=order_item_id)
    return ReturnReason.objects.filter(pk__in=result["reason_ids"]).order_by("code")


# Get Returnable Order Items
def get_returnable_order_items(*, user, suborder_id):
    sub = owned_suborder(customer(user), suborder_id)
    return [row for row in evaluate_lines(sub, at=timezone.now()).values() if row["eligible"]]
