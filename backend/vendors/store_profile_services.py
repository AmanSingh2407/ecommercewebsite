"""Seller Store Profile & Public Storefront services (SPA-6).

Maintains strict separation between:
- Public storefront profile (``vendors.Vendor`` storefront fields)
- Vendor onboarding identity (``slug``, ``commission_rate``, ``status``)
- Private KYC/bank/operational records (never exposed or mutated here)
- Platform single-store profile (``store.StoreProfile``)

Media uploads (logo/banner) remain deferred because ``PRIVATE_STORAGE_BACKEND``
is unconfigured and ``AV_SCANNER_ENABLED=False``.
"""

from __future__ import annotations

from collections.abc import Mapping
import re
import unicodedata
from urllib.parse import urlsplit
from typing import BinaryIO
from uuid import UUID

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.security.malware import MalwareScanner
from media_assets.models import MediaAuditEventType
from media_assets.profile_store_media import (
    STORE_BANNER_SPEC,
    STORE_LOGO_SPEC,
    ImageMediaSpec,
    ImageStreamResponse,
    MediaPipelineError,
    MediaPipelinePolicy,
    build_media_slot_metadata,
    is_eligible_associated_asset,
    mark_asset_disposal_pending,
    process_and_validate_image_upload,
    stream_eligible_image_asset,
)
from media_assets.storage import MediaStorageAdapter

from vendors.models import (
    EventOrigin,
    KYCState,
    MembershipRole,
    Vendor,
    VendorEvent,
    VendorKYC,
    VendorStatus,
)
from vendors.services import (
    VendorConflictError,
    VendorNotFoundError,
    VendorPermissionError,
    VendorValidationError,
    _append_business_history,
    _normalize_store_name,
    _require_active_owner,
    get_current_vendor_membership,
)
from warehouses.services import (
    WarehouseValidationError,
    validate_country_code,
    validate_postal_code,
)

EDITABLE_STORE_PROFILE_FIELDS = frozenset({
    "store_name",
    "store_description",
    "public_email",
    "public_phone",
    "website_url",
    "public_address",
    "social_links",
})
PUBLIC_ADDRESS_KEYS = frozenset({
    "address_line_1",
    "address_line_2",
    "city",
    "state",
    "postal_code",
    "country",
})
SOCIAL_PLATFORM_DOMAINS: dict[str, tuple[str, ...]] = {
    "facebook": ("facebook.com", "fb.com"),
    "instagram": ("instagram.com",),
    "linkedin": ("linkedin.com",),
    "youtube": ("youtube.com", "youtu.be"),
    "x": ("x.com", "twitter.com"),
}
_PHONE_RE = re.compile(r"\A\+?[0-9][0-9 ()-]{6,18}\Z")


# Clean Plain Text
def _clean_plain_text(value: object, *, field: str, max_len: int) -> str:
    if not isinstance(value, str):
        raise VendorValidationError(f"Invalid {field}.", code="INVALID_TEXT")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise VendorValidationError(f"{field} exceeds maximum length ({max_len}).", code="TEXT_TOO_LONG")
    if any(ch in "<>" or (unicodedata.category(ch) in ("Cc", "Cf") and ch not in "\n\r\t") for ch in cleaned):
        raise VendorValidationError(f"{field} must be plain text without markup.", code="INVALID_TEXT")
    return cleaned


# Clean Https URL
def _clean_https_url(value: object, *, field: str, allowed_domains: tuple[str, ...] | None = None) -> str:
    if not isinstance(value, str):
        raise VendorValidationError(f"Invalid {field}.", code="INVALID_URL")
    cleaned = value.strip()
    if not cleaned:
        return ""
    if len(cleaned) > 300:
        raise VendorValidationError(f"{field} exceeds maximum length.", code="INVALID_URL")
    parts = urlsplit(cleaned)
    if parts.scheme.lower() != "https" or not parts.netloc or parts.username or parts.password:
        raise VendorValidationError(f"{field} must be a valid HTTPS URL.", code="INVALID_URL")
    host = (parts.hostname or "").lower()
    if not host or "." not in host:
        raise VendorValidationError(f"{field} has an invalid hostname.", code="INVALID_URL")
    if allowed_domains is not None and not any(host == d or host.endswith("." + d) for d in allowed_domains):
        raise VendorValidationError(
            f"{field} must point to an approved domain ({', '.join(allowed_domains)}).",
            code="INVALID_SOCIAL_DOMAIN",
        )
    return cleaned


# Clean Public Email
def _clean_public_email(value: object) -> str:
    if not isinstance(value, str):
        raise VendorValidationError("Invalid public_email.", code="INVALID_EMAIL")
    cleaned = value.strip().lower()
    if not cleaned:
        return ""
    try:
        validate_email(cleaned)
    except ValidationError as exc:
        raise VendorValidationError("Invalid public_email format.", code="INVALID_EMAIL") from exc
    return cleaned


# Clean Public Phone
def _clean_public_phone(value: object) -> str:
    if not isinstance(value, str):
        raise VendorValidationError("Invalid public_phone.", code="INVALID_PHONE")
    cleaned = " ".join(value.strip().split())
    if not cleaned:
        return ""
    if not _PHONE_RE.match(cleaned):
        raise VendorValidationError("Invalid public_phone format.", code="INVALID_PHONE")
    return cleaned


# Clean Public Address
def _clean_public_address(value: object) -> dict:
    if not isinstance(value, Mapping):
        raise VendorValidationError("public_address must be an object.", code="INVALID_ADDRESS")
    if not value:
        return {}
    unexpected = set(value.keys()) - PUBLIC_ADDRESS_KEYS
    if unexpected:
        raise VendorValidationError(
            f"Unsupported address fields: {sorted(unexpected)}.", code="INVALID_ADDRESS",
        )
    cleaned: dict[str, str] = {}
    for key in PUBLIC_ADDRESS_KEYS:
        raw = value.get(key, "")
        if raw is None:
            raw = ""
        cleaned[key] = _clean_plain_text(raw, field=f"public_address.{key}", max_len=200)
    if cleaned["country"]:
        try:
            cleaned["country"] = validate_country_code(cleaned["country"])
        except WarehouseValidationError as exc:
            raise VendorValidationError("Invalid ISO 3166-1 alpha-2 country code.", code="INVALID_COUNTRY") from exc
    if cleaned["postal_code"] and cleaned["country"]:
        try:
            cleaned["postal_code"] = validate_postal_code(cleaned["postal_code"], cleaned["country"])
        except WarehouseValidationError as exc:
            raise VendorValidationError("Invalid postal_code for country.", code="INVALID_POSTAL_CODE") from exc
    return {k: v for k, v in cleaned.items() if v}


# Clean Social Links
def _clean_social_links(value: object) -> dict:
    if not isinstance(value, Mapping):
        raise VendorValidationError("social_links must be an object.", code="INVALID_SOCIAL_LINKS")
    if not value:
        return {}
    unexpected = set(value.keys()) - set(SOCIAL_PLATFORM_DOMAINS.keys())
    if unexpected:
        raise VendorValidationError(
            f"Unsupported social platforms: {sorted(unexpected)}.", code="INVALID_SOCIAL_PLATFORM",
        )
    cleaned: dict[str, str] = {}
    for platform, raw_url in value.items():
        if raw_url is None:
            continue
        url = _clean_https_url(raw_url, field=f"social_links.{platform}", allowed_domains=SOCIAL_PLATFORM_DOMAINS[platform])
        if url:
            cleaned[platform] = url
    return cleaned


_STORE_MEDIA_SLOTS: dict[str, tuple[ImageMediaSpec, str, str, str, str]] = {
    "logo": (
        STORE_LOGO_SPEC,
        "logo_asset",
        "logo_updated_at",
        VendorEvent.STORE_LOGO_UPDATED,
        VendorEvent.STORE_LOGO_REMOVED,
    ),
    "banner": (
        STORE_BANNER_SPEC,
        "banner_asset",
        "banner_updated_at",
        VendorEvent.STORE_BANNER_UPDATED,
        VendorEvent.STORE_BANNER_REMOVED,
    ),
}


# Resolve Store Slot
def _resolve_store_slot(slot: str) -> tuple[ImageMediaSpec, str, str, str, str]:
    key = (slot or "").strip().lower()
    if key not in _STORE_MEDIA_SLOTS:
        raise VendorValidationError("Unsupported store media slot.", code="INVALID_MEDIA_SLOT")
    return _STORE_MEDIA_SLOTS[key]


# Media Status
def _media_status(vendor: Vendor | None = None, *, allow_mutation: bool = True) -> dict:
    logo_asset = getattr(vendor, "logo_asset", None) if vendor is not None else None
    logo_updated_at = getattr(vendor, "logo_updated_at", None) if vendor is not None else None
    banner_asset = getattr(vendor, "banner_asset", None) if vendor is not None else None
    banner_updated_at = getattr(vendor, "banner_updated_at", None) if vendor is not None else None
    vid = vendor.pk if vendor is not None else None
    can_mutate = bool(
        allow_mutation
        and vendor is not None
        and vendor.status not in (VendorStatus.SUSPENDED, VendorStatus.CLOSED)
    )
    logo_meta = build_media_slot_metadata(
        spec=STORE_LOGO_SPEC,
        asset=logo_asset,
        updated_at=logo_updated_at,
        expected_owner_vendor_id=vid,
        allow_mutation=can_mutate,
    )
    banner_meta = build_media_slot_metadata(
        spec=STORE_BANNER_SPEC,
        asset=banner_asset,
        updated_at=banner_updated_at,
        expected_owner_vendor_id=vid,
        allow_mutation=can_mutate,
    )
    reason = logo_meta["unavailable_reason"] or banner_meta["unavailable_reason"]
    return {
        "logo_url": logo_meta["url"],
        "banner_url": banner_meta["url"],
        "logo_upload_enabled": logo_meta["upload_enabled"],
        "banner_upload_enabled": banner_meta["upload_enabled"],
        "unavailable_reason": reason,
        "logo": logo_meta,
        "banner": banner_meta,
    }


# Require Owner Vendor For Media
def _require_owner_vendor_for_media(*, actor, vendor_id: UUID | None, for_mutation: bool, using: str = "default") -> tuple[object, Vendor]:
    membership = get_current_vendor_membership(user=actor, vendor_id=vendor_id, using=using)
    if membership is None or membership.role != MembershipRole.OWNER:
        raise VendorPermissionError("Only the active vendor owner can manage store media.", code="OWNER_REQUIRED")
    if for_mutation:
        db_actor, _ = _require_active_owner(actor=actor, vendor_id=membership.vendor_id, using=using)
    else:
        db_actor = actor
    vendor = (
        Vendor.objects.using(using)
        .select_related("logo_asset", "banner_asset")
        .filter(pk=membership.vendor_id)
        .first()
    )
    if vendor is None:
        raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
    if for_mutation:
        if vendor.status == VendorStatus.SUSPENDED:
            raise VendorPermissionError("Suspended vendor cannot modify store media.", code="VENDOR_SUSPENDED")
        if vendor.status == VendorStatus.CLOSED:
            raise VendorConflictError("Closed vendor store media cannot be modified.", code="VENDOR_CLOSED")
    return db_actor, vendor


# Get Vendor Store Media Status
def get_vendor_store_media_status(*, actor, slot: str, vendor_id: UUID | None = None, using: str = "default") -> dict:
    spec, asset_field, updated_field, _, _ = _resolve_store_slot(slot)
    _, vendor = _require_owner_vendor_for_media(actor=actor, vendor_id=vendor_id, for_mutation=False, using=using)
    can_mutate = vendor.status not in (VendorStatus.SUSPENDED, VendorStatus.CLOSED)
    return build_media_slot_metadata(
        spec=spec,
        asset=getattr(vendor, asset_field),
        updated_at=getattr(vendor, updated_field),
        expected_owner_vendor_id=vendor.pk,
        allow_mutation=can_mutate,
    )


# Upload Vendor Store Media
def upload_vendor_store_media(
    *,
    actor,
    slot: str,
    stream: BinaryIO,
    vendor_id: UUID | None = None,
    declared_content_type: str | None = None,
    adapter: MediaStorageAdapter | None = None,
    scanner: MalwareScanner | None = None,
    policy: MediaPipelinePolicy | None = None,
    operation_id: UUID | None = None,
    using: str = "default",
) -> dict:
    spec, asset_field, updated_field, updated_event, _ = _resolve_store_slot(slot)
    db_actor, vendor = _require_owner_vendor_for_media(actor=actor, vendor_id=vendor_id, for_mutation=True, using=using)

    new_asset = process_and_validate_image_upload(
        stream=stream,
        spec=spec,
        actor=db_actor,
        owner_user=db_actor,
        owner_vendor=vendor,
        declared_content_type=declared_content_type,
        adapter=adapter,
        scanner=scanner,
        policy=policy,
    )

    with transaction.atomic(using=using):
        locked = (
            Vendor.objects.using(using)
            .select_for_update()
            .filter(pk=vendor.pk)
            .first()
        )
        if locked is None:
            raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
        if locked.status == VendorStatus.SUSPENDED:
            raise VendorPermissionError("Suspended vendor cannot modify store media.", code="VENDOR_SUSPENDED")
        if locked.status == VendorStatus.CLOSED:
            raise VendorConflictError("Closed vendor store media cannot be modified.", code="VENDOR_CLOSED")
        old_asset_id = getattr(locked, f"{asset_field}_id")
        setattr(locked, asset_field, new_asset)
        setattr(locked, updated_field, timezone.now())
        locked.save(using=using, update_fields=[asset_field, updated_field])
        if old_asset_id is not None and old_asset_id != new_asset.pk:
            from media_assets.models import MediaAsset

            old_asset = MediaAsset.objects.using(using).select_for_update().filter(pk=old_asset_id).first()
            if old_asset is not None:
                mark_asset_disposal_pending(
                    asset=old_asset,
                    actor=db_actor,
                    event_type=MediaAuditEventType.ASSET_REPLACED,
                    reason_code=f"store_{slot}_replaced",
                )
        _append_business_history(
            vendor_id=locked.pk,
            actor_id=db_actor.pk,
            event=updated_event,
            origin=EventOrigin.HUMAN,
            after="UPDATED",
            operation_id=operation_id,
            using=using,
        )

    return build_media_slot_metadata(
        spec=spec,
        asset=getattr(locked, asset_field),
        updated_at=getattr(locked, updated_field),
        expected_owner_vendor_id=locked.pk,
        allow_mutation=True,
    )


# Remove Vendor Store Media
def remove_vendor_store_media(
    *,
    actor,
    slot: str,
    vendor_id: UUID | None = None,
    operation_id: UUID | None = None,
    using: str = "default",
) -> dict:
    spec, asset_field, updated_field, _, removed_event = _resolve_store_slot(slot)
    db_actor, vendor = _require_owner_vendor_for_media(actor=actor, vendor_id=vendor_id, for_mutation=True, using=using)

    with transaction.atomic(using=using):
        locked = (
            Vendor.objects.using(using)
            .select_for_update()
            .filter(pk=vendor.pk)
            .first()
        )
        if locked is None:
            raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
        if locked.status == VendorStatus.SUSPENDED:
            raise VendorPermissionError("Suspended vendor cannot modify store media.", code="VENDOR_SUSPENDED")
        if locked.status == VendorStatus.CLOSED:
            raise VendorConflictError("Closed vendor store media cannot be modified.", code="VENDOR_CLOSED")
        old_asset_id = getattr(locked, f"{asset_field}_id")
        if old_asset_id is not None:
            setattr(locked, asset_field, None)
            setattr(locked, updated_field, None)
            locked.save(using=using, update_fields=[asset_field, updated_field])
            from media_assets.models import MediaAsset

            old_asset = MediaAsset.objects.using(using).select_for_update().filter(pk=old_asset_id).first()
            if old_asset is not None:
                mark_asset_disposal_pending(
                    asset=old_asset,
                    actor=db_actor,
                    event_type=MediaAuditEventType.DISPOSAL_REQUESTED,
                    reason_code=f"store_{slot}_removed",
                )
            _append_business_history(
                vendor_id=locked.pk,
                actor_id=db_actor.pk,
                event=removed_event,
                origin=EventOrigin.HUMAN,
                after="REMOVED",
                operation_id=operation_id,
                using=using,
            )

    return build_media_slot_metadata(
        spec=spec,
        asset=None,
        updated_at=None,
        expected_owner_vendor_id=locked.pk,
        allow_mutation=True,
    )


# Stream Vendor Store Media
def stream_vendor_store_media(
    *,
    actor,
    slot: str,
    vendor_id: UUID | None = None,
    adapter: MediaStorageAdapter | None = None,
    using: str = "default",
) -> ImageStreamResponse:
    spec, asset_field, _, _, _ = _resolve_store_slot(slot)
    _, vendor = _require_owner_vendor_for_media(actor=actor, vendor_id=vendor_id, for_mutation=False, using=using)
    return stream_eligible_image_asset(
        asset=getattr(vendor, asset_field),
        spec=spec,
        expected_owner_vendor_id=vendor.pk,
        actor=actor,
        adapter=adapter,
        is_public_storefront=False,
    )


# Stream Public Store Media
def stream_public_store_media(
    *,
    slug: str,
    slot: str,
    adapter: MediaStorageAdapter | None = None,
    using: str = "default",
) -> ImageStreamResponse:
    spec, asset_field, _, _, _ = _resolve_store_slot(slot)
    norm_slug = (slug or "").strip().lower()
    if not norm_slug:
        raise VendorNotFoundError("Store not found.", code="STORE_NOT_FOUND")
    vendor = (
        Vendor.objects.using(using)
        .select_related("logo_asset", "banner_asset")
        .filter(slug=norm_slug, status=VendorStatus.ACTIVE)
        .first()
    )
    if vendor is None:
        raise VendorNotFoundError("Store not found.", code="STORE_NOT_FOUND")
    return stream_eligible_image_asset(
        asset=getattr(vendor, asset_field),
        spec=spec,
        expected_owner_vendor_id=vendor.pk,
        actor=None,
        adapter=adapter,
        is_public_storefront=True,
    )


# Get Vendor Store Allowed Actions
def get_vendor_store_allowed_actions(*, vendor: Vendor, is_owner: bool) -> list[str]:
    if is_owner and vendor.status not in (VendorStatus.SUSPENDED, VendorStatus.CLOSED):
        return ["update_profile"]
    return []


# Serialize Vendor Profile
def _serialize_vendor_profile(vendor: Vendor, *, is_owner: bool) -> dict:
    kyc_verified = VendorKYC.objects.filter(vendor_id=vendor.pk, state=KYCState.APPROVED).exists()
    return {
        "id": vendor.pk,
        "store_name": vendor.store_name,
        "slug": vendor.slug,
        "store_description": vendor.store_description,
        "public_email": vendor.public_email,
        "public_phone": vendor.public_phone,
        "website_url": vendor.website_url,
        "public_address": vendor.public_address or {},
        "social_links": vendor.social_links or {},
        "status": vendor.status,
        "kyc_verified": kyc_verified,
        "is_publicly_visible": vendor.status == VendorStatus.ACTIVE,
        "media": _media_status(vendor, allow_mutation=is_owner),
        "allowed_actions": get_vendor_store_allowed_actions(vendor=vendor, is_owner=is_owner),
        "created_at": vendor.created_at,
        "updated_at": vendor.updated_at,
    }


# Get Vendor Store Profile
def get_vendor_store_profile(*, actor, vendor_id: UUID | None = None, using: str = "default") -> dict:
    """Return seller-safe store profile strictly for the active vendor OWNER."""
    membership = get_current_vendor_membership(user=actor, vendor_id=vendor_id, using=using)
    if membership is None or membership.role != MembershipRole.OWNER:
        raise VendorPermissionError("Only the active vendor owner can access store profile.", code="OWNER_REQUIRED")
    vendor = Vendor.objects.using(using).filter(pk=membership.vendor_id).first()
    if vendor is None:
        raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
    return _serialize_vendor_profile(vendor, is_owner=True)


# Update Vendor Store Profile
@transaction.atomic
def update_vendor_store_profile(
    *,
    actor,
    updates: Mapping[str, object],
    vendor_id: UUID | None = None,
    operation_id: UUID | None = None,
    using: str = "default",
) -> dict:
    """Update approved storefront fields strictly for an active non-suspended OWNER.

    Protected fields (``slug``, ``commission_rate``, ``status``, legal/KYC/bank/
    RBAC/media fields) are rejected explicitly. Records ``STORE_PROFILE_UPDATED``
    in ``VendorStatusHistory`` inside the same transaction without logging PII.
    """
    if not isinstance(updates, Mapping) or not updates:
        raise VendorValidationError("Provide at least one editable store profile field.", code="EMPTY_UPDATE")
    disallowed = set(updates.keys()) - EDITABLE_STORE_PROFILE_FIELDS
    if disallowed:
        raise VendorPermissionError(
            "Requested fields cannot be modified via store profile update.",
            code="FORBIDDEN_PROFILE_FIELD",
        )

    membership = get_current_vendor_membership(user=actor, vendor_id=vendor_id, using=using)
    if membership is None or membership.role != MembershipRole.OWNER:
        raise VendorPermissionError("Only the active vendor owner can update store profile.", code="OWNER_REQUIRED")
    db_actor, _ = _require_active_owner(actor=actor, vendor_id=membership.vendor_id, using=using)

    vendor = Vendor.objects.using(using).select_for_update().filter(pk=membership.vendor_id).first()
    if vendor is None:
        raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
    if vendor.status == VendorStatus.SUSPENDED:
        raise VendorPermissionError("Suspended vendor cannot modify store profile.", code="VENDOR_SUSPENDED")
    if vendor.status == VendorStatus.CLOSED:
        raise VendorConflictError("Closed vendor store profile cannot be modified.", code="VENDOR_CLOSED")

    update_fields: list[str] = []
    if "store_name" in updates:
        vendor.store_name = _normalize_store_name(updates["store_name"])
        update_fields.append("store_name")
    if "store_description" in updates:
        vendor.store_description = _clean_plain_text(
            updates["store_description"], field="store_description", max_len=2000,
        )
        update_fields.append("store_description")
    if "public_email" in updates:
        vendor.public_email = _clean_public_email(updates["public_email"])
        update_fields.append("public_email")
    if "public_phone" in updates:
        vendor.public_phone = _clean_public_phone(updates["public_phone"])
        update_fields.append("public_phone")
    if "website_url" in updates:
        vendor.website_url = _clean_https_url(updates["website_url"], field="website_url")
        update_fields.append("website_url")
    if "public_address" in updates:
        vendor.public_address = _clean_public_address(updates["public_address"])
        update_fields.append("public_address")
    if "social_links" in updates:
        vendor.social_links = _clean_social_links(updates["social_links"])
        update_fields.append("social_links")

    try:
        vendor.save(using=using, update_fields=update_fields)
        _append_business_history(
            vendor_id=vendor.pk,
            actor_id=db_actor.pk,
            event=VendorEvent.STORE_PROFILE_UPDATED,
            origin=EventOrigin.HUMAN,
            after="UPDATED",
            operation_id=operation_id,
            using=using,
        )
    except IntegrityError as exc:
        raise VendorConflictError("Store profile update conflicted with existing data.", code="PROFILE_CONFLICT") from exc
    except ValidationError as exc:
        raise VendorValidationError("Store profile update failed validation.", code="VALIDATION_ERROR") from exc

    return _serialize_vendor_profile(vendor, is_owner=True)


# Get Public Vendor Store Profile
def get_public_vendor_store_profile(*, slug: str, using: str = "default") -> dict:
    """Public storefront projection for ACTIVE vendors only (ZERO private/KYC/financial data)."""
    norm_slug = (slug or "").strip().lower()
    if not norm_slug:
        raise VendorNotFoundError("Store not found.", code="STORE_NOT_FOUND")
    vendor = (
        Vendor.objects.using(using)
        .select_related("logo_asset", "banner_asset")
        .filter(slug=norm_slug, status=VendorStatus.ACTIVE)
        .first()
    )
    if vendor is None:
        raise VendorNotFoundError("Store not found.", code="STORE_NOT_FOUND")
    is_verified = VendorKYC.objects.using(using).filter(vendor_id=vendor.pk, state=KYCState.APPROVED).exists()
    logo_ok = is_eligible_associated_asset(
        vendor.logo_asset,
        expected_owner_scope=STORE_LOGO_SPEC.owner_scope,
        expected_purpose=STORE_LOGO_SPEC.purpose,
        expected_owner_vendor_id=vendor.pk,
    )
    banner_ok = is_eligible_associated_asset(
        vendor.banner_asset,
        expected_owner_scope=STORE_BANNER_SPEC.owner_scope,
        expected_purpose=STORE_BANNER_SPEC.purpose,
        expected_owner_vendor_id=vendor.pk,
    )
    logo_url = f"/api/v1/catalog/marketplace/stores/{vendor.slug}/logo/" if logo_ok else None
    banner_url = f"/api/v1/catalog/marketplace/stores/{vendor.slug}/banner/" if banner_ok else None
    return {
        "store_name": vendor.store_name,
        "slug": vendor.slug,
        "store_description": vendor.store_description,
        "logo_url": logo_url,
        "banner_url": banner_url,
        "logo": {
            "url": logo_url,
            "available": logo_ok,
            "content_type": vendor.logo_asset.media_type if logo_ok else None,
            "width": vendor.logo_asset.width if logo_ok else None,
            "height": vendor.logo_asset.height if logo_ok else None,
        },
        "banner": {
            "url": banner_url,
            "available": banner_ok,
            "content_type": vendor.banner_asset.media_type if banner_ok else None,
            "width": vendor.banner_asset.width if banner_ok else None,
            "height": vendor.banner_asset.height if banner_ok else None,
        },
        "public_email": vendor.public_email,
        "public_phone": vendor.public_phone,
        "website_url": vendor.website_url,
        "public_address": vendor.public_address or {},
        "social_links": vendor.social_links or {},
        "is_verified": is_verified,
    }
