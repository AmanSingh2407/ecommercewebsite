from django.conf import settings
from django.db import DatabaseError
from django.http import UnreadablePostError
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema

from . import webhooks
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView


# Razorpay Webhook Endpoint
class RazorpayWebhookView(APIView):
    """Provider ingress only. No customer authentication, creation or capture."""
    authentication_classes = ()
    permission_classes = (permissions.AllowAny,)
    parser_classes = ()
    throttle_classes = ()

    @extend_schema(
        tags=["Payment webhooks"], auth=[], request={"application/json": {"type": "object"}},
        parameters=[OpenApiParameter(name, str, OpenApiParameter.HEADER, required=True)
                    for name in ("X-Razorpay-Signature", "X-Razorpay-Event-Id")],
        responses={status: OpenApiResponse(description=description) for status, description in (
            (200, "Signed event durably recorded or duplicate acknowledged."),
            (400, "Invalid event."), (401, "Invalid signature."), (403, "Wrong account or mode."),
            (409, "Event ID conflict."), (413, "Body too large."), (415, "Expected JSON."),
            (503, "Event storage or signing configuration unavailable."))},
    )
    # POST Handler
    def post(self, request):
        if request.content_type.split(";")[0].strip().lower() != "application/json":
            return Response(status=415)
        try:
            webhooks.ingest(body=request.read(settings.PAYMENTS_WEBHOOK_MAX_BYTES + 1),
                            signature=request.headers.get("X-Razorpay-Signature"),
                            event_id=request.headers.get("X-Razorpay-Event-Id"))
        except webhooks.WebhookError as exc:
            return Response(status=exc.status)
        except UnreadablePostError:
            return Response(status=400)
        except DatabaseError:
            return Response(status=503)
        return Response(status=200)
