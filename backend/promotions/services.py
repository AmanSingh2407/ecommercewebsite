"""Marketplace Coupon, Eligibility, Allocation & Redemption services (MV-1F.14A).

Key boundaries & unresolved policies (kept strictly fail-closed):
- **Single-coupon only**: no stacking policy is approved; passing 2+ codes raises
  ``stacking_not_supported``.
- **Free shipping**: schema-ready but calculation fails closed
  (``free_shipping_policy_unresolved``) until shipping funding is approved.
- **First-order eligibility**: fails closed (``first_order_policy_unresolved``)
  until the exact definition of a qualifying prior order is approved.
- **Tax & checkout/order integration**: ``confirm_coupon_redemption()`` and live
  checkout coupon application stay fail-closed until pre-/post-tax treatment and
  full schema reconciliation across ``MarketplaceCheckoutFulfillmentGroup``,
  ``Order``, and ``OrderItem`` are approved.
- All monetary math uses Python ``Decimal`` via ``catalog.pricing.quantize_money``
  (zero floating-point arithmetic, zero hardcoded currency, zero silent FX).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import hashlib
import json
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Sum
from django.utils import timezone

from accounts.models import User
from authorization.services import has_permission
from cart import marketplace_services as mkt_cart, services as cart_svc
from catalog.models import Category, Product, VendorOffer, validate_iso_4217_currency
from catalog.pricing import CENT_QUANT, ZERO, quantize_money
from checkout.models import MarketplaceCheckoutSession, MarketplaceCheckoutStatus
from promotions.models import (
    Coupon,
    CouponDiscountAllocation,
    CouponRedemption,
    CouponRedemptionStatus,
    DiscountType,
    PromotionFundingSource,
    PromotionOwnerType,
)
from vendors.models import EventOrigin, MembershipRole, Vendor, VendorEvent, VendorMembership, VendorStatus
from vendors.services import _append_business_history, get_current_vendor_membership

PERM_COUPON_VIEW = "promotions.coupon.view"
PERM_COUPON_MANAGE = "promotions.coupon.manage"
PERM_MARKETPLACE_PROMO_VIEW = "promotions.marketplace.view"
PERM_MARKETPLACE_PROMO_MANAGE = "promotions.marketplace.manage"

_TERMINAL_REDEMPTION_STATUSES = frozenset({
    CouponRedemptionStatus.REDEEMED,
    CouponRedemptionStatus.RELEASED,
    CouponRedemptionStatus.EXPIRED,
})


# Promotion Error
class PromotionError(Exception):
    """Safe domain error for coupon, promotion, and redemption operations."""

    def __init__(self, message: str, *, code: str = "promotion_error"):
        super().__init__(message)
        self.code = code


# UUID
def _uuid(value, name: str) -> UUID:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value).strip())
    except (ValueError, AttributeError, TypeError) as exc:
        raise PromotionError(f"Invalid {name}.", code="invalid_identifier") from exc


# Dec
def _dec(value, name: str) -> Decimal:
    if isinstance(value, bool):
        raise PromotionError(f"{name} cannot be a boolean.", code="invalid_amount")
    if isinstance(value, float):
        raise PromotionError(f"{name} must use Decimal or string, not float.", code="invalid_amount")
    try:
        d = value if isinstance(value, Decimal) else Decimal(str(value))
    except Exception as exc:
        raise PromotionError(f"Invalid decimal for {name}.", code="invalid_amount") from exc
    if not d.is_finite():
        raise PromotionError(f"{name} must be finite.", code="invalid_amount")
    return quantize_money(d)


# Norm Code
def _norm_code(raw: str) -> str:
    code = (raw or "").strip().upper() if isinstance(raw, str) else ""
    if not code:
        raise PromotionError("Coupon code is required.", code="invalid_coupon_code")
    return code


# Require Customer
def _require_customer(user) -> User:
    if not isinstance(user, User) or not user.is_authenticated or not user.pk:
        raise PromotionError("Authentication required.", code="authentication_required")
    db_user = User.objects.filter(pk=user.pk).first()
    if db_user is None:
        raise PromotionError("Authentication required.", code="authentication_required")
    try:
        cart_svc.validate_active_customer(db_user)
    except cart_svc.CartError as exc:
        raise PromotionError("Active customer account required.", code="inactive_customer") from exc
    return db_user


# Require Admin Perm
def _require_admin_perm(actor, perm_code: str) -> User:
    db_actor = _require_customer(actor)
    if db_actor.is_superuser:
        raise PromotionError("Superuser bypass is not allowed for promotion operations.", code="access_denied")
    if VendorMembership.objects.filter(user_id=db_actor.pk, revoked_at__isnull=True).exists():
        raise PromotionError("Vendor-affiliated accounts cannot use admin promotion operations.", code="access_denied")
    if not has_permission(db_actor, perm_code):
        raise PromotionError("Missing required promotion permission.", code="access_denied")
    return db_actor


# Require Vendor Owner
def _require_vendor_owner(actor, *, vendor_id: UUID | None = None, require_active_vendor: bool = True) -> tuple[User, VendorMembership]:
    db_actor = _require_customer(actor)
    membership = get_current_vendor_membership(user=db_actor)
    if membership is None or membership.role != MembershipRole.OWNER:
        raise PromotionError("Active vendor owner membership required.", code="owner_required")
    if vendor_id is not None and membership.vendor_id != vendor_id:
        raise PromotionError("Coupon not found.", code="not_found")
    if require_active_vendor:
        v_status = Vendor.objects.filter(pk=membership.vendor_id).values_list("status", flat=True).first()
        if v_status != VendorStatus.ACTIVE:
            raise PromotionError("Suspended or inactive vendor cannot manage coupons.", code="vendor_not_active")
    return db_actor, membership


def _active_usage_filter(now: datetime) -> Q:
    return Q(status=CouponRedemptionStatus.REDEEMED) | Q(
        status=CouponRedemptionStatus.RESERVED, expires_at__gt=now,
    )


# Request Fingerprint
def _request_fingerprint(coupon_id: UUID, customer_id, checkout_session_id: UUID | None, currency: str, discount_amount: Decimal, lines: list[dict]) -> str:
    payload = [
        str(coupon_id),
        customer_id,
        str(checkout_session_id) if checkout_session_id else None,
        currency,
        str(discount_amount),
        sorted([str(l["offer_id"]), str(l["eligible_amount"])] for l in lines),
    ]
    return hashlib.sha256(json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")).hexdigest()


# Compute Coupon Effective Status
def compute_coupon_effective_status(coupon: Coupon, *, now: datetime | None = None) -> str:
    """Derive server-time coupon lifecycle status without persisting stale flags."""
    ts = now or timezone.now()
    if coupon.ends_at is not None and coupon.ends_at <= ts:
        return "EXPIRED"
    if not coupon.is_active:
        return "INACTIVE"
    if coupon.starts_at > ts:
        return "SCHEDULED"
    return "ACTIVE"


# Compute Vendor Coupon Allowed Actions
def compute_vendor_coupon_allowed_actions(
    coupon: Coupon,
    *,
    vendor_status: str | None,
    now: datetime | None = None,
) -> list[str]:
    """Return server-authoritative allowed actions for a vendor-owned coupon."""
    if vendor_status != VendorStatus.ACTIVE:
        return []
    eff = compute_coupon_effective_status(coupon, now=now)
    actions = ["update"]
    if coupon.is_active:
        actions.append("deactivate")
    elif eff != "EXPIRED":
        actions.append("activate")
    return actions


# Validate Target IDs
def _validate_target_ids(target_product_ids, target_category_ids) -> tuple[list[UUID], list[UUID]]:
    prod_uuids = list(dict.fromkeys(_uuid(pid, "product_id") for pid in (target_product_ids or [])))
    cat_uuids = list(dict.fromkeys(_uuid(cid, "category_id") for cid in (target_category_ids or [])))
    if prod_uuids:
        existing_prods = set(Product.objects.filter(pk__in=prod_uuids).values_list("pk", flat=True))
        if len(existing_prods) != len(prod_uuids):
            raise PromotionError("One or more target products do not exist.", code="invalid_coupon")
    if cat_uuids:
        existing_cats = set(Category.objects.filter(pk__in=cat_uuids).values_list("pk", flat=True))
        if len(existing_cats) != len(cat_uuids):
            raise PromotionError("One or more target categories do not exist.", code="invalid_coupon")
    return prod_uuids, cat_uuids


# ---------------------------------------------------------------------------
# Coupon Configuration Services
# ---------------------------------------------------------------------------


# Create Coupon
@transaction.atomic
def create_coupon(
    *,
    actor,
    code: str,
    name: str,
    discount_type: str,
    discount_value,
    starts_at: datetime,
    owner_type: str = PromotionOwnerType.PLATFORM,
    funding_source: str | None = None,
    vendor_id=None,
    currency: str = "",
    description: str = "",
    min_purchase_amount="0.00",
    max_discount_amount=None,
    ends_at: datetime | None = None,
    is_active: bool = False,
    is_public: bool = False,
    public_terms: str = "",
    global_usage_limit: int | None = None,
    per_customer_usage_limit: int | None = None,
    first_order_only: bool = False,
    target_product_ids=None,
    target_category_ids=None,
    admin_mode: bool = False,
) -> Coupon:
    norm_code = _norm_code(code)
    if admin_mode:
        db_actor = _require_admin_perm(actor, PERM_MARKETPLACE_PROMO_MANAGE)
        if owner_type == PromotionOwnerType.VENDOR:
            vid = _uuid(vendor_id, "vendor_id")
            if not Vendor.objects.filter(pk=vid).exists():
                raise PromotionError("Vendor not found.", code="not_found")
            resolved_funding = funding_source or PromotionFundingSource.VENDOR
        else:
            if vendor_id is not None:
                raise PromotionError("Platform coupon cannot specify vendor_id.", code="invalid_ownership")
            if funding_source is not None and funding_source != PromotionFundingSource.PLATFORM:
                raise PromotionError(
                    "Vendor-funded platform promotions are not supported without an approved funding relationship.",
                    code="invalid_funding",
                )
            vid = None
            resolved_funding = PromotionFundingSource.PLATFORM
    else:
        db_actor, membership = _require_vendor_owner(actor, require_active_vendor=True)
        if owner_type != PromotionOwnerType.VENDOR:
            raise PromotionError("Vendors can only create vendor-owned coupons.", code="access_denied")
        if vendor_id is not None and _uuid(vendor_id, "vendor_id") != membership.vendor_id:
            raise PromotionError("Cross-vendor coupon creation is denied.", code="access_denied")
        if funding_source is not None and funding_source != PromotionFundingSource.VENDOR:
            raise PromotionError("Vendor-owned coupons must be vendor-funded.", code="invalid_funding")
        vid = membership.vendor_id
        resolved_funding = PromotionFundingSource.VENDOR

    norm_curr = ""
    if currency:
        try:
            norm_curr = validate_iso_4217_currency(currency)
        except ValidationError as exc:
            raise PromotionError("Invalid ISO 4217 currency code.", code="invalid_currency") from exc

    prod_uuids, cat_uuids = _validate_target_ids(target_product_ids, target_category_ids)

    try:
        coupon = Coupon.objects.create(
            code=norm_code,
            name=(name or "").strip(),
            description=(description or "").strip(),
            owner_type=owner_type,
            vendor_id=vid,
            funding_source=resolved_funding,
            discount_type=discount_type,
            discount_value=_dec(discount_value, "discount_value"),
            currency=norm_curr,
            min_purchase_amount=_dec(min_purchase_amount, "min_purchase_amount"),
            max_discount_amount=_dec(max_discount_amount, "max_discount_amount") if max_discount_amount is not None else None,
            starts_at=starts_at,
            ends_at=ends_at,
            is_active=bool(is_active),
            is_public=bool(is_public),
            public_terms=(public_terms or "").strip(),
            global_usage_limit=global_usage_limit,
            per_customer_usage_limit=per_customer_usage_limit,
            first_order_only=bool(first_order_only),
            created_by=db_actor,
        )
    except (IntegrityError, ValidationError) as exc:
        raise PromotionError(f"Invalid or duplicate coupon: {exc}", code="coupon_conflict") from exc

    if prod_uuids:
        coupon.target_products.set(prod_uuids)
    if cat_uuids:
        coupon.target_categories.set(cat_uuids)
    if coupon.owner_type == PromotionOwnerType.VENDOR:
        _append_business_history(
            vendor_id=coupon.vendor_id,
            actor_id=db_actor.pk,
            event=VendorEvent.COUPON_CREATED,
            origin=EventOrigin.HUMAN,
            before=None,
            after="ACTIVE" if coupon.is_active else "INACTIVE",
            subject_id=None,
        )
    return coupon


# Update Coupon
@transaction.atomic
def update_coupon(*, coupon_id, actor, admin_mode: bool = False, **updates) -> Coupon:
    cid = _uuid(coupon_id, "coupon_id")
    if admin_mode:
        db_actor = _require_admin_perm(actor, PERM_MARKETPLACE_PROMO_MANAGE)
        coupon = Coupon.objects.select_for_update().filter(pk=cid).first()
    else:
        db_actor, membership = _require_vendor_owner(actor, require_active_vendor=True)
        coupon = Coupon.objects.select_for_update().filter(pk=cid, owner_type=PromotionOwnerType.VENDOR, vendor_id=membership.vendor_id).first()
    if coupon is None:
        raise PromotionError("Coupon not found.", code="not_found")

    allowed = {
        "name", "description", "discount_value", "min_purchase_amount", "max_discount_amount",
        "starts_at", "ends_at", "is_public", "public_terms",
        "global_usage_limit", "per_customer_usage_limit", "first_order_only",
    }
    unexpected = set(updates.keys()) - allowed
    if unexpected:
        raise PromotionError(f"Cannot update restricted coupon fields: {sorted(unexpected)}.", code="immutable_field")
    changed = False
    for k, v in updates.items():
        if k in ("discount_value", "min_purchase_amount") and v is not None:
            v = _dec(v, k)
        elif k == "max_discount_amount" and v is not None:
            v = _dec(v, k)
        elif k == "public_terms" and v is not None:
            v = str(v).strip()
        elif k == "is_public" and v is not None:
            v = bool(v)
        if getattr(coupon, k) != v:
            changed = True
        setattr(coupon, k, v)
    try:
        coupon.save()
    except (IntegrityError, ValidationError) as exc:
        raise PromotionError(f"Invalid coupon update: {exc}", code="invalid_coupon") from exc
    if changed and coupon.owner_type == PromotionOwnerType.VENDOR:
        state_code = "ACTIVE" if coupon.is_active else "INACTIVE"
        _append_business_history(
            vendor_id=coupon.vendor_id,
            actor_id=db_actor.pk,
            event=VendorEvent.COUPON_UPDATED,
            origin=EventOrigin.HUMAN,
            before=state_code,
            after=state_code,
            subject_id=None,
        )
    return coupon


# Activate Coupon
def activate_coupon(*, coupon_id, actor, admin_mode: bool = False) -> Coupon:
    return _set_coupon_active(coupon_id=coupon_id, actor=actor, admin_mode=admin_mode, active=True)


# Deactivate Coupon
def deactivate_coupon(*, coupon_id, actor, admin_mode: bool = False) -> Coupon:
    return _set_coupon_active(coupon_id=coupon_id, actor=actor, admin_mode=admin_mode, active=False)


# Set Coupon Active
@transaction.atomic
def _set_coupon_active(*, coupon_id, actor, admin_mode: bool, active: bool) -> Coupon:
    cid = _uuid(coupon_id, "coupon_id")
    if admin_mode:
        db_actor = _require_admin_perm(actor, PERM_MARKETPLACE_PROMO_MANAGE)
        coupon = Coupon.objects.select_for_update().filter(pk=cid).first()
    else:
        db_actor, membership = _require_vendor_owner(actor, require_active_vendor=True)
        coupon = Coupon.objects.select_for_update().filter(pk=cid, owner_type=PromotionOwnerType.VENDOR, vendor_id=membership.vendor_id).first()
    if coupon is None:
        raise PromotionError("Coupon not found.", code="not_found")
    prior_active = coupon.is_active
    if active and not prior_active and not admin_mode and coupon.ends_at is not None and coupon.ends_at <= timezone.now():
        raise PromotionError("Expired coupon cannot be activated.", code="invalid_coupon")
    if prior_active == active:
        return coupon
    coupon.is_active = active
    coupon.save(update_fields=["is_active", "updated_at"])
    if coupon.owner_type == PromotionOwnerType.VENDOR:
        _append_business_history(
            vendor_id=coupon.vendor_id,
            actor_id=db_actor.pk,
            event=VendorEvent.COUPON_ACTIVATED if active else VendorEvent.COUPON_DEACTIVATED,
            origin=EventOrigin.HUMAN,
            before="ACTIVE" if prior_active else "INACTIVE",
            after="ACTIVE" if active else "INACTIVE",
            subject_id=None,
        )
    return coupon


# Get Vendor Coupon Summary
def get_vendor_coupon_summary(*, actor, vendor_id=None, as_of: datetime | None = None) -> dict:
    """Return authoritative database coupon counts and confirmed redemption totals per currency."""
    vid = _uuid(vendor_id, "vendor_id") if vendor_id is not None else None
    _, membership = _require_vendor_owner(actor, vendor_id=vid, require_active_vendor=False)
    now = as_of or timezone.now()
    vendor_status = Vendor.objects.filter(pk=membership.vendor_id).values_list("status", flat=True).first()
    not_expired = Q(ends_at__isnull=True) | Q(ends_at__gt=now)
    counts = Coupon.objects.filter(
        owner_type=PromotionOwnerType.VENDOR,
        vendor_id=membership.vendor_id,
    ).aggregate(
        total_coupons=Count("id"),
        active_coupons=Count("id", filter=Q(is_active=True, starts_at__lte=now) & not_expired),
        scheduled_coupons=Count("id", filter=Q(is_active=True, starts_at__gt=now) & not_expired),
        expired_coupons=Count("id", filter=Q(ends_at__isnull=False, ends_at__lte=now)),
        inactive_coupons=Count("id", filter=Q(is_active=False) & not_expired),
    )
    redemption_rows = (
        CouponRedemption.objects.filter(
            coupon__owner_type=PromotionOwnerType.VENDOR,
            coupon__vendor_id=membership.vendor_id,
            status=CouponRedemptionStatus.REDEEMED,
        )
        .values("currency")
        .annotate(redemption_count=Count("id"), total_discount=Sum("discount_amount"))
        .order_by("currency")
    )
    by_currency = [
        {
            "currency": row["currency"],
            "redemption_count": row["redemption_count"],
            "total_discount": quantize_money(row["total_discount"] or ZERO),
        }
        for row in redemption_rows
    ]
    redeemed_count = sum(r["redemption_count"] for r in by_currency)
    return {
        "vendor_status": vendor_status or "",
        "as_of": now,
        "total_coupons": counts["total_coupons"] or 0,
        "active_coupons": counts["active_coupons"] or 0,
        "scheduled_coupons": counts["scheduled_coupons"] or 0,
        "expired_coupons": counts["expired_coupons"] or 0,
        "inactive_coupons": counts["inactive_coupons"] or 0,
        "redeemed_count": redeemed_count,
        "redeemed_discount_by_currency": by_currency,
        "redemption_analytics_available": False,
        "checkout_application_enabled": False,
    }


# Get Coupon
def get_coupon(*, actor, coupon_id, admin_mode: bool = False) -> Coupon:
    cid = _uuid(coupon_id, "coupon_id")
    if admin_mode:
        _require_admin_perm(actor, PERM_MARKETPLACE_PROMO_VIEW)
        coupon = Coupon.objects.filter(pk=cid).first()
    else:
        _, membership = _require_vendor_owner(actor, require_active_vendor=False)
        coupon = Coupon.objects.filter(pk=cid, owner_type=PromotionOwnerType.VENDOR, vendor_id=membership.vendor_id).first()
    if coupon is None:
        raise PromotionError("Coupon not found.", code="not_found")
    return coupon


# List Vendor Coupons
def list_vendor_coupons(*, actor, is_active: bool | None = None, page: int = 1, page_size: int = 20) -> dict:
    _, membership = _require_vendor_owner(actor, require_active_vendor=False)
    qs = Coupon.objects.filter(owner_type=PromotionOwnerType.VENDOR, vendor_id=membership.vendor_id)
    if is_active is not None:
        qs = qs.filter(is_active=bool(is_active))
    return _paginate(qs.order_by("-created_at", "-id"), page, page_size)


# List Admin Coupons
def list_admin_coupons(*, actor, owner_type: str | None = None, vendor_id=None, is_active: bool | None = None, page: int = 1, page_size: int = 20) -> dict:
    _require_admin_perm(actor, PERM_MARKETPLACE_PROMO_VIEW)
    qs = Coupon.objects.all()
    if owner_type is not None:
        if owner_type not in PromotionOwnerType.values:
            raise PromotionError("Invalid owner_type filter.", code="invalid_filter")
        qs = qs.filter(owner_type=owner_type)
    if vendor_id is not None:
        qs = qs.filter(vendor_id=_uuid(vendor_id, "vendor_id"))
    if is_active is not None:
        qs = qs.filter(is_active=bool(is_active))
    return _paginate(qs.order_by("-created_at", "-id"), page, page_size)


# Paginate
def _paginate(qs, page: int, page_size: int) -> dict:
    if type(page) is not int or page < 1 or type(page_size) is not int or not (1 <= page_size <= 50):
        raise PromotionError("Invalid pagination parameters.", code="invalid_pagination")
    total = qs.count()
    offset = (page - 1) * page_size
    return {"count": total, "page": page, "page_size": page_size, "results": list(qs[offset : offset + page_size])}


# ---------------------------------------------------------------------------
# Stacking, Eligibility, Calculation & Exact Allocation
# ---------------------------------------------------------------------------


# Evaluate Coupon Stacking
def evaluate_coupon_stacking(*, codes: list[str] | tuple[str, ...]) -> str | None:
    """Explicit fail-closed stacking boundary (single coupon only until approved)."""
    cleaned = [c.strip().upper() for c in (codes or []) if isinstance(c, str) and c.strip()]
    if not cleaned:
        return None
    if len(cleaned) > 1:
        raise PromotionError("Multiple coupon stacking is not approved.", code="stacking_not_supported")
    return cleaned[0]


# Calculate Coupon Discount
def calculate_coupon_discount(*, coupon: Coupon, eligible_subtotal: Decimal) -> Decimal:
    """Pure Decimal discount calculation (zero float arithmetic, zero negative payable)."""
    if coupon.discount_type == DiscountType.FREE_SHIPPING:
        raise PromotionError(
            "Free shipping promotion funding/allocation policy is not yet approved.",
            code="free_shipping_policy_unresolved",
        )
    sub = _dec(eligible_subtotal, "eligible_subtotal")
    if sub <= ZERO:
        return ZERO
    if coupon.discount_type == DiscountType.PERCENTAGE:
        raw = quantize_money(sub * coupon.discount_value / Decimal("100"))
    elif coupon.discount_type == DiscountType.FIXED_AMOUNT:
        raw = min(coupon.discount_value, sub)
    else:
        raise PromotionError("Unsupported discount type.", code="unsupported_discount_type")
    if coupon.max_discount_amount is not None:
        raw = min(raw, coupon.max_discount_amount)
    return max(ZERO, min(raw, sub))


# Resolve Eligible Lines
def _resolve_eligible_lines(*, coupon: Coupon, lines: list[dict], currency: str) -> list[dict]:
    if not lines:
        raise PromotionError("No merchandise lines provided.", code="empty_items")
    prod_ids = set(coupon.target_products.values_list("pk", flat=True))
    cat_ids = set(coupon.target_categories.values_list("pk", flat=True))
    has_product_filter = bool(prod_ids)
    has_category_filter = bool(cat_ids)

    offer_ids = [_uuid(l["offer_id"], "offer_id") for l in lines]
    offers = {
        o.pk: o
        for o in VendorOffer.objects.filter(pk__in=offer_ids).select_related("product", "vendor")
    }
    eligible: list[dict] = []
    for entry in lines:
        oid = _uuid(entry["offer_id"], "offer_id")
        amt = _dec(entry["eligible_amount"], "eligible_amount")
        if amt <= ZERO:
            continue
        offer = offers.get(oid)
        if offer is None:
            raise PromotionError("Offer not found.", code="offer_not_found")
        if coupon.owner_type == PromotionOwnerType.VENDOR:
            if offer.vendor_id != coupon.vendor_id:
                continue
            if offer.vendor.status != VendorStatus.ACTIVE:
                continue
        if has_product_filter and offer.product_id not in prod_ids:
            continue
        if has_category_filter and offer.product.category_id not in cat_ids:
            continue
        eligible.append({
            "offer_id": offer.pk,
            "vendor_id": offer.vendor_id,
            "product_id": offer.product_id,
            "category_id": offer.product.category_id,
            "eligible_amount": amt,
            "line_ref": str(entry.get("line_ref") or offer.pk),
            "fulfillment_group_id": entry.get("fulfillment_group_id"),
            "suborder_id": entry.get("suborder_id"),
            "order_item_id": entry.get("order_item_id"),
        })
    return eligible


# Validate Coupon Eligibility
def validate_coupon_eligibility(
    *,
    code: str,
    customer,
    currency: str,
    lines: list[dict],
    as_of: datetime | None = None,
) -> dict:
    """Read-only eligibility validation (zero writes, zero usage-limit consumption)."""
    norm_code = _norm_code(code)
    db_cust = _require_customer(customer)
    try:
        norm_curr = validate_iso_4217_currency(currency)
    except ValidationError as exc:
        raise PromotionError("Invalid ISO 4217 currency code.", code="invalid_currency") from exc
    now = as_of or timezone.now()

    coupon = Coupon.objects.filter(code=norm_code).first()
    if coupon is None:
        raise PromotionError("Coupon not found.", code="coupon_not_found")
    if not coupon.is_active:
        raise PromotionError("Coupon is not active.", code="coupon_inactive")
    if now < coupon.starts_at:
        raise PromotionError("Coupon is not yet valid.", code="coupon_not_started")
    if coupon.ends_at is not None and now >= coupon.ends_at:
        raise PromotionError("Coupon has expired.", code="coupon_expired")
    if coupon.discount_type == DiscountType.FREE_SHIPPING:
        raise PromotionError(
            "Free shipping promotion funding/allocation policy is not yet approved.",
            code="free_shipping_policy_unresolved",
        )
    if coupon.first_order_only:
        raise PromotionError(
            "First-order eligibility definition is not yet approved.",
            code="first_order_policy_unresolved",
        )
    if coupon.currency and coupon.currency != norm_curr:
        raise PromotionError("Coupon currency does not match order currency.", code="currency_mismatch")

    if coupon.owner_type == PromotionOwnerType.VENDOR:
        v_status = Vendor.objects.filter(pk=coupon.vendor_id).values_list("status", flat=True).first()
        if v_status != VendorStatus.ACTIVE:
            raise PromotionError("Coupon vendor is not active.", code="vendor_not_active")

    active_q = _active_usage_filter(now)
    if coupon.global_usage_limit is not None:
        used_global = CouponRedemption.objects.filter(coupon=coupon).filter(active_q).count()
        if used_global >= coupon.global_usage_limit:
            raise PromotionError("Coupon usage limit has been reached.", code="global_usage_limit_exceeded")
    if coupon.per_customer_usage_limit is not None:
        used_cust = CouponRedemption.objects.filter(coupon=coupon, customer=db_cust).filter(active_q).count()
        if used_cust >= coupon.per_customer_usage_limit:
            raise PromotionError("Per-customer coupon usage limit has been reached.", code="customer_usage_limit_exceeded")

    eligible_lines = _resolve_eligible_lines(coupon=coupon, lines=lines, currency=norm_curr)
    if not eligible_lines:
        raise PromotionError("Coupon does not apply to any items in this selection.", code="no_eligible_items")

    eligible_subtotal = sum((l["eligible_amount"] for l in eligible_lines), ZERO)
    if eligible_subtotal < coupon.min_purchase_amount:
        raise PromotionError("Minimum eligible purchase amount not met.", code="min_purchase_not_met")

    discount_amount = calculate_coupon_discount(coupon=coupon, eligible_subtotal=eligible_subtotal)
    allocations = allocate_coupon_discount(
        coupon=coupon, eligible_lines=eligible_lines, total_discount=discount_amount, currency=norm_curr,
    )
    return {
        "coupon": coupon,
        "code": coupon.code,
        "currency": norm_curr,
        "funding_source": coupon.funding_source,
        "eligible_subtotal": eligible_subtotal,
        "discount_amount": discount_amount,
        "eligible_lines": eligible_lines,
        "allocations": allocations,
        "tax_policy_resolved": False,
        "checkout_application_enabled": False,
    }


# Allocate Coupon Discount
def allocate_coupon_discount(
    *,
    coupon: Coupon,
    eligible_lines: list[dict],
    total_discount: Decimal,
    currency: str,
) -> list[dict]:
    """Deterministic proportional allocation with exact residual-cent reconciliation."""
    target = _dec(total_discount, "total_discount")
    sorted_lines = sorted(eligible_lines, key=lambda l: (str(l["vendor_id"]), str(l["offer_id"]), l["line_ref"]))
    total_elig = sum((_dec(l["eligible_amount"], "eligible_amount") for l in sorted_lines), ZERO)
    if total_elig <= ZERO or target <= ZERO:
        return []
    if target > total_elig:
        raise PromotionError("Total discount exceeds eligible merchandise subtotal.", code="invalid_allocation")

    shares: list[dict] = []
    running = ZERO
    for l in sorted_lines:
        elig = _dec(l["eligible_amount"], "eligible_amount")
        alloc = min(elig, quantize_money(target * elig / total_elig))
        running += alloc
        shares.append({
            "vendor_id": l["vendor_id"],
            "offer_id": l["offer_id"],
            "fulfillment_group_id": l.get("fulfillment_group_id"),
            "suborder_id": l.get("suborder_id"),
            "order_item_id": l.get("order_item_id"),
            "currency": currency,
            "eligible_amount": elig,
            "allocated_discount": alloc,
            "funding_source": coupon.funding_source,
            "funded_by_vendor_id": l["vendor_id"] if coupon.funding_source == PromotionFundingSource.VENDOR else None,
        })

    # Distribute residual cents deterministically (never exceeding eligible_amount or going negative).
    diff = target - running
    if diff != ZERO:
        step = CENT_QUANT if diff > ZERO else -CENT_QUANT
        order_idx = sorted(
            range(len(shares)),
            key=lambda i: (-shares[i]["eligible_amount"], str(shares[i]["vendor_id"]), str(shares[i]["offer_id"])),
        )
        guard = 0
        while diff != ZERO and guard < len(shares) * 1000:
            progressed = False
            for i in order_idx:
                if diff == ZERO:
                    break
                cand = shares[i]["allocated_discount"] + step
                if ZERO <= cand <= shares[i]["eligible_amount"]:
                    shares[i]["allocated_discount"] = cand
                    diff -= step
                    progressed = True
            if not progressed:
                break
            guard += 1

    reconciled = sum((s["allocated_discount"] for s in shares), ZERO)
    if reconciled != target:
        raise PromotionError("Coupon allocation failed exact rounding reconciliation.", code="allocation_mismatch")
    return shares


# ---------------------------------------------------------------------------
# Read-Only Cart Preview Helper (zero writes, zero stock holds)
# ---------------------------------------------------------------------------


# Preview Cart Coupon
def preview_cart_coupon(*, user, code: str, as_of: datetime | None = None) -> dict:
    """Read-only coupon preview against the authenticated customer's marketplace cart."""
    db_cust = _require_customer(user)
    now = as_of or timezone.now()
    summary = mkt_cart.get_marketplace_cart_summary(user=db_cust, as_of=now)
    if not summary["items"]:
        raise PromotionError("Marketplace cart is empty.", code="empty_cart")
    if summary["has_unavailable_items"]:
        raise PromotionError("Cart contains unavailable items.", code="unavailable_items")
    lines = [
        {
            "offer_id": item["offer_id"],
            "eligible_amount": item["line_total"],
            "line_ref": str(item["id"]),
        }
        for item in summary["items"]
    ]
    res = validate_coupon_eligibility(
        code=code, customer=db_cust, currency=summary["currency"], lines=lines, as_of=now,
    )
    return {
        "code": res["code"],
        "discount_type": res["coupon"].discount_type,
        "currency": res["currency"],
        "funding_source": res["funding_source"],
        "eligible_subtotal": res["eligible_subtotal"],
        "discount_amount": res["discount_amount"],
        "allocations": res["allocations"],
        "tax_policy_resolved": False,
        "checkout_application_enabled": False,
    }


# ---------------------------------------------------------------------------
# Atomic Redemption Lifecycle
# ---------------------------------------------------------------------------


# Reserve Coupon Redemption
@transaction.atomic
def reserve_coupon_redemption(
    *,
    code: str,
    customer,
    currency: str,
    lines: list[dict],
    idempotency_key: str,
    expires_at: datetime,
    checkout_session_id=None,
    as_of: datetime | None = None,
) -> tuple[CouponRedemption, bool]:
    """Atomically reserve coupon usage under deterministic ``Coupon`` row lock.

    Lock order: ``User -> MarketplaceCheckoutSession (if provided) -> Coupon``.
    """
    norm_code = _norm_code(code)
    db_cust = _require_customer(customer)
    if not isinstance(idempotency_key, str) or not (1 <= len(idempotency_key.strip()) <= 128):
        raise PromotionError("Valid idempotency_key is required.", code="invalid_idempotency_key")
    idem = idempotency_key.strip()
    now = as_of or timezone.now()
    if expires_at is None or expires_at <= now:
        raise PromotionError("Reservation expiry must be in the future.", code="invalid_expiry")

    session_obj = None
    if checkout_session_id is not None:
        sid = _uuid(checkout_session_id, "checkout_session_id")
        session_obj = MarketplaceCheckoutSession.objects.select_for_update().filter(pk=sid, customer=db_cust).first()
        if session_obj is None:
            raise PromotionError("Checkout session not found.", code="session_not_found")
        if session_obj.status != MarketplaceCheckoutStatus.RESERVED or session_obj.expires_at is None:
            raise PromotionError("Checkout session must be RESERVED with a deadline.", code="invalid_checkout_state")
        if expires_at > session_obj.expires_at:
            raise PromotionError("Coupon reservation cannot outlive checkout session deadline.", code="expiry_exceeds_checkout")

    coupon = Coupon.objects.select_for_update().filter(code=norm_code).first()
    if coupon is None:
        raise PromotionError("Coupon not found.", code="coupon_not_found")

    existing = (
        CouponRedemption.objects.select_for_update()
        .filter(coupon=coupon, customer=db_cust, idempotency_key=idem)
        .first()
    )
    elig = validate_coupon_eligibility(code=norm_code, customer=db_cust, currency=currency, lines=lines, as_of=now) if existing is None else None
    if existing is not None:
        # Compare canonical identity against existing reservation (no double usage).
        norm_curr = validate_iso_4217_currency(currency)
        check_discount = calculate_coupon_discount(
            coupon=coupon,
            eligible_subtotal=sum((_dec(l["eligible_amount"], "eligible_amount") for l in lines), ZERO),
        )
        req_fp_existing = _request_fingerprint(
            coupon.pk, db_cust.pk, session_obj.pk if session_obj else None, norm_curr, check_discount, lines,
        )
        if existing.request_fingerprint != req_fp_existing:
            raise PromotionError("Idempotency key already used with different parameters.", code="idempotency_conflict")
        return existing, False

    req_fp = _request_fingerprint(
        coupon.pk,
        db_cust.pk,
        session_obj.pk if session_obj else None,
        elig["currency"],
        elig["discount_amount"],
        lines,
    )
    try:
        redemption = CouponRedemption.objects.create(
            coupon=coupon,
            customer=db_cust,
            checkout_session=session_obj,
            idempotency_key=idem,
            request_fingerprint=req_fp,
            status=CouponRedemptionStatus.RESERVED,
            currency=elig["currency"],
            discount_amount=elig["discount_amount"],
            funding_source=coupon.funding_source,
            reserved_at=now,
            expires_at=expires_at,
        )
        for alloc in elig["allocations"]:
            CouponDiscountAllocation.objects.create(
                redemption=redemption,
                vendor_id=alloc["vendor_id"],
                offer_id=alloc["offer_id"],
                fulfillment_group_id=alloc["fulfillment_group_id"],
                suborder_id=alloc["suborder_id"],
                order_item_id=alloc["order_item_id"],
                currency=alloc["currency"],
                eligible_amount=alloc["eligible_amount"],
                allocated_discount=alloc["allocated_discount"],
                funding_source=alloc["funding_source"],
                funded_by_vendor_id=alloc["funded_by_vendor_id"],
            )
    except (IntegrityError, ValidationError) as exc:
        raise PromotionError(f"Coupon reservation conflict: {exc}", code="redemption_conflict") from exc
    return redemption, True


# Confirm Coupon Redemption
def confirm_coupon_redemption(*, redemption_id, order_id=None, now: datetime | None = None):
    """Fail-closed until checkout/order/tax/payment coupon integration is approved."""
    raise PromotionError(
        "Final coupon redemption confirmation is disabled until checkout, tax, order, and payment integration is approved.",
        code="coupon_checkout_integration_disabled",
    )


# Release Coupon Redemption
@transaction.atomic
def release_coupon_redemption(*, redemption_id, reason: str = "Released", now: datetime | None = None) -> CouponRedemption:
    rid = _uuid(redemption_id, "redemption_id")
    current_time = now or timezone.now()
    red = CouponRedemption.objects.select_for_update().filter(pk=rid).first()
    if red is None:
        raise PromotionError("Coupon redemption not found.", code="not_found")
    if red.status == CouponRedemptionStatus.RELEASED:
        return red
    if red.status == CouponRedemptionStatus.REDEEMED:
        raise PromotionError("Redeemed coupons cannot be automatically released.", code="already_redeemed")
    if red.status == CouponRedemptionStatus.EXPIRED:
        raise PromotionError("Expired redemption cannot be released.", code="already_expired")
    red.status = CouponRedemptionStatus.RELEASED
    red.released_at = current_time
    red.release_reason = (reason or "Released").strip()[:255]
    red.save(update_fields=["status", "released_at", "release_reason"])
    return red


# Expire Coupon Redemptions
def expire_coupon_redemptions(*, now: datetime | None = None, limit: int = 100) -> dict:
    """Batch-expire due RESERVED redemptions (independent of public feature gates)."""
    if type(limit) is not int or limit < 1:
        raise PromotionError("Invalid batch limit.", code="invalid_limit")
    current_time = now or timezone.now()
    due_ids = list(
        CouponRedemption.objects.filter(
            status=CouponRedemptionStatus.RESERVED, expires_at__lte=current_time,
        )
        .order_by("expires_at", "id")
        .values_list("pk", flat=True)[:limit]
    )
    expired = 0
    for rid in due_ids:
        with transaction.atomic():
            red = CouponRedemption.objects.select_for_update().filter(
                pk=rid, status=CouponRedemptionStatus.RESERVED, expires_at__lte=current_time,
            ).first()
            if red is not None:
                red.status = CouponRedemptionStatus.EXPIRED
                red.save(update_fields=["status"])
                expired += 1
    return {"checked_count": len(due_ids), "expired_count": expired, "executed_at": current_time}


# ---------------------------------------------------------------------------
# Public Offer Discovery (FE-1C — read-only, fail-closed defaults)
# ---------------------------------------------------------------------------

_PUBLIC_OFFER_DISCOUNT_TYPES = (DiscountType.PERCENTAGE, DiscountType.FIXED_AMOUNT)
_PUBLIC_OFFER_ORDERINGS = (
    "starts_at", "-starts_at",
    "ends_at", "-ends_at",
    "discount_value", "-discount_value",
    "code", "-code",
)


# Public Offers Queryset
def public_offers_queryset(*, as_of: datetime | None = None):
    """Strictly active, published, non-expired, non-private, non-exhausted offers.

    Excludes:
    - Unpublished / private coupons (``is_public=False``)
    - Inactive coupons (``is_active=False``)
    - Scheduled coupons (``starts_at > now``)
    - Expired coupons (``ends_at <= now``)
    - Non-active vendor coupons (``vendor.status != ACTIVE``)
    - Customer-specific / policy-unresolved first-order coupons (``first_order_only=True``)
    - Policy-unresolved free-shipping coupons (``discount_type == FREE_SHIPPING``)
    - Globally exhausted coupons (active redemptions >= ``global_usage_limit``)
    """
    now = as_of or timezone.now()
    return (
        Coupon.objects.filter(
            is_public=True,
            is_active=True,
            starts_at__lte=now,
            first_order_only=False,
            discount_type__in=_PUBLIC_OFFER_DISCOUNT_TYPES,
        )
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gt=now))
        .filter(
            Q(owner_type=PromotionOwnerType.PLATFORM)
            | Q(owner_type=PromotionOwnerType.VENDOR, vendor__status=VendorStatus.ACTIVE)
        )
        .annotate(
            _active_redemptions=Count(
                "redemptions",
                filter=Q(redemptions__status=CouponRedemptionStatus.REDEEMED)
                | Q(redemptions__status=CouponRedemptionStatus.RESERVED, redemptions__expires_at__gt=now),
            )
        )
        .filter(
            Q(global_usage_limit__isnull=True)
            | Q(_active_redemptions__lt=F("global_usage_limit"))
        )
        .select_related("vendor")
        .prefetch_related("target_products", "target_categories")
    )


# Serialize Public Offer
def serialize_public_offer(coupon: Coupon) -> dict:
    """Serialize a discoverable offer with zero internal or sensitive fields."""
    all_products = list(coupon.target_products.all())
    all_categories = list(coupon.target_categories.all())
    vendor_payload = None
    if coupon.owner_type == PromotionOwnerType.VENDOR and coupon.vendor is not None:
        vendor_payload = {
            "id": coupon.vendor.pk,
            "store_name": coupon.vendor.store_name or "",
            "slug": coupon.vendor.slug or "",
        }
    return {
        "code": coupon.code,
        "name": coupon.name,
        "description": coupon.description,
        "public_terms": coupon.public_terms,
        "scope": coupon.owner_type,
        "vendor": vendor_payload,
        "discount_type": coupon.discount_type,
        "discount_value": coupon.discount_value,
        "currency": coupon.currency,
        "min_purchase_amount": coupon.min_purchase_amount,
        "max_discount_amount": coupon.max_discount_amount,
        "starts_at": coupon.starts_at,
        "ends_at": coupon.ends_at,
        "eligibility_scope": {
            "applies_to_all_products": len(all_products) == 0,
            "applies_to_all_categories": len(all_categories) == 0,
            "products": [
                {"id": p.pk, "name": p.name, "slug": p.slug}
                for p in sorted(all_products, key=lambda x: (x.name, str(x.pk)))
                if p.is_active
            ],
            "categories": [
                {"id": c.pk, "name": c.name, "slug": c.slug}
                for c in sorted(all_categories, key=lambda x: (x.name, str(x.pk)))
                if c.is_active
            ],
        },
        "discovery_only": True,
        "tax_policy_resolved": False,
        "checkout_application_enabled": False,
    }


# List Public Offers
def list_public_offers(
    *,
    search: str = "",
    scope: str = "",
    vendor_id=None,
    vendor_slug: str = "",
    category_id=None,
    product_id=None,
    discount_type: str = "",
    currency: str = "",
    ordering: str = "-starts_at",
    page: int = 1,
    page_size: int = 20,
    as_of: datetime | None = None,
) -> dict:
    """List publicly discoverable offers with safe filtering and pagination."""
    qs = public_offers_queryset(as_of=as_of)

    clean_search = (search or "").strip()
    if clean_search:
        qs = qs.filter(
            Q(code__icontains=clean_search)
            | Q(name__icontains=clean_search)
            | Q(public_terms__icontains=clean_search)
        )

    clean_scope = (scope or "").strip().upper()
    if clean_scope:
        if clean_scope not in PromotionOwnerType.values:
            raise PromotionError("Invalid scope filter.", code="invalid_filter")
        qs = qs.filter(owner_type=clean_scope)

    if vendor_id is not None:
        vid = _uuid(vendor_id, "vendor_id")
        qs = qs.filter(owner_type=PromotionOwnerType.VENDOR, vendor_id=vid)

    clean_slug = (vendor_slug or "").strip().lower()
    if clean_slug:
        qs = qs.filter(owner_type=PromotionOwnerType.VENDOR, vendor__slug=clean_slug)

    if product_id is not None:
        pid = _uuid(product_id, "product_id")
        any_prod = Exists(Coupon.target_products.through.objects.filter(coupon_id=OuterRef("pk")))
        match_prod = Exists(
            Coupon.target_products.through.objects.filter(coupon_id=OuterRef("pk"), product_id=pid)
        )
        qs = qs.filter(~any_prod | match_prod)

    if category_id is not None:
        cid = _uuid(category_id, "category_id")
        any_cat = Exists(Coupon.target_categories.through.objects.filter(coupon_id=OuterRef("pk")))
        match_cat = Exists(
            Coupon.target_categories.through.objects.filter(coupon_id=OuterRef("pk"), category_id=cid)
        )
        qs = qs.filter(~any_cat | match_cat)

    clean_dt = (discount_type or "").strip().upper()
    if clean_dt:
        if clean_dt not in _PUBLIC_OFFER_DISCOUNT_TYPES:
            raise PromotionError("Invalid discount_type filter.", code="invalid_filter")
        qs = qs.filter(discount_type=clean_dt)

    clean_curr = (currency or "").strip().upper()
    if clean_curr:
        try:
            clean_curr = validate_iso_4217_currency(clean_curr)
        except ValidationError as exc:
            raise PromotionError("Invalid currency filter.", code="invalid_currency") from exc
        qs = qs.filter(currency=clean_curr)

    clean_order = (ordering or "-starts_at").strip()
    if clean_order not in _PUBLIC_OFFER_ORDERINGS:
        raise PromotionError("Invalid ordering filter.", code="invalid_filter")
    qs = qs.order_by(clean_order, "-id")

    total = qs.count()
    offset = (page - 1) * page_size
    rows = list(qs[offset : offset + page_size])
    return {
        "count": total,
        "page": page,
        "page_size": page_size,
        "discovery_only": True,
        "tax_policy_resolved": False,
        "checkout_application_enabled": False,
        "results": [serialize_public_offer(c) for c in rows],
    }


# Get Public Offer
def get_public_offer(*, code: str, as_of: datetime | None = None) -> dict:
    """Return a single publicly discoverable offer by normalized coupon code."""
    norm_code = (code or "").strip().upper() if isinstance(code, str) else ""
    if not norm_code:
        raise PromotionError("Public offer not found.", code="offer_not_found")
    coupon = public_offers_queryset(as_of=as_of).filter(code=norm_code).first()
    if coupon is None:
        raise PromotionError("Public offer not found.", code="offer_not_found")
    return serialize_public_offer(coupon)
