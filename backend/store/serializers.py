import zoneinfo
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from .models import StoreProfile, StoreConfig


# Store Profile Serializers
class StoreProfileSerializer(serializers.ModelSerializer):
    """
    Full Store Profile Serializer for Admin & Store Management.
    """

    class Meta:
        model = StoreProfile
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "logo",
            "favicon",
            "contact_email",
            "contact_phone",
            "address",
            "website_url",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Store name cannot be blank.")
        return value


# Store Profile Public Serializer
class StoreProfilePublicSerializer(serializers.ModelSerializer):
    """
    Public Store Profile Serializer for storefront display.
    """

    class Meta:
        model = StoreProfile
        fields = [
            "name",
            "description",
            "logo",
            "favicon",
            "contact_email",
            "contact_phone",
            "address",
            "website_url",
        ]


# Store Configuration Serializers
class StoreConfigSerializer(serializers.ModelSerializer):
    """
    Complete Store Configuration Serializer for Administrators.
    Provides validation for ISO currencies, IANA timezones, and vendor modes.
    """

    is_multi_vendor = serializers.BooleanField(read_only=True)

    class Meta:
        model = StoreConfig
        fields = [
            "id",
            "currency",
            "timezone",
            "theme",
            "vendor_mode",
            "is_multi_vendor",
            "enabled_modules",
            "tax_configuration",
            "delivery_configuration",
            "is_maintenance_mode",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "is_multi_vendor", "created_at", "updated_at"]

    def validate_currency(self, value):
        value = value.strip().upper()
        if not value.isalpha() or len(value) != 3:
            raise serializers.ValidationError("Currency must be a valid 3-letter ISO code (e.g. INR, USD, EUR).")
        return value

    def validate_timezone(self, value):
        value = value.strip()
        if value not in zoneinfo.available_timezones():
            raise serializers.ValidationError(f"'{value}' is not a recognized IANA timezone.")
        return value

    def validate_enabled_modules(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Enabled modules must be a list of module keys.")
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise serializers.ValidationError("Each module key must be a non-empty string.")
        if len(value) != len(set(value)):
            raise serializers.ValidationError("Duplicate modules are not permitted.")
        return value

    # Create Operation
    def create(self, validated_data):
        try:
            return super().create(validated_data)
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise serializers.ValidationError(detail) from exc

    # Update Operation
    def update(self, instance, validated_data):
        try:
            return super().update(instance, validated_data)
        except DjangoValidationError as exc:
            detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
            raise serializers.ValidationError(detail) from exc


# Store Config Public Serializer
class StoreConfigPublicSerializer(serializers.ModelSerializer):
    """
    Public Store Configuration Serializer for the storefront client.
    Exposes non-sensitive presentation and regional settings.
    """

    is_multi_vendor = serializers.BooleanField(read_only=True)

    class Meta:
        model = StoreConfig
        fields = [
            "currency",
            "timezone",
            "theme",
            "vendor_mode",
            "is_multi_vendor",
            "is_maintenance_mode",
            "enabled_modules",
        ]


# Combined Public Bootstrap Serializer
class StorePublicBootstrapSerializer(serializers.Serializer):
    """
    Aggregates StoreProfile and StoreConfig into a single response
    for instant storefront frontend bootstrapping.
    """
    profile = StoreProfilePublicSerializer()
    config = StoreConfigPublicSerializer()
