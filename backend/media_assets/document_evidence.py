"""Shared fail-closed private document & evidence services (SPA-12G).

Invariants:
- Original bytes of legal/evidence documents (KYC, bank proof, warehouse proof,
  return evidence) are NEVER re-encoded or sanitized.
- All documents remain in private ``CLEAN`` storage (``visibility=PRIVATE``).
- Generic ``media.private.view`` NEVER grants standalone access to sensitive
  documents — callers must hold the resource-specific permission too (and any
  required reveal permission).
- Mandatory audit event creation fails closed (if audit write raises, access is denied).
- No invented warehouse document types (SPA-12A M11) or retention durations (M07).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import BinaryIO

from django.conf import settings

from accounts.authentication import account_can_authenticate
from authorization.services import has_permission
from core.security.exceptions import KeyConfigurationError, PrivateStorageError
from core.security.file_validation import FileValidationPolicy
from core.security.malware import MalwareScanner
from media_assets.access import (
    MediaAssetNotFoundError,
    MediaAssetUnavailableError,
    MediaPermissionDeniedError,
    PrivateMediaStream,
    authorize_media_access,
    retrieve_private_media_stream,
)
from media_assets.models import (
    MediaAsset,
    MediaAuditEvent,
    MediaAuditEventType,
    MediaProcessingStatus,
    MediaPurpose,
    MediaScanStatus,
    MediaStorageZone,
    MediaVisibility,
)
from media_assets.processing import process_quarantined_asset
from media_assets.services import MediaServiceError, store_quarantined_upload
from media_assets.storage import DEFAULT_CHUNK_SIZE, MediaStorageAdapter, get_media_storage_adapter
from vendors.models import VendorMembership

PRESERVED_DOCUMENT_PURPOSES = frozenset({
    MediaPurpose.KYC_DOCUMENT,
    MediaPurpose.BANK_DOCUMENT,
    MediaPurpose.WAREHOUSE_DOCUMENT,
    MediaPurpose.RETURN_EVIDENCE,
    MediaPurpose.SUPPORT_ATTACHMENT,
})

_REVEAL_PERMISSION_BY_PURPOSE: dict[str, str] = {
    MediaPurpose.KYC_DOCUMENT: "vendors.reveal_kyc",
    MediaPurpose.BANK_DOCUMENT: "vendors.reveal_bank",
    MediaPurpose.WAREHOUSE_DOCUMENT: "warehouses.approve",
    MediaPurpose.RETURN_EVIDENCE: "orders.return.evidence.view",
    MediaPurpose.SUPPORT_ATTACHMENT: "support.attachment.view",
}


# Document Pipeline Error
class DocumentPipelineError(Exception):
    """Safe client-facing error for sensitive document ingestion & retrieval."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "DOCUMENT_ERROR",
        http_status: int = 400,
        blockers: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.blockers = list(blockers or [])


# Document Validation Config
@dataclass(frozen=True, slots=True)
class DocumentValidationConfig:
    allowed_media_types: frozenset[str]
    max_bytes: int
    scan_timeout_seconds: float

    def to_validation_policy(self) -> FileValidationPolicy:
        return FileValidationPolicy(
            allowed_media_types=self.allowed_media_types,
            max_bytes=self.max_bytes,
        )


# Latest Reason
def _latest_reason(asset: MediaAsset) -> str:
    meta = (
        MediaAuditEvent.objects.filter(asset_id=asset.pk)
        .order_by("-created_at", "-id")
        .values_list("metadata", flat=True)
        .first()
    )
    return str(meta.get("reason_code") or "") if isinstance(meta, dict) else ""


# Preserve And Scan Private Document
def preserve_and_scan_private_document(
    *,
    stream: BinaryIO,
    purpose: str,
    owner_scope: str,
    actor,
    owner_user=None,
    owner_vendor=None,
    declared_content_type: str | None = None,
    adapter: MediaStorageAdapter | None = None,
    scanner: MalwareScanner | None = None,
    config: DocumentValidationConfig | None = None,
) -> MediaAsset:
    """Quarantine, validate, scan, and promote an original private document untouched."""
    if purpose not in PRESERVED_DOCUMENT_PURPOSES:
        raise DocumentPipelineError(
            "Purpose is not eligible for original-byte document ingestion.",
            code="INVALID_DOCUMENT_PURPOSE",
            http_status=400,
        )
    if adapter is None or scanner is None or config is None:
        raise DocumentPipelineError(
            "Private document storage, malware scanner, or policy configuration is unavailable.",
            code="DOCUMENT_PIPELINE_UNAVAILABLE",
            http_status=503,
            blockers=["private_storage_or_scanner_unconfigured"],
        )

    norm_ct = (declared_content_type or "").strip().lower().split(";", 1)[0].strip()
    if norm_ct and norm_ct not in config.allowed_media_types:
        raise DocumentPipelineError(
            f"Unsupported document media type. Allowed: {sorted(config.allowed_media_types)}.",
            code="UNSUPPORTED_MEDIA_TYPE",
            http_status=415,
        )

    try:
        quarantined = store_quarantined_upload(
            adapter=adapter,
            stream=stream,
            purpose=purpose,
            visibility=MediaVisibility.PRIVATE,
            owner_scope=owner_scope,
            actor=actor,
            owner_user=owner_user,
            owner_vendor=owner_vendor,
            media_type=norm_ct,
            replaces_asset_id=None,
            max_bytes=config.max_bytes,
        )
    except PrivateStorageError as exc:
        msg = str(exc).lower()
        if "max_bytes" in msg:
            raise DocumentPipelineError(
                f"Document exceeds maximum allowed size ({config.max_bytes} bytes).",
                code="FILE_TOO_LARGE",
                http_status=413,
            ) from exc
        if "empty" in msg:
            raise DocumentPipelineError("Document file is empty.", code="EMPTY_FILE", http_status=400) from exc
        raise DocumentPipelineError(
            "Unable to stage document in private quarantine storage.",
            code="MEDIA_STORAGE_ERROR",
            http_status=503,
        ) from exc
    except MediaServiceError as exc:
        raise DocumentPipelineError(str(exc), code=exc.code.upper(), http_status=400) from exc

    try:
        result = process_quarantined_asset(
            asset_id=quarantined.pk,
            adapter=adapter,
            scanner=scanner,
            validation_policy=config.to_validation_policy(),
            sanitization_policy=None,  # NEVER re-encode legal/evidence documents!
            scan_timeout_seconds=config.scan_timeout_seconds,
            actor=actor,
        )
    except (MediaServiceError, PrivateStorageError) as exc:
        raise DocumentPipelineError(
            "Document processing failed safely.",
            code="DOCUMENT_PROCESSING_FAILED",
            http_status=503,
        ) from exc

    if result.processing_status != MediaProcessingStatus.READY or result.scan_status != MediaScanStatus.CLEAN:
        reason = _latest_reason(result)
        if result.scan_status == MediaScanStatus.INFECTED or reason == "malware_detected":
            raise DocumentPipelineError("Document rejected by malware scanning.", code="MALWARE_DETECTED", http_status=422)
        if reason in {"validation_failed"}:
            raise DocumentPipelineError("Document failed content validation.", code="INVALID_DOCUMENT", http_status=400)
        if reason in {"scanner_unavailable", "scanner_timeout", "scanner_busy", "scanner_error", "scanner_submit_error"}:
            raise DocumentPipelineError("Malware scanning could not be completed safely.", code="MALWARE_SCANNER_ERROR", http_status=503)
        raise DocumentPipelineError("Document could not be processed safely.", code="DOCUMENT_PROCESSING_FAILED", http_status=503)

    if result.sanitized or result.storage_zone != MediaStorageZone.CLEAN or result.visibility != MediaVisibility.PRIVATE:
        raise DocumentPipelineError("Document violated original-byte private storage invariant.", code="DOCUMENT_INTEGRITY_ERROR", http_status=500)

    info = adapter.stat(result.object_ref, zone=MediaStorageZone.CLEAN, compute_digest=True)
    if info.byte_size != result.byte_size or info.sha256_digest != result.sha256_digest:
        raise DocumentPipelineError("Document checksum verification failed.", code="DOCUMENT_INTEGRITY_ERROR", http_status=500)

    return result


# Authorize And Stream Sensitive Document
def authorize_and_stream_sensitive_document(
    *,
    asset: MediaAsset,
    actor,
    expected_purpose: str,
    adapter: MediaStorageAdapter | None = None,
    require_admin_reveal: bool = False,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> PrivateMediaStream:
    """Authorize and stream a private document with fail-closed dual-permission & audit controls."""
    if asset.purpose != expected_purpose or expected_purpose not in PRESERVED_DOCUMENT_PURPOSES:
        raise MediaAssetNotFoundError("Media asset not found.")

    # When reveal is requested by an admin (non-owner), enforce the explicit reveal permission
    # in addition to media.private.view + review/verify permission inside authorize_media_access().
    if require_admin_reveal:
        if actor is None or not getattr(actor, "is_authenticated", False) or not account_can_authenticate(actor):
            raise MediaPermissionDeniedError("Authentication required.")
        if getattr(actor, "is_superuser", False):
            MediaAuditEvent.objects.create(
                asset=asset,
                actor=actor,
                event_type=MediaAuditEventType.ACCESS_DENIED,
                previous_status=asset.processing_status,
                new_status=asset.processing_status,
                scan_status=asset.scan_status,
                metadata={"purpose": asset.purpose, "reason_code": "superuser_bypass_denied"},
            )
            raise MediaAssetNotFoundError("Media asset not found.")
        if VendorMembership.objects.filter(user_id=actor.pk, revoked_at__isnull=True).exists():
            MediaAuditEvent.objects.create(
                asset=asset,
                actor=actor,
                event_type=MediaAuditEventType.ACCESS_DENIED,
                previous_status=asset.processing_status,
                new_status=asset.processing_status,
                scan_status=asset.scan_status,
                metadata={"purpose": asset.purpose, "reason_code": "vendor_affiliated_admin_denied"},
            )
            raise MediaAssetNotFoundError("Media asset not found.")
        reveal_perm = _REVEAL_PERMISSION_BY_PURPOSE[expected_purpose]
        if not has_permission(actor, reveal_perm):
            MediaAuditEvent.objects.create(
                asset=asset,
                actor=actor,
                event_type=MediaAuditEventType.ACCESS_DENIED,
                previous_status=asset.processing_status,
                new_status=asset.processing_status,
                scan_status=asset.scan_status,
                metadata={"purpose": asset.purpose, "reason_code": "reveal_permission_required"},
            )
            raise MediaAssetNotFoundError("Media asset not found.")

    if adapter is None:
        try:
            adapter = get_media_storage_adapter()
        except (KeyConfigurationError, PrivateStorageError) as exc:
            raise MediaAssetUnavailableError("Private media storage is unavailable.") from exc

    # Fail-closed: if MediaAuditEvent insert fails inside authorize_media_access, exception propagates
    # and NO stream is returned.
    return retrieve_private_media_stream(
        asset_id=asset.pk,
        actor=actor,
        adapter=adapter,
        chunk_size=chunk_size,
    )


# Evaluate Warehouse Document Capabilities
def evaluate_warehouse_document_capabilities(settings_obj: object | None = None) -> dict:
    """Return policy-neutral warehouse document capabilities (M11 remains unresolved)."""
    cfg = settings if settings_obj is None else settings_obj
    policy_approved = bool(getattr(cfg, "MEDIA_WAREHOUSE_DOCUMENTS_POLICY_APPROVED", False))
    blockers: list[str] = []
    if not policy_approved:
        blockers.append("warehouse_document_types_unapproved_m11")
    if not str(getattr(cfg, "MEDIA_STORAGE_BACKEND", "")).strip():
        blockers.append("private_storage_unconfigured")
    if not bool(getattr(cfg, "AV_SCANNER_ENABLED", False)):
        blockers.append("malware_scanner_disabled")
    return {
        "policy_approved": policy_approved,
        "policy_blocked": not policy_approved,
        "upload_enabled": False,
        "remove_enabled": False,
        "required_document_types": [],
        "allowed_document_types": [],
        "allowed_actions": [],
        "unavailable_reason": "warehouse_document_policy_unapproved" if not policy_approved else "secure_media_storage_unconfigured",
        "infrastructure_blockers": blockers,
        "blocks_warehouse_approval": False,
    }
