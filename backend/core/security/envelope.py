"""Versioned AES-256-GCM envelope encryption for sensitive database fields.

Binary envelope layout (big-endian network order):

    [1B format_ver = 0x01]
    [1B alg_id     = 0x01 (AES-256-GCM)]
    [2B kek_version (uint16)]
    [2B wrapped_dek_len (uint16)]
    [wrapped_dek (variable, 1..4096 bytes)]
    [12B data_nonce (fresh os.urandom(12))]
    [ciphertext + 16B GCM authentication tag]

Every field encryption generates a fresh 256-bit DEK and a fresh 96-bit nonce.
The DEK is wrapped via a provider-independent ``KeyManagementProvider`` with
the canonical context AAD bound to both the DEK wrap and the data encryption.
"""

from __future__ import annotations

import os
import struct

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .context import EncryptionContext
from .exceptions import (
    DecryptionError,
    EncryptionError,
    InvalidContextError,
    InvalidEnvelopeError,
    KeyUnavailableError,
)
from .kms import (
    AES_256_KEY_BYTES,
    GCM_NONCE_BYTES,
    GCM_TAG_BYTES,
    KeyManagementProvider,
)

FORMAT_VERSION_1 = 0x01
ALG_AES_256_GCM = 0x01
_SUPPORTED_FORMAT_VERSIONS = frozenset({FORMAT_VERSION_1})
_SUPPORTED_ALGORITHMS = frozenset({ALG_AES_256_GCM})

_HEADER_STRUCT = struct.Struct(">BBHH")
HEADER_SIZE = _HEADER_STRUCT.size  # 6 bytes

MAX_WRAPPED_DEK_BYTES = 4096
MAX_PLAINTEXT_BYTES = 64 * 1024  # 64 KiB per database field
MAX_ENVELOPE_BYTES = HEADER_SIZE + MAX_WRAPPED_DEK_BYTES + GCM_NONCE_BYTES + MAX_PLAINTEXT_BYTES + GCM_TAG_BYTES
MIN_ENVELOPE_BYTES = HEADER_SIZE + 1 + GCM_NONCE_BYTES + GCM_TAG_BYTES


def _require_context(context: EncryptionContext) -> bytes:
    if not isinstance(context, EncryptionContext):
        raise InvalidContextError("A valid EncryptionContext instance is required.")
    return context.to_aad_bytes()


# Inspect Envelope Version
def inspect_envelope_version(envelope: bytes) -> tuple[int, int, int]:
    """Return ``(format_version, alg_id, kek_version)`` after strict header validation."""
    if not isinstance(envelope, (bytes, bytearray, memoryview)):
        raise InvalidEnvelopeError("Encrypted envelope must be bytes.")
    raw = bytes(envelope)
    if len(raw) < MIN_ENVELOPE_BYTES:
        raise InvalidEnvelopeError("Encrypted envelope is truncated or too short.")
    if len(raw) > MAX_ENVELOPE_BYTES:
        raise InvalidEnvelopeError("Encrypted envelope exceeds maximum allowed size.")

    fmt_ver, alg_id, kek_version, wrapped_len = _HEADER_STRUCT.unpack_from(raw, 0)
    if fmt_ver not in _SUPPORTED_FORMAT_VERSIONS:
        raise InvalidEnvelopeError("Unsupported envelope format version.")
    if alg_id not in _SUPPORTED_ALGORITHMS:
        raise InvalidEnvelopeError("Unsupported envelope encryption algorithm.")
    if kek_version < 1:
        raise InvalidEnvelopeError("Invalid KEK version in envelope header.")
    if wrapped_len < 1 or wrapped_len > MAX_WRAPPED_DEK_BYTES:
        raise InvalidEnvelopeError("Invalid wrapped key length in envelope header.")

    min_total = HEADER_SIZE + wrapped_len + GCM_NONCE_BYTES + GCM_TAG_BYTES
    if len(raw) < min_total:
        raise InvalidEnvelopeError("Encrypted envelope payload is truncated.")
    return fmt_ver, alg_id, kek_version


# Encrypt Bytes
def encrypt_bytes(
    plaintext: bytes,
    *,
    context: EncryptionContext,
    kms: KeyManagementProvider,
) -> bytes:
    """Encrypt arbitrary bytes (up to ``MAX_PLAINTEXT_BYTES``) into a versioned envelope."""
    if not isinstance(plaintext, (bytes, bytearray)):
        raise EncryptionError("Plaintext must be bytes.")
    data = bytes(plaintext)
    if len(data) > MAX_PLAINTEXT_BYTES:
        raise EncryptionError("Plaintext exceeds maximum allowed field size.")
    if not isinstance(kms, KeyManagementProvider):
        raise EncryptionError("A valid KeyManagementProvider is required.")

    aad = _require_context(context)
    dek = os.urandom(AES_256_KEY_BYTES)
    nonce = os.urandom(GCM_NONCE_BYTES)

    try:
        wrapped = kms.wrap_key(dek, aad)
    except Exception as exc:
        if isinstance(exc, EncryptionError):
            raise
        raise EncryptionError("Failed to wrap data encryption key.") from exc

    wrapped_bytes = wrapped.wrapped_key
    if not isinstance(wrapped_bytes, (bytes, bytearray)) or not (1 <= len(wrapped_bytes) <= MAX_WRAPPED_DEK_BYTES):
        raise EncryptionError("KMS returned an invalid wrapped key payload.")
    if not (1 <= wrapped.key_version <= 65535):
        raise EncryptionError("KMS returned an invalid key version.")

    try:
        ciphertext = AESGCM(dek).encrypt(nonce, data, aad)
    except Exception as exc:
        raise EncryptionError("Authenticated encryption failed.") from exc

    header = _HEADER_STRUCT.pack(
        FORMAT_VERSION_1,
        ALG_AES_256_GCM,
        wrapped.key_version,
        len(wrapped_bytes),
    )
    return header + bytes(wrapped_bytes) + nonce + ciphertext


# Decrypt Bytes
def decrypt_bytes(
    envelope: bytes,
    *,
    context: EncryptionContext,
    kms: KeyManagementProvider,
) -> bytes:
    """Validate and decrypt a versioned envelope using the exact matching context."""
    if not isinstance(kms, KeyManagementProvider):
        raise DecryptionError("A valid KeyManagementProvider is required.")
    aad = _require_context(context)
    if not isinstance(envelope, (bytes, bytearray, memoryview)):
        raise InvalidEnvelopeError("Encrypted envelope must be bytes.")

    raw = bytes(envelope)
    _, _, kek_version = inspect_envelope_version(raw)
    _, _, _, wrapped_len = _HEADER_STRUCT.unpack_from(raw, 0)

    offset = HEADER_SIZE
    wrapped_dek = raw[offset : offset + wrapped_len]
    offset += wrapped_len
    nonce = raw[offset : offset + GCM_NONCE_BYTES]
    offset += GCM_NONCE_BYTES
    ciphertext = raw[offset:]

    if len(nonce) != GCM_NONCE_BYTES or len(ciphertext) < GCM_TAG_BYTES:
        raise InvalidEnvelopeError("Encrypted envelope payload is truncated.")
    if len(ciphertext) - GCM_TAG_BYTES > MAX_PLAINTEXT_BYTES:
        raise InvalidEnvelopeError("Encrypted envelope plaintext exceeds maximum allowed size.")

    try:
        dek = kms.unwrap_key(kek_version, wrapped_dek, aad)
    except KeyUnavailableError:
        raise
    except DecryptionError:
        raise
    except Exception as exc:
        raise DecryptionError("Failed to unwrap data encryption key.") from exc

    if not isinstance(dek, (bytes, bytearray)) or len(dek) != AES_256_KEY_BYTES:
        raise DecryptionError("Unwrapped data encryption key has an invalid length.")

    try:
        return AESGCM(bytes(dek)).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise DecryptionError("Ciphertext authentication failed.") from exc
    except Exception as exc:
        raise DecryptionError("Authenticated decryption failed.") from exc


# Encrypt Text
def encrypt_text(
    plaintext: str,
    *,
    context: EncryptionContext,
    kms: KeyManagementProvider,
) -> bytes:
    """UTF-8 encode and encrypt a text field."""
    if not isinstance(plaintext, str):
        raise EncryptionError("Plaintext must be a string.")
    return encrypt_bytes(plaintext.encode("utf-8"), context=context, kms=kms)


# Decrypt Text
def decrypt_text(
    envelope: bytes,
    *,
    context: EncryptionContext,
    kms: KeyManagementProvider,
) -> str:
    """Decrypt and UTF-8 decode a text field."""
    raw = decrypt_bytes(envelope, context=context, kms=kms)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DecryptionError("Decrypted field content is not valid UTF-8.") from exc


# Rotate Envelope
def rotate_envelope(
    envelope: bytes,
    *,
    context: EncryptionContext,
    kms: KeyManagementProvider,
) -> bytes:
    """Re-encrypt an envelope with a fresh DEK/nonce under the active KEK version."""
    plaintext = decrypt_bytes(envelope, context=context, kms=kms)
    return encrypt_bytes(plaintext, context=context, kms=kms)
