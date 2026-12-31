"""Purchase identity is inherited from OrderItem. Revisions are the sole history."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from core.models import BaseModel


# Review Status
class ReviewStatus(models.TextChoices):
    PENDING = "PENDING"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"
    HIDDEN = "HIDDEN"


# Evidence
class _Evidence(BaseModel):
    class Meta:
        abstract = True

    # Save Enforcement
    def save(self, **kwargs):
        if not self._state.adding:
            raise ValidationError("Review evidence is immutable.")
        self.full_clean(validate_unique=False, validate_constraints=False)
        super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Review evidence is retained.")


# Product Review
class ProductReview(_Evidence):
    # One record per purchased line. No separately writable vendor/customer or verification flag.
    order_item = models.OneToOneField("orders.OrderItem", models.PROTECT, related_name="product_review")
    rating = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=150, blank=True)
    content = models.CharField(max_length=4000)

    class Meta:
        indexes = [models.Index(fields=["-created_at", "-id"], name="review_chronological")]
        constraints = [
            models.CheckConstraint(condition=Q(rating__range=(1, 5)), name="review_rating_range"),
            models.CheckConstraint(condition=Q(content__regex=r"\S") & ~Q(content__regex="[<>]")
                                   & ~Q(title__regex="[<>]"), name="review_text_only"),
        ]


# Revision
class _Revision(_Evidence):
    review = models.ForeignKey(ProductReview, models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    version = models.PositiveIntegerField()

    class Meta:
        abstract = True


# Review Moderation History
class ReviewModerationHistory(_Revision):
    status = models.CharField(max_length=12, choices=ReviewStatus.choices)
    reason = models.CharField(max_length=500)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["review", "version"], name="review_decision_once"),
            models.CheckConstraint(condition=Q(version__gt=0, reason__regex=r"\S",
                                               status__in=["PUBLISHED", "HIDDEN", "REJECTED"]),
                                   name="review_decision_valid"),
        ]


# Review Reply History
class ReviewReplyHistory(_Revision):
    """Version one creates the single logical reply. Later versions supersede it."""
    reply = models.CharField(max_length=2000)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["review", "version"], name="review_reply_once"),
            models.CheckConstraint(condition=Q(version__gt=0, reply__regex=r"\S") & ~Q(reply__regex="[<>]"),
                                   name="review_reply_text_only"),
        ]


# Review Image
class ReviewImage(BaseModel):
    """Customer-uploaded review image linked to a sanitized MediaAsset (SPA-12G).

    Retained for audit/moderation (soft-detach via removed_at/removed_by; never hard-deleted).
    Published strictly according to the parent review's moderation status.
    """

    review = models.ForeignKey(ProductReview, models.PROTECT, related_name="images")
    media_asset = models.OneToOneField(
        "media_assets.MediaAsset",
        models.PROTECT,
        related_name="review_image",
    )
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    removed_at = models.DateTimeField(null=True, blank=True)
    removed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(removed_at__isnull=True, removed_by__isnull=True)
                    | Q(removed_at__isnull=False, removed_by__isnull=False)
                ),
                name="review_image_removal_pair",
            ),
        ]
        indexes = [
            models.Index(fields=["review", "removed_at", "created_at"], name="review_img_lookup_idx"),
        ]

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Review images are retained; detach instead of deleting.")
