"""Evidence ingress accepts bytes only. Private references never leave this module (SPA-12G enhanced)."""
from contextlib import suppress
from io import BytesIO

from django.conf import settings
from django.db import transaction

from core.security.exceptions import FileValidationError, KeyConfigurationError, PrivateStorageError, SecurityError
from core.security.file_validation import FileValidationPolicy, validate_upload_bytes
from core.security.malware import DisabledMalwareScanner, ScanStatus, get_malware_scanner
from core.security.private_storage import StorageZone, get_private_storage_backend
from media_assets.document_evidence import (
    DocumentPipelineError,
    DocumentValidationConfig,
    preserve_and_scan_private_document,
)
from media_assets.models import (
    MediaAuditEvent,
    MediaAuditEventType,
    MediaOwnerScope,
    MediaProcessingStatus,
    MediaPurpose,
    MediaScanStatus,
    MediaStorageZone,
)
from media_assets.processing import scan_bytes_fail_closed
from media_assets.storage import get_media_storage_adapter
from vendors.document_services import discard_upload
from .models import EvidenceCategory, ReturnEvidence
from .return_access import (
    EVIDENCE, INSPECT, ReturnError, admin, customer, identifier, locked, one, requests, require, vendor_id, write,
)


# Validate
def _validate(data, filename, media_type):
    allowed = frozenset(settings.PRIVATE_UPLOAD_ALLOWED_TYPES).intersection({"image/jpeg", "image/png"})
    require(allowed, "evidence_unavailable")
    try:
        policy = FileValidationPolicy(allowed_media_types=allowed, max_bytes=settings.PRIVATE_UPLOAD_MAX_BYTES)
        return validate_upload_bytes(data, filename=filename, declared_content_type=media_type, policy=policy)
    except FileValidationError as exc:
        raise ReturnError("invalid_evidence") from exc
    except ValueError as exc:
        raise ReturnError("evidence_unavailable") from exc


# Target
def _target(actor, request_id, item_id, category, *, lock):
    inspection = category == EvidenceCategory.INSPECTION
    uploader = admin(actor, INSPECT) if inspection else customer(actor)
    owner = None if inspection else uploader
    if lock:
        request = locked(request_id, owner=owner)
    else:
        qs = requests()
        if owner:
            qs = qs.filter(suborder__order__customer=owner)
        request = one(qs, pk=identifier(request_id))
    allowed = ("UNDER_INSPECTION",) if inspection else ("REQUESTED", "UNDER_REVIEW")
    require(request.status in allowed, "invalid_transition")
    item = one(request.items, pk=identifier(item_id))
    require(not inspection or item.approved_quantity, "invalid_item")
    return uploader, item


# Register
@write
def _register(actor, request_id, item_id, category, ref, validated, *, media_asset=None):
    uploader, item = _target(actor, request_id, item_id, category, lock=True)
    row = ReturnEvidence.objects.create(
        item=item,
        category=category,
        uploaded_by=uploader,
        object_ref=ref,
        media_type=validated.media_type,
        byte_size=validated.byte_size,
        media_asset=media_asset,
    )
    return dict(id=row.pk, category=row.category, media_type=row.media_type, byte_size=row.byte_size)


# Attach Return Evidence
def attach_return_evidence(*, actor, request_id, item_id, category, data, filename=None, media_type=None):
    require(category in EvidenceCategory.values, "invalid_category")
    _target(actor, request_id, item_id, category, lock=False)
    require(isinstance(data, bytes), "invalid_evidence")
    validated = _validate(data, filename, media_type)
    # Scan outside row locks with bounded timeout & shared concurrency guard (SPA-12E/G).
    require(transaction.get_autocommit(), "evidence_requires_autocommit")
    stored = None
    storage = None
    try:
        scanner = get_malware_scanner()
        require(not isinstance(scanner, DisabledMalwareScanner), "evidence_scanner_unavailable")
        storage = get_private_storage_backend()
        stored = storage.put_quarantine(data, validated=validated)
        scan = scan_bytes_fail_closed(
            scanner=scanner,
            data=data,
            media_type=validated.media_type,
            sha256_digest=validated.sha256_digest,
            timeout_seconds=float(getattr(settings, "MEDIA_SCAN_TIMEOUT_SECONDS", 0) or 30.0),
        )
        require(scan.status not in (ScanStatus.UNSCANNED, ScanStatus.ERROR, ScanStatus.PENDING),
                "evidence_scanner_unavailable")
        require(scan.status == ScanStatus.CLEAN, "evidence_not_clean")
        storage.promote_to_clean(stored.object_ref, expected_digest=validated.sha256_digest,
                                 scan_result=scan, media_type=validated.media_type)
        result = _register(actor, request_id, item_id, category, stored.object_ref, validated)
        stored = None
        return result
    except (SecurityError, OSError) as exc:
        raise ReturnError("evidence_unavailable") from exc
    finally:
        if stored is not None and storage is not None:
            with suppress(SecurityError, OSError):
                discard_upload(storage, stored.object_ref)


# Attach Return Evidence Media Asset
def attach_return_evidence_media_asset(
    *,
    actor,
    request_id,
    item_id,
    category,
    data: bytes,
    filename=None,
    media_type=None,
    adapter=None,
    scanner=None,
    config: DocumentValidationConfig | None = None,
):
    """Attach original-byte return evidence backed by centralized MediaAsset (SPA-12G)."""
    require(category in EvidenceCategory.values, "invalid_category")
    uploader, _ = _target(actor, request_id, item_id, category, lock=False)
    require(isinstance(data, bytes), "invalid_evidence")
    validated = _validate(data, filename, media_type)
    require(transaction.get_autocommit(), "evidence_requires_autocommit")

    try:
        asset = preserve_and_scan_private_document(
            stream=BytesIO(data),
            purpose=MediaPurpose.RETURN_EVIDENCE,
            owner_scope=MediaOwnerScope.USER,
            actor=uploader,
            owner_user=uploader,
            declared_content_type=validated.media_type,
            adapter=adapter,
            scanner=scanner,
            config=config,
        )
    except DocumentPipelineError as exc:
        if exc.code == "MALWARE_DETECTED":
            raise ReturnError("evidence_not_clean") from exc
        if exc.code == "INVALID_DOCUMENT":
            raise ReturnError("invalid_evidence") from exc
        raise ReturnError("evidence_unavailable") from exc

    return _register(actor, request_id, item_id, category, asset.object_ref, validated, media_asset=asset)


# Evidence
def _evidence(actor, request_id, admin_mode):
    qs = requests()
    evidence = ReturnEvidence.objects.select_related("media_asset")
    if admin_mode:
        admin(actor, EVIDENCE)
    else:
        owner = customer(actor)
        qs = qs.filter(suborder__order__customer=owner)
        evidence = evidence.filter(uploaded_by=owner).exclude(category=EvidenceCategory.INSPECTION)
    request = one(qs, pk=identifier(request_id))
    return evidence.filter(item__request=request).order_by("created_at", "id")


# List Return Evidence
def list_return_evidence(*, actor, request_id, admin_mode=False):
    return _evidence(actor, request_id, admin_mode).values(
        "id", "item_id", "category", "media_type", "byte_size", "created_at")


# List Vendor Suborder Return Evidence Metadata
def list_vendor_suborder_return_evidence_metadata(*, actor, request_id):
    """Read-only evidence metadata scoped strictly to the active vendor OWNER's suborder."""
    vid = vendor_id(actor)
    req = one(requests().filter(suborder__vendor_id=vid), pk=identifier(request_id))
    return (
        ReturnEvidence.objects.filter(item__request=req)
        .exclude(category=EvidenceCategory.INSPECTION)
        .order_by("created_at", "id")
        .values("id", "item_id", "category", "media_type", "byte_size", "created_at")
    )


# Get Return Evidence
def get_return_evidence(*, actor, request_id, evidence_id, admin_mode=False, adapter=None):
    row = one(_evidence(actor, request_id, admin_mode), pk=identifier(evidence_id))
    if row.media_asset_id is not None:
        asset = row.media_asset
        require(
            asset is not None
            and asset.processing_status == MediaProcessingStatus.READY
            and asset.scan_status == MediaScanStatus.CLEAN
            and asset.storage_zone == MediaStorageZone.CLEAN,
            "evidence_unavailable",
        )
        # Mandatory fail-closed audit before reading private evidence bytes.
        MediaAuditEvent.objects.create(
            asset=asset,
            actor=actor if getattr(actor, "is_authenticated", False) and getattr(actor, "pk", None) else None,
            event_type=MediaAuditEventType.ACCESS_AUTHORIZED,
            previous_status=asset.processing_status,
            new_status=asset.processing_status,
            scan_status=asset.scan_status,
            metadata={"purpose": asset.purpose, "reason_code": "return_evidence_download"},
        )
        try:
            storage = adapter or get_media_storage_adapter()
            data = storage.read_bytes(
                asset.object_ref,
                zone=MediaStorageZone.CLEAN,
                expected_digest=asset.sha256_digest,
            )
        except (KeyConfigurationError, PrivateStorageError, SecurityError, OSError) as exc:
            raise ReturnError("evidence_unavailable") from exc
    else:
        # Legacy private_storage record (100% backward compatible).
        try:
            data = get_private_storage_backend().open_object(row.object_ref, zone=StorageZone.CLEAN)
        except (SecurityError, OSError) as exc:
            raise ReturnError("evidence_unavailable") from exc
    require(_validate(data, None, row.media_type).byte_size == row.byte_size, "invalid_evidence")
    return dict(id=row.pk, media_type=row.media_type, data=data)
