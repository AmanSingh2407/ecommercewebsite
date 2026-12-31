"""Shared return authorization and transaction boundaries."""
from functools import wraps

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from authorization.services import has_permission
from vendors.models import VendorStatus
from vendors.services import VendorPermissionError
from . import marketplace_services as orders
from .models import OrderScope, ReturnRequest

VIEW = "orders.return.view"
REVIEW = "orders.return.review"
APPROVE = "orders.return.approve"
REJECT = "orders.return.reject"
PICKUP = "orders.return.pickup"
INSPECT = "orders.return.inspect"
EVIDENCE = "orders.return.evidence.view"
FINANCIAL = "orders.return.financial.view"


# Return Error
class ReturnError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


# Require
def require(condition, code):
    if not condition:
        raise ReturnError(code)


# Identifier
def identifier(value):
    try:
        return orders._uuid(value, "identifier")
    except orders.MarketplaceOrderError as exc:
        raise ReturnError("invalid_identifier") from exc


# Text
def text(value, *, optional=False):
    require(isinstance(value, str) and "\x00" not in value and (optional or value.strip()), "invalid_text")
    return value.strip()


# Customer
def customer(user, *, lock=False):
    try:
        return orders._require_customer(user, lock=lock)
    except orders.MarketplaceOrderError as exc:
        raise ReturnError(exc.code) from exc


# Admin
def admin(actor, permission):
    try:
        return orders._require_admin_perm(actor, permission)
    except orders.MarketplaceOrderError as exc:
        raise ReturnError(exc.code) from exc


# Vendor ID
def vendor_id(actor):
    try:
        user, member = orders._require_vendor_owner(actor)
    except (orders.MarketplaceOrderError, VendorPermissionError) as exc:
        raise ReturnError("access_denied") from exc
    require(not user.is_superuser and member.vendor.status == VendorStatus.ACTIVE
            and has_permission(user, VIEW), "access_denied")
    return member.vendor_id


# Write
def write(fn):
    @wraps(fn)
    def guarded(*args, **kwargs):
        try:
            with transaction.atomic():
                return fn(*args, **kwargs)
        except IntegrityError as exc:
            raise ReturnError("return_conflict") from exc
        except ValidationError as exc:
            raise ReturnError("invalid_return_data") from exc
    return guarded


# Requests
def requests():
    return ReturnRequest.objects.filter(suborder__order__order_scope=OrderScope.MARKETPLACE)


# One
def one(qs, **filters):
    obj = qs.filter(**filters).first()
    require(obj is not None, "not_found")
    return obj


# Locked
def locked(request_id, *, owner=None):
    qs = requests().select_related("suborder").select_for_update(of=("self",))
    if owner is not None:
        qs = qs.filter(suborder__order__customer=owner)
    return one(qs, pk=identifier(request_id))


# Transition
def transition(request, actor, status, **fields):
    # 0006 appends the history row. Only persist fields belonging to this decision.
    request.status = status
    request.changed_by = actor
    for key, value in fields.items():
        setattr(request, key, value)
    request.save(update_fields=["status", "changed_by", "updated_at", *fields])
    return request
