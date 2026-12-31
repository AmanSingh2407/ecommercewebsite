"""Strict serializers for Contact Us & Admin Inquiry Management APIs (FE-1D)."""

from __future__ import annotations

from rest_framework import serializers

from content.contact_services import ALLOWED_ORDERINGS
from content.models import ContactMessageStatus, ContactNotificationStatus
from core.serializers import StrictDictInputSerializer


# Contact Submission Input Serializer
class ContactSubmissionInputSerializer(StrictDictInputSerializer):
    full_name = serializers.CharField(min_length=2, max_length=150, trim_whitespace=False)
    email = serializers.CharField(max_length=254, trim_whitespace=False)
    phone = serializers.CharField(
        max_length=20, required=False, allow_blank=True, default="", trim_whitespace=False,
    )
    subject = serializers.CharField(min_length=3, max_length=180, trim_whitespace=False)
    message = serializers.CharField(min_length=10, max_length=5000, trim_whitespace=False)
    website = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default="",
        help_text="Optional anti-spam honeypot field. Must remain empty.",
    )


# Contact Submission Response Serializer
class ContactSubmissionResponseSerializer(serializers.Serializer):
    reference_code = serializers.CharField(read_only=True)
    status = serializers.ChoiceField(choices=ContactMessageStatus.choices, read_only=True)
    submitted_at = serializers.DateTimeField(read_only=True)
    notification_queued = serializers.BooleanField(read_only=True)
    message = serializers.CharField(read_only=True)


# Admin Contact List Query Serializer
class AdminContactListQuerySerializer(StrictDictInputSerializer):
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)
    search = serializers.CharField(max_length=100, required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=ContactMessageStatus.choices, required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    ordering = serializers.ChoiceField(
        choices=sorted(ALLOWED_ORDERINGS), required=False, default="-created_at",
    )

    # Input Validation
    def validate(self, attrs):
        d_from = attrs.get("date_from")
        d_to = attrs.get("date_to")
        if d_from and d_to and d_from > d_to:
            raise serializers.ValidationError({"date_from": "date_from must be on or before date_to."})
        return attrs


# Admin Contact Stats Query Serializer
class AdminContactStatsQuerySerializer(StrictDictInputSerializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)

    # Input Validation
    def validate(self, attrs):
        d_from = attrs.get("date_from")
        d_to = attrs.get("date_to")
        if d_from and d_to and d_from > d_to:
            raise serializers.ValidationError({"date_from": "date_from must be on or before date_to."})
        return attrs


# Admin Contact Status Update Input Serializer
class AdminContactStatusUpdateInputSerializer(StrictDictInputSerializer):
    status = serializers.ChoiceField(choices=ContactMessageStatus.choices)
    note = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default="", trim_whitespace=False,
    )


# Admin Contact History Serializer
class AdminContactHistorySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    previous_status = serializers.ChoiceField(
        choices=ContactMessageStatus.choices, read_only=True, allow_null=True,
    )
    new_status = serializers.ChoiceField(choices=ContactMessageStatus.choices, read_only=True)
    actor_id = serializers.IntegerField(read_only=True, allow_null=True)
    note = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


# Admin Contact Summary Serializer
class AdminContactSummarySerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    reference_code = serializers.CharField(read_only=True)
    full_name = serializers.CharField(read_only=True)
    email = serializers.EmailField(read_only=True)
    phone = serializers.CharField(read_only=True)
    subject = serializers.CharField(read_only=True)
    status = serializers.ChoiceField(choices=ContactMessageStatus.choices, read_only=True)
    notification_status = serializers.ChoiceField(choices=ContactNotificationStatus.choices, read_only=True)
    is_authenticated_submission = serializers.BooleanField(read_only=True)
    last_handled_by_id = serializers.IntegerField(read_only=True, allow_null=True)
    resolved_at = serializers.DateTimeField(read_only=True, allow_null=True)
    closed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


# Admin Contact Detail Serializer
class AdminContactDetailSerializer(AdminContactSummarySerializer):
    message = serializers.CharField(read_only=True)
    admin_note = serializers.CharField(read_only=True)
    submitted_by_id = serializers.IntegerField(read_only=True, allow_null=True)
    status_history = AdminContactHistorySerializer(many=True, read_only=True)


# Admin Contact Page Serializer
class AdminContactPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    results = AdminContactSummarySerializer(many=True, read_only=True)


# Admin Contact Period Count Serializer
class AdminContactPeriodCountSerializer(serializers.Serializer):
    date_from = serializers.DateField(read_only=True)
    date_to = serializers.DateField(read_only=True)
    count = serializers.IntegerField(read_only=True)


# Admin Contact Stats Serializer
class AdminContactStatsSerializer(serializers.Serializer):
    total_messages = serializers.IntegerField(read_only=True)
    new_messages = serializers.IntegerField(read_only=True)
    in_progress_messages = serializers.IntegerField(read_only=True)
    resolved_messages = serializers.IntegerField(read_only=True)
    closed_messages = serializers.IntegerField(read_only=True)
    period_submissions = AdminContactPeriodCountSerializer(read_only=True)


# Contact Error Serializer
class ContactErrorSerializer(serializers.Serializer):
    error_code = serializers.CharField(read_only=True)
    detail = serializers.CharField(read_only=True)
