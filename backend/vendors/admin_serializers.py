"""Admin-only projections and strict decision payloads."""

from django.utils import timezone
from rest_framework import serializers

from vendors.models import KYCState, VendorStatus
from vendors.serializers import (
    DocumentMetadataSerializer, KYCActionSerializer, KYCStatusSerializer, VendorProfileSerializer,
)


# Page Query Serializer
class PageQuerySerializer(KYCActionSerializer):
    page = serializers.IntegerField(min_value=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)


# Vendor Query Serializer
class VendorQuerySerializer(PageQuerySerializer):
    search = serializers.CharField(required=False, max_length=150)
    status = serializers.ChoiceField(choices=VendorStatus.choices, required=False)
    kyc_status = serializers.ChoiceField(choices=KYCState.choices, required=False)
    registered_from = serializers.DateField(required=False)
    registered_to = serializers.DateField(required=False)
    ordering = serializers.ChoiceField(
        choices=[sign + field for field in ("created_at", "store_name", "slug", "status")
                 for sign in ("", "-")], default="-created_at",
    )

    # Input Validation
    def validate(self, attrs: dict) -> dict:
        if "registered_from" in attrs and "registered_to" in attrs:
            if attrs["registered_from"] > attrs["registered_to"]:
                raise serializers.ValidationError("Invalid registration date range.")
        return attrs


# Admin Vendor Serializer
class AdminVendorSerializer(VendorProfileSerializer):
    kyc_status = serializers.CharField(allow_null=True)


# History Serializer
class HistorySerializer(serializers.Serializer):
    sequence = serializers.IntegerField()
    event = serializers.CharField()
    before = serializers.CharField(allow_null=True)
    after = serializers.CharField(allow_null=True)
    actor_id = serializers.IntegerField(allow_null=True)
    kyc_id = serializers.UUIDField(allow_null=True)
    subject_id = serializers.UUIDField(allow_null=True)
    reason = serializers.CharField(allow_null=True)
    created_at = serializers.DateTimeField()


# Review Status Serializer
class ReviewStatusSerializer(KYCStatusSerializer):
    reviewer_id = serializers.IntegerField(allow_null=True)
    valid_until = serializers.DateTimeField(allow_null=True)


# Admin Document Serializer
class AdminDocumentSerializer(DocumentMetadataSerializer):
    kyc_id = serializers.UUIDField()
    reviewed_by_id = serializers.IntegerField(allow_null=True)


# Decision Reason Serializer
class DecisionReasonSerializer(KYCActionSerializer):
    reason_code = serializers.RegexField(r"^[A-Z][A-Z0-9_]{0,63}$")


# Document Rejection Serializer
class DocumentRejectionSerializer(KYCActionSerializer):
    rejection_reason = serializers.RegexField(r"^[A-Za-z][A-Za-z0-9 _.,()-]{0,254}$")


# KYC Approval Serializer
class KYCApprovalSerializer(KYCActionSerializer):
    valid_until = serializers.DateTimeField(required=False)

    def validate_valid_until(self, value):
        if value <= timezone.now():
            raise serializers.ValidationError("Expiry must be in the future.")
        return value
