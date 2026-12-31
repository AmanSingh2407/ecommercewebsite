"""Account-scoped profile picture services (SPA-9 + SPA-12F).

Personal profile pictures belong strictly to ``accounts.User`` — never to
``vendors.Vendor`` storefront branding. Seller panels reuse this exact service.

Upload, replacement, and removal operate through ``media_assets.profile_store_media``:
- Fail-closed when storage, malware scanner, or policy limits are unconfigured.
- Application-authorized delivery only (direct public storage stays disabled).
- No permanent object deletion while SPA-12A M07 remains unresolved.
"""

from __future__ import annotations

from typing import BinaryIO

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from core.security.malware import MalwareScanner
from media_assets.models import MediaAuditEventType
from media_assets.profile_store_media import (
    PROFILE_PICTURE_SPEC,
    ImageStreamResponse,
    MediaPipelineError,
    MediaPipelinePolicy,
    build_media_slot_metadata,
    mark_asset_disposal_pending,
    process_and_validate_image_upload,
    stream_eligible_image_asset,
)
from media_assets.storage import MediaStorageAdapter

SCOPE_ACCOUNT = "ACCOUNT"
DEFAULT_AVATAR_MODE = "initials"

SCOPE_ISOLATION_NOTE = (
    "Personal profile picture is account-scoped and independent of vendor "
    "storefront logo, banner, product images, review media, and KYC documents."
)


# Get Profile Picture Status
def get_profile_picture_status(*, user=None) -> dict:
    """Return account-scoped profile picture metadata & live runtime capabilities.

    Preserves all SPA-9 response keys while adding SPA-12F asset/dimension metadata.
    Performs zero database writes.
    """
    asset = None
    updated_at = None
    user_id = None
    if user is not None and getattr(user, "is_authenticated", False) and getattr(user, "pk", None):
        user_id = user.pk
        asset = getattr(user, "profile_picture_asset", None)
        updated_at = getattr(user, "profile_picture_updated_at", None)

    meta = build_media_slot_metadata(
        spec=PROFILE_PICTURE_SPEC,
        asset=asset,
        updated_at=updated_at,
        expected_owner_user_id=user_id,
        allow_mutation=user_id is not None,
    )
    return {
        "scope": SCOPE_ACCOUNT,
        "asset_id": meta["asset_id"],
        "profile_picture_url": meta["url"],
        "has_profile_picture": meta["has_media"],
        "processing_status": meta["processing_status"],
        "availability_status": meta["availability_status"],
        "content_type": meta["content_type"],
        "width": meta["width"],
        "height": meta["height"],
        "byte_size": meta["byte_size"],
        "default_avatar_mode": DEFAULT_AVATAR_MODE,
        "updated_at": meta["updated_at"],
        "upload_enabled": meta["upload_enabled"],
        "replace_enabled": meta["replace_enabled"],
        "remove_enabled": meta["remove_enabled"],
        "allowed_actions": meta["allowed_actions"],
        "unavailable_reason": meta["unavailable_reason"],
        "infrastructure_blockers": meta["infrastructure_blockers"],
        "allowed_content_types": meta["allowed_content_types"],
        "max_bytes": meta["max_bytes"],
        "max_width": meta["max_width"],
        "max_height": meta["max_height"],
        "max_pixels": meta["max_pixels"],
        "scope_isolation_note": SCOPE_ISOLATION_NOTE,
    }


# Upload Profile Picture
def upload_profile_picture(
    *,
    user,
    stream: BinaryIO,
    declared_content_type: str | None = None,
    adapter: MediaStorageAdapter | None = None,
    scanner: MalwareScanner | None = None,
    policy: MediaPipelinePolicy | None = None,
) -> dict:
    """Quarantine, validate, scan, sanitize, rescan, and atomically associate avatar."""
    if user is None or not getattr(user, "is_authenticated", False) or not getattr(user, "pk", None):
        raise MediaPipelineError("Authentication required.", code="AUTHENTICATION_REQUIRED", http_status=401)

    new_asset = process_and_validate_image_upload(
        stream=stream,
        spec=PROFILE_PICTURE_SPEC,
        actor=user,
        owner_user=user,
        declared_content_type=declared_content_type,
        adapter=adapter,
        scanner=scanner,
        policy=policy,
    )

    UserModel = get_user_model()
    with transaction.atomic():
        locked_user = UserModel.objects.select_for_update().get(pk=user.pk)
        old_asset_id = locked_user.profile_picture_asset_id
        locked_user.profile_picture_asset = new_asset
        locked_user.profile_picture_updated_at = timezone.now()
        locked_user.save(update_fields=[
            "profile_picture_asset",
            "profile_picture_updated_at",
            "updated_at",
        ])
        if old_asset_id is not None and old_asset_id != new_asset.pk:
            from media_assets.models import MediaAsset

            old_asset = MediaAsset.objects.select_for_update().filter(pk=old_asset_id).first()
            if old_asset is not None:
                mark_asset_disposal_pending(
                    asset=old_asset,
                    actor=locked_user,
                    event_type=MediaAuditEventType.ASSET_REPLACED,
                    reason_code="profile_picture_replaced",
                )

    return get_profile_picture_status(user=locked_user)


# Remove Profile Picture
def remove_profile_picture(*, user) -> dict:
    """Detach the user's active profile picture (marks old asset DISPOSAL_PENDING)."""
    if user is None or not getattr(user, "is_authenticated", False) or not getattr(user, "pk", None):
        raise MediaPipelineError("Authentication required.", code="AUTHENTICATION_REQUIRED", http_status=401)

    UserModel = get_user_model()
    with transaction.atomic():
        locked_user = UserModel.objects.select_for_update().get(pk=user.pk)
        old_asset_id = locked_user.profile_picture_asset_id
        if old_asset_id is None:
            return get_profile_picture_status(user=locked_user)
        locked_user.profile_picture_asset = None
        locked_user.profile_picture_updated_at = None
        locked_user.save(update_fields=[
            "profile_picture_asset",
            "profile_picture_updated_at",
            "updated_at",
        ])
        from media_assets.models import MediaAsset

        old_asset = MediaAsset.objects.select_for_update().filter(pk=old_asset_id).first()
        if old_asset is not None:
            mark_asset_disposal_pending(
                asset=old_asset,
                actor=locked_user,
                event_type=MediaAuditEventType.DISPOSAL_REQUESTED,
                reason_code="profile_picture_removed",
            )

    return get_profile_picture_status(user=locked_user)


# Stream Profile Picture
def stream_profile_picture(
    *,
    user,
    adapter: MediaStorageAdapter | None = None,
) -> ImageStreamResponse:
    """Stream the authenticated user's own sanitized READY/CLEAN profile picture."""
    if user is None or not getattr(user, "is_authenticated", False) or not getattr(user, "pk", None):
        raise MediaPipelineError("Authentication required.", code="AUTHENTICATION_REQUIRED", http_status=401)

    UserModel = get_user_model()
    fresh = UserModel.objects.select_related("profile_picture_asset").filter(pk=user.pk).first()
    asset = fresh.profile_picture_asset if fresh is not None else None
    return stream_eligible_image_asset(
        asset=asset,
        spec=PROFILE_PICTURE_SPEC,
        expected_owner_user_id=user.pk,
        actor=user,
        adapter=adapter,
        is_public_storefront=False,
    )
