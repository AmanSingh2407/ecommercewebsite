"""Support ticket ownership, lifecycle and private attachment handling."""
from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from core.security.malware import get_malware_scanner, DisabledMalwareScanner
from media_assets.document_evidence import (
    DocumentPipelineError, DocumentValidationConfig, authorize_and_stream_sensitive_document,
    preserve_and_scan_private_document,
)
from media_assets.models import MediaOwnerScope, MediaPurpose
from media_assets.services import request_asset_disposal
from media_assets.storage import get_media_storage_adapter
from orders import marketplace_services as access
from vendors.services import VendorPermissionError

from .models import SupportTicket, TicketAttachment, TicketMessage, TicketStatus

NEXT_STATUS = {
    TicketStatus.OPEN: TicketStatus.IN_PROGRESS,
    TicketStatus.IN_PROGRESS: TicketStatus.RESOLVED,
    TicketStatus.RESOLVED: TicketStatus.CLOSED,
}


# Scope For
def scope_for(actor, mode, permission="support.ticket.view"):
    try:
        if mode == "admin":
            return access._require_admin_perm(actor, permission), {}
        if mode == "vendor":
            user, member = access._require_vendor_owner(actor)
            if user.is_superuser:
                raise PermissionDenied()
            return user, {"vendor_id": member.vendor_id}
        if mode == "customer":
            return access._require_customer(actor), {"customer_id": actor.pk}
    except (access.MarketplaceOrderError, VendorPermissionError) as exc:
        raise PermissionDenied() from exc
    raise PermissionDenied()


# Find Ticket
def find_ticket(scope, ticket_id, *, lock=False):
    rows = SupportTicket.objects.filter(pk=ticket_id, **scope)
    if lock:
        rows = rows.select_for_update()
    ticket = rows.first()
    if ticket is None:
        raise NotFound()
    return ticket


# Require Active Thread
def require_active_thread(ticket):
    if ticket.status not in (TicketStatus.OPEN, TicketStatus.IN_PROGRESS):
        raise ValidationError("This ticket no longer accepts messages or attachments.")


# Open Ticket
@transaction.atomic
def open_ticket(*, actor, scope, category, subject, body):
    if not scope:
        raise PermissionDenied()
    ticket = SupportTicket.objects.create(opened_by=actor, category=category, subject=subject, **scope)
    TicketMessage.objects.create(ticket=ticket, author=actor, body=body)
    return ticket


# Reply
@transaction.atomic
def reply(*, actor, scope, ticket_id, body, admin):
    ticket = find_ticket(scope, ticket_id, lock=True)
    require_active_thread(ticket)
    return TicketMessage.objects.create(ticket=ticket, author=actor, body=body, admin_reply=admin)


# Change Status
@transaction.atomic
def change_status(*, scope, ticket_id, target):
    ticket = find_ticket(scope, ticket_id, lock=True)
    if ticket.status == target:
        return ticket
    if NEXT_STATUS.get(ticket.status) != target:
        raise ValidationError("Invalid ticket transition.")
    ticket.status = target
    ticket.save(update_fields=["status", "updated_at"])
    return ticket


# Attach
def attach(*, actor, scope, ticket_id, upload):
    ticket = find_ticket(scope, ticket_id)
    require_active_thread(ticket)
    scanner = get_malware_scanner()
    if isinstance(scanner, DisabledMalwareScanner) or not transaction.get_autocommit():
        raise DocumentPipelineError("Attachment scanning is unavailable.", http_status=503)
    owner = ({"owner_scope": MediaOwnerScope.VENDOR, "owner_vendor": ticket.vendor} if ticket.vendor_id else
             {"owner_scope": MediaOwnerScope.USER, "owner_user": actor})
    asset = preserve_and_scan_private_document(
        stream=upload, purpose=MediaPurpose.SUPPORT_ATTACHMENT, actor=actor, **owner,
        declared_content_type=upload.content_type,
        adapter=get_media_storage_adapter(), scanner=scanner,
        config=DocumentValidationConfig(
            frozenset({"application/pdf", "image/jpeg", "image/png"}), settings.PRIVATE_UPLOAD_MAX_BYTES,
            float(settings.MEDIA_SCAN_TIMEOUT_SECONDS or 30),
        ),
    )
    try:
        with transaction.atomic():
            _, current_scope = scope_for(actor, "vendor" if ticket.vendor_id else "customer")
            if current_scope != scope:
                raise PermissionDenied()
            ticket = find_ticket(current_scope, ticket_id, lock=True)
            require_active_thread(ticket)
            return TicketAttachment.objects.create(ticket=ticket, asset=asset)
    except (NotFound, PermissionDenied, ValidationError):
        request_asset_disposal(asset_id=asset.pk, actor=actor, reason_code="support_thread_closed")
        raise


# Download
def download(*, actor, scope, ticket_id, attachment_id, admin):
    ticket = find_ticket(scope, ticket_id)
    row = ticket.attachments.select_related("asset").filter(pk=attachment_id).first()
    if row is None:
        raise NotFound()
    return authorize_and_stream_sensitive_document(
        asset=row.asset, actor=actor, expected_purpose=MediaPurpose.SUPPORT_ATTACHMENT,
        require_admin_reveal=admin,
    )
