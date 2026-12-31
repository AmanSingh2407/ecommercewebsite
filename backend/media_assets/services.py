"""Internal provider-independent media lifecycle & cleanup-planning services (SPA-12C).

Important boundaries:
- No REST APIs, no signed URL minting, no malware scanner execution, and no
  image sanitization pipeline in this phase.
- Newly stored objects ALWAYS remain QUARANTINED / scan_status=PENDING.
- PostgreSQL transactions do NOT make external storage atomic; compensation
  cleans up quarantined objects if the DB write fails.
- Existing READY assets are preserved intact until replacements complete
  validation, scanning, and sanitization in subsequent phases.
"""

from __future__ import annotations

from contextlib import suppress
from datetime import datetime, timedelta
from typing import BinaryIO
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.security.exceptions import PrivateStorageError
from media_assets.models import (
    MediaAsset,
    MediaAuditEvent,
    MediaAuditEventType,
    MediaOwnerScope,
    MediaProcessingStatus,
    MediaPurpose,
    MediaScanStatus,
    MediaStorageZone,
    MediaVisibility,
)
from media_assets.storage import MediaObjectInfo, MediaStorageAdapter

_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    MediaProcessingStatus.PENDING_UPLOAD: frozenset({
        MediaProcessingStatus.QUARANTINED,
        MediaProcessingStatus.FAILED,
        MediaProcessingStatus.DISPOSAL_PENDING,
    }),
    MediaProcessingStatus.QUARANTINED: frozenset({
        MediaProcessingStatus.SCANNING,
        MediaProcessingStatus.REJECTED,
        MediaProcessingStatus.FAILED,
        MediaProcessingStatus.DISPOSAL_PENDING,
    }),
    MediaProcessingStatus.SCANNING: frozenset({
        MediaProcessingStatus.READY,
        MediaProcessingStatus.REJECTED,
        MediaProcessingStatus.FAILED,
        MediaProcessingStatus.DISPOSAL_PENDING,
    }),
    MediaProcessingStatus.READY: frozenset({
        MediaProcessingStatus.DISPOSAL_PENDING,
    }),
    MediaProcessingStatus.REJECTED: frozenset({
        MediaProcessingStatus.DISPOSAL_PENDING,
    }),
    MediaProcessingStatus.FAILED: frozenset({
        MediaProcessingStatus.DISPOSAL_PENDING,
    }),
    MediaProcessingStatus.DISPOSAL_PENDING: frozenset({
        MediaProcessingStatus.DISPOSED,
    }),
    MediaProcessingStatus.DISPOSED: frozenset(),
}


# Media Service Error
class MediaServiceError(Exception):
    """Safe domain error for internal media lifecycle operations."""

    def __init__(self, message: str, *, code: str = "media_error"):
        super().__init__(message)
        self.code = code


# Media Ownership Error
class MediaOwnershipError(MediaServiceError):
    def __init__(self, message: str):
        super().__init__(message, code="ownership_mismatch")


# Media Lifecycle Error
class MediaLifecycleError(MediaServiceError):
    def __init__(self, message: str):
        super().__init__(message, code="invalid_transition")


def _mask_ref(ref: str) -> str:
    return (ref[:8] + "...") if len(ref) > 8 else "***"


# Validate Ownership
def _validate_ownership(*, owner_scope: str, owner_user, owner_vendor) -> None:
    if owner_scope not in MediaOwnerScope.values:
        raise MediaServiceError("Invalid owner_scope.", code="invalid_scope")
    if owner_scope == MediaOwnerScope.USER:
        if owner_user is None or owner_vendor is not None:
            raise MediaOwnershipError("USER scope requires owner_user and forbids owner_vendor.")
    elif owner_scope == MediaOwnerScope.VENDOR:
        if owner_vendor is None:
            raise MediaOwnershipError("VENDOR scope requires owner_vendor.")
    elif owner_scope == MediaOwnerScope.PLATFORM:
        if owner_vendor is not None:
            raise MediaOwnershipError("PLATFORM scope forbids owner_vendor.")


# Store Quarantined Upload
def store_quarantined_upload(
    *,
    adapter: MediaStorageAdapter,
    stream: BinaryIO,
    purpose: str,
    visibility: str,
    owner_scope: str,
    actor=None,
    owner_user=None,
    owner_vendor=None,
    media_type: str = "",
    replaces_asset_id: UUID | None = None,
    max_bytes: int | None = None,
) -> MediaAsset:
    """Stream an upload into QUARANTINE and record metadata + append-only audit events.

    Compensates by deleting the quarantined object if the DB transaction fails.
    Never marks newly uploaded objects CLEAN or READY.
    """
    if purpose not in MediaPurpose.values:
        raise MediaServiceError("Invalid media purpose.", code="invalid_purpose")
    if visibility not in MediaVisibility.values:
        raise MediaServiceError("Invalid media visibility.", code="invalid_visibility")
    _validate_ownership(owner_scope=owner_scope, owner_user=owner_user, owner_vendor=owner_vendor)

    # Pre-validate replacement ownership before streaming bytes.
    if replaces_asset_id is not None:
        orig_check = MediaAsset.objects.filter(pk=replaces_asset_id).first()
        if orig_check is None:
            raise MediaServiceError("Original asset to replace was not found.", code="not_found")
        _assert_replacement_compatible(
            orig=orig_check,
            owner_scope=owner_scope,
            owner_user=owner_user,
            owner_vendor=owner_vendor,
            purpose=purpose,
        )

    stored = adapter.put_quarantine_stream(stream, max_bytes=max_bytes)
    try:
        with transaction.atomic():
            orig = None
            if replaces_asset_id is not None:
                orig = MediaAsset.objects.select_for_update().filter(pk=replaces_asset_id).first()
                if orig is None:
                    raise MediaServiceError("Original asset to replace was not found.", code="not_found")
                _assert_replacement_compatible(
                    orig=orig,
                    owner_scope=owner_scope,
                    owner_user=owner_user,
                    owner_vendor=owner_vendor,
                    purpose=purpose,
                )
                if MediaAsset.objects.filter(replaces_id=orig.pk).exists():
                    raise MediaLifecycleError("Original asset already has a pending or completed replacement.")

            asset = MediaAsset.objects.create(
                object_ref=stored.object_ref,
                storage_provider=adapter.provider_name,
                storage_zone=MediaStorageZone.QUARANTINE,
                purpose=purpose,
                visibility=visibility,
                owner_scope=owner_scope,
                owner_user=owner_user,
                owner_vendor=owner_vendor,
                media_type=(media_type or "").strip().lower(),
                byte_size=stored.byte_size,
                sha256_digest=stored.sha256_digest,
                scan_status=MediaScanStatus.PENDING,
                processing_status=MediaProcessingStatus.QUARANTINED,
                sanitized=False,
                metadata_stripped=False,
                replaces=orig,
            )
            MediaAuditEvent.objects.create(
                asset=asset,
                actor=actor,
                event_type=MediaAuditEventType.ASSET_CREATED,
                new_status=MediaProcessingStatus.QUARANTINED,
                scan_status=MediaScanStatus.PENDING,
                metadata={"byte_size": stored.byte_size, "provider": adapter.provider_name},
            )
            MediaAuditEvent.objects.create(
                asset=asset,
                actor=actor,
                event_type=MediaAuditEventType.UPLOAD_QUARANTINED,
                previous_status=MediaProcessingStatus.PENDING_UPLOAD,
                new_status=MediaProcessingStatus.QUARANTINED,
                scan_status=MediaScanStatus.PENDING,
                metadata={"zone": MediaStorageZone.QUARANTINE},
            )
            return asset
    except Exception:
        # Compensation: remove orphaned quarantined object when DB commit fails.
        with suppress(PrivateStorageError, OSError):
            adapter.delete(stored.object_ref, zone=MediaStorageZone.QUARANTINE)
        raise


# Assert Replacement Compatible
def _assert_replacement_compatible(*, orig: MediaAsset, owner_scope: str, owner_user, owner_vendor, purpose: str) -> None:
    if orig.processing_status == MediaProcessingStatus.DISPOSED:
        raise MediaLifecycleError("Cannot replace a disposed asset.")
    if orig.owner_scope != owner_scope or orig.purpose != purpose:
        raise MediaOwnershipError("Replacement ownership scope and purpose must match the original asset.")
    if orig.owner_scope == MediaOwnerScope.VENDOR and orig.owner_vendor_id != getattr(owner_vendor, "pk", None):
        raise MediaOwnershipError("Cross-vendor asset replacement is denied.")
    if orig.owner_scope == MediaOwnerScope.USER and orig.owner_user_id != getattr(owner_user, "pk", None):
        raise MediaOwnershipError("Cross-user asset replacement is denied.")


# Verify Asset Integrity
def verify_asset_integrity(*, adapter: MediaStorageAdapter, asset_id: UUID) -> MediaObjectInfo:
    """Verify stored object exists and matches database byte size & SHA-256 checksum."""
    asset = MediaAsset.objects.filter(pk=asset_id).first()
    if asset is None:
        raise MediaServiceError("Media asset not found.", code="not_found")
    if asset.storage_zone == MediaStorageZone.DISPOSED:
        raise MediaLifecycleError("Disposed asset has no active storage object.")
    info = adapter.stat(asset.object_ref, zone=MediaStorageZone(asset.storage_zone), compute_digest=True)
    if asset.byte_size is not None and info.byte_size != asset.byte_size:
        raise MediaServiceError("Stored object byte size mismatch.", code="integrity_mismatch")
    if asset.sha256_digest and info.sha256_digest != asset.sha256_digest:
        raise MediaServiceError("Stored object checksum mismatch.", code="integrity_mismatch")
    return info


# Transition Asset Status
@transaction.atomic
def transition_asset_status(
    *,
    asset_id: UUID,
    target_status: str,
    actor=None,
    scan_status: str | None = None,
    scanner_name: str | None = None,
    sanitized: bool | None = None,
    metadata_stripped: bool | None = None,
    storage_zone: str | None = None,
    media_type: str | None = None,
    width: int | None = None,
    height: int | None = None,
    reason_code: str = "",
) -> MediaAsset:
    """Apply a strictly allowlisted lifecycle transition with append-only audit trail."""
    asset = MediaAsset.objects.select_for_update().filter(pk=asset_id).first()
    if asset is None:
        raise MediaServiceError("Media asset not found.", code="not_found")
    if target_status not in _ALLOWED_TRANSITIONS.get(asset.processing_status, frozenset()):
        raise MediaLifecycleError(f"Transition {asset.processing_status} -> {target_status} is not allowed.")

    prev_status = asset.processing_status
    if scan_status is not None:
        if scan_status not in MediaScanStatus.values:
            raise MediaServiceError("Invalid scan_status.", code="invalid_scan_status")
        asset.scan_status = scan_status
        if scan_status != MediaScanStatus.PENDING:
            asset.scanned_at = timezone.now()
    if scanner_name is not None:
        asset.scanner_name = scanner_name.strip()[:64]
    if sanitized is not None:
        asset.sanitized = bool(sanitized)
    if metadata_stripped is not None:
        asset.metadata_stripped = bool(metadata_stripped)
    if storage_zone is not None:
        asset.storage_zone = storage_zone
    if media_type is not None:
        asset.media_type = media_type.strip().lower()
    if width is not None:
        asset.width = width
    if height is not None:
        asset.height = height

    if target_status == MediaProcessingStatus.READY:
        if asset.scan_status != MediaScanStatus.CLEAN:
            raise MediaLifecycleError("Asset cannot become READY without CLEAN malware scan status.")
        if asset.visibility == MediaVisibility.PUBLIC and not asset.sanitized:
            raise MediaLifecycleError("Public asset cannot become READY without sanitization.")

    if target_status == MediaProcessingStatus.DISPOSED:
        asset.disposed_at = timezone.now()
        asset.storage_zone = MediaStorageZone.DISPOSED

    asset.processing_status = target_status
    try:
        asset.save()
    except IntegrityError as exc:
        raise MediaLifecycleError(f"Database lifecycle constraint rejected transition: {exc}") from exc

    event_map = {
        MediaProcessingStatus.SCANNING: MediaAuditEventType.SCAN_STARTED,
        MediaProcessingStatus.READY: MediaAuditEventType.MARKED_READY,
        MediaProcessingStatus.REJECTED: MediaAuditEventType.ASSET_REJECTED,
        MediaProcessingStatus.FAILED: MediaAuditEventType.ASSET_FAILED,
        MediaProcessingStatus.DISPOSAL_PENDING: MediaAuditEventType.DISPOSAL_REQUESTED,
        MediaProcessingStatus.DISPOSED: MediaAuditEventType.ASSET_DISPOSED,
    }
    meta = {}
    if reason_code:
        meta["reason_code"] = reason_code.strip()[:64]
    MediaAuditEvent.objects.create(
        asset=asset,
        actor=actor,
        event_type=event_map.get(target_status, MediaAuditEventType.SCAN_RESULT_RECORDED),
        previous_status=prev_status,
        new_status=target_status,
        scan_status=asset.scan_status,
        metadata=meta,
    )
    return asset


# Request Asset Disposal
@transaction.atomic
def request_asset_disposal(*, asset_id: UUID, actor=None, reason_code: str = "") -> MediaAsset:
    """Request disposal while respecting ``retain_until`` (never deletes files directly)."""
    asset = MediaAsset.objects.select_for_update().filter(pk=asset_id).first()
    if asset is None:
        raise MediaServiceError("Media asset not found.", code="not_found")
    now = timezone.now()
    if asset.retain_until is not None and asset.retain_until > now:
        raise MediaLifecycleError("Asset cannot be disposed before its retain_until timestamp.")
    asset.disposal_requested_at = now
    asset.save(update_fields=["disposal_requested_at", "updated_at"])
    return transition_asset_status(
        asset_id=asset.pk,
        target_status=MediaProcessingStatus.DISPOSAL_PENDING,
        actor=actor,
        reason_code=reason_code,
    )


# Plan Orphan Cleanup
def plan_orphan_cleanup(
    *,
    adapter: MediaStorageAdapter,
    grace_seconds: int = 86400,
    as_of: datetime | None = None,
) -> dict:
    """Read-only orphan & consistency planner (dry-run only; never deletes objects)."""
    if grace_seconds < 0:
        raise MediaServiceError("grace_seconds cannot be negative.", code="invalid_argument")
    now = as_of or timezone.now()
    cutoff = now - timedelta(seconds=grace_seconds)

    cleanup_states = (
        MediaProcessingStatus.QUARANTINED,
        MediaProcessingStatus.FAILED,
        MediaProcessingStatus.REJECTED,
        MediaProcessingStatus.DISPOSAL_PENDING,
    )
    all_assets = list(MediaAsset.objects.all())
    by_ref = {a.object_ref: a for a in all_assets}

    eligible_db: list[dict] = []
    retained_excluded = 0
    active_excluded = 0
    missing_storage: list[dict] = []

    for a in all_assets:
        if a.processing_status in (
            MediaProcessingStatus.READY,
            MediaProcessingStatus.SCANNING,
            MediaProcessingStatus.PENDING_UPLOAD,
        ):
            active_excluded += 1
        elif a.processing_status in cleanup_states:
            if a.retain_until is not None and a.retain_until > now:
                retained_excluded += 1
            elif a.created_at <= cutoff:
                eligible_db.append({
                    "asset_id": str(a.pk),
                    "ref_prefix": _mask_ref(a.object_ref),
                    "status": a.processing_status,
                    "zone": a.storage_zone,
                })
        if (
            a.storage_provider == adapter.provider_name
            and a.processing_status != MediaProcessingStatus.DISPOSED
            and a.storage_zone in (
                MediaStorageZone.QUARANTINE,
                MediaStorageZone.CLEAN,
                MediaStorageZone.PUBLIC,
            )
        ):
            if not adapter.exists(a.object_ref, zone=MediaStorageZone(a.storage_zone)):
                missing_storage.append({
                    "asset_id": str(a.pk),
                    "ref_prefix": _mask_ref(a.object_ref),
                    "zone": a.storage_zone,
                })

    untracked: list[dict] = []
    for zone in (MediaStorageZone.QUARANTINE, MediaStorageZone.CLEAN, MediaStorageZone.PUBLIC):
        for ref in adapter.iter_refs(zone):
            if ref not in by_ref:
                untracked.append({"ref_prefix": _mask_ref(ref), "zone": zone.value})

    return {
        "dry_run": True,
        "deletion_enabled": False,
        "as_of": now.isoformat(),
        "grace_seconds": grace_seconds,
        "active_excluded_count": active_excluded,
        "retained_excluded_count": retained_excluded,
        "eligible_db_count": len(eligible_db),
        "eligible_db_candidates": eligible_db,
        "untracked_storage_count": len(untracked),
        "untracked_storage_objects": untracked,
        "missing_storage_count": len(missing_storage),
        "missing_storage_objects": missing_storage,
    }
