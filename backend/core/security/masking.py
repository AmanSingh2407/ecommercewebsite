"""Reusable masking helpers for sensitive seller, banking, and contact data.

Every helper handles ``None``, empty strings, whitespace, and short values
safely without ever returning the unmasked sensitive value.
"""

from __future__ import annotations

_MASK_CHAR = "*"


def _clean_text(value: str | None) -> str:
    if value is None:
        return ""
    return str(value).strip()


# Mask Keep Suffix
def _mask_keep_suffix(value: str | None, *, visible_suffix: int = 4, min_length_to_reveal: int = 5) -> str:
    cleaned = _clean_text(value)
    if not cleaned:
        return ""
    if visible_suffix <= 0 or len(cleaned) < min_length_to_reveal or len(cleaned) <= visible_suffix:
        return _MASK_CHAR * max(len(cleaned), 4)
    return (_MASK_CHAR * (len(cleaned) - visible_suffix)) + cleaned[-visible_suffix:]


# Mask PAN
def mask_pan(value: str | None) -> str:
    """Mask a PAN preserving only the trailing 4 characters (e.g. ``******234F``)."""
    cleaned = _clean_text(value).upper()
    return _mask_keep_suffix(cleaned, visible_suffix=4, min_length_to_reveal=8)


# Mask GSTIN
def mask_gstin(value: str | None) -> str:
    """Mask a GSTIN preserving only the trailing 3 characters.

    Characters 2..11 (0-indexed) of a 15-character GSTIN contain the embedded
    10-character PAN, so all first 12 characters are masked.
    """
    cleaned = _clean_text(value).upper()
    return _mask_keep_suffix(cleaned, visible_suffix=3, min_length_to_reveal=13)


# Mask Account Number
def mask_account_number(value: str | None) -> str:
    """Mask a bank account number preserving only the last 4 characters."""
    cleaned = _clean_text(value)
    return _mask_keep_suffix(cleaned, visible_suffix=4, min_length_to_reveal=6)


# Mask Ifsc
def mask_ifsc(value: str | None) -> str:
    """Mask an IFSC/routing code preserving only the last 4 characters."""
    cleaned = _clean_text(value).upper()
    return _mask_keep_suffix(cleaned, visible_suffix=4, min_length_to_reveal=8)


# Mask Phone
def mask_phone(value: str | None) -> str:
    """Mask a phone number preserving an optional leading ``+`` and last 4 digits."""
    cleaned = _clean_text(value)
    if not cleaned:
        return ""
    has_plus = cleaned.startswith("+")
    digits = "".join(ch for ch in cleaned if ch.isdigit())
    if len(digits) < 6:
        return _MASK_CHAR * max(len(digits), 4)
    masked = (_MASK_CHAR * (len(digits) - 4)) + digits[-4:]
    return ("+" + masked) if has_plus else masked


# Mask Identity
def mask_identity(value: str | None) -> str:
    """Mask names or identity strings so tokens cannot be reconstructed."""
    cleaned = _clean_text(value)
    if not cleaned:
        return ""
    masked_tokens: list[str] = []
    for token in cleaned.split():
        if len(token) <= 2:
            masked_tokens.append(_MASK_CHAR * len(token))
        else:
            masked_tokens.append(token[0] + (_MASK_CHAR * (len(token) - 1)))
    return " ".join(masked_tokens)
