"""Focused PostgreSQL tests for SPA-12B MediaAsset & MediaAuditEvent integrity."""

from __future__ import annotations

from decimal import Decimal
import secrets
from unittest import skipUnless
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from authorization.models import Permission, Role, RolePermission
from media_assets.models import (
    MediaAsset,
    MediaAuditEvent,
    MediaAuditEventType,
    MediaOwnerScope,
    MediaProcessingStatus,
    MediaPurpose,
    MediaScanStatus,
    MediaStorageZone,
    MediaVisibility,
)
from vendors.services import register_vendor


def _ref() -> str:
    return secrets.token_urlsafe(32)


def _sha() -> str:
    return "a" * 64


# Media Assets Integrity Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL constraints and triggers")
class MediaAssetsIntegrityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            email="ma_u1@example.invalid",
            password=uuid4().hex,
            first_name="Media",
            last_name="Owner",
            status="active",
        )
        cls.vendor = register_vendor(
            user=cls.user,
            store_name="Media Test Store",
            slug="media-test-store",
            commission_rate=Decimal("10.00"),
        ).vendor

    def _ready_kwargs(self, **overrides):
        base = dict(
            object_ref=_ref(),
            storage_provider="local_dev",
            storage_zone=MediaStorageZone.PUBLIC,
            purpose=MediaPurpose.PROFILE_PICTURE,
            visibility=MediaVisibility.PUBLIC,
            owner_scope=MediaOwnerScope.USER,
            owner_user=self.user,
            owner_vendor=None,
            media_type="image/png",
            byte_size=1024,
            width=256,
            height=256,
            sha256_digest=_sha(),
            scan_status=MediaScanStatus.CLEAN,
            scanner_name="test_av",
            scanned_at=timezone.now(),
            processing_status=MediaProcessingStatus.READY,
            sanitized=True,
            metadata_stripped=True,
        )
        base.update(overrides)
        return base

    def test_valid_creation_and_direct_db_constraints(self):
        a1 = MediaAsset.objects.create(**self._ready_kwargs())
        a2 = MediaAsset.objects.create(
            **self._ready_kwargs(
                purpose=MediaPurpose.KYC_DOCUMENT,
                visibility=MediaVisibility.PRIVATE,
                storage_zone=MediaStorageZone.CLEAN,
                owner_scope=MediaOwnerScope.VENDOR,
                owner_vendor=self.vendor,
                sanitized=False,
            )
        )
        self.assertEqual(a1.processing_status, MediaProcessingStatus.READY)
        self.assertEqual(a2.visibility, MediaVisibility.PRIVATE)

        # Duplicate object_ref rejected at DB level
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO media_assets_mediaasset "
                    "(id, created_at, updated_at, object_ref, storage_provider, storage_zone, purpose, visibility, "
                    "owner_scope, owner_user_id, media_type, sha256_digest, scan_status, scanner_name, "
                    "processing_status, sanitized, metadata_stripped) "
                    "VALUES (%s, NOW(), NOW(), %s, 'local_dev', 'QUARANTINE', 'PROFILE_PICTURE', 'PUBLIC', "
                    "'USER', %s, '', '', 'PENDING', '', 'PENDING_UPLOAD', FALSE, FALSE)",
                    [uuid4(), a1.object_ref, self.user.pk],
                )

        # READY without CLEAN scan rejected directly in PostgreSQL
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "UPDATE media_assets_mediaasset SET scan_status='UNSCANNED' WHERE id=%s",
                    [a1.pk],
                )

        # Invalid lifecycle, invalid scan status, byte_size=0, bad SHA-256 rejected in PostgreSQL
        for sql, params in (
            ("UPDATE media_assets_mediaasset SET processing_status='BOGUS' WHERE id=%s", [a1.pk]),
            ("UPDATE media_assets_mediaasset SET scan_status='BOGUS' WHERE id=%s", [a1.pk]),
            ("UPDATE media_assets_mediaasset SET byte_size=0 WHERE id=%s", [a1.pk]),
            ("UPDATE media_assets_mediaasset SET sha256_digest='not-hex' WHERE id=%s", [a1.pk]),
            # USER scope cannot attach owner_vendor
            ("UPDATE media_assets_mediaasset SET owner_vendor_id=%s WHERE id=%s", [self.vendor.pk, a1.pk]),
            # PUBLIC zone requires READY + CLEAN + PUBLIC visibility + sanitized=True
            ("UPDATE media_assets_mediaasset SET sanitized=FALSE WHERE id=%s", [a1.pk]),
            # Self-replacement blocked
            ("UPDATE media_assets_mediaasset SET replaces_id=%s WHERE id=%s", [a1.pk, a1.pk]),
            # DISPOSED requires disposed_at + DISPOSED zone
            ("UPDATE media_assets_mediaasset SET processing_status='DISPOSED' WHERE id=%s", [a1.pk]),
            # Direct SQL DELETE on MediaAsset blocked by trigger
            ("DELETE FROM media_assets_mediaasset WHERE id=%s", [a1.pk]),
        ):
            with self.assertRaises(IntegrityError, msg=sql), transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute(sql, params)

    def test_replacement_uniqueness_and_orm_guards(self):
        orig = MediaAsset.objects.create(**self._ready_kwargs())
        rep1 = MediaAsset.objects.create(**self._ready_kwargs(replaces=orig))
        self.assertEqual(rep1.replaces_id, orig.pk)

        # Forked replacement (two assets replacing the same original) rejected
        with self.assertRaises((ValidationError, IntegrityError)), transaction.atomic():
            MediaAsset.objects.create(**self._ready_kwargs(replaces=orig))

        # Self-replacement rejected by ORM and DB
        with self.assertRaises(ValidationError):
            orig.replaces = orig
            orig.save()

        # ORM delete blocked
        with self.assertRaises(ValidationError):
            orig.delete()

    def test_audit_event_append_only_db_trigger(self):
        asset = MediaAsset.objects.create(**self._ready_kwargs())
        ev = MediaAuditEvent.objects.create(
            asset=asset,
            actor=self.user,
            event_type=MediaAuditEventType.ASSET_CREATED,
            new_status=MediaProcessingStatus.READY,
            scan_status=MediaScanStatus.CLEAN,
            metadata={"byte_size": 1024},
        )
        # Sensitive metadata key rejected by ORM
        with self.assertRaises(ValidationError):
            MediaAuditEvent.objects.create(
                asset=asset,
                actor=self.user,
                event_type=MediaAuditEventType.ACCESS_AUTHORIZED,
                metadata={"signed_url": "https://example.invalid/secret"},
            )
        # ORM update/delete blocked
        with self.assertRaises(ValidationError):
            ev.event_type = MediaAuditEventType.ASSET_DISPOSED
            ev.save()
        with self.assertRaises(ValidationError):
            ev.delete()
        # Direct SQL UPDATE and DELETE blocked by PostgreSQL trigger
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "UPDATE media_assets_mediaauditevent SET event_type='ASSET_DISPOSED' WHERE id=%s",
                    [ev.pk],
                )
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("DELETE FROM media_assets_mediaauditevent WHERE id=%s", [ev.pk])

    def test_rbac_permissions_seed_idempotency_and_isolation(self):
        call_command("seed_rbac")
        c1 = Permission.objects.count()
        r1 = Role.objects.filter(is_system_role=True).count()
        g1 = RolePermission.objects.filter(role__is_system_role=True).count()

        # Second run must be strictly idempotent
        call_command("seed_rbac")
        self.assertEqual(Permission.objects.count(), c1)
        self.assertEqual(Role.objects.filter(is_system_role=True).count(), r1)
        self.assertEqual(RolePermission.objects.filter(role__is_system_role=True).count(), g1)
        self.assertEqual(c1, 127)
        self.assertEqual(r1, 16)
        self.assertEqual(g1, 209)

        media_codes = {"media.asset.view", "media.asset.manage", "media.private.view", "media.cleanup.run"}
        self.assertEqual(Permission.objects.filter(code__in=media_codes).count(), 4)
        # Zero automatic grants on any system role
        self.assertEqual(
            RolePermission.objects.filter(role__is_system_role=True, permission__code__in=media_codes).count(),
            0,
        )
        # Deliberately disabled media permission must NOT be reactivated by seed_rbac
        Permission.objects.filter(code="media.private.view").update(is_active=False)
        call_command("seed_rbac")
        self.assertFalse(Permission.objects.get(code="media.private.view").is_active)
