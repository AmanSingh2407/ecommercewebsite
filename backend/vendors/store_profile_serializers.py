"""Strict DRF serializers for Seller Store Profile, Store Media & Public Storefront APIs (SPA-6 + SPA-12F)."""

from __future__ import annotations

from rest_framework import serializers


from core.serializers import StrictDictInputSerializer


# Strict Store Input Serializer
class _StrictStoreInputSerializer(StrictDictInputSerializer):
    """Compatibility alias for shared ``StrictDictInputSerializer``."""


# Public Address Input Serializer
class PublicAddressInputSerializer(_StrictStoreInputSerializer):
    address_line_1 = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    address_line_2 = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    city = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    state = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    postal_code = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    country = serializers.CharField(max_length=2, required=False, allow_blank=True, default="")


# Social Links Input Serializer
class SocialLinksInputSerializer(_StrictStoreInputSerializer):
    facebook = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    instagram = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    linkedin = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    youtube = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    x = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


# Vendor Store Profile Update Serializer
class VendorStoreProfileUpdateSerializer(_StrictStoreInputSerializer):
    store_name = serializers.CharField(max_length=150, required=False, allow_blank=False, trim_whitespace=True)
    store_description = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    public_email = serializers.EmailField(max_length=254, required=False, allow_blank=True)
    public_phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    website_url = serializers.CharField(max_length=300, required=False, allow_blank=True)
    public_address = PublicAddressInputSerializer(required=False)
    social_links = SocialLinksInputSerializer(required=False)

    # Input Validation
    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one editable store profile field.")
        return attrs


# Store Media Upload Serializer
class StoreMediaUploadSerializer(serializers.Serializer):
    """Strict multipart upload serializer for store logo/banner (single 'file' field)."""

    file = serializers.FileField(write_only=True)

    def to_internal_value(self, data):
        unexpected = sorted(set(data.keys()) - {"file"}) if hasattr(data, "keys") else []
        if unexpected:
            raise serializers.ValidationError(
                {"unexpected_fields": [f"Field '{name}' is not allowed." for name in unexpected]}
            )
        return super().to_internal_value(data)


# Store Media Slot Serializer
class StoreMediaSlotSerializer(serializers.Serializer):
    asset_id = serializers.UUIDField(read_only=True, allow_null=True)
    url = serializers.CharField(read_only=True, allow_null=True)
    has_media = serializers.BooleanField(read_only=True)
    processing_status = serializers.CharField(read_only=True, allow_null=True)
    availability_status = serializers.CharField(read_only=True)
    content_type = serializers.CharField(read_only=True, allow_null=True)
    width = serializers.IntegerField(read_only=True, allow_null=True)
    height = serializers.IntegerField(read_only=True, allow_null=True)
    byte_size = serializers.IntegerField(read_only=True, allow_null=True)
    updated_at = serializers.DateTimeField(read_only=True, allow_null=True)
    upload_enabled = serializers.BooleanField(read_only=True)
    replace_enabled = serializers.BooleanField(read_only=True)
    remove_enabled = serializers.BooleanField(read_only=True)
    allowed_actions = serializers.ListField(child=serializers.CharField(), read_only=True)
    unavailable_reason = serializers.CharField(read_only=True, allow_null=True)
    infrastructure_blockers = serializers.ListField(child=serializers.CharField(), read_only=True)
    allowed_content_types = serializers.ListField(child=serializers.CharField(), read_only=True)
    max_bytes = serializers.IntegerField(read_only=True, allow_null=True)
    max_width = serializers.IntegerField(read_only=True, allow_null=True)
    max_height = serializers.IntegerField(read_only=True, allow_null=True)
    max_pixels = serializers.IntegerField(read_only=True, allow_null=True)


# Store Profile Media Serializer
class StoreProfileMediaSerializer(serializers.Serializer):
    logo_url = serializers.CharField(read_only=True, allow_null=True)
    banner_url = serializers.CharField(read_only=True, allow_null=True)
    logo_upload_enabled = serializers.BooleanField(read_only=True)
    banner_upload_enabled = serializers.BooleanField(read_only=True)
    unavailable_reason = serializers.CharField(read_only=True, allow_null=True)
    logo = StoreMediaSlotSerializer(read_only=True)
    banner = StoreMediaSlotSerializer(read_only=True)


# Public Store Media Item Serializer
class PublicStoreMediaItemSerializer(serializers.Serializer):
    url = serializers.CharField(read_only=True, allow_null=True)
    available = serializers.BooleanField(read_only=True)
    content_type = serializers.CharField(read_only=True, allow_null=True)
    width = serializers.IntegerField(read_only=True, allow_null=True)
    height = serializers.IntegerField(read_only=True, allow_null=True)


# Vendor Store Profile Serializer
class VendorStoreProfileSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    store_name = serializers.CharField(read_only=True, allow_null=True)
    slug = serializers.CharField(read_only=True, allow_null=True)
    store_description = serializers.CharField(read_only=True)
    public_email = serializers.CharField(read_only=True)
    public_phone = serializers.CharField(read_only=True)
    website_url = serializers.CharField(read_only=True)
    public_address = serializers.JSONField(read_only=True)
    social_links = serializers.JSONField(read_only=True)
    status = serializers.CharField(read_only=True)
    kyc_verified = serializers.BooleanField(read_only=True)
    is_publicly_visible = serializers.BooleanField(read_only=True)
    media = StoreProfileMediaSerializer(read_only=True)
    allowed_actions = serializers.ListField(child=serializers.CharField(), read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


# Public Vendor Store Profile Serializer
class PublicVendorStoreProfileSerializer(serializers.Serializer):
    store_name = serializers.CharField(read_only=True, allow_null=True)
    slug = serializers.CharField(read_only=True, allow_null=True)
    store_description = serializers.CharField(read_only=True)
    logo_url = serializers.CharField(read_only=True, allow_null=True)
    banner_url = serializers.CharField(read_only=True, allow_null=True)
    logo = PublicStoreMediaItemSerializer(read_only=True)
    banner = PublicStoreMediaItemSerializer(read_only=True)
    public_email = serializers.CharField(read_only=True)
    public_phone = serializers.CharField(read_only=True)
    website_url = serializers.CharField(read_only=True)
    public_address = serializers.JSONField(read_only=True)
    social_links = serializers.JSONField(read_only=True)
    is_verified = serializers.BooleanField(read_only=True)


# Store Profile Error Serializer
class StoreProfileErrorSerializer(serializers.Serializer):
    code = serializers.CharField(read_only=True)
    detail = serializers.CharField(read_only=True)
    blockers = serializers.ListField(child=serializers.CharField(), read_only=True, required=False)
