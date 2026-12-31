"""Content-aware file validation for private KYC and banking evidence uploads.

Validates byte size, magic-byte file signature, declared MIME type, filename
extension consistency, image decoding integrity (with decompression-bomb guard),
and basic PDF structural/active-content safety.

Important limitation: structural PDF regex checks do NOT replace a full PDF
sanitizer or malware scanner (for example, compressed object streams require
an AV engine). Unscanned files must ALWAYS remain quarantined.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from io import BytesIO
import os
import re

from PIL import Image, UnidentifiedImageError

from .exceptions import FileValidationError

DEFAULT_ALLOWED_MEDIA_TYPES = frozenset(
    {
        "application/pdf",
        "image/jpeg",
        "image/png",
    }
)
DEFAULT_MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB dev default
DEFAULT_MAX_IMAGE_PIXELS = 25_000_000

_MEDIA_TYPE_EXTENSIONS: dict[str, frozenset[str]] = {
    "application/pdf": frozenset({".pdf"}),
    "image/jpeg": frozenset({".jpg", ".jpeg"}),
    "image/png": frozenset({".png"}),
}
_CANONICAL_EXTENSION: dict[str, str] = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
}

_PDF_HEADER_RE = re.compile(rb"\A%PDF-(?:1\.[0-7]|2\.0)[\r\n]")
_PDF_FORBIDDEN_TOKEN_RE = re.compile(
    rb"/(?:Encrypt|JavaScript|JS|OpenAction|Launch|AA|EmbeddedFiles|RichMedia|XFA)(?![A-Za-z0-9])"
)
_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


# File Validation Policy
@dataclass(frozen=True, slots=True)
class FileValidationPolicy:
    """Configurable upload validation constraints."""

    allowed_media_types: frozenset[str] = DEFAULT_ALLOWED_MEDIA_TYPES
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES
    max_image_pixels: int = DEFAULT_MAX_IMAGE_PIXELS

    def __post_init__(self) -> None:
        unsupported = set(self.allowed_media_types) - set(_MEDIA_TYPE_EXTENSIONS.keys())
        if unsupported:
            raise ValueError(f"Unsupported media types in policy: {sorted(unsupported)}")
        if not self.allowed_media_types:
            raise ValueError("Policy must allow at least one media type.")
        if not isinstance(self.max_bytes, int) or isinstance(self.max_bytes, bool) or self.max_bytes <= 0:
            raise ValueError("Policy max_bytes must be a positive integer.")
        if not isinstance(self.max_image_pixels, int) or isinstance(self.max_image_pixels, bool) or self.max_image_pixels <= 0:
            raise ValueError("Policy max_image_pixels must be a positive integer.")


# Validated File Result
@dataclass(frozen=True, slots=True)
class ValidatedFileResult:
    """Immutable metadata returned after successful file validation."""

    media_type: str
    byte_size: int
    sha256_digest: str
    canonical_extension: str


# Detect Media Type
def _detect_media_type(data: bytes) -> str:
    if _PDF_HEADER_RE.match(data[:16]):
        return "application/pdf"
    if data.startswith(_JPEG_MAGIC):
        return "image/jpeg"
    if data.startswith(_PNG_MAGIC):
        return "image/png"
    raise FileValidationError("Unsupported or unrecognized file signature.")


# Validate Filename
def _validate_filename(filename: str, detected_media_type: str) -> None:
    if "\x00" in filename or "/" in filename or "\\" in filename:
        raise FileValidationError("Filename contains forbidden path characters.")
    base = os.path.basename(filename).strip()
    if not base or base in {".", ".."}:
        raise FileValidationError("Filename is invalid.")
    _, ext = os.path.splitext(base)
    ext_lower = ext.lower()
    allowed_exts = _MEDIA_TYPE_EXTENSIONS[detected_media_type]
    if ext_lower not in allowed_exts:
        raise FileValidationError("Filename extension does not match detected file content.")


# Validate Declared Content Type
def _validate_declared_content_type(declared: str, detected_media_type: str) -> None:
    normalized = declared.split(";", 1)[0].strip().lower()
    if not normalized:
        return
    if normalized != detected_media_type:
        raise FileValidationError("Declared content type does not match detected file content.")


# Validate PDF Bytes
def _validate_pdf_bytes(data: bytes) -> None:
    trailer = data[-1024:]
    if b"%%EOF" not in trailer:
        raise FileValidationError("PDF file is incomplete or missing EOF marker.")
    if _PDF_FORBIDDEN_TOKEN_RE.search(data):
        raise FileValidationError("PDF contains disallowed encryption or active content.")


# Validate Image Bytes
def _validate_image_bytes(data: bytes, expected_format: str, max_pixels: int) -> None:
    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        try:
            with Image.open(BytesIO(data)) as img:
                if img.format != expected_format:
                    raise FileValidationError("Image format does not match detected file signature.")
                width, height = img.size
                if width <= 0 or height <= 0 or (width * height) > max_pixels:
                    raise FileValidationError("Image dimensions exceed allowed limits.")
                img.verify()
            with Image.open(BytesIO(data)) as img:
                if img.format != expected_format:
                    raise FileValidationError("Image format verification failed.")
                img.load()
        except FileValidationError:
            raise
        except Image.DecompressionBombError as exc:
            raise FileValidationError("Image exceeds decompression safety limits.") from exc
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
            raise FileValidationError("Image content is malformed or unreadable.") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit


# Validate Upload Bytes
def validate_upload_bytes(
    data: bytes,
    *,
    filename: str | None = None,
    declared_content_type: str | None = None,
    policy: FileValidationPolicy | None = None,
) -> ValidatedFileResult:
    """Validate uploaded bytes against policy and return immutable file metadata."""
    active_policy = policy or FileValidationPolicy()
    if not isinstance(data, (bytes, bytearray)):
        raise FileValidationError("File payload must be bytes.")
    payload = bytes(data)
    byte_size = len(payload)
    if byte_size == 0:
        raise FileValidationError("Uploaded file is empty.")
    if byte_size > active_policy.max_bytes:
        raise FileValidationError("Uploaded file exceeds maximum allowed size.")

    detected_media_type = _detect_media_type(payload)
    if detected_media_type not in active_policy.allowed_media_types:
        raise FileValidationError("Detected file type is not permitted by policy.")

    if filename is not None:
        _validate_filename(filename, detected_media_type)
    if declared_content_type is not None:
        _validate_declared_content_type(declared_content_type, detected_media_type)

    if detected_media_type == "application/pdf":
        _validate_pdf_bytes(payload)
    elif detected_media_type == "image/jpeg":
        _validate_image_bytes(payload, "JPEG", active_policy.max_image_pixels)
    elif detected_media_type == "image/png":
        _validate_image_bytes(payload, "PNG", active_policy.max_image_pixels)

    digest = hashlib.sha256(payload).hexdigest()
    return ValidatedFileResult(
        media_type=detected_media_type,
        byte_size=byte_size,
        sha256_digest=digest,
        canonical_extension=_CANONICAL_EXTENSION[detected_media_type],
    )
