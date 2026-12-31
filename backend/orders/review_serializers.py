"""Strict plain text inputs and separate output allowlists."""
import re
import unicodedata

from django.conf import settings
from rest_framework import serializers as s

from .marketplace_serializers import _StrictOrderInputSerializer
from .review_models import ReviewStatus


# Plain Text
def plain_text(value):
    if any(ch in "<>" or (unicodedata.category(ch) in ("Cc", "Cf") and ch not in "\n\r\t") for ch in value):
        raise s.ValidationError("Use plain text.")
    if re.search(r"\S+@\S+|(?:\d[ .()+-]*){9,}", value):
        raise s.ValidationError("Omit contact information.")
    return value


# Text
class Text(s.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return plain_text(super().to_internal_value(data))


# Review Submission
class ReviewSubmission(_StrictOrderInputSerializer):
    order_item_id = s.UUIDField()
    rating = s.IntegerField(min_value=1, max_value=5)
    title = Text(max_length=150, required=False, allow_blank=True, default="")
    content = Text(max_length=4000)

    # Input Validation
    def validate(self, attrs):
        if type(self.initial_data.get("rating")) is not int:
            raise s.ValidationError("Use an integer rating.")
        return attrs


# Reply Input
class ReplyInput(_StrictOrderInputSerializer):
    reply = Text(max_length=2000)

    def validate_reply(self, value):
        if len(value) > settings.MARKETPLACE_REPLY_MAX_LENGTH:
            raise s.ValidationError("Reply exceeds configured limit.")
        return value


# Moderation Input
class ModerationInput(_StrictOrderInputSerializer):
    reason = Text(max_length=500)


# Review Page Filters
class ReviewPageFilters(s.Serializer):
    page = s.IntegerField(min_value=1, max_value=2147483647, default=1)
    page_size = s.IntegerField(min_value=1, max_value=50, default=20)


# Rating Filters
class RatingFilters(s.Serializer):
    product_id = s.UUIDField(required=False)
    offer_id = s.UUIDField(required=False)
    variant_id = s.UUIDField(required=False)
    date_from = s.DateField(required=False)
    date_to = s.DateField(required=False)

    # Input Validation
    def validate(self, attrs):
        if "date_from" in attrs and "date_to" in attrs and attrs["date_from"] > attrs["date_to"]:
            raise s.ValidationError("Reversed dates.")
        return attrs


# Seller Review Filters
class SellerReviewFilters(RatingFilters, ReviewPageFilters):
    search = s.CharField(max_length=150, required=False)
    rating = s.IntegerField(min_value=1, max_value=5, required=False)
    has_reply = s.BooleanField(required=False)
    ordering = s.ChoiceField(choices=["created_at", "-created_at", "rating", "-rating"], default="-created_at")


# Moderation Filters
class ModerationFilters(ReviewPageFilters):
    status = s.ChoiceField(choices=ReviewStatus.choices, required=False)


# Public Rating Filters
class PublicRatingFilters(s.Serializer):
    currency = s.CharField(min_length=3, max_length=3, help_text="Public catalog visibility currency.")
    variant_id = s.UUIDField(required=False)
    offer_id = s.UUIDField(required=False, help_text="Optional eligible seller offer UUID for seller-specific rating.")


# Public Review Filters
class PublicReviewFilters(PublicRatingFilters, ReviewPageFilters):
    rating = s.IntegerField(min_value=1, max_value=5, required=False)
    verified_purchase = s.BooleanField(required=False)
    ordering = s.ChoiceField(choices=["-created_at", "-rating", "rating"], default="-created_at")


# Review Product
class ReviewProduct(s.Serializer):
    product_id = s.UUIDField(allow_null=True)
    product_name = s.CharField()
    product_image = s.CharField(allow_null=True)
    offer_id = s.UUIDField()
    variant_id = s.UUIDField(allow_null=True)
    variant_attributes = s.JSONField()
    seller_sku = s.CharField()


# Reviewable Item
class ReviewableItem(ReviewProduct):
    order_item_id = s.UUIDField()
    delivered_at = s.DateTimeField()


# Published Review
class PublishedReview(s.Serializer):
    id = s.UUIDField()
    rating = s.IntegerField()
    title = s.CharField()
    content = s.CharField()
    verified_purchase = s.BooleanField()
    created_at = s.DateTimeField()
    published_at = s.DateTimeField(allow_null=True)
    variant_id = s.UUIDField(allow_null=True)


# Seller Review
class SellerReview(PublishedReview, ReviewProduct):
    customer_alias = s.CharField()
    reply = s.CharField(allow_null=True)
    replied_at = s.DateTimeField(allow_null=True)
    reply_edited_at = s.DateTimeField(allow_null=True)
    allowed_actions = s.ListField(child=s.CharField())


# Customer Review
class CustomerReview(PublishedReview, ReviewProduct):
    order_item_id = s.UUIDField()
    status = s.ChoiceField(choices=ReviewStatus.choices)


# Moderation Review
class ModerationReview(PublishedReview, ReviewProduct):
    status = s.ChoiceField(choices=ReviewStatus.choices)


# Review Page
class ReviewPage(s.Serializer):
    count = s.IntegerField()
    page = s.IntegerField()
    page_size = s.IntegerField()


# Seller Review Page
class SellerReviewPage(ReviewPage):
    results = SellerReview(many=True)


# Customer Review Page
class CustomerReviewPage(ReviewPage):
    results = CustomerReview(many=True)


# Reviewable Page
class ReviewablePage(ReviewPage):
    results = ReviewableItem(many=True)


# Moderation Page
class ModerationPage(ReviewPage):
    results = ModerationReview(many=True)


# Published Review Page
class PublishedReviewPage(ReviewPage):
    results = PublishedReview(many=True)


# Rating Band
class RatingBand(s.Serializer):
    rating = s.IntegerField()
    count = s.IntegerField()
    percentage = s.DecimalField(5, 2, allow_null=True)


# Product Rating Summary
class ProductRatingSummary(s.Serializer):
    total_reviews = s.IntegerField()
    average_rating = s.DecimalField(3, 2, allow_null=True)
    distribution = RatingBand(many=True)


# Vendor Rating Summary
class VendorRatingSummary(ProductRatingSummary):
    replied = s.IntegerField()
    unanswered = s.IntegerField()
    reply_rate = s.DecimalField(5, 2, allow_null=True)


# Review Image Serializer
class ReviewImageSerializer(s.Serializer):
    id = s.UUIDField(read_only=True)
    url = s.CharField(read_only=True)
    content_type = s.CharField(read_only=True)
    width = s.IntegerField(read_only=True, allow_null=True)
    height = s.IntegerField(read_only=True, allow_null=True)
    byte_size = s.IntegerField(read_only=True)
    created_at = s.DateTimeField(read_only=True)


# Review Image Upload Serializer
class ReviewImageUploadSerializer(s.Serializer):
    file = s.FileField(write_only=True)

    def to_internal_value(self, data):
        unexpected = sorted(set(data.keys()) - {"file"}) if hasattr(data, "keys") else []
        if unexpected:
            raise s.ValidationError(
                {"unexpected_fields": [f"Field '{name}' is not allowed." for name in unexpected]}
            )
        return super().to_internal_value(data)
