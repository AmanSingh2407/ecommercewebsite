from django.apps import apps
from django.test import SimpleTestCase


# Project Structure Test Case
class ProjectStructureTestCase(SimpleTestCase):
    """
    Validates that all architectural apps are loaded in Django's application registry.
    """

    EXPECTED_APPS = [
        "core",
        "store",
        "accounts",
        "authorization",
        "catalog",
        "inventory",
        "warehouses",
        "vendors",
        "cart",
        "checkout",
        "orders",
        "payments",
        "shipping",
        "customers",
        "promotions",
        "content",
        "notifications",
        "reports",
        "integrations",
    ]

    EXPECTED_CATALOG_MODELS = {
        "Category",
        "Brand",
        "AttributeDefinition",
        "AttributeOption",
        "CategoryAttribute",
        "Product",
        "ProductVariant",
        "ProductImage",
        "TaxRate",
        "ProductPrice",
        "VendorOffer",
        "VendorOfferReview",
        "VendorOfferEvent",
        "VendorOfferPrice",
        "VendorOfferBulkPriceTier",
        "VendorOfferPriceHistory",
    }

    EXPECTED_INVENTORY_MODELS = {
        "Inventory",
        "StockMovement",
        "StockReservation",
    }

    def test_all_expected_apps_registered(self):
        registered_apps = {app_config.name for app_config in apps.get_app_configs()}
        for app in self.EXPECTED_APPS:
            with self.subTest(app=app):
                self.assertIn(
                    app,
                    registered_apps,
                    f"App '{app}' is not registered in INSTALLED_APPS.",
                )
        self.assertNotIn(
            "pricing",
            registered_apps,
            "Legacy 'pricing' app must not be active in INSTALLED_APPS.",
        )

    def test_catalog_and_inventory_model_architecture(self):
        catalog_models = {m.__name__ for m in apps.get_app_config("catalog").get_models()}
        inventory_models = {m.__name__ for m in apps.get_app_config("inventory").get_models()}
        self.assertEqual(catalog_models, self.EXPECTED_CATALOG_MODELS)
        self.assertEqual(inventory_models, self.EXPECTED_INVENTORY_MODELS)
