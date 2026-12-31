"""Owner JWT integration tests for disposable PostgreSQL databases."""

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, connection, connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from core.security import AuditRecordingError, FileValidationPolicy, ScanStatus
from vendors.models import DocumentState, VendorEvent, VendorMembership, VendorStatusHistory
from vendors.pg_repositories import PostgreSQLDocumentRepository
from vendors.tests_kyc_docs_bank import _minimal_pdf, _StubScanner

BASE = "/api/v1/vendors/kyc/"
DRAFT = dict(legal_name="Synthetic Store", constitution="Company", pan="ABCDE1234F",
             tax_path="GSTIN", tax_identifier="27ABCDE1234F1Z5")


def key_spec() -> str:
    return "1:" + b64encode(token_bytes(32)).decode()


def authenticated(user: User) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


# Owner KYC Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity triggers")
class OwnerKYCTests(TransactionTestCase):
    databases = {"default", "audit"} if "audit" in connections else {"default"}

    def setUp(self):
        cache.clear()
        self.directory = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(
            VENDOR_DEFAULT_COMMISSION_RATE="10.00", VENDOR_SENSITIVE_WRITES_ENABLED=True,
            VENDOR_CRYPTO_ENABLED=True, VENDOR_KMS_PROVIDER="local_dev",
            VENDOR_KMS_DEV_KEYS=key_spec(), VENDOR_LOOKUP_PAN_KEYS=key_spec(),
            VENDOR_LOOKUP_BANK_KEYS=key_spec(), PRIVATE_STORAGE_BACKEND="local_dev",
            PRIVATE_STORAGE_ROOT=self.directory,
        ))
        self.owner, self.other, self.staff = [
            User.objects.create_user(email=f"{name}@example.invalid", status="active", password=key_spec())
            for name in ("owner", "other", "staff")
        ]
        self.client = authenticated(self.owner)
        self.second = authenticated(self.other)
        for client, name in [(self.client, "First"), (self.second, "Second")]:
            response = client.post("/api/v1/vendors/register/", {"store_name": name}, format="json")
            self.assertEqual(response.status_code, 201, response.data)

    def post(self, path, payload=None, expected=201, client=None):
        response = (client or self.client).post(BASE + path + "/", payload or {}, format="json")
        self.assertEqual(response.status_code, expected, response.data)
        for value in (DRAFT["pan"], DRAFT["tax_identifier"], DRAFT["legal_name"], "cipher", "pan_match"):
            self.assertNotIn(value, response.content.decode())
        return response.data

    def test_workflow(self):
        first = self.post("draft", DRAFT)
        self.post("draft", DRAFT, 409, self.second)
        self.assertEqual(self.second.get(BASE + "status/").status_code, 404)
        self.assertEqual(self.second.get(BASE + "history/").data, [])
        edit = self.client.patch(BASE + "draft/", {"trade_name": "New"}, format="json")
        self.assertEqual(edit.status_code, 200, edit.data)
        self.post("submit", expected=200)
        self.assertEqual(self.client.get(BASE + "status/").data["state"], "SUBMITTED")
        self.assertEqual(self.client.patch(BASE + "draft/", {"pan": "ABCDE1234G"}, format="json").status_code, 409)
        self.post("withdraw", expected=200)
        second = self.post("resubmit", dict(DRAFT, tax_path="ENROLMENT", tax_identifier="EN123456"))
        self.assertNotEqual(first["id"], second["id"])
        rows = self.client.get(BASE + "history/").data
        self.assertEqual([(r["revision"], r["state"]) for r in rows], [(2, "DRAFT"), (1, "WITHDRAWN")])

    def test_access_and_validation(self):
        self.assertEqual(APIClient().get(BASE + "history/").status_code, 401)
        self.assertEqual(self.client.post("/api/v1/vendors/members/", {"user_id": self.staff.pk},
                                          format="json").status_code, 201)
        self.post("draft", DRAFT, 403, authenticated(self.staff))
        for fields in ({"pan": "bad"}, {"tax_path": "GSTIN", "tax_identifier": "bad"},
                       {"tax_path": "EXEMPT", "tax_identifier": "bad"}, {"vendor_id": "other"},
                       {"pan_match": "bad"}, {"state": "APPROVED"}):
            self.post("draft", fields, 400)
        with override_settings(VENDOR_SENSITIVE_WRITES_ENABLED=False):
            self.post("draft", DRAFT, 503)
        with override_settings(VENDOR_CRYPTO_ENABLED=False):
            self.post("draft", DRAFT, 503)
        self.post("draft", {"tax_path": "EXEMPT"})
        self.post("submit", {"vendor_id": "other"}, 400)
        self.post("submit", expected=400)
        self.post("resubmit", DRAFT, 409)
        self.assertEqual(authenticated(self.staff).get(BASE + "current/").status_code, 403)

    @skipUnless("audit" in connections, "Requires independent disposable audit alias")
    def test_mask_and_durable_audit(self):
        self.post("draft", DRAFT)
        result = self.client.get(BASE + "current/")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertTrue(result.data["masked"]["pan_masked"])
        for key in ("pan", "tax_identifier", "legal_name"):
            self.assertNotIn(DRAFT[key], result.content.decode())
        self.assertTrue(VendorStatusHistory.objects.filter(event=VendorEvent.EVIDENCE_ACCESSED).exists())
        with patch("vendors.audit.VendorStatusHistoryAuditRecorder.record", side_effect=AuditRecordingError("offline")):
            self.assertEqual(self.client.get(BASE + "current/").status_code, 503)

    def test_concurrent_submission(self):
        self.post("draft", DRAFT)
        barrier = Barrier(2)

        def submit(_):
            try:
                client = authenticated(self.owner)
                barrier.wait(timeout=10)
                return client.post(BASE + "submit/", {}, format="json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(submit, range(2))), [200, 409])


    def upload(self, expected, *, path="documents/", name="proof.pdf", data=None, mime="application/pdf"):
        fields = {"file": SimpleUploadedFile(name, data or _minimal_pdf(), content_type=mime)}
        if path == "documents/":
            fields["kind"] = "PAN_PROOF"
        result = self.client.post(BASE + path, fields, format="multipart")
        self.assertEqual(result.status_code, expected, result.data)
        for forbidden in ("object_ref", "digest", "url", "proof.pdf"):
            self.assertNotIn(forbidden, result.content.decode())
        return result.data

    def files(self):
        return {f for f in Path(self.directory).rglob("*") if f.is_file()}

    def test_upload_failure_cleanup(self):
        self.post("draft", DRAFT)
        self.upload(400, name="proof.jpg")
        self.upload(400, data=b"wrong signature")
        self.upload(400, mime="image/jpeg")
        self.upload(400, data=b"x" * (FileValidationPolicy().max_bytes + 1))
        self.upload(503)  # Disabled scanner returns UNSCANNED.
        with patch("vendors.owner_services.get_malware_scanner", return_value=_StubScanner(ScanStatus.INFECTED)):
            self.upload(400)
        with patch("vendors.owner_services.get_malware_scanner", return_value=_StubScanner(ScanStatus.CLEAN)):
            with patch.object(PostgreSQLDocumentRepository, "create_document", side_effect=DatabaseError()):
                self.upload(503)
            with patch("core.security.private_storage.LocalPrivateStorageBackend.promote_to_clean",
                       side_effect=OSError()):
                self.upload(503)
            with patch("django.db.backends.postgresql.base.DatabaseWrapper.commit", side_effect=DatabaseError()):
                self.upload(503)
        self.assertEqual(self.files(), set())
        self.assertEqual(self.client.get(BASE + "documents/").data, [])

    @patch("vendors.owner_services.get_malware_scanner", return_value=_StubScanner(ScanStatus.CLEAN))
    def test_document_replacement(self, scanner):
        revision = self.post("draft", DRAFT)
        self.post("draft", {}, client=self.second)
        item = self.upload(201)
        detail = f"documents/{item['id']}/"
        self.assertEqual(self.client.get(BASE + detail).data, item)
        self.assertEqual(self.second.get(BASE + detail).status_code, 404)
        self.assertEqual(self.second.get(BASE + "documents/").data, [])
        self.assertEqual(self.second.post(BASE + detail + "replace/", {
            "file": SimpleUploadedFile("proof.pdf", _minimal_pdf(), content_type="application/pdf"),
        }, format="multipart").status_code, 404)
        repo = PostgreSQLDocumentRepository()
        vendor_id = VendorMembership.objects.get(user=self.owner).vendor_id

        def review(row, state):
            record = repo.get_document(vendor_id, revision["id"], row["id"])
            repo.update_review(record=record, new_state=state, reviewed_by_id=self.other.pk,
                               reviewed_at=timezone.now(), operation_id=uuid4(),
                               rejection_reason="Blurred" if state == DocumentState.REJECTED else None)

        review(item, DocumentState.REJECTED)
        original = self.files()
        with patch.object(PostgreSQLDocumentRepository, "create_document", side_effect=DatabaseError()):
            self.upload(503, path=detail + "replace/")
        self.assertEqual(self.files(), original)
        self.assertEqual(self.client.get(BASE + detail).data["state"], "REJECTED")
        replacement = self.upload(201, path=detail + "replace/")
        self.assertNotEqual(item["id"], replacement["id"])
        self.assertEqual(self.client.get(BASE + detail).status_code, 404)
        review(replacement, DocumentState.VERIFIED)
        self.upload(409, path=f"documents/{replacement['id']}/replace/")
