"""Provider-independent key management interfaces and local dev/test providers.

Production deployments MUST inject an external KMS/HSM provider (e.g. AWS KMS,
GCP Cloud KMS, Azure Key Vault, or HashiCorp Vault). Local development and
in-memory test providers strictly refuse to initialize when APP_ENV is
``production``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import base64
import binascii
from dataclasses import dataclass
import os
import secrets
import struct
from typing import Mapping

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .exceptions import DecryptionError, KeyConfigurationError, KeyUnavailableError

AES_256_KEY_BYTES = 32
GCM_NONCE_BYTES = 12
GCM_TAG_BYTES = 16
MAX_KEY_VERSION = 65535
_WRAP_AAD_PREFIX = b"mv-dek-wrap:v1:"


# Is Production
def _is_production(app_env: str | None) -> bool:
    if app_env is not None:
        return app_env.strip().lower() == "production"
    try:
        from django.conf import settings as django_settings

        if django_settings.configured:
            return str(getattr(django_settings, "APP_ENV", "development")).strip().lower() == "production"
    except Exception:
        # If Django settings cannot be inspected, inspect environment directly.
        pass
    return os.environ.get("APP_ENV", "development").strip().lower() == "production"


def _validate_version(version: int) -> int:
    if not isinstance(version, int) or isinstance(version, bool) or not (1 <= version <= MAX_KEY_VERSION):
        raise KeyConfigurationError("Key version must be an integer between 1 and 65535.")
    return version


# Validate Key Bytes
def _validate_key_bytes(raw_key: bytes, *, label: str = "Key") -> bytes:
    if not isinstance(raw_key, (bytes, bytearray)):
        raise KeyConfigurationError(f"{label} material must be bytes.")
    data = bytes(raw_key)
    if len(data) != AES_256_KEY_BYTES:
        raise KeyConfigurationError(f"{label} must be exactly 32 bytes (256 bits).")
    return data


# Decode Base64 Key
def _decode_base64_key(encoded: str, *, label: str = "Key") -> bytes:
    if not isinstance(encoded, str) or not encoded.strip():
        raise KeyConfigurationError(f"{label} value must be a non-empty base64 string.")
    cleaned = encoded.strip()
    try:
        raw = base64.b64decode(cleaned.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error, ValueError) as exc:
        raise KeyConfigurationError(f"{label} value is not valid strict base64.") from exc
    return _validate_key_bytes(raw, label=label)


# Parse Versioned Key Spec
def parse_versioned_key_spec(spec: str, *, label: str = "Key") -> dict[int, bytes]:
    """Parse ``"1:<base64>,2:<base64>"`` into a validated ``{version: key_bytes}`` dict."""
    if not isinstance(spec, str) or not spec.strip():
        raise KeyConfigurationError(f"{label} specification must be non-empty.")
    parsed: dict[int, bytes] = {}
    for entry in spec.split(","):
        item = entry.strip()
        if not item:
            continue
        if ":" not in item:
            raise KeyConfigurationError(f"{label} specification entries must use 'version:base64' format.")
        ver_raw, key_raw = item.split(":", 1)
        try:
            version = _validate_version(int(ver_raw.strip()))
        except ValueError as exc:
            raise KeyConfigurationError(f"{label} version must be an integer.") from exc
        if version in parsed:
            raise KeyConfigurationError(f"Duplicate {label.lower()} version {version} configured.")
        parsed[version] = _decode_base64_key(key_raw, label=f"{label} v{version}")
    if not parsed:
        raise KeyConfigurationError(f"At least one {label.lower()} must be configured.")
    return parsed


def _build_wrap_aad(kek_version: int, context_aad: bytes) -> bytes:
    return _WRAP_AAD_PREFIX + struct.pack(">H", kek_version) + b":" + context_aad


# Generate Ephemeral Test Key
def generate_ephemeral_test_key(*, app_env: str | None = None) -> bytes:
    """Generate a random 256-bit key strictly for non-production tests."""
    if _is_production(app_env):
        raise KeyConfigurationError("Ephemeral test key generation is forbidden in production.")
    return secrets.token_bytes(AES_256_KEY_BYTES)


# Wrapped Key
@dataclass(frozen=True, slots=True)
class WrappedKey:
    """Result of wrapping a per-record Data Encryption Key (DEK)."""

    key_version: int
    wrapped_key: bytes


# Key Management Provider
class KeyManagementProvider(ABC):
    """Provider-independent interface for wrapping and unwrapping DEKs."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Short identifier for logging and configuration validation."""

    @property
    @abstractmethod
    def is_development_only(self) -> bool:
        """Whether this provider is prohibited in production."""

    @property
    @abstractmethod
    def current_version(self) -> int:
        """Active KEK version used for new encryption operations."""

    @property
    @abstractmethod
    def available_versions(self) -> frozenset[int]:
        """All KEK versions available for decryption (active + retired)."""

    @abstractmethod
    def wrap_key(self, plaintext_dek: bytes, aad: bytes) -> WrappedKey:
        """Wrap a 32-byte DEK using the active KEK version."""

    @abstractmethod
    def unwrap_key(self, key_version: int, wrapped_key: bytes, aad: bytes) -> bytes:
        """Unwrap a DEK using the specified KEK version."""


# Local Aesgcm Key Provider
class _LocalAESGCMKeyProvider(KeyManagementProvider):
    """Shared local AES-256-GCM key-wrapping implementation (non-production only)."""

    def __init__(
        self,
        keys: Mapping[int, bytes],
        *,
        current_version: int,
        app_env: str | None = None,
    ) -> None:
        if _is_production(app_env):
            raise KeyConfigurationError(
                f"Provider '{self.provider_name}' is prohibited when APP_ENV=production."
            )
        if not keys:
            raise KeyConfigurationError("At least one key encryption key must be supplied.")
        validated: dict[int, bytes] = {}
        for ver, raw in keys.items():
            v = _validate_version(ver)
            if v in validated:
                raise KeyConfigurationError(f"Duplicate key version {v}.")
            validated[v] = _validate_key_bytes(raw, label=f"KEK v{v}")
        active = _validate_version(current_version)
        if active not in validated:
            raise KeyConfigurationError("Active KEK version is not present in configured keys.")
        self._keys = validated
        self._current_version = active

    @property
    def is_development_only(self) -> bool:
        return True

    @property
    def current_version(self) -> int:
        return self._current_version

    @property
    def available_versions(self) -> frozenset[int]:
        return frozenset(self._keys.keys())

    def wrap_key(self, plaintext_dek: bytes, aad: bytes) -> WrappedKey:
        dek = _validate_key_bytes(plaintext_dek, label="DEK")
        if not isinstance(aad, (bytes, bytearray)):
            raise KeyConfigurationError("Wrap AAD must be bytes.")
        nonce = os.urandom(GCM_NONCE_BYTES)
        kek = self._keys[self._current_version]
        wrapped_ct = AESGCM(kek).encrypt(
            nonce,
            dek,
            _build_wrap_aad(self._current_version, bytes(aad)),
        )
        return WrappedKey(key_version=self._current_version, wrapped_key=nonce + wrapped_ct)

    def unwrap_key(self, key_version: int, wrapped_key: bytes, aad: bytes) -> bytes:
        version = _validate_version(key_version)
        kek = self._keys.get(version)
        if kek is None:
            raise KeyUnavailableError(f"KEK version {version} is not available.")
        if not isinstance(wrapped_key, (bytes, bytearray)):
            raise DecryptionError("Wrapped key must be bytes.")
        blob = bytes(wrapped_key)
        expected_len = GCM_NONCE_BYTES + AES_256_KEY_BYTES + GCM_TAG_BYTES
        if len(blob) != expected_len:
            raise DecryptionError("Wrapped key payload has an invalid length.")
        if not isinstance(aad, (bytes, bytearray)):
            raise DecryptionError("Unwrap AAD must be bytes.")
        nonce = blob[:GCM_NONCE_BYTES]
        ct = blob[GCM_NONCE_BYTES:]
        try:
            return AESGCM(kek).decrypt(
                nonce,
                ct,
                _build_wrap_aad(version, bytes(aad)),
            )
        except InvalidTag as exc:
            raise DecryptionError("DEK authentication failed.") from exc

    def export_fingerprints_for_separation_check(self) -> tuple[bytes, ...]:
        """Return raw keys solely for startup separation checks against lookup keys.

        Callers must never log, serialize, or expose the returned bytes.
        """
        return tuple(self._keys.values())

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}(provider={self.provider_name!r}, "
            f"current_version={self._current_version}, "
            f"versions={sorted(self._keys.keys())})"
        )


# Local Dev Key Provider
class LocalDevKeyProvider(_LocalAESGCMKeyProvider):
    """Local development KEK provider loaded from external environment config."""

    provider_name = "local_dev"

    @classmethod
    def from_env_spec(
        cls,
        key_spec: str,
        *,
        current_version: int,
        app_env: str | None = None,
    ) -> "LocalDevKeyProvider":
        if _is_production(app_env):
            raise KeyConfigurationError(
                "LocalDevKeyProvider is prohibited when APP_ENV=production."
            )
        keys = parse_versioned_key_spec(key_spec, label="KEK")
        return cls(keys, current_version=current_version, app_env=app_env)


# In Memory Test Key Provider
class InMemoryTestKeyProvider(_LocalAESGCMKeyProvider):
    """In-memory KEK provider exclusively for automated tests."""

    provider_name = "in_memory_test"


# Get KMS Provider
def get_kms_provider(settings_obj: object | None = None) -> KeyManagementProvider:
    """Resolve the configured KMS provider and fail closed on invalid config."""
    if settings_obj is None:
        from django.conf import settings as settings_obj

    app_env = str(getattr(settings_obj, "APP_ENV", "development")).strip().lower()
    enabled = bool(getattr(settings_obj, "VENDOR_CRYPTO_ENABLED", False))
    provider_name = str(getattr(settings_obj, "VENDOR_KMS_PROVIDER", "")).strip().lower()

    if not enabled:
        raise KeyConfigurationError("Vendor cryptographic services are disabled.")

    if not provider_name:
        raise KeyConfigurationError("VENDOR_KMS_PROVIDER must be configured.")

    if app_env == "production":
        if provider_name in {"local_dev", "in_memory_test"}:
            raise KeyConfigurationError(
                f"KMS provider '{provider_name}' is prohibited when APP_ENV=production."
            )
        raise KeyConfigurationError(
            f"KMS provider '{provider_name}' is not installed in this build."
        )

    if provider_name == "local_dev":
        spec = str(getattr(settings_obj, "VENDOR_KMS_DEV_KEYS", ""))
        raw_version = getattr(settings_obj, "VENDOR_KMS_ACTIVE_VERSION", 0)
        try:
            active_version = int(raw_version)
        except (TypeError, ValueError) as exc:
            raise KeyConfigurationError("VENDOR_KMS_ACTIVE_VERSION must be an integer.") from exc
        return LocalDevKeyProvider.from_env_spec(
            spec,
            current_version=active_version,
            app_env=app_env,
        )

    raise KeyConfigurationError(f"Unsupported KMS provider '{provider_name}'.")
