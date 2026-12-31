
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction

from rest_framework import serializers

from .models import Tenant, Domain, StoreSettings
try:
    from accounts.models import Membership
except ImportError:
    Membership = None

User = get_user_model()


# --------------------------------------------------
# 1. Tenant Serializer
# --------------------------------------------------

# Tenant Serializer
class TenantSerializer(serializers.ModelSerializer):

    class Meta:
        model = Tenant
        fields = [
            "id",
            "name",
            "slug",
            "status",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
        ]


# --------------------------------------------------
# 2. Tenant Creation Serializer
# --------------------------------------------------

# Tenant Create Serializer
class TenantCreateSerializer(serializers.ModelSerializer):

    owner_email = serializers.EmailField(write_only=True)
    owner_first_name = serializers.CharField(
        max_length=100,
        write_only=True
    )
    owner_last_name = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        write_only=True
    )
    owner_phone = serializers.CharField(
        max_length=15,
        required=False,
        allow_blank=True,
        write_only=True
    )
    owner_password = serializers.CharField(
        write_only=True,
        required=False,
        style={"input_type": "password"}
    )

    class Meta:
        model = Tenant
        fields = [
            "id",
            "name",
            "slug",
            "status",
            "owner_email",
            "owner_first_name",
            "owner_last_name",
            "owner_phone",
            "owner_password",
        ]

        read_only_fields = ["id", "status"]

    def validate_owner_email(self, value):
        return value.strip().lower()

    # Input Validation
    def validate(self, attrs):

        email = attrs["owner_email"]

        existing_user = User.objects.filter(
            email__iexact=email
        ).first()

        if existing_user and existing_user.is_superuser:
            raise serializers.ValidationError({
                "owner_email": "Platform administrators cannot become store owners."
            })

        if existing_user and not existing_user.is_active:
            raise serializers.ValidationError({
                "owner_email": "This user account is inactive."
            })

        if not existing_user:
            password = attrs.get("owner_password")

            if not password:
                raise serializers.ValidationError({
                    "owner_password": "Password is required for a new owner."
                })

            try:
                validate_password(password)
            except DjangoValidationError as exc:
                raise serializers.ValidationError({
                    "owner_password": list(exc.messages)
                })

        return attrs

    # Create Operation
    @transaction.atomic
    def create(self, validated_data):

        email = validated_data.pop("owner_email")
        first_name = validated_data.pop("owner_first_name")
        last_name = validated_data.pop("owner_last_name", "")
        phone = validated_data.pop("owner_phone", "")
        password = validated_data.pop("owner_password", None)

        tenant = Tenant.objects.create(**validated_data)

        user = User.objects.filter(
            email__iexact=email
        ).first()

        if user is None:
            user = User.objects.create_user(
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
                phone=phone,
            )

        if Membership is not None:
            Membership.objects.create(
                user=user,
                tenant=tenant,
                role=getattr(User, "Role", None) and User.Role.STORE_OWNER or "store_owner",
                is_active=True,
            )

        return tenant


# --------------------------------------------------
# 3. Domain Serializer
# --------------------------------------------------

# Domain Serializer
class DomainSerializer(serializers.ModelSerializer):

    class Meta:
        model = Domain
        fields = [
            "id",
            "domain",
            "is_primary",
            "is_verified",
        ]

        read_only_fields = [
            "id",
            "is_verified",
        ]

    def validate_domain(self, value):

        value = value.strip().lower().rstrip(".")

        if "://" in value or "/" in value or "@" in value:
            raise serializers.ValidationError(
                "Enter a domain name without protocol or path."
            )

        return value

    # Create Operation
    @transaction.atomic
    def create(self, validated_data):

        tenant = self.context["tenant"]

        if validated_data.get("is_primary"):
            Domain.objects.filter(
                tenant=tenant,
                is_primary=True
            ).update(is_primary=False)

        return Domain.objects.create(
            tenant=tenant,
            **validated_data
        )

    # Update Operation
    @transaction.atomic
    def update(self, instance, validated_data):

        if validated_data.get("is_primary"):
            Domain.objects.filter(
                tenant=instance.tenant,
                is_primary=True
            ).exclude(pk=instance.pk).update(is_primary=False)

        return super().update(instance, validated_data)


# --------------------------------------------------
# 4. Store Settings Serializer
# --------------------------------------------------

# Store Settings Serializer
class StoreSettingsSerializer(serializers.ModelSerializer):

    class Meta:
        model = StoreSettings
        fields = [
            "id",
            "logo",
            "currency",
            "theme",
            "enabled_modules",
        ]

        read_only_fields = ["id"]

    def validate_currency(self, value):

        value = value.strip().upper()

        if not value.isalpha() or len(value) != 3:
            raise serializers.ValidationError(
                "Currency must be a valid three-letter code."
            )

        return value

    def validate_enabled_modules(self, value):

        if not isinstance(value, list):
            raise serializers.ValidationError(
                "Enabled modules must be a list."
            )

        if not all(
            isinstance(module, str) and module.strip()
            for module in value
        ):
            raise serializers.ValidationError(
                "Every module must have a valid name."
            )

        if len(value) != len(set(value)):
            raise serializers.ValidationError(
                "Duplicate modules are not allowed."
            )

        return value
