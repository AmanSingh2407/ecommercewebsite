"""Packing slip downloads and gated Shiprocket tracking endpoints."""
import json

from django.db import DatabaseError
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from orders.marketplace_serializers import _StrictOrderInputSerializer
from . import courier_services as courier, fulfillment_services as fs
from .fulfillment_views import _AdminShipmentBase, _VendorShipmentBase, _fail, _parse_pagination
from .packing_slip import packing_slip

MAX_WEBHOOK = 512 * 1024


# Unique Fields
def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate webhook field.")
    return fields


# Shiprocket Webhook
class ShiprocketWebhook(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="marketplace_courier_tracking_webhook", tags=["Courier Tracking"], auth=[],
        parameters=[OpenApiParameter("x-api-key", str, OpenApiParameter.HEADER, required=True)],
        request=OpenApiTypes.OBJECT, responses={200: OpenApiTypes.OBJECT, 400: None, 403: None, 404: None, 409: None},
        description="Gated Shiprocket inbox. Authenticated notices are stored for explicit synchronization.",
    )
    # POST Handler
    def post(self, request, account):
        try:
            zone = courier.authenticate(account, request.headers.get("x-api-key"))
            if (request.content_type or "").split(";")[0].strip().lower() != "application/json":
                return _fail(415, "invalid_payload", "JSON is required.")
            body = request._request.read(MAX_WEBHOOK + 1)
            if len(body) > MAX_WEBHOOK:
                return _fail(413, "invalid_payload", "Courier payload is too large.")
            payload = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields)
            courier.ingest_notice(account=account, payload=payload, zone=zone)
        except fs.ShipmentError as exc:
            code = {"courier_disabled": 404, "untrusted_evidence": 403, "courier_conflict": 409}.get(exc.code, 400)
            return _fail(code, exc.code, "Courier notice rejected.")
        except (ValueError, RecursionError):
            return _fail(400, "invalid_payload", "Invalid courier payload.")
        except (DatabaseError, OSError):
            return _fail(503, "service_unavailable", "Courier inbox unavailable.")
        return Response({"received": True}, headers={"Cache-Control": "private, no-store"})


# PDF Renderer
class PDFRenderer(JSONRenderer):
    media_type = "application/pdf"
    format = "pdf"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        renderer_context["response"]["Content-Type"] = "application/json"
        return super().render(data, accepted_media_type, renderer_context)


# Packing Slip Mixin
class PackingSlipMixin:
    renderer_classes = [JSONRenderer, PDFRenderer]
    required_permission = fs.PERM_SHIPMENT_VIEW
    mode = "admin"

    # GET Handler
    def get(self, request, shipment_id):
        def download():
            shipment = fs.get_shipment(actor=request.user, shipment_id=shipment_id, mode=self.mode)
            data = packing_slip(shipment, shipment.items.select_related("order_item").order_by("id"))
            return HttpResponse(data, content_type="application/pdf", headers={
                "Content-Disposition": f'attachment; filename="packing-slip-{shipment.pk}.pdf"',
                "X-Content-Type-Options": "nosniff",
            })
        return self._run(download)


# Admin Packing Slip
class AdminPackingSlip(PackingSlipMixin, _AdminShipmentBase):
    @extend_schema(operation_id="marketplace_admin_packing_slip", tags=["Admin Shipments"],
                   responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    # GET Handler
    def get(self, request, shipment_id):
        return super().get(request, shipment_id)


# Vendor Packing Slip
class VendorPackingSlip(PackingSlipMixin, _VendorShipmentBase):
    mode = "vendor"
    throttle_scope = "mkt_shipments_read"

    @extend_schema(operation_id="marketplace_vendor_packing_slip", tags=["Seller Shipments"],
                   responses={(200, "application/pdf"): OpenApiTypes.BINARY, 404: None})
    # GET Handler
    def get(self, request, shipment_id):
        disabled = self._gate()
        if disabled is not None:
            return disabled
        return super().get(request, shipment_id)


# Courier Binding Input
class CourierBindingInput(_StrictOrderInputSerializer):
    pickup_id = serializers.UUIDField()
    provider_order_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    provider_shipment_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    awb = serializers.CharField(max_length=100)
    label_sha256 = serializers.RegexField(r"\A[0-9a-f]{64}\Z", required=False)


# Courier Binding Result
class CourierBindingResult(serializers.Serializer):
    id = serializers.UUIDField()
    awb = serializers.CharField()
    label_sha256 = serializers.CharField(allow_blank=True)


# Courier Notice
class CourierNotice(serializers.Serializer):
    id = serializers.UUIDField()
    status_id = serializers.IntegerField()
    provider_sent_at = serializers.DateTimeField()
    occurred_at = serializers.DateTimeField()


# Courier Notice Page
class CourierNoticePage(serializers.Serializer):
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    results = CourierNotice(many=True)


# Courier Sync Input
class CourierSyncInput(_StrictOrderInputSerializer):
    notice_id = serializers.UUIDField()


# Courier Sync Result
class CourierSyncResult(serializers.Serializer):
    event_id = serializers.UUIDField()
    status = serializers.CharField()


# Admin Courier Binding
class AdminCourierBinding(_AdminShipmentBase):
    required_permission = fs.PERM_SHIPMENT_TRACK
    throttle_scope = "mkt_shipments_write"

    @extend_schema(operation_id="marketplace_admin_bind_courier", tags=["Courier Tracking"],
                   request=CourierBindingInput, responses={200: CourierBindingResult, 409: None})
    # POST Handler
    def post(self, request, shipment_id):
        def bind():
            params = self._validate(CourierBindingInput, request.data)
            link = courier.bind_shipment(actor=request.user, shipment_id=shipment_id, **params)
            return Response(CourierBindingResult(link).data)
        return self._run(bind)


# Admin Courier Notices
class AdminCourierNotices(_AdminShipmentBase):
    required_permission = fs.PERM_SHIPMENT_VIEW
    throttle_scope = "mkt_shipments_read"

    @extend_schema(operation_id="marketplace_admin_courier_notices", tags=["Courier Tracking"],
                   parameters=[OpenApiParameter("page", int), OpenApiParameter("page_size", int)],
                   responses={200: CourierNoticePage})
    # GET Handler
    def get(self, request, shipment_id):
        def notices():
            page, size = _parse_pagination(request.query_params)
            rows = courier.notice_rows(actor=request.user, shipment_id=shipment_id)
            offset = (page - 1) * size
            return Response(dict(count=rows.count(), page=page, page_size=size,
                                 results=CourierNotice(rows[offset:offset + size], many=True).data))
        return self._run(notices)


# Admin Courier Sync
class AdminCourierSync(_AdminShipmentBase):
    required_permission = fs.PERM_SHIPMENT_TRACK
    throttle_scope = "mkt_shipments_write"

    @extend_schema(operation_id="marketplace_admin_sync_courier_notice", tags=["Courier Tracking"],
                   request=CourierSyncInput, responses={200: CourierSyncResult, 409: None})
    # POST Handler
    def post(self, request, shipment_id):
        def sync():
            params = self._validate(CourierSyncInput, request.data)
            event = courier.sync_notice(actor=request.user, shipment_id=shipment_id, **params)
            return Response({"event_id": event.pk, "status": event.new_status})
        return self._run(sync)
