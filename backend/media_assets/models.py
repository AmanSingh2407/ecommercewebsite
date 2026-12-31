"""Provider-independent MediaAsset & append-only MediaAuditEvent models (SPA-12B).

Policy-neutral foundation:
- Does NOT hardcode storage providers (S3/R2/local), malware scanners
  (ClamAV/GuardDuty), max file sizes, allowed formats (e.g., WebP),
  avatar visibility, or legal retention durations (all remain open in SPA-12A).
- Does NOT store file bytes, signed URLs, credentials, or raw client filenames.
- Reuses ``core.models.BaseModel`` and ``core.security.malware.ScanStatus``.
"""

from __future__ import annotations

import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q

from core.models import BaseModel
from core.security.malware import ScanStatus

_OPAQUE_REF_RE = re.compile(r"\A[A-Za-z0-9_-]{32,128}\Z")
_SHA256_RE = re.compile(r"\A[0-9a-f]{64}\Z")
_PROVIDER_RE = re.compile(r"\A[a-z][a-z0-9_-]{1,31}\Z")

_OPAQUE_REF_VALIDATOR = RegexValidator(
    _OPAQUE_REF_RE,
    "Object reference must be 32-128 URL-safe opaque characters ([A-Za-z0-9_-]).",
)
_SHA256_VALIDATOR = RegexValidator(
    _SHA256_RE,
    "SHA-256 digest must be 64 lowercase hexadecimal characters.",
)
_PROVIDER_VALIDATOR = RegexValidator(
    _PROVIDER_RE,
    "Storage provider identifier must be lowercase alphanumeric/underscore/hyphen.",
)

# Forbidden metadata keys to guard against accidentally recording secrets/PII/URLs.
_FORBIDDEN_META_TOKENS = frozenset({
    "bytes", "content", "data", "file", "password", "secret", "token",
    "signed_url", "presigned_url", "credential", "authorization",
    "pan", "gstin", "ifsc", "account_number", "raw_filename", "path",
})


# Media Visibility
class MediaVisibility(models.TextChoices):
    PUBLIC = "PUBLIC", "Public"
    PRIVATE = "PRIVATE", "Private"


# Media Owner Scope
class MediaOwnerScope(models.TextChoices):
    USER = "USER", "Individual User"
    VENDOR = "VENDOR", "Vendor Organization"
    PLATFORM = "PLATFORM", "Platform / Catalog"


# Media Purpose
class MediaPurpose(models.TextChoices):
    PROFILE_PICTURE = "PROFILE_PICTURE", "Profile Picture"
    STORE_LOGO = "STORE_LOGO", "Store Logo"
    STORE_BANNER = "STORE_BANNER", "Store Banner"
    PRODUCT_IMAGE = "PRODUCT_IMAGE", "Product Image"
    CATEGORY_IMAGE = "CATEGORY_IMAGE", "Category Image"
    BRAND_IMAGE = "BRAND_IMAGE", "Brand Image"
    KYC_DOCUMENT = "KYC_DOCUMENT", "KYC Document"
    BANK_DOCUMENT = "BANK_DOCUMENT", "Bank Verification Document"
    WAREHOUSE_DOCUMENT = "WAREHOUSE_DOCUMENT", "Warehouse Document"
    REVIEW_IMAGE = "REVIEW_IMAGE", "Product Review Image"
    RETURN_EVIDENCE = "RETURN_EVIDENCE", "Return / Refund Evidence"
    SUPPORT_ATTACHMENT = "SUPPORT_ATTACHMENT", "Support Ticket Attachment"


# Media Storage Zone
class MediaStorageZone(models.TextChoices):
    QUARANTINE = "QUARANTINE", "Quarantine"
    CLEAN = "CLEAN", "Clean (Private)"
    PUBLIC = "PUBLIC", "Public"
    DISPOSED = "DISPOSED", "Disposed"


# Media Processing Status
class MediaProcessingStatus(models.TextChoices):
    PENDING_UPLOAD = "PENDING_UPLOAD", "Pending Upload"
    QUARANTINED = "QUARANTINED", "Quarantined"
    SCANNING = "SCANNING", "Scanning"
    READY = "READY", "Ready"
    REJECTED = "REJECTED", "Rejected"
    FAILED = "FAILED", "Failed"
    DISPOSAL_PENDING = "DISPOSAL_PENDING", "Disposal Pending"
    DISPOSED = "DISPOSED", "Disposed"


# Media Scan Status
class MediaScanStatus(models.TextChoices):
    """Mirrors ``core.security.malware.ScanStatus`` values exactly."""

    PENDING = ScanStatus.PENDING.value, "Pending"
    CLEAN = ScanStatus.CLEAN.value, "Clean"
    INFECTED = ScanStatus.INFECTED.value, "Infected"
    ERROR = ScanStatus.ERROR.value, "Error"
    UNSCANNED = ScanStatus.UNSCANNED.value, "Unscanned"


# Media Audit Event Type
class MediaAuditEventType(models.TextChoices):
    ASSET_CREATED = "ASSET_CREATED", "Asset Created"
    UPLOAD_QUARANTINED = "UPLOAD_QUARANTINED", "Upload Quarantined"
    SCAN_STARTED = "SCAN_STARTED", "Scan Started"
    SCAN_RESULT_RECORDED = "SCAN_RESULT_RECORDED", "Scan Result Recorded"
    MARKED_READY = "MARKED_READY", "Marked Ready"
    ACCESS_AUTHORIZED = "ACCESS_AUTHORIZED", "Access Authorized"
    ACCESS_DENIED = "ACCESS_DENIED", "Access Denied"
    ASSET_REPLACED = "ASSET_REPLACED", "Asset Replaced"
    ASSET_REJECTED = "ASSET_REJECTED", "Asset Rejected"
    ASSET_FAILED = "ASSET_FAILED", "Asset Failed"
    DISPOSAL_REQUESTED = "DISPOSAL_REQUESTED", "Disposal Requested"
    ASSET_DISPOSED = "ASSET_DISPOSED", "Asset Disposed"


# Provider-Independent Media Asset Metadata
class MediaAsset(BaseModel):
    """Central metadata ledger for platform media objects (never stores file bytes)."""

    object_ref = models.CharField(
        max_length=128,
        unique=True,
        validators=[_OPAQUE_REF_VALIDATOR],
        help_text="Opaque random storage identifier (never original filename or filesystem path).",
    )
    storage_provider = models.CharField(
        max_length=32,
        validators=[_PROVIDER_VALIDATOR],
        help_text="Provider-neutral backend key (e.g., local_dev, s3).",
    )
    storage_zone = models.CharField(
        max_length=16,
        choices=MediaStorageZone.choices,
        default=MediaStorageZone.QUARANTINE,
    )
    purpose = models.CharField(max_length=32, choices=MediaPurpose.choices)
    visibility = models.CharField(max_length=10, choices=MediaVisibility.choices)
    owner_scope = models.CharField(max_length=10, choices=MediaOwnerScope.choices)

    owner_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="owned_media_assets",
        db_index=False,
    )
    owner_vendor = models.ForeignKey(
        "vendors.Vendor",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="owned_media_assets",
        db_index=False,
    )

    media_type = models.CharField(max_length=100, blank=True, default="")
    byte_size = models.PositiveBigIntegerField(null=True, blank=True)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    sha256_digest = models.CharField(
        max_length=64,
        blank=True,
        default="",
        validators=[_SHA256_VALIDATOR],
    )

    scan_status = models.CharField(
        max_length=16,
        choices=MediaScanStatus.choices,
        default=MediaScanStatus.PENDING,
    )
    scanner_name = models.CharField(max_length=64, blank=True, default="")
    scanned_at = models.DateTimeField(null=True, blank=True)

    processing_status = models.CharField(
        max_length=20,
        choices=MediaProcessingStatus.choices,
        default=MediaProcessingStatus.PENDING_UPLOAD,
    )
    sanitized = models.BooleanField(default=False)
    metadata_stripped = models.BooleanField(default=False)

    replaces = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="replaced_by_assets",
        db_index=False,
    )
    replaced_at = models.DateTimeField(null=True, blank=True)

    # Policy-neutral nullable retention/disposal timestamps (no hardcoded duration).
    retain_until = models.DateTimeField(null=True, blank=True)
    disposal_requested_at = models.DateTimeField(null=True, blank=True)
    disposed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(object_ref__regex=r"^[A-Za-z0-9_-]{32,128}$"),
                name="media_asset_opaque_ref_chk",
            ),
            models.CheckConstraint(
                condition=Q(storage_provider__regex=r"^[a-z][a-z0-9_-]{1,31}$"),
                name="media_asset_provider_chk",
            ),
            models.CheckConstraint(
                condition=Q(visibility__in=MediaVisibility.values),
                name="media_asset_visibility_chk",
            ),
            models.CheckConstraint(
                condition=Q(purpose__in=MediaPurpose.values),
                name="media_asset_purpose_chk",
            ),
            models.CheckConstraint(
                condition=Q(owner_scope__in=MediaOwnerScope.values),
                name="media_asset_owner_scope_chk",
            ),
            models.CheckConstraint(
                condition=Q(storage_zone__in=MediaStorageZone.values),
                name="media_asset_zone_chk",
            ),
            models.CheckConstraint(
                condition=Q(processing_status__in=MediaProcessingStatus.values),
                name="media_asset_proc_status_chk",
            ),
            models.CheckConstraint(
                condition=Q(scan_status__in=MediaScanStatus.values),
                name="media_asset_scan_status_chk",
            ),
            models.CheckConstraint(
                condition=Q(byte_size__isnull=True) | Q(byte_size__gt=0),
                name="media_asset_byte_size_pos_chk",
            ),
            models.CheckConstraint(
                condition=(Q(width__isnull=True) | Q(width__gt=0))
                & (Q(height__isnull=True) | Q(height__gt=0)),
                name="media_asset_dims_pos_chk",
            ),
            models.CheckConstraint(
                condition=Q(sha256_digest="") | Q(sha256_digest__regex=r"^[0-9a-f]{64}$"),
                name="media_asset_sha256_fmt_chk",
            ),
            # Ownership consistency across USER / VENDOR / PLATFORM scopes.
            models.CheckConstraint(
                condition=(
                    Q(owner_scope="USER", owner_user__isnull=False, owner_vendor__isnull=True)
                    | Q(owner_scope="VENDOR", owner_vendor__isnull=False)
                    | Q(owner_scope="PLATFORM", owner_vendor__isnull=True)
                ),
                name="media_asset_ownership_chk",
            ),
            # READY requires CLEAN scan, valid checksum, byte_size, media_type, scanned_at,
            # and non-quarantine zone matching visibility.
            models.CheckConstraint(
                condition=~Q(processing_status="READY")
                | (
                    Q(scan_status="CLEAN")
                    & Q(scanned_at__isnull=False)
                    & Q(byte_size__gt=0)
                    & ~Q(media_type="")
                    & Q(sha256_digest__regex=r"^[0-9a-f]{64}$")
                    & (
                        Q(visibility="PUBLIC", storage_zone="PUBLIC")
                        | Q(visibility="PRIVATE", storage_zone="CLEAN")
                    )
                ),
                name="media_asset_ready_clean_chk",
            ),
            # Publicly READY assets must be explicitly sanitized.
            models.CheckConstraint(
                condition=~Q(processing_status="READY", visibility="PUBLIC") | Q(sanitized=True),
                name="media_asset_public_sanitized_chk",
            ),
            # Rejected/infected/unscanned/disposed assets can never be in PUBLIC zone.
            models.CheckConstraint(
                condition=~Q(storage_zone="PUBLIC")
                | (Q(visibility="PUBLIC") & Q(scan_status="CLEAN") & Q(processing_status="READY")),
                name="media_asset_public_zone_guard_chk",
            ),
            # DISPOSED requires disposed_at timestamp and DISPOSED storage zone.
            models.CheckConstraint(
                condition=~Q(processing_status="DISPOSED")
                | (Q(disposed_at__isnull=False) & Q(storage_zone="DISPOSED")),
                name="media_asset_disposed_ts_chk",
            ),
            # Replacement integrity: prevent self-replacement and fork chains.
            models.CheckConstraint(
                condition=Q(replaces__isnull=True) | ~Q(replaces=F("id")),
                name="media_asset_no_self_replace_chk",
            ),
            models.UniqueConstraint(
                fields=["replaces"],
                condition=Q(replaces__isnull=False),
                name="media_asset_replaces_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["owner_vendor", "purpose", "processing_status"],
                name="media_owner_ven_purp_st_idx",
            ),
            models.Index(
                fields=["owner_user", "purpose", "processing_status"],
                name="media_owner_usr_purp_st_idx",
            ),
            models.Index(
                fields=["processing_status", "scan_status"],
                name="media_proc_scan_idx",
            ),
            models.Index(
                fields=["processing_status", "created_at"],
                condition=Q(processing_status__in=["QUARANTINED", "FAILED", "REJECTED", "DISPOSAL_PENDING"]),
                name="media_cleanup_elig_idx",
            ),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()
        if self.sha256_digest:
            self.sha256_digest = self.sha256_digest.strip().lower()
        if self.storage_provider:
            self.storage_provider = self.storage_provider.strip().lower()
        if self.media_type:
            self.media_type = self.media_type.strip().lower()
        if self.replaces_id is not None and self.replaces_id == self.pk:
            raise ValidationError({"replaces": "An asset cannot replace itself."})
        if self.processing_status == MediaProcessingStatus.READY and self.scan_status != MediaScanStatus.CLEAN:
            raise ValidationError({"scan_status": "READY assets require CLEAN malware scan status."})
        if not self._state.adding:
            prior = (
                MediaAsset.objects.filter(pk=self.pk)
                .values("object_ref", "owner_scope", "owner_user_id", "owner_vendor_id", "purpose")
                .first()
            )
            if prior is not None:
                if prior["object_ref"] != self.object_ref:
                    raise ValidationError({"object_ref": "object_ref is immutable."})
                if (
                    prior["owner_scope"] != self.owner_scope
                    or prior["owner_vendor_id"] != self.owner_vendor_id
                    or prior["purpose"] != self.purpose
                ):
                    raise ValidationError("Asset ownership scope, vendor, and purpose are immutable.")

    # Save Enforcement
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Dispose media assets through lifecycle transitions instead of deleting rows.")

    def __str__(self) -> str:
        return f"{self.purpose}:{self.object_ref[:8]} ({self.processing_status})"


# Validate Sanitized Metadata
def _validate_sanitized_metadata(meta: object) -> None:
    if not isinstance(meta, dict):
        raise ValidationError({"metadata": "Audit metadata must be a JSON object."})
    for key in meta.keys():
        norm = str(key).strip().lower()
        if any(tok in norm for tok in _FORBIDDEN_META_TOKENS):
            raise ValidationError({"metadata": f"Forbidden audit metadata key: {key}."})


# Append-Only Media Access & Processing Audit Log
class MediaAuditEvent(BaseModel):
    """Append-only audit trail for MediaAsset lifecycle, scan, access, and disposal events."""

    asset = models.ForeignKey(
        MediaAsset,
        on_delete=models.PROTECT,
        related_name="audit_events",
        db_index=False,
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="media_audit_events",
        db_index=False,
    )
    event_type = models.CharField(max_length=32, choices=MediaAuditEventType.choices)
    previous_status = models.CharField(max_length=20, blank=True, default="")
    new_status = models.CharField(max_length=20, blank=True, default="")
    scan_status = models.CharField(max_length=16, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(event_type__in=MediaAuditEventType.values),
                name="media_audit_event_type_chk",
            ),
            models.CheckConstraint(
                condition=Q(previous_status="") | Q(previous_status__in=MediaProcessingStatus.values),
                name="media_audit_prev_status_chk",
            ),
            models.CheckConstraint(
                condition=Q(new_status="") | Q(new_status__in=MediaProcessingStatus.values),
                name="media_audit_new_status_chk",
            ),
            models.CheckConstraint(
                condition=Q(scan_status="") | Q(scan_status__in=MediaScanStatus.values),
                name="media_audit_scan_status_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["asset", "created_at"], name="media_audit_asset_ts_idx"),
            models.Index(fields=["event_type", "created_at"], name="media_audit_type_ts_idx"),
        ]

    # Model Validation
    def clean(self) -> None:
        super().clean()
        _validate_sanitized_metadata(self.metadata)

    # Save Enforcement
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("MediaAuditEvent records are append-only and cannot be updated.")
        self.full_clean()
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("MediaAuditEvent records are append-only and cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.asset_id}:{self.event_type}"
