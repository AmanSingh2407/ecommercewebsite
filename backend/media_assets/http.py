"""Shared HTTP response helpers for authorized media streaming & error mapping (BCA-4A).

Security invariant: these helpers perform NO authorization checks themselves.
Callers MUST enforce authentication, ownership, RBAC, and DB eligibility gates
before constructing a ``StreamingHttpResponse``.
"""

from __future__ import annotations

from django.http import StreamingHttpResponse
from rest_framework.response import Response


# Media Error Response
def media_error_response(
    exc,
    *,
    error_key: str = "code",
    lowercase_code: bool = False,
) -> Response:
    """Serialize a ``MediaPipelineError`` preserving caller-specific error envelope."""
    code = str(exc.code).lower() if lowercase_code else str(exc.code)
    payload: dict = {error_key: code, "detail": str(exc)}
    blockers = getattr(exc, "blockers", None)
    if blockers:
        payload["blockers"] = blockers
    return Response(payload, status=exc.http_status)


# Streaming Image Response
def streaming_image_response(stream_res) -> StreamingHttpResponse:
    """Build a bounded ``StreamingHttpResponse`` preserving all hardened security headers."""
    resp = StreamingHttpResponse(stream_res.stream, content_type=stream_res.content_type)
    for key, value in stream_res.headers.items():
        resp[key] = value
    if stream_res.byte_size:
        resp["Content-Length"] = str(stream_res.byte_size)
    return resp
