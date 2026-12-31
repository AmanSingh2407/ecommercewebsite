from django.urls import path

from . import review_views as views
from .review_services import TRANSITIONS

# Orders URL Routes
urlpatterns = [
    path("vendor/reviews/", views.SellerList.as_view(), name="vendor-reviews-list"),
    path("vendor/reviews/summary/", views.SellerSummary.as_view(), name="vendor-reviews-summary"),
    path("vendor/reviews/<uuid:review_id>/", views.SellerDetail.as_view(), name="vendor-reviews-detail"),
    path("vendor/reviews/<uuid:review_id>/reply/", views.SellerReply.as_view(), name="vendor-reviews-reply"),
    path("orders/marketplace/reviewable-items/", views.Reviewable.as_view(), name="reviewable-items"),
    path("catalog/marketplace/my-reviews/", views.MyReviews.as_view(), name="my-reviews"),
    path("catalog/marketplace/my-reviews/<uuid:review_id>/", views.MyReview.as_view(), name="my-review"),
    path("catalog/marketplace/my-reviews/<uuid:review_id>/images/", views.MyReviewImagesView.as_view(), name="my-review-images"),
    path("catalog/marketplace/my-reviews/<uuid:review_id>/images/<uuid:image_id>/", views.MyReviewImageDetailView.as_view(), name="my-review-image-detail"),
    path("catalog/marketplace/my-reviews/<uuid:review_id>/images/<uuid:image_id>/content/", views.MyReviewImageContentView.as_view(), name="my-review-image-content"),
    path("catalog/marketplace/reviews/", views.Submit.as_view(), name="review-submit"),
    path("catalog/marketplace/products/<uuid:product_id>/reviews/", views.PublicList.as_view(), name="product-reviews"),
    path("catalog/marketplace/products/<uuid:product_id>/reviews/<uuid:review_id>/images/<uuid:image_id>/content/", views.PublicReviewImageContentView.as_view(), name="product-review-image-content"),
    path("catalog/marketplace/products/<uuid:product_id>/rating-summary/",
         views.PublicSummary.as_view(), name="product-rating-summary"),
    path("admin/reviews/", views.Queue.as_view(), name="admin-reviews"),
    path("admin/reviews/<uuid:review_id>/", views.Detail.as_view(), name="admin-review-detail"),
    *[path(f"admin/reviews/<uuid:review_id>/{action}/", views.decision_view(action),
           name="admin-review-" + action) for action in TRANSITIONS],
]
