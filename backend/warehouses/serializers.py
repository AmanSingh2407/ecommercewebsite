"""Explicit vendor-facing warehouse payloads and metadata projections."""

from rest_framework import serializers

from core.security.exceptions import EncryptionError
from vendors.serializers import KYCActionSerializer
from warehouses.models import WarehouseState
from warehouses.services import WAREHOUSE_ORDERING
from warehouses.security import normalize_contact_phone


# Warehouse Create Serializer
class WarehouseCreateSerializer(KYCActionSerializer):
    label = serializers.CharField(max_length=80)
    contact_name = serializers.CharField(max_length=150, write_only=True)
    contact_phone = serializers.RegexField(r"^\+?[0-9 ()-]+$", max_length=32, write_only=True)
    address_line1 = serializers.CharField(max_length=255, write_only=True)
    address_line2 = serializers.CharField(max_length=255, required=False, allow_blank=True, write_only=True)
    city = serializers.CharField(max_length=100)
    region = serializers.CharField(max_length=100)
    postal_code = serializers.CharField(max_length=16)
    country = serializers.CharField(max_length=2)
    pickup = serializers.BooleanField(required=False)
    returns = serializers.BooleanField(required=False)

    def to_internal_value(self, data):
        if isinstance(data, dict):
            for name, value in data.items():
                expected = bool if isinstance(self.fields.get(name), serializers.BooleanField) else str
                if not isinstance(value, expected):
                    raise serializers.ValidationError({"non_field_errors": ["Invalid field type."]})
        return super().to_internal_value(data)

    def validate_contact_phone(self, value: str) -> str:
        try:
            return normalize_contact_phone(value)
        except EncryptionError:
            raise serializers.ValidationError("Invalid phone number.") from None


# Warehouse Update Serializer
class WarehouseUpdateSerializer(WarehouseCreateSerializer):
    def get_fields(self) -> dict:
        fields = super().get_fields()
        for field in fields.values():
            field.required = False
        return fields

    # Input Validation
    def validate(self, attrs: dict) -> dict:
        if not attrs:
            raise serializers.ValidationError("Provide at least one editable field.")
        return attrs


# Warehouse Replacement Serializer
class WarehouseReplacementSerializer(WarehouseCreateSerializer):
    deactivate_old = serializers.BooleanField(default=False)


# Warehouse Deactivation Serializer
class WarehouseDeactivationSerializer(KYCActionSerializer):
    reason_code = serializers.RegexField(r"^[A-Z][A-Z0-9_]{0,63}$", required=False)


# Warehouse Filter Serializer
class WarehouseFilterSerializer(KYCActionSerializer):
    state = serializers.ChoiceField(choices=WarehouseState.choices, required=False)
    pickup = serializers.BooleanField(required=False)
    returns = serializers.BooleanField(required=False)
    search = serializers.CharField(max_length=100, required=False, allow_blank=True)
    ordering = serializers.ChoiceField(
        choices=[prefix + field for field in WAREHOUSE_ORDERING for prefix in ("", "-")], required=False,
    )
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)


# Warehouse List Serializer
class WarehouseListSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    label = serializers.CharField()
    state = serializers.ChoiceField(choices=WarehouseState.choices)
    city = serializers.CharField()
    region = serializers.CharField()
    postal_code = serializers.CharField()
    country = serializers.CharField()
    pickup = serializers.BooleanField()
    returns = serializers.BooleanField()
    default_pickup = serializers.BooleanField()
    default_return = serializers.BooleanField()


# Warehouse Page Serializer
class WarehousePageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = WarehouseListSerializer(many=True)


# Warehouse Contact Serializer
class WarehouseContactSerializer(serializers.Serializer):
    contact_name_masked = serializers.CharField()
    contact_phone_masked = serializers.CharField()


# Warehouse Address Serializer
class WarehouseAddressSerializer(serializers.Serializer):
    address_line1_masked = serializers.CharField()
    address_line2_masked = serializers.CharField(allow_null=True)


# Warehouse Detail Serializer
class WarehouseDetailSerializer(WarehouseListSerializer):
    contact = WarehouseContactSerializer(allow_null=True)
    address = WarehouseAddressSerializer(allow_null=True)


# Warehouse Default Response Serializer
class WarehouseDefaultResponseSerializer(serializers.Serializer):
    warehouse = WarehouseListSerializer(allow_null=True)
