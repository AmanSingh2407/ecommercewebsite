"""Private document storage abstraction and local development-only backend.

Guarantees:
- Opaque object references matching ``vendors.models._opaque`` (``[A-Za-z0-9_-]+``).
- Local development storage strictly refuses ``APP_ENV=production`` and strictly
  refuses any root overlapping with public ``MEDIA_ROOT``.
- Separate ``quarantine`` and ``clean`` storage zones.
- Promotion from quarantine to clean requires an explicit ``ScanStatus.CLEAN``
  verdict AND a matching SHA-256 integrity digest.
- No public URLs are ever returned.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
import hashlib
import os
from pathlib import Path
import re
import secrets
import tempfile

from .exceptions import KeyConfigurationError, MalwareScanError, PrivateStorageError
from .file_validation import ValidatedFileResult
from .malware import ScanResult, ScanStatus

OPAQUE_REF_RE = re.compile(r"\A[A-Za-z0-9_-]+\Z")
_DIGEST_RE = re.compile(r"\A[0-9a-f]{64}\Z")


# Storage Zone
class StorageZone(StrEnum):
    """Logical isolation zones for uploaded private documents."""

    QUARANTINE = "quarantine"
    CLEAN = "clean"


# Stored Object
@dataclass(frozen=True, slots=True)
class StoredObject:
    """Metadata describing an object stored in private storage."""

    object_ref: str
    zone: StorageZone
    media_type: str
    byte_size: int
    sha256_digest: str


# Access Handle
@dataclass(frozen=True, slots=True)
class AccessHandle:
    """Time-limited internal access descriptor (never a public ``/media/`` URL)."""

    object_ref: str
    zone: StorageZone
    expires_at: datetime
    provider_name: str
    url: str | None = None


# Generate Opaque Ref
def generate_opaque_ref() -> str:
    """Generate a cryptographically random opaque storage identifier (43 chars)."""
    return secrets.token_urlsafe(32)


# Validate Opaque Ref
def validate_opaque_ref(object_ref: str) -> str:
    """Reject any path separators, traversal sequences, extensions, or blanks."""
    if not isinstance(object_ref, str) or not OPAQUE_REF_RE.match(object_ref) or len(object_ref) > 255:
        raise PrivateStorageError("Invalid opaque object reference.")
    return object_ref


def _validate_digest(digest: str) -> str:
    if not isinstance(digest, str) or not _DIGEST_RE.match(digest):
        raise PrivateStorageError("Invalid SHA-256 digest format.")
    return digest


# Paths Overlap
def _paths_overlap(candidate: Path, forbidden: Path) -> bool:
    """Return True if candidate equals, is inside, or is a parent of forbidden."""
    cand = candidate.resolve(strict=False)
    forb = forbidden.resolve(strict=False)
    return cand == forb or cand.is_relative_to(forb) or forb.is_relative_to(cand)


# Is Production
def _is_production(app_env: str | None) -> bool:
    if app_env is not None:
        return app_env.strip().lower() == "production"
    try:
        from django.conf import settings as django_settings

        if django_settings.configured:
            return str(getattr(django_settings, "APP_ENV", "development")).strip().lower() == "production"
    except Exception:
        pass
    return os.environ.get("APP_ENV", "development").strip().lower() == "production"


# Private Storage Backend
class PrivateStorageBackend(ABC):
    """Provider-independent interface for private KYC/evidence object storage."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Identifier of the storage backend."""

    @property
    @abstractmethod
    def is_development_only(self) -> bool:
        """Whether this backend is prohibited in production."""

    @abstractmethod
    def put_quarantine(self, data: bytes, *, validated: ValidatedFileResult) -> StoredObject:
        """Write validated bytes into quarantine under a freshly generated opaque ref."""

    @abstractmethod
    def promote_to_clean(
        self,
        object_ref: str,
        *,
        expected_digest: str,
        scan_result: ScanResult,
        media_type: str,
    ) -> StoredObject:
        """Promote a quarantined object to clean ONLY after a verified CLEAN scan."""

    @abstractmethod
    def open_object(
        self,
        object_ref: str,
        *,
        zone: StorageZone,
        expected_digest: str | None = None,
    ) -> bytes:
        """Read object bytes from the specified zone and optionally verify SHA-256."""

    @abstractmethod
    def exists(self, object_ref: str, *, zone: StorageZone) -> bool:
        """Check whether an object exists in the specified zone."""

    # Delete Enforcement
    @abstractmethod
    def delete(self, object_ref: str, *, zone: StorageZone) -> bool:
        """Delete an object from the specified zone."""

    @abstractmethod
    def issue_read_handle(
        self,
        object_ref: str,
        *,
        zone: StorageZone,
        ttl_seconds: int = 60,
    ) -> AccessHandle:
        """Issue a time-limited internal handle (never a public URL)."""


# Local Private Storage Backend
class LocalPrivateStorageBackend(PrivateStorageBackend):
    """Filesystem storage backend strictly for local development and tests."""

    provider_name = "local_dev"

    def __init__(
        self,
        root_dir: str | Path,
        *,
        media_root: str | Path,
        app_env: str | None = None,
    ) -> None:
        if _is_production(app_env):
            raise PrivateStorageError(
                "LocalPrivateStorageBackend is prohibited when APP_ENV=production."
            )
        if not root_dir or not str(root_dir).strip():
            raise PrivateStorageError("Private storage root directory must be configured.")
        if not media_root or not str(media_root).strip():
            raise PrivateStorageError("MEDIA_ROOT must be provided to enforce storage isolation.")

        root_path = Path(root_dir).resolve(strict=False)
        media_path = Path(media_root).resolve(strict=False)
        if _paths_overlap(root_path, media_path):
            raise PrivateStorageError(
                "Private storage root must be strictly isolated from public MEDIA_ROOT."
            )

        self._root = root_path
        self._zones = {
            StorageZone.QUARANTINE: self._root / StorageZone.QUARANTINE.value,
            StorageZone.CLEAN: self._root / StorageZone.CLEAN.value,
        }
        for zone_dir in self._zones.values():
            zone_dir.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(zone_dir, 0o700)
            except OSError:
                pass
        try:
            os.chmod(self._root, 0o700)
        except OSError:
            pass

    @property
    def is_development_only(self) -> bool:
        return True

    @property
    def root_dir(self) -> Path:
        return self._root

    def _resolve_target(self, object_ref: str, zone: StorageZone) -> Path:
        safe_ref = validate_opaque_ref(object_ref)
        if zone not in self._zones:
            raise PrivateStorageError("Invalid storage zone.")
        zone_dir = self._zones[zone].resolve(strict=False)
        target = zone_dir / safe_ref
        if target.is_symlink():
            raise PrivateStorageError("Symlink objects are forbidden in private storage.")
        resolved = target.resolve(strict=False)
        if not resolved.is_relative_to(zone_dir) or resolved == zone_dir:
            raise PrivateStorageError("Resolved storage path escapes zone boundary.")
        return resolved

    def _atomic_write(self, target: Path, data: bytes) -> None:
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=str(target.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            os.replace(tmp_path, target)
        except Exception as exc:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise PrivateStorageError("Failed to persist private storage object.") from exc

    def put_quarantine(self, data: bytes, *, validated: ValidatedFileResult) -> StoredObject:
        if not isinstance(data, (bytes, bytearray)):
            raise PrivateStorageError("Object data must be bytes.")
        payload = bytes(data)
        if len(payload) != validated.byte_size:
            raise PrivateStorageError("Object byte size does not match validated metadata.")
        actual_digest = hashlib.sha256(payload).hexdigest()
        if actual_digest != validated.sha256_digest:
            raise PrivateStorageError("Object digest does not match validated metadata.")

        object_ref = generate_opaque_ref()
        target = self._resolve_target(object_ref, StorageZone.QUARANTINE)
        self._atomic_write(target, payload)
        return StoredObject(
            object_ref=object_ref,
            zone=StorageZone.QUARANTINE,
            media_type=validated.media_type,
            byte_size=validated.byte_size,
            sha256_digest=actual_digest,
        )

    def promote_to_clean(
        self,
        object_ref: str,
        *,
        expected_digest: str,
        scan_result: ScanResult,
        media_type: str,
    ) -> StoredObject:
        if not isinstance(scan_result, ScanResult) or scan_result.status != ScanStatus.CLEAN:
            raise MalwareScanError(
                "Only documents with an explicit CLEAN scan verdict may be promoted."
            )
        digest = _validate_digest(expected_digest)
        src = self._resolve_target(object_ref, StorageZone.QUARANTINE)
        dst = self._resolve_target(object_ref, StorageZone.CLEAN)
        if not src.exists():
            raise PrivateStorageError("Quarantined object was not found.")
        payload = src.read_bytes()
        actual_digest = hashlib.sha256(payload).hexdigest()
        if actual_digest != digest:
            raise PrivateStorageError("Quarantined object integrity check failed.")
        if dst.exists():
            raise PrivateStorageError("Destination object already exists in clean zone.")
        os.replace(src, dst)
        try:
            os.chmod(dst, 0o600)
        except OSError:
            pass
        return StoredObject(
            object_ref=object_ref,
            zone=StorageZone.CLEAN,
            media_type=media_type,
            byte_size=len(payload),
            sha256_digest=actual_digest,
        )

    def open_object(
        self,
        object_ref: str,
        *,
        zone: StorageZone,
        expected_digest: str | None = None,
    ) -> bytes:
        target = self._resolve_target(object_ref, zone)
        if not target.exists():
            raise PrivateStorageError("Requested private object was not found.")
        payload = target.read_bytes()
        if expected_digest is not None:
            digest = _validate_digest(expected_digest)
            actual_digest = hashlib.sha256(payload).hexdigest()
            if actual_digest != digest:
                raise PrivateStorageError("Private object integrity verification failed.")
        return payload

    def exists(self, object_ref: str, *, zone: StorageZone) -> bool:
        target = self._resolve_target(object_ref, zone)
        return target.is_file()

    # Delete Enforcement
    def delete(self, object_ref: str, *, zone: StorageZone) -> bool:
        target = self._resolve_target(object_ref, zone)
        if not target.exists():
            return False
        target.unlink()
        return True

    def issue_read_handle(
        self,
        object_ref: str,
        *,
        zone: StorageZone,
        ttl_seconds: int = 60,
    ) -> AccessHandle:
        if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool) or not (1 <= ttl_seconds <= 300):
            raise PrivateStorageError("Access handle TTL must be between 1 and 300 seconds.")
        if not self.exists(object_ref, zone=zone):
            raise PrivateStorageError("Requested private object was not found.")
        return AccessHandle(
            object_ref=object_ref,
            zone=zone,
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds),
            provider_name=self.provider_name,
            url=None,
        )


# Get Private Storage Backend
def get_private_storage_backend(settings_obj: object | None = None) -> PrivateStorageBackend:
    """Resolve the configured private storage backend and fail closed in production."""
    if settings_obj is None:
        from django.conf import settings as settings_obj

    app_env = str(getattr(settings_obj, "APP_ENV", "development")).strip().lower()
    enabled = bool(getattr(settings_obj, "VENDOR_CRYPTO_ENABLED", False))
    backend = str(getattr(settings_obj, "PRIVATE_STORAGE_BACKEND", "")).strip().lower()

    if not enabled:
        raise KeyConfigurationError("Vendor private storage services are disabled.")
    if not backend:
        raise KeyConfigurationError("PRIVATE_STORAGE_BACKEND must be configured.")

    if app_env == "production":
        if backend in {"local_dev", "local"}:
            raise PrivateStorageError(
                "Local private storage backend is prohibited when APP_ENV=production."
            )
        raise PrivateStorageError(
            f"Private storage backend '{backend}' is not installed in this build."
        )

    if backend == "local_dev":
        root_dir = getattr(settings_obj, "PRIVATE_STORAGE_ROOT", "")
        media_root = getattr(settings_obj, "MEDIA_ROOT", "")
        return LocalPrivateStorageBackend(root_dir, media_root=media_root, app_env=app_env)

    raise PrivateStorageError(f"Unsupported private storage backend '{backend}'.")
