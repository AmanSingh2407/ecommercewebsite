from django.apps import apps
from django.test import SimpleTestCase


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
        "pricing",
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

    def test_all_expected_apps_registered(self):
        registered_apps = {app_config.name for app_config in apps.get_app_configs()}
        for app in self.EXPECTED_APPS:
            with self.subTest(app=app):
                self.assertIn(
                    app,
                    registered_apps,
                    f"App '{app}' is not registered in INSTALLED_APPS.",
                )
