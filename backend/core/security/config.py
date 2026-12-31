"""Fail-closed settings validation for vendor security services."""

from __future__ import annotations

from django.core.exceptions import ImproperlyConfigured

from .blind_index import IndexPurpose, LookupKeyRing, validate_key_separation
from .exceptions import SecurityError
from .kms import LocalDevKeyProvider, get_kms_provider
from .malware import get_malware_scanner
from .private_storage import get_private_storage_backend


# Validate Vendor Security Settings
def validate_vendor_security_settings(settings_obj: object) -> None:
    """Validate security provider settings, failing closed when misconfigured.

    When ``VENDOR_CRYPTO_ENABLED`` is ``False`` (default), sensitive services
    remain disabled and startup is unaffected. When ``True``, all required
    providers and key-separation invariants are enforced.
    """
    enabled = bool(getattr(settings_obj, "VENDOR_CRYPTO_ENABLED", False))
    if not enabled:
        return

    app_env = str(getattr(settings_obj, "APP_ENV", "development")).strip().lower()
    if app_env == "production":
        # Reject any dev-only provider or missing AV scanner immediately.
        kms_provider = str(getattr(settings_obj, "VENDOR_KMS_PROVIDER", "")).strip().lower()
        storage_backend = str(getattr(settings_obj, "PRIVATE_STORAGE_BACKEND", "")).strip().lower()
        av_enabled = bool(getattr(settings_obj, "AV_SCANNER_ENABLED", False))
        av_backend = str(getattr(settings_obj, "AV_SCANNER_BACKEND", "")).strip().lower()

        if kms_provider in {"", "local_dev", "in_memory_test"}:
            raise ImproperlyConfigured(
                "Production vendor security requires an external KMS provider."
            )
        if storage_backend in {"", "local_dev", "local"}:
            raise ImproperlyConfigured(
                "Production vendor security requires an external private object storage backend."
            )
        if not av_enabled or av_backend in {"", "disabled"}:
            raise ImproperlyConfigured(
                "Production vendor security requires an active malware scanner backend."
            )

    try:
        kms = get_kms_provider(settings_obj)
        get_private_storage_backend(settings_obj)
        get_malware_scanner(settings_obj)

        pan_spec = str(getattr(settings_obj, "VENDOR_LOOKUP_PAN_KEYS", ""))
        pan_ver = int(getattr(settings_obj, "VENDOR_LOOKUP_PAN_ACTIVE_VERSION", 0))
        bank_spec = str(getattr(settings_obj, "VENDOR_LOOKUP_BANK_KEYS", ""))
        bank_ver = int(getattr(settings_obj, "VENDOR_LOOKUP_BANK_ACTIVE_VERSION", 0))

        pan_ring = LookupKeyRing.from_env_spec(IndexPurpose.PAN, pan_spec, current_version=pan_ver)
        bank_ring = LookupKeyRing.from_env_spec(IndexPurpose.BANK_ACCOUNT, bank_spec, current_version=bank_ver)

        enc_keys = (
            kms.export_fingerprints_for_separation_check()
            if isinstance(kms, LocalDevKeyProvider)
            else ()
        )
        validate_key_separation(
            encryption_keys=enc_keys,
            pan_keys=pan_ring.raw_keys_for_separation_check(),
            bank_keys=bank_ring.raw_keys_for_separation_check(),
        )
    except (SecurityError, TypeError, ValueError) as exc:
        raise ImproperlyConfigured(str(exc)) from exc
