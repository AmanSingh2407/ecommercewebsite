"""Strict input/output serializers for Admin Customer Management APIs (FE-1B)."""

from __future__ import annotations

from rest_framework import serializers

from accounts.models import User
from core.serializers import StrictDictInputSerializer
from customers.admin_services import ALLOWED_ORDERINGS


# Admin Customer List Query Serializer
class AdminCustomerListQuerySerializer(StrictDictInputSerializer):
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)
    search = serializers.CharField(max_length=100, required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=User.AccountStatus.choices, required=False)
    registered_from = serializers.DateField(required=False)
    registered_to = serializers.DateField(required=False)
    ordering = serializers.ChoiceField(
        choices=sorted(ALLOWED_ORDERINGS),
        required=False,
        default="-created_at",
    )

    # Input Validation
    def validate(self, attrs):
        date_from = attrs.get("registered_from")
        date_to = attrs.get("registered_to")
        if date_from and date_to and date_from > date_to:
            raise serializers.ValidationError(
                {"registered_from": "registered_from must be on or before registered_to."}
            )
        return attrs


# Admin Customer Stats Query Serializer
class AdminCustomerStatsQuerySerializer(StrictDictInputSerializer):
    registered_from = serializers.DateField(required=False)
    registered_to = serializers.DateField(required=False)

    # Input Validation
    def validate(self, attrs):
        date_from = attrs.get("registered_from")
        date_to = attrs.get("registered_to")
        if date_from and date_to and date_from > date_to:
            raise serializers.ValidationError(
                {"registered_from": "registered_from must be on or before registered_to."}
            )
        return attrs


# Admin Customer Block Input Serializer
class AdminCustomerBlockInputSerializer(StrictDictInputSerializer):
    reason = serializers.CharField(min_length=5, max_length=500, trim_whitespace=True)


# Admin Customer Unblock Input Serializer
class AdminCustomerUnblockInputSerializer(StrictDictInputSerializer):
    reason = serializers.CharField(
        max_length=500,
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=True,
    )


# Admin Customer Summary Serializer
class AdminCustomerSummarySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    full_name = serializers.CharField()
    email = serializers.EmailField()
    phone = serializers.CharField()
    status = serializers.ChoiceField(choices=User.AccountStatus.choices)
    email_verified = serializers.BooleanField()
    phone_verified = serializers.BooleanField()
    is_active = serializers.BooleanField()
    order_count = serializers.IntegerField()
    last_login = serializers.DateTimeField(allow_null=True)
    registered_at = serializers.DateTimeField()


# Admin Customer Page Serializer
class AdminCustomerPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    results = AdminCustomerSummarySerializer(many=True)


# Admin Customer Financial Aggregate Serializer
class AdminCustomerFinancialAggregateSerializer(serializers.Serializer):
    currency = serializers.CharField()
    order_count = serializers.IntegerField()
    captured_payment_total = serializers.CharField()
    refunded_total = serializers.CharField()
    net_paid_total = serializers.CharField()


# Admin Customer Recent Order Serializer
class AdminCustomerRecentOrderSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    order_number = serializers.CharField()
    order_scope = serializers.CharField()
    status = serializers.CharField()
    payment_status = serializers.CharField()
    payment_method = serializers.CharField()
    currency = serializers.CharField()
    grand_total = serializers.CharField()
    placed_at = serializers.DateTimeField()


# Admin Customer Last Action Serializer
class AdminCustomerLastActionSerializer(serializers.Serializer):
    action = serializers.CharField()
    previous_status = serializers.CharField()
    new_status = serializers.CharField()
    reason = serializers.CharField()
    actor_id = serializers.IntegerField(allow_null=True)
    acted_at = serializers.DateTimeField()


# Admin Customer Detail Serializer
class AdminCustomerDetailSerializer(AdminCustomerSummarySerializer):
    order_summary = serializers.DictField(child=serializers.IntegerField())
    financial_aggregates = AdminCustomerFinancialAggregateSerializer(many=True)
    recent_orders = AdminCustomerRecentOrderSerializer(many=True)
    last_status_action = AdminCustomerLastActionSerializer(allow_null=True)
    updated_at = serializers.DateTimeField()


# Admin Customer Block Response Serializer
class AdminCustomerBlockResponseSerializer(AdminCustomerDetailSerializer):
    revoked_tokens = serializers.IntegerField()


# Admin Customer New Registrations Serializer
class AdminCustomerNewRegistrationsSerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    count = serializers.IntegerField()


# Admin Customer Stats Serializer
class AdminCustomerStatsSerializer(serializers.Serializer):
    total_customers = serializers.IntegerField()
    active_customers = serializers.IntegerField()
    inactive_customers = serializers.IntegerField()
    blocked_customers = serializers.IntegerField()
    suspended_customers = serializers.IntegerField()
    deleted_customers = serializers.IntegerField()
    new_registrations = AdminCustomerNewRegistrationsSerializer()


# Admin Customer Error Serializer
class AdminCustomerErrorSerializer(serializers.Serializer):
    error_code = serializers.CharField()
    detail = serializers.CharField()
