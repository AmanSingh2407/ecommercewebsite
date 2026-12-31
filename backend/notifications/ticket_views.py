from functools import cache

from django.http import StreamingHttpResponse
from drf_spectacular.utils import extend_schema, extend_schema_serializer, extend_schema_view
from drf_spectacular.types import OpenApiTypes
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.renderers import JSONRenderer
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.viewsets import ViewSet

from accounts.authentication import AccountJWTAuthentication
from core.security.exceptions import KeyConfigurationError, PrivateStorageError
from media_assets.access import MediaAccessError
from media_assets.document_evidence import DocumentPipelineError
from orders.marketplace_serializers import _StrictOrderInputSerializer
from . import ticket_services as service
from .models import SupportTicket, TicketCategory, TicketStatus


# Pagination
class Pagination(_StrictOrderInputSerializer):
    page = serializers.IntegerField(min_value=1, max_value=2147483647, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=50, default=20)


# Ticket Filters
class TicketFilters(Pagination):
    status = serializers.ChoiceField(choices=TicketStatus, required=False)
    category = serializers.ChoiceField(choices=TicketCategory, required=False)


# Support Reply Input
class SupportReplyInput(_StrictOrderInputSerializer):
    body = serializers.CharField(max_length=6000)


# Ticket Input
class TicketInput(SupportReplyInput):
    category = serializers.ChoiceField(choices=TicketCategory)
    subject = serializers.CharField(max_length=160)


# Status Input
class StatusInput(_StrictOrderInputSerializer):
    target = serializers.ChoiceField(choices=TicketStatus)


# Attachment Input
class AttachmentInput(_StrictOrderInputSerializer):
    file = serializers.FileField(use_url=False)


# Ticket Row
class TicketRow(serializers.ModelSerializer):
    class Meta:
        model = SupportTicket
        fields = ("id", "category", "subject", "status", "created_at", "updated_at")


# Admin Ticket Row
class AdminTicketRow(TicketRow):
    customer_id = serializers.IntegerField(allow_null=True)
    vendor_id = serializers.UUIDField(allow_null=True)

    class Meta(TicketRow.Meta):
        fields = TicketRow.Meta.fields + ("customer_id", "vendor_id")


# Message Row
class MessageRow(serializers.Serializer):
    id = serializers.UUIDField()
    body = serializers.CharField()
    admin_reply = serializers.BooleanField()
    created_at = serializers.DateTimeField()


# Attachment Row
class AttachmentRow(serializers.Serializer):
    id = serializers.UUIDField()
    media_type = serializers.CharField(source="asset.media_type")
    byte_size = serializers.IntegerField(source="asset.byte_size")
    created_at = serializers.DateTimeField()


# Page Schema
@cache
def page_schema(row):
    return extend_schema_serializer(many=False)(type(row.__name__ + "Page", (serializers.Serializer,), {
        "count": serializers.IntegerField(), "page": serializers.IntegerField(),
        "page_size": serializers.IntegerField(), "results": row(many=True),
    }))


# Attachment Renderer
class AttachmentRenderer(JSONRenderer):
    def render(self, data, accepted_media_type=None, renderer_context=None):
        renderer_context["response"]["Content-Type"] = "application/json"
        return super().render(data, accepted_media_type, renderer_context)


ATTACHMENT_TYPES = ("application/pdf", "image/jpeg", "image/png")


# Ticket Endpoint
class TicketView(ViewSet):
    authentication_classes = [AccountJWTAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "support_read"
    parser_classes = [JSONParser]
    mode = "customer"
    row_type = TicketRow

    def get_renderers(self):
        renderers = super().get_renderers()
        if getattr(self, "action", None) == "download":
            renderers.extend(type(f"Attachment{index}", (AttachmentRenderer,),
                                  {"media_type": media, "format": media.split("/")[1]})()
                             for index, media in enumerate(ATTACHMENT_TYPES))
        return renderers

    def get_throttles(self):
        self.throttle_scope = "support_write" if self.request.method == "POST" else "support_read"
        return super().get_throttles()

    def finalize_response(self, *args, **kwargs):
        response = super().finalize_response(*args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def handle_exception(self, exc):
        if isinstance(exc, (DocumentPipelineError, MediaAccessError)):
            return Response({"error_code": exc.code}, status=exc.http_status)
        if isinstance(exc, (KeyConfigurationError, PrivateStorageError)):
            return Response({"error_code": "attachment_unavailable"}, status=503)
        return super().handle_exception(exc)

    def auth(self, permission="support.ticket.view"):
        return service.scope_for(self.request.user, self.mode, permission)

    def validated(self, schema, *, query=False):
        if query and any(len(values) != 1 for _, values in self.request.query_params.lists()):
            raise ValidationError("Duplicate query field.")
        if not query and self.request.query_params:
            raise ValidationError("Unexpected query field.")
        form = schema(data=self.request.query_params.dict() if query else self.request.data)
        form.is_valid(raise_exception=True)
        return form.validated_data

    def page(self, rows, params, schema):
        page, size = params["page"], params["page_size"]
        offset = (page - 1) * size
        return Response(dict(count=rows.count(), page=page, page_size=size,
                             results=schema(rows[offset:offset + size], many=True).data))

    # List Endpoint
    def list(self, request):
        _, scope = self.auth()
        params = self.validated(TicketFilters, query=True)
        filters = {k: v for k, v in params.items() if k in ("status", "category")}
        return self.page(SupportTicket.objects.filter(**scope, **filters).order_by("-created_at", "-id"),
                         params, self.row_type)

    # Create Operation
    def create(self, request):
        actor, scope = self.auth()
        ticket = service.open_ticket(actor=actor, scope=scope, **self.validated(TicketInput))
        return Response(self.row_type(ticket).data, status=201)

    # Detail Endpoint
    def retrieve(self, request, ticket_id):
        _, scope = self.auth()
        self.validated(_StrictOrderInputSerializer, query=True)
        return Response(self.row_type(service.find_ticket(scope, ticket_id)).data)

    @action(detail=True, methods=["get"])
    def messages(self, request, ticket_id):
        _, scope = self.auth()
        params = self.validated(Pagination, query=True)
        rows = service.find_ticket(scope, ticket_id).messages.order_by("created_at", "id")
        return self.page(rows, params, MessageRow)

    @action(detail=True, methods=["post"])
    def post_reply(self, request, ticket_id):
        actor, scope = self.auth("support.ticket.reply")
        row = service.reply(actor=actor, scope=scope, ticket_id=ticket_id, admin=self.mode == "admin",
                            **self.validated(SupportReplyInput))
        return Response(MessageRow(row).data, status=201)

    @action(detail=True, methods=["post"])
    def status(self, request, ticket_id):
        _, scope = self.auth("support.ticket.manage")
        row = service.change_status(scope=scope, ticket_id=ticket_id, **self.validated(StatusInput))
        return Response(self.row_type(row).data)

    @action(detail=True, methods=["get"])
    def attachments(self, request, ticket_id):
        _, scope = self.auth("support.attachment.view")
        params = self.validated(Pagination, query=True)
        rows = service.find_ticket(scope, ticket_id).attachments.select_related("asset").order_by("created_at", "id")
        return self.page(rows, params, AttachmentRow)

    @action(detail=True, methods=["post"])
    def upload(self, request, ticket_id):
        actor, scope = self.auth()
        upload = self.validated(AttachmentInput)["file"]
        return Response(AttachmentRow(service.attach(actor=actor, scope=scope, ticket_id=ticket_id,
                                                      upload=upload)).data, status=201)

    @action(detail=True, methods=["get"])
    def download(self, request, ticket_id, attachment_id):
        actor, scope = self.auth("support.attachment.view")
        self.validated(_StrictOrderInputSerializer, query=True)
        stream = service.download(actor=actor, scope=scope, ticket_id=ticket_id, attachment_id=attachment_id,
                                  admin=self.mode == "admin")
        return StreamingHttpResponse(stream.stream, content_type=stream.content_type, headers=stream.headers)


# Ticket Views
def ticket_views(mode):
    row_type = AdminTicketRow if mode == "admin" else TicketRow
    schemas = [
        ("list", None, page_schema(row_type), TicketFilters, 200),
        ("create", TicketInput, TicketRow, None, 201),
        ("retrieve", None, row_type, None, 200),
        ("messages", None, page_schema(MessageRow), Pagination, 200),
        ("post_reply", SupportReplyInput, MessageRow, None, 201),
        ("status", StatusInput, row_type, None, 200),
        ("attachments", None, page_schema(AttachmentRow), Pagination, 200),
        ("upload", {"multipart/form-data": AttachmentInput}, AttachmentRow, None, 201),
        ("download", None, OpenApiTypes.BINARY, None, 200),
    ]
    decorators = {name: extend_schema(operation_id=f"{mode}_support_{name}", tags=["Support Tickets"],
                                     request=body, parameters=[query] if query else [],
                                     responses={(code, mime): output for mime in ATTACHMENT_TYPES}
                                     if name == "download" else {code: output})
                  for name, body, output, query, code in schemas}
    return extend_schema_view(**decorators)(type(f"{mode.title()}SupportView", (TicketView,), {"mode": mode, "row_type": row_type}))
