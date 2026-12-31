from uuid import UUID

from django.db import transaction
from django.views.decorators.debug import sensitive_variables
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework import permissions
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from core.security.kms import get_kms_provider
from vendors.models import MembershipRole
from vendors.owner_services import _audit_recorder
from vendors.views import VendorAPIView, _MemberPagination
from warehouses import serializers as schema, services
from warehouses.permissions import WarehousePermission
from warehouses.pg_repositories import PostgreSQLWarehouseRepository


# Warehouse Documents Capability Endpoint
class WarehouseDocumentsCapabilityView(VendorAPIView):
    """Read-only owner-scoped warehouse document capabilities (SPA-12G, M11 unresolved)."""

    permission_classes = []  # Set below via get_permissions() to reuse IsActiveVendorOwner cleanly.
    throttle_scope = "vendors_read"

    # Endpoint Permissions
    def get_permissions(self):
        from vendors.permissions import IsActiveVendorOwner

        return [IsActiveVendorOwner()]

    @extend_schema(
        operation_id="vendor_warehouse_documents_capabilities",
        tags=["Seller Warehouses"],
        summary="Get warehouse document upload capabilities (policy-blocked M11)",
        description=(
            "Returns owner-scoped warehouse document capability metadata. "
            "Mandatory document types and approval requirements remain pending SPA-12A M11 "
            "policy sign-off; uploads are disabled and existing warehouse workflows are unblocked."
        ),
        responses={
            200: OpenApiResponse(description="Warehouse document capability metadata"),
            401: OpenApiResponse(description="Authentication required"),
            403: OpenApiResponse(description="Active vendor OWNER required"),
            404: OpenApiResponse(description="Warehouse not found"),
        },
    )
    # GET Handler
    def get(self, request, warehouse_id: UUID):
        from vendors.media_integration import get_warehouse_document_capabilities

        membership = request._vendor_membership
        payload = get_warehouse_document_capabilities(
            actor=request.user,
            vendor_id=membership.vendor_id,
            warehouse_id=warehouse_id,
        )
        resp = Response(payload)
        resp["Cache-Control"] = "private, no-store"
        return resp


# Warehouses Index Endpoint
@extend_schema(exclude=True)
class WarehousesIndexView(APIView):
    """
    Health check and index endpoint for Warehouse Management.
    """
    permission_classes = [permissions.AllowAny]

    # GET Handler
    def get(self, request):
        return Response({
            "module": "warehouses",
            "name": "Warehouse Management",
            "status": "ready"
        })


_INPUT = {
    "label": "North Hub", "contact_name": "Sample Contact", "contact_phone": "+919000000001",
    "address_line1": "123 Example Road", "city": "Delhi", "region": "Delhi",
    "postal_code": "110001", "country": "IN", "pickup": True, "returns": True,
}
_SITE = {
    "id": "00000000-0000-4000-8000-000000000001", "label": "North Hub", "city": "Delhi",
    "region": "Delhi", "postal_code": "110001", "country": "IN", "state": "PENDING",
    "pickup": True, "returns": True, "default_pickup": False, "default_return": False,
}
_MASKED = {
    **_SITE, "contact": {"contact_name_masked": "S***** C******", "contact_phone_masked": "+********0001"},
    "address": {"address_line1_masked": "1** E****** R***", "address_line2_masked": None},
}


# Operation
def _operation(summary, body=None, example=None, *, output=schema.WarehouseListSerializer,
               result=_SITE, code=200, filters=False):
    access = "Eligible active vendor owner" if body else "Active vendor member"
    examples = [OpenApiExample("Success", value=result, response_only=True, status_codes=[str(code)])]
    if body:
        examples.append(OpenApiExample("Request", value=example, request_only=True))
    if body is schema.KYCActionSerializer:
        body = {"application/json": {"type": "object", "additionalProperties": False}}
    error = {"type": "object", "properties": {"code": {"type": "string"}, "detail": {"type": "string"}}}
    errors = {
        400: "Invalid fields, purpose, ISO country, postal code, contact or filters.",
        401: "Missing or invalid JWT.", 403: "Membership or owner permission required.",
        404: "Warehouse or page unavailable.", 409: "Duplicate warehouse name. Also returned for invalid transitions or defaults.",
        415: "JSON required.", 429: "Vendor throttle exceeded.",
        503: "Writes disabled or required service unavailable.",
    }
    return extend_schema(
        operation_id="v1_vendors_warehouses_list" if filters else None,
        tags=["Vendor warehouses"], summary=summary,
        description=f"Bearer JWT. {access} required. {summary}",
        request=body, examples=examples, parameters=[schema.WarehouseFilterSerializer] if filters else [],
        responses={code: output, **{n: OpenApiResponse(response=error, description=d) for n, d in errors.items()}},
    )


# Warehouse API
class WarehouseAPIView(VendorAPIView):
    permission_classes = [WarehousePermission]

    def handle_exception(self, exc):
        if isinstance(exc, services.WarehouseWritesDisabledError):
            return Response({"code": exc.code, "detail": "Warehouse writes unavailable."}, status=503)
        if isinstance(exc, services.WarehouseServiceError):
            codes = {services.WarehousePermissionError: 403, services.WarehouseNotFoundError: 404,
                     services.WarehouseConflictError: 409, services.WarehouseValidationError: 400}
            return Response({"code": exc.code, "detail": str(exc)}, status=codes.get(type(exc), 400))
        return super().handle_exception(exc)

    @sensitive_variables()
    def write(self, action, serializer, *, code=200, encrypt=False, **ids) -> Response:
        fields = self.fields(serializer)
        if encrypt:
            fields["kms"] = get_kms_provider()
        # The existing service lock must cover the read, validation and write.
        with transaction.atomic():
            row = action(**self.owner(), **ids, **fields, repository=PostgreSQLWarehouseRepository(manage_courier=False))
        return Response(schema.WarehouseListSerializer(row).data, status=code)

    def default(self, action) -> Response:
        site = action(**self.owner(), repository=PostgreSQLWarehouseRepository(manage_courier=False))
        return Response(schema.WarehouseDefaultResponseSerializer({"warehouse": site}).data)


# Warehouse Collection Endpoint
class WarehouseCollectionView(WarehouseAPIView):
    @_operation("Create a PENDING site with pickup or returns enabled",
                schema.WarehouseCreateSerializer, _INPUT, code=201)
    # POST Handler
    def post(self, request) -> Response:
        return self.write(services.create_warehouse, schema.WarehouseCreateSerializer, encrypt=True, code=201)

    @_operation("List sites by state and purpose. Search label, city or region. Default page size 20, maximum 100.",
                output=schema.WarehousePageSerializer, filters=True,
                result={"count": 1, "previous": None, "next": None, "results": [_SITE]})
    # GET Handler
    def get(self, request) -> Response:
        query = request.query_params
        if any(len(query.getlist(key)) != 1 for key in query):
            raise ValidationError("Repeated filters.")
        filters = schema.WarehouseFilterSerializer(data=query.dict())
        filters.is_valid(raise_exception=True)
        params = {k: v for k, v in filters.validated_data.items() if k not in ("page", "page_size")}
        rows = services.warehouse_metadata(**self.owner(), **params)
        paginator = _MemberPagination()
        page = paginator.paginate_queryset(rows, request)
        return paginator.get_paginated_response(schema.WarehouseListSerializer(page, many=True).data)


# Warehouse Detail Endpoint
class WarehouseDetailView(WarehouseAPIView):
    @_operation("Read a site. Owners receive audited masks. Staff receive null contact and address.",
                output=schema.WarehouseDetailSerializer, result=_MASKED)
    # GET Handler
    def get(self, request, warehouse_id: UUID) -> Response:
        masked = request._vendor_membership.role == MembershipRole.OWNER
        row = services.get_warehouse(
            **self.owner(), warehouse_id=warehouse_id, repository=PostgreSQLWarehouseRepository(manage_courier=False),
            include_masked_details=masked, kms=get_kms_provider() if masked else None,
            audit_recorder=_audit_recorder() if masked else None,
        )
        return Response(schema.WarehouseDetailSerializer(row).data)

    @_operation("Edit a site. Only PENDING addresses may change.",
                schema.WarehouseUpdateSerializer, {"city": "Delhi"})
    # PATCH Handler
    def patch(self, request, warehouse_id: UUID) -> Response:
        return self.write(services.update_warehouse, schema.WarehouseUpdateSerializer,
                          warehouse_id=warehouse_id, encrypt=True)


# Warehouse Deactivate Endpoint
class WarehouseDeactivateView(WarehouseAPIView):
    @_operation("Change ACTIVE to INACTIVE and clear both defaults without fallback",
                schema.WarehouseDeactivationSerializer, {"reason_code": "SITE_DEACTIVATED"},
                result={**_SITE, "state": "INACTIVE"})
    # POST Handler
    def post(self, request, warehouse_id: UUID) -> Response:
        return self.write(services.deactivate_warehouse, schema.WarehouseDeactivationSerializer,
                          warehouse_id=warehouse_id)


# Warehouse Replace Endpoint
class WarehouseReplaceView(WarehouseAPIView):
    @_operation("Create a new PENDING site. deactivate_old optionally retires the ACTIVE original.",
                schema.WarehouseReplacementSerializer, {**_INPUT, "deactivate_old": True}, code=201)
    # POST Handler
    def post(self, request, warehouse_id: UUID) -> Response:
        return self.write(services.replace_warehouse, schema.WarehouseReplacementSerializer,
                          old_warehouse_id=warehouse_id, encrypt=True, code=201)


# Set Default Pickup Endpoint
class SetDefaultPickupView(WarehouseAPIView):
    @_operation("Select an ACTIVE pickup site", schema.KYCActionSerializer, {},
                result={**_SITE, "state": "ACTIVE", "default_pickup": True})
    # POST Handler
    def post(self, request, warehouse_id: UUID) -> Response:
        return self.write(services.set_default_pickup_warehouse, schema.KYCActionSerializer,
                          warehouse_id=warehouse_id)


# Set Default Return Endpoint
class SetDefaultReturnView(WarehouseAPIView):
    @_operation("Select an ACTIVE returns site", schema.KYCActionSerializer, {},
                result={**_SITE, "state": "ACTIVE", "default_return": True})
    # POST Handler
    def post(self, request, warehouse_id: UUID) -> Response:
        return self.write(services.set_default_return_warehouse, schema.KYCActionSerializer,
                          warehouse_id=warehouse_id)


# Default Pickup Endpoint
class DefaultPickupView(WarehouseAPIView):
    @_operation("Read the pickup default, or null if unset",
                output=schema.WarehouseDefaultResponseSerializer, result={"warehouse": None})
    # GET Handler
    def get(self, request) -> Response:
        return self.default(services.get_default_pickup_warehouse)


# Default Return Endpoint
class DefaultReturnView(WarehouseAPIView):
    @_operation("Read the return default, or null if unset",
                output=schema.WarehouseDefaultResponseSerializer, result={"warehouse": None})
    # GET Handler
    def get(self, request) -> Response:
        return self.default(services.get_default_return_warehouse)
