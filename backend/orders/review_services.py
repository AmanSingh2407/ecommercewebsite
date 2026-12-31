"""Purchase-backed product reviews. No customer profile or contact joins."""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError as ModelError
from django.db import transaction
from django.db.models import Avg, CharField, Count, Exists, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from catalog.customer_catalog import get_customer_product_detail
from catalog.models import ProductImage
from shipping.models import ShipmentEvent, ShipmentItem
from vendors.models import Vendor, VendorMembership
from vendors.services import VendorNotFoundError, VendorValidationError
from . import marketplace_services as orders
from .models import OrderItem, OrderScope
from .review_models import ProductReview, ReviewModerationHistory, ReviewReplyHistory, ReviewStatus
from .vendor_customer_services import active_vendor_id


# Review Conflict
class ReviewConflict(Exception):
    pass


# One
def _one(qs, **filters):
    row = qs.filter(**filters).first()
    if row is None:
        raise NotFound()
    return row


# Product
def _product(item, fallback=None):
    image = item.product_image or ""
    if not image and fallback and fallback.startswith("products/images/") and ".." not in fallback:
        image = ProductImage._meta.get_field("image").storage.url(fallback)
    return dict(product_id=item.product_id, product_name=item.product_name,
                product_image=image if image.startswith(("https://", "/media/products/")) else None,
                offer_id=item.offer_id, variant_id=item.variant_id, variant_attributes=item.variant_attributes,
                seller_sku=item.seller_sku)


# Page
def _page(rows, params, render):
    size, page = params["page_size"], params["page"]
    offset = (page - 1) * size
    return dict(count=rows.count(), page=page, page_size=size,
                results=[render(row) for row in rows[offset:offset + size]])


def _owned_items(customer):
    return OrderItem.objects.filter(order__customer=customer, order__order_scope=OrderScope.MARKETPLACE,
                                    suborder__order_id=F("order_id"))


# Eligible
def _eligible(items, *, submitting):
    now = timezone.now()
    evidence = ShipmentEvent.objects.filter(
        shipment_id=OuterRef("shipment_id"), carrier_verified=True, event_source="CARRIER_API",
        new_status="DELIVERED", occurred_at__lte=now)
    delivered = ShipmentItem.objects.filter(
        Exists(evidence), order_item_id=OuterRef("pk"), shipment__suborder_id=OuterRef("suborder_id"),
        shipment__status="DELIVERED", shipment__delivered_at__lte=now,
    ).order_by().values("order_item_id").annotate(n=Sum("quantity"))
    conflict = VendorMembership.objects.filter(user_id=OuterRef("order__customer_id"),
                                                vendor_id=OuterRef("suborder__vendor_id"), revoked_at__isnull=True)
    items = items.filter(
        ~Exists(conflict), order__order_scope=OrderScope.MARKETPLACE, order__payment_status="PAID",
        suborder__order_id=F("order_id"), suborder__status="DELIVERED", suborder__confirmed_at__isnull=False,
        suborder__delivered_at__lte=now, offer__vendor_id=F("suborder__vendor_id"),
        offer__product_id=F("product_id"), return_items__isnull=True,
        quantity=Subquery(delivered.values("n")[:1]),
    ).filter(Q(offer__variant_id=F("variant_id")) | Q(offer__variant_id=None, variant_id=None))
    if submitting:
        days = settings.MARKETPLACE_REVIEW_WINDOW_DAYS
        if not 0 < days <= 365000:
            return items.none()
        items = items.filter(product_review__isnull=True, suborder__delivered_at__gt=now - timedelta(days=days))
        if not settings.MARKETPLACE_REVIEW_REPEAT_PURCHASES:
            prior = ProductReview.objects.filter(
                order_item__order__customer_id=OuterRef("order__customer_id"),
                order_item__suborder__vendor_id=OuterRef("suborder__vendor_id"),
                order_item__product_id=OuterRef("product_id"))
            items = items.filter(~Exists(prior))
    return items


# Evaluate Review Eligibility
def evaluate_review_eligibility(actor, order_item_id):
    customer = orders._require_customer(actor)
    items = _owned_items(customer)
    _one(items, pk=order_item_id)
    return _eligible(items, submitting=True).filter(pk=order_item_id).exists()


# Get Reviewable Order Items
def get_reviewable_order_items(actor, params):
    items = _eligible(_owned_items(orders._require_customer(actor)), submitting=True)
    return _page(items.select_related("suborder").order_by("-suborder__delivered_at", "-id"), params,
                 lambda item: dict(_product(item), order_item_id=item.pk, delivered_at=item.suborder.delivered_at))


# Reviews
def _reviews():
    decisions = ReviewModerationHistory.objects.filter(review_id=OuterRef("pk")).order_by("-version")
    images = ProductImage.objects.filter(product_id=OuterRef("order_item__product_id"), is_primary=True)
    return ProductReview.objects.select_related("order_item").annotate(
        variant_thumbnail=Subquery(images.filter(variant_id=OuterRef("order_item__variant_id")).values("image")[:1]),
        product_thumbnail=Subquery(images.filter(variant_id=None).values("image")[:1]),
        status=Coalesce(Subquery(decisions.values("status")[:1]), Value("PENDING"), output_field=CharField()),
        published_at=Subquery(decisions.filter(status="PUBLISHED").values("created_at")[:1]),
    )


# Row
def _row(review):
    return dict(_product(review.order_item, review.variant_thumbnail or review.product_thumbnail),
                id=review.pk, title=review.title, rating=review.rating,
                content=review.content, created_at=review.created_at, published_at=review.published_at,
                verified_purchase=True, status=review.status, order_item_id=review.order_item_id)


# Get Customer Reviews
def get_customer_reviews(actor, params):
    rows = _reviews().filter(order_item__order__customer=orders._require_customer(actor))
    return _page(rows.order_by("-created_at", "-id"), params, _row)


# Get Customer Review
def get_customer_review(actor, review_id):
    return _row(_one(_reviews(), pk=review_id, order_item__order__customer=orders._require_customer(actor)))


# Create Product Review
@transaction.atomic
def create_product_review(actor, data):
    # Serialize repeated purchases for the same buyer, then lock the parent before its line.
    customer = orders._require_customer(actor, lock=True)
    items = _owned_items(customer)
    item_id = data["order_item_id"]
    ref = _one(items, pk=item_id)
    orders.Order.objects.select_for_update().get(pk=ref.order_id)
    _one(items.select_for_update(of=("self",)), pk=item_id)
    if not _eligible(items, submitting=True).filter(pk=item_id).exists():
        raise ReviewConflict()
    review = ProductReview.objects.create(order_item_id=item_id, rating=data["rating"],
                                           title=data.get("title", ""), content=data["content"])
    return _row(_one(_reviews(), pk=review.pk))


def _published():
    return _reviews().filter(status=ReviewStatus.PUBLISHED)


# Seller Rows
def _seller_rows(actor):
    replies = ReviewReplyHistory.objects.filter(review_id=OuterRef("pk"))
    latest = replies.order_by("-version")
    return _published().filter(order_item__suborder__vendor_id=active_vendor_id(actor)).annotate(
        reply=Subquery(latest.values("reply")[:1]),
        replied_at=Subquery(replies.filter(version=1).values("created_at")[:1]),
        reply_edited_at=Subquery(latest.filter(version__gt=1).values("created_at")[:1]),
    )


# Seller Row
def _seller_row(review):
    row = _row(review)
    del row["order_item_id"], row["status"]
    return dict(row, customer_alias="Buyer " + str(review.pk)[:8], reply=review.reply,
                replied_at=review.replied_at, reply_edited_at=review.reply_edited_at,
                allowed_actions=["edit_reply" if review.reply else "reply"])


# Filtered
def _filtered(rows, params):
    for key in ("offer_id", "product_id", "variant_id"):
        if key in params:
            rows = rows.filter(**{"order_item__" + key: params[key]})
    for key, op in (("date_from", "gte"), ("date_to", "lte")):
        if key in params:
            rows = rows.filter(**{"created_at__date__" + op: params[key]})
    if "rating" in params:
        rows = rows.filter(rating=params["rating"])
    if "has_reply" in params:
        rows = rows.filter(reply__isnull=not params["has_reply"])
    if term := params.get("search"):
        rows = rows.filter(Q(order_item__product_name__icontains=term) | Q(order_item__seller_sku__icontains=term)
                           | Q(title__icontains=term) | Q(content__icontains=term))
    return rows


# List Vendor Reviews
def list_vendor_reviews(actor, params):
    rows = _filtered(_seller_rows(actor), params).order_by(params["ordering"], "-id")
    return _page(rows, params, _seller_row)


# Get Vendor Review
def get_vendor_review(actor, review_id):
    return _seller_row(_one(_seller_rows(actor), pk=review_id))


# Summary
def _summary(rows, *, seller=False):
    metrics = {f"stars{i}": Count("pk", filter=Q(rating=i)) for i in range(1, 6)}
    if seller:
        metrics["answered"] = Count("pk", filter=Q(reply__isnull=False))
    totals = rows.aggregate(total=Count("pk"), mean=Avg("rating"), **metrics)
    n = totals["total"]

    def percent(count):
        return (Decimal(count) * 100 / n).quantize(Decimal(".01"), rounding=ROUND_HALF_UP) if n else None

    result = dict(total_reviews=n, average_rating=totals["mean"], distribution=[])
    for i in range(5, 0, -1):
        count = totals[f"stars{i}"]
        result["distribution"].append(dict(rating=i, count=count, percentage=percent(count)))
    if seller:
        replied = totals["answered"]
        result.update(replied=replied, unanswered=n - replied, reply_rate=percent(replied))
    return result


# Get Vendor Review Summary
def get_vendor_review_summary(actor, params):
    return _summary(_filtered(_seller_rows(actor), params), seller=True)


# Get Vendor Review Reply History
def get_vendor_review_reply_history(actor, review_id):
    review = _one(_seller_rows(actor), pk=review_id)
    return ReviewReplyHistory.objects.filter(review=review).order_by("-version").values("version", "reply", "created_at")


# Reply
@transaction.atomic
def _reply(actor, review_id, reply, *, edit):
    vendor_id = active_vendor_id(actor)
    _one(Vendor.objects.select_for_update(), pk=vendor_id, status="ACTIVE")
    _one(ProductReview.objects.select_for_update(of=("self",)), pk=review_id,
         order_item__suborder__vendor_id=vendor_id)
    review = _one(_seller_rows(actor), pk=review_id)
    latest = ReviewReplyHistory.objects.filter(review=review).order_by("-version").first()
    if edit != bool(latest):
        raise ReviewConflict()
    ReviewReplyHistory.objects.create(review=review, actor=actor, reply=reply,
                                      version=latest.version + 1 if latest else 1)
    return get_vendor_review(actor, review_id)


# Create Vendor Review Reply
def create_vendor_review_reply(actor, review_id, reply):
    return _reply(actor, review_id, reply, edit=False)


# Update Vendor Review Reply
def update_vendor_review_reply(actor, review_id, reply):
    return _reply(actor, review_id, reply, edit=True)


def _admin(actor):
    db_actor = orders._require_admin_perm(actor, "reviews.admin.view")
    return _reviews().exclude(order_item__order__customer=db_actor)


# Moderation Queue
def moderation_queue(actor, params):
    rows = _admin(actor)
    if "status" in params:
        rows = rows.filter(status=params["status"])
    return _page(rows.order_by("-created_at", "-id"), params, _row)


# Moderation Detail
def moderation_detail(actor, review_id):
    return _row(_one(_admin(actor), pk=review_id))


TRANSITIONS = {
    "approve": ("PENDING", "PUBLISHED"), "reject": ("PENDING", "REJECTED"),
    "hide": ("PUBLISHED", "HIDDEN"), "restore": ("HIDDEN", "PUBLISHED"),
}


# Moderate
@transaction.atomic
def moderate(actor, review_id, action, reason):
    if not settings.MARKETPLACE_REVIEW_MODERATION_ENABLED:
        raise PermissionDenied()
    orders._require_admin_perm(actor, "reviews.admin.moderate")
    rows = _admin(actor)
    _one(rows.select_for_update(of=("self",)), pk=review_id)
    review = _one(rows, pk=review_id)
    previous, target = TRANSITIONS[action]
    if review.status != previous:
        raise ReviewConflict()
    if target == "PUBLISHED" and not _eligible(OrderItem.objects.filter(pk=review.order_item_id),
                                                submitting=False).exists():
        raise ReviewConflict()
    last = ReviewModerationHistory.objects.filter(review=review).order_by("-version").first()
    ReviewModerationHistory.objects.create(review=review, actor=actor, version=last.version + 1 if last else 1,
                                          status=target, reason=reason)
    return moderation_detail(actor, review_id)


# Public Reviews
def public_reviews(product_id, params, *, summary):
    try:
        detail = get_customer_product_detail(product_id=product_id, currency=params["currency"],
                                             variant_id=params.get("variant_id"))
    except VendorNotFoundError:
        raise NotFound() from None
    except (VendorValidationError, ModelError):
        raise ValidationError("Invalid catalog input.") from None
    rows = _published().filter(order_item__product_id=product_id,
                               order_item__offer_id__in=[offer.offer_id for offer in detail.offers])
    if "offer_id" in params:
        rows = rows.filter(order_item__offer_id=params["offer_id"])
    if summary:
        return _summary(rows)
    if "rating" in params:
        rows = rows.filter(rating=params["rating"])
    if params.get("verified_purchase") is False:
        rows = rows.none()
    return _page(rows.order_by(params["ordering"], "-id"), params, _row)
