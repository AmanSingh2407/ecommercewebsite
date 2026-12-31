"""Customer product review image services (SPA-12G).

Security invariants:
- ONLY the verified review author (``order_item.order.customer_id``) may attach
  or detach review images. Sellers and other customers are strictly DENIED.
- Images are sanitized, EXIF-stripped, rescanned (Scan #1 + Scan #2), and stored
  in private ``CLEAN`` storage.
- Images are NEVER exposed publicly or to sellers unless the parent review's
  latest moderation status is ``PUBLISHED``.
- Max images per review is read from ``MEDIA_REVIEW_MAX_IMAGES_PER_REVIEW``
  (default ``0`` = unconfigured = fail closed per SPA-12A M04).
- Soft-detach only (``removed_at``/``removed_by``); rows & bytes retained per M07.
"""

from __future__ import annotations

from typing import BinaryIO
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.db.models import CharField, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import NotFound

from core.security.malware import MalwareScanner
from media_assets.models import MediaAuditEventType, MediaOwnerScope, MediaPurpose
from media_assets.profile_store_media import (
    ImageMediaSpec,
    ImageStreamResponse,
    MediaPipelineError,
    MediaPipelinePolicy,
    mark_asset_disposal_pending,
    process_and_validate_image_upload,
    stream_eligible_image_asset,
)
from media_assets.storage import MediaStorageAdapter
from . import marketplace_services as orders
from .review_models import ProductReview, ReviewImage, ReviewModerationHistory, ReviewStatus

REVIEW_IMAGE_SPEC = ImageMediaSpec(
    purpose=MediaPurpose.REVIEW_IMAGE,
    owner_scope=MediaOwnerScope.USER,
    setting_prefix="MEDIA_REVIEW_IMAGE",
    authorized_url="",
)


# Review Status
def _review_status(review_id: UUID) -> str:
    latest = (
        ReviewModerationHistory.objects.filter(review_id=review_id)
        .order_by("-version")
        .values_list("status", flat=True)
        .first()
    )
    return latest or ReviewStatus.PENDING


# Max Images Per Review
def _max_images_per_review() -> int:
    try:
        val = int(getattr(settings, "MEDIA_REVIEW_MAX_IMAGES_PER_REVIEW", 0) or 0)
    except (TypeError, ValueError):
        return 0
    return val if val > 0 else 0


# Author Review
def _author_review(actor, review_id: UUID) -> ProductReview:
    customer = orders._require_customer(actor)
    review = (
        ProductReview.objects.select_related("order_item__order")
        .filter(pk=review_id, order_item__order__customer=customer)
        .first()
    )
    if review is None:
        raise NotFound()
    return review


# Image Payload
def _image_payload(img: ReviewImage, *, url: str) -> dict:
    asset = img.media_asset
    return {
        "id": str(img.pk),
        "url": url,
        "content_type": asset.media_type,
        "width": asset.width,
        "height": asset.height,
        "byte_size": asset.byte_size,
        "created_at": img.created_at,
    }


# List Customer Review Images
def list_customer_review_images(*, actor, review_id: UUID) -> list[dict]:
    review = _author_review(actor, review_id)
    rows = (
        ReviewImage.objects.select_related("media_asset")
        .filter(review=review, removed_at__isnull=True)
        .order_by("created_at", "id")
    )
    return [
        _image_payload(
            r, url=f"/api/v1/catalog/marketplace/my-reviews/{review.pk}/images/{r.pk}/content/"
        )
        for r in rows
    ]


# Attach Review Image
def attach_review_image(
    *,
    actor,
    review_id: UUID,
    stream: BinaryIO,
    declared_content_type: str | None = None,
    adapter: MediaStorageAdapter | None = None,
    scanner: MalwareScanner | None = None,
    policy: MediaPipelinePolicy | None = None,
    max_images_override: int | None = None,
) -> dict:
    review = _author_review(actor, review_id)
    max_images = max_images_override if max_images_override is not None else _max_images_per_review()
    if max_images <= 0:
        raise MediaPipelineError(
            "Review image quota policy is not configured (M04 unresolved).",
            code="REVIEW_IMAGE_POLICY_UNCONFIGURED",
            http_status=503,
            blockers=["review_image_quota_unconfigured_m04"],
        )

    active_count = ReviewImage.objects.filter(review=review, removed_at__isnull=True).count()
    if active_count >= max_images:
        raise MediaPipelineError(
            f"Maximum images per review ({max_images}) reached.",
            code="REVIEW_IMAGE_LIMIT_EXCEEDED",
            http_status=400,
        )

    new_asset = process_and_validate_image_upload(
        stream=stream,
        spec=REVIEW_IMAGE_SPEC,
        actor=actor,
        owner_user=actor,
        declared_content_type=declared_content_type,
        adapter=adapter,
        scanner=scanner,
        policy=policy,
    )

    with transaction.atomic():
        locked_review = ProductReview.objects.select_for_update().get(pk=review.pk)
        if ReviewImage.objects.filter(review=locked_review, removed_at__isnull=True).count() >= max_images:
            mark_asset_disposal_pending(
                asset=new_asset,
                actor=actor,
                event_type=MediaAuditEventType.DISPOSAL_REQUESTED,
                reason_code="review_image_quota_exceeded",
            )
            raise MediaPipelineError(
                f"Maximum images per review ({max_images}) reached.",
                code="REVIEW_IMAGE_LIMIT_EXCEEDED",
                http_status=400,
            )
        img = ReviewImage.objects.create(
            review=locked_review,
            media_asset=new_asset,
            uploaded_by=actor,
        )

    return _image_payload(
        img, url=f"/api/v1/catalog/marketplace/my-reviews/{review.pk}/images/{img.pk}/content/"
    )


# Remove Review Image
def remove_review_image(*, actor, review_id: UUID, image_id: UUID) -> dict:
    review = _author_review(actor, review_id)
    with transaction.atomic():
        img = (
            ReviewImage.objects.select_for_update()
            .filter(pk=image_id, review=review, removed_at__isnull=True)
            .first()
        )
        if img is None:
            raise NotFound()
        img.removed_at = timezone.now()
        img.removed_by = actor
        img.save(update_fields=["removed_at", "removed_by", "updated_at"])
        from media_assets.models import MediaAsset

        asset = MediaAsset.objects.select_for_update().filter(pk=img.media_asset_id).first()
        if asset is not None:
            mark_asset_disposal_pending(
                asset=asset,
                actor=actor,
                event_type=MediaAuditEventType.DISPOSAL_REQUESTED,
                reason_code="review_image_removed",
            )
    return {"id": str(image_id), "removed": True}


# Stream Customer Review Image
def stream_customer_review_image(
    *,
    actor,
    review_id: UUID,
    image_id: UUID,
    adapter: MediaStorageAdapter | None = None,
) -> ImageStreamResponse:
    review = _author_review(actor, review_id)
    img = (
        ReviewImage.objects.select_related("media_asset")
        .filter(pk=image_id, review=review, removed_at__isnull=True)
        .first()
    )
    if img is None:
        raise NotFound()
    return stream_eligible_image_asset(
        asset=img.media_asset,
        spec=REVIEW_IMAGE_SPEC,
        expected_owner_user_id=actor.pk,
        actor=actor,
        adapter=adapter,
        is_public_storefront=False,
    )


# Stream Public Review Image
def stream_public_review_image(
    *,
    product_id: UUID,
    review_id: UUID,
    image_id: UUID,
    adapter: MediaStorageAdapter | None = None,
) -> ImageStreamResponse:
    """Public stream strictly gated on parent review moderation status == PUBLISHED."""
    decisions = ReviewModerationHistory.objects.filter(review_id=OuterRef("pk")).order_by("-version")
    review = (
        ProductReview.objects.annotate(
            status=Coalesce(Subquery(decisions.values("status")[:1]), Value("PENDING"), output_field=CharField())
        )
        .filter(pk=review_id, order_item__product_id=product_id, status=ReviewStatus.PUBLISHED)
        .first()
    )
    if review is None:
        raise NotFound()
    img = (
        ReviewImage.objects.select_related("media_asset")
        .filter(pk=image_id, review=review, removed_at__isnull=True)
        .first()
    )
    if img is None:
        raise NotFound()
    return stream_eligible_image_asset(
        asset=img.media_asset,
        spec=REVIEW_IMAGE_SPEC,
        expected_owner_user_id=img.uploaded_by_id,
        actor=None,
        adapter=adapter,
        is_public_storefront=False,
    )
