"""Canonical authenticated encryption context (AAD) binding."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any
from uuid import UUID

from .exceptions import InvalidContextError

_IDENTIFIER_RE = re.compile(r"\A[a-z][a-z0-9_]{0,63}\Z")
_FIELD_RE = re.compile(r"\A[a-z][a-z0-9_]{0,63}\Z")
_RECORD_ID_RE = re.compile(r"\A[A-Za-z0-9_-]{1,64}\Z")


# Normalize UUID Or ID
def _normalize_uuid_or_id(value: Any, name: str) -> str:
    if isinstance(value, UUID):
        return str(value)
    if not isinstance(value, str):
        raise InvalidContextError(f"Encryption context '{name}' must be a string or UUID.")
    cleaned = value.strip()
    if not cleaned or not _RECORD_ID_RE.match(cleaned):
        raise InvalidContextError(f"Encryption context '{name}' has an invalid format.")
    try:
        return str(UUID(cleaned))
    except ValueError:
        return cleaned


# Normalize Label
def _normalize_label(value: Any, name: str, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str):
        raise InvalidContextError(f"Encryption context '{name}' must be a string.")
    cleaned = value.strip().lower()
    if not cleaned or not pattern.match(cleaned):
        raise InvalidContextError(f"Encryption context '{name}' has an invalid format.")
    return cleaned


# Encryption Context
@dataclass(frozen=True, slots=True)
class EncryptionContext:
    """Binds ciphertext to its exact owning vendor, model, record, and field.

    Authenticated via AES-GCM Additional Authenticated Data (AAD) and DEK
    wrapping AAD so ciphertext cannot be transplanted across vendors, rows,
    models, or fields.
    """

    app: str
    model: str
    vendor_id: str | UUID
    record_id: str | UUID
    field: str
    version: int = 1

    def __post_init__(self) -> None:
        app = _normalize_label(self.app, "app", _IDENTIFIER_RE)
        model = _normalize_label(self.model, "model", _IDENTIFIER_RE)
        vendor_id = _normalize_uuid_or_id(self.vendor_id, "vendor_id")
        record_id = _normalize_uuid_or_id(self.record_id, "record_id")
        field = _normalize_label(self.field, "field", _FIELD_RE)
        if not isinstance(self.version, int) or isinstance(self.version, bool) or self.version < 1 or self.version > 65535:
            raise InvalidContextError("Encryption context 'version' must be an integer between 1 and 65535.")
        object.__setattr__(self, "app", app)
        object.__setattr__(self, "model", model)
        object.__setattr__(self, "vendor_id", vendor_id)
        object.__setattr__(self, "record_id", record_id)
        object.__setattr__(self, "field", field)

    def to_aad_bytes(self) -> bytes:
        """Serialize deterministically to UTF-8 canonical JSON bytes."""
        payload = {
            "app": self.app,
            "field": self.field,
            "model": self.model,
            "record_id": self.record_id,
            "v": self.version,
            "vendor_id": self.vendor_id,
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")

    def __repr__(self) -> str:
        # Context contains non-secret identifiers only; still keep concise.
        return (
            f"EncryptionContext(app={self.app!r}, model={self.model!r}, "
            f"field={self.field!r}, version={self.version})"
        )
