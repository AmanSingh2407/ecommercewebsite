"""JWT payment transport. Financial mutations belong to the domain services."""
from django.db import DatabaseError
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiExample, extend_schema
from rest_framework import exceptions, permissions, viewsets
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from accounts.authentication import AccountJWTAuthentication
from cart.permissions import IsActiveCustomer
from . import access, gateway_orders, serializers as s, services, settlement, webhooks
from .gateways.exceptions import GatewayError
from .models import Payment, PaymentWebhookEvent

PID = "11111111-1111-4111-8111-111111111111"
OID = "22222222-2222-4222-8222-222222222222"
KEY = {"idempotency_key": "checkout-001"}
CONFIG = dict(payment_id=PID, order_id=OID, amount_minor=10000, currency="INR",
              gateway="razorpay", gateway_order_id="order_Example", key_id="<public key ID>",
              status="PENDING", expires_at="2027-01-01T10:00:00Z")
SUMMARY = dict(id=PID, order_id=OID, method="ONLINE", amount="100.00", currency="INR",
               status="PENDING", order_payment_status="PENDING", retry_eligible=False, attempts=[])
EVENT = dict(id=PID, event_type="payment.captured", status="RETRY_PENDING")
COLLECTION = dict(id=PID, collected_amount="100.00", currency="INR", status="RECORDED")
REVIEW = dict(payment_id=PID, status="PENDING", reconciliation_required=True)


# Contract
def contract(name, output, example, permission="", body=None, sample=None, query=None, note=""):
    examples = [OpenApiExample("Response excerpt", value=example, response_only=True)]
    if sample is not None:
        examples.append(OpenApiExample("Request", value=sample, request_only=True))
    codes = (permission,) if isinstance(permission, str) and permission else tuple(permission)
    required = ("Staff JWT with " + " and ".join("payments." + code for code in codes)
                if codes else "Active customer JWT, own records only")
    decorate = extend_schema(
        operation_id="payments_" + name, tags=["Admin payments" if permission else "Customer payments"],
        description=required + ". " + note, request=body, parameters=[query] if query else [],
        responses={200: output(many=True) if query else output,
                   **{code: s.PaymentAPIError for code in (400, 401, 403, 404, 409, 429, 503)}},
        examples=examples)

    def apply(method):
        method.permission_codes = codes
        return decorate(method)
    return apply


# Pages
class Pages(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


# Validated
def validated(serializer, data):
    obj = serializer(data=data)
    obj.is_valid(raise_exception=True)
    return obj.validated_data


# Financial API
class FinancialAPI(viewsets.GenericViewSet):
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [permissions.IsAuthenticated, IsActiveCustomer]
    parser_classes = [JSONParser]
    pagination_class = Pages
    queryset = Payment.objects.none()
    serializer_class = s.PaymentSummary
    lookup_url_kwarg = "id"
    admin = False

    def get_throttles(self):
        self.throttle_scope = "payments_admin" if self.admin else {
            "verify": "payments_verify", "initiate": "payments_start", "retry": "payments_start"
        }.get(self.action, "payments_read")
        return [ScopedRateThrottle()]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if self.admin:
            codes = getattr(getattr(self, self.action or "", None), "permission_codes", ())
            if not codes:
                raise exceptions.PermissionDenied()
            for permission in codes:
                settlement._staff(request.user, permission)
        if (self.action != "list" and request.query_params) or any(
                len(values) != 1 for _, values in request.query_params.lists()):
            raise exceptions.ValidationError()

    def finalize_response(self, *args, **kwargs):
        response = super().finalize_response(*args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def handle_exception(self, exc):
        if isinstance(exc, services.PaymentError):
            code = exc.code
            status = {"invalid_signature": 400, "invalid_identifier": 400, "forbidden": 403,
                      "independent_verifier_required": 403, "collection_missing": 404,
                      "payment_unavailable": 503}.get(code, 409)
        elif isinstance(exc, (GatewayError, DatabaseError)):
            status = 403 if getattr(exc, "code", None) in ("online_disabled", "refund_disabled") else 503
            code = exc.code if status == 403 else "payment_unavailable"
        else:
            response = super().handle_exception(exc)
            response.data = dict(error_code=exceptions_code(response.status_code),
                                 detail="Payment request rejected.")
            return response
        return Response(dict(error_code=code, detail="Payment operation unavailable."), status=status)

    def page(self, rows, query, output, *, events=False):
        params = validated(query, self.request.query_params.dict())
        page = self.paginate_queryset(access.filtered(rows, params, events=events))
        return self.get_paginated_response(output(page, many=True).data)


# Exceptions Code
def exceptions_code(status):
    return {400: "invalid_request", 401: "authentication_required", 403: "forbidden",
            404: "not_found", 429: "rate_limited"}.get(status, "request_rejected")


# Customer
class Customer(FinancialAPI):
    # List Endpoint
    @contract("history", s.PaymentSummary, SUMMARY, query=s.PaymentQuery)
    def list(self, request):
        return self.page(access.payments_for(request.user), s.PaymentQuery, s.PaymentSummary)

    # Detail Endpoint
    @contract("detail", s.PaymentSummary, SUMMARY)
    def retrieve(self, request, id):
        row = get_object_or_404(access.payments_for(request.user), pk=id)
        return Response(s.PaymentSummary(row).data)

    def start(self, request, retry, key, **lookup):
        row = get_object_or_404(Payment, order__customer=request.user, order__order_scope="LEGACY", **lookup)
        result = gateway_orders.checkout_configuration(
            order=row.order_id, actor=request.user, retry=retry,
            idempotency_key=key)
        return Response(s.CheckoutConfiguration(result).data)

    @contract("initiate", s.CheckoutConfiguration, CONFIG, body=s.InitiateInput,
              sample=dict(KEY, order_id=OID), note="Reuse the same key for the same initiation.")
    def initiate(self, request):
        inputs = validated(s.InitiateInput, request.data)
        return self.start(request, False, inputs["idempotency_key"], order_id=inputs["order_id"])

    @contract("retry", s.CheckoutConfiguration, CONFIG, body=s.RetryInput, sample=KEY,
              note="Use a stable retry key. Only a verified unpaid order with failed attempts can reopen.")
    def retry(self, request, id):
        inputs = validated(s.RetryInput, request.data)
        return self.start(request, True, inputs["idempotency_key"], pk=id)

    @contract("verify", s.PaymentSummary, SUMMARY, body=s.VerifyInput,
              sample=dict(razorpay_order_id="order_Example", razorpay_payment_id="pay_Example",
                          razorpay_signature="<checkout signature>"),
              note="Check returned order_payment_status. An accepted callback can still be pending.")
    def verify(self, request, id):
        row = get_object_or_404(Payment, pk=id, order__customer=request.user, order__order_scope="LEGACY")
        data = validated(s.VerifyInput, request.data)
        settlement.verify_payment(order=row.order_id, actor=request.user,
                                  reported_order_id=data["razorpay_order_id"],
                                  payment_id=data["razorpay_payment_id"], signature=data["razorpay_signature"])
        return self.retrieve(request, id)


# Admin
class Admin(FinancialAPI):
    admin = True

    # List Endpoint
    @contract("admin_list", s.AdminPaymentSummary, SUMMARY, "payment.view", query=s.AdminPaymentQuery)
    def list(self, request):
        return self.page(access.payments_for(request.user, admin=True), s.AdminPaymentQuery, s.AdminPaymentSummary)

    # Detail Endpoint
    @contract("admin_detail", s.AdminPaymentDetail, SUMMARY, ("payment.view", "transaction.view"))
    def retrieve(self, request, id):
        row = get_object_or_404(access.payments_for(request.user, admin=True, detail=True), pk=id)
        return Response(s.AdminPaymentDetail(row).data)

    @contract("reconcile", s.ReviewResult, REVIEW, "transaction.reconcile", s.ReconcileInput,
              {"gateway_payment_id": "pay_Example"}, note="For COD send an empty object.")
    def reconcile(self, request, id):
        result = access.review(payment=get_object_or_404(Payment, pk=id), actor=request.user,
                               **validated(s.ReconcileInput, request.data))
        return Response(s.ReviewResult(result).data)

    @contract("recover", s.ReviewResult, REVIEW, "transaction.reconcile", s.RecoverInput,
              {"gateway_order_id": "order_Example"})
    def recover(self, request, id):
        result = access.review(payment=get_object_or_404(Payment, pk=id), actor=request.user,
                               recover=True, **validated(s.RecoverInput, request.data))
        return Response(s.ReviewResult(result).data)

    @contract("cod", s.CollectionDetail, COLLECTION, "cod.view")
    def cod(self, request, id):
        result = services.get_cod_collection(order=get_object_or_404(Payment, pk=id).order_id, actor=request.user)
        return Response(s.CollectionDetail(result).data)

    def collection(self, id, operation, serializer):
        payment = get_object_or_404(Payment, pk=id)
        result = operation(order=payment.order_id, actor=self.request.user,
                           **validated(serializer, self.request.data))
        if operation is services.record_cod_collection:
            result, _ = result
        return Response(s.CollectionSummary(result).data)

    @contract("cod_record", s.CollectionSummary, COLLECTION, "cod.record", s.RecordInput,
              dict(KEY, collected_amount="100.00", currency="INR", collector_type="STAFF", collection_method="CASH"),
              note="Use one stable key per observation. Recording does not settle the order.")
    def record(self, request, id):
        return self.collection(id, services.record_cod_collection, s.RecordInput)

    @contract("cod_verify", s.CollectionSummary, dict(COLLECTION, status="VERIFIED"), "cod.verify",
              note="Requires an independent verifier. No body.")
    def verify(self, request, id):
        return self.collection(id, services.verify_cod_collection, s.Empty)

    @contract("cod_reconcile", s.CollectionSummary, dict(COLLECTION, status="RECONCILED"),
              "cod.reconcile", s.RemittanceInput, {"remittance_reference": "remit-01"})
    def remit(self, request, id):
        return self.collection(id, services.reconcile_cod_collection, s.RemittanceInput)

    @contract("cod_dispute", s.CollectionSummary, dict(COLLECTION, status="DISPUTED"),
              "cod.reconcile", s.ReasonInput, {"reason": "AMOUNT_MISMATCH"})
    def dispute(self, request, id):
        return self.collection(id, services.dispute_cod_collection, s.ReasonInput)

    @contract("cod_reject", s.CollectionSummary, dict(COLLECTION, status="REJECTED"),
              "cod.verify", s.ReasonInput, {"reason": "INVALID_REFERENCE"})
    def reject(self, request, id):
        return self.collection(id, services.reject_cod_collection, s.ReasonInput)


# Events
class Events(FinancialAPI):
    admin = True
    queryset = PaymentWebhookEvent.objects.none()

    # List Endpoint
    @contract("events", s.EventSummary, EVENT, "webhook.view", query=s.WebhookQuery)
    def list(self, request):
        return self.page(access.events_for(request.user), s.WebhookQuery, s.EventSummary, events=True)

    # Detail Endpoint
    @contract("event", s.EventDetail, EVENT, "webhook.view")
    def retrieve(self, request, id):
        return Response(s.EventDetail(get_object_or_404(access.events_for(request.user), pk=id)).data)

    @contract("event_retry", s.RetryResult, dict(id=PID, status="RETRY_PENDING"), "webhook.retry",
              note="Requeue a supported dead letter or deferred refund event. No body.")
    def retry(self, request, id):
        validated(s.Empty, request.data)
        row = get_object_or_404(PaymentWebhookEvent, pk=id, gateway="razorpay", gateway_mode="TEST")
        webhooks.requeue_event(actor=request.user, event_id=row.pk)
        row.refresh_from_db()
        return Response(s.RetryResult(row).data)
