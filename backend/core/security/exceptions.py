"""Safe exception hierarchy for core security services.

All exceptions intentionally avoid carrying plaintext secrets, raw key bytes,
ciphertext payloads, nonces, or sensitive user identifiers in messages or
representations.
"""


# Security Error
class SecurityError(Exception):
    """Base exception for core security service failures."""


# Key Configuration Error
class KeyConfigurationError(SecurityError):
    """Raised when key management or security provider configuration is invalid."""


# Key Unavailable Error
class KeyUnavailableError(SecurityError):
    """Raised when a requested key version cannot be retrieved."""


# Invalid Context Error
class InvalidContextError(SecurityError):
    """Raised when encryption AAD context is missing or malformed."""


# Encryption Error
class EncryptionError(SecurityError):
    """Raised when authenticated encryption cannot be completed."""


# Decryption Error
class DecryptionError(SecurityError):
    """Raised when authenticated decryption or tag verification fails."""


# Invalid Envelope Error
class InvalidEnvelopeError(DecryptionError):
    """Raised when an encrypted envelope is malformed, truncated, or unsupported."""


# Matching Error
class MatchingError(SecurityError):
    """Raised when blind-index normalization or computation fails."""


# File Validation Error
class FileValidationError(SecurityError):
    """Raised when an uploaded document fails format, size, or safety checks."""


# Private Storage Error
class PrivateStorageError(SecurityError):
    """Raised when private document storage operations fail or violate isolation."""


# Malware Scan Error
class MalwareScanError(SecurityError):
    """Raised when malware scanning fails or an unscanned/infected file is promoted."""
