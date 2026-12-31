"""Secure CSPRNG gift card code generation, normalization, masking, and blind indexing.

Reuses ``core.security.blind_index.LookupKeyRing`` with dedicated domain separation
(``IndexPurpose.GIFT_CARD_CODE = 0x03``) so plaintext gift card codes and PINs are
NEVER persisted to the database or logs.
"""

from __future__ import annotations

import re
import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password

from core.security.blind_index import (
    IndexPurpose,
    LookupKeyRing,
    MatchingScope,
    _build_message,
)
from core.security.exceptions import KeyConfigurationError, MatchingError

# Unambiguous Crockford Base32 alphabet (no I, L, O, U to avoid visual confusion).
_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
# 26 Crockford Base32 chars = 130 bits of CSPRNG entropy.
CODE_LENGTH = 20
_GROUP_SIZE = 4
_NORM_CODE_RE = re.compile(r"\A[0-9A-HJKMNP-TV-Z]{20,32}\Z")
_PIN_RE = re.compile(r"\A[0-9]{6}\Z")


# Gift Card Code Error
class GiftCardCodeError(ValueError):
    """Raised when gift card code/PIN validation or key configuration fails."""


# Generate Gift Card Code
def generate_gift_card_code(*, length: int = CODE_LENGTH) -> str:
    """Generate a high-entropy CSPRNG gift card code formatted in 4-char groups.

    Default length of 20 Crockford Base32 characters provides 100 bits of entropy;
    length 26 provides 130 bits.
    """
    if length < 20 or length > 32:
        raise GiftCardCodeError("Gift card code length must be between 20 and 32 characters.")
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(length))
    return "-".join(raw[i : i + _GROUP_SIZE] for i in range(0, len(raw), _GROUP_SIZE))


# Normalize Gift Card Code
def normalize_gift_card_code(code: str) -> str:
    """Normalize user-entered gift card code without echoing plaintext in errors."""
    if not isinstance(code, str):
        raise GiftCardCodeError("Gift card code must be text.")
    cleaned = re.sub(r"[\s-]+", "", code.strip().upper())
    if not _NORM_CODE_RE.match(cleaned):
        raise GiftCardCodeError("Gift card code format is invalid.")
    return cleaned


# Mask Gift Card Code
def mask_gift_card_code(normalized_code: str) -> str:
    """Return a safe display mask exposing only the trailing 4 characters."""
    norm = normalize_gift_card_code(normalized_code)
    return f"XXXX-XXXX-XXXX-{norm[-4:]}"


# Extract Code Last4
def extract_code_last4(normalized_code: str) -> str:
    return normalize_gift_card_code(normalized_code)[-4:]


# Generate Gift Card Pin
def generate_gift_card_pin() -> str:
    """Generate a cryptographically random 6-digit numeric PIN."""
    return f"{secrets.randbelow(1_000_000):06d}"


# Hash Gift Card Pin
def hash_gift_card_pin(pin: str) -> str:
    if not isinstance(pin, str) or not _PIN_RE.match(pin.strip()):
        raise GiftCardCodeError("Gift card PIN must be exactly 6 digits.")
    return make_password(pin.strip())


# Verify Gift Card Pin
def verify_gift_card_pin(pin: str, pin_hash: str) -> bool:
    if not pin_hash:
        return True
    if not isinstance(pin, str) or not _PIN_RE.match(pin.strip()):
        return False
    return check_password(pin.strip(), pin_hash)


# Build Gift Card Key Ring
def build_gift_card_key_ring(
    *,
    key_spec: str | None = None,
    active_version: int | None = None,
) -> LookupKeyRing:
    """Construct the dedicated GIFT_CARD_CODE HMAC-SHA256 LookupKeyRing."""
    spec = getattr(settings, "GIFT_CARD_LOOKUP_KEYS", "") if key_spec is None else key_spec
    ver = getattr(settings, "GIFT_CARD_LOOKUP_ACTIVE_VERSION", 1) if active_version is None else active_version
    if not spec:
        raise KeyConfigurationError("GIFT_CARD_LOOKUP_KEYS must be configured.")
    return LookupKeyRing.from_env_spec(
        IndexPurpose.GIFT_CARD_CODE,
        spec,
        current_version=ver,
    )


# Code Message
def _code_message(code: str) -> bytes:
    norm = normalize_gift_card_code(code)
    return _build_message(
        IndexPurpose.GIFT_CARD_CODE,
        norm.encode("ascii"),
        scope=MatchingScope.PLATFORM_WIDE,
    )


# Compute Code Blind Index
def compute_code_blind_index(
    code: str,
    *,
    key_ring: LookupKeyRing | None = None,
) -> tuple[bytes, int]:
    """Compute (36-byte blind index, key_version) using the active lookup key."""
    ring = key_ring or build_gift_card_key_ring()
    if ring.purpose != IndexPurpose.GIFT_CARD_CODE:
        raise MatchingError("LookupKeyRing purpose must be GIFT_CARD_CODE.")
    return ring.compute(_code_message(code)), ring.current_version


# Compute Code Lookup Candidates
def compute_code_lookup_candidates(
    code: str,
    *,
    key_ring: LookupKeyRing | None = None,
) -> list[bytes]:
    """Compute digests across active and retired key versions for rotation-safe lookups."""
    ring = key_ring or build_gift_card_key_ring()
    if ring.purpose != IndexPurpose.GIFT_CARD_CODE:
        raise MatchingError("LookupKeyRing purpose must be GIFT_CARD_CODE.")
    return ring.compute_candidates(_code_message(code))
