"""Administrative vendor offer discovery, approval, rejection, and suspension services (MV-1F.7C).

No REST endpoints, pricing, inventory, or storefront publication in this phase.
Approval never makes an offer customer-purchasable on its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import CharField, OuterRef, Prefetch, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from authorization.services import has_permission
from vendors import activation_services as lifecycle
from vendors.models import VendorMembership
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorValidationError,
    _require_eligible_user,
)

from .models import (
    OfferReviewStatus as State,
    VendorOffer,
    VendorOfferEvent,
    VendorOfferReview,
)
from .offer_services import (
    APPROVE_OFFER,
    REJECT_OFFER,
    VIEW_OFFERS,
    VIEW_OFFER_HISTORY,
    _check_target,
    _id,
    _lock_vendor,
    _operational_offers,
    _validate_event_reason,
    set_offer_suspension,
)
from .services import load_category_visibility_map, validate_catalog_item_visibility

Action = VendorOfferEvent.Action


# Admin Review Entry
@dataclass(frozen=True, slots=True)
class AdminReviewEntry:
    id: UUID
    revision: int
    status: str
    submitted_by_id: int
    submitted_at: datetime
    reviewed_by_id: int | None
    reviewed_at: datetime | None
    rejection_reason: str | None


# Admin Event Entry
@dataclass(frozen=True, slots=True)
class AdminEventEntry:
    id: UUID
    sequence: int
    action: str
    actor_id: int
    withdrawal_id: UUID | None
    reason: str | None
    created_at: datetime


# Admin Offer Summary
@dataclass(frozen=True, slots=True)
class AdminOfferSummary:
    offer_id: UUID
    vendor_id: UUID
    product_id: UUID
    variant_id: UUID | None
    seller_sku: str
    status: str
    seller_disabled: bool
    admin_suspended: bool
    vendor_eligible: bool
    target_visible: bool
    is_customer_purchasable: bool
    latest_submission: AdminReviewEntry | None
    latest_event: AdminEventEntry | None
    available_admin_actions: tuple[str, ...]


# Admin Offer History
@dataclass(frozen=True, slots=True)
class AdminOfferHistory:
    offer_id: UUID
    vendor_id: UUID
    reviews: tuple[AdminReviewEntry, ...]
    events: tuple[AdminEventEntry, ...]


# Require Global Admin Perm
def _require_global_admin_perm(*, actor, perm_code: str, allow_superuser: bool = False):
    db_actor = _require_eligible_user(actor)
    if db_actor.is_superuser:
        if not allow_superuser:
            raise VendorPermissionError("Superuser bypass is disabled.", code="ADMIN_PERMISSION_DENIED")
        return db_actor
    if not has_permission(db_actor, perm_code):
        raise VendorPermissionError(
            "Actor lacks required administrative permission.",
            code="ADMIN_PERMISSION_DENIED",
        )
    return db_actor


# Resolve Offer Vendor ID
def _resolve_offer_vendor_id(offer_id, vendor_id=None) -> UUID:
    oid = _id(offer_id)
    row = VendorOffer.objects.filter(pk=oid).values_list("vendor_id", flat=True).first()
    if row is None:
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
    if vendor_id is not None and row != _id(vendor_id):
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
    return row


# Review Entry
def _review_entry(review: VendorOfferReview) -> AdminReviewEntry:
    return AdminReviewEntry(
        id=review.pk,
        revision=review.revision,
        status=review.status,
        submitted_by_id=review.submitted_by_id,
        submitted_at=review.submitted_at,
        reviewed_by_id=review.reviewed_by_id,
        reviewed_at=review.reviewed_at,
        rejection_reason=review.rejection_reason,
    )


# Event Entry
def _event_entry(event: VendorOfferEvent) -> AdminEventEntry:
    return AdminEventEntry(
        id=event.pk,
        sequence=event.sequence,
        action=event.action,
        actor_id=event.actor_id,
        withdrawal_id=event.withdrawal_id,
        reason=event.reason,
        created_at=event.created_at,
    )


# Admin Actions
def _admin_actions(status: str, suspended: bool, vendor_eligible: bool, target_visible: bool) -> tuple[str, ...]:
    actions: list[str] = []
    if status == State.PENDING_REVIEW:
        if vendor_eligible and target_visible:
            actions.append("approve")
        actions.append("reject")
    actions.append("unsuspend" if suspended else "suspend")
    return tuple(actions)


# Annotated Admin Offers
def _annotated_admin_offers():
    latest_review = VendorOfferReview.objects.filter(offer_id=OuterRef("pk")).order_by("-revision")
    return _operational_offers().annotate(
        current_status=Coalesce(
            Subquery(latest_review.values("status")[:1]),
            Value(State.DRAFT, output_field=CharField()),
        ),
        latest_submitted_at=Subquery(latest_review.values("submitted_at")[:1]),
    )


# Build Admin Summaries
def _build_admin_summaries(rows, *, vendor_eligibility_map: dict[UUID, bool] | None = None) -> tuple[AdminOfferSummary, ...]:
    offers = list(rows)
    if not offers:
        return ()
    if vendor_eligibility_map is None:
        vendor_ids = {offer.vendor_id for offer in offers}
        vendor_eligibility_map = {vid: lifecycle.can_vendor_sell(vid).can_sell for vid in vendor_ids}
    categories = load_category_visibility_map()
    summaries: list[AdminOfferSummary] = []
    for offer in offers:
        history = tuple(map(_review_entry, getattr(offer, "admin_reviews", ())))
        events = tuple(map(_event_entry, getattr(offer, "admin_events", ())))
        status = history[0].status if history else State.DRAFT
        disabled = getattr(offer, "seller_event", None) == Action.DEACTIVATE
        suspended = getattr(offer, "admin_event", None) == Action.SUSPEND
        vendor_eligible = vendor_eligibility_map[offer.vendor_id]
        target_visible = validate_catalog_item_visibility(
            offer.product, offer.variant, category_map=categories,
        )[0]
        # Approval alone never makes an offer customer-purchasable (pricing, stock, publication separate).
        summaries.append(
            AdminOfferSummary(
                offer_id=offer.pk,
                vendor_id=offer.vendor_id,
                product_id=offer.product_id,
                variant_id=offer.variant_id,
                seller_sku=offer.seller_sku,
                status=status,
                seller_disabled=disabled,
                admin_suspended=suspended,
                vendor_eligible=vendor_eligible,
                target_visible=target_visible,
                is_customer_purchasable=False,
                latest_submission=history[0] if history else None,
                latest_event=events[0] if events else None,
                available_admin_actions=_admin_actions(status, suspended, vendor_eligible, target_visible),
            )
        )
    return tuple(summaries)


# Prefetch Admin Qs
def _prefetch_admin_qs(qs):
    reviews = VendorOfferReview.objects.order_by("-revision")
    events = VendorOfferEvent.objects.order_by("-sequence")
    return qs.select_related("product__brand", "variant").prefetch_related(
        Prefetch("reviews", queryset=reviews, to_attr="admin_reviews"),
        Prefetch("events", queryset=events, to_attr="admin_events"),
    )


# List Admin Offers
def list_admin_offers(
    *,
    actor,
    status: str | None = None,
    seller_disabled: bool | None = None,
    admin_suspended: bool | None = None,
    vendor_id=None,
    product_id=None,
    variant_id=None,
    pending_queue_order: bool = False,
) -> tuple[AdminOfferSummary, ...]:
    """List offers visible to an authorized administrator, excluding conflicted vendor memberships."""
    if vendor_id is not None:
        vid = _id(vendor_id)
        db_actor = lifecycle._require_admin_perm(actor=actor, vendor_id=vid, perm_code=VIEW_OFFERS)
        qs = _annotated_admin_offers().filter(vendor_id=vid)
    else:
        db_actor = _require_global_admin_perm(actor=actor, perm_code=VIEW_OFFERS)
        conflicted_vendors = VendorMembership.objects.filter(user_id=db_actor.pk).values("vendor_id")
        qs = _annotated_admin_offers().exclude(vendor_id__in=conflicted_vendors)

    if status is not None:
        if status not in State.values:
            raise VendorValidationError("Invalid offer review status.", code="INVALID_STATUS")
        qs = qs.filter(current_status=status)
    if product_id is not None:
        qs = qs.filter(product_id=_id(product_id))
    if variant_id is not None:
        qs = qs.filter(variant_id=_id(variant_id))
    if seller_disabled is not None:
        if type(seller_disabled) is not bool:
            raise VendorValidationError("Invalid seller_disabled filter.", code="INVALID_FILTER")
        qs = qs.filter(seller_event=Action.DEACTIVATE) if seller_disabled else qs.exclude(seller_event=Action.DEACTIVATE)
    if admin_suspended is not None:
        if type(admin_suspended) is not bool:
            raise VendorValidationError("Invalid admin_suspended filter.", code="INVALID_FILTER")
        qs = qs.filter(admin_event=Action.SUSPEND) if admin_suspended else qs.exclude(admin_event=Action.SUSPEND)

    ordering = ("latest_submitted_at", "id") if pending_queue_order else ("-created_at", "id")
    return _build_admin_summaries(_prefetch_admin_qs(qs).order_by(*ordering))


# List Pending Offers
def list_pending_offers(*, actor, vendor_id=None, product_id=None, variant_id=None) -> tuple[AdminOfferSummary, ...]:
    """List offers currently awaiting review in stable oldest-submission-first queue order."""
    return list_admin_offers(
        actor=actor,
        status=State.PENDING_REVIEW,
        vendor_id=vendor_id,
        product_id=product_id,
        variant_id=variant_id,
        pending_queue_order=True,
    )


# Get Admin Offer
def get_admin_offer(*, actor, offer_id, vendor_id=None) -> AdminOfferSummary:
    """Retrieve administrative details for one offer, blocking conflicted vendor members."""
    resolved_vendor_id = _resolve_offer_vendor_id(offer_id, vendor_id)
    lifecycle._require_admin_perm(actor=actor, vendor_id=resolved_vendor_id, perm_code=VIEW_OFFERS)
    qs = _prefetch_admin_qs(_annotated_admin_offers().filter(pk=_id(offer_id), vendor_id=resolved_vendor_id))
    rows = _build_admin_summaries(qs)
    if not rows:
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
    return rows[0]


# Get Admin Offer History
def get_admin_offer_history(*, actor, offer_id, vendor_id=None) -> AdminOfferHistory:
    """Retrieve submission, review, and operational lifecycle history for an offer."""
    resolved_vendor_id = _resolve_offer_vendor_id(offer_id, vendor_id)
    lifecycle._require_admin_perm(actor=actor, vendor_id=resolved_vendor_id, perm_code=VIEW_OFFER_HISTORY)
    oid = _id(offer_id)
    reviews = tuple(map(_review_entry, VendorOfferReview.objects.filter(offer_id=oid).order_by("-revision")))
    events = tuple(map(_event_entry, VendorOfferEvent.objects.filter(offer_id=oid).order_by("-sequence")))
    return AdminOfferHistory(offer_id=oid, vendor_id=resolved_vendor_id, reviews=reviews, events=events)


# Decide Locked Offer
def _decide_locked_offer(
    *,
    actor,
    offer_id,
    decision: str,
    perm_code: str,
    vendor_id=None,
    review_id=None,
    rejection_reason: str | None = None,
) -> AdminOfferSummary:
    resolved_vendor_id = _resolve_offer_vendor_id(offer_id, vendor_id)
    oid = _id(offer_id)
    try:
        with transaction.atomic():
            _lock_vendor(resolved_vendor_id)
            reviewer = lifecycle._require_admin_perm(
                actor=actor, vendor_id=resolved_vendor_id, perm_code=perm_code,
            )
            offer = _operational_offers().filter(pk=oid, vendor_id=resolved_vendor_id).first()
            if offer is None:
                raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")

            review_qs = VendorOfferReview.objects.select_for_update(of=("self",)).filter(
                offer_id=oid, offer__vendor_id=resolved_vendor_id,
            )
            if review_id is not None:
                review = review_qs.filter(pk=_id(review_id)).first()
                if review is None:
                    raise VendorNotFoundError("Review submission not found.", code="REVIEW_NOT_FOUND")
            else:
                review = review_qs.order_by("-revision").first()
                if review is None:
                    raise VendorConflictError("Offer has no pending submission.", code="NO_PENDING_REVIEW")

            if review.status != State.PENDING_REVIEW:
                raise VendorConflictError("Review already finalized.", code="REVIEW_FINAL")

            if decision == State.APPROVED:
                vendor_eligible = lifecycle.can_vendor_sell(resolved_vendor_id).can_sell
                if not vendor_eligible:
                    raise VendorConflictError("Vendor is not eligible to sell.", code="VENDOR_NOT_ELIGIBLE")
                _check_target(offer.product_id, offer.variant_id)
                clean_reason = None
            elif decision == State.REJECTED:
                clean_reason = _validate_event_reason(rejection_reason, label="Rejection reason")
            else:
                raise VendorValidationError("Invalid review decision.", code="INVALID_DECISION")

            review.status = decision
            review.reviewed_by = reviewer
            review.reviewed_at = timezone.now()
            review.rejection_reason = clean_reason
            review.full_clean()
            review.save(update_fields=["status", "reviewed_by", "reviewed_at", "rejection_reason", "updated_at"])

            qs = _prefetch_admin_qs(_annotated_admin_offers().filter(pk=oid, vendor_id=resolved_vendor_id))
            return _build_admin_summaries(qs)[0]
    except ValidationError as exc:
        raise VendorValidationError("Invalid review or unavailable master target.", code="INVALID_REVIEW") from exc
    except IntegrityError as exc:
        raise VendorConflictError("Offer review could not be completed.", code="REVIEW_CONFLICT") from exc


# Approve Vendor Offer
def approve_vendor_offer(*, actor, offer_id, vendor_id=None, review_id=None) -> AdminOfferSummary:
    """Approve a pending offer submission without automatically publishing it to customers."""
    return _decide_locked_offer(
        actor=actor,
        offer_id=offer_id,
        decision=State.APPROVED,
        perm_code=APPROVE_OFFER,
        vendor_id=vendor_id,
        review_id=review_id,
    )


# Reject Vendor Offer
def reject_vendor_offer(
    *,
    actor,
    offer_id,
    rejection_reason: str,
    vendor_id=None,
    review_id=None,
) -> AdminOfferSummary:
    """Reject a pending offer submission with a mandatory screened reason."""
    return _decide_locked_offer(
        actor=actor,
        offer_id=offer_id,
        decision=State.REJECTED,
        perm_code=REJECT_OFFER,
        vendor_id=vendor_id,
        review_id=review_id,
        rejection_reason=rejection_reason,
    )


# Suspend Vendor Offer
def suspend_vendor_offer(*, actor, offer_id, reason: str, vendor_id=None) -> AdminOfferSummary:
    """Apply an independent administrative suspension hold with a mandatory reason."""
    resolved_vendor_id = _resolve_offer_vendor_id(offer_id, vendor_id)
    oid = _id(offer_id)
    with transaction.atomic():
        set_offer_suspension(
            actor=actor, vendor_id=resolved_vendor_id, offer_id=oid, suspended=True, reason=reason,
        )
        qs = _prefetch_admin_qs(_annotated_admin_offers().filter(pk=oid, vendor_id=resolved_vendor_id))
        return _build_admin_summaries(qs)[0]


# Unsuspend Vendor Offer
def unsuspend_vendor_offer(*, actor, offer_id, reason: str, vendor_id=None) -> AdminOfferSummary:
    """Lift an administrative suspension hold without changing seller availability or publication."""
    resolved_vendor_id = _resolve_offer_vendor_id(offer_id, vendor_id)
    oid = _id(offer_id)
    with transaction.atomic():
        set_offer_suspension(
            actor=actor, vendor_id=resolved_vendor_id, offer_id=oid, suspended=False, reason=reason,
        )
        qs = _prefetch_admin_qs(_annotated_admin_offers().filter(pk=oid, vendor_id=resolved_vendor_id))
        return _build_admin_summaries(qs)[0]
