"""Focused PostgreSQL & isolated-storage tests for SPA-12C."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import hashlib
from io import BytesIO
import os
from pathlib import Path
import tempfile
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from core.security.exceptions import KeyConfigurationError, MalwareScanError, PrivateStorageError
from core.security.malware import ScanResult, ScanStatus
from media_assets.models import (
    MediaAsset,
    MediaAuditEvent,
    MediaOwnerScope,
    MediaProcessingStatus,
    MediaPurpose,
    MediaScanStatus,
    MediaStorageZone,
    MediaVisibility,
)
from media_assets.services import (
    MediaLifecycleError,
    MediaOwnershipError,
    MediaServiceError,
    plan_orphan_cleanup,
    request_asset_disposal,
    store_quarantined_upload,
    transition_asset_status,
    verify_asset_integrity,
)
from media_assets.storage import LocalDevMediaStorageAdapter, S3MediaStorageContract
from vendors.services import register_vendor


# Media Storage Services Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL constraints and triggers")
class MediaStorageServicesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.u1 = User.objects.create_user(email="ms_u1@example.invalid", password=uuid4().hex, status="active")
        cls.u2 = User.objects.create_user(email="ms_u2@example.invalid", password=uuid4().hex, status="active")
        cls.v1 = register_vendor(user=cls.u1, store_name="MS Store One", slug="ms-store-one", commission_rate=Decimal("10.00")).vendor
        cls.v2 = register_vendor(user=cls.u2, store_name="MS Store Two", slug="ms-store-two", commission_rate=Decimal("10.00")).vendor

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.priv_root = root / "private"
        self.pub_root = root / "public"
        self.media_root = root / "media"
        self.adapter = LocalDevMediaStorageAdapter(
            private_root=self.priv_root,
            public_root=self.pub_root,
            media_root=self.media_root,
            app_env="testing",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_quarantine_stream_checksum_and_isolation_guards(self):
        payload = b"\x89PNG\r\n\x1a\n" + b"synthetic-bytes" * 10
        expected_sha = hashlib.sha256(payload).hexdigest()

        asset = store_quarantined_upload(
            adapter=self.adapter,
            stream=BytesIO(payload),
            purpose=MediaPurpose.PROFILE_PICTURE,
            visibility=MediaVisibility.PUBLIC,
            owner_scope=MediaOwnerScope.USER,
            actor=self.u1,
            owner_user=self.u1,
            media_type="image/png",
        )
        self.assertEqual(asset.processing_status, MediaProcessingStatus.QUARANTINED)
        self.assertEqual(asset.scan_status, MediaScanStatus.PENDING)
        self.assertEqual(asset.storage_zone, MediaStorageZone.QUARANTINE)
        self.assertEqual(asset.sha256_digest, expected_sha)
        self.assertEqual(asset.byte_size, len(payload))
        self.assertEqual(MediaAuditEvent.objects.filter(asset=asset).count(), 2)

        info = verify_asset_integrity(adapter=self.adapter, asset_id=asset.pk)
        self.assertEqual(info.sha256_digest, expected_sha)

        # Unscanned asset cannot become READY or be promoted to PUBLIC
        with self.assertRaises(MalwareScanError):
            self.adapter.promote(
                asset.object_ref,
                source_zone=MediaStorageZone.QUARANTINE,
                target_zone=MediaStorageZone.PUBLIC,
                expected_digest=expected_sha,
                scan_result=ScanResult(status=ScanStatus.UNSCANNED, scanner_name="disabled"),
                sanitized=True,
            )
        with self.assertRaises(MediaLifecycleError):
            transition_asset_status(asset_id=asset.pk, target_status=MediaProcessingStatus.SCANNING)
            transition_asset_status(asset_id=asset.pk, target_status=MediaProcessingStatus.READY)

        # Tampered checksum detected
        qfile = self.priv_root / "quarantine" / asset.object_ref
        qfile.write_bytes(b"corrupted-bytes")
        with self.assertRaises(MediaServiceError) as ctx:
            verify_asset_integrity(adapter=self.adapter, asset_id=asset.pk)
        self.assertEqual(ctx.exception.code, "integrity_mismatch")

    def test_traversal_symlink_overlap_and_production_refusal(self):
        # Path traversal & invalid refs
        for bad_ref in ("../escape", "a/b/c", "short", "x" * 129, "bad\x00ref" + "a" * 30):
            with self.assertRaises(PrivateStorageError):
                self.adapter.exists(bad_ref, zone=MediaStorageZone.QUARANTINE)

        # Symlink inside quarantine rejected (best-effort on Windows without privilege)
        outside = Path(self._tmp.name) / "outside_secret"
        outside.write_bytes(b"secret")
        sym_ref = "s" * 40
        sym_path = self.priv_root / "quarantine" / sym_ref
        try:
            os.symlink(outside, sym_path)
            symlink_created = True
        except OSError:
            symlink_created = False
        if symlink_created:
            with self.assertRaises(PrivateStorageError):
                self.adapter.exists(sym_ref, zone=MediaStorageZone.QUARANTINE)

        # Overlapping private/media/public roots rejected
        with self.assertRaises(PrivateStorageError):
            LocalDevMediaStorageAdapter(
                private_root=self.media_root / "nested",
                public_root=self.pub_root,
                media_root=self.media_root,
                app_env="testing",
            )
        with self.assertRaises(PrivateStorageError):
            LocalDevMediaStorageAdapter(
                private_root=self.pub_root,
                public_root=self.pub_root,
                media_root=self.media_root,
                app_env="testing",
            )
        # Production refusal
        with self.assertRaises(PrivateStorageError):
            LocalDevMediaStorageAdapter(
                private_root=self.priv_root,
                public_root=self.pub_root,
                media_root=self.media_root,
                app_env="production",
            )
        # Deferred S3 contract fails closed
        with self.assertRaises(KeyConfigurationError):
            S3MediaStorageContract("q", "c", "p", "ap-south-1").build_adapter()

    def test_db_rollback_compensation_and_replacement_isolation(self):
        # Simulate DB error after streaming write -> quarantined object must be deleted!
        with patch("media_assets.services.MediaAsset.objects.create", side_effect=IntegrityError("boom")):
            with self.assertRaises(IntegrityError):
                store_quarantined_upload(
                    adapter=self.adapter,
                    stream=BytesIO(b"temp-upload-data"),
                    purpose=MediaPurpose.KYC_DOCUMENT,
                    visibility=MediaVisibility.PRIVATE,
                    owner_scope=MediaOwnerScope.VENDOR,
                    actor=self.u1,
                    owner_user=self.u1,
                    owner_vendor=self.v1,
                    media_type="application/pdf",
                )
        self.assertEqual(list(self.adapter.iter_refs(MediaStorageZone.QUARANTINE)), [])

        # Store valid original for Vendor 1 and promote cleanly to test replacement protection
        orig = store_quarantined_upload(
            adapter=self.adapter,
            stream=BytesIO(b"v1-original"),
            purpose=MediaPurpose.STORE_LOGO,
            visibility=MediaVisibility.PUBLIC,
            owner_scope=MediaOwnerScope.VENDOR,
            actor=self.u1,
            owner_user=self.u1,
            owner_vendor=self.v1,
            media_type="image/png",
        )
        self.adapter.promote(
            orig.object_ref,
            source_zone=MediaStorageZone.QUARANTINE,
            target_zone=MediaStorageZone.PUBLIC,
            expected_digest=orig.sha256_digest,
            scan_result=ScanResult(status=ScanStatus.CLEAN, scanner_name="test_av"),
            sanitized=True,
        )
        transition_asset_status(asset_id=orig.pk, target_status=MediaProcessingStatus.SCANNING)
        transition_asset_status(
            asset_id=orig.pk,
            target_status=MediaProcessingStatus.READY,
            scan_status=MediaScanStatus.CLEAN,
            scanner_name="test_av",
            sanitized=True,
            metadata_stripped=True,
            storage_zone=MediaStorageZone.PUBLIC,
        )

        # Cross-vendor replacement denied and no stray file left
        with self.assertRaises(MediaOwnershipError):
            store_quarantined_upload(
                adapter=self.adapter,
                stream=BytesIO(b"v2-spoof"),
                purpose=MediaPurpose.STORE_LOGO,
                visibility=MediaVisibility.PUBLIC,
                owner_scope=MediaOwnerScope.VENDOR,
                actor=self.u2,
                owner_user=self.u2,
                owner_vendor=self.v2,
                replaces_asset_id=orig.pk,
            )
        self.assertEqual(list(self.adapter.iter_refs(MediaStorageZone.QUARANTINE)), [])

        # Authorized replacement stays QUARANTINED; original remains READY
        rep = store_quarantined_upload(
            adapter=self.adapter,
            stream=BytesIO(b"v1-replacement"),
            purpose=MediaPurpose.STORE_LOGO,
            visibility=MediaVisibility.PUBLIC,
            owner_scope=MediaOwnerScope.VENDOR,
            actor=self.u1,
            owner_user=self.u1,
            owner_vendor=self.v1,
            replaces_asset_id=orig.pk,
        )
        orig.refresh_from_db()
        self.assertEqual(orig.processing_status, MediaProcessingStatus.READY)
        self.assertEqual(rep.processing_status, MediaProcessingStatus.QUARANTINED)

        # Forked second replacement denied
        with self.assertRaises(MediaLifecycleError):
            store_quarantined_upload(
                adapter=self.adapter,
                stream=BytesIO(b"v1-fork"),
                purpose=MediaPurpose.STORE_LOGO,
                visibility=MediaVisibility.PUBLIC,
                owner_scope=MediaOwnerScope.VENDOR,
                actor=self.u1,
                owner_user=self.u1,
                owner_vendor=self.v1,
                replaces_asset_id=orig.pk,
            )

    def test_cleanup_dry_run_and_retention_protection(self):
        # Retained asset must be excluded from cleanup candidates and disposal
        retained = store_quarantined_upload(
            adapter=self.adapter,
            stream=BytesIO(b"retained-doc"),
            purpose=MediaPurpose.KYC_DOCUMENT,
            visibility=MediaVisibility.PRIVATE,
            owner_scope=MediaOwnerScope.VENDOR,
            actor=self.u1,
            owner_user=self.u1,
            owner_vendor=self.v1,
            media_type="application/pdf",
        )
        future = timezone.now() + timedelta(days=30)
        retained.retain_until = future
        retained.save(update_fields=["retain_until", "updated_at"])
        with self.assertRaises(MediaLifecycleError):
            request_asset_disposal(asset_id=retained.pk, actor=self.u1)

        # Untracked file on disk detected without deleting it
        untracked_ref = "u" * 40
        (self.priv_root / "quarantine" / untracked_ref).write_bytes(b"orphan")
        report = plan_orphan_cleanup(adapter=self.adapter, grace_seconds=0)
        self.assertTrue(report["dry_run"])
        self.assertFalse(report["deletion_enabled"])
        self.assertEqual(report["retained_excluded_count"], 1)
        self.assertEqual(report["untracked_storage_count"], 1)
        self.assertTrue((self.priv_root / "quarantine" / untracked_ref).exists())

        # --execute flag strictly refused
        with self.assertRaises(CommandError):
            call_command("cleanup_orphan_media", execute=True)
