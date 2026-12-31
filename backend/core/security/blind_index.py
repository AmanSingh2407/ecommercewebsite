"""Keyed HMAC-SHA256 blind indexes for duplicate matching without plaintext storage.

Matching scope policy:
- ``MatchingScope.PLATFORM_WIDE`` is the approved scope for PAN (``pan_match``)
  and bank account (``number_match``) duplicate/fraud checks across sellers.
  Callers MUST return only safe boolean or opaque conflict responses and MUST
  NEVER expose which other vendor owns the matching record.
- ``MatchingScope.VENDOR_SCOPED`` binds the vendor identifier into the HMAC
  input and is reserved for future intra-vendor lookups.

Binary index layout (36 bytes, suitable for PostgreSQL ``bytea`` / ``BinaryField``):
    [1B format_ver = 0x01][1B purpose_id][2B key_version uint16 BE][32B HMAC-SHA256]

Purpose-specific keys (``pan_lookup`` vs ``bank_lookup``) MUST be distinct from
each other and from every encryption KEK.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import IntEnum, StrEnum
import hmac
import hashlib
import re
import struct

from .exceptions import KeyConfigurationError, KeyUnavailableError, MatchingError
from .kms import _validate_key_bytes, _validate_version, parse_versioned_key_spec

INDEX_FORMAT_VERSION = 0x01
_HEADER_STRUCT = struct.Struct(">BBH")
INDEX_TOTAL_BYTES = _HEADER_STRUCT.size + 32  # 36 bytes

_PAN_RE = re.compile(r"\A[A-Z]{5}[0-9]{4}[A-Z]\Z")
_IFSC_RE = re.compile(r"\A[A-Z]{4}0[A-Z0-9]{6}\Z")
_ACCOUNT_DIGITS_RE = re.compile(r"\A[0-9]{6,34}\Z")


# Matching Scope
class MatchingScope(StrEnum):
    """Explicitly declares whether a blind index matches across vendors or within one."""

    PLATFORM_WIDE = "platform_wide"
    VENDOR_SCOPED = "vendor_scoped"


# Index Purpose
class IndexPurpose(IntEnum):
    """Domain-separation identifier embedded in both HMAC input and output header."""

    PAN = 0x01
    BANK_ACCOUNT = 0x02
    GIFT_CARD_CODE = 0x03


_PURPOSE_PREFIX: dict[IndexPurpose, bytes] = {
    IndexPurpose.PAN: b"mv-blind-index:pan:v1:",
    IndexPurpose.BANK_ACCOUNT: b"mv-blind-index:bank:v1:",
    IndexPurpose.GIFT_CARD_CODE: b"mv-blind-index:gift-card:v1:",
}

# Approved default scopes before duplicate-detection integration.
PAN_MATCH_SCOPE = MatchingScope.PLATFORM_WIDE
BANK_MATCH_SCOPE = MatchingScope.PLATFORM_WIDE


# Normalize PAN
def normalize_pan(value: str) -> str:
    """Normalize and validate an Indian PAN identifier without leaking it in errors."""
    if not isinstance(value, str):
        raise MatchingError("PAN must be a string.")
    normalized = value.strip().upper()
    if not _PAN_RE.match(normalized):
        raise MatchingError("PAN format is invalid for blind indexing.")
    return normalized


# Normalize Bank Account
def normalize_bank_account(routing_code: str, account_number: str) -> tuple[str, str]:
    """Normalize IFSC/routing code and bank account number, preserving leading zeros."""
    if not isinstance(routing_code, str) or not isinstance(account_number, str):
        raise MatchingError("Routing code and account number must be strings.")
    routing = routing_code.strip().upper()
    # Keep account number strictly as ASCII digits string — never cast to int.
    account = account_number.strip()
    if not _IFSC_RE.match(routing):
        raise MatchingError("Routing code format is invalid for blind indexing.")
    if not _ACCOUNT_DIGITS_RE.match(account):
        raise MatchingError("Account number format is invalid for blind indexing.")
    return routing, account


# Build Message
def _build_message(
    purpose: IndexPurpose,
    payload: bytes,
    *,
    scope: MatchingScope,
    vendor_id: str | None = None,
) -> bytes:
    prefix = _PURPOSE_PREFIX[purpose]
    if scope == MatchingScope.PLATFORM_WIDE:
        return prefix + b"global:" + payload
    if scope == MatchingScope.VENDOR_SCOPED:
        if not isinstance(vendor_id, str) or not vendor_id.strip():
            raise MatchingError("vendor_id is required for vendor-scoped blind indexes.")
        return prefix + b"vendor:" + vendor_id.strip().lower().encode("utf-8") + b"\x1f" + payload
    raise MatchingError("Unsupported matching scope.")


# Lookup Key Ring
class LookupKeyRing:
    """Versioned HMAC-SHA256 key ring for a single blind-index purpose."""

    def __init__(
        self,
        purpose: IndexPurpose,
        keys: Mapping[int, bytes],
        *,
        current_version: int,
    ) -> None:
        if not isinstance(purpose, IndexPurpose):
            raise KeyConfigurationError("Invalid blind-index purpose.")
        if not keys:
            raise KeyConfigurationError("At least one lookup key must be configured.")
        validated: dict[int, bytes] = {}
        for ver, raw in keys.items():
            v = _validate_version(ver)
            if v in validated:
                raise KeyConfigurationError(f"Duplicate lookup key version {v}.")
            validated[v] = _validate_key_bytes(raw, label=f"{purpose.name} lookup key v{v}")
        active = _validate_version(current_version)
        if active not in validated:
            raise KeyConfigurationError("Active lookup key version is not present in key ring.")
        self._purpose = purpose
        self._keys = validated
        self._current_version = active

    @classmethod
    def from_env_spec(
        cls,
        purpose: IndexPurpose,
        spec: str,
        *,
        current_version: int,
    ) -> "LookupKeyRing":
        keys = parse_versioned_key_spec(spec, label=f"{purpose.name} lookup key")
        return cls(purpose, keys, current_version=current_version)

    @property
    def purpose(self) -> IndexPurpose:
        return self._purpose

    @property
    def current_version(self) -> int:
        return self._current_version

    @property
    def available_versions(self) -> frozenset[int]:
        return frozenset(self._keys.keys())

    def compute(self, message: bytes, *, version: int | None = None) -> bytes:
        use_version = self._current_version if version is None else _validate_version(version)
        key = self._keys.get(use_version)
        if key is None:
            raise KeyUnavailableError(f"Lookup key version {use_version} is not available.")
        digest = hmac.new(key, message, hashlib.sha256).digest()
        return _HEADER_STRUCT.pack(INDEX_FORMAT_VERSION, int(self._purpose), use_version) + digest

    def compute_candidates(self, message: bytes) -> list[bytes]:
        """Compute digests for all active and retired versions for rotation lookups."""
        return [self.compute(message, version=ver) for ver in sorted(self._keys.keys(), reverse=True)]

    def raw_keys_for_separation_check(self) -> tuple[bytes, ...]:
        """Return raw keys solely to verify no key reuse across security domains."""
        return tuple(self._keys.values())

    def __repr__(self) -> str:
        return (
            f"LookupKeyRing(purpose={self._purpose.name!r}, "
            f"current_version={self._current_version}, "
            f"versions={sorted(self._keys.keys())})"
        )


# Validate Key Separation
def validate_key_separation(
    *,
    encryption_keys: Iterable[bytes] = (),
    pan_keys: Iterable[bytes] = (),
    bank_keys: Iterable[bytes] = (),
) -> None:
    """Reject reuse of key material across encryption, PAN lookup, and bank lookup."""
    seen: list[tuple[str, bytes]] = []
    for domain, items in (
        ("encryption", encryption_keys),
        ("pan_lookup", pan_keys),
        ("bank_lookup", bank_keys),
    ):
        for raw in items:
            candidate = _validate_key_bytes(raw, label=f"{domain} key")
            for other_domain, existing in seen:
                if other_domain != domain and hmac.compare_digest(candidate, existing):
                    raise KeyConfigurationError(
                        f"Key material must not be reused between '{other_domain}' and '{domain}'."
                    )
            seen.append((domain, candidate))


# Match Digests Equal
def match_digests_equal(left: bytes, right: bytes) -> bool:
    """Constant-time equality check for 36-byte blind-index digests."""
    if not isinstance(left, (bytes, bytearray)) or not isinstance(right, (bytes, bytearray)):
        return False
    return hmac.compare_digest(bytes(left), bytes(right))


# Blind Index Service
class BlindIndexService:
    """Computes domain-separated, versioned blind indexes for PAN and bank accounts."""

    def __init__(
        self,
        *,
        pan_keys: LookupKeyRing,
        bank_keys: LookupKeyRing,
        encryption_keys: Iterable[bytes] = (),
        pan_scope: MatchingScope = PAN_MATCH_SCOPE,
        bank_scope: MatchingScope = BANK_MATCH_SCOPE,
    ) -> None:
        if pan_keys.purpose != IndexPurpose.PAN:
            raise KeyConfigurationError("pan_keys must use IndexPurpose.PAN.")
        if bank_keys.purpose != IndexPurpose.BANK_ACCOUNT:
            raise KeyConfigurationError("bank_keys must use IndexPurpose.BANK_ACCOUNT.")
        validate_key_separation(
            encryption_keys=encryption_keys,
            pan_keys=pan_keys.raw_keys_for_separation_check(),
            bank_keys=bank_keys.raw_keys_for_separation_check(),
        )
        self._pan_keys = pan_keys
        self._bank_keys = bank_keys
        self._pan_scope = pan_scope
        self._bank_scope = bank_scope

    @property
    def pan_scope(self) -> MatchingScope:
        return self._pan_scope

    @property
    def bank_scope(self) -> MatchingScope:
        return self._bank_scope

    def _pan_message(self, pan: str, *, vendor_id: str | None = None) -> bytes:
        normalized = normalize_pan(pan)
        return _build_message(
            IndexPurpose.PAN,
            normalized.encode("ascii"),
            scope=self._pan_scope,
            vendor_id=vendor_id,
        )

    def _bank_message(
        self,
        routing_code: str,
        account_number: str,
        *,
        vendor_id: str | None = None,
    ) -> bytes:
        routing, account = normalize_bank_account(routing_code, account_number)
        # Unit-separator prevents ambiguity between routing code and account number.
        payload = routing.encode("ascii") + b"\x1f" + account.encode("ascii")
        return _build_message(
            IndexPurpose.BANK_ACCOUNT,
            payload,
            scope=self._bank_scope,
            vendor_id=vendor_id,
        )

    def compute_pan_index(
        self,
        pan: str,
        *,
        vendor_id: str | None = None,
        version: int | None = None,
    ) -> bytes:
        return self._pan_keys.compute(self._pan_message(pan, vendor_id=vendor_id), version=version)

    def compute_pan_candidates(self, pan: str, *, vendor_id: str | None = None) -> list[bytes]:
        return self._pan_keys.compute_candidates(self._pan_message(pan, vendor_id=vendor_id))

    def compute_bank_index(
        self,
        routing_code: str,
        account_number: str,
        *,
        vendor_id: str | None = None,
        version: int | None = None,
    ) -> bytes:
        return self._bank_keys.compute(
            self._bank_message(routing_code, account_number, vendor_id=vendor_id),
            version=version,
        )

    def compute_bank_candidates(
        self,
        routing_code: str,
        account_number: str,
        *,
        vendor_id: str | None = None,
    ) -> list[bytes]:
        return self._bank_keys.compute_candidates(
            self._bank_message(routing_code, account_number, vendor_id=vendor_id)
        )
