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

def test_auth_view(request):
    file_path = os.path.join(settings.BASE_DIR, "test_auth.html")
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            response = HttpResponse(f.read(), content_type="text/html")
            response["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
            return response
    return HttpResponse("test_auth.html not found", status=404)

urlpatterns = [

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
    path("api/v1/catalog/", include("catalog.urls")),
    path("api/v1/inventory/", include("inventory.urls")),
    path("api/v1/warehouses/", include("warehouses.urls")),
    path("api/v1/vendors/", include("vendors.urls")),
    path("api/v1/cart/", include("cart.urls")),
    path("api/v1/wishlist/", include("cart.wishlist_urls")),
    path("api/v1/checkout/", include("checkout.urls")),
    path("api/v1/orders/", include("orders.urls")),
    path("api/v1/payments/", include("payments.urls")),
    path("api/v1/shipping/", include("shipping.urls")),
    path("api/v1/customers/", include("customers.urls")),
    path("api/v1/promotions/", include("promotions.urls")),
    path("api/v1/content/", include("content.urls")),
    path("api/v1/notifications/", include("notifications.urls")),
    path("api/v1/reports/", include("reports.urls")),
    path("api/v1/integrations/", include("integrations.urls")),
]

if settings.DEBUG and settings.DEV_AUTH_ENABLED:
    urlpatterns.append(path("test-auth/", test_auth_view, name="test-auth"))

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
