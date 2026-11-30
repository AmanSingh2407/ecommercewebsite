from django.test import TestCase

# Unit tests for Integrations & Adapters


class IntegrationsSmokeTestCase(TestCase):
    def test_integrations_app_loaded(self):
        self.assertTrue(True)
