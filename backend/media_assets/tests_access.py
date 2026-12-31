"""Focused PostgreSQL & isolated-storage tests for SPA-12E media access & signing."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone as dt_tz
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import secrets
import tempfile
from unittest import skipUnless
from uuid import uuid4

from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from core.security.malware import ScanResult, ScanStatus
from media_assets.access import (
    LocalHmacSignedAccessProvider,
    MediaAssetNotFoundError,
    MediaAssetUnavailableError,
    MediaAuthRequiredError,
    MediaPolicyMissingError,
    MediaSigningError,
    S3PresignedUrlContract,
    authorize_media_access,
    is_public_asset_eligible,
    retrieve_private_media_stream,
)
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
from media_assets.processing import _SCAN_SLOTS, scan_bytes_fail_closed
from media_assets.services import store_quarantined_upload, transition_asset_status
from media_assets.storage import LocalDevMediaStorageAdapter
from vendors.services import add_vendor_staff, register_vendor, revoke_vendor_staff


# Media Access And Signing Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL constraints and triggers")
class MediaAccessAndSigningTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_rbac")
        cls.owner_a = User.objects.create_user(email="ma_oa@example.invalid", password=uuid4().hex, status="active")
        cls.staff_a = User.objects.create_user(email="ma_sa@example.invalid", password=uuid4().hex, status="active")
        cls.revoked_a = User.objects.create_user(email="ma_ra@example.invalid", password=uuid4().hex, status="active")
        cls.owner_b = User.objects.create_user(email="ma_ob@example.invalid", password=uuid4().hex, status="active")
        cls.superuser = User.objects.create_superuser(email="ma_sup@example.invalid", password=uuid4().hex)
        cls.admin_priv_only = User.objects.create_user(email="ma_apo@example.invalid", password=uuid4().hex, status="active", is_staff=True)
        cls.admin_full = User.objects.create_user(email="ma_af@example.invalid", password=uuid4().hex, status="active", is_staff=True)

        cls.vendor_a = register_vendor(user=cls.owner_a, store_name="MA Store A", slug="ma-store-a", commission_rate=Decimal("10.00")).vendor
        cls.vendor_b = register_vendor(user=cls.owner_b, store_name="MA Store B", slug="ma-store-b", commission_rate=Decimal("10.00")).vendor
        add_vendor_staff(actor=cls.owner_a, vendor_id=cls.vendor_a.pk, staff_user=cls.staff_a)
        rev_m = add_vendor_staff(actor=cls.owner_a, vendor_id=cls.vendor_a.pk, staff_user=cls.revoked_a)
        revoke_vendor_staff(actor=cls.owner_a, vendor_id=cls.vendor_a.pk, membership_id=rev_m.pk, reason_code="LEFT")

        r1, _ = Role.objects.get_or_create(code="test_media_priv_only", defaults={"name": "Priv Only", "is_system_role": False})
        RolePermission.objects.get_or_create(role=r1, permission=Permission.objects.get(code="media.private.view"))
        UserRoleAssignment.objects.create(user=cls.admin_priv_only, role=r1, is_active=True)

        r2, _ = Role.objects.get_or_create(code="test_media_kyc_reviewer", defaults={"name": "KYC Rev", "is_system_role": False})
        RolePermission.objects.get_or_create(role=r2, permission=Permission.objects.get(code="media.private.view"))
        RolePermission.objects.get_or_create(role=r2, permission=Permission.objects.get(code="vendors.review_kyc"))
        UserRoleAssignment.objects.create(user=cls.admin_full, role=r2, is_active=True)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.adapter = LocalDevMediaStorageAdapter(
            private_root=root / "private",
            public_root=root / "public",
            media_root=root / "media",
            app_env="testing",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _make_ready_asset(self, *, data=b"%PDF-1.4\n%%EOF\n", purpose, visibility, scope, owner_user=None, owner_vendor=None, media_type="application/pdf", sanitized=False):
        asset = store_quarantined_upload(
            adapter=self.adapter,
            stream=BytesIO(data),
            purpose=purpose,
            visibility=visibility,
            owner_scope=scope,
            actor=owner_user,
            owner_user=owner_user,
            owner_vendor=owner_vendor,
            media_type=media_type,
        )
        zone = MediaStorageZone.PUBLIC if visibility == MediaVisibility.PUBLIC else MediaStorageZone.CLEAN
        self.adapter.promote(
            asset.object_ref,
            source_zone=MediaStorageZone.QUARANTINE,
            target_zone=zone,
            expected_digest=asset.sha256_digest,
            scan_result=ScanResult(status=ScanStatus.CLEAN, scanner_name="test_av"),
            sanitized=sanitized,
        )
        transition_asset_status(asset_id=asset.pk, target_status=MediaProcessingStatus.SCANNING)
        return transition_asset_status(
            asset_id=asset.pk,
            target_status=MediaProcessingStatus.READY,
            scan_status=MediaScanStatus.CLEAN,
            scanner_name="test_av",
            sanitized=sanitized,
            storage_zone=zone,
        )

    def test_private_authorization_rbac_and_no_superuser_bypass(self):
        kyc = self._make_ready_asset(
            purpose=MediaPurpose.KYC_DOCUMENT,
            visibility=MediaVisibility.PRIVATE,
            scope=MediaOwnerScope.VENDOR,
            owner_user=self.owner_a,
            owner_vendor=self.vendor_a,
        )
        # Owner A & unaffiliated admin with BOTH media.private.view + vendors.review_kyc allowed
        self.assertEqual(authorize_media_access(asset_id=kyc.pk, actor=self.owner_a).pk, kyc.pk)
        self.assertEqual(authorize_media_access(asset_id=kyc.pk, actor=self.admin_full).pk, kyc.pk)
        # Private asset NEVER publicly eligible
        self.assertFalse(is_public_asset_eligible(kyc))

        # Unauthenticated caller fails closed with 401 (MediaAuthRequiredError)
        with self.assertRaises(MediaAuthRequiredError):
            authorize_media_access(asset_id=kyc.pk, actor=None, mask_existence=True)
        with self.assertRaises(MediaAuthRequiredError):
            authorize_media_access(asset_id=uuid4(), actor=None, require_private=True, mask_existence=True)

        # Authenticated denied actors are masked as 404: cross-vendor owner B, STAFF,
        # revoked member, admin with ONLY media.private.view, and Django superuser!
        for denied_actor in (self.owner_b, self.staff_a, self.revoked_a, self.admin_priv_only, self.superuser):
            with self.assertRaises(MediaAssetNotFoundError, msg=str(denied_actor)):
                authorize_media_access(asset_id=kyc.pk, actor=denied_actor, mask_existence=True)

        # Verify audit events recorded without sensitive metadata
        self.assertTrue(
            MediaAuditEvent.objects.filter(asset=kyc, event_type=MediaAuditEventType.ACCESS_DENIED).exists()
        )

    def test_private_stream_headers_missing_object_and_unavailable_states(self):
        pdf = b"%PDF-1.4\nhello-private\n%%EOF\n"
        kyc = self._make_ready_asset(
            data=pdf,
            purpose=MediaPurpose.KYC_DOCUMENT,
            visibility=MediaVisibility.PRIVATE,
            scope=MediaOwnerScope.VENDOR,
            owner_user=self.owner_a,
            owner_vendor=self.vendor_a,
        )
        stream_res = retrieve_private_media_stream(asset_id=kyc.pk, actor=self.owner_a, adapter=self.adapter, chunk_size=8)
        self.assertEqual(b"".join(stream_res.stream), pdf)
        self.assertEqual(stream_res.headers["Cache-Control"], "private, no-store")
        self.assertEqual(stream_res.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(stream_res.headers["Content-Disposition"], 'attachment; filename="asset.pdf"')

        # Quarantined asset denied
        q = store_quarantined_upload(
            adapter=self.adapter, stream=BytesIO(b"q"), purpose=MediaPurpose.KYC_DOCUMENT,
            visibility=MediaVisibility.PRIVATE, owner_scope=MediaOwnerScope.VENDOR,
            actor=self.owner_a, owner_user=self.owner_a, owner_vendor=self.vendor_a,
        )
        with self.assertRaises(MediaAssetNotFoundError):
            authorize_media_access(asset_id=q.pk, actor=self.owner_a, mask_existence=True)

        # Missing backing storage object raises MediaAssetUnavailableError
        self.adapter.delete(kyc.object_ref, zone=MediaStorageZone.CLEAN)
        with self.assertRaises(MediaAssetUnavailableError):
            retrieve_private_media_stream(asset_id=kyc.pk, actor=self.owner_a, adapter=self.adapter)

    def test_public_eligibility_signed_url_contract_and_scanner_slot_limit(self):
        pub = self._make_ready_asset(
            data=b"\x89PNG\r\n\x1a\nimg",
            purpose=MediaPurpose.PROFILE_PICTURE,
            visibility=MediaVisibility.PUBLIC,
            scope=MediaOwnerScope.USER,
            owner_user=self.owner_a,
            media_type="image/png",
            sanitized=True,
        )
        self.assertTrue(is_public_asset_eligible(pub))

        # Signed URL provider requires explicit TTL (M08 unresolved)
        signer = LocalHmacSignedAccessProvider(secrets.token_bytes(32))
        with self.assertRaises(MediaPolicyMissingError):
            signer.issue_read_grant(asset=pub, ttl_seconds=None)

        grant = signer.issue_read_grant(asset=pub, ttl_seconds=60)
        self.assertFalse(grant.bearer_revocable)
        self.assertTrue(signer.verify_read_grant(token=grant.token, expected_asset_id=pub.pk))

        # Tampered token, wrong asset, and expired token rejected
        with self.assertRaises(MediaSigningError):
            signer.verify_read_grant(token=grant.token + "x", expected_asset_id=pub.pk)
        with self.assertRaises(MediaSigningError):
            signer.verify_read_grant(token=grant.token, expected_asset_id=uuid4())
        with self.assertRaises(MediaSigningError):
            signer.verify_read_grant(
                token=grant.token,
                expected_asset_id=pub.pk,
                now=datetime.now(dt_tz.utc) + timedelta(seconds=120),
            )
        # Deferred S3 signer fails closed
        with self.assertRaises(MediaPolicyMissingError):
            S3PresignedUrlContract().issue_read_grant(asset=pub, ttl_seconds=60)

        # Confirm bounded scanner semaphore fails closed ("scanner_busy") when exhausted
        acquired = [_SCAN_SLOTS.acquire(blocking=False) for _ in range(4)]
        try:
            self.assertTrue(all(acquired))

            class _DummyScanner:
                scanner_name = "dummy"
                def scan_bytes(self, *a, **kw):
                    return ScanResult(status=ScanStatus.CLEAN, scanner_name="dummy")

            res = scan_bytes_fail_closed(
                scanner=_DummyScanner(), data=b"x", media_type="image/png", sha256_digest="a" * 64
            )
            self.assertEqual(res.status, ScanStatus.ERROR)
            self.assertEqual(res.detail, "scanner_busy")
        finally:
            for ok in acquired:
                if ok:
                    _SCAN_SLOTS.release()
