"""Explicit DRF serializers for Vendor Registration, Profile, Membership, and Agreements.

Security guarantees:
- Never uses ``fields = "__all__"``.
- All input serializers reject unknown or protected fields (e.g.
  ``commission_rate``, ``status``, ``vendor_id``, ``role``, ``owner``).
- Responses exclude PII (email, phone, password) and internal storage paths
  (``object_ref``).
"""

from __future__ import annotations

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from core.security import FileValidationPolicy
from core.security.blind_index import normalize_bank_account, normalize_pan
from core.security.exceptions import SecurityError
from vendors.models import DocumentKind, TaxPath
from vendors.security import normalize_enrolment_id, normalize_gstin, normalize_holder_name


from core.serializers import StrictDictInputSerializer


# Strict Input Serializer
class _StrictInputSerializer(StrictDictInputSerializer):
    """Compatibility alias for shared ``StrictDictInputSerializer``."""


# Vendor Registration Serializer
class VendorRegistrationSerializer(_StrictInputSerializer):
    store_name = serializers.CharField(max_length=150, allow_blank=False, trim_whitespace=True)
    slug = serializers.CharField(max_length=160, required=False, allow_blank=False, trim_whitespace=True)
    idempotency_key = serializers.UUIDField(required=False)


# Vendor Profile Serializer
class VendorProfileSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    store_name = serializers.CharField(read_only=True, allow_null=True)
    slug = serializers.CharField(read_only=True, allow_null=True)
    status = serializers.CharField(read_only=True)
    commission_rate = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


# Vendor Profile Update Serializer
class VendorProfileUpdateSerializer(_StrictInputSerializer):
    store_name = serializers.CharField(max_length=150, required=False, allow_blank=False, trim_whitespace=True)
    slug = serializers.CharField(max_length=160, required=False, allow_blank=False, trim_whitespace=True)

    # Input Validation
    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one editable field ('store_name' or 'slug').")
        return attrs


# Vendor Membership Serializer
class VendorMembershipSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    vendor_id = serializers.UUIDField(read_only=True)
    user_id = serializers.IntegerField(read_only=True)
    role = serializers.CharField(read_only=True)
    is_active = serializers.SerializerMethodField()
    revoked_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)

    def get_is_active(self, obj) -> bool:
        return obj.revoked_at is None


# Vendor Staff Create Serializer
class VendorStaffCreateSerializer(_StrictInputSerializer):
    user_id = serializers.IntegerField(min_value=1)


# Vendor Staff Revoke Serializer
class VendorStaffRevokeSerializer(_StrictInputSerializer):
    reason_code = serializers.RegexField(
        r"\A[A-Z][A-Z0-9_]{0,63}\Z",
        required=False,
        default="OWNER_REVOKED_STAFF",
        help_text="Controlled uppercase reason code.",
    )


# Seller Agreement Serializer
class SellerAgreementSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    version = serializers.CharField(read_only=True)
    digest = serializers.CharField(read_only=True)
    effective_at = serializers.DateTimeField(read_only=True)


# Seller Agreement Acceptance Serializer
class SellerAgreementAcceptanceSerializer(_StrictInputSerializer):
    agreement_id = serializers.UUIDField(required=False)
    agreement_version = serializers.CharField(max_length=32, required=False, allow_blank=False, trim_whitespace=True)


# Seller Agreement Acceptance Response Serializer
class SellerAgreementAcceptanceResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    agreement_id = serializers.UUIDField(read_only=True)
    agreement_version = serializers.CharField(source="agreement.version", read_only=True)
    accepted_at = serializers.DateTimeField(source="created_at", read_only=True)


# Seller Agreement Status Serializer
class SellerAgreementStatusSerializer(serializers.Serializer):
    accepted = serializers.BooleanField(read_only=True)
    current_agreement_id = serializers.UUIDField(read_only=True, allow_null=True)
    current_version = serializers.CharField(read_only=True, allow_null=True)


# Vendor Eligibility Serializer
class VendorEligibilitySerializer(serializers.Serializer):
    vendor_id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    eligible = serializers.BooleanField(read_only=True)
    checks = serializers.DictField(child=serializers.BooleanField(), read_only=True)
    missing_requirements = serializers.ListField(child=serializers.CharField(), read_only=True)
    return_warehouse_policy_enforced = serializers.BooleanField(read_only=True)


# Vendor Onboarding Progress Serializer
class VendorOnboardingProgressSerializer(serializers.Serializer):
    vendor_id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    completed_steps = serializers.IntegerField(read_only=True)
    total_steps = serializers.IntegerField(read_only=True)
    percent_complete = serializers.IntegerField(read_only=True)
    checks = serializers.DictField(child=serializers.BooleanField(), read_only=True)
    missing_requirements = serializers.ListField(child=serializers.CharField(), read_only=True)


# Vendor Registration Response Serializer
class VendorRegistrationResponseSerializer(serializers.Serializer):
    vendor = VendorProfileSerializer(read_only=True)
    membership = VendorMembershipSerializer(read_only=True)
    was_duplicate = serializers.BooleanField(read_only=True)


# KYC Action Serializer
class KYCActionSerializer(serializers.Serializer):
    # Never echo supplied values or field names.

    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data).difference(self.fields):
            raise serializers.ValidationError({"non_field_errors": ["Invalid request fields."]})
        if hasattr(data, "getlist") and any(len(data.getlist(k)) != 1 for k in data):
            raise serializers.ValidationError({"non_field_errors": ["Repeated fields are not allowed."]})
        return super().to_internal_value(data)


# KYC Draft Serializer
class KYCDraftSerializer(KYCActionSerializer):
    legal_name = serializers.CharField(max_length=200, required=False)
    trade_name = serializers.CharField(max_length=150, required=False)
    constitution = serializers.CharField(max_length=40, required=False)
    pan = serializers.CharField(max_length=10, required=False)
    tax_path = serializers.ChoiceField(choices=TaxPath.choices, required=False)
    tax_identifier = serializers.CharField(max_length=32, required=False)

    # Input Validation
    def validate(self, attrs: dict) -> dict:
        path = attrs.get("tax_path")
        identifier = attrs.get("tax_identifier")
        if bool(identifier) != (path in (TaxPath.GSTIN, TaxPath.ENROLMENT)):
            raise serializers.ValidationError("Provide a tax identifier only with GSTIN or ENROLMENT.")
        try:
            if "pan" in attrs:
                attrs["pan"] = normalize_pan(attrs["pan"])
            if identifier:
                normalize = normalize_gstin if path == TaxPath.GSTIN else normalize_enrolment_id
                attrs["tax_identifier"] = normalize(identifier)
        except SecurityError:
            raise serializers.ValidationError("Invalid identity format.") from None
        return attrs


# KYC Resubmit Serializer
class KYCResubmitSerializer(KYCDraftSerializer):
    legal_name = serializers.CharField(max_length=200)
    constitution = serializers.CharField(max_length=40)
    pan = serializers.CharField(max_length=10)
    tax_path = serializers.ChoiceField(choices=TaxPath.choices)


# KYC Status Serializer
class KYCStatusSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    revision = serializers.IntegerField()
    state = serializers.CharField()
    identity_check = serializers.CharField()
    submitted_at = serializers.DateTimeField(allow_null=True)


# KYC Mask Serializer
class KYCMaskSerializer(serializers.Serializer):
    legal_name_masked = serializers.CharField()
    pan_masked = serializers.CharField()
    tax_id_masked = serializers.CharField(allow_null=True)


# KYC Current Serializer
class KYCCurrentSerializer(KYCStatusSerializer):
    id = serializers.UUIDField(source="kyc_id")
    tax_path = serializers.CharField(allow_null=True)
    masked = KYCMaskSerializer(allow_null=True)


# Evidence File Field
@extend_schema_field({"type": "string", "format": "binary"})
class EvidenceFileField(serializers.FileField):
    """A write-only multipart file, never a download URL."""


# Document Replacement Serializer
class DocumentReplacementSerializer(KYCActionSerializer):
    file = EvidenceFileField(write_only=True)

    def validate_file(self, value):
        if value.size > FileValidationPolicy().max_bytes or not value.content_type:
            raise serializers.ValidationError("Invalid file size or content type.")
        return value


# Document Upload Serializer
class DocumentUploadSerializer(DocumentReplacementSerializer):
    kind = serializers.ChoiceField(choices=DocumentKind.choices)


# Document Metadata Serializer
class DocumentMetadataSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    kind = serializers.CharField()
    state = serializers.CharField()
    media_type = serializers.CharField()
    byte_size = serializers.IntegerField()
    reviewed_at = serializers.DateTimeField(allow_null=True)


# Bank Account Create Serializer
class BankAccountCreateSerializer(KYCActionSerializer):
    holder_name = serializers.CharField(write_only=True, max_length=150)
    ifsc = serializers.CharField(write_only=True, max_length=11)
    account_number = serializers.CharField(write_only=True, min_length=6, max_length=34)
    account_number_confirmation = serializers.CharField(write_only=True, min_length=6, max_length=34)

    def to_internal_value(self, data):
        # DRF CharField otherwise coerces JSON numbers and loses leading zeros.
        if isinstance(data, dict) and any(not isinstance(value, str) for value in data.values()):
            raise serializers.ValidationError({"non_field_errors": ["Expected strings."]})
        return super().to_internal_value(data)

    # Input Validation
    def validate(self, attrs: dict) -> dict:
        if not attrs:
            raise serializers.ValidationError("Supply bank account details.")
        try:
            if "holder_name" in attrs:
                attrs["holder_name"] = normalize_holder_name(attrs["holder_name"])
            identity = {"account_number", "account_number_confirmation", "ifsc"}
            if identity.intersection(attrs):
                if not identity.issubset(attrs) or attrs.pop("account_number_confirmation") != attrs["account_number"]:
                    raise serializers.ValidationError("Provide IFSC and matching account numbers.")
                attrs["routing_code"], attrs["account_number"] = normalize_bank_account(
                    attrs.pop("ifsc"), attrs["account_number"],
                )
        except SecurityError:
            raise serializers.ValidationError("Invalid bank details.") from None
        return attrs


# Bank Account Update Serializer
class BankAccountUpdateSerializer(BankAccountCreateSerializer):
    def get_fields(self) -> dict:
        fields = super().get_fields()
        for field in fields.values():
            field.required = False
        return fields


# Bank Verification Request Serializer
class BankVerificationRequestSerializer(KYCActionSerializer):
    """Only an empty JSON object is accepted."""


# Bank Status Serializer
class BankStatusSerializer(serializers.Serializer):
    state = serializers.CharField()
    checked_at = serializers.DateTimeField(allow_null=True)


# Bank Mask Serializer
class BankMaskSerializer(serializers.Serializer):
    holder_masked = serializers.CharField()
    account_number_masked = serializers.CharField()
    ifsc_masked = serializers.CharField()


# Masked Bank Account Serializer
class MaskedBankAccountSerializer(BankStatusSerializer):
    masked = BankMaskSerializer()
