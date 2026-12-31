"""Reusable, provider-independent media storage adapters (SPA-12C).

Reuses ``core.security.private_storage`` helpers and ``core.security.malware``
scan types without modifying existing KYC or return-evidence storage flows.

- ``LocalDevMediaStorageAdapter`` is strictly for local development & tests
  (prohibited when ``APP_ENV=production``).
- ``S3MediaStorageContract`` documents the deferred production object-storage
  contract and fails closed until provider selection and ``boto3`` approval.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import tempfile
from typing import BinaryIO

from core.security.exceptions import KeyConfigurationError, MalwareScanError, PrivateStorageError
from core.security.malware import ScanResult, ScanStatus
from core.security.private_storage import (
    _is_production,
    _paths_overlap,
    _validate_digest,
    generate_opaque_ref,
    validate_opaque_ref,
)
from media_assets.models import MediaStorageZone

DEFAULT_CHUNK_SIZE = 65536


# Media Object Info
@dataclass(frozen=True, slots=True)
class MediaObjectInfo:
    """Immutable metadata for a stored object (never includes raw bytes or paths)."""

    object_ref: str
    zone: MediaStorageZone
    byte_size: int
    sha256_digest: str


# Abstract Media Storage Adapter Contract
class MediaStorageAdapter(ABC):
    """Provider-independent interface for quarantined, clean-private, and public media."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Stable lowercase provider identifier matching ``MediaAsset.storage_provider``."""

    @property
    @abstractmethod
    def is_development_only(self) -> bool:
        """Whether this adapter is strictly prohibited when ``APP_ENV=production``."""

    @abstractmethod
    def put_quarantine_stream(
        self,
        stream: BinaryIO,
        *,
        object_ref: str | None = None,
        max_bytes: int | None = None,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ) -> MediaObjectInfo:
        """Stream bytes into the QUARANTINE zone with incremental SHA-256 hashing."""

    @abstractmethod
    def open_stream(
        self,
        object_ref: str,
        *,
        zone: MediaStorageZone,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ) -> Iterator[bytes]:
        """Yield object bytes from ``zone`` in bounded chunks."""

    @abstractmethod
    def read_bytes(
        self,
        object_ref: str,
        *,
        zone: MediaStorageZone,
        expected_digest: str | None = None,
    ) -> bytes:
        """Read full object bytes and optionally verify SHA-256 digest."""

    @abstractmethod
    def exists(self, object_ref: str, *, zone: MediaStorageZone) -> bool:
        """Return True iff the object exists in ``zone``."""

    @abstractmethod
    def stat(
        self,
        object_ref: str,
        *,
        zone: MediaStorageZone,
        compute_digest: bool = False,
    ) -> MediaObjectInfo:
        """Return object metadata (size and optional SHA-256)."""

    @abstractmethod
    def promote(
        self,
        object_ref: str,
        *,
        source_zone: MediaStorageZone,
        target_zone: MediaStorageZone,
        expected_digest: str,
        scan_result: ScanResult,
        sanitized: bool = False,
    ) -> MediaObjectInfo:
        """Promote an object only after an explicit CLEAN scan and digest verification."""

    # Delete Enforcement
    @abstractmethod
    def delete(self, object_ref: str, *, zone: MediaStorageZone) -> bool:
        """Delete an object inside ``zone`` (returns False if already absent)."""

    @abstractmethod
    def iter_refs(self, zone: MediaStorageZone) -> Iterator[str]:
        """Iterate opaque object refs currently present in ``zone`` (for dry-run audits)."""


# Validate Ref
def _validate_ref(object_ref: str | None) -> str:
    ref = generate_opaque_ref() if object_ref is None else object_ref
    safe = validate_opaque_ref(ref)
    if len(safe) < 32 or len(safe) > 128:
        raise PrivateStorageError("Object reference length must be between 32 and 128 characters.")
    return safe


# Local Development Filesystem Storage Adapter
class LocalDevMediaStorageAdapter(MediaStorageAdapter):
    """Local filesystem adapter strictly isolated for development and testing.

    Maintains separate ``quarantine``, ``clean``, and ``public`` directories.
    Strictly refuses ``APP_ENV=production`` and strictly refuses any overlap
    between private zones and ``MEDIA_ROOT`` or the public zone.
    """

    provider_name = "local_dev"

    def __init__(
        self,
        *,
        private_root: str | Path,
        public_root: str | Path,
        media_root: str | Path,
        app_env: str | None = None,
    ) -> None:
        if _is_production(app_env):
            raise PrivateStorageError(
                "LocalDevMediaStorageAdapter is prohibited when APP_ENV=production."
            )
        if not private_root or not str(private_root).strip():
            raise PrivateStorageError("private_root must be configured.")
        if not public_root or not str(public_root).strip():
            raise PrivateStorageError("public_root must be configured.")
        if not media_root or not str(media_root).strip():
            raise PrivateStorageError("MEDIA_ROOT must be provided to enforce isolation.")

        priv = Path(private_root).resolve(strict=False)
        pub = Path(public_root).resolve(strict=False)
        media = Path(media_root).resolve(strict=False)

        if _paths_overlap(priv, media):
            raise PrivateStorageError("private_root must not overlap with public MEDIA_ROOT.")
        if _paths_overlap(priv, pub):
            raise PrivateStorageError("private_root must not overlap with public_root.")

        self._private_root = priv
        self._public_root = pub
        self._zones: dict[MediaStorageZone, Path] = {
            MediaStorageZone.QUARANTINE: priv / "quarantine",
            MediaStorageZone.CLEAN: priv / "clean",
            MediaStorageZone.PUBLIC: pub,
        }
        for zone, zdir in self._zones.items():
            if zdir.is_symlink():
                raise PrivateStorageError(f"Zone directory '{zone}' cannot be a symlink.")
            zdir.mkdir(parents=True, exist_ok=True)
            mode = 0o755 if zone == MediaStorageZone.PUBLIC else 0o700
            with suppress(OSError):
                os.chmod(zdir, mode)

    @property
    def is_development_only(self) -> bool:
        return True

    def _resolve_target(self, object_ref: str, zone: MediaStorageZone) -> Path:
        safe_ref = _validate_ref(object_ref)
        if zone not in self._zones:
            raise PrivateStorageError("Storage zone is not writable/readable.")
        zdir = self._zones[zone]
        if zdir.is_symlink():
            raise PrivateStorageError("Zone directory cannot be a symlink.")
        zdir_resolved = zdir.resolve(strict=False)
        candidate = zdir_resolved / safe_ref
        if candidate.is_symlink():
            raise PrivateStorageError("Symlink objects are forbidden in media storage.")
        resolved = candidate.resolve(strict=False)
        if not resolved.is_relative_to(zdir_resolved) or resolved == zdir_resolved:
            raise PrivateStorageError("Resolved media path escapes zone boundary.")
        return resolved

    def put_quarantine_stream(
        self,
        stream: BinaryIO,
        *,
        object_ref: str | None = None,
        max_bytes: int | None = None,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ) -> MediaObjectInfo:
        if chunk_size <= 0:
            raise PrivateStorageError("chunk_size must be positive.")
        if max_bytes is not None and max_bytes <= 0:
            raise PrivateStorageError("max_bytes must be positive.")
        safe_ref = _validate_ref(object_ref)
        target = self._resolve_target(safe_ref, MediaStorageZone.QUARANTINE)
        if target.exists():
            raise PrivateStorageError("Quarantine object reference already exists.")

        fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=str(target.parent))
        tmp_path = Path(tmp_name)
        hasher = hashlib.sha256()
        total = 0
        try:
            with os.fdopen(fd, "wb") as handle:
                while True:
                    chunk = stream.read(chunk_size)
                    if not chunk:
                        break
                    if not isinstance(chunk, (bytes, bytearray)):
                        raise PrivateStorageError("Upload stream must yield bytes.")
                    total += len(chunk)
                    if max_bytes is not None and total > max_bytes:
                        raise PrivateStorageError("Upload stream exceeds configured max_bytes limit.")
                    hasher.update(chunk)
                    handle.write(chunk)
                if total == 0:
                    raise PrivateStorageError("Empty upload stream is not permitted.")
                handle.flush()
                os.fsync(handle.fileno())
            with suppress(OSError):
                os.chmod(tmp_path, 0o600)
            # Atomic link/replace without silently overwriting an existing file.
            if target.exists():
                raise PrivateStorageError("Quarantine object reference already exists.")
            os.replace(tmp_path, target)
            return MediaObjectInfo(
                object_ref=safe_ref,
                zone=MediaStorageZone.QUARANTINE,
                byte_size=total,
                sha256_digest=hasher.hexdigest(),
            )
        except PrivateStorageError:
            with suppress(OSError):
                tmp_path.unlink(missing_ok=True)
            raise
        except Exception as exc:
            with suppress(OSError):
                tmp_path.unlink(missing_ok=True)
            raise PrivateStorageError("Failed to persist quarantined media object.") from exc

    def open_stream(
        self,
        object_ref: str,
        *,
        zone: MediaStorageZone,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ) -> Iterator[bytes]:
        target = self._resolve_target(object_ref, zone)
        if not target.is_file():
            raise PrivateStorageError("Requested media object was not found.")
        with target.open("rb") as handle:
            while True:
                chunk = handle.read(chunk_size)
                if not chunk:
                    break
                yield chunk

    def read_bytes(
        self,
        object_ref: str,
        *,
        zone: MediaStorageZone,
        expected_digest: str | None = None,
    ) -> bytes:
        chunks = list(self.open_stream(object_ref, zone=zone))
        payload = b"".join(chunks)
        if expected_digest is not None:
            exp = _validate_digest(expected_digest)
            if hashlib.sha256(payload).hexdigest() != exp:
                raise PrivateStorageError("Media object checksum verification failed.")
        return payload

    def exists(self, object_ref: str, *, zone: MediaStorageZone) -> bool:
        target = self._resolve_target(object_ref, zone)
        return target.is_file()

    def stat(
        self,
        object_ref: str,
        *,
        zone: MediaStorageZone,
        compute_digest: bool = False,
    ) -> MediaObjectInfo:
        target = self._resolve_target(object_ref, zone)
        if not target.is_file():
            raise PrivateStorageError("Requested media object was not found.")
        size = target.stat().st_size
        digest = ""
        if compute_digest:
            hasher = hashlib.sha256()
            for chunk in self.open_stream(object_ref, zone=zone):
                hasher.update(chunk)
            digest = hasher.hexdigest()
        return MediaObjectInfo(
            object_ref=object_ref,
            zone=zone,
            byte_size=size,
            sha256_digest=digest,
        )

    def promote(
        self,
        object_ref: str,
        *,
        source_zone: MediaStorageZone,
        target_zone: MediaStorageZone,
        expected_digest: str,
        scan_result: ScanResult,
        sanitized: bool = False,
    ) -> MediaObjectInfo:
        if not isinstance(scan_result, ScanResult) or scan_result.status != ScanStatus.CLEAN:
            raise MalwareScanError("Only objects with an explicit CLEAN scan result may be promoted.")
        if source_zone != MediaStorageZone.QUARANTINE:
            raise PrivateStorageError("Promotion is permitted only from the QUARANTINE zone.")
        if target_zone not in (MediaStorageZone.CLEAN, MediaStorageZone.PUBLIC):
            raise PrivateStorageError("Target promotion zone must be CLEAN or PUBLIC.")
        if target_zone == MediaStorageZone.PUBLIC and not sanitized:
            raise PrivateStorageError("Public promotion requires explicit image sanitization.")

        exp = _validate_digest(expected_digest)
        src = self._resolve_target(object_ref, source_zone)
        dst = self._resolve_target(object_ref, target_zone)
        if not src.is_file():
            raise PrivateStorageError("Source quarantined object was not found.")
        if dst.exists():
            raise PrivateStorageError("Destination object already exists.")

        info = self.stat(object_ref, zone=source_zone, compute_digest=True)
        if info.sha256_digest != exp:
            raise PrivateStorageError("Quarantined object checksum mismatch.")

        os.replace(src, dst)
        with suppress(OSError):
            os.chmod(dst, 0o644 if target_zone == MediaStorageZone.PUBLIC else 0o600)
        return MediaObjectInfo(
            object_ref=object_ref,
            zone=target_zone,
            byte_size=info.byte_size,
            sha256_digest=info.sha256_digest,
        )

    # Delete Enforcement
    def delete(self, object_ref: str, *, zone: MediaStorageZone) -> bool:
        target = self._resolve_target(object_ref, zone)
        if not target.exists():
            return False
        target.unlink()
        return True

    def iter_refs(self, zone: MediaStorageZone) -> Iterator[str]:
        if zone not in self._zones:
            return
        zdir = self._zones[zone]
        if not zdir.is_dir() or zdir.is_symlink():
            return
        for entry in zdir.iterdir():
            if entry.name.startswith(".tmp-"):
                continue
            if entry.is_symlink() or not entry.is_file():
                continue
            yield entry.name


# S3 Media Storage Contract
@dataclass(frozen=True, slots=True)
class S3MediaStorageContract:
    """Deferred production contract for Amazon S3 / S3-compatible object storage.

    Documents required invariants without importing ``boto3`` or provisioning
    AWS resources:
    - Separate buckets for ``quarantine``, ``clean`` (private, SSE-KMS, block
      public access), and ``public`` (OAC-backed CDN only).
    - Immutable opaque object keys (never overwrite existing keys).
    - Least-privilege IAM roles per zone; checksum verification via SHA-256.
    - Explicit connect/read timeouts and bounded idempotent retries.
    """

    quarantine_bucket: str
    clean_private_bucket: str
    public_bucket: str
    region: str
    kms_key_id: str | None = None
    connect_timeout_seconds: int = 5
    read_timeout_seconds: int = 30
    max_attempts: int = 3

    def build_adapter(self) -> MediaStorageAdapter:
        raise KeyConfigurationError(
            "S3 media storage adapter is deferred pending provider approval and boto3 installation."
        )


# Get Media Storage Adapter
def get_media_storage_adapter(settings_obj: object | None = None) -> MediaStorageAdapter:
    """Resolve configured media storage adapter, failing closed when unset/production-dev."""
    if settings_obj is None:
        from django.conf import settings as settings_obj

    app_env = str(getattr(settings_obj, "APP_ENV", "development")).strip().lower()
    backend = str(getattr(settings_obj, "MEDIA_STORAGE_BACKEND", "")).strip().lower()
    if not backend:
        raise KeyConfigurationError("MEDIA_STORAGE_BACKEND is not configured.")
    if app_env == "production" and backend in {"local_dev", "local"}:
        raise PrivateStorageError("Local development media storage is prohibited in production.")
    if backend == "local_dev":
        return LocalDevMediaStorageAdapter(
            private_root=getattr(settings_obj, "PRIVATE_STORAGE_ROOT", ""),
            public_root=getattr(settings_obj, "PUBLIC_MEDIA_STORAGE_ROOT", ""),
            media_root=getattr(settings_obj, "MEDIA_ROOT", ""),
            app_env=app_env,
        )
    if backend in {"s3", "r2", "s3_compatible"}:
        raise KeyConfigurationError(
            f"Media storage backend '{backend}' is deferred pending provider approval and boto3 installation."
        )
    raise PrivateStorageError(f"Unsupported MEDIA_STORAGE_BACKEND '{backend}'.")
