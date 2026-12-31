"""Shared fail-closed media pipeline for Account Profile Pictures & Seller Store Media (SPA-12F).

Key security invariants:
- No unapproved production limits, formats, TTLs, or storage/AV backends are hardcoded.
- Direct public storage delivery stays DISABLED (all SPA-12F assets use
  ``visibility=PRIVATE`` and ``storage_zone=CLEAN`` and are streamed only through
  authorized application endpoints after live DB eligibility checks).
- Raster uploads are ALWAYS quarantined -> validated -> scanned (#1) -> sanitized
  (EXIF/metadata stripped, re-encoded) -> re-validated -> rescanned (#2 on final
  SHA-256) -> promoted to CLEAN -> integrity-checked -> associated atomically.
- Business-level replacement is cleanly separated from sanitized derivative lineage
  (new uploads pass ``replaces_asset_id=None``).
- No permanent object deletion while SPA-12A M07 remains unresolved.
- No fake production malware scanner is ever instantiated.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import BinaryIO
from uuid import UUID

from django.conf import settings
from django.utils import timezone

from core.security.exceptions import KeyConfigurationError, PrivateStorageError
from core.security.file_validation import FileValidationPolicy
from core.security.malware import MalwareScanner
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
from media_assets.processing import ImageSanitizationPolicy, process_quarantined_asset
from media_assets.services import MediaServiceError, store_quarantined_upload
from media_assets.storage import DEFAULT_CHUNK_SIZE, MediaStorageAdapter, get_media_storage_adapter

_APPROVED_RASTER_TYPES = frozenset({"image/jpeg", "image/png"})
_EXT_BY_MEDIA_TYPE: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
}

PUBLIC_STOREFRONT_ALLOWED_PURPOSES = frozenset({
    MediaPurpose.STORE_LOGO,
    MediaPurpose.STORE_BANNER,
})


# Media Pipeline Error
class MediaPipelineError(Exception):
    """Safe client-facing domain error with explicit HTTP status mapping."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "MEDIA_ERROR",
        http_status: int = 400,
        blockers: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.blockers = list(blockers or [])


# Image Media Spec
@dataclass(frozen=True, slots=True)
class ImageMediaSpec:
    purpose: str
    owner_scope: str
    setting_prefix: str
    authorized_url: str


PROFILE_PICTURE_SPEC = ImageMediaSpec(
    purpose=MediaPurpose.PROFILE_PICTURE,
    owner_scope=MediaOwnerScope.USER,
    setting_prefix="MEDIA_PROFILE_PICTURE",
    authorized_url="/api/v1/accounts/profile-picture/content/",
)
STORE_LOGO_SPEC = ImageMediaSpec(
    purpose=MediaPurpose.STORE_LOGO,
    owner_scope=MediaOwnerScope.VENDOR,
    setting_prefix="MEDIA_STORE_LOGO",
    authorized_url="/api/v1/vendor/store-profile/logo/content/",
)
STORE_BANNER_SPEC = ImageMediaSpec(
    purpose=MediaPurpose.STORE_BANNER,
    owner_scope=MediaOwnerScope.VENDOR,
    setting_prefix="MEDIA_STORE_BANNER",
    authorized_url="/api/v1/vendor/store-profile/banner/content/",
)


# Media Pipeline Policy
@dataclass(frozen=True, slots=True)
class MediaPipelinePolicy:
    allowed_media_types: frozenset[str]
    max_bytes: int
    max_width: int
    max_height: int
    max_pixels: int
    scan_timeout_seconds: float
    jpeg_quality: int = 90

    def to_validation_policy(self) -> FileValidationPolicy:
        return FileValidationPolicy(
            allowed_media_types=self.allowed_media_types,
            max_bytes=self.max_bytes,
            max_image_pixels=self.max_pixels,
        )

    def to_sanitization_policy(self) -> ImageSanitizationPolicy:
        return ImageSanitizationPolicy(
            allowed_media_types=self.allowed_media_types,
            max_width=self.max_width,
            max_height=self.max_height,
            max_pixels=self.max_pixels,
            max_bytes=self.max_bytes,
            jpeg_quality=self.jpeg_quality,
        )


# Image Stream Response
@dataclass(frozen=True, slots=True)
class ImageStreamResponse:
    stream: Iterator[bytes]
    content_type: str
    byte_size: int
    headers: dict[str, str]


# Read Positive Int
def _read_positive_int(settings_obj: object, name: str) -> int:
    raw = getattr(settings_obj, name, 0)
    if isinstance(raw, bool):
        return 0
    try:
        val = int(raw or 0)
    except (TypeError, ValueError):
        return 0
    return val if val > 0 else 0


# Load Image Media Policy
def load_image_media_policy(
    spec: ImageMediaSpec,
    settings_obj: object | None = None,
) -> tuple[MediaPipelinePolicy | None, list[str]]:
    """Read explicit policy settings without inventing unapproved production defaults."""
    cfg = settings if settings_obj is None else settings_obj
    blockers: list[str] = []

    raw_types = getattr(cfg, "MEDIA_ALLOWED_IMAGE_TYPES", ()) or ()
    allowed = frozenset(
        str(t).strip().lower() for t in raw_types if str(t).strip()
    )
    if not allowed:
        blockers.append("media_allowed_types_unconfigured")
    elif not allowed.issubset(_APPROVED_RASTER_TYPES):
        blockers.append("media_allowed_types_unapproved")

    max_bytes = _read_positive_int(cfg, f"{spec.setting_prefix}_MAX_BYTES")
    max_width = _read_positive_int(cfg, f"{spec.setting_prefix}_MAX_WIDTH")
    max_height = _read_positive_int(cfg, f"{spec.setting_prefix}_MAX_HEIGHT")
    max_pixels = _read_positive_int(cfg, f"{spec.setting_prefix}_MAX_PIXELS")
    scan_timeout = _read_positive_int(cfg, "MEDIA_SCAN_TIMEOUT_SECONDS")
    jpeg_quality = _read_positive_int(cfg, "MEDIA_JPEG_QUALITY") or 90
    if not (1 <= jpeg_quality <= 95):
        jpeg_quality = 90

    if not max_bytes or not max_width or not max_height or not max_pixels:
        blockers.append("media_limits_unconfigured")
    if not scan_timeout:
        blockers.append("scan_timeout_unconfigured")

    if blockers:
        return None, blockers

    return (
        MediaPipelinePolicy(
            allowed_media_types=allowed,
            max_bytes=max_bytes,
            max_width=max_width,
            max_height=max_height,
            max_pixels=max_pixels,
            scan_timeout_seconds=float(scan_timeout),
            jpeg_quality=jpeg_quality,
        ),
        [],
    )


# Evaluate Media Infrastructure
def evaluate_media_infrastructure(
    spec: ImageMediaSpec,
    settings_obj: object | None = None,
) -> tuple[bool, str | None, list[str], MediaPipelinePolicy | None]:
    """Inspect active storage, malware scanner, and policy settings (fail-closed)."""
    cfg = settings if settings_obj is None else settings_obj
    blockers: list[str] = []

    app_env = str(getattr(cfg, "APP_ENV", "development")).strip().lower()
    private_backend = str(getattr(cfg, "PRIVATE_STORAGE_BACKEND", "")).strip().lower()
    media_backend = str(getattr(cfg, "MEDIA_STORAGE_BACKEND", "")).strip().lower()
    av_enabled = bool(getattr(cfg, "AV_SCANNER_ENABLED", False))
    av_backend = str(getattr(cfg, "AV_SCANNER_BACKEND", "disabled")).strip().lower()

    storage_configured = bool(media_backend) and not (
        app_env == "production" and media_backend in {"local_dev", "local"}
    )
    if not private_backend and not media_backend:
        blockers.append("private_storage_unconfigured")
    elif not storage_configured:
        blockers.append("private_storage_unconfigured")

    if media_backend in {"s3", "r2", "s3_compatible"}:
        blockers.append("production_object_storage_deferred")

    if not av_enabled or av_backend in {"", "disabled"}:
        blockers.append("malware_scanner_disabled")
    else:
        # Real ClamAV / GuardDuty adapters remain deferred pending SPA-12A M06.
        blockers.append("malware_scanner_adapter_deferred")

    policy, policy_blockers = load_image_media_policy(spec, cfg)
    if not media_backend:
        blockers.append("approved_public_image_storage_missing")
    if policy is None:
        blockers.append("image_sanitization_pipeline_missing")
        blockers.extend(policy_blockers)

    # Deduplicate while preserving order.
    deduped = list(dict.fromkeys(blockers))
    if not deduped:
        return True, None, [], policy

    if "private_storage_unconfigured" in deduped or "production_object_storage_deferred" in deduped:
        primary = "secure_media_storage_unconfigured"
    elif "malware_scanner_disabled" in deduped or "malware_scanner_adapter_deferred" in deduped:
        primary = "malware_scanner_disabled"
    else:
        primary = "image_pipeline_unconfigured"
    return False, primary, deduped, policy


# Is Eligible Associated Asset
def is_eligible_associated_asset(
    asset: MediaAsset | None,
    *,
    expected_owner_scope: str,
    expected_purpose: str,
    expected_owner_user_id: int | None = None,
    expected_owner_vendor_id: UUID | None = None,
) -> bool:
    """Strict DB eligibility verification before exposing any media metadata or bytes."""
    if asset is None:
        return False
    if asset.processing_status != MediaProcessingStatus.READY:
        return False
    if asset.scan_status != MediaScanStatus.CLEAN:
        return False
    if not asset.sanitized:
        return False
    if asset.visibility != MediaVisibility.PRIVATE or asset.storage_zone != MediaStorageZone.CLEAN:
        return False
    if asset.owner_scope != expected_owner_scope or asset.purpose != expected_purpose:
        return False
    if expected_owner_scope == MediaOwnerScope.USER:
        return asset.owner_user_id == expected_owner_user_id and asset.owner_vendor_id is None
    if expected_owner_scope == MediaOwnerScope.VENDOR:
        return asset.owner_vendor_id == expected_owner_vendor_id
    return False


# Build Media Slot Metadata
def build_media_slot_metadata(
    *,
    spec: ImageMediaSpec,
    asset: MediaAsset | None,
    updated_at,
    expected_owner_user_id: int | None = None,
    expected_owner_vendor_id: UUID | None = None,
    url_override: str | None = None,
    allow_mutation: bool = True,
    settings_obj: object | None = None,
) -> dict:
    """Build sanitized, frontend-ready metadata & runtime capabilities."""
    ready, unavailable_reason, blockers, policy = evaluate_media_infrastructure(spec, settings_obj)
    eligible = is_eligible_associated_asset(
        asset,
        expected_owner_scope=spec.owner_scope,
        expected_purpose=spec.purpose,
        expected_owner_user_id=expected_owner_user_id,
        expected_owner_vendor_id=expected_owner_vendor_id,
    )
    upload_enabled = bool(ready and allow_mutation)
    replace_enabled = bool(ready and allow_mutation and eligible)
    # Clearing DB association does not require AV/storage (never deletes bytes while M07 open).
    remove_enabled = bool(allow_mutation and eligible)

    allowed_actions: list[str] = []
    if upload_enabled:
        allowed_actions.append("upload")
    if replace_enabled:
        allowed_actions.append("replace")
    if remove_enabled:
        allowed_actions.append("remove")

    if eligible and asset is not None:
        media_url = url_override if url_override is not None else spec.authorized_url
        availability_status = "AVAILABLE"
        proc_status = asset.processing_status
        asset_id = str(asset.pk)
        content_type = asset.media_type
        width = asset.width
        height = asset.height
        byte_size = asset.byte_size
    else:
        media_url = None
        availability_status = "NOT_SET" if asset is None else "UNAVAILABLE"
        proc_status = asset.processing_status if asset is not None else None
        asset_id = None
        content_type = None
        width = None
        height = None
        byte_size = None

    return {
        "asset_id": asset_id,
        "url": media_url,
        "has_media": eligible,
        "processing_status": proc_status,
        "availability_status": availability_status,
        "content_type": content_type,
        "width": width,
        "height": height,
        "byte_size": byte_size,
        "updated_at": updated_at if eligible else None,
        "upload_enabled": upload_enabled,
        "replace_enabled": replace_enabled,
        "remove_enabled": remove_enabled,
        "allowed_actions": allowed_actions,
        "unavailable_reason": unavailable_reason if not ready else None,
        "infrastructure_blockers": blockers,
        "allowed_content_types": sorted(policy.allowed_media_types) if policy else [],
        "max_bytes": policy.max_bytes if policy else None,
        "max_width": policy.max_width if policy else None,
        "max_height": policy.max_height if policy else None,
        "max_pixels": policy.max_pixels if policy else None,
    }


# Resolve Runtime Media Pipeline
def resolve_runtime_media_pipeline(
    spec: ImageMediaSpec,
    settings_obj: object | None = None,
) -> tuple[MediaStorageAdapter, MalwareScanner, MediaPipelinePolicy]:
    """Fail-closed production runtime resolver (NEVER creates a fake scanner)."""
    cfg = settings if settings_obj is None else settings_obj
    ready, reason, blockers, policy = evaluate_media_infrastructure(spec, cfg)
    if not ready or policy is None:
        raise MediaPipelineError(
            "Media upload pipeline is currently unavailable.",
            code=(reason or "MEDIA_PIPELINE_UNAVAILABLE").upper(),
            http_status=503,
            blockers=blockers,
        )
    try:
        adapter = get_media_storage_adapter(cfg)
    except (KeyConfigurationError, PrivateStorageError) as exc:
        raise MediaPipelineError(
            "Configured media storage backend is unavailable.",
            code="MEDIA_STORAGE_UNAVAILABLE",
            http_status=503,
            blockers=["private_storage_unconfigured"],
        ) from exc
    # No real scanner backend (ClamAV / GuardDuty) is approved or installed yet.
    raise MediaPipelineError(
        "Active malware scanner backend is unavailable.",
        code="MALWARE_SCANNER_UNAVAILABLE",
        http_status=503,
        blockers=["malware_scanner_adapter_deferred"],
    )


# Latest Reason Code
def _latest_reason_code(asset: MediaAsset) -> str:
    ev = (
        MediaAuditEvent.objects.filter(asset_id=asset.pk)
        .order_by("-created_at", "-id")
        .values_list("metadata", flat=True)
        .first()
    )
    if isinstance(ev, dict):
        return str(ev.get("reason_code") or "")
    return ""


# Profile & Store Image Validation & Sanitization
def process_and_validate_image_upload(
    *,
    stream: BinaryIO,
    spec: ImageMediaSpec,
    actor,
    owner_user=None,
    owner_vendor=None,
    declared_content_type: str | None = None,
    adapter: MediaStorageAdapter | None = None,
    scanner: MalwareScanner | None = None,
    policy: MediaPipelinePolicy | None = None,
) -> MediaAsset:
    """Execute full quarantine -> validate -> scan #1 -> sanitize -> scan #2 -> READY pipeline.

    Always uses ``visibility=PRIVATE``, ``storage_zone=CLEAN``, and
    ``replaces_asset_id=None`` so sanitized derivative lineage never collides
    with business-level replacement.
    """
    if adapter is None or scanner is None or policy is None:
        r_adapter, r_scanner, r_policy = resolve_runtime_media_pipeline(spec)
        adapter = adapter or r_adapter
        scanner = scanner or r_scanner
        policy = policy or r_policy

    if declared_content_type:
        norm_ct = declared_content_type.strip().lower().split(";", 1)[0].strip()
        if norm_ct and norm_ct not in policy.allowed_media_types:
            raise MediaPipelineError(
                f"Unsupported image content type. Allowed: {sorted(policy.allowed_media_types)}.",
                code="UNSUPPORTED_MEDIA_TYPE",
                http_status=415,
            )

    try:
        quarantined = store_quarantined_upload(
            adapter=adapter,
            stream=stream,
            purpose=spec.purpose,
            visibility=MediaVisibility.PRIVATE,
            owner_scope=spec.owner_scope,
            actor=actor,
            owner_user=owner_user,
            owner_vendor=owner_vendor,
            media_type=(declared_content_type or "").strip().lower().split(";", 1)[0].strip(),
            replaces_asset_id=None,
            max_bytes=policy.max_bytes,
        )
    except PrivateStorageError as exc:
        msg = str(exc)
        if "max_bytes" in msg.lower():
            raise MediaPipelineError(
                f"Uploaded image exceeds maximum allowed size ({policy.max_bytes} bytes).",
                code="FILE_TOO_LARGE",
                http_status=413,
            ) from exc
        if "empty" in msg.lower():
            raise MediaPipelineError(
                "Uploaded file is empty.",
                code="EMPTY_FILE",
                http_status=400,
            ) from exc
        raise MediaPipelineError(
            "Unable to stage uploaded image in quarantine storage.",
            code="MEDIA_STORAGE_ERROR",
            http_status=503,
        ) from exc
    except MediaServiceError as exc:
        raise MediaPipelineError(
            str(exc),
            code=exc.code.upper(),
            http_status=400,
        ) from exc

    try:
        result = process_quarantined_asset(
            asset_id=quarantined.pk,
            adapter=adapter,
            scanner=scanner,
            validation_policy=policy.to_validation_policy(),
            sanitization_policy=policy.to_sanitization_policy(),
            scan_timeout_seconds=policy.scan_timeout_seconds,
            actor=actor,
        )
    except MediaServiceError as exc:
        raise MediaPipelineError(
            "Media processing failed due to a concurrent state conflict.",
            code="MEDIA_PROCESSING_CONFLICT",
            http_status=409,
        ) from exc
    except PrivateStorageError as exc:
        raise MediaPipelineError(
            "Media storage operation failed during processing.",
            code="MEDIA_STORAGE_ERROR",
            http_status=503,
        ) from exc

    if result.processing_status != MediaProcessingStatus.READY or result.scan_status != MediaScanStatus.CLEAN:
        reason = _latest_reason_code(result)
        if result.scan_status == MediaScanStatus.INFECTED or reason == "malware_detected":
            raise MediaPipelineError(
                "Uploaded file was rejected by malware scanning.",
                code="MALWARE_DETECTED",
                http_status=422,
            )
        if reason == "scanner_unavailable":
            raise MediaPipelineError(
                "Malware scanner is currently unavailable.",
                code="MALWARE_SCANNER_UNAVAILABLE",
                http_status=503,
            )
        if reason in {"scanner_timeout", "scanner_busy", "scanner_error", "scanner_submit_error", "sanitized_artifact_scan_failed"}:
            raise MediaPipelineError(
                "Malware scanning could not be completed safely.",
                code="MALWARE_SCANNER_ERROR",
                http_status=503,
            )
        if reason in {"validation_failed", "sanitization_failed"}:
            raise MediaPipelineError(
                "Uploaded file failed image format or dimension validation.",
                code="INVALID_IMAGE",
                http_status=400,
            )
        if reason in {"storage_read_or_checksum_failed", "byte_size_mismatch"}:
            raise MediaPipelineError(
                "Uploaded file failed storage integrity verification.",
                code="MEDIA_STORAGE_ERROR",
                http_status=503,
            )
        raise MediaPipelineError(
            "Uploaded file could not be processed safely.",
            code="MEDIA_PROCESSING_FAILED",
            http_status=400,
        )

    # Final ownership, eligibility, and storage integrity verification before DB association.
    if not is_eligible_associated_asset(
        result,
        expected_owner_scope=spec.owner_scope,
        expected_purpose=spec.purpose,
        expected_owner_user_id=owner_user.pk if owner_user is not None else None,
        expected_owner_vendor_id=owner_vendor.pk if owner_vendor is not None else None,
    ):
        raise MediaPipelineError(
            "Processed asset failed final eligibility verification.",
            code="ASSET_INELIGIBLE",
            http_status=500,
        )

    try:
        info = adapter.stat(result.object_ref, zone=MediaStorageZone.CLEAN, compute_digest=True)
    except PrivateStorageError as exc:
        raise MediaPipelineError(
            "Processed image could not be verified in storage.",
            code="MEDIA_STORAGE_ERROR",
            http_status=503,
        ) from exc
    if info.byte_size != result.byte_size or info.sha256_digest != result.sha256_digest:
        raise MediaPipelineError(
            "Processed image checksum mismatch.",
            code="MEDIA_INTEGRITY_ERROR",
            http_status=500,
        )

    return result


# Mark Asset Disposal Pending
def mark_asset_disposal_pending(
    *,
    asset: MediaAsset,
    actor,
    event_type: str,
    reason_code: str,
) -> None:
    """Mark a replaced or detached READY asset DISPOSAL_PENDING (no byte deletion per M07)."""
    if asset.processing_status != MediaProcessingStatus.READY:
        return
    now = timezone.now()
    prev = asset.processing_status
    asset.processing_status = MediaProcessingStatus.DISPOSAL_PENDING
    if event_type == MediaAuditEventType.ASSET_REPLACED:
        asset.replaced_at = now
    asset.disposal_requested_at = now
    asset.save(update_fields=[
        "processing_status",
        "replaced_at",
        "disposal_requested_at",
        "updated_at",
    ])
    MediaAuditEvent.objects.create(
        asset=asset,
        actor=actor if getattr(actor, "is_authenticated", False) and getattr(actor, "pk", None) else None,
        event_type=event_type,
        previous_status=prev,
        new_status=MediaProcessingStatus.DISPOSAL_PENDING,
        scan_status=asset.scan_status,
        metadata={"reason_code": reason_code[:64]},
    )


# Stream Eligible Image Asset
def stream_eligible_image_asset(
    *,
    asset: MediaAsset | None,
    spec: ImageMediaSpec,
    expected_owner_user_id: int | None = None,
    expected_owner_vendor_id: UUID | None = None,
    actor=None,
    adapter: MediaStorageAdapter | None = None,
    is_public_storefront: bool = False,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> ImageStreamResponse:
    """Authorize and stream a sanitized READY/CLEAN image through the application."""
    if is_public_storefront and spec.purpose not in PUBLIC_STOREFRONT_ALLOWED_PURPOSES:
        raise MediaPipelineError("Resource not found.", code="NOT_FOUND", http_status=404)

    if not is_eligible_associated_asset(
        asset,
        expected_owner_scope=spec.owner_scope,
        expected_purpose=spec.purpose,
        expected_owner_user_id=expected_owner_user_id,
        expected_owner_vendor_id=expected_owner_vendor_id,
    ):
        raise MediaPipelineError("Media asset not found.", code="NOT_FOUND", http_status=404)
    assert asset is not None

    if adapter is None:
        try:
            adapter = get_media_storage_adapter()
        except (KeyConfigurationError, PrivateStorageError) as exc:
            raise MediaPipelineError(
                "Media storage backend is currently unavailable.",
                code="MEDIA_STORAGE_UNAVAILABLE",
                http_status=503,
            ) from exc

    try:
        if not adapter.exists(asset.object_ref, zone=MediaStorageZone.CLEAN):
            raise MediaPipelineError(
                "Media asset is unavailable in storage.",
                code="MEDIA_STORAGE_UNAVAILABLE",
                http_status=503,
            )
    except PrivateStorageError as exc:
        raise MediaPipelineError(
            "Media storage backend is currently unavailable.",
            code="MEDIA_STORAGE_UNAVAILABLE",
            http_status=503,
        ) from exc

    safe_actor = actor if getattr(actor, "is_authenticated", False) and getattr(actor, "pk", None) else None
    MediaAuditEvent.objects.create(
        asset=asset,
        actor=safe_actor,
        event_type=MediaAuditEventType.ACCESS_AUTHORIZED,
        previous_status=asset.processing_status,
        new_status=asset.processing_status,
        scan_status=asset.scan_status,
        metadata={
            "visibility": asset.visibility,
            "purpose": asset.purpose,
            "reason_code": "public_storefront" if is_public_storefront else "authorized_stream",
        },
    )

    ext = _EXT_BY_MEDIA_TYPE.get(asset.media_type, "")
    headers = {
        "Content-Type": asset.media_type,
        "Content-Disposition": f'inline; filename="image{ext}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'",
    }
    return ImageStreamResponse(
        stream=adapter.open_stream(asset.object_ref, zone=MediaStorageZone.CLEAN, chunk_size=chunk_size),
        content_type=asset.media_type,
        byte_size=asset.byte_size or 0,
        headers=headers,
    )
