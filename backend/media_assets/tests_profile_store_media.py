"""Targeted PostgreSQL + isolated temp-storage tests for SPA-12F integration."""

from __future__ import annotations

from decimal import Decimal
from io import BytesIO
from pathlib import Path
import tempfile
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from core.security.exceptions import PrivateStorageError
from core.security.malware import ScanResult, ScanStatus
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
from media_assets.profile_store_media import MediaPipelinePolicy
from media_assets.services import store_quarantined_upload
from media_assets.storage import LocalDevMediaStorageAdapter
from vendors.models import Vendor, VendorEvent, VendorStatus, VendorStatusHistory
from vendors.services import add_vendor_staff, register_vendor, revoke_vendor_staff


def _make_jpeg_bytes(*, width=64, height=64, with_exif=True) -> bytes:
    img = Image.new("RGB", (width, height), color=(30, 120, 200))
    buf = BytesIO()
    if with_exif:
        exif = img.getexif()
        exif[270] = "SECRET_EXIF_COMMENT_DO_NOT_LEAK"
        img.save(buf, format="JPEG", exif=exif, quality=92)
    else:
        img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _make_png_bytes(*, width=48, height=48) -> bytes:
    img = Image.new("RGBA", (width, height), color=(10, 200, 100, 255))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# Test Scanner
class _TestScanner:
    """Test-only malware scanner double (never used in production)."""

    scanner_name = "test_double_av"

    def __init__(self, status: ScanStatus = ScanStatus.CLEAN, detail: str = ""):
        self._status = status
        self._detail = detail
        self.calls: list[str] = []

    def scan_bytes(self, data: bytes, *, media_type: str, sha256_digest: str) -> ScanResult:
        self.calls.append(sha256_digest)
        return ScanResult(status=self._status, scanner_name=self.scanner_name, detail=self._detail)


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL constraints and triggers")
@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
)
# Profile And Store Media Integration Tests
class ProfileAndStoreMediaIntegrationTests(TestCase):
    acct_pic_url = "/api/v1/accounts/profile-picture/"
    acct_pic_content_url = "/api/v1/accounts/profile-picture/content/"
    vendor_pic_url = "/api/v1/vendor/profile-picture/"
    store_profile_url = "/api/v1/vendor/store-profile/"
    store_logo_url = "/api/v1/vendor/store-profile/logo/"
    store_logo_content_url = "/api/v1/vendor/store-profile/logo/content/"
    store_banner_url = "/api/v1/vendor/store-profile/banner/"
    store_banner_content_url = "/api/v1/vendor/store-profile/banner/content/"

    @classmethod
    def setUpTestData(cls):
        cls.owner_a = User.objects.create_user(email="pm_oa@example.invalid", password=uuid4().hex, first_name="Owner", last_name="A", status="active")
        cls.staff_a = User.objects.create_user(email="pm_sa@example.invalid", password=uuid4().hex, first_name="Staff", last_name="A", status="active")
        cls.revoked_a = User.objects.create_user(email="pm_ra@example.invalid", password=uuid4().hex, first_name="Revoked", last_name="A", status="active")
        cls.owner_b = User.objects.create_user(email="pm_ob@example.invalid", password=uuid4().hex, first_name="Owner", last_name="B", status="active")
        cls.vendor_a = register_vendor(user=cls.owner_a, store_name="PM Store A", slug="pm-store-a", commission_rate=Decimal("10.00")).vendor
        cls.vendor_b = register_vendor(user=cls.owner_b, store_name="PM Store B", slug="pm-store-b", commission_rate=Decimal("10.00")).vendor
        add_vendor_staff(actor=cls.owner_a, vendor_id=cls.vendor_a.pk, staff_user=cls.staff_a)
        rev_m = add_vendor_staff(actor=cls.owner_a, vendor_id=cls.vendor_a.pk, staff_user=cls.revoked_a)
        revoke_vendor_staff(actor=cls.owner_a, vendor_id=cls.vendor_a.pk, membership_id=rev_m.pk, reason_code="LEFT")
        with connection.cursor() as cur:
            cur.execute("UPDATE vendors_vendor SET status='ACTIVE' WHERE id IN (%s, %s)", [cls.vendor_a.pk, cls.vendor_b.pk])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.adapter = LocalDevMediaStorageAdapter(
            private_root=root / "private",
            public_root=root / "public",
            media_root=root / "media",
            app_env="testing",
        )
        self.policy = MediaPipelinePolicy(
            allowed_media_types=frozenset({"image/jpeg", "image/png"}),
            max_bytes=512 * 1024,
            max_width=512,
            max_height=512,
            max_pixels=512 * 512,
            scan_timeout_seconds=10.0,
            jpeg_quality=88,
        )
        self.scanner = _TestScanner()

    def tearDown(self):
        self._tmp.cleanup()

    def _client(self, user) -> APIClient:
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(user)))
        return api

    def _upload_file(self, data: bytes, *, name="avatar.jpg", ct="image/jpeg"):
        return SimpleUploadedFile(name, data, content_type=ct)

    def _patch_runtime(self, *, scanner=None, adapter=None, policy=None):
        adp = self.adapter if adapter is None else adapter
        scn = self.scanner if scanner is None else scanner
        pol = self.policy if policy is None else policy
        return (
            patch("media_assets.profile_store_media.resolve_runtime_media_pipeline", return_value=(adp, scn, pol)),
            patch("media_assets.profile_store_media.get_media_storage_adapter", return_value=adp),
        )

    def test_account_profile_picture_lifecycle_and_shared_vendor_view(self):
        raw_jpeg = _make_jpeg_bytes(with_exif=True)
        api_a = self._client(self.owner_a)
        api_b = self._client(self.owner_b)

        p1, p2 = self._patch_runtime()
        with p1, p2:
            # Upload personal avatar (also visible via /api/v1/vendor/profile-picture/)
            r = api_a.post(self.acct_pic_url, {"file": self._upload_file(raw_jpeg)}, format="multipart")
            self.assertEqual(r.status_code, 200, r.content)
            data = r.json()
            self.assertTrue(data["has_profile_picture"])
            self.assertEqual(data["profile_picture_url"], self.acct_pic_content_url)
            self.assertEqual(data["availability_status"], "AVAILABLE")
            self.assertTrue(data["remove_enabled"])
            self.assertEqual(len(self.scanner.calls), 2)  # original + sanitized rescan!
            first_asset_id = data["asset_id"]

            # Shared seller read route returns the EXACT same account asset
            vr = api_a.get(self.vendor_pic_url)
            self.assertEqual(vr.status_code, 200)
            self.assertEqual(vr.json()["asset_id"], first_asset_id)
            self.assertEqual(vr.json()["profile_picture_url"], self.acct_pic_content_url)

            # Stream authorized content: EXIF stripped + hardened headers
            cr = api_a.get(self.acct_pic_content_url)
            self.assertEqual(cr.status_code, 200)
            body = b"".join(cr.streaming_content)
            self.assertNotIn(b"SECRET_EXIF_COMMENT_DO_NOT_LEAK", body)
            self.assertEqual(cr["Cache-Control"], "private, no-store")
            self.assertEqual(cr["X-Content-Type-Options"], "nosniff")
            self.assertEqual(cr["Content-Security-Policy"], "default-src 'none'")
            self.assertTrue(cr["Content-Disposition"].startswith("inline;"))

            # Cross-account isolation: owner_b has NO avatar (404)
            self.assertEqual(api_b.get(self.acct_pic_content_url).status_code, 404)

            # Zero files written into PUBLIC zone!
            self.assertEqual(list(self.adapter.iter_refs(MediaStorageZone.PUBLIC)), [])

            # Replace with PNG; old asset moves to DISPOSAL_PENDING (bytes preserved per M07)
            r2 = api_a.post(
                self.acct_pic_url,
                {"file": self._upload_file(_make_png_bytes(), name="new.png", ct="image/png")},
                format="multipart",
            )
            self.assertEqual(r2.status_code, 200, r2.content)
            second_asset_id = r2.json()["asset_id"]
            self.assertNotEqual(first_asset_id, second_asset_id)
            old_asset = MediaAsset.objects.get(pk=first_asset_id)
            self.assertEqual(old_asset.processing_status, MediaProcessingStatus.DISPOSAL_PENDING)
            self.assertTrue(self.adapter.exists(old_asset.object_ref, zone=MediaStorageZone.CLEAN))

            # Extra client-controlled metadata rejected (400)
            r_bad = api_a.post(
                self.acct_pic_url,
                {"file": self._upload_file(_make_png_bytes(), name="x.png", ct="image/png"), "scan_status": "CLEAN"},
                format="multipart",
            )
            self.assertEqual(r_bad.status_code, 400)

            # Remove clears FK and moves second asset to DISPOSAL_PENDING
            rd = api_a.delete(self.acct_pic_url)
            self.assertEqual(rd.status_code, 200)
            self.assertFalse(rd.json()["has_profile_picture"])
            self.assertIsNone(rd.json()["profile_picture_url"])
            self.assertEqual(api_a.get(self.acct_pic_content_url).status_code, 404)
            self.assertEqual(
                MediaAsset.objects.get(pk=second_asset_id).processing_status,
                MediaProcessingStatus.DISPOSAL_PENDING,
            )

    def test_store_logo_banner_independent_rbac_and_public_storefront(self):
        api_a = self._client(self.owner_a)
        api_staff = self._client(self.staff_a)
        api_b = self._client(self.owner_b)

        # STAFF denied (403) on logo/banner metadata, upload, content, delete
        for url in (self.store_logo_url, self.store_banner_url, self.store_logo_content_url, self.store_banner_content_url):
            self.assertEqual(api_staff.get(url).status_code, 403)
        self.assertEqual(
            api_staff.post(self.store_logo_url, {"file": self._upload_file(_make_png_bytes(), name="l.png", ct="image/png")}, format="multipart").status_code,
            403,
        )
        self.assertEqual(api_staff.delete(self.store_logo_url).status_code, 403)

        p1, p2 = self._patch_runtime()
        with p1, p2:
            # Upload logo & banner independently
            rl = api_a.post(self.store_logo_url, {"file": self._upload_file(_make_png_bytes(width=32, height=32), name="l.png", ct="image/png")}, format="multipart")
            rb = api_a.post(self.store_banner_url, {"file": self._upload_file(_make_jpeg_bytes(width=120, height=40), name="b.jpg", ct="image/jpeg")}, format="multipart")
            self.assertEqual(rl.status_code, 200, rl.content)
            self.assertEqual(rb.status_code, 200, rb.content)
            logo_id = rl.json()["asset_id"]
            banner_id = rb.json()["asset_id"]

            # Cross-vendor isolation: owner B has no logo/banner
            self.assertEqual(api_b.get(self.store_logo_content_url).status_code, 404)
            self.assertEqual(api_b.get(self.store_banner_content_url).status_code, 404)

            # Replacing logo does NOT change banner
            rl2 = api_a.post(self.store_logo_url, {"file": self._upload_file(_make_png_bytes(width=40, height=40), name="l2.png", ct="image/png")}, format="multipart")
            self.assertEqual(rl2.status_code, 200)
            self.assertNotEqual(rl2.json()["asset_id"], logo_id)
            self.assertEqual(api_a.get(self.store_banner_url).json()["asset_id"], banner_id)

            # Audit events recorded in VendorStatusHistory
            self.assertTrue(
                VendorStatusHistory.objects.filter(vendor_id=self.vendor_a.pk, event=VendorEvent.STORE_LOGO_UPDATED).exists()
            )
            self.assertTrue(
                VendorStatusHistory.objects.filter(vendor_id=self.vendor_a.pk, event=VendorEvent.STORE_BANNER_UPDATED).exists()
            )

            # Public storefront gated OFF by default
            pub_profile_url = "/api/v1/catalog/marketplace/stores/pm-store-a/"
            pub_logo_url = "/api/v1/catalog/marketplace/stores/pm-store-a/logo/"
            pub_banner_url = "/api/v1/catalog/marketplace/stores/pm-store-a/banner/"
            self.assertEqual(APIClient().get(pub_profile_url).status_code, 404)
            self.assertEqual(APIClient().get(pub_logo_url).status_code, 404)

            # When enabled, ACTIVE vendor exposes eligible logo & banner streams (NO private fields/avatars!)
            with override_settings(MARKETPLACE_PUBLIC_CATALOG_ENABLED=True):
                pp = APIClient().get(pub_profile_url)
                self.assertEqual(pp.status_code, 200)
                pjson = pp.json()
                self.assertEqual(pjson["logo_url"], pub_logo_url)
                self.assertEqual(pjson["banner_url"], pub_banner_url)
                self.assertTrue(pjson["logo"]["available"])
                self.assertTrue(pjson["banner"]["available"])
                for forbidden in ("id", "vendor_id", "commission_rate", "object_ref", "profile_picture"):
                    self.assertNotIn(forbidden, pjson)
                pl_resp = APIClient().get(pub_logo_url)
                self.assertEqual(pl_resp.status_code, 200)
                self.assertEqual(pl_resp["X-Content-Type-Options"], "nosniff")
                self.assertTrue(len(b"".join(pl_resp.streaming_content)) > 0)

                # Suspended vendor returns 404 on public storefront & 403 on seller mutation
                with connection.cursor() as cur:
                    cur.execute("UPDATE vendors_vendor SET status=%s WHERE id=%s", [VendorStatus.SUSPENDED, self.vendor_a.pk])
                self.assertEqual(APIClient().get(pub_logo_url).status_code, 404)
                self.assertEqual(
                    api_a.post(self.store_logo_url, {"file": self._upload_file(_make_png_bytes(), name="s.png", ct="image/png")}, format="multipart").status_code,
                    403,
                )
                self.assertEqual(api_a.delete(self.store_logo_url).status_code, 403)
                # Restore ACTIVE and test remove
                with connection.cursor() as cur:
                    cur.execute("UPDATE vendors_vendor SET status=%s WHERE id=%s", [VendorStatus.ACTIVE, self.vendor_a.pk])

            # Remove banner leaves logo intact and logs STORE_BANNER_REMOVED
            self.assertEqual(api_a.delete(self.store_banner_url).status_code, 200)
            self.assertTrue(api_a.get(self.store_logo_url).json()["has_media"])
            self.assertFalse(api_a.get(self.store_banner_url).json()["has_media"])
            self.assertTrue(
                VendorStatusHistory.objects.filter(vendor_id=self.vendor_a.pk, event=VendorEvent.STORE_BANNER_REMOVED).exists()
            )

    def test_fail_closed_validation_malware_limits_and_failed_replace_preserves_existing(self):
        api_a = self._client(self.owner_a)

        # Unconfigured runtime fails closed with 503
        r_unconf = api_a.post(self.acct_pic_url, {"file": self._upload_file(_make_jpeg_bytes())}, format="multipart")
        self.assertEqual(r_unconf.status_code, 503)

        # Upload a valid baseline avatar first
        p1, p2 = self._patch_runtime()
        with p1, p2:
            ok = api_a.post(self.acct_pic_url, {"file": self._upload_file(_make_jpeg_bytes())}, format="multipart")
            self.assertEqual(ok.status_code, 200)
            baseline_id = ok.json()["asset_id"]

        # Unsupported content type -> 415
        p1, p2 = self._patch_runtime()
        with p1, p2:
            r_svg = api_a.post(self.acct_pic_url, {"file": self._upload_file(b"<svg/>", name="a.svg", ct="image/svg+xml")}, format="multipart")
            self.assertEqual(r_svg.status_code, 415)

        # Malformed image bytes -> 400
        p1, p2 = self._patch_runtime()
        with p1, p2:
            r_bad = api_a.post(self.acct_pic_url, {"file": self._upload_file(b"not-an-image", name="a.jpg", ct="image/jpeg")}, format="multipart")
            self.assertEqual(r_bad.status_code, 400)

        # Oversized file -> 413
        tiny_policy = MediaPipelinePolicy(
            allowed_media_types=frozenset({"image/jpeg", "image/png"}),
            max_bytes=50, max_width=512, max_height=512, max_pixels=512 * 512, scan_timeout_seconds=10.0,
        )
        p1, p2 = self._patch_runtime(policy=tiny_policy)
        with p1, p2:
            r_big = api_a.post(self.acct_pic_url, {"file": self._upload_file(_make_jpeg_bytes())}, format="multipart")
            self.assertEqual(r_big.status_code, 413)

        # Oversized image dimensions -> 400
        dim_policy = MediaPipelinePolicy(
            allowed_media_types=frozenset({"image/jpeg", "image/png"}),
            max_bytes=512 * 1024, max_width=32, max_height=32, max_pixels=512 * 512, scan_timeout_seconds=10.0,
        )
        p1, p2 = self._patch_runtime(policy=dim_policy)
        with p1, p2:
            r_dim = api_a.post(self.acct_pic_url, {"file": self._upload_file(_make_jpeg_bytes(width=64, height=64))}, format="multipart")
            self.assertEqual(r_dim.status_code, 400)

        # Malware detected -> 422
        p1, p2 = self._patch_runtime(scanner=_TestScanner(ScanStatus.INFECTED))
        with p1, p2:
            r_inf = api_a.post(self.acct_pic_url, {"file": self._upload_file(_make_jpeg_bytes())}, format="multipart")
            self.assertEqual(r_inf.status_code, 422)

        # Scanner timeout / error -> 503
        p1, p2 = self._patch_runtime(scanner=_TestScanner(ScanStatus.ERROR, detail="scanner_timeout"))
        with p1, p2:
            r_err = api_a.post(self.acct_pic_url, {"file": self._upload_file(_make_jpeg_bytes())}, format="multipart")
            self.assertEqual(r_err.status_code, 503)

        # Scanner unavailable -> 503
        p1, p2 = self._patch_runtime(scanner=_TestScanner(ScanStatus.UNSCANNED))
        with p1, p2:
            r_unav = api_a.post(self.acct_pic_url, {"file": self._upload_file(_make_jpeg_bytes())}, format="multipart")
            self.assertEqual(r_unav.status_code, 503)

        # Storage failure -> 503
        class _BrokenAdapter(LocalDevMediaStorageAdapter):
            def put_quarantine_stream(self, *a, **kw):
                raise PrivateStorageError("disk offline")

        root = Path(self._tmp.name)
        broken = _BrokenAdapter(private_root=root / "bp", public_root=root / "bpub", media_root=root / "bm", app_env="testing")
        p1, p2 = self._patch_runtime(adapter=broken)
        with p1, p2:
            r_st = api_a.post(self.acct_pic_url, {"file": self._upload_file(_make_jpeg_bytes())}, format="multipart")
            self.assertEqual(r_st.status_code, 503)

        # Existing baseline READY avatar remained completely intact after ALL failed replacements!
        p1, p2 = self._patch_runtime()
        with p1, p2:
            cur = api_a.get(self.acct_pic_url).json()
            self.assertEqual(cur["asset_id"], baseline_id)
            self.assertTrue(cur["has_profile_picture"])

    def test_postgresql_triggers_block_cross_owner_wrong_purpose_and_quarantined_fks(self):
        # Create a quarantined (non-READY) asset for owner_a
        q_user = store_quarantined_upload(
            adapter=self.adapter, stream=BytesIO(_make_jpeg_bytes()),
            purpose=MediaPurpose.PROFILE_PICTURE, visibility=MediaVisibility.PRIVATE,
            owner_scope=MediaOwnerScope.USER, actor=self.owner_a, owner_user=self.owner_a,
            media_type="image/jpeg",
        )
        # Direct SQL associating quarantined asset fails trigger check!
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute("UPDATE accounts_user SET profile_picture_asset_id=%s WHERE id=%s", [q_user.pk, self.owner_a.pk])

        # Create a READY sanitized asset owned by owner_a, try attaching to owner_b -> trigger blocks!
        p1, p2 = self._patch_runtime()
        with p1, p2:
            r = self._client(self.owner_a).post(self.acct_pic_url, {"file": self._upload_file(_make_jpeg_bytes())}, format="multipart")
            self.assertEqual(r.status_code, 200)
            a_asset_id = r.json()["asset_id"]
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute("UPDATE accounts_user SET profile_picture_asset_id=%s WHERE id=%s", [a_asset_id, self.owner_b.pk])
        # Attaching PROFILE_PICTURE asset as vendor logo -> trigger blocks!
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute("UPDATE vendors_vendor SET logo_asset_id=%s WHERE id=%s", [a_asset_id, self.vendor_a.pk])
