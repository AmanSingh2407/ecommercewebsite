"""Secure media access, ownership authorization, private streaming & signed URL contract (SPA-12E).

Key security invariants:
- No consumer-facing or seller-facing REST APIs are added in this phase.
- ``media.private.view`` NEVER grants unrestricted access to sensitive KYC,
  bank, warehouse, or return evidence — domain-specific permissions are ALSO required.
- Superuser bypass is strictly DENIED (``is_superuser=True`` cannot read private
  vendor/customer media via admin authorization).
- Vendor-affiliated users are strictly DENIED admin cross-vendor media access.
- Signed URL TTL is NEVER hardcoded (``M08`` remains unresolved); callers must
  supply an explicit positive ``ttl_seconds`` or ``MediaPolicyMissingError`` is raised.
- Audit events (``MediaAuditEvent``) record access decisions with zero signed URLs,
  tokens, credentials, raw bytes, paths, original filenames, or PII.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as dt_tz
import hashlib
import hmac
import re
from uuid import UUID

from accounts.authentication import account_can_authenticate
from authorization.services import has_permission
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
from media_assets.storage import DEFAULT_CHUNK_SIZE, MediaStorageAdapter
from vendors.models import MembershipRole, VendorMembership

_HEX64_RE = re.compile(r"\A[0-9a-f]{64}\Z")

PERM_MEDIA_ASSET_VIEW = "media.asset.view"
PERM_MEDIA_ASSET_MANAGE = "media.asset.manage"
PERM_MEDIA_PRIVATE_VIEW = "media.private.view"
PERM_MEDIA_CLEANUP_RUN = "media.cleanup.run"

# Sensitive vendor/return purposes require BOTH media.private.view AND their
# domain-specific permission, and are DENIED to vendor STAFF (no invented delegation).
_SENSITIVE_ADMIN_PERMS: dict[str, tuple[str, ...]] = {
    MediaPurpose.KYC_DOCUMENT: (PERM_MEDIA_PRIVATE_VIEW, "vendors.review_kyc"),
    MediaPurpose.BANK_DOCUMENT: (PERM_MEDIA_PRIVATE_VIEW, "vendors.verify_bank"),
    MediaPurpose.WAREHOUSE_DOCUMENT: (PERM_MEDIA_PRIVATE_VIEW, "warehouses.approve"),
    MediaPurpose.RETURN_EVIDENCE: (PERM_MEDIA_PRIVATE_VIEW, "orders.return.evidence.view"),
    MediaPurpose.SUPPORT_ATTACHMENT: (PERM_MEDIA_PRIVATE_VIEW, "support.attachment.view"),
}

_EXT_BY_MEDIA_TYPE: dict[str, str] = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
}


# ---------------------------------------------------------------------------
# Typed Exceptions (with documented future HTTP mappings)
# ---------------------------------------------------------------------------


# Media Access Error
class MediaAccessError(Exception):
    """Base domain error for media access/authorization/signing operations."""

    http_status = 400
    code = "media_access_error"

    def __init__(self, message: str, *, code: str | None = None):
        super().__init__(message)
        if code:
            self.code = code


# Media Auth Required Error
class MediaAuthRequiredError(MediaAccessError):
    http_status = 401
    code = "authentication_required"


# Media Permission Denied Error
class MediaPermissionDeniedError(MediaAccessError):
    http_status = 403
    code = "permission_denied"


# Media Asset Not Found Error
class MediaAssetNotFoundError(MediaAccessError):
    http_status = 404
    code = "asset_not_found"


# Media Asset Unavailable Error
class MediaAssetUnavailableError(MediaAccessError):
    http_status = 409
    code = "asset_unavailable"


# Media Signing Error
class MediaSigningError(MediaAccessError):
    http_status = 403
    code = "invalid_signed_access"


# Media Policy Missing Error
class MediaPolicyMissingError(MediaAccessError):
    http_status = 503
    code = "media_policy_missing"


# Media Integrity Error
class MediaIntegrityError(MediaAccessError):
    http_status = 500
    code = "integrity_failure"


# ---------------------------------------------------------------------------
# Availability & Public Eligibility Checks
# ---------------------------------------------------------------------------


# Is Asset Available
def is_asset_available(asset: MediaAsset) -> bool:
    """Return True iff the asset satisfies all READY/CLEAN/zone/checksum invariants."""
    if asset.processing_status != MediaProcessingStatus.READY:
        return False
    if asset.scan_status != MediaScanStatus.CLEAN:
        return False
    if not asset.media_type or not asset.byte_size or asset.byte_size <= 0:
        return False
    if not _HEX64_RE.match(asset.sha256_digest or ""):
        return False
    if asset.visibility == MediaVisibility.PUBLIC:
        return asset.storage_zone == MediaStorageZone.PUBLIC and bool(asset.sanitized)
    if asset.visibility == MediaVisibility.PRIVATE:
        return asset.storage_zone == MediaStorageZone.CLEAN
    return False


# Is Public Asset Eligible
def is_public_asset_eligible(asset: MediaAsset) -> bool:
    """Strict eligibility gate for public asset exposure (never exposes PRIVATE assets)."""
    return asset.visibility == MediaVisibility.PUBLIC and is_asset_available(asset)


# Record Access Audit
def _record_access_audit(
    *,
    asset: MediaAsset,
    actor,
    event_type: str,
    reason_code: str = "",
) -> None:
    """Append sanitized access audit event (never silently bypassed)."""
    safe_actor = actor if getattr(actor, "is_authenticated", False) and getattr(actor, "pk", None) else None
    meta = {"visibility": asset.visibility, "purpose": asset.purpose}
    if reason_code:
        meta["reason_code"] = reason_code[:64]
    MediaAuditEvent.objects.create(
        asset=asset,
        actor=safe_actor,
        event_type=event_type,
        previous_status=asset.processing_status,
        new_status=asset.processing_status,
        scan_status=asset.scan_status,
        metadata=meta,
    )


# Is Unaffiliated Admin
def _is_unaffiliated_admin(actor) -> bool:
    if not getattr(actor, "is_authenticated", False) or not account_can_authenticate(actor):
        return False
    if getattr(actor, "is_superuser", False):
        return False
    if VendorMembership.objects.filter(user_id=actor.pk, revoked_at__isnull=True).exists():
        return False
    return True


# Required Admin Perms
def _required_admin_perms(asset: MediaAsset) -> tuple[str, ...]:
    if asset.purpose in _SENSITIVE_ADMIN_PERMS:
        return _SENSITIVE_ADMIN_PERMS[asset.purpose]
    if asset.visibility == MediaVisibility.PRIVATE:
        return (PERM_MEDIA_PRIVATE_VIEW, PERM_MEDIA_ASSET_VIEW)
    return (PERM_MEDIA_ASSET_VIEW,)


# Check Private Authorization
def _check_private_authorization(asset: MediaAsset, actor) -> tuple[bool, str]:
    if actor is None or not getattr(actor, "is_authenticated", False):
        return False, "unauthenticated"
    if not account_can_authenticate(actor):
        return False, "inactive_account"

    if asset.owner_scope == MediaOwnerScope.USER:
        if asset.owner_user_id == actor.pk:
            return True, "owner_user"
        if _is_unaffiliated_admin(actor) and all(
            has_permission(actor, code) for code in _required_admin_perms(asset)
        ):
            return True, "admin_rbac"
        return False, "denied_user_scope"

    if asset.owner_scope == MediaOwnerScope.VENDOR:
        membership = (
            VendorMembership.objects.filter(
                user_id=actor.pk,
                vendor_id=asset.owner_vendor_id,
                revoked_at__isnull=True,
            )
            .only("role")
            .first()
        )
        if membership is not None:
            if membership.role == MembershipRole.OWNER:
                return True, "vendor_owner"
            # STAFF access denied on sensitive documents (no invented STAFF delegation).
            if asset.purpose in _SENSITIVE_ADMIN_PERMS:
                return False, "staff_denied_sensitive"
            return False, "staff_delegation_not_approved"
        if _is_unaffiliated_admin(actor) and all(
            has_permission(actor, code) for code in _required_admin_perms(asset)
        ):
            return True, "admin_rbac"
        return False, "denied_vendor_scope"

    # PLATFORM scope
    if _is_unaffiliated_admin(actor) and all(
        has_permission(actor, code) for code in _required_admin_perms(asset)
    ):
        return True, "admin_rbac"
    return False, "denied_platform_scope"


# Fail-Closed Ownership & RBAC Media Access Check
def authorize_media_access(
    *,
    asset_id: UUID,
    actor,
    require_private: bool = False,
    mask_existence: bool = True,
) -> MediaAsset:
    """Authorize read access to ``asset_id`` and record mandatory ``MediaAuditEvent``."""
    if require_private and (actor is None or not getattr(actor, "is_authenticated", False)):
        raise MediaAuthRequiredError("Authentication required.")

    asset = MediaAsset.objects.filter(pk=asset_id).first()
    if asset is None:
        raise MediaAssetNotFoundError("Media asset not found.")

    if not is_asset_available(asset):
        _record_access_audit(
            asset=asset,
            actor=actor,
            event_type=MediaAuditEventType.ACCESS_DENIED,
            reason_code="asset_unavailable",
        )
        if mask_existence:
            raise MediaAssetNotFoundError("Media asset not found.")
        raise MediaAssetUnavailableError("Media asset is not available for access.")

    if require_private and asset.visibility != MediaVisibility.PRIVATE:
        _record_access_audit(
            asset=asset,
            actor=actor,
            event_type=MediaAuditEventType.ACCESS_DENIED,
            reason_code="not_private_asset",
        )
        raise MediaAssetNotFoundError("Media asset not found.")

    if asset.visibility == MediaVisibility.PUBLIC:
        if not is_public_asset_eligible(asset):
            raise MediaAssetNotFoundError("Media asset not found.")
        _record_access_audit(
            asset=asset,
            actor=actor,
            event_type=MediaAuditEventType.ACCESS_AUTHORIZED,
            reason_code="public_eligible",
        )
        return asset

    allowed, reason = _check_private_authorization(asset, actor)
    if not allowed:
        _record_access_audit(
            asset=asset,
            actor=actor,
            event_type=MediaAuditEventType.ACCESS_DENIED,
            reason_code=reason,
        )
        if reason == "unauthenticated":
            raise MediaAuthRequiredError("Authentication required.")
        if mask_existence:
            raise MediaAssetNotFoundError("Media asset not found.")
        raise MediaPermissionDeniedError("Access denied.")

    _record_access_audit(
        asset=asset,
        actor=actor,
        event_type=MediaAuditEventType.ACCESS_AUTHORIZED,
        reason_code=reason,
    )
    return asset


# ---------------------------------------------------------------------------
# Private Media Bounded Streaming Retrieval
# ---------------------------------------------------------------------------


# Private Media Stream
@dataclass(frozen=True, slots=True)
class PrivateMediaStream:
    """Authorized streaming response descriptor (never exposes paths or object refs)."""

    stream: Iterator[bytes]
    content_type: str
    byte_size: int
    headers: dict[str, str]


# Retrieve Private Media Stream
def retrieve_private_media_stream(
    *,
    asset_id: UUID,
    actor,
    adapter: MediaStorageAdapter,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> PrivateMediaStream:
    """Authorize and return a bounded byte stream + hardened response headers."""
    asset = authorize_media_access(
        asset_id=asset_id,
        actor=actor,
        require_private=True,
        mask_existence=True,
    )
    try:
        if not adapter.exists(asset.object_ref, zone=MediaStorageZone.CLEAN):
            raise MediaAssetUnavailableError("Private media object is missing from storage.")
    except PrivateStorageError as exc:
        raise MediaPolicyMissingError("Private media storage is unavailable.") from exc

    ext = _EXT_BY_MEDIA_TYPE.get(asset.media_type, "")
    headers = {
        "Content-Type": asset.media_type,
        "Content-Disposition": f'attachment; filename="asset{ext}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }
    return PrivateMediaStream(
        stream=adapter.open_stream(asset.object_ref, zone=MediaStorageZone.CLEAN, chunk_size=chunk_size),
        content_type=asset.media_type,
        byte_size=asset.byte_size or 0,
        headers=headers,
    )


# ---------------------------------------------------------------------------
# Provider-Independent Signed Access Contract (M08 TTL remains unresolved)
# ---------------------------------------------------------------------------


# Signed Access Grant
@dataclass(frozen=True, slots=True)
class SignedAccessGrant:
    """Opaque short-lived read-only grant metadata.

    NOTE: Native object-storage presigned URLs (e.g., S3/CloudFront) are
    **bearer credentials** and remain usable until ``expires_at`` unless
    provider-specific revocation controls are implemented.
    """

    asset_id: UUID
    scope: str
    expires_at: datetime
    token: str
    provider_name: str
    bearer_revocable: bool = False


# Signed Access Provider
class SignedAccessProvider(ABC):
    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Identifier for the signing provider."""

    @abstractmethod
    def issue_read_grant(self, *, asset: MediaAsset, ttl_seconds: int | None) -> SignedAccessGrant:
        """Issue a time-limited read-only grant (MUST fail closed when TTL is unset)."""

    @abstractmethod
    def verify_read_grant(self, *, token: str, expected_asset_id: UUID, now: datetime | None = None) -> bool:
        """Verify signature, scope, asset binding, and expiration."""


# Local Hmac Signed Access Provider
class LocalHmacSignedAccessProvider(SignedAccessProvider):
    """Internal HMAC-SHA256 read-grant verifier for development & contract tests.

    Never hardcodes a default TTL (``M08`` unresolved). Requires explicit
    ``signing_key`` of at least 32 bytes.
    """

    provider_name = "local_hmac"

    def __init__(self, signing_key: bytes, *, key_id: str = "k1") -> None:
        if not isinstance(signing_key, (bytes, bytearray)) or len(signing_key) < 32:
            raise MediaPolicyMissingError("Signing key must be at least 32 random bytes.")
        self._key = bytes(signing_key)
        self._key_id = key_id

    def _sig(self, payload: str) -> str:
        return hmac.new(self._key, payload.encode("utf-8"), hashlib.sha256).hexdigest()

    def issue_read_grant(self, *, asset: MediaAsset, ttl_seconds: int | None) -> SignedAccessGrant:
        if ttl_seconds is None or isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or ttl_seconds <= 0:
            raise MediaPolicyMissingError("Explicit positive ttl_seconds is required (M08 unresolved).")
        if not is_asset_available(asset):
            raise MediaAssetUnavailableError("Asset is not eligible for signed access.")
        expires_at = datetime.now(dt_tz.utc) + timedelta(seconds=ttl_seconds)
        exp_ts = int(expires_at.timestamp())
        payload = f"{self._key_id}.{asset.pk}.read.{exp_ts}"
        token = f"{payload}.{self._sig(payload)}"
        return SignedAccessGrant(
            asset_id=asset.pk,
            scope="read",
            expires_at=expires_at,
            token=token,
            provider_name=self.provider_name,
            bearer_revocable=False,
        )

    def verify_read_grant(self, *, token: str, expected_asset_id: UUID, now: datetime | None = None) -> bool:
        if not isinstance(token, str):
            raise MediaSigningError("Invalid signed access token.")
        parts = token.split(".")
        if len(parts) != 5:
            raise MediaSigningError("Malformed signed access token.")
        key_id, asset_id_s, scope, exp_s, provided_sig = parts
        if key_id != self._key_id or scope != "read" or asset_id_s != str(expected_asset_id):
            raise MediaSigningError("Signed access token scope or asset mismatch.")
        payload = ".".join(parts[:4])
        if not hmac.compare_digest(self._sig(payload), provided_sig):
            raise MediaSigningError("Signed access token signature is invalid.")
        try:
            exp_ts = int(exp_s)
        except ValueError as exc:
            raise MediaSigningError("Invalid signed access expiration.") from exc
        ts = int((now or datetime.now(dt_tz.utc)).timestamp())
        if ts >= exp_ts:
            raise MediaSigningError("Signed access token has expired.")
        return True


# S3 Presigned URL Contract
class S3PresignedUrlContract(SignedAccessProvider):
    """Deferred S3 / CloudFront presigned URL contract (fails closed)."""

    provider_name = "s3_presigned_deferred"

    def issue_read_grant(self, *, asset: MediaAsset, ttl_seconds: int | None) -> SignedAccessGrant:
        raise MediaPolicyMissingError(
            "S3/CloudFront presigned URL signing is deferred pending M05/M08 approval."
        )

    def verify_read_grant(self, *, token: str, expected_asset_id: UUID, now: datetime | None = None) -> bool:
        raise MediaPolicyMissingError(
            "S3/CloudFront presigned URL verification is deferred pending M05/M08 approval."
        )
