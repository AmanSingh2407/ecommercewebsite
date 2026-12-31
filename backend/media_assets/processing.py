"""Secure media validation, image sanitization & malware-scan orchestration (SPA-12D).

Reuses ``core.security.file_validation``, ``core.security.malware``,
``media_assets.models``, ``media_assets.storage``, and ``media_assets.services``.

Design invariants:
- No REST APIs, no signed URLs, no production fake scanner, no WebP/SVG
  auto-enablement, and no database schema changes.
- Original quarantined objects are NEVER overwritten in place.
- Private legal/evidence documents (KYC, bank, warehouse, return evidence)
  preserve original bytes (no silent image re-encoding).
- Whenever sanitization alters bytes, the final sanitized bytes are re-validated
  and re-scanned independently before becoming READY; a pre-sanitization CLEAN
  verdict is NEVER reused for different bytes.
- Database row locks are NEVER held during external scanner calls; optimistic
  concurrency checks reject stale processing completions and compensate by
  removing any newly promoted target object.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from contextlib import suppress
from dataclasses import dataclass
import hashlib
from io import BytesIO
import threading
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError

from core.security.exceptions import FileValidationError, KeyConfigurationError, PrivateStorageError
from core.security.file_validation import FileValidationPolicy, validate_upload_bytes
from core.security.malware import DisabledMalwareScanner, MalwareScanner, ScanResult, ScanStatus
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
from media_assets.services import MediaLifecycleError, MediaServiceError
from media_assets.storage import MediaStorageAdapter

_PIL_LOCK = threading.Lock()
_MAX_CONCURRENT_SCANS = 4
_SCAN_SLOTS = threading.BoundedSemaphore(_MAX_CONCURRENT_SCANS)
_SCAN_POOL = ThreadPoolExecutor(max_workers=_MAX_CONCURRENT_SCANS, thread_name_prefix="media-scan")
_APPROVED_RASTER_TYPES = frozenset({"image/jpeg", "image/png"})
_PRESERVE_ORIGINAL_PURPOSES = frozenset({
    MediaPurpose.KYC_DOCUMENT,
    MediaPurpose.BANK_DOCUMENT,
    MediaPurpose.WAREHOUSE_DOCUMENT,
    MediaPurpose.RETURN_EVIDENCE,
    MediaPurpose.SUPPORT_ATTACHMENT,
})


# Image Sanitization Policy
@dataclass(frozen=True, slots=True)
class ImageSanitizationPolicy:
    """Explicit caller-supplied raster sanitization constraints (policy-neutral defaults)."""

    allowed_media_types: frozenset[str] = _APPROVED_RASTER_TYPES
    max_width: int = 4096
    max_height: int = 4096
    max_pixels: int = 16_000_000
    max_bytes: int = 10 * 1024 * 1024
    jpeg_quality: int = 90

    def __post_init__(self) -> None:
        unsupported = set(self.allowed_media_types) - _APPROVED_RASTER_TYPES
        if unsupported:
            raise ValueError(f"Unapproved raster formats: {sorted(unsupported)}")
        if not self.allowed_media_types:
            raise ValueError("At least one allowed raster media type is required.")
        if min(self.max_width, self.max_height, self.max_pixels, self.max_bytes) <= 0:
            raise ValueError("Sanitization dimensions, pixel, and byte limits must be positive.")
        if not (1 <= self.jpeg_quality <= 95):
            raise ValueError("jpeg_quality must be between 1 and 95.")


# Sanitized Image Result
@dataclass(frozen=True, slots=True)
class SanitizedImageResult:
    """Immutable metadata and bytes for a freshly re-encoded, metadata-stripped image."""

    data: bytes
    media_type: str
    width: int
    height: int
    byte_size: int
    sha256_digest: str
    metadata_stripped: bool = True


# Clam AV Scanner Contract
@dataclass(frozen=True, slots=True)
class ClamAVScannerContract:
    """Deferred production contract for a future ClamAV ``clamd`` scanner adapter.

    Documents required operational controls without modifying Docker Compose or
    installing unapproved client packages:
    - Stream protocol (``INSTREAM``) over private network socket/TCP with
      explicit connect/read timeouts and bounded chunk size.
    - Health check (``PING -> PONG``) before marking uploads processable.
    - Automated ``freshclam`` signature updates and signature-age alerting.
    - Dedicated container memory budget (~1-2 GiB RAM for signature DB).
    """

    host: str
    port: int = 3310
    timeout_seconds: float = 30.0
    max_stream_bytes: int = 10 * 1024 * 1024

    def build_scanner(self) -> MalwareScanner:
        raise KeyConfigurationError(
            "ClamAV scanner adapter is deferred pending SPA-12A M06 approval and daemon deployment."
        )


# Sanitize Raster Image
def sanitize_raster_image(
    data: bytes,
    *,
    expected_media_type: str | None = None,
    policy: ImageSanitizationPolicy | None = None,
) -> SanitizedImageResult:
    """Decode, orient, strip ALL EXIF/GPS/comments/embedded chunks, and re-encode safely."""
    active = policy or ImageSanitizationPolicy()
    val_policy = FileValidationPolicy(
        allowed_media_types=active.allowed_media_types,
        max_bytes=active.max_bytes,
        max_image_pixels=active.max_pixels,
    )
    with _PIL_LOCK:
        validated = validate_upload_bytes(
            data,
            declared_content_type=expected_media_type,
            policy=val_policy,
        )
        if validated.media_type not in _APPROVED_RASTER_TYPES:
            raise FileValidationError("Only approved raster images may be sanitized.")

        prev_limit = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = active.max_pixels
        try:
            with Image.open(BytesIO(data)) as raw_img:
                if getattr(raw_img, "is_animated", False) or getattr(raw_img, "n_frames", 1) > 1:
                    raise FileValidationError("Animated images are not permitted.")
                oriented = ImageOps.exif_transpose(raw_img)
                width, height = oriented.size
                if (
                    width <= 0
                    or height <= 0
                    or width > active.max_width
                    or height > active.max_height
                    or (width * height) > active.max_pixels
                ):
                    raise FileValidationError("Image dimensions exceed sanitization limits.")

                out = BytesIO()
                if validated.media_type == "image/jpeg":
                    if oriented.mode in ("RGBA", "LA") or (
                        oriented.mode == "P" and "transparency" in oriented.info
                    ):
                        rgba = oriented.convert("RGBA")
                        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
                        canvas.paste(rgba, mask=rgba.split()[3])
                    else:
                        rgb = oriented.convert("RGB")
                        canvas = Image.new("RGB", rgb.size)
                        canvas.paste(rgb)
                    canvas.save(out, format="JPEG", quality=active.jpeg_quality, optimize=True)
                else:
                    if oriented.mode in ("RGBA", "LA") or (
                        oriented.mode == "P" and "transparency" in oriented.info
                    ):
                        rgba = oriented.convert("RGBA")
                        canvas = Image.new("RGBA", rgba.size)
                        canvas.paste(rgba)
                    else:
                        rgb = oriented.convert("RGB")
                        canvas = Image.new("RGB", rgb.size)
                        canvas.paste(rgb)
                    canvas.save(out, format="PNG", optimize=True)
                clean_bytes = out.getvalue()
        except FileValidationError:
            raise
        except Image.DecompressionBombError as exc:
            raise FileValidationError("Image exceeds decompression safety limits.") from exc
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
            raise FileValidationError("Image sanitization failed.") from exc
        finally:
            Image.MAX_IMAGE_PIXELS = prev_limit

        # Re-validate final re-encoded output bytes.
        final_val = validate_upload_bytes(
            clean_bytes,
            declared_content_type=validated.media_type,
            policy=val_policy,
        )
        return SanitizedImageResult(
            data=clean_bytes,
            media_type=final_val.media_type,
            width=width,
            height=height,
            byte_size=final_val.byte_size,
            sha256_digest=final_val.sha256_digest,
            metadata_stripped=True,
        )


# Scan Bytes Fail Closed
def scan_bytes_fail_closed(
    *,
    scanner: MalwareScanner,
    data: bytes,
    media_type: str,
    sha256_digest: str,
    timeout_seconds: float = 30.0,
) -> ScanResult:
    """Invoke ``scanner`` with bounded timeout; NEVER returns CLEAN on error/unknown/disabled."""
    if scanner is None or isinstance(scanner, DisabledMalwareScanner):
        return ScanResult(
            status=ScanStatus.UNSCANNED,
            scanner_name=getattr(scanner, "scanner_name", "disabled"),
            scanned_at=timezone.now(),
            detail="scanner_unavailable",
        )
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive.")

    scanner_id = str(getattr(scanner, "scanner_name", "unknown") or "unknown")[:64]
    if not _SCAN_SLOTS.acquire(blocking=False):
        return ScanResult(
            status=ScanStatus.ERROR,
            scanner_name=scanner_id,
            scanned_at=timezone.now(),
            detail="scanner_busy",
        )

    def _run():
        try:
            return scanner.scan_bytes(data, media_type=media_type, sha256_digest=sha256_digest)
        finally:
            _SCAN_SLOTS.release()

    try:
        future = _SCAN_POOL.submit(_run)
    except Exception:
        _SCAN_SLOTS.release()
        return ScanResult(
            status=ScanStatus.ERROR,
            scanner_name=scanner_id,
            scanned_at=timezone.now(),
            detail="scanner_submit_error",
        )
    try:
        res = future.result(timeout=timeout_seconds)
    except FutureTimeoutError:
        # Note: Python cannot forcibly cancel a running thread; the slot stays
        # occupied until _run() exits so hanging calls cannot spawn unbounded threads.
        future.cancel()
        return ScanResult(
            status=ScanStatus.ERROR,
            scanner_name=scanner_id,
            scanned_at=timezone.now(),
            detail="scanner_timeout",
        )
    except Exception:
        return ScanResult(
            status=ScanStatus.ERROR,
            scanner_name=scanner_id,
            scanned_at=timezone.now(),
            detail="scanner_error",
        )

    if not isinstance(res, ScanResult) or res.status not in set(ScanStatus):
        return ScanResult(
            status=ScanStatus.ERROR,
            scanner_name=scanner_id,
            scanned_at=timezone.now(),
            detail="invalid_scanner_response",
        )
    if not getattr(res, "scanner_name", ""):
        return ScanResult(
            status=ScanStatus.ERROR,
            scanner_name=scanner_id,
            scanned_at=timezone.now(),
            detail="missing_scanner_identity",
        )
    return res


# Audit
def _audit(
    *,
    asset: MediaAsset,
    actor,
    event_type: str,
    prev_status: str = "",
    new_status: str = "",
    scan_status: str = "",
    metadata: dict | None = None,
) -> None:
    MediaAuditEvent.objects.create(
        asset=asset,
        actor=actor,
        event_type=event_type,
        previous_status=prev_status,
        new_status=new_status,
        scan_status=scan_status,
        metadata=metadata or {},
    )


# Fail Or Reject
def _fail_or_reject(
    *,
    asset_id: UUID,
    expected_updated_at,
    target_status: str,
    scan_status: str,
    scanner_name: str,
    actor,
    reason_code: str,
    event_type: str,
) -> MediaAsset:
    with transaction.atomic():
        asset = MediaAsset.objects.select_for_update().filter(pk=asset_id).first()
        if asset is None or asset.processing_status != MediaProcessingStatus.SCANNING or asset.updated_at != expected_updated_at:
            raise MediaLifecycleError("Asset state changed concurrently during processing.")
        prev = asset.processing_status
        asset.processing_status = target_status
        asset.scan_status = scan_status
        if scan_status != MediaScanStatus.PENDING:
            asset.scanned_at = timezone.now()
        if scanner_name:
            asset.scanner_name = scanner_name[:64]
        asset.save()
        _audit(
            asset=asset,
            actor=actor,
            event_type=event_type,
            prev_status=prev,
            new_status=target_status,
            scan_status=scan_status,
            metadata={"reason_code": reason_code[:64]},
        )
        return asset


# Process Quarantined Asset
def process_quarantined_asset(
    *,
    asset_id: UUID,
    adapter: MediaStorageAdapter,
    scanner: MalwareScanner,
    validation_policy: FileValidationPolicy,
    sanitization_policy: ImageSanitizationPolicy | None = None,
    scan_timeout_seconds: float = 30.0,
    actor=None,
) -> MediaAsset:
    """Validate, scan, optionally sanitize+rescan, and promote a quarantined asset.

    Returns the final ``READY`` ``MediaAsset`` (for sanitized images, a new
    immutable child ``MediaAsset`` linked via ``replaces=source_asset`` while
    leaving the original quarantined object untouched), or the updated
    ``QUARANTINED``/``REJECTED``/``FAILED`` source asset on fail-closed outcomes.
    """
    # Phase 1: short atomic claim (no DB lock held during scanner/Pillow I/O).
    with transaction.atomic():
        asset = MediaAsset.objects.select_for_update().filter(pk=asset_id).first()
        if asset is None:
            raise MediaServiceError("Media asset not found.", code="not_found")
        if asset.processing_status != MediaProcessingStatus.QUARANTINED:
            raise MediaLifecycleError(
                f"Only QUARANTINED assets can be processed (got {asset.processing_status})."
            )
        if asset.storage_zone != MediaStorageZone.QUARANTINE:
            raise MediaLifecycleError("Asset storage zone must be QUARANTINE.")
        prev_status = asset.processing_status
        asset.processing_status = MediaProcessingStatus.SCANNING
        asset.save(update_fields=["processing_status", "updated_at"])
        _audit(
            asset=asset,
            actor=actor,
            event_type=MediaAuditEventType.SCAN_STARTED,
            prev_status=prev_status,
            new_status=MediaProcessingStatus.SCANNING,
            scan_status=asset.scan_status,
        )
        snap = {
            "id": asset.pk,
            "object_ref": asset.object_ref,
            "expected_digest": asset.sha256_digest,
            "expected_size": asset.byte_size,
            "visibility": asset.visibility,
            "purpose": asset.purpose,
            "media_type": asset.media_type,
            "owner_scope": asset.owner_scope,
            "owner_user_id": asset.owner_user_id,
            "owner_vendor_id": asset.owner_vendor_id,
            "updated_at": asset.updated_at,
        }

    # Phase 2: perform storage read, magic-byte validation, scan #1, optional
    # image sanitization + scan #2, and final promotion outside DB row locks.
    # On any failure, fail closed (QUARANTINED/REJECTED/FAILED) and never publish.
    try:
        raw_bytes = adapter.read_bytes(
            snap["object_ref"],
            zone=MediaStorageZone.QUARANTINE,
            expected_digest=snap["expected_digest"] or None,
        )
    except PrivateStorageError:
        return _fail_or_reject(
            asset_id=snap["id"],
            expected_updated_at=snap["updated_at"],
            target_status=MediaProcessingStatus.FAILED,
            scan_status=MediaScanStatus.ERROR,
            scanner_name="",
            actor=actor,
            reason_code="storage_read_or_checksum_failed",
            event_type=MediaAuditEventType.ASSET_FAILED,
        )

    if snap["expected_size"] is not None and len(raw_bytes) != snap["expected_size"]:
        return _fail_or_reject(
            asset_id=snap["id"],
            expected_updated_at=snap["updated_at"],
            target_status=MediaProcessingStatus.FAILED,
            scan_status=MediaScanStatus.ERROR,
            scanner_name="",
            actor=actor,
            reason_code="byte_size_mismatch",
            event_type=MediaAuditEventType.ASSET_FAILED,
        )

    try:
        orig_val = validate_upload_bytes(
            raw_bytes,
            declared_content_type=snap["media_type"] or None,
            policy=validation_policy,
        )
    except FileValidationError:
        return _fail_or_reject(
            asset_id=snap["id"],
            expected_updated_at=snap["updated_at"],
            target_status=MediaProcessingStatus.REJECTED,
            scan_status=MediaScanStatus.UNSCANNED,
            scanner_name="",
            actor=actor,
            reason_code="validation_failed",
            event_type=MediaAuditEventType.ASSET_REJECTED,
        )

    scan1 = scan_bytes_fail_closed(
        scanner=scanner,
        data=raw_bytes,
        media_type=orig_val.media_type,
        sha256_digest=orig_val.sha256_digest,
        timeout_seconds=scan_timeout_seconds,
    )
    if scan1.status == ScanStatus.INFECTED:
        return _fail_or_reject(
            asset_id=snap["id"],
            expected_updated_at=snap["updated_at"],
            target_status=MediaProcessingStatus.REJECTED,
            scan_status=MediaScanStatus.INFECTED,
            scanner_name=scan1.scanner_name,
            actor=actor,
            reason_code="malware_detected",
            event_type=MediaAuditEventType.ASSET_REJECTED,
        )
    if scan1.status == ScanStatus.UNSCANNED:
        return _fail_or_reject(
            asset_id=snap["id"],
            expected_updated_at=snap["updated_at"],
            target_status=MediaProcessingStatus.QUARANTINED,
            scan_status=MediaScanStatus.UNSCANNED,
            scanner_name=scan1.scanner_name,
            actor=actor,
            reason_code="scanner_unavailable",
            event_type=MediaAuditEventType.SCAN_RESULT_RECORDED,
        )
    if scan1.status != ScanStatus.CLEAN:
        return _fail_or_reject(
            asset_id=snap["id"],
            expected_updated_at=snap["updated_at"],
            target_status=MediaProcessingStatus.FAILED,
            scan_status=MediaScanStatus.ERROR,
            scanner_name=scan1.scanner_name,
            actor=actor,
            reason_code=scan1.detail or "scanner_error",
            event_type=MediaAuditEventType.ASSET_FAILED,
        )

    # Determine whether sanitization is required (never silently rewrite KYC/bank/warehouse/return bytes).
    preserve_original = snap["purpose"] in _PRESERVE_ORIGINAL_PURPOSES
    needs_sanitize = (not preserve_original) and (
        snap["visibility"] == MediaVisibility.PUBLIC or orig_val.media_type in _APPROVED_RASTER_TYPES
    )
    target_zone = (
        MediaStorageZone.PUBLIC
        if snap["visibility"] == MediaVisibility.PUBLIC
        else MediaStorageZone.CLEAN
    )

    if not needs_sanitize:
        if snap["visibility"] == MediaVisibility.PUBLIC:
            return _fail_or_reject(
                asset_id=snap["id"],
                expected_updated_at=snap["updated_at"],
                target_status=MediaProcessingStatus.REJECTED,
                scan_status=MediaScanStatus.CLEAN,
                scanner_name=scan1.scanner_name,
                actor=actor,
                reason_code="public_asset_requires_sanitization",
                event_type=MediaAuditEventType.ASSET_REJECTED,
            )
        # Promote unchanged original private document to CLEAN.
        adapter.promote(
            snap["object_ref"],
            source_zone=MediaStorageZone.QUARANTINE,
            target_zone=MediaStorageZone.CLEAN,
            expected_digest=orig_val.sha256_digest,
            scan_result=scan1,
            sanitized=False,
        )
        try:
            with transaction.atomic():
                asset = MediaAsset.objects.select_for_update().filter(pk=snap["id"]).first()
                if asset is None or asset.processing_status != MediaProcessingStatus.SCANNING or asset.updated_at != snap["updated_at"]:
                    raise MediaLifecycleError("Asset changed concurrently during promotion.")
                asset.storage_zone = MediaStorageZone.CLEAN
                asset.media_type = orig_val.media_type
                asset.byte_size = orig_val.byte_size
                asset.sha256_digest = orig_val.sha256_digest
                asset.scan_status = MediaScanStatus.CLEAN
                asset.scanner_name = scan1.scanner_name[:64]
                asset.scanned_at = scan1.scanned_at or timezone.now()
                asset.processing_status = MediaProcessingStatus.READY
                asset.save()
                _audit(
                    asset=asset,
                    actor=actor,
                    event_type=MediaAuditEventType.MARKED_READY,
                    prev_status=MediaProcessingStatus.SCANNING,
                    new_status=MediaProcessingStatus.READY,
                    scan_status=MediaScanStatus.CLEAN,
                    metadata={"zone": MediaStorageZone.CLEAN, "byte_size": orig_val.byte_size},
                )
                return asset
        except Exception:
            # Compensation: never leave clean object orphaned if DB commit failed.
            with suppress(PrivateStorageError, OSError):
                adapter.delete(snap["object_ref"], zone=MediaStorageZone.CLEAN)
            raise

    # Sanitize raster image -> create NEW immutable sanitized artifact & RESCAN before promotion!
    if sanitization_policy is None:
        return _fail_or_reject(
            asset_id=snap["id"],
            expected_updated_at=snap["updated_at"],
            target_status=MediaProcessingStatus.FAILED,
            scan_status=MediaScanStatus.CLEAN,
            scanner_name=scan1.scanner_name,
            actor=actor,
            reason_code="sanitization_policy_missing",
            event_type=MediaAuditEventType.ASSET_FAILED,
        )
    try:
        san = sanitize_raster_image(
            raw_bytes,
            expected_media_type=orig_val.media_type,
            policy=sanitization_policy,
        )
    except FileValidationError:
        return _fail_or_reject(
            asset_id=snap["id"],
            expected_updated_at=snap["updated_at"],
            target_status=MediaProcessingStatus.REJECTED,
            scan_status=MediaScanStatus.CLEAN,
            scanner_name=scan1.scanner_name,
            actor=actor,
            reason_code="sanitization_failed",
            event_type=MediaAuditEventType.ASSET_REJECTED,
        )

    # Mandatory rescan bound to the exact SANITIZED bytes & SHA-256!
    scan2 = scan_bytes_fail_closed(
        scanner=scanner,
        data=san.data,
        media_type=san.media_type,
        sha256_digest=san.sha256_digest,
        timeout_seconds=scan_timeout_seconds,
    )
    if scan2.status != ScanStatus.CLEAN:
        return _fail_or_reject(
            asset_id=snap["id"],
            expected_updated_at=snap["updated_at"],
            target_status=MediaProcessingStatus.REJECTED if scan2.status == ScanStatus.INFECTED else MediaProcessingStatus.FAILED,
            scan_status=scan2.status.value,
            scanner_name=scan2.scanner_name,
            actor=actor,
            reason_code="sanitized_artifact_scan_failed",
            event_type=MediaAuditEventType.ASSET_REJECTED if scan2.status == ScanStatus.INFECTED else MediaAuditEventType.ASSET_FAILED,
        )

    # Stage sanitized bytes into quarantine under a brand-new immutable ref, then promote.
    staged = adapter.put_quarantine_stream(BytesIO(san.data), max_bytes=sanitization_policy.max_bytes)
    try:
        promoted = adapter.promote(
            staged.object_ref,
            source_zone=MediaStorageZone.QUARANTINE,
            target_zone=target_zone,
            expected_digest=san.sha256_digest,
            scan_result=scan2,
            sanitized=True,
        )
    except Exception:
        with suppress(PrivateStorageError, OSError):
            adapter.delete(staged.object_ref, zone=MediaStorageZone.QUARANTINE)
        raise

    # Phase 3: atomic DB swap (create derived READY MediaAsset; original quarantine row preserved!)
    try:
        with transaction.atomic():
            src = MediaAsset.objects.select_for_update().filter(pk=snap["id"]).first()
            if src is None or src.processing_status != MediaProcessingStatus.SCANNING or src.updated_at != snap["updated_at"]:
                raise MediaLifecycleError("Source asset changed concurrently during processing.")

            derived = MediaAsset.objects.create(
                object_ref=promoted.object_ref,
                storage_provider=adapter.provider_name,
                storage_zone=target_zone,
                purpose=snap["purpose"],
                visibility=snap["visibility"],
                owner_scope=snap["owner_scope"],
                owner_user_id=snap["owner_user_id"],
                owner_vendor_id=snap["owner_vendor_id"],
                media_type=san.media_type,
                byte_size=san.byte_size,
                width=san.width,
                height=san.height,
                sha256_digest=san.sha256_digest,
                scan_status=MediaScanStatus.CLEAN,
                scanner_name=scan2.scanner_name[:64],
                scanned_at=scan2.scanned_at or timezone.now(),
                processing_status=MediaProcessingStatus.READY,
                sanitized=True,
                metadata_stripped=True,
                replaces=src,
            )
            src.processing_status = MediaProcessingStatus.DISPOSAL_PENDING
            src.scan_status = MediaScanStatus.CLEAN
            src.scanner_name = scan1.scanner_name[:64]
            src.scanned_at = scan1.scanned_at or timezone.now()
            src.replaced_at = timezone.now()
            src.disposal_requested_at = timezone.now()
            src.save()

            _audit(
                asset=src,
                actor=actor,
                event_type=MediaAuditEventType.ASSET_REPLACED,
                prev_status=MediaProcessingStatus.SCANNING,
                new_status=MediaProcessingStatus.DISPOSAL_PENDING,
                scan_status=MediaScanStatus.CLEAN,
                metadata={"reason_code": "sanitized_derivative_created"},
            )
            _audit(
                asset=derived,
                actor=actor,
                event_type=MediaAuditEventType.MARKED_READY,
                new_status=MediaProcessingStatus.READY,
                scan_status=MediaScanStatus.CLEAN,
                metadata={
                    "zone": target_zone,
                    "byte_size": san.byte_size,
                    "exif_stripped": True,
                    "width": san.width,
                    "height": san.height,
                },
            )
            return derived
    except (IntegrityError, Exception):
        with suppress(PrivateStorageError, OSError):
            adapter.delete(promoted.object_ref, zone=target_zone)
        raise
