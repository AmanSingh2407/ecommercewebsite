"""Vendor-offer-specific pricing, bulk tiers, history, and deterministic resolution (MV-1F.7D).

Reuses ``catalog.pricing`` calculation, rounding, currency, and lock primitives.
Never falls back to another vendor's price or to legacy ``ProductPrice``.
Does not publish offers, reserve inventory, or integrate with checkout/orders.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.utils import timezone

from authorization.services import has_permission
from store.models import StoreConfig
from vendors import activation_services as lifecycle
from vendors.models import Vendor, VendorMembership, VendorStatus
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorValidationError,
    _require_active_owner,
    _require_eligible_user,
    get_current_vendor_membership,
)

from .models import (
    OfferReviewStatus as State,
    TaxRate,
    VendorOffer,
    VendorOfferBulkPriceTier,
    VendorOfferEvent,
    VendorOfferPrice,
    VendorOfferPriceHistory,
    VendorOfferReview,
)
from .offer_services import _id, _lock_vendor, _operational_offers
from .pricing import (
    ZERO,
    acquire_store_config_lock,
    acquire_tax_rate_lock,
    calculate_price_breakdown,
    get_store_pricing_settings,
    parse_store_pricing_settings,
    quantize_money,
    resolve_effective_tax_and_inclusivity,
    to_finite_decimal,
    validate_currency_for_store,
    validate_price_within_mrp,
)
from .services import load_category_visibility_map, validate_catalog_item_visibility

VIEW_OFFER_PRICING = "catalog.offer.pricing.view"
MANAGE_OFFER_PRICING = "catalog.offer.pricing.manage"

_UNSET = object()


# Bulk Tier DTO
@dataclass(frozen=True, slots=True)
class BulkTierDTO:
    id: UUID
    min_quantity: int
    max_quantity: int | None
    unit_selling_price: Decimal
    is_active: bool


# Offer Price DTO
@dataclass(frozen=True, slots=True)
class OfferPriceDTO:
    id: UUID
    offer_id: UUID
    vendor_id: UUID
    currency: str
    mrp: Decimal
    selling_price: Decimal
    tax_rate_id: UUID | None
    tax_rate_code: str | None
    is_tax_inclusive: bool | None
    effective_from: datetime | None
    effective_until: datetime | None
    is_active: bool
    bulk_tiers: tuple[BulkTierDTO, ...]


# Offer Price History DTO
@dataclass(frozen=True, slots=True)
class OfferPriceHistoryDTO:
    id: UUID
    offer_id: UUID
    offer_price_id: UUID | None
    sequence: int
    action: str
    actor_id: int
    currency: str
    mrp: Decimal
    selling_price: Decimal
    tax_rate_id: UUID | None
    is_tax_inclusive: bool | None
    effective_from: datetime | None
    effective_until: datetime | None
    is_active: bool
    bulk_tiers_snapshot: tuple[dict, ...]
    created_at: datetime


# Resolved Offer Price
@dataclass(frozen=True, slots=True)
class ResolvedOfferPrice:
    offer_id: UUID
    vendor_id: UUID
    offer_price_id: UUID
    currency: str
    quantity: int
    applied_bulk_tier_id: UUID | None
    mrp: Decimal
    unit_selling_price: Decimal
    unit_base_price: Decimal
    unit_tax_amount: Decimal
    unit_final_price: Decimal
    unit_discount_amount: Decimal
    discount_percentage: Decimal
    tax_rate_id: UUID | None
    tax_rate_code: str | None
    tax_percentage: Decimal
    is_tax_inclusive: bool
    line_base_price: Decimal
    line_tax_amount: Decimal
    line_final_price: Decimal
    line_discount_amount: Decimal
    review_status: str
    seller_disabled: bool
    admin_suspended: bool
    vendor_eligible: bool
    target_visible: bool
    is_customer_purchasable: bool


# Authorize Pricing Actor
def _authorize_pricing_actor(*, actor, vendor_id: UUID, manage: bool):
    """Allow the offer's active OWNER, or an unaffiliated admin with explicit pricing permission."""
    member = get_current_vendor_membership(user=actor)
    if member is not None:
        if member.vendor_id != vendor_id:
            # Hide cross-vendor offer existence.
            raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
        db_user, _ = _require_active_owner(actor=actor, vendor_id=vendor_id)
        return db_user, False
    perm = MANAGE_OFFER_PRICING if manage else VIEW_OFFER_PRICING
    db_actor = _require_eligible_user(actor)
    if VendorMembership.objects.filter(user_id=db_actor.pk, vendor_id=vendor_id).exists():
        raise VendorPermissionError("Conflicted membership cannot access offer pricing.", code="ACCESS_DENIED")
    if db_actor.is_superuser or not has_permission(db_actor, perm):
        raise VendorPermissionError("Actor lacks required offer pricing permission.", code="ACCESS_DENIED")
    return db_actor, True


# Resolve Offer Vendor
def _resolve_offer_vendor(offer_id, vendor_id=None) -> UUID:
    oid = _id(offer_id)
    found = VendorOffer.objects.filter(pk=oid).values_list("vendor_id", flat=True).first()
    if found is None:
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
    if vendor_id is not None and found != _id(vendor_id):
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
    return found


# Lock Store And Tax
def _lock_store_and_tax(tax_rate_id=None):
    acquire_store_config_lock(exclusive=False)
    locked_config = StoreConfig.objects.select_for_update().order_by("id").first()
    store_settings = (
        parse_store_pricing_settings(locked_config.currency, locked_config.tax_configuration)
        if locked_config is not None
        else parse_store_pricing_settings("INR", {})
    )
    locked_tax = None
    if tax_rate_id is not None:
        tid = _id(tax_rate_id)
        acquire_tax_rate_lock(tid, exclusive=False)
        locked_tax = TaxRate.objects.select_for_update().filter(pk=tid).first()
        if locked_tax is None:
            raise VendorValidationError("Tax rate not found.", code="INVALID_TAX_RATE")
    return store_settings, locked_tax


def _assert_vendor_open_for_pricing(vendor_id: UUID) -> None:
    status = Vendor.objects.filter(pk=vendor_id).values_list("status", flat=True).first()
    if status == VendorStatus.CLOSED:
        raise VendorConflictError("Cannot modify pricing for a closed vendor.", code="VENDOR_CLOSED")


# Tier Snapshot
def _tier_snapshot(tiers) -> list[dict]:
    return [
        {
            "min_quantity": t.min_quantity,
            "max_quantity": t.max_quantity,
            "unit_selling_price": f"{t.unit_selling_price:.2f}",
        }
        for t in sorted(tiers, key=lambda x: x.min_quantity)
        if t.is_active
    ]


# Append Price History
def _append_price_history(
    *,
    offer_price: VendorOfferPrice,
    actor_id: int,
    action: str,
    tiers=None,
) -> VendorOfferPriceHistory:
    max_seq = (
        VendorOfferPriceHistory.objects.filter(offer_id=offer_price.offer_id)
        .aggregate(max_seq=Max("sequence"))["max_seq"]
    )
    if tiers is None:
        tiers = list(offer_price.bulk_tiers.filter(is_active=True).order_by("min_quantity"))
    return VendorOfferPriceHistory.objects.create(
        offer_id=offer_price.offer_id,
        offer_price=offer_price,
        sequence=(max_seq or 0) + 1,
        action=action,
        actor_id=actor_id,
        currency=offer_price.currency,
        mrp=offer_price.mrp,
        selling_price=offer_price.selling_price,
        tax_rate_id=offer_price.tax_rate_id,
        is_tax_inclusive=offer_price.is_tax_inclusive,
        effective_from=offer_price.effective_from,
        effective_until=offer_price.effective_until,
        is_active=offer_price.is_active,
        bulk_tiers_snapshot=_tier_snapshot(tiers),
    )


# To Price DTO
def _to_price_dto(offer_price: VendorOfferPrice, *, vendor_id: UUID) -> OfferPriceDTO:
    tiers = tuple(
        BulkTierDTO(
            id=t.pk,
            min_quantity=t.min_quantity,
            max_quantity=t.max_quantity,
            unit_selling_price=t.unit_selling_price,
            is_active=t.is_active,
        )
        for t in offer_price.bulk_tiers.all().order_by("min_quantity", "id")
    )
    return OfferPriceDTO(
        id=offer_price.pk,
        offer_id=offer_price.offer_id,
        vendor_id=vendor_id,
        currency=offer_price.currency,
        mrp=offer_price.mrp,
        selling_price=offer_price.selling_price,
        tax_rate_id=offer_price.tax_rate_id,
        tax_rate_code=offer_price.tax_rate.code if offer_price.tax_rate_id else None,
        is_tax_inclusive=offer_price.is_tax_inclusive,
        effective_from=offer_price.effective_from,
        effective_until=offer_price.effective_until,
        is_active=offer_price.is_active,
        bulk_tiers=tiers,
    )


# Validate And Normalize Tiers
def _validate_and_normalize_tiers(
    tiers,
    *,
    offer_price: VendorOfferPrice,
    store_settings: dict,
) -> list[tuple[int, int | None, Decimal]]:
    if not isinstance(tiers, (list, tuple)):
        raise VendorValidationError("Bulk pricing tiers must be a list.", code="INVALID_BULK_TIERS")
    normalized: list[tuple[int, int | None, Decimal]] = []
    for raw in tiers:
        if not isinstance(raw, dict):
            raise VendorValidationError("Each bulk tier must be a mapping.", code="INVALID_BULK_TIERS")
        min_q = raw.get("min_quantity")
        max_q = raw.get("max_quantity")
        if type(min_q) is not int or min_q < 1:
            raise VendorValidationError("min_quantity must be a positive integer.", code="INVALID_BULK_QUANTITY")
        if max_q is not None and (type(max_q) is not int or max_q < min_q):
            raise VendorValidationError("max_quantity must be null or >= min_quantity.", code="INVALID_BULK_QUANTITY")
        try:
            unit_price = to_finite_decimal(raw.get("unit_selling_price"), "unit_selling_price")
            if unit_price > offer_price.mrp:
                raise ValidationError({"unit_selling_price": "Bulk unit price cannot exceed MRP."})
            validate_price_within_mrp(
                mrp=offer_price.mrp,
                selling_price=unit_price,
                tax_rate=offer_price.tax_rate if offer_price.tax_rate_id else None,
                is_tax_inclusive=offer_price.is_tax_inclusive,
                currency=offer_price.currency,
                store_settings=store_settings,
                field_name="unit_selling_price",
            )
        except ValidationError as exc:
            raise VendorValidationError("Invalid bulk tier price.", code="INVALID_BULK_PRICE") from exc
        normalized.append((min_q, max_q, unit_price))

    normalized.sort(key=lambda item: item[0])
    for idx in range(len(normalized) - 1):
        curr_min, curr_max, _ = normalized[idx]
        next_min, _, _ = normalized[idx + 1]
        if curr_max is None or next_min <= curr_max:
            raise VendorValidationError(
                f"Bulk pricing tier starting at {curr_min} overlaps tier starting at {next_min}.",
                code="OVERLAPPING_BULK_TIERS",
            )
    return normalized


# Validate Explicit Currency
def _validate_explicit_currency(currency, *, store_settings: dict) -> str:
    if not isinstance(currency, str) or not currency.strip():
        raise VendorValidationError("Currency must be explicitly provided.", code="INVALID_CURRENCY")
    try:
        return validate_currency_for_store(currency, store_settings=store_settings)
    except ValidationError as exc:
        raise VendorValidationError(str(exc), code="INVALID_CURRENCY") from exc


# Create Offer Price
def create_offer_price(
    *,
    actor,
    offer_id,
    mrp,
    selling_price,
    currency: str,
    tax_rate_id=None,
    is_tax_inclusive: bool | None = None,
    effective_from: datetime | None = None,
    effective_until: datetime | None = None,
    is_active: bool = True,
    vendor_id=None,
) -> OfferPriceDTO:
    """Create a seller-owned price record for an offer and append CREATED history."""
    if type(is_active) is not bool:
        raise VendorValidationError("is_active must be a boolean.", code="INVALID_FLAG")
    resolved_vendor_id = _resolve_offer_vendor(offer_id, vendor_id)
    oid = _id(offer_id)
    try:
        with transaction.atomic():
            store_settings, locked_tax = _lock_store_and_tax(tax_rate_id)
            _lock_vendor(resolved_vendor_id)
            db_actor, _ = _authorize_pricing_actor(actor=actor, vendor_id=resolved_vendor_id, manage=True)
            _assert_vendor_open_for_pricing(resolved_vendor_id)
            offer = VendorOffer.objects.select_for_update().filter(pk=oid, vendor_id=resolved_vendor_id).first()
            if offer is None:
                raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
            norm_currency = _validate_explicit_currency(currency, store_settings=store_settings)
            if is_active and VendorOfferPrice.objects.filter(
                offer_id=oid, currency=norm_currency, is_active=True
            ).exists():
                raise VendorConflictError(
                    "An active price already exists for this offer and currency.",
                    code="ACTIVE_PRICE_EXISTS",
                )
            price = VendorOfferPrice(
                offer=offer,
                currency=norm_currency,
                mrp=to_finite_decimal(mrp, "mrp"),
                selling_price=to_finite_decimal(selling_price, "selling_price"),
                tax_rate=locked_tax,
                is_tax_inclusive=is_tax_inclusive,
                effective_from=effective_from,
                effective_until=effective_until,
                is_active=is_active,
            )
            price.full_clean()
            price.save()
            _append_price_history(
                offer_price=price,
                actor_id=db_actor.pk,
                action=VendorOfferPriceHistory.Action.CREATED,
                tiers=[],
            )
            return _to_price_dto(price, vendor_id=resolved_vendor_id)
    except ValidationError as exc:
        raise VendorValidationError("Invalid offer price.", code="INVALID_OFFER_PRICE") from exc
    except IntegrityError as exc:
        name = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
        if name == "offer_price_uniq_active_curr":
            raise VendorConflictError(
                "An active price already exists for this offer and currency.",
                code="ACTIVE_PRICE_EXISTS",
            ) from exc
        raise VendorConflictError("Offer price could not be saved.", code="PRICE_CONFLICT") from exc


# Update Offer Price
def update_offer_price(
    *,
    actor,
    offer_id,
    offer_price_id,
    mrp=_UNSET,
    selling_price=_UNSET,
    tax_rate_id=_UNSET,
    is_tax_inclusive=_UNSET,
    effective_from=_UNSET,
    effective_until=_UNSET,
    vendor_id=None,
) -> OfferPriceDTO:
    """Update mutable pricing fields on an offer price and append UPDATED history."""
    resolved_vendor_id = _resolve_offer_vendor(offer_id, vendor_id)
    oid = _id(offer_id)
    pid = _id(offer_price_id)
    try:
        with transaction.atomic():
            tax_lookup = None if tax_rate_id is _UNSET else tax_rate_id
            store_settings, locked_tax = _lock_store_and_tax(tax_lookup)
            _lock_vendor(resolved_vendor_id)
            db_actor, _ = _authorize_pricing_actor(actor=actor, vendor_id=resolved_vendor_id, manage=True)
            _assert_vendor_open_for_pricing(resolved_vendor_id)
            price = (
                VendorOfferPrice.objects.select_for_update(of=("self",))
                .select_related("tax_rate")
                .filter(pk=pid, offer_id=oid, offer__vendor_id=resolved_vendor_id)
                .first()
            )
            if price is None:
                raise VendorNotFoundError("Offer price not found.", code="PRICE_NOT_FOUND")
            if mrp is not _UNSET:
                price.mrp = to_finite_decimal(mrp, "mrp")
            if selling_price is not _UNSET:
                price.selling_price = to_finite_decimal(selling_price, "selling_price")
            if tax_rate_id is not _UNSET:
                price.tax_rate = locked_tax
            elif price.tax_rate_id:
                acquire_tax_rate_lock(price.tax_rate_id, exclusive=False)
                price.tax_rate = TaxRate.objects.select_for_update().get(pk=price.tax_rate_id)
            if is_tax_inclusive is not _UNSET:
                price.is_tax_inclusive = is_tax_inclusive
            if effective_from is not _UNSET:
                price.effective_from = effective_from
            if effective_until is not _UNSET:
                price.effective_until = effective_until

            price.full_clean()
            # Ensure existing active bulk tiers remain within updated MRP / tax rules.
            active_tiers = list(price.bulk_tiers.filter(is_active=True).order_by("min_quantity"))
            for tier in active_tiers:
                if tier.unit_selling_price > price.mrp:
                    raise ValidationError("Existing bulk tier exceeds updated MRP.")
                validate_price_within_mrp(
                    mrp=price.mrp,
                    selling_price=tier.unit_selling_price,
                    tax_rate=price.tax_rate if price.tax_rate_id else None,
                    is_tax_inclusive=price.is_tax_inclusive,
                    currency=price.currency,
                    store_settings=store_settings,
                    field_name="unit_selling_price",
                )
            price.save(update_fields=[
                "mrp", "selling_price", "tax_rate", "is_tax_inclusive",
                "effective_from", "effective_until", "updated_at",
            ])
            _append_price_history(
                offer_price=price,
                actor_id=db_actor.pk,
                action=VendorOfferPriceHistory.Action.UPDATED,
                tiers=active_tiers,
            )
            return _to_price_dto(price, vendor_id=resolved_vendor_id)
    except ValidationError as exc:
        raise VendorValidationError("Invalid offer price update.", code="INVALID_OFFER_PRICE") from exc
    except IntegrityError as exc:
        raise VendorConflictError("Offer price could not be updated.", code="PRICE_CONFLICT") from exc


# Toggle Offer Price
def _toggle_offer_price(*, actor, offer_id, offer_price_id, active: bool, vendor_id=None) -> OfferPriceDTO:
    resolved_vendor_id = _resolve_offer_vendor(offer_id, vendor_id)
    oid = _id(offer_id)
    pid = _id(offer_price_id)
    try:
        with transaction.atomic():
            _lock_store_and_tax(None)
            _lock_vendor(resolved_vendor_id)
            db_actor, _ = _authorize_pricing_actor(actor=actor, vendor_id=resolved_vendor_id, manage=True)
            _assert_vendor_open_for_pricing(resolved_vendor_id)
            price = (
                VendorOfferPrice.objects.select_for_update(of=("self",))
                .select_related("tax_rate")
                .filter(pk=pid, offer_id=oid, offer__vendor_id=resolved_vendor_id)
                .first()
            )
            if price is None:
                raise VendorNotFoundError("Offer price not found.", code="PRICE_NOT_FOUND")
            if price.is_active == active:
                raise VendorConflictError("Offer price state unchanged.", code="PRICE_STATE_UNCHANGED")
            if active:
                if VendorOfferPrice.objects.filter(
                    offer_id=oid, currency=price.currency, is_active=True
                ).exclude(pk=pid).exists():
                    raise VendorConflictError(
                        "Another active price already exists for this offer and currency.",
                        code="ACTIVE_PRICE_EXISTS",
                    )
                price.is_active = True
                price.full_clean()
                action = VendorOfferPriceHistory.Action.ACTIVATED
            else:
                price.is_active = False
                action = VendorOfferPriceHistory.Action.DEACTIVATED
            price.save(update_fields=["is_active", "updated_at"])
            _append_price_history(offer_price=price, actor_id=db_actor.pk, action=action)
            return _to_price_dto(price, vendor_id=resolved_vendor_id)
    except ValidationError as exc:
        raise VendorValidationError("Invalid offer price state change.", code="INVALID_OFFER_PRICE") from exc
    except IntegrityError as exc:
        raise VendorConflictError("Offer price state could not be updated.", code="PRICE_CONFLICT") from exc


# Activate Offer Price
def activate_offer_price(*, actor, offer_id, offer_price_id, vendor_id=None) -> OfferPriceDTO:
    return _toggle_offer_price(actor=actor, offer_id=offer_id, offer_price_id=offer_price_id, active=True, vendor_id=vendor_id)


# Deactivate Offer Price
def deactivate_offer_price(*, actor, offer_id, offer_price_id, vendor_id=None) -> OfferPriceDTO:
    return _toggle_offer_price(actor=actor, offer_id=offer_id, offer_price_id=offer_price_id, active=False, vendor_id=vendor_id)


# Set Offer Bulk Price Tiers
def set_offer_bulk_price_tiers(*, actor, offer_id, offer_price_id, tiers, vendor_id=None) -> OfferPriceDTO:
    """Atomically replace active bulk pricing tiers for an offer price and record snapshot history."""
    resolved_vendor_id = _resolve_offer_vendor(offer_id, vendor_id)
    oid = _id(offer_id)
    pid = _id(offer_price_id)
    with transaction.atomic():
        store_settings, _ = _lock_store_and_tax(None)
        _lock_vendor(resolved_vendor_id)
        db_actor, _ = _authorize_pricing_actor(actor=actor, vendor_id=resolved_vendor_id, manage=True)
        _assert_vendor_open_for_pricing(resolved_vendor_id)
        price = (
            VendorOfferPrice.objects.select_for_update(of=("self",))
            .select_related("tax_rate")
            .filter(pk=pid, offer_id=oid, offer__vendor_id=resolved_vendor_id)
            .first()
        )
        if price is None:
            raise VendorNotFoundError("Offer price not found.", code="PRICE_NOT_FOUND")
        if price.tax_rate_id:
            acquire_tax_rate_lock(price.tax_rate_id, exclusive=False)
            price.tax_rate = TaxRate.objects.select_for_update().get(pk=price.tax_rate_id)
        normalized = _validate_and_normalize_tiers(tiers, offer_price=price, store_settings=store_settings)
        # Deactivate prior active tiers (preserve history rather than deleting).
        VendorOfferBulkPriceTier.objects.filter(offer_price_id=pid, is_active=True).update(
            is_active=False, updated_at=timezone.now(),
        )
        created = [
            VendorOfferBulkPriceTier.objects.create(
                offer_price=price,
                min_quantity=min_q,
                max_quantity=max_q,
                unit_selling_price=unit_price,
                is_active=True,
            )
            for min_q, max_q, unit_price in normalized
        ]
        _append_price_history(
            offer_price=price,
            actor_id=db_actor.pk,
            action=VendorOfferPriceHistory.Action.BULK_TIERS_UPDATED,
            tiers=created,
        )
        return _to_price_dto(price, vendor_id=resolved_vendor_id)


# Get Offer Price
def get_offer_price(
    *,
    actor,
    offer_id,
    currency: str | None = None,
    offer_price_id=None,
    vendor_id=None,
    include_inactive: bool = False,
) -> OfferPriceDTO:
    """Retrieve one offer price belonging to the authorized vendor or explicit admin."""
    resolved_vendor_id = _resolve_offer_vendor(offer_id, vendor_id)
    _authorize_pricing_actor(actor=actor, vendor_id=resolved_vendor_id, manage=False)
    qs = (
        VendorOfferPrice.objects.filter(offer_id=_id(offer_id), offer__vendor_id=resolved_vendor_id)
        .select_related("tax_rate")
        .prefetch_related("bulk_tiers")
    )
    if offer_price_id is not None:
        qs = qs.filter(pk=_id(offer_price_id))
    elif currency is not None:
        norm_curr = _validate_explicit_currency(currency, store_settings=get_store_pricing_settings())
        qs = qs.filter(currency=norm_curr)
    if not include_inactive:
        qs = qs.filter(is_active=True)
    price = qs.order_by("-is_active", "-updated_at", "id").first()
    if price is None:
        raise VendorNotFoundError("Offer price not found.", code="PRICE_NOT_FOUND")
    return _to_price_dto(price, vendor_id=resolved_vendor_id)


# Get Offer Price History
def get_offer_price_history(
    *,
    actor,
    offer_id,
    currency: str | None = None,
    vendor_id=None,
) -> tuple[OfferPriceHistoryDTO, ...]:
    """Retrieve append-only price history for an authorized offer."""
    resolved_vendor_id = _resolve_offer_vendor(offer_id, vendor_id)
    _authorize_pricing_actor(actor=actor, vendor_id=resolved_vendor_id, manage=False)
    qs = VendorOfferPriceHistory.objects.filter(offer_id=_id(offer_id)).order_by("-sequence")
    if currency is not None:
        norm_curr = _validate_explicit_currency(currency, store_settings=get_store_pricing_settings())
        qs = qs.filter(currency=norm_curr)
    return tuple(
        OfferPriceHistoryDTO(
            id=row.pk,
            offer_id=row.offer_id,
            offer_price_id=row.offer_price_id,
            sequence=row.sequence,
            action=row.action,
            actor_id=row.actor_id,
            currency=row.currency,
            mrp=row.mrp,
            selling_price=row.selling_price,
            tax_rate_id=row.tax_rate_id,
            is_tax_inclusive=row.is_tax_inclusive,
            effective_from=row.effective_from,
            effective_until=row.effective_until,
            is_active=row.is_active,
            bulk_tiers_snapshot=tuple(row.bulk_tiers_snapshot or ()),
            created_at=row.created_at,
        )
        for row in qs
    )


# Vendor-Specific Offer Price Resolution
def resolve_offer_price(
    *,
    offer_id,
    currency: str,
    quantity: int = 1,
    as_of: datetime | None = None,
) -> ResolvedOfferPrice:
    """Deterministically resolve the applicable server-side price for one (offer, currency, quantity).

    Never falls back to another vendor's offer or to legacy ``ProductPrice``.
    Always sets ``is_customer_purchasable=False`` because inventory allocation
    and storefront publication remain separate phases.
    """
    if type(quantity) is not int or quantity < 1:
        raise VendorValidationError("Quantity must be a positive integer.", code="INVALID_QUANTITY")
    oid = _id(offer_id)
    store_settings = get_store_pricing_settings()
    norm_currency = _validate_explicit_currency(currency, store_settings=store_settings)
    now = as_of or timezone.now()
    if timezone.is_naive(now):
        raise VendorValidationError("as_of must be timezone-aware.", code="INVALID_TIMESTAMP")

    offer = (
        _operational_offers()
        .select_related("product__brand", "variant")
        .filter(pk=oid)
        .first()
    )
    if offer is None:
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")

    price = (
        VendorOfferPrice.objects.filter(offer_id=oid, currency=norm_currency, is_active=True)
        .filter(Q(effective_from__isnull=True) | Q(effective_from__lte=now))
        .filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now))
        .select_related("tax_rate")
        .prefetch_related("bulk_tiers")
        .first()
    )
    if price is None:
        raise VendorNotFoundError("No active offer price applies for this currency.", code="PRICE_NOT_AVAILABLE")

    matched_tier = None
    for tier in price.bulk_tiers.all():
        if not tier.is_active:
            continue
        if tier.min_quantity <= quantity and (tier.max_quantity is None or quantity <= tier.max_quantity):
            if matched_tier is None or tier.min_quantity > matched_tier.min_quantity:
                matched_tier = tier

    unit_selling = matched_tier.unit_selling_price if matched_tier is not None else price.selling_price
    eff_rate, eff_inclusive = resolve_effective_tax_and_inclusivity(
        tax_rate=price.tax_rate if price.tax_rate_id else None,
        is_tax_inclusive=price.is_tax_inclusive,
        store_settings=store_settings,
    )
    unit_breakdown = calculate_price_breakdown(
        mrp=price.mrp,
        selling_price=unit_selling,
        tax_percentage=eff_rate,
        is_tax_inclusive=eff_inclusive,
        currency=price.currency,
    )
    if unit_breakdown["final_price"] > price.mrp:
        raise VendorConflictError("Resolved price exceeds MRP ceiling.", code="PRICE_EXCEEDS_MRP")

    qty_dec = Decimal(quantity)
    if eff_inclusive:
        line_final = quantize_money(unit_breakdown["final_price"] * qty_dec)
        line_base = quantize_money(unit_breakdown["base_price"] * qty_dec)
        line_tax = line_final - line_base
    else:
        line_base = quantize_money(unit_breakdown["base_price"] * qty_dec)
        line_tax = quantize_money(unit_breakdown["tax_amount"] * qty_dec)
        line_final = line_base + line_tax
    line_discount = max(ZERO, quantize_money(price.mrp * qty_dec) - line_final)

    latest_review = (
        VendorOfferReview.objects.filter(offer_id=oid).order_by("-revision").values_list("status", flat=True).first()
    )
    review_status = latest_review or State.DRAFT
    seller_disabled = getattr(offer, "seller_event", None) == VendorOfferEvent.Action.DEACTIVATE
    admin_suspended = getattr(offer, "admin_event", None) == VendorOfferEvent.Action.SUSPEND
    vendor_eligible = lifecycle.can_vendor_sell(offer.vendor_id).can_sell
    target_visible = validate_catalog_item_visibility(
        offer.product, offer.variant, category_map=load_category_visibility_map(),
    )[0]

    return ResolvedOfferPrice(
        offer_id=offer.pk,
        vendor_id=offer.vendor_id,
        offer_price_id=price.pk,
        currency=price.currency,
        quantity=quantity,
        applied_bulk_tier_id=matched_tier.pk if matched_tier is not None else None,
        mrp=unit_breakdown["mrp"],
        unit_selling_price=unit_breakdown["selling_price"],
        unit_base_price=unit_breakdown["base_price"],
        unit_tax_amount=unit_breakdown["tax_amount"],
        unit_final_price=unit_breakdown["final_price"],
        unit_discount_amount=unit_breakdown["discount_amount"],
        discount_percentage=unit_breakdown["discount_percentage"],
        tax_rate_id=price.tax_rate_id,
        tax_rate_code=price.tax_rate.code if price.tax_rate_id else None,
        tax_percentage=unit_breakdown["tax_percentage"],
        is_tax_inclusive=eff_inclusive,
        line_base_price=line_base,
        line_tax_amount=line_tax,
        line_final_price=line_final,
        line_discount_amount=line_discount,
        review_status=review_status,
        seller_disabled=seller_disabled,
        admin_suspended=admin_suspended,
        vendor_eligible=vendor_eligible,
        target_visible=target_visible,
        is_customer_purchasable=False,
    )
