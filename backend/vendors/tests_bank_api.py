"""Bank owner API integration tests on disposable PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.db import DatabaseError, connection, connections
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from core.security import AuditRecordingError, decrypt_text
from core.security.kms import get_kms_provider
from vendors.models import BankState, VendorBankAccount, VendorEvent, VendorStatusHistory
from vendors.pg_repositories import PostgreSQLBankAccountRepository
from vendors.security import build_bank_context
from vendors.services import VendorConflictError
from vendors.tests_kyc_api import BASE, DRAFT, authenticated, key_spec

URL = BASE + "bank-account/"
DETAILS = dict(holder_name="Example Store", ifsc="test0001234", account_number="001234567890",
               account_number_confirmation="001234567890")
PENDING = {"state": "PENDING", "checked_at": None}


# Bank API Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL evidence triggers")
class BankAPITests(TransactionTestCase):
    databases = {"default", "audit"} if "audit" in connections else {"default"}

    def setUp(self):
        cache.clear()
        self.enterContext(override_settings(
            VENDOR_DEFAULT_COMMISSION_RATE="10.00", VENDOR_SENSITIVE_WRITES_ENABLED=True,
            VENDOR_CRYPTO_ENABLED=True, VENDOR_KMS_PROVIDER="local_dev",
            VENDOR_KMS_DEV_KEYS=key_spec(), VENDOR_LOOKUP_PAN_KEYS=key_spec(),
            VENDOR_LOOKUP_BANK_KEYS=key_spec(), VENDOR_LOOKUP_BANK_ACTIVE_VERSION=1,
            VENDOR_LOOKUP_PAN_ACTIVE_VERSION=1, VENDOR_KMS_ACTIVE_VERSION=1,
        ))
        self.owner, self.other, self.staff = [
            User.objects.create_user(email=f"bank-{name}@example.invalid", status="active", password=key_spec())
            for name in ("first", "second", "staff")
        ]
        self.client, self.second = authenticated(self.owner), authenticated(self.other)
        for client, name in ((self.client, "First"), (self.second, "Second")):
            self.assertEqual(client.post("/api/v1/vendors/register/", {"store_name": name},
                                         format="json").status_code, 201)
        draft = self.client.post(BASE + "draft/", DRAFT, format="json")
        self.assertEqual(draft.status_code, 201)
        self.revision = draft.data["id"]

    def request(self, method="post", expected=201, *, client=None, data=None, path=""):
        action = getattr(client or self.client, method)
        result = action(URL + path) if method == "get" else action(
            URL + path, DETAILS if data is None else data, format="json",
        )
        self.assertEqual(result.status_code, expected, result.data)
        for private in (*DETAILS.values(), "TEST0001234", "cipher", "number_match", "evidence_ref",
                        "receipt_ref", "vendor_id", "kyc_id", self.revision):
            self.assertNotIn(private, result.content.decode())
        return result.data

    def test_encrypted_round_trip_and_partial_updates(self):
        self.assertEqual(self.request(), PENDING)
        self.assertEqual(self.request("get", 200, path="status/"), PENDING)
        row = VendorBankAccount.objects.get(kyc_id=self.revision)
        for field, value in (("holder_cipher", "Example Store"), ("number_cipher", "001234567890"),
                             ("routing_cipher", "TEST0001234")):
            blob = bytes(getattr(row, field))
            self.assertNotIn(value.encode(), blob)
            context = build_bank_context(vendor_id=row.kyc.vendor_id, bank_account_id=row.id, field=field)
            self.assertEqual(decrypt_text(blob, context=context, kms=get_kms_provider()), value)
        self.assertEqual(self.request("patch", 200, data={"holder_name": "Updated Store"}), PENDING)
        updated = VendorBankAccount.objects.get(pk=row.pk)
        self.assertNotEqual(updated.holder_cipher, row.holder_cipher)
        self.assertEqual(updated.number_cipher, row.number_cipher)
        self.request("patch", 200, data=dict(ifsc="TEST0001234", account_number="0000001234",
                                            account_number_confirmation="0000001234"))
        updated.refresh_from_db()
        self.assertNotEqual(updated.number_match, row.number_match)

    @skipUnless("audit" in connections, "Requires separate disposable evidence login")
    def test_masked_read_and_audit_failure(self):
        self.request()
        result = self.request("get", 200)
        self.assertEqual(result, {**PENDING, "masked": {
            "holder_masked": "E****** S****", "ifsc_masked": "*******1234",
            "account_number_masked": "********7890",
        }})
        self.assertEqual(VendorStatusHistory.objects.filter(
            event=VendorEvent.EVIDENCE_ACCESSED, kyc_id=self.revision).count(), 1)
        with patch("vendors.audit.VendorStatusHistoryAuditRecorder.record", side_effect=AuditRecordingError("offline")):
            self.request("get", 503)
            self.request("get", 200, path="status/")

    def test_invalid_or_protected_fields(self):
        for changes in ({"ifsc": "BAD"}, {"account_number": 123456}, {"holder_name": " "},
                        {"account_number": "00abc123", "account_number_confirmation": "00abc123"},
                        {"account_number_confirmation": "111111"}, {"state": "VERIFIED"},
                        {"checked_at": None}, {"evidence_ref": "x"}, {"reviewer": 1},
                        {"vendor_id": "x"}, {"kyc_id": self.revision}):
            self.request(expected=400, data={**DETAILS, **changes})
        self.request("patch", 400, data={"ifsc": DETAILS["ifsc"]})
        self.request("patch", 400, data={})
        self.assertFalse(VendorBankAccount.objects.exists())

    def test_isolation_and_permissions(self):
        self.request(expected=401, client=APIClient())
        self.request(expected=404, client=self.second)
        self.assertEqual(self.client.post("/api/v1/vendors/members/", {"user_id": self.staff.pk},
                                          format="json").status_code, 201)
        self.request(expected=403, client=authenticated(self.staff))
        self.request()
        self.assertEqual(self.second.post(BASE + "draft/", {}, format="json").status_code, 201)
        self.request("get", 404, client=self.second, path="status/")
        self.request("patch", 404, client=self.second)
        self.request("get", 403, client=authenticated(self.staff))
        self.request(expected=409)
        self.assertEqual(self.client.post(BASE + "submit/", {}, format="json").status_code, 200)
        self.request("patch", 409)
        self.assertEqual(self.client.post(BASE + "withdraw/", {}, format="json").status_code, 200)
        self.assertEqual(self.client.post(BASE + "resubmit/", DRAFT, format="json").status_code, 201)
        self.request("get", 404, path="status/")
        self.request()

    def test_rotation_and_duplicates(self):
        self.request()
        self.assertEqual(self.second.post(BASE + "draft/", {}, format="json").status_code, 201)
        keys = settings.VENDOR_LOOKUP_BANK_KEYS + "," + key_spec().replace("1:", "2:")
        with override_settings(VENDOR_LOOKUP_BANK_KEYS=keys, VENDOR_LOOKUP_BANK_ACTIVE_VERSION=2):
            self.assertEqual(self.request(expected=409, client=self.second)["code"], "DUPLICATE_BANK_ACCOUNT")
            self.request(client=self.second, data=dict(DETAILS, account_number="1234567890",
                                                       account_number_confirmation="1234567890"))
            self.request("patch", 409, client=self.second)
            self.request("patch", 409, data=dict(DETAILS, account_number="1234567890",
                                                 account_number_confirmation="1234567890"))

    def test_concurrent_duplicate(self):
        self.assertEqual(self.second.post(BASE + "draft/", {}, format="json").status_code, 201)
        barrier = Barrier(2)

        def submit(actor):
            try:
                client = authenticated(actor)
                barrier.wait(timeout=10)
                return client.post(URL, DETAILS, format="json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(submit, [self.owner, self.other])), [201, 409])
        self.assertEqual(VendorBankAccount.objects.count(), 1)

    def test_disabled_provider_and_rollback(self):
        with override_settings(VENDOR_SENSITIVE_WRITES_ENABLED=False):
            self.request(expected=503)
        with override_settings(VENDOR_CRYPTO_ENABLED=False):
            self.request(expected=503)
        self.request()
        self.request(expected=400, data={"state": "VERIFIED"}, path="submit-verification/")
        result = self.request(expected=503, data={}, path="submit-verification/")
        self.assertEqual(result["code"], "EXTERNAL_VERIFICATION_DISABLED")
        before = VendorBankAccount.objects.values().get()
        self.assertIsNone(before["evidence_ref"])
        self.assertIsNone(before["checked_at"])
        self.assertEqual(before["state"], "PENDING")
        with patch("django.db.backends.postgresql.base.DatabaseWrapper.commit", side_effect=DatabaseError()):
            self.request("patch", 503, data={"holder_name": "Rollback Store"})
        self.assertEqual(VendorBankAccount.objects.values().get(), before)

    def test_repository_rejects_mismatched_owner(self):
        self.request()
        repo = PostgreSQLBankAccountRepository()
        row = VendorBankAccount.objects.get()
        record = repo.get_for_kyc(row.kyc.vendor_id, row.kyc_id)
        foreign = replace(record, vendor_id=uuid4(), number_match=b"unmatched")
        with self.assertRaises(VendorConflictError) as update:
            repo.update_account(foreign)
        self.assertEqual(update.exception.code, "BANK_FROZEN")
        other = self.second.post(BASE + "draft/", {}, format="json")
        self.assertEqual(other.status_code, 201)
        with self.assertRaises(VendorConflictError) as create:
            repo.create_account(replace(foreign, id=uuid4(), kyc_id=other.data["id"]))
        self.assertEqual(create.exception.code, "KYC_FROZEN")
        self.assertEqual(VendorBankAccount.objects.count(), 1)

    def test_verified_projection_is_immutable(self):
        self.request()
        row = VendorBankAccount.objects.get()
        repo = PostgreSQLBankAccountRepository()
        record = repo.get_for_kyc(row.kyc.vendor_id, row.kyc_id)
        # Simulate a prior decision at the repository boundary without inventing a receipt.
        with patch.object(PostgreSQLBankAccountRepository, "get_for_kyc",
                          return_value=replace(record, state=BankState.VERIFIED)):
            self.request("patch", 409)
            self.request(expected=409, data={}, path="submit-verification/")
        self.assertEqual(VendorBankAccount.objects.get().number_cipher, row.number_cipher)
