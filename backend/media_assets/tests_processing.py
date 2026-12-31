"""Focused PostgreSQL & isolated-storage tests for SPA-12D processing pipeline.

IMPORTANT: Uses simulated in-memory test-double scanners ONLY inside unit tests
to exercise CLEAN / INFECTED / ERROR / timeout / malformed outcomes. This does
NOT represent real ClamAV / GuardDuty malware scanner integration testing.
"""

from __future__ import annotations

from decimal import Decimal
import hashlib
from io import BytesIO
from pathlib import Path
import tempfile
import time
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, connection
from django.test import TestCase
from django.utils import timezone
from PIL import Image

from accounts.models import User
from core.security.exceptions import FileValidationError, KeyConfigurationError
from core.security.file_validation import FileValidationPolicy
from core.security.malware import DisabledMalwareScanner, MalwareScanner, ScanResult, ScanStatus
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
from media_assets.processing import (
    ClamAVScannerContract,
    ImageSanitizationPolicy,
    process_quarantined_asset,
    sanitize_raster_image,
)
from media_assets.services import MediaLifecycleError, store_quarantined_upload
from media_assets.storage import LocalDevMediaStorageAdapter
from vendors.services import register_vendor


def _make_jpeg_with_exif() -> bytes:
    img = Image.new("RGB", (64, 48), (120, 180, 220))
    exif = img.getexif()
    exif[0x010E] = "Sensitive Camera Note"  # ImageDescription
    exif[0x0131] = "FakeCamera 1.0"  # Software
    buf = BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _make_png(mode="RGBA", size=(32, 32)) -> bytes:
    img = Image.new(mode, size, (10, 20, 30, 128) if mode == "RGBA" else (10, 20, 30))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# Sim Scanner
class _SimScanner(MalwareScanner):
    """TEST-ONLY simulated scanner double (never used in production)."""

    scanner_name = "sim_test_scanner"

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.seen_digests: list[str] = []

    def scan_bytes(self, data: bytes, *, media_type: str, sha256_digest: str) -> ScanResult:
        self.seen_digests.append(sha256_digest)
        item = self.outcomes.pop(0) if self.outcomes else ScanStatus.CLEAN
        if isinstance(item, float):
            time.sleep(item)
            return ScanResult(status=ScanStatus.CLEAN, scanner_name=self.scanner_name, scanned_at=timezone.now())
        if isinstance(item, Exception):
            raise item
        if item == "MALFORMED":
            return {"status": "CLEAN"}  # type: ignore[return-value]
        return ScanResult(
            status=item,
            scanner_name=self.scanner_name,
            scanned_at=timezone.now(),
            detail="sim",
        )


# Media Processing Pipeline Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL constraints and triggers")
class MediaProcessingPipelineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(email="mp_u1@example.invalid", password=uuid4().hex, status="active")
        cls.vendor = register_vendor(
            user=cls.user, store_name="MP Store", slug="mp-store", commission_rate=Decimal("10.00")
        ).vendor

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
        self.val_policy = FileValidationPolicy(
            allowed_media_types=frozenset({"image/jpeg", "image/png", "application/pdf"}),
            max_bytes=2 * 1024 * 1024,
            max_image_pixels=1_000_000,
        )
        self.san_policy = ImageSanitizationPolicy(
            max_width=512,
            max_height=512,
            max_pixels=262_144,
            max_bytes=2 * 1024 * 1024,
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_sanitize_strips_exif_and_enforces_limits(self):
        raw = _make_jpeg_with_exif()
        with Image.open(BytesIO(raw)) as before:
            self.assertTrue(len(before.getexif()) > 0)

        san = sanitize_raster_image(raw, expected_media_type="image/jpeg", policy=self.san_policy)
        self.assertTrue(san.metadata_stripped)
        self.assertEqual(san.sha256_digest, hashlib.sha256(san.data).hexdigest())
        with Image.open(BytesIO(san.data)) as after:
            self.assertEqual(len(after.getexif()), 0)
            self.assertEqual(after.size, (64, 48))

        # Dimension limit, SVG, truncated JPEG, and WebP policy rejection
        with self.assertRaises(FileValidationError):
            sanitize_raster_image(_make_png(size=(600, 10)), policy=self.san_policy)
        with self.assertRaises(FileValidationError):
            sanitize_raster_image(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", policy=self.san_policy)
        with self.assertRaises(FileValidationError):
            sanitize_raster_image(raw[:40], policy=self.san_policy)
        with self.assertRaises(ValueError):
            ImageSanitizationPolicy(allowed_media_types=frozenset({"image/webp"}))
        with self.assertRaises(KeyConfigurationError):
            ClamAVScannerContract("clamd").build_scanner()

    def test_public_image_rescan_and_immutable_original(self):
        raw = _make_jpeg_with_exif()
        src = store_quarantined_upload(
            adapter=self.adapter,
            stream=BytesIO(raw),
            purpose=MediaPurpose.PROFILE_PICTURE,
            visibility=MediaVisibility.PUBLIC,
            owner_scope=MediaOwnerScope.USER,
            actor=self.user,
            owner_user=self.user,
            media_type="image/jpeg",
        )
        scanner = _SimScanner([ScanStatus.CLEAN, ScanStatus.CLEAN])
        derived = process_quarantined_asset(
            asset_id=src.pk,
            adapter=self.adapter,
            scanner=scanner,
            validation_policy=self.val_policy,
            sanitization_policy=self.san_policy,
            actor=self.user,
        )
        # Must scan BOTH original AND sanitized bytes (two distinct digests!)
        self.assertEqual(len(scanner.seen_digests), 2)
        self.assertEqual(scanner.seen_digests[0], src.sha256_digest)
        self.assertEqual(scanner.seen_digests[1], derived.sha256_digest)
        self.assertNotEqual(src.object_ref, derived.object_ref)
        self.assertEqual(derived.processing_status, MediaProcessingStatus.READY)
        self.assertEqual(derived.storage_zone, MediaStorageZone.PUBLIC)
        self.assertTrue(derived.sanitized and derived.metadata_stripped)
        self.assertEqual(derived.replaces_id, src.pk)
        # Original quarantined object was NOT overwritten in place
        self.assertTrue(self.adapter.exists(src.object_ref, zone=MediaStorageZone.QUARANTINE))
        self.assertTrue(self.adapter.exists(derived.object_ref, zone=MediaStorageZone.PUBLIC))
        # Audit metadata safety check
        for ev in MediaAuditEvent.objects.filter(asset__in=[src, derived]):
            self.assertNotIn("signed_url", ev.metadata)
            self.assertNotIn("bytes", ev.metadata)

    def test_private_pdf_preserves_original_bytes_and_stays_private(self):
        pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
        src = store_quarantined_upload(
            adapter=self.adapter,
            stream=BytesIO(pdf),
            purpose=MediaPurpose.KYC_DOCUMENT,
            visibility=MediaVisibility.PRIVATE,
            owner_scope=MediaOwnerScope.VENDOR,
            actor=self.user,
            owner_user=self.user,
            owner_vendor=self.vendor,
            media_type="application/pdf",
        )
        scanner = _SimScanner([ScanStatus.CLEAN])
        res = process_quarantined_asset(
            asset_id=src.pk,
            adapter=self.adapter,
            scanner=scanner,
            validation_policy=self.val_policy,
            actor=self.user,
        )
        self.assertEqual(res.pk, src.pk)
        self.assertEqual(res.storage_zone, MediaStorageZone.CLEAN)
        self.assertEqual(res.processing_status, MediaProcessingStatus.READY)
        self.assertFalse(self.adapter.exists(res.object_ref, zone=MediaStorageZone.PUBLIC))
        self.assertEqual(self.adapter.read_bytes(res.object_ref, zone=MediaStorageZone.CLEAN), pdf)

    def test_fail_closed_scanner_outcomes_and_concurrency_guard(self):
        # 1. Disabled scanner -> stays QUARANTINED / UNSCANNED
        a_dis = store_quarantined_upload(
            adapter=self.adapter, stream=BytesIO(_make_png()), purpose=MediaPurpose.STORE_LOGO,
            visibility=MediaVisibility.PUBLIC, owner_scope=MediaOwnerScope.VENDOR,
            actor=self.user, owner_user=self.user, owner_vendor=self.vendor, media_type="image/png",
        )
        out_dis = process_quarantined_asset(
            asset_id=a_dis.pk, adapter=self.adapter, scanner=DisabledMalwareScanner(),
            validation_policy=self.val_policy, sanitization_policy=self.san_policy,
        )
        self.assertEqual(out_dis.processing_status, MediaProcessingStatus.QUARANTINED)
        self.assertEqual(out_dis.scan_status, MediaScanStatus.UNSCANNED)

        # 2. Infected -> REJECTED, never promoted
        a_inf = store_quarantined_upload(
            adapter=self.adapter, stream=BytesIO(_make_png()), purpose=MediaPurpose.STORE_LOGO,
            visibility=MediaVisibility.PUBLIC, owner_scope=MediaOwnerScope.VENDOR,
            actor=self.user, owner_user=self.user, owner_vendor=self.vendor, media_type="image/png",
        )
        out_inf = process_quarantined_asset(
            asset_id=a_inf.pk, adapter=self.adapter, scanner=_SimScanner([ScanStatus.INFECTED]),
            validation_policy=self.val_policy, sanitization_policy=self.san_policy,
        )
        self.assertEqual(out_inf.processing_status, MediaProcessingStatus.REJECTED)
        self.assertEqual(out_inf.scan_status, MediaScanStatus.INFECTED)
        self.assertEqual(list(self.adapter.iter_refs(MediaStorageZone.PUBLIC)), [])

        # 3. Timeout, Exception, and Malformed response -> FAILED / ERROR
        for outcome in (0.5, RuntimeError("boom"), "MALFORMED"):
            ax = store_quarantined_upload(
                adapter=self.adapter, stream=BytesIO(_make_png()), purpose=MediaPurpose.STORE_LOGO,
                visibility=MediaVisibility.PUBLIC, owner_scope=MediaOwnerScope.VENDOR,
                actor=self.user, owner_user=self.user, owner_vendor=self.vendor, media_type="image/png",
            )
            out_x = process_quarantined_asset(
                asset_id=ax.pk, adapter=self.adapter, scanner=_SimScanner([outcome]),
                validation_policy=self.val_policy, sanitization_policy=self.san_policy,
                scan_timeout_seconds=0.05,
            )
            self.assertEqual(out_x.processing_status, MediaProcessingStatus.FAILED)
            self.assertEqual(out_x.scan_status, MediaScanStatus.ERROR)

        # 4. Concurrent double-claim rejected (asset already SCANNING)
        a_lock = store_quarantined_upload(
            adapter=self.adapter, stream=BytesIO(_make_png()), purpose=MediaPurpose.STORE_LOGO,
            visibility=MediaVisibility.PUBLIC, owner_scope=MediaOwnerScope.VENDOR,
            actor=self.user, owner_user=self.user, owner_vendor=self.vendor, media_type="image/png",
        )
        a_lock.processing_status = MediaProcessingStatus.SCANNING
        a_lock.save(update_fields=["processing_status", "updated_at"])
        with self.assertRaises(MediaLifecycleError):
            process_quarantined_asset(
                asset_id=a_lock.pk, adapter=self.adapter, scanner=_SimScanner([ScanStatus.CLEAN, ScanStatus.CLEAN]),
                validation_policy=self.val_policy, sanitization_policy=self.san_policy,
            )

        # 5. DB commit failure compensates promoted PUBLIC object (no orphan left)
        a_comp = store_quarantined_upload(
            adapter=self.adapter, stream=BytesIO(_make_png()), purpose=MediaPurpose.STORE_LOGO,
            visibility=MediaVisibility.PUBLIC, owner_scope=MediaOwnerScope.VENDOR,
            actor=self.user, owner_user=self.user, owner_vendor=self.vendor, media_type="image/png",
        )
        with patch("media_assets.processing.MediaAsset.objects.create", side_effect=IntegrityError("db_fail")):
            with self.assertRaises(IntegrityError):
                process_quarantined_asset(
                    asset_id=a_comp.pk, adapter=self.adapter,
                    scanner=_SimScanner([ScanStatus.CLEAN, ScanStatus.CLEAN]),
                    validation_policy=self.val_policy, sanitization_policy=self.san_policy,
                )
        self.assertEqual(list(self.adapter.iter_refs(MediaStorageZone.PUBLIC)), [])
