import unittest
from unittest.mock import MagicMock, patch
import django
django.setup()
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError as DRFValidationError

from store.models import StoreProfile, StoreConfig, validate_timezone
from store.serializers import (
    StoreProfileSerializer,
    StoreProfilePublicSerializer,
    StoreConfigSerializer,
    StoreConfigPublicSerializer,
)
from store.views import IsStoreAdmin


# Store Profile Unit Test Case
class StoreProfileUnitTestCase(SimpleTestCase):
    """
    Tests for StoreProfile model and singleton enforcement logic.
    """

    def test_store_profile_instantiation(self):
        profile = StoreProfile(
            name="MindManthan Flagship Store",
            slug="mindmanthan",
            contact_email="support@mindmanthan.com",
            contact_phone="+919876543210",
            website_url="https://store.mindmanthan.com",
        )
        self.assertEqual(str(profile), "MindManthan Flagship Store")
        self.assertEqual(profile.contact_email, "support@mindmanthan.com")

    @patch("store.models.StoreProfile.objects.exclude")
    def test_store_profile_singleton_enforcement(self, mock_exclude):
        # When another instance exists, clean() must raise ValidationError
        mock_exclude.return_value.exists.return_value = True
        profile = StoreProfile(name="Second Store")
        with self.assertRaises(ValidationError) as ctx:
            profile.clean()
        self.assertIn("Only one StoreProfile instance is allowed", str(ctx.exception))


# Store Config Unit Test Case
class StoreConfigUnitTestCase(SimpleTestCase):
    """
    Tests for StoreConfig model, currency/timezone validation, and vendor modes.
    """

    def test_default_config_values(self):
        config = StoreConfig()
        self.assertEqual(config.currency, "INR")
        self.assertEqual(config.timezone, "Asia/Kolkata")
        self.assertEqual(config.vendor_mode, StoreConfig.VendorMode.SINGLE_VENDOR)
        self.assertFalse(config.is_multi_vendor)
        self.assertFalse(config.is_maintenance_mode)

    def test_multi_vendor_mode_property(self):
        config = StoreConfig(vendor_mode=StoreConfig.VendorMode.MULTI_VENDOR)
        self.assertTrue(config.is_multi_vendor)

    def test_valid_timezone_validation(self):
        # Valid timezones should pass without error
        try:
            validate_timezone("UTC")
            validate_timezone("Asia/Kolkata")
            validate_timezone("America/New_York")
        except ValidationError:
            self.fail("validate_timezone raised ValidationError unexpectedly on valid timezone.")

    def test_invalid_timezone_validation(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_timezone("Invalid/Fake_Zone")
        self.assertIn("is not a valid IANA timezone", str(ctx.exception))

    def test_invalid_currency_code_in_clean(self):
        # 2 letters instead of 3
        config = StoreConfig(currency="US")
        with patch("store.models.StoreConfig.objects.exclude") as mock_exclude:
            mock_exclude.return_value.exists.return_value = False
            with self.assertRaises(ValidationError):
                config.clean()

    @patch("store.models.StoreConfig.objects.exclude")
    def test_store_config_singleton_enforcement(self, mock_exclude):
        mock_exclude.return_value.exists.return_value = True
        config = StoreConfig(currency="USD")
        with self.assertRaises(ValidationError) as ctx:
            config.clean()
        self.assertIn("Only one StoreConfig instance is allowed", str(ctx.exception))


# Store Serializer Validation Test Case
class StoreSerializerValidationTestCase(SimpleTestCase):
    """
    Tests for serializer-level validations (currencies, modules, timezones).
    """

    def test_store_config_serializer_valid(self):
        data = {
            "currency": "usd",  # should be converted to uppercase USD
            "timezone": "Europe/London",
            "vendor_mode": "multi_vendor",
            "enabled_modules": ["catalog", "orders", "promotions"],
            "theme": {"primary_color": "#007bff"},
            "tax_configuration": {"include_tax": True},
            "delivery_configuration": {"free_shipping_above": 500},
            "is_maintenance_mode": False,
        }
        serializer = StoreConfigSerializer(data=data)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["currency"], "USD")
        self.assertEqual(serializer.validated_data["timezone"], "Europe/London")

    def test_store_config_serializer_invalid_currency(self):
        data = {"currency": "123"}
        serializer = StoreConfigSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn("currency", serializer.errors)

    def test_store_config_serializer_invalid_timezone(self):
        data = {"timezone": "Moon/Base_Alpha"}
        serializer = StoreConfigSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn("timezone", serializer.errors)

    def test_store_config_serializer_duplicate_modules(self):
        data = {"enabled_modules": ["catalog", "catalog"]}
        serializer = StoreConfigSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn("enabled_modules", serializer.errors)

    def test_store_profile_public_serializer_fields(self):
        profile = StoreProfile(
            name="MindManthan Store",
            description="Premium E-Commerce",
            contact_email="info@mindmanthan.com",
            contact_phone="+919876543210",
            address="Tech Park, Bangalore",
            website_url="https://store.mindmanthan.com",
        )
        serializer = StoreProfilePublicSerializer(profile)
        self.assertEqual(serializer.data["name"], "MindManthan Store")
        self.assertNotIn("id", serializer.data)
        self.assertNotIn("created_at", serializer.data)


# Store Authorization Test Case
class StoreAuthorizationTestCase(SimpleTestCase):
    """
    Tests for IsStoreAdmin permission class.
    """

    def setUp(self):
        self.permission = IsStoreAdmin()
        self.mock_view = MagicMock()

    def test_anonymous_user_denied(self):
        request = MagicMock()
        request.user.is_authenticated = False
        self.assertFalse(self.permission.has_permission(request, self.mock_view))

    def test_regular_customer_denied(self):
        request = MagicMock()
        request.user.is_authenticated = True
        request.user.is_active = True
        request.user.is_staff = False
        request.user.is_superuser = False
        self.assertFalse(self.permission.has_permission(request, self.mock_view))

    def test_staff_user_allowed(self):
        request = MagicMock()
        request.user.is_authenticated = True
        request.user.is_active = True
        request.user.is_staff = True
        request.user.is_superuser = False
        self.assertTrue(self.permission.has_permission(request, self.mock_view))

    def test_superuser_allowed(self):
        request = MagicMock()
        request.user.is_authenticated = True
        request.user.is_active = True
        request.user.is_staff = False
        request.user.is_superuser = True
        self.assertTrue(self.permission.has_permission(request, self.mock_view))

    def test_inactive_staff_denied(self):
        request = MagicMock()
        request.user.is_authenticated = True
        request.user.is_active = False
        request.user.is_staff = True
        self.assertFalse(self.permission.has_permission(request, self.mock_view))
