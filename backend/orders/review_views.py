"""Customer submissions, published views, seller replies and independent moderation."""
from django.conf import settings
from django.db import IntegrityError
from drf_spectacular.utils import OpenApiExample, extend_schema
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from cart.permissions import IsActiveCustomer
from . import review_serializers as dto, review_services as svc
from .marketplace_permissions import HasMarketplaceOrderAdminPermission, IsActiveVendorOrderOwner
from .marketplace_views import _MarketplaceOrderBaseView, _OPENAPI_ERRORS, _fail

SELLER = "Seller Reviews"
CUSTOMER = "Customer Reviews"
ADMIN = "Review Moderation"
PUBLIC = "Marketplace Product Reviews"
_ACCESS = {
    SELLER: "JWT, active vendor OWNER only. Published product reviews only. One plain-text reply per review.",
    CUSTOMER: "Active customer JWT. One pending review per eligible purchase line. Submission requires a configured "
              "window and verified carrier delivery. Editing and deletion are disabled.",
    ADMIN: "JWT and reviews.admin.view. No vendor affiliation, superuser bypass or self-review. Decisions require "
           "reviews.admin.moderate, a reason and MARKETPLACE_REVIEW_MODERATION_ENABLED.",
    PUBLIC: "Requires MARKETPLACE_PUBLIC_CATALOG_ENABLED. Only published reviews of currently eligible offers. "
            "Optional variant restriction. No seller reply publication.",
}


# Contract
def contract(key, group, output, filters=None, body=None, code=200):
    examples = []
    if body is dto.ReplyInput:
        examples.append(OpenApiExample("Reply", request_only=True, value={"reply": "Thank you for your feedback."}))
        # DRF treats PATCH fields as optional by default. This operation requires the complete reply.
        if key == "reply_edit":
            body = {"application/json": {
                "type": "object", "required": ["reply"], "additionalProperties": False,
                "properties": {"reply": {"type": "string", "minLength": 1,
                                         "maxLength": min(2000, settings.MARKETPLACE_REPLY_MAX_LENGTH)}},
            }}
    if body is dto.ModerationInput:
        examples.append(OpenApiExample("Reason", request_only=True, value={"reason": "Manual content assessment."}))
    if body is dto.ReviewSubmission:
        examples.append(OpenApiExample("Purchase", request_only=True, value={
            "order_item_id": "11111111-1111-4111-8111-111111111111", "rating": 4, "content": "Good fit."}))
    return extend_schema(operation_id="marketplace_reviews_" + key, tags=[group], request=body,
                         description="Requires MARKETPLACE_REVIEWS_ENABLED. " + _ACCESS[group],
                         parameters=[filters] if filters else [], examples=examples,
                         responses={code: output, **_OPENAPI_ERRORS})


# Review Endpoint
class ReviewView(_MarketplaceOrderBaseView):
    http_method_names = ["get", "head", "options"]
    permission_classes = [IsAuthenticated, IsActiveCustomer]
    filters = None

    @property
    def allowed_query_params(self):
        return self.filters().fields.keys() if self.filters else frozenset()

    def get_throttles(self):
        self.throttle_scope = "reviews_write" if self.request.method in ("POST", "PATCH") else "reviews_read"
        return super().get_throttles()

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not settings.MARKETPLACE_REVIEWS_ENABLED:
            raise NotFound()
        if any(len(values) != 1 for _, values in request.query_params.lists()):
            raise ValidationError("Duplicate parameter.")
        if self.filters:
            self.params = self.validate(self.filters, request.query_params.dict())

    # Input Validation
    @staticmethod
    def validate(serializer, data):
        obj = serializer(data=data)
        obj.is_valid(raise_exception=True)
        return obj.validated_data

    def handle_exception(self, exc):
        if isinstance(exc, (svc.ReviewConflict, IntegrityError)):
            return _fail(409, "review_conflict", "Review action unavailable. Refresh and try again.")
        return super().handle_exception(exc)


# Seller Endpoint
class SellerView(ReviewView):
    permission_classes = [IsAuthenticated, IsActiveVendorOrderOwner]


# Seller List
class SellerList(SellerView):
    filters = dto.SellerReviewFilters

    # GET Handler
    @contract("seller_list", SELLER, dto.SellerReviewPage, filters)
    def get(self, request):
        return Response(dto.SellerReviewPage(svc.list_vendor_reviews(request.user, self.params)).data)


# Seller Detail
class SellerDetail(SellerView):
    # GET Handler
    @contract("seller_detail", SELLER, dto.SellerReview)
    def get(self, request, review_id):
        return Response(dto.SellerReview(svc.get_vendor_review(request.user, review_id)).data)


# Seller Summary
class SellerSummary(SellerView):
    filters = dto.RatingFilters

    # GET Handler
    @contract("seller_summary", SELLER, dto.VendorRatingSummary, filters)
    def get(self, request):
        return Response(dto.VendorRatingSummary(svc.get_vendor_review_summary(request.user, self.params)).data)


# Seller Reply
class SellerReply(SellerView):
    http_method_names = ["post", "patch", "options"]

    # POST Handler
    @contract("reply_create", SELLER, dto.SellerReview, body=dto.ReplyInput, code=201)
    def post(self, request, review_id):
        data = self.validate(dto.ReplyInput, request.data)
        result = svc.create_vendor_review_reply(request.user, review_id, **data)
        return Response(dto.SellerReview(result).data, status=201)

    # PATCH Handler
    @contract("reply_edit", SELLER, dto.SellerReview, body=dto.ReplyInput)
    def patch(self, request, review_id):
        data = self.validate(dto.ReplyInput, request.data)
        result = svc.update_vendor_review_reply(request.user, review_id, **data)
        return Response(dto.SellerReview(result).data)


# Reviewable
class Reviewable(ReviewView):
    filters = dto.ReviewPageFilters

    # GET Handler
    @contract("eligible_items", CUSTOMER, dto.ReviewablePage, filters)
    def get(self, request):
        return Response(dto.ReviewablePage(svc.get_reviewable_order_items(request.user, self.params)).data)


# My Reviews
class MyReviews(ReviewView):
    filters = dto.ReviewPageFilters

    # GET Handler
    @contract("mine", CUSTOMER, dto.CustomerReviewPage, filters)
    def get(self, request):
        return Response(dto.CustomerReviewPage(svc.get_customer_reviews(request.user, self.params)).data)


# My Review
class MyReview(ReviewView):
    # GET Handler
    @contract("mine_detail", CUSTOMER, dto.CustomerReview)
    def get(self, request, review_id):
        return Response(dto.CustomerReview(svc.get_customer_review(request.user, review_id)).data)


# Submit
class Submit(ReviewView):
    http_method_names = ["post", "options"]

    # POST Handler
    @contract("submit", CUSTOMER, dto.CustomerReview, body=dto.ReviewSubmission, code=201)
    def post(self, request):
        data = self.validate(dto.ReviewSubmission, request.data)
        return Response(dto.CustomerReview(svc.create_product_review(request.user, data)).data, status=201)


# Public Endpoint
class PublicView(ReviewView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def initial(self, request, *args, **kwargs):
        if not settings.MARKETPLACE_PUBLIC_CATALOG_ENABLED:
            raise NotFound()
        super().initial(request, *args, **kwargs)


# Public List
class PublicList(PublicView):
    filters = dto.PublicReviewFilters

    # GET Handler
    @contract("product_list", PUBLIC, dto.PublishedReviewPage, filters)
    def get(self, request, product_id):
        result = svc.public_reviews(product_id, self.params, summary=False)
        return Response(dto.PublishedReviewPage(result).data)


# Public Summary
class PublicSummary(PublicView):
    filters = dto.PublicRatingFilters

    # GET Handler
    @contract("product_summary", PUBLIC, dto.ProductRatingSummary, filters)
    def get(self, request, product_id):
        result = svc.public_reviews(product_id, self.params, summary=True)
        return Response(dto.ProductRatingSummary(result).data)


# Admin Endpoint
class AdminView(ReviewView):
    permission_classes = [IsAuthenticated, HasMarketplaceOrderAdminPermission]
    required_permission = "reviews.admin.view"


# Queue
class Queue(AdminView):
    filters = dto.ModerationFilters

    # GET Handler
    @contract("admin_list", ADMIN, dto.ModerationPage, filters)
    def get(self, request):
        return Response(dto.ModerationPage(svc.moderation_queue(request.user, self.params)).data)


# Detail
class Detail(AdminView):
    # GET Handler
    @contract("admin_detail", ADMIN, dto.ModerationReview)
    def get(self, request, review_id):
        return Response(dto.ModerationReview(svc.moderation_detail(request.user, review_id)).data)


# Decision View
def decision_view(action):
    class Decision(AdminView):
        http_method_names = ["post", "options"]

        @contract("admin_" + action, ADMIN, dto.ModerationReview, body=dto.ModerationInput)
        def post(self, request, review_id):
            data = self.validate(dto.ModerationInput, request.data)
            return Response(dto.ModerationReview(svc.moderate(request.user, review_id, action, **data)).data)

    return Decision.as_view()


from media_assets.http import (
    media_error_response,
    streaming_image_response as _review_image_stream,
)


def _review_media_error(exc):
    return media_error_response(exc, error_key="error_code", lowercase_code=True)


# My Review Images Endpoint
class MyReviewImagesView(ReviewView):
    """Customer author-only review image list & multipart upload (SPA-12G)."""

    http_method_names = ["get", "post", "options"]

    def get_parsers(self):
        from rest_framework.parsers import MultiPartParser

        return [MultiPartParser()]

    # GET Handler
    @contract("my_review_images_list", CUSTOMER, dto.ReviewImageSerializer(many=True))
    def get(self, request, review_id):
        from .review_image_services import list_customer_review_images

        rows = list_customer_review_images(actor=request.user, review_id=review_id)
        return Response(dto.ReviewImageSerializer(rows, many=True).data)

    @extend_schema(
        operation_id="marketplace_reviews_my_review_images_upload",
        tags=[CUSTOMER],
        summary="Attach a sanitized image to the author's own review",
        request={"multipart/form-data": dto.ReviewImageUploadSerializer},
        responses={201: dto.ReviewImageSerializer, **_OPENAPI_ERRORS},
    )
    # POST Handler
    def post(self, request, review_id):
        from media_assets.profile_store_media import MediaPipelineError
        from .review_image_services import attach_review_image

        serializer = dto.ReviewImageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        uploaded = serializer.validated_data["file"]
        try:
            payload = attach_review_image(
                actor=request.user,
                review_id=review_id,
                stream=uploaded.file if hasattr(uploaded, "file") else uploaded,
                declared_content_type=getattr(uploaded, "content_type", None),
            )
        except MediaPipelineError as exc:
            return _review_media_error(exc)
        return Response(dto.ReviewImageSerializer(payload).data, status=201)


# My Review Image Detail Endpoint
class MyReviewImageDetailView(ReviewView):
    """Customer author-only soft-detach of a review image (retained per M07)."""

    http_method_names = ["delete", "options"]

    @extend_schema(
        operation_id="marketplace_reviews_my_review_image_delete",
        tags=[CUSTOMER],
        summary="Detach an image from the author's own review (retained for audit)",
        responses={200: {"type": "object", "properties": {"id": {"type": "string", "format": "uuid"}, "removed": {"type": "boolean"}}}, **_OPENAPI_ERRORS},
    )
    # Delete Enforcement
    def delete(self, request, review_id, image_id):
        from .review_image_services import remove_review_image

        return Response(remove_review_image(actor=request.user, review_id=review_id, image_id=image_id))


# My Review Image Content Endpoint
class MyReviewImageContentView(ReviewView):
    """Customer author-only streaming retrieval of a sanitized review image."""

    @extend_schema(
        operation_id="marketplace_reviews_my_review_image_content",
        tags=[CUSTOMER],
        summary="Stream author's own sanitized review image",
        responses={200: {"type": "string", "format": "binary"}, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, review_id, image_id):
        from media_assets.profile_store_media import MediaPipelineError
        from .review_image_services import stream_customer_review_image

        try:
            stream_res = stream_customer_review_image(
                actor=request.user, review_id=review_id, image_id=image_id
            )
        except MediaPipelineError as exc:
            return _review_media_error(exc)
        return _review_image_stream(stream_res)


# Public Review Image Content Endpoint
class PublicReviewImageContentView(PublicView):
    """Public streaming retrieval strictly gated on review moderation status == PUBLISHED."""

    @extend_schema(
        operation_id="marketplace_reviews_public_image_content",
        tags=[PUBLIC],
        summary="Stream sanitized image for a PUBLISHED product review",
        responses={200: {"type": "string", "format": "binary"}, **_OPENAPI_ERRORS},
    )
    # GET Handler
    def get(self, request, product_id, review_id, image_id):
        from media_assets.profile_store_media import MediaPipelineError
        from .review_image_services import stream_public_review_image

        try:
            stream_res = stream_public_review_image(
                product_id=product_id, review_id=review_id, image_id=image_id
            )
        except MediaPipelineError as exc:
            return _review_media_error(exc)
        return _review_image_stream(stream_res)
