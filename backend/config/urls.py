"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import path, include
from django.conf.urls.static import static
from django.http import HttpResponse
from django.conf import settings
import os
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)

from cart.marketplace_urls import (
    marketplace_cart_urlpatterns,
    marketplace_wishlist_urlpatterns,
)
from catalog.offer_urls import (
    admin_offer_urlpatterns,
    marketplace_urlpatterns,
    vendor_offer_urlpatterns,
)
from checkout.marketplace_urls import marketplace_checkout_urlpatterns
from content.contact_urls import admin_contact_urlpatterns, public_contact_urlpatterns
from customers.admin_urls import admin_customer_urlpatterns
from gift_cards.admin_urls import admin_gift_card_urlpatterns
from inventory.offer_urls import (
    admin_inventory_urlpatterns,
    vendor_inventory_urlpatterns,
)
from orders.marketplace_urls import (
    admin_marketplace_order_urlpatterns,
    customer_marketplace_order_urlpatterns,
    vendor_order_urlpatterns,
)
from payments.marketplace_urls import (
    admin_marketplace_payment_urlpatterns,
    customer_marketplace_payment_urlpatterns,
)
from promotions.marketplace_urls import (
    admin_marketplace_promotion_urlpatterns,
    customer_marketplace_promotion_urlpatterns,
    vendor_coupon_urlpatterns,
)
from shipping.courier_views import ShiprocketWebhook
from shipping.fulfillment_urls import (
    admin_marketplace_shipment_urlpatterns,
    customer_marketplace_shipment_urlpatterns,
    vendor_shipment_urlpatterns,
)
from vendors.notification_preference_views import VendorNotificationPreferencesView
from vendors.profile_picture_views import VendorProfilePictureView
from vendors.store_profile_views import (
    PublicStoreBannerContentView,
    PublicStoreLogoContentView,
    PublicVendorStoreProfileView,
    VendorStoreBannerContentView,
    VendorStoreBannerView,
    VendorStoreLogoContentView,
    VendorStoreLogoView,
    VendorStoreProfileView,
)

# Test Auth View
def test_auth_view(request):
    file_path = os.path.join(settings.BASE_DIR, "test_auth.html")
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            response = HttpResponse(f.read(), content_type="text/html")
            response["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
            return response
    return HttpResponse("test_auth.html not found", status=404)

# Root API v1, OpenAPI / Swagger & Admin URL Routing
urlpatterns = [
    path("api/v1/", include("orders.invoice_urls")),
    path("api/v1/", include("orders.return_urls")),
    path("api/v1/", include("seller_finance.urls")),

    # Django Admin
    path("admin/", admin.site.urls),

    # API Documentation
    path(
        "api/schema/",
        SpectacularAPIView.as_view(),
        name="schema",
    ),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(
            url_name="schema"
        ),
        name="swagger-ui",
    ),
    path(
        "api/redoc/",
        SpectacularRedocView.as_view(
            url_name="schema"
        ),
        name="redoc",
    ),

    # Application APIs
    path("api/v1/core/", include("core.urls")),
    path("api/v1/store/", include("store.urls")),
    path("api/v1/tenants/", include("tenants.urls")),
    path("api/v1/accounts/", include("accounts.urls")),
    path("api/v1/authorization/", include("authorization.urls")),
    path("api/v1/", include("orders.review_urls")),
    path("api/v1/catalog/marketplace/stores/<slug:slug>/logo/", PublicStoreLogoContentView.as_view(), name="marketplace-store-logo"),
    path("api/v1/catalog/marketplace/stores/<slug:slug>/banner/", PublicStoreBannerContentView.as_view(), name="marketplace-store-banner"),
    path("api/v1/catalog/marketplace/stores/<slug:slug>/", PublicVendorStoreProfileView.as_view(), name="marketplace-store-profile"),
    path("api/v1/catalog/marketplace/", include(marketplace_urlpatterns)),
    path("api/v1/catalog/", include("catalog.urls")),
    path("api/v1/admin/offers/", include(admin_offer_urlpatterns)),
    path("api/v1/vendor/offers/", include(vendor_offer_urlpatterns)),
    path("api/v1/admin/inventory/", include(admin_inventory_urlpatterns)),
    path("api/v1/vendor/inventory/", include(vendor_inventory_urlpatterns)),
    path("api/v1/inventory/", include("inventory.urls")),
    path("api/v1/warehouses/", include("warehouses.urls")),
    path("api/v1/admin/vendors/", include("vendors.admin_urls")),
    path("api/v1/vendors/", include("vendors.urls")),
    path("api/v1/cart/marketplace/", include(marketplace_cart_urlpatterns)),
    path("api/v1/cart/", include("cart.urls")),
    path("api/v1/wishlist/marketplace/", include(marketplace_wishlist_urlpatterns)),
    path("api/v1/wishlist/", include("cart.wishlist_urls")),
    path("api/v1/checkout/marketplace/", include(marketplace_checkout_urlpatterns)),
    path("api/v1/checkout/", include("checkout.urls")),
    path("api/v1/orders/marketplace/", include(customer_marketplace_order_urlpatterns)),
    path("api/v1/orders/", include("orders.urls")),
    path("api/v1/vendor/orders/", include(vendor_order_urlpatterns)),
    path("api/v1/vendor/customers/", include("orders.vendor_customer_urls")),
    path("api/v1/vendor/analytics/", include("reports.vendor_analytics_urls")),
    path("api/v1/vendor/store-profile/logo/content/", VendorStoreLogoContentView.as_view(), name="vendor-store-logo-content"),
    path("api/v1/vendor/store-profile/logo/", VendorStoreLogoView.as_view(), name="vendor-store-logo"),
    path("api/v1/vendor/store-profile/banner/content/", VendorStoreBannerContentView.as_view(), name="vendor-store-banner-content"),
    path("api/v1/vendor/store-profile/banner/", VendorStoreBannerView.as_view(), name="vendor-store-banner"),
    path("api/v1/vendor/store-profile/", VendorStoreProfileView.as_view(), name="vendor-store-profile"),
    path("api/v1/vendor/profile-picture/", VendorProfilePictureView.as_view(), name="vendor-profile-picture"),
    path("api/v1/vendor/notification-preferences/", VendorNotificationPreferencesView.as_view(), name="vendor-notification-preferences"),
    path("api/v1/admin/orders/marketplace/", include(admin_marketplace_order_urlpatterns)),
    path("api/v1/payments/marketplace/", include(customer_marketplace_payment_urlpatterns)),
    path("api/v1/payments/", include("payments.urls")),
    path("api/v1/admin/payments/marketplace/", include(admin_marketplace_payment_urlpatterns)),
    path("api/v1/shipping/courier/events/<slug:account>/", ShiprocketWebhook.as_view(), name="marketplace-courier-webhook"),
    path("api/v1/shipping/marketplace/shipments/", include(customer_marketplace_shipment_urlpatterns)),
    path("api/v1/shipping/", include("shipping.urls")),
    path("api/v1/vendor/shipments/", include(vendor_shipment_urlpatterns)),
    path("api/v1/admin/shipments/", include(admin_marketplace_shipment_urlpatterns)),
    path("api/v1/admin/customers/", include(admin_customer_urlpatterns)),
    path("api/v1/customers/", include("customers.urls")),
    path("api/v1/promotions/marketplace/", include(customer_marketplace_promotion_urlpatterns)),
    path("api/v1/promotions/", include("promotions.urls")),
    path("api/v1/vendor/coupons/", include(vendor_coupon_urlpatterns)),
    path("api/v1/admin/promotions/marketplace/", include(admin_marketplace_promotion_urlpatterns)),
    path("api/v1/admin/contact-messages/", include(admin_contact_urlpatterns)),
    path("api/v1/contact/", include(public_contact_urlpatterns)),
    path("api/v1/admin/gift-cards/", include(admin_gift_card_urlpatterns)),
    path("api/v1/gift-cards/", include("gift_cards.urls")),
    path("api/v1/content/", include("content.urls")),
    path("api/v1/notifications/", include("notifications.urls")),
    path("api/v1/", include("notifications.ticket_urls")),
    path("api/v1/reports/", include("reports.urls")),
    path("api/v1/integrations/", include("integrations.urls")),
]

if settings.DEBUG and settings.DEV_AUTH_ENABLED:
    urlpatterns.append(path("test-auth/", test_auth_view, name="test-auth"))

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
