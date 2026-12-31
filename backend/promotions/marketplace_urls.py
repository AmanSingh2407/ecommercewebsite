"""URL routes for Marketplace Coupon & Promotion REST APIs (MV-1F.14B)."""

from django.urls import path

from promotions.marketplace_views import (
    AdminCouponActivateView,
    AdminCouponDeactivateView,
    AdminCouponDetailUpdateView,
    AdminCouponListCreateView,
    AdminCouponRedemptionListView,
    CustomerCouponPreviewView,
    PublicOfferDetailView,
    PublicOfferListView,
    VendorCouponActivateView,
    VendorCouponDeactivateView,
    VendorCouponDetailUpdateView,
    VendorCouponListCreateView,
    VendorCouponSummaryView,
)

customer_marketplace_promotion_urlpatterns = [
    path("offers/", PublicOfferListView.as_view(), name="mkt-public-offer-list"),
    path("offers/<str:code>/", PublicOfferDetailView.as_view(), name="mkt-public-offer-detail"),
    path("preview/", CustomerCouponPreviewView.as_view(), name="mkt-customer-coupon-preview"),
]

vendor_coupon_urlpatterns = [
    path("", VendorCouponListCreateView.as_view(), name="mkt-vendor-coupon-list-create"),
    path("summary/", VendorCouponSummaryView.as_view(), name="mkt-vendor-coupon-summary"),
    path("<uuid:coupon_id>/", VendorCouponDetailUpdateView.as_view(), name="mkt-vendor-coupon-detail-update"),
    path("<uuid:coupon_id>/activate/", VendorCouponActivateView.as_view(), name="mkt-vendor-coupon-activate"),
    path("<uuid:coupon_id>/deactivate/", VendorCouponDeactivateView.as_view(), name="mkt-vendor-coupon-deactivate"),
]

admin_marketplace_promotion_urlpatterns = [
    path("coupons/", AdminCouponListCreateView.as_view(), name="mkt-admin-coupon-list-create"),
    path("coupons/<uuid:coupon_id>/", AdminCouponDetailUpdateView.as_view(), name="mkt-admin-coupon-detail-update"),
    path("coupons/<uuid:coupon_id>/activate/", AdminCouponActivateView.as_view(), name="mkt-admin-coupon-activate"),
    path("coupons/<uuid:coupon_id>/deactivate/", AdminCouponDeactivateView.as_view(), name="mkt-admin-coupon-deactivate"),
    path("coupons/<uuid:coupon_id>/redemptions/", AdminCouponRedemptionListView.as_view(), name="mkt-admin-coupon-redemptions"),
]
