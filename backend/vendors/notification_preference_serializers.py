"""Strict DRF serializers for Seller Notification Preferences APIs (SPA-7)."""

from __future__ import annotations

from rest_framework import serializers


from core.serializers import StrictDictInputSerializer


# Strict Pref Input Serializer
class _StrictPrefInputSerializer(StrictDictInputSerializer):
    """Compatibility alias for shared ``StrictDictInputSerializer``."""


# Notification Preference Item Input Serializer
class NotificationPreferenceItemInputSerializer(_StrictPrefInputSerializer):
    category = serializers.CharField(max_length=40, trim_whitespace=True)
    channel = serializers.CharField(max_length=16, trim_whitespace=True)
    enabled = serializers.BooleanField()

    def to_internal_value(self, data):
        if isinstance(data, dict) and type(data.get("enabled")) is not bool:
            raise serializers.ValidationError({"enabled": ["Must be a strict JSON boolean (true or false)."]})
        return super().to_internal_value(data)


# Notification Preferences Update Serializer
class NotificationPreferencesUpdateSerializer(_StrictPrefInputSerializer):
    preferences = NotificationPreferenceItemInputSerializer(many=True, allow_empty=False, max_length=50)


# Notification Category Meta Serializer
class NotificationCategoryMetaSerializer(serializers.Serializer):
    code = serializers.CharField(read_only=True)
    label = serializers.CharField(read_only=True)
    group = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    available = serializers.BooleanField(read_only=True)
    mandatory = serializers.BooleanField(read_only=True)
    unavailable_reason = serializers.CharField(read_only=True, allow_null=True)


# Notification Channel Meta Serializer
class NotificationChannelMetaSerializer(serializers.Serializer):
    code = serializers.CharField(read_only=True)
    label = serializers.CharField(read_only=True)
    preference_storage_available = serializers.BooleanField(read_only=True)
    delivery_available = serializers.BooleanField(read_only=True)
    delivery_enforced = serializers.BooleanField(read_only=True)
    unavailable_reason = serializers.CharField(read_only=True, allow_null=True)


# Effective Notification Preference Serializer
class EffectiveNotificationPreferenceSerializer(serializers.Serializer):
    category = serializers.CharField(read_only=True)
    channel = serializers.CharField(read_only=True)
    enabled = serializers.BooleanField(read_only=True)
    is_saved = serializers.BooleanField(read_only=True)
    mandatory = serializers.BooleanField(read_only=True)
    available = serializers.BooleanField(read_only=True)
    editable = serializers.BooleanField(read_only=True)
    unavailable_reason = serializers.CharField(read_only=True, allow_null=True)
    updated_at = serializers.DateTimeField(read_only=True, allow_null=True)


# Vendor Notification Preferences Response Serializer
class VendorNotificationPreferencesResponseSerializer(serializers.Serializer):
    vendor_id = serializers.UUIDField(read_only=True)
    scope = serializers.CharField(read_only=True)
    vendor_status = serializers.CharField(read_only=True)
    categories = NotificationCategoryMetaSerializer(many=True, read_only=True)
    channels = NotificationChannelMetaSerializer(many=True, read_only=True)
    preferences = EffectiveNotificationPreferenceSerializer(many=True, read_only=True)
    allowed_actions = serializers.ListField(child=serializers.CharField(), read_only=True)
    delivery_dispatch_integrated = serializers.BooleanField(read_only=True)
    limitations = serializers.ListField(child=serializers.CharField(), read_only=True)


# Notification Preference Error Serializer
class NotificationPreferenceErrorSerializer(serializers.Serializer):
    code = serializers.CharField(read_only=True)
    detail = serializers.CharField(read_only=True)
