"""
MindManthan Universal E-Commerce Backend — Catalog URL Configuration
Module: catalog.urls
"""

from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import (
    CategoryViewSet,
    BrandViewSet,
    ProductViewSet,
    AttributeDefinitionViewSet,
    AttributeOptionViewSet,
    CategoryAttributeViewSet,
    ProductVariantViewSet,
    TaxRateViewSet,
)

router = DefaultRouter()
router.register(r"categories", CategoryViewSet, basename="category")
router.register(r"brands", BrandViewSet, basename="brand")
router.register(r"products", ProductViewSet, basename="product")
router.register(r"tax-rates", TaxRateViewSet, basename="tax-rate")
router.register(r"attributes", AttributeDefinitionViewSet, basename="attribute")
router.register(r"attribute-options", AttributeOptionViewSet, basename="attribute-option")
router.register(r"category-attributes", CategoryAttributeViewSet, basename="category-attribute")
router.register(r"variants", ProductVariantViewSet, basename="variant")

# Catalog URL Routes
urlpatterns = [
    path("", include(router.urls)),
]
