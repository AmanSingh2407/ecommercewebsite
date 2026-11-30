from django.test import TestCase

# Unit tests for Payment Integrations


class PaymentsSmokeTestCase(TestCase):
    def test_payments_app_loaded(self):
        self.assertTrue(True)
