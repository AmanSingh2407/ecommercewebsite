"""Private offer commands. No storefront reads or publication in this phase."""

from dataclasses import dataclass
from datetime import datetime
from functools import wraps
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import OuterRef, Prefetch, Q, Subquery
from django.utils import timezone

from vendors import activation_services as lifecycle
from vendors.document_services import _validate_rejection_reason
from vendors.models import MembershipRole
from vendors.services import (
    VendorConflictError, VendorNotFoundError, VendorPermissionError, VendorValidationError,
    _require_active_owner, get_current_vendor_membership,
)
from warehouses import services as sites

from .models import OfferReviewStatus as State, Product, ProductVariant, VendorOffer, VendorOfferEvent, VendorOfferReview
from .services import get_public_valid_category_ids, load_category_visibility_map, validate_catalog_item_visibility


REVIEW_OFFER = "catalog.offer.review"
VIEW_OFFERS = "catalog.offer.view"
VIEW_OFFER_HISTORY = "catalog.offer.view_history"
APPROVE_OFFER = "catalog.offer.approve"
REJECT_OFFER = "catalog.offer.reject"
SUSPEND_OFFER = "catalog.offer.suspend"
UNSUSPEND_OFFER = "catalog.offer.unsuspend"
Action = VendorOfferEvent.Action


# Validate Event Reason
def _validate_event_reason(reason, *, label: str = "Reason") -> str:
    if not isinstance(reason, str) or "\x00" in reason:
        raise VendorValidationError(f"{label} must be a valid string.", code="INVALID_REASON")
    try:
        return _validate_rejection_reason(reason)
    except VendorValidationError as exc:
        raise VendorValidationError(str(exc), code=exc.code) from exc


# Review Summary
@dataclass(frozen=True, slots=True)
class ReviewSummary:
    revision: int
    status: str
    submitted_at: datetime
    reviewed_at: datetime | None
    rejection_reason: str | None


# Offer Summary
@dataclass(frozen=True, slots=True)
class OfferSummary:
    offer_id: UUID
    vendor_id: UUID
    product_id: UUID
    variant_id: UUID | None
    seller_sku: str
    status: str
    review_history: tuple[ReviewSummary, ...]
    available_actions: tuple[str, ...]
    seller_disabled: bool = False
    admin_suspended: bool = False

    @property
    def latest_submission(self):
        return self.review_history[0] if self.review_history else None


# ID
def _id(value):
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except ValueError as exc:
        raise VendorValidationError("Invalid identifier.", code="INVALID_IDENTIFIER") from exc


# Owner
def _owner(actor, vendor_id=None):
    # vendor_one_affiliation permits only one active membership per account.
    member = get_current_vendor_membership(user=actor)
    if (not member or member.role != MembershipRole.OWNER
            or (vendor_id is not None and member.vendor_id != _id(vendor_id))):
        raise VendorPermissionError("Active vendor owner required.", code="OWNER_REQUIRED")
    return member.vendor_id


def _eligible(vendor_id):
    # Require ACTIVE vendor, approved non-expired KYC, verified bank, and active pickup site before listing.
    if not lifecycle.can_vendor_sell(vendor_id).can_sell:
        raise VendorConflictError("Vendor is not eligible to list.", code="VENDOR_NOT_ELIGIBLE")


# Masters
def _masters():
    # Restrict offer creation to active master products whose category and brand remain active.
    return Product.objects.filter(
        Q(brand__isnull=True) | Q(brand__is_active=True),
        is_active=True, category_id__in=get_public_valid_category_ids(),
    )


# Master Details
def _master_details(product_id):
    row = _masters().filter(pk=_id(product_id)).values(
        "id", "sku", "name", "slug", "category_id", "brand_id", "description", "attributes",
    ).first()
    if row is None:
        raise VendorNotFoundError("Master product unavailable.", code="MASTER_UNAVAILABLE")
    return row


# Search Available Master Products
def search_available_master_products(*, actor, search="", vendor_id=None):
    _owner(actor, vendor_id)
    if not isinstance(search, str) or len(search) > 255 or "\x00" in search:
        raise VendorValidationError("Invalid search.", code="INVALID_SEARCH")
    qs = _masters()
    term = search.strip()
    if term:
        qs = qs.filter(Q(name__icontains=term) | Q(slug__icontains=term) | Q(sku__icontains=term))
    return tuple(qs.order_by("name", "id").values("id", "name", "slug", "sku", "category_id", "brand_id"))


# Get Master Product Details
def get_master_product_details(*, actor, product_id, vendor_id=None):
    _owner(actor, vendor_id)
    return _master_details(product_id)


# List Available Product Variants
def list_available_product_variants(*, actor, product_id, vendor_id=None):
    _owner(actor, vendor_id)
    product = _master_details(product_id)
    return tuple(ProductVariant.objects.filter(product_id=product["id"], is_active=True)
                 .order_by("display_order", "id").values("id", "product_id", "sku", "attributes"))


# Check Target
def _check_target(product_id, variant_id):
    product = Product.objects.select_related("brand").filter(pk=_id(product_id)).first()
    variant = None
    if variant_id is not None:
        variant = ProductVariant.objects.filter(pk=_id(variant_id)).first()
        if variant is None:
            raise ValidationError("Master variant unavailable.")
    if product is None or not validate_catalog_item_visibility(
        product, variant, category_map=load_category_visibility_map(),
    )[0]:
        raise ValidationError("Master product or variant unavailable.")


# Review Summary
def _review_summary(review):
    # The dedicated rejection field is seller feedback. No reviewer identity or internal notes.
    reason = review.rejection_reason if review.status == State.REJECTED else None
    if reason:
        try:
            reason = _validate_rejection_reason(reason)
        except VendorValidationError:
            reason = None
        if reason and (not reason.isprintable() or any(marker in reason for marker in ("@", "://", "<", ">"))):
            reason = None
    return ReviewSummary(review.revision, review.status, review.submitted_at, review.reviewed_at, reason)


# Operational Offers
def _operational_offers():
    events = VendorOfferEvent.objects.filter(offer_id=OuterRef("pk")).order_by("-sequence")
    return VendorOffer.objects.annotate(
        seller_event=Subquery(events.filter(action__in=[Action.DEACTIVATE, Action.REACTIVATE]).values("action")[:1]),
        admin_event=Subquery(events.filter(action__in=[Action.SUSPEND, Action.LIFT]).values("action")[:1]),
    )


# Summary
def _summary(offer, history, eligible):
    status = history[0].status if history else State.DRAFT
    disabled = getattr(offer, "seller_event", None) == Action.DEACTIVATE
    suspended = getattr(offer, "admin_event", None) == Action.SUSPEND
    actions = ()
    if status == State.PENDING_REVIEW:
        actions = ("withdraw",)
    elif status == State.APPROVED and not disabled:
        actions = ("deactivate",)
    elif eligible and not suspended and status == State.APPROVED:
        actions = ("reactivate",)
    elif eligible and not suspended and status in (State.DRAFT, State.REJECTED, State.WITHDRAWN):
        actions = ("submit",) if status == State.DRAFT else ("resubmit",)
    return OfferSummary(offer.pk, offer.vendor_id, offer.product_id, offer.variant_id,
                        offer.seller_sku, status, history, actions, disabled, suspended)


# Summaries
def _summaries(vendor_id, offer_id=None):
    reviews = VendorOfferReview.objects.order_by("-revision").only(
        "offer_id", "revision", "status", "submitted_at", "reviewed_at", "rejection_reason",
    )
    rows = _operational_offers().filter(vendor_id=vendor_id).select_related("product__brand", "variant").prefetch_related(
        Prefetch("reviews", queryset=reviews, to_attr="history"),
    ).order_by("-created_at", "id")
    if offer_id is not None:
        rows = rows.filter(pk=_id(offer_id))
    if not rows:
        return ()
    eligible = lifecycle.can_vendor_sell(vendor_id).can_sell
    categories = load_category_visibility_map()
    return tuple(
        _summary(row, tuple(map(_review_summary, row.history)),
                 eligible and validate_catalog_item_visibility(row.product, row.variant, category_map=categories)[0])
        for row in rows
    )


# List Vendor Offers
def list_vendor_offers(*, actor, vendor_id=None):
    return _summaries(_owner(actor, vendor_id))


# Get Vendor Offer
def get_vendor_offer(*, actor, offer_id, vendor_id=None):
    rows = _summaries(_owner(actor, vendor_id), _id(offer_id))
    if not rows:
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
    return rows[0]


# Get Vendor Offer Status
def get_vendor_offer_status(*, actor, offer_id, vendor_id=None):
    return get_vendor_offer(actor=actor, offer_id=offer_id, vendor_id=vendor_id)


# Get Vendor Offer Review History
def get_vendor_offer_review_history(*, actor, offer_id, vendor_id=None):
    return get_vendor_offer(actor=actor, offer_id=offer_id, vendor_id=vendor_id).review_history


# Lock Vendor
def _lock_vendor(vendor_id):
    if connection.vendor != "postgresql":
        raise RuntimeError("Offer writes require PostgreSQL integrity guards.")
    # Same lock order as activation, including when checking pickup eligibility.
    sites._acquire_lock(vendor_id)
    lifecycle._acquire_vendor_lock(vendor_id, using="default")


# Owner Offers
def owner_offers(*, actor, vendor_id):
    _require_active_owner(actor=actor, vendor_id=vendor_id)
    return VendorOffer.objects.filter(vendor_id=vendor_id).with_review_status()


# Create Draft
@transaction.atomic
def create_draft(*, actor, vendor_id, product_id, seller_sku, variant_id=None):
    _lock_vendor(vendor_id)
    _, membership = _require_active_owner(actor=actor, vendor_id=vendor_id)
    return _insert_draft(membership.vendor_id, product_id, variant_id, seller_sku)


# Insert Draft
def _insert_draft(vendor_id, product_id, variant_id, seller_sku):
    _check_target(product_id, variant_id)
    if not isinstance(seller_sku, str) or "\x00" in seller_sku:
        raise ValidationError("Invalid seller SKU.")
    draft = VendorOffer(vendor_id=vendor_id, product_id=_id(product_id),
                        variant_id=_id(variant_id) if variant_id is not None else None, seller_sku=seller_sku)
    try:
        draft.full_clean()
    except ValidationError as exc:
        # Django checks this key before INSERT. The database still arbitrates concurrent inserts.
        if any(error.code == "unique_together" for error in exc.error_dict.get("__all__", ())):
            raise VendorConflictError("Duplicate vendor SKU.", code="DUPLICATE_VENDOR_SKU") from exc
        raise
    draft.save()
    return draft


# Submit Offer
@transaction.atomic
def submit_offer(*, actor, vendor_id, offer_id, expected_status=None):
    _lock_vendor(vendor_id)
    user, _ = _require_active_owner(actor=actor, vendor_id=vendor_id)
    offer = _operational_offers().get(pk=offer_id, vendor_id=vendor_id)
    if offer.admin_event == Action.SUSPEND:
        raise VendorConflictError("Offer suspended.", code="OFFER_SUSPENDED")
    _eligible(vendor_id)
    _check_target(offer.product_id, offer.variant_id)
    offer.full_clean()
    previous = offer.reviews.only("revision", "status").order_by("-revision").first()
    if previous and previous.status == State.PENDING_REVIEW:
        raise VendorConflictError("Review already pending.", code="REVIEW_PENDING")
    status = previous.status if previous else State.DRAFT
    allowed = (State.DRAFT, State.REJECTED, State.WITHDRAWN)
    if status not in allowed or (expected_status is not None and status not in expected_status):
        raise VendorConflictError("Invalid offer transition.", code="INVALID_OFFER_TRANSITION")
    return VendorOfferReview.objects.create(
        offer=offer, revision=previous.revision + 1 if previous else 1, submitted_by=user,
    )


# Seller Write
def _seller_write(command):
    """Translate constraint failures outside the savepoint, including commit-time checks."""
    @wraps(command)
    def execute(*args, **kwargs):
        try:
            with transaction.atomic():
                return command(*args, **kwargs)
        except VendorOffer.DoesNotExist as exc:
            raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND") from exc
        except ValidationError as exc:
            raise VendorValidationError("Invalid or unavailable master target or seller SKU.",
                                        code="INVALID_OFFER") from exc
        except IntegrityError as exc:
            name = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
            if name == "offer_vendor_sku_uniq":
                raise VendorConflictError("Duplicate vendor SKU.", code="DUPLICATE_VENDOR_SKU") from exc
            if name in ("offer_one_pending", "offer_review_revision_uniq"):
                raise VendorConflictError("Review already pending.", code="REVIEW_PENDING") from exc
            raise VendorConflictError("Offer could not be saved.", code="OFFER_CONFLICT") from exc
    return execute


# Create Vendor Offer
@_seller_write
def create_vendor_offer(*, actor, product_id, seller_sku, variant_id=None, vendor_id=None):
    seller = _owner(actor, vendor_id)
    _lock_vendor(seller)
    _, member = _require_active_owner(actor=actor, vendor_id=seller)
    _eligible(seller)
    offer = _insert_draft(member.vendor_id, product_id, variant_id, seller_sku)
    return _summary(offer, (), True)


# Submit
def _submit(actor, vendor_id, offer_id, expected):
    seller = _owner(actor, vendor_id)
    review = submit_offer(actor=actor, vendor_id=seller, offer_id=_id(offer_id), expected_status=expected)
    history = tuple(map(_review_summary, review.offer.reviews.order_by("-revision")))
    return _summary(review.offer, history, False)


# Submit Vendor Offer
@_seller_write
def submit_vendor_offer(*, actor, offer_id, vendor_id=None):
    return _submit(actor, vendor_id, offer_id, (State.DRAFT,))


# Resubmit Vendor Offer
@_seller_write
def resubmit_vendor_offer(*, actor, offer_id, vendor_id=None):
    return _submit(actor, vendor_id, offer_id, (State.REJECTED, State.WITHDRAWN))


# Update Vendor Offer
def update_vendor_offer(*, actor, offer_id, changes, vendor_id=None):
    """Operational events do not make any identity column editable."""
    seller = _owner(actor, vendor_id)
    if not VendorOffer.objects.filter(pk=_id(offer_id), vendor_id=seller).exists():
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
    raise VendorConflictError("Offer change is not supported.", code="UNSUPPORTED_OFFER_CHANGE")


# Change Availability
@_seller_write
def _change_availability(*, actor, vendor_id, offer_id, action):
    seller = _owner(actor, vendor_id)
    _lock_vendor(seller)
    owner, _ = _require_active_owner(actor=actor, vendor_id=seller)
    offer = _operational_offers().get(pk=_id(offer_id), vendor_id=seller)
    latest = offer.reviews.order_by("-revision").first()
    pending = None
    if action == Action.WITHDRAW:
        if not latest or latest.status != State.PENDING_REVIEW:
            raise VendorConflictError("No pending review.", code="NO_PENDING_REVIEW")
        pending = latest.pk
    else:
        if not latest or latest.status != State.APPROVED:
            raise VendorConflictError("Approval required.", code="APPROVAL_REQUIRED")
        if (action == Action.REACTIVATE) != (offer.seller_event == Action.DEACTIVATE):
            raise VendorConflictError("Availability already set.", code="AVAILABILITY_UNCHANGED")
        if action == Action.REACTIVATE:
            if offer.admin_event == Action.SUSPEND:
                raise VendorConflictError("Offer suspended.", code="OFFER_SUSPENDED")
            _eligible(seller)
            _check_target(offer.product_id, offer.variant_id)

    # The restricted DB command takes row locks and rechecks state under those locks.
    with connection.cursor() as cursor:
        cursor.execute("SELECT public.catalog_seller_event(%s,%s,%s,%s)",
                       [offer.pk, owner.pk, action.value, pending])
    if action != Action.REACTIVATE:
        return _summaries(seller, offer.pk)[0]
    offer.seller_event = action
    return _summary(offer, tuple(map(_review_summary, offer.reviews.order_by("-revision"))), True)


# Withdraw Vendor Offer
def withdraw_vendor_offer(*, actor, offer_id, vendor_id=None):
    return _change_availability(actor=actor, vendor_id=vendor_id, offer_id=offer_id, action=Action.WITHDRAW)


# Deactivate Vendor Offer
def deactivate_vendor_offer(*, actor, offer_id, vendor_id=None):
    return _change_availability(actor=actor, vendor_id=vendor_id, offer_id=offer_id, action=Action.DEACTIVATE)


# Reactivate Vendor Offer
def reactivate_vendor_offer(*, actor, offer_id, vendor_id=None):
    return _change_availability(actor=actor, vendor_id=vendor_id, offer_id=offer_id, action=Action.REACTIVATE)


# Set Offer Suspension
@transaction.atomic
def set_offer_suspension(*, actor, vendor_id, offer_id, suspended, reason=None):
    """Independent moderation hold. Lifting it never changes seller intent."""
    if type(suspended) is not bool:
        raise VendorValidationError("Invalid suspension value.", code="INVALID_SUSPENSION")
    clean_reason = _validate_event_reason(
        reason,
        label="Suspension reason" if suspended else "Unsuspension reason",
    )
    vendor_id = _id(vendor_id)
    _lock_vendor(vendor_id)
    perm_code = SUSPEND_OFFER if suspended else UNSUSPEND_OFFER
    admin = lifecycle._require_admin_perm(actor=actor, vendor_id=vendor_id, perm_code=perm_code)
    offer = _operational_offers().filter(pk=_id(offer_id), vendor_id=vendor_id).first()
    if not offer:
        raise VendorNotFoundError("Offer not found.", code="OFFER_NOT_FOUND")
    if (offer.admin_event == Action.SUSPEND) == suspended:
        raise VendorConflictError("Suspension already set.", code="SUSPENSION_UNCHANGED")
    with connection.cursor() as cursor:
        cursor.execute("SELECT public.catalog_admin_event(%s,%s,%s,%s)",
                       [offer.pk, admin.pk, Action.SUSPEND.value if suspended else Action.LIFT.value, clean_reason])


# Decide Offer
@transaction.atomic
def decide_offer(*, actor, vendor_id, offer_id, review_id, decision, rejection_reason=None):
    _lock_vendor(vendor_id)
    reviewer = lifecycle._require_admin_perm(actor=actor, vendor_id=vendor_id, perm_code=REVIEW_OFFER)
    review = VendorOfferReview.objects.select_for_update(of=("self",)).get(
        pk=review_id, offer_id=offer_id, offer__vendor_id=vendor_id,
    )
    if review.status != State.PENDING_REVIEW:
        raise VendorConflictError("Review already finalized.", code="REVIEW_FINAL")
    if decision not in (State.APPROVED, State.REJECTED):
        raise ValidationError("Invalid review decision.")
    review.status = decision
    review.reviewed_by = reviewer
    review.reviewed_at = timezone.now()
    review.rejection_reason = rejection_reason
    review.full_clean()
    review.save(update_fields=["status", "reviewed_by", "reviewed_at", "rejection_reason", "updated_at"])
    return review
