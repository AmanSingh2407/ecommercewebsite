"""Small APIView adapter for explicitly registered, service-backed return operations."""
from dataclasses import dataclass
from typing import Callable

from django.conf import settings
from django.core.exceptions import RequestDataTooBig
from django.db import DatabaseError
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.authentication import AccountJWTAuthentication
from . import return_access as access, return_serializers as s
from .return_permissions import ReturnAccess


# Operation
@dataclass(frozen=True)
class Operation:
    name: str
    service: Callable
    output: type | None
    permission: str = access.VIEW
    query: type = s.Strict
    body: type = s.Strict
    tag: str = ""

    @property
    def paged(self):
        return issubclass(self.query, s.Page)


ERRORS = {
    400: ("invalid_input", "Invalid request."),
    401: ("authentication_required", "Authentication required."),
    403: ("access_denied", "Access denied."),
    404: ("not_found", "Resource unavailable."),
    409: ("return_conflict", "Return operation conflicts with the current state."),
    429: ("throttled", "Too many requests."),
    503: ("service_unavailable", "Required service unavailable."),
}
DOMAIN_STATUS = {
    code: status for status, codes in {
        400: ("invalid_identifier", "invalid_text", "invalid_items", "duplicate_item", "invalid_quantity",
              "invalid_idempotency_key", "invalid_reason", "invalid_dates", "invalid_decision", "invalid_status",
              "invalid_schedule", "invalid_disposition", "invalid_category", "invalid_item", "invalid_return_data",
              "invalid_evidence", "evidence_not_clean"),
        401: ("authentication_required",),
        403: ("inactive_customer", "access_denied", "owner_required"),
        404: ("not_found", "marketplace_returns_disabled"),
        503: ("policy_unavailable", "evidence_unavailable", "evidence_scanner_unavailable",
              "evidence_requires_autocommit"),
    }.items() for code in codes
}


# Evidence Renderer
class EvidenceRenderer(JSONRenderer):
    # Successful files use HttpResponse. Errors use JSON even for image-only Accept.
    media_type = "image/*"
    format = "image"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        renderer_context["response"]["Content-Type"] = "application/json"
        return super().render(data, accepted_media_type, renderer_context)


# Return API
class ReturnAPIView(APIView):
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsAuthenticated, ReturnAccess]
    throttle_classes = [*APIView.throttle_classes, ScopedRateThrottle]
    parser_classes = [JSONParser]

    @property
    def operation(self):
        return self.operations.get(self.request.method.lower()) or next(iter(self.operations.values()))

    def get_throttles(self):
        write = self.request.method == "POST"
        if self.operation.tag == "Return Evidence":
            self.throttle_scope = "marketplace_return_evidence"
        elif self.operation.permission == access.INSPECT:
            self.throttle_scope = "admin_return_inspection"
        elif self.mode == "vendor":
            self.throttle_scope = "vendor_returns_read"
        else:
            prefix = "admin" if self.mode == "admin" else "marketplace"
            self.throttle_scope = prefix + ("_returns_write" if write else "_returns_read")
        return super().get_throttles()

    def finalize_response(self, *args, **kwargs):
        response = super().finalize_response(*args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def handle_exception(self, exc):
        if isinstance(exc, access.ReturnError):
            code = exc.code
            status = DOMAIN_STATUS.get(code, 409)
            response = Response(status=status)
        elif isinstance(exc, (DatabaseError, RequestDataTooBig)):
            status = 503 if isinstance(exc, DatabaseError) else 400
            response = Response(status=status)
            code = ERRORS[status][0]
        else:
            response = super().handle_exception(exc)
            status = response.status_code
            code = ERRORS.get(status, ("request_error",))[0]
        response.data = {"error_code": code, "detail": ERRORS.get(status, ("", "Request rejected."))[1]}
        return response

    def execute(self, request, **path):
        op = self.operation
        params = op.query(data=request.query_params)
        params.is_valid(raise_exception=True)
        args = dict(params.validated_data)
        if op.paged:
            page, size = args.pop("page"), args.pop("page_size")
        if "return_id" in path:
            path["request_id"] = path.pop("return_id")
        args.update(path)
        evidence = op.tag == "Return Evidence"
        args["user" if self.mode == "customer" and not evidence else "actor"] = request.user
        if request.method == "POST":
            body = op.body(data=request.data, context={"mode": self.mode})
            body.is_valid(raise_exception=True)
            args.update(body.validated_data)
            if op.body is s.ReturnCreate:
                key = request.headers.get("Idempotency-Key", "").strip()
                access.require(0 < len(key) <= 128 and "," not in key and key.isprintable(),
                               "invalid_idempotency_key")
                args["idempotency_key"] = key
            if op.body is s.EvidenceUpload:
                upload = args.pop("file")
                args.update(data=upload.read(settings.PRIVATE_UPLOAD_MAX_BYTES + 1),
                            filename=upload.name, media_type=upload.content_type)
        elif evidence:
            args["admin_mode"] = self.mode == "admin"

        result = op.service(**args)
        if op.output is None:
            mime = result["media_type"]
            extension = {"image/png": "png", "image/jpeg": "jpg"}[mime]
            response = HttpResponse(result["data"], content_type=mime)
            response["Content-Disposition"] = f'attachment; filename="evidence-{result["id"]}.{extension}"'
            response["X-Content-Type-Options"] = "nosniff"
            return response
        if op.paged:
            count = len(result) if isinstance(result, list) else result.count()
            offset = (page - 1) * size
            rows = op.output(result[offset:offset + size], many=True).data
            return Response(dict(count=count, page=page, page_size=size, results=rows))
        return Response(op.output(result).data)


TAGS = {"customer": "Marketplace Customer Returns", "vendor": "Vendor Returns", "admin": "Administrative Returns"}


# Method
def _method(mode, method, op):
    def handler(self, request, **kwargs):
        return self.execute(request, **kwargs)

    description = {
        "customer": "Active customer, own orders only. Requires MARKETPLACE_RETURNS_ENABLED.",
        "vendor": "Active seller OWNER with orders.return.view. Requires MARKETPLACE_RETURNS_ENABLED.",
        "admin": f"Active non-superuser without vendor membership. Requires {op.permission}.",
    }[mode]
    parameters = [op.query] if op.query is not s.Strict else []
    examples = []
    if op.body is s.ReturnCreate:
        parameters.append(OpenApiParameter("Idempotency-Key", OpenApiTypes.STR, OpenApiParameter.HEADER,
                                          required=True, description="Customer-scoped key, 1 to 128 characters."))
        examples.append(OpenApiExample("Partial return", request_only=True, value={
            "suborder_id": "00000000-0000-4000-8000-000000000001",
            "reason_id": "00000000-0000-4000-8000-000000000002",
            "items": [{"order_item_id": "00000000-0000-4000-8000-000000000003", "quantity": 1}]}))
    if op.body is s.ReturnApproval:
        description += " Include every return item. Zero declines a line. At least one unit must be approved."
        examples.append(OpenApiExample("Partial approval", request_only=True, value={"quantities": [
            {"item_id": "00000000-0000-4000-8000-000000000004", "approved_quantity": 1}]}))
    if op.tag == "Reverse Logistics" and method == "post":
        description += " Manual operational record only. No carrier API or verified carrier assertion."
    if op.body is s.RestockInput:
        description += " Also requires orders.return.inspect. Restores accepted sellable units to the original inventory once."
    if op.tag == "Return Refunds":
        description += " Read-only refund evidence. Snapshot ceilings are before policy adjustments and prior allocations."
    if op.body is s.EvidenceUpload:
        description += " Private image only. A clean malware scan is mandatory."
    responses = {status: OpenApiResponse(s.ReturnErrorResponse, description=detail)
                 for status, (_, detail) in ERRORS.items()}
    if op.output is None:
        responses.update({(200, mime): OpenApiTypes.BINARY for mime in ("image/jpeg", "image/png")})
    else:
        responses[200] = s.page_schema(op.output) if op.paged else op.output
    return extend_schema(
        operation_id=f"{mode}_returns_{op.name}", tags=[op.tag or TAGS[mode]], description=description,
        parameters=parameters, examples=examples, responses=responses,
        request=op.body if op.body is not s.Strict else None,
    )(handler)


# Return View
def return_view(mode, **operations):
    """Only declared methods exist. Shared paths can have distinct GET and POST permissions."""
    attrs = {method: _method(mode, method, op) for method, op in operations.items()}
    attrs.update(mode=mode, operations=operations, __module__=__name__)
    if any(op.body is s.EvidenceUpload for op in operations.values()):
        attrs["parser_classes"] = [MultiPartParser]
    if any(op.output is None for op in operations.values()):
        attrs["renderer_classes"] = [JSONRenderer, EvidenceRenderer]
    name = mode.title() + next(iter(operations.values())).name.title().replace("_", "") + "ReturnView"
    return type(name, (ReturnAPIView,), attrs).as_view()
