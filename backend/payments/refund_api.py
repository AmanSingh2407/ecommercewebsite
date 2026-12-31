"""Refund transport and explicit customer-safe projections."""
from decimal import Decimal

from django.shortcuts import get_object_or_404
from rest_framework import serializers as s
from rest_framework.response import Response

from . import refunds
from .api import FinancialAPI, OID, PID, contract, validated
from .models import Refund
from .serializers import Empty, Identifier, PageQuery, RetryInput


# Refund Input
class RefundInput(RetryInput):
    payment_id = s.UUIDField()
    attempt_id = s.UUIDField(required=False)
    amount = s.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal("0.01"))
    currency = s.ChoiceField(choices=["INR"])
    reason_code = s.ChoiceField(choices=list(refunds.REASONS))
    source_reference = Identifier(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]*\Z", max_length=100)


# Refund Review
class RefundReview(Empty):
    gateway_refund_id = Identifier(r"^rfnd_[A-Za-z0-9]{1,90}\Z", required=False)


# Refund Query
class RefundQuery(PageQuery):
    order_id = s.UUIDField(required=False)
    status = s.ChoiceField(choices=Refund.Status.choices, required=False)
    ordering = s.ChoiceField(choices=["created_at", "-created_at", "amount", "-amount"],
                             default="-created_at")


# Admin Refund Query
class AdminRefundQuery(RefundQuery):
    reconciliation_required = s.BooleanField(required=False)
    payment_id = s.UUIDField(required=False)


# Refund Summary
class RefundSummary(s.ModelSerializer):
    order_id = s.UUIDField(source="payment.order_id")
    reason = s.SerializerMethodField()

    def get_reason(self, obj) -> str:
        return refunds.REASONS.get(obj.reason_code, "Refund")

    class Meta:
        model = Refund
        fields = ("id", "order_id", "amount", "currency", "status", "reason",
                  "created_at", "processed_at")


# Admin Refund
class AdminRefund(RefundSummary):
    class Meta(RefundSummary.Meta):
        fields = RefundSummary.Meta.fields + (
            "payment_id", "attempt_id", "refund_number", "reason_code", "source_reference",
            "requested_by_id", "approved_by_id", "approved_at", "gateway_refund_id",
            "failed_at", "reconciliation_required")


SAMPLE = dict(payment_id=PID, amount="10.00", currency="INR", reason_code="ADJUSTMENT",
              source_reference="case-001", idempotency_key="refund-001")
RESULT = dict(id="33333333-3333-4333-8333-333333333333", order_id=OID,
              amount="10.00", currency="INR", status="REQUESTED", reason="Payment adjustment",
              created_at="2026-12-01T00:00:00Z", processed_at=None)


# Customer Refunds
class CustomerRefunds(FinancialAPI):
    queryset = Refund.objects.none()
    serializer_class = RefundSummary
    query = RefundQuery

    # List Endpoint
    @contract("refund_history", RefundSummary, RESULT, query=RefundQuery)
    def list(self, request):
        params = validated(self.query, request.query_params.dict())
        rows = refunds.visible(request.user, admin=self.admin)
        for key, field in (("status", "status"), ("order_id", "payment__order_id"),
                           ("search", "payment__order__order_number__icontains"),
                           ("payment_id", "payment_id"), ("reconciliation_required", "reconciliation_required")):
            if key in params:
                rows = rows.filter(**{field: params[key]})
        page = self.paginate_queryset(rows.order_by(params["ordering"], "pk"))
        return self.get_paginated_response(self.serializer_class(page, many=True).data)

    # Detail Endpoint
    @contract("refund_detail", RefundSummary, RESULT)
    def retrieve(self, request, id):
        row = get_object_or_404(refunds.visible(request.user, admin=self.admin), pk=id)
        return Response(self.serializer_class(row).data)


# Admin Refunds
class AdminRefunds(CustomerRefunds):
    admin = True
    serializer_class = AdminRefund
    query = AdminRefundQuery

    # List Endpoint
    @contract("admin_refunds", AdminRefund, RESULT, "refund.view", query=AdminRefundQuery)
    def list(self, request):
        return super().list(request)

    # Detail Endpoint
    @contract("admin_refund", AdminRefund, RESULT, "refund.view")
    def retrieve(self, request, id):
        return super().retrieve(request, id)

    @contract("refund_request", RefundSummary, RESULT, "refund.request", RefundInput, SAMPLE,
              note="Reuse the same key and payload for replay. Omit attempt_id for accepted settlement.")
    # Create Operation
    def create(self, request):
        row = refunds.request_refund(actor=request.user, **validated(RefundInput, request.data))
        return Response(RefundSummary(row).data)

    def perform_action(self, request, id):
        data = validated(RefundReview if self.action == "reconcile" else Empty, request.data)
        get_object_or_404(Refund.objects.only("id"), pk=id)
        if self.action in ("approve", "reject", "cancel"):
            row = refunds.decide(actor=request.user, refund_id=id, action=self.action)
        elif self.action == "execute":
            row = refunds.execute(actor=request.user, refund_id=id)
        else:
            row = refunds.reconcile(actor=request.user, refund_id=id, **data)
        return Response(RefundSummary(row).data)

    @contract("refund_approve", RefundSummary, dict(RESULT, status="APPROVED"), "refund.approve",
              Empty, {}, note="Independent approver required.")
    def approve(self, request, id):
        return self.perform_action(request, id)

    @contract("refund_reject", RefundSummary, dict(RESULT, status="REJECTED"), "refund.reject",
              Empty, {}, note="Requested only.")
    def reject(self, request, id):
        return self.perform_action(request, id)

    @contract("refund_cancel", RefundSummary, dict(RESULT, status="CANCELLED"), "refund.reject",
              Empty, {}, note="Before execution only.")
    def cancel(self, request, id):
        return self.perform_action(request, id)

    @contract("refund_execute", RefundSummary, dict(RESULT, status="PENDING"), "refund.execute",
              Empty, {}, note="Test only. Never retry uncertain creation.")
    def execute(self, request, id):
        return self.perform_action(request, id)

    @contract("refund_reconcile", RefundSummary, dict(RESULT, status="PROCESSED",
              processed_at="2026-12-02T00:00:00Z"), "refund.reconcile",
              RefundReview, {}, note="Read provider evidence only. Supply the ID for unknown creation.")
    def reconcile(self, request, id):
        return self.perform_action(request, id)
