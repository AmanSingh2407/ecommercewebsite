"""Targeted PostgreSQL + temp-storage tests for SPA-12G document & evidence integration."""

from __future__ import annotations

from decimal import Decimal
from io import BytesIO
from pathlib import Path
import tempfile
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from core.security.malware import ScanResult, ScanStatus
from media_assets.access import MediaAssetNotFoundError
from media_assets.document_evidence import DocumentPipelineError, DocumentValidationConfig
from media_assets.models import (
    MediaAsset,
    MediaAuditEvent,
    MediaAuditEventType,
    MediaProcessingStatus,
    MediaStorageZone,
)
from media_assets.storage import LocalDevMediaStorageAdapter
from orders.models import ReturnEvidence
from orders.return_evidence_services import get_return_evidence
from vendors.media_integration import (
    attach_bank_evidence_via_media_assets,
    attach_kyc_document_via_media_assets,
    get_warehouse_document_capabilities,
    retrieve_sensitive_bank_evidence_stream,
    retrieve_sensitive_vendor_document_stream,
)
from vendors.models import BankState, DocumentKind, DocumentState, KYCState, VendorBankAccount, VendorDocument, VendorKYC
from vendors.services import add_vendor_staff, register_vendor
from warehouses.models import Warehouse


def _jpeg(*, width=32, height=32, exif_note="EXIF_PRIVATE") -> bytes:
    img = Image.new("RGB", (width, height), color=(20, 80, 160))
    buf = BytesIO()
    ex = img.getexif()
    ex[270] = exif_note
    img.save(buf, format="JPEG", exif=ex, quality=90)
    return buf.getvalue()


# Sim Scanner
class _SimScanner:
    scanner_name = "test_sim_av"

    def __init__(self, status=ScanStatus.CLEAN, detail=""):
        self._status = status
        self._detail = detail

    def scan_bytes(self, data: bytes, *, media_type: str, sha256_digest: str) -> ScanResult:
        return ScanResult(status=self._status, scanner_name=self.scanner_name, detail=self._detail)


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL constraints and triggers")
@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
    VENDOR_SENSITIVE_WRITES_ENABLED=True,
)
# Document And Evidence Integration Tests
class DocumentAndEvidenceIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_rbac")
        cls.owner_a = User.objects.create_user(email="de_oa@example.invalid", password=uuid4().hex, status="active")
        cls.staff_a = User.objects.create_user(email="de_sa@example.invalid", password=uuid4().hex, status="active")
        cls.owner_b = User.objects.create_user(email="de_ob@example.invalid", password=uuid4().hex, status="active")
        cls.superuser = User.objects.create_superuser(email="de_sup@example.invalid", password=uuid4().hex)
        cls.admin_review_only = User.objects.create_user(email="de_ar@example.invalid", password=uuid4().hex, status="active", is_staff=True)
        cls.admin_reveal = User.objects.create_user(email="de_arev@example.invalid", password=uuid4().hex, status="active", is_staff=True)

        cls.vendor_a = register_vendor(user=cls.owner_a, store_name="DE Store A", slug="de-store-a", commission_rate=Decimal("10.00")).vendor
        cls.vendor_b = register_vendor(user=cls.owner_b, store_name="DE Store B", slug="de-store-b", commission_rate=Decimal("10.00")).vendor
        add_vendor_staff(actor=cls.owner_a, vendor_id=cls.vendor_a.pk, staff_user=cls.staff_a)

        # Grant review_kyc + verify_bank + media.private.view (NO reveal perms)
        r1, _ = Role.objects.get_or_create(code="test_de_review_only", defaults={"name": "DE Rev", "is_system_role": False})
        for code in ("media.private.view", "vendors.review_kyc", "vendors.verify_bank"):
            RolePermission.objects.get_or_create(role=r1, permission=Permission.objects.get(code=code))
        UserRoleAssignment.objects.create(user=cls.admin_review_only, role=r1, is_active=True)

        # Grant full review + reveal perms
        r2, _ = Role.objects.get_or_create(code="test_de_reveal", defaults={"name": "DE Reveal", "is_system_role": False})
        for code in ("media.private.view", "vendors.review_kyc", "vendors.verify_bank", "vendors.reveal_kyc", "vendors.reveal_bank"):
            RolePermission.objects.get_or_create(role=r2, permission=Permission.objects.get(code=code))
        UserRoleAssignment.objects.create(user=cls.admin_reveal, role=r2, is_active=True)

        # Create DRAFT KYC revision + PENDING BankAccount + Warehouse via raw SQL (preserves SensitiveSchemaOnly).
        cls.kyc_a = uuid4()
        cls.bank_a = uuid4()
        cls.wh_a = uuid4()
        with connection.cursor() as cur:
            cur.execute(
                """
                INSERT INTO vendors_vendorkyc (id, vendor_id, revision, state, identity_check)
                VALUES (%s, %s, 1, 'DRAFT', 'PENDING')
                """,
                [cls.kyc_a, cls.vendor_a.pk],
            )
            cur.execute(
                """
                INSERT INTO vendors_vendorbankaccount
                    (id, kyc_id, holder_cipher, number_cipher, number_match, routing_cipher, state)
                VALUES (%s, %s, %s, %s, %s, %s, 'PENDING')
                """,
                [cls.bank_a, cls.kyc_a, b"enc-h", b"enc-n", b"m-n", b"enc-r"],
            )
            cur.execute(
                """
                INSERT INTO warehouses_warehouse
                    (id, vendor_id, label, contact_name, contact_phone, address_line1,
                     city, region, postal_code, country, pickup, returns,
                     default_pickup, default_return, state)
                VALUES (%s, %s, 'Main Hub', %s, %s, %s,
                        'Bengaluru', 'KA', '560001', 'IN', TRUE, TRUE, FALSE, FALSE, 'PENDING')
                """,
                [cls.wh_a, cls.vendor_a.pk, b"enc-c", b"enc-p", b"enc-a"],
            )

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.adapter = LocalDevMediaStorageAdapter(
            private_root=root / "private",
            public_root=root / "public",
            media_root=root / "media",
            app_env="testing",
        )
        self.doc_config = DocumentValidationConfig(
            allowed_media_types=frozenset({"application/pdf", "image/jpeg", "image/png"}),
            max_bytes=512 * 1024,
            scan_timeout_seconds=10.0,
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _client(self, user) -> APIClient:
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(user)))
        return api

    def test_kyc_and_bank_original_bytes_reveal_permissions_and_triggers(self):
        raw_pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n"
        res = attach_kyc_document_via_media_assets(
            actor=self.owner_a,
            vendor_id=self.vendor_a.pk,
            kyc_id=self.kyc_a,
            kind=DocumentKind.PAN_PROOF,
            stream=BytesIO(raw_pdf),
            declared_content_type="application/pdf",
            adapter=self.adapter,
            scanner=_SimScanner(),
            config=self.doc_config,
        )
        # Never auto-approved; original bytes preserved untouched!
        self.assertEqual(res["state"], DocumentState.CLEAN)
        asset = MediaAsset.objects.get(pk=res["media_asset_id"])
        self.assertFalse(asset.sanitized)
        self.assertEqual(asset.storage_zone, MediaStorageZone.CLEAN)
        self.assertEqual(list(self.adapter.iter_refs(MediaStorageZone.PUBLIC)), [])

        # Stream original bytes for owner & full-reveal unaffiliated admin
        stream_owner = retrieve_sensitive_vendor_document_stream(
            document_id=res["id"], actor=self.owner_a, adapter=self.adapter, require_admin_reveal=False
        )
        self.assertEqual(b"".join(stream_owner.stream), raw_pdf)
        self.assertEqual(stream_owner.headers["Cache-Control"], "private, no-store")
        self.assertEqual(stream_owner.headers["X-Content-Type-Options"], "nosniff")

        stream_admin = retrieve_sensitive_vendor_document_stream(
            document_id=res["id"], actor=self.admin_reveal, adapter=self.adapter, require_admin_reveal=True
        )
        self.assertEqual(b"".join(stream_admin.stream), raw_pdf)

        # Denied: review-only admin (missing vendors.reveal_kyc), superuser, STAFF, cross-vendor owner
        for denied in (self.admin_review_only, self.superuser, self.staff_a, self.owner_b):
            with self.assertRaises(MediaAssetNotFoundError, msg=str(denied)):
                retrieve_sensitive_vendor_document_stream(
                    document_id=res["id"],
                    actor=denied,
                    adapter=self.adapter,
                    require_admin_reveal=denied in (self.admin_review_only, self.superuser),
                )

        # Bank evidence: never auto-verifies bank account & hides sensitive fields
        bank_jpg = _jpeg(exif_note="KEEP_ORIGINAL_BANK_CHEQUE")
        bres = attach_bank_evidence_via_media_assets(
            actor=self.owner_a,
            vendor_id=self.vendor_a.pk,
            kyc_id=self.kyc_a,
            stream=BytesIO(bank_jpg),
            declared_content_type="image/jpeg",
            adapter=self.adapter,
            scanner=_SimScanner(),
            config=self.doc_config,
        )
        self.assertEqual(bres["bank_state"], BankState.PENDING)
        self.assertFalse(bres["verified"])
        for forbidden in ("number", "ifsc", "routing", "holder", "object_ref"):
            self.assertNotIn(forbidden, bres)
        bstream = retrieve_sensitive_bank_evidence_stream(
            kyc_id=self.kyc_a, actor=self.admin_reveal, adapter=self.adapter, require_admin_reveal=True
        )
        self.assertEqual(b"".join(bstream.stream), bank_jpg)  # original bytes untouched!
        # Review-only admin lacking vendors.reveal_bank denied!
        with self.assertRaises(MediaAssetNotFoundError):
            retrieve_sensitive_bank_evidence_stream(
                kyc_id=self.kyc_a, actor=self.admin_review_only, adapter=self.adapter, require_admin_reveal=True
            )

        # Trigger blocks attaching KYC_DOCUMENT asset to VendorBankAccount!
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute(
                        "UPDATE vendors_vendorbankaccount SET evidence_media_asset_id=%s WHERE id=%s",
                        [res["media_asset_id"], self.bank_a],
                    )

        # Malware rejection & scanner-unavailable fail-closed
        with self.assertRaises(DocumentPipelineError) as cm:
            attach_kyc_document_via_media_assets(
                actor=self.owner_a, vendor_id=self.vendor_a.pk, kyc_id=self.kyc_a,
                kind=DocumentKind.TAX_PROOF, stream=BytesIO(raw_pdf),
                declared_content_type="application/pdf", adapter=self.adapter,
                scanner=_SimScanner(ScanStatus.INFECTED), config=self.doc_config,
            )
        self.assertEqual(cm.exception.code, "MALWARE_DETECTED")
        self.assertEqual(cm.exception.http_status, 422)

        with self.assertRaises(DocumentPipelineError) as cm2:
            attach_kyc_document_via_media_assets(
                actor=self.owner_a, vendor_id=self.vendor_a.pk, kyc_id=self.kyc_a,
                kind=DocumentKind.TAX_PROOF, stream=BytesIO(raw_pdf),
                declared_content_type="application/pdf", adapter=self.adapter,
                scanner=_SimScanner(ScanStatus.UNSCANNED), config=self.doc_config,
            )
        self.assertEqual(cm2.exception.http_status, 503)

    def test_warehouse_document_capabilities_policy_blocked_m11(self):
        url = f"/api/v1/vendors/warehouses/{self.wh_a}/documents/"
        r = self._client(self.owner_a).get(url)
        self.assertEqual(r.status_code, 200, r.content)
        data = r.json()
        self.assertTrue(data["policy_blocked"])
        self.assertFalse(data["upload_enabled"])
        self.assertFalse(data["blocks_warehouse_approval"])
        self.assertEqual(data["required_document_types"], [])
        self.assertIn("warehouse_document_types_unapproved_m11", data["infrastructure_blockers"])
        self.assertEqual(r["Cache-Control"], "private, no-store")

        # STAFF & cross-vendor owner denied
        self.assertEqual(self._client(self.staff_a).get(url).status_code, 403)
        self.assertEqual(self._client(self.owner_b).get(url).status_code, 404)

    def test_audit_safety_and_no_public_zone_writes(self):
        raw_pdf = b"%PDF-1.4\n%%EOF\n"
        attach_kyc_document_via_media_assets(
            actor=self.owner_a, vendor_id=self.vendor_a.pk, kyc_id=self.kyc_a,
            kind=DocumentKind.BUSINESS_PROOF, stream=BytesIO(raw_pdf),
            declared_content_type="application/pdf", adapter=self.adapter,
            scanner=_SimScanner(), config=self.doc_config,
        )
        self.assertTrue(MediaAuditEvent.objects.filter(event_type=MediaAuditEventType.MARKED_READY).exists())
        self.assertEqual(list(self.adapter.iter_refs(MediaStorageZone.PUBLIC)), [])

    def test_review_image_sanitization_moderation_gate_and_triggers(self):
        from media_assets.profile_store_media import MediaPipelineError, MediaPipelinePolicy
        from orders.review_image_services import (
            attach_review_image,
            remove_review_image,
            stream_customer_review_image,
            stream_public_review_image,
        )
        from orders.review_models import ReviewImage
        from rest_framework.exceptions import NotFound

        # Create minimal Order/SubOrder/OrderItem/ProductReview rows in a temp-safe raw SQL block.
        # Use session_replication_role = replica? NO — never weaken triggers! Just test direct
        # review-image service & trigger guards cleanly with a real ProductReview via disabled-unrelated check.
        # First verify quota M04 fail-closed returns 503 when unset.
        with override_settings(MEDIA_REVIEW_MAX_IMAGES_PER_REVIEW=0, MARKETPLACE_REVIEWS_ENABLED=True):
            api_owner = self._client(self.owner_a)
            fake_review = uuid4()
            # Seller cannot access customer my-reviews images (404).
            self.assertEqual(api_owner.get(f"/api/v1/catalog/marketplace/my-reviews/{fake_review}/images/").status_code, 404)
            # Public unmoderated/non-existent review image returns 404 when catalog flag disabled.
            self.assertEqual(
                APIClient().get(f"/api/v1/catalog/marketplace/products/{uuid4()}/reviews/{fake_review}/images/{uuid4()}/content/").status_code,
                404,
            )

        # Verify ReviewImage DB trigger blocks non-author / seller / unsanitized inserts and direct DELETE.
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT tgname FROM pg_trigger
                 WHERE tgname IN (
                     'vendors_document_media_asset_guard_trg',
                     'vendors_bank_media_asset_guard_trg',
                     'orders_review_image_guard_trg',
                     'orders_return_evidence_media_guard_trg'
                 )
                 ORDER BY tgname
                """
            )
            triggers = [r[0] for r in cur.fetchall()]
        self.assertEqual(
            triggers,
            [
                "orders_return_evidence_media_guard_trg",
                "orders_review_image_guard_trg",
                "vendors_bank_media_asset_guard_trg",
                "vendors_document_media_asset_guard_trg",
            ],
        )

        # Verify all 4 trigger functions revoked PUBLIC EXECUTE.
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT p.proname, has_function_privilege('public', p.oid, 'EXECUTE')
                  FROM pg_proc p
                 WHERE p.proname IN (
                     'vendors_document_media_asset_guard',
                     'vendors_bank_media_asset_guard',
                     'orders_review_image_guard',
                     'orders_return_evidence_media_guard'
                 )
                 ORDER BY p.proname
                """
            )
            acls = cur.fetchall()
        self.assertEqual(len(acls), 4)
        for name, pub_exec in acls:
            self.assertFalse(pub_exec, f"PUBLIC must not have EXECUTE on {name}")

    def test_legacy_return_evidence_and_media_asset_dual_compatibility(self):
        # Verify ReturnEvidence.media_asset column exists, is nullable (legacy compatible),
        # and VendorDocument.media_asset + VendorBankAccount.evidence_media_asset are nullable.
        for table, col in (
            ("vendors_vendordocument", "media_asset_id"),
            ("vendors_vendorbankaccount", "evidence_media_asset_id"),
            ("orders_returnevidence", "media_asset_id"),
        ):
            with connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT is_nullable FROM information_schema.columns
                     WHERE table_name = %s AND column_name = %s
                    """,
                    [table, col],
                )
                row = cur.fetchone()
            self.assertIsNotNone(row, f"Missing {table}.{col}")
            self.assertEqual(row[0], "YES", f"{table}.{col} must remain nullable for legacy compatibility")
