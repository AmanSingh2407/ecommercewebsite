"""Admin JWT integration tests. Provider outcomes are synthetic database fixtures."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from secrets import token_hex
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, connections, DatabaseError
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from core.security import AuditRecordingError
from vendors import tests_bank_api as bank
from vendors.admin_urls import urlpatterns
from vendors.kyc_services import REQUIRED_DOCUMENT_KINDS
from vendors.models import (Vendor, VendorDocument, VendorMembership, VendorStatusHistory,
                            SellerAgreement, SellerAgreementAcceptance)
from vendors.tests_kyc_api import authenticated
from vendors.tests_postgres import execute, insert
from vendors.tests_rbac_audit import _grant_permission
from warehouses.tests_api import BASE, SITE

ROOT = "/api/v1/admin/vendors/"
REASON = {"reason_code": "POLICY_REVIEW"}


# Admin Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL")
class AdminTests(TransactionTestCase):
    databases = bank.BankAPITests.databases

    def setUp(self):
        bank.BankAPITests.setUp(self)
        self.vendor = Vendor.objects.get(store_name="First")
        self.url = ROOT + str(self.vendor.pk) + "/"
        self.kyc = "kyc/" + self.revision + "/"
        self.admin = authenticated(self.staff)
        self.assertEqual(self.client.post(bank.URL, bank.DETAILS, format="json").status_code, 201)
        codes = set()
        for route in urlpatterns:
            view = route.callback
            method = next(iter(view.actions.values()))
            codes.update(getattr(view.cls, method).required_codes)
        for code in codes:
            _grant_permission(self.staff, code)

    def call(self, path, body=None, expected=200):
        url = self.url + path
        response = self.admin.get(url) if body is None else self.admin.post(url, body, format="json")
        self.assertEqual(response.status_code, expected, (path, response.data))
        for key in ("cipher", "digest", "object_ref", "receipt_ref", "evidence_ref",
                    "courier_location_ref", bank.DETAILS["account_number"], SITE["contact_phone"]):
            self.assertNotIn(key, response.content.decode())
        return response.data

    def doc(self, kind="PAN_PROOF", state="CLEAN"):
        pk = insert(VendorDocument, kyc_id=self.revision, kind=kind, object_ref=str(uuid4()),
                    digest=token_hex(32), media_type="application/pdf", byte_size=100, state=state)
        return f"documents/{pk}/"

    def site(self):
        response = self.client.post(BASE, SITE, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return "warehouses/" + response.data["id"] + "/"

    def submit(self):
        execute("UPDATE vendors_vendorkyc SET state='SUBMITTED', submitted_at=now() WHERE id=%s",
                [self.revision])
        self.call(self.kyc + "start-review/", {})

    def test_permissions(self):
        customer = bank.User.objects.create_user(
            email="customer@example.invalid", status="active", password=token_hex(24),
        )
        self.assertEqual(authenticated(customer).get(ROOT).status_code, 403)
        self.assertEqual(APIClient().get(ROOT).status_code, 401)
        self.assertEqual(self.client.get(ROOT).status_code, 403)
        self.other.is_staff = True
        self.other.save(update_fields=["is_staff"])
        self.assertEqual(self.second.get(ROOT).status_code, 403)
        _grant_permission(self.other, "vendors.view")
        self.assertEqual(self.second.get(self.url + "members/").status_code, 403)
        _grant_permission(self.owner, "vendors.activate")
        self.assertEqual(self.client.post(self.url + "activate/", {}, format="json").status_code, 403)

    def test_conflicted_reviewer_reads(self):
        for code in ("vendors.review_kyc", "vendors.verify_document", "vendors.verify_bank", "warehouses.approve"):
            _grant_permission(self.owner, code)
        for path in ("kyc/history/", "documents/", "bank-account/status/", "warehouses/"):
            self.assertEqual(self.client.get(self.url + path).status_code, 403, path)

    def test_directory_boundaries(self):
        for query in ("ordering=slug&ordering=status", "page_size=101", "page=0",
                      "registered_from=2025-01-01&registered_to=2024-01-01"):
            self.assertEqual(self.admin.get(ROOT + "?" + query).status_code, 400)
        for query in ({"search": "%"}, {"registered_to": "2000-01-01"}):
            self.assertEqual(self.admin.get(ROOT, query).data["count"], 0)
        first = self.admin.get(ROOT, {"page_size": 1, "ordering": "slug"}).data
        self.assertEqual(first["count"], 2)
        self.assertIsNotNone(first["next"])
        self.assertEqual(first["results"][0]["slug"], self.vendor.slug)

    def test_directory(self):
        result = self.admin.get(ROOT, {"search": "fir", "kyc_status": "DRAFT", "status": "PENDING",
                                      "ordering": "slug", "registered_from": "2000-01-01", "page_size": 1})
        self.assertEqual(result.data["count"], 1)
        self.assertEqual(self.admin.get(ROOT, {"ordering": "password"}).status_code, 400)
        for path in ("", "members/", "eligibility/", "onboarding-progress/", "history/", "kyc/history/"):
            self.call(path)

    def test_masks_and_provider(self):
        self.call("bank-account/status/")
        self.call("bank-account/reject/", REASON, 503)
        self.assertEqual(self.call("bank-account/status/"), bank.PENDING)
        self.call("bank-account/reject/", dict(REASON, receipt_ref="invalid"), 400)
        if "audit" in connections:
            self.call("bank-account/")
            self.call("kyc/")
        with patch("vendors.admin_services._audit_recorder", side_effect=AuditRecordingError("failure")):
            self.call(self.doc(), expected=503)

    def test_documents(self):
        path = self.doc()
        self.call("documents/")
        if "audit" in connections:
            self.call(path)
        self.call(path + "verify/", {"reviewed_by": 1}, 400)
        self.assertEqual(self.call(path + "verify/", {})["reviewed_by_id"], self.staff.pk)
        unsafe = self.doc("BUSINESS_PROOF", "QUARANTINED")
        self.call(unsafe + "verify/", {}, 409)
        self.call(unsafe + "reject/", {}, 400)
        self.call(unsafe + "reject/", {"rejection_reason": "Unreadable"})
        self.url = ROOT + str(Vendor.objects.get(store_name="Second").pk) + "/"
        self.call(path + "verify/", {}, 404)

    def test_review(self):
        self.call(self.kyc + "approve/", {}, 409)
        self.submit()
        self.call(self.kyc + "approve/", {}, 400)
        self.call(self.kyc + "reject/", {}, 400)
        self.call(self.kyc + "reject/", REASON)

    def test_changes(self):
        self.submit()
        self.call(self.kyc + "request-changes/", {}, 400)
        self.call(self.kyc + "request-changes/", REASON)

    def test_sites(self):
        first, second = self.site(), self.site()
        self.call("warehouses/")
        if "audit" in connections:
            self.call(first)
        self.call(first + "activate/", {})
        error = self.call(second + "activate/", {}, 409)
        self.assertEqual(error["detail"], "Duplicate warehouse name.")
        self.call(second + "reject/", {}, 400)
        self.call(second + "reject/", REASON)
        self.assertTrue(VendorStatusHistory.objects.filter(subject_id=second.split("/")[1]).exists())
        for kind in ("pickup", "return"):
            url = BASE + first.split("/")[1] + f"/set-default-{kind}/"
            self.assertEqual(self.client.post(url, {}, format="json").status_code, 200)
        row = self.call(first + "deactivate/", {})
        self.assertFalse(row["default_pickup"] or row["default_return"])

    def eligible(self):
        docs = [self.doc(kind) for kind in REQUIRED_DOCUMENT_KINDS]
        self.submit()
        for path in docs:
            self.call(path + "verify/", {})
        execute("UPDATE vendors_vendorkyc SET identity_check='PASS' WHERE id=%s", [self.revision])
        execute("""UPDATE vendors_vendorbankaccount SET state='VERIFIED', checked_at=now(),
                   evidence_ref='synthetic-fixture' WHERE kyc_id=%s""", [self.revision])
        self.call(self.kyc + "approve/", {"valid_until": (timezone.now()+timedelta(days=1)).isoformat()})
        self.assertEqual(self.call("")["status"], "PENDING")
        terms = insert(SellerAgreement, effective_at=timezone.now()-timedelta(days=1),
                       version="fixture", object_ref="demo", digest="b"*64)
        insert(SellerAgreementAcceptance, agreement_id=terms,
               membership_id=VendorMembership.objects.get(vendor=self.vendor).pk)
        self.call(self.site() + "activate/", {})

    def test_activation(self):
        self.call("activate/", {}, 400)
        self.eligible()
        barrier = Barrier(2)

        def activate():
            try:
                client = authenticated(self.staff)
                barrier.wait(timeout=10)
                return client.post(self.url + "activate/", {}, format="json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(lambda _: activate(), range(2))), [200, 409])
        self.assertEqual(VendorStatusHistory.objects.filter(vendor=self.vendor, event="ACTIVATED").count(), 1)
        self.call("suspend/", {}, 400)
        self.call("suspend/", REASON)
        self.call("reactivate/", REASON)

    def test_expiry(self):
        self.eligible()
        with patch("vendors.activation_services.timezone.now", return_value=timezone.now()+timedelta(days=2)):
            self.call("activate/", {}, 400)

    def test_rollback(self):
        with override_settings(VENDOR_SENSITIVE_WRITES_ENABLED=False):
            self.call("suspend/", REASON, 503)
        with patch("vendors.activation_services._append_history_sql", side_effect=DatabaseError()):
            self.call("suspend/", REASON, 503)
        self.assertEqual(self.call("")["status"], "PENDING")

    def test_conflicts_and_scoping(self):
        for code in ("vendors.review_kyc", "vendors.verify_document", "warehouses.approve"):
            _grant_permission(self.owner, code)
        for path in (self.kyc + "start-review/", self.doc() + "verify/", self.site() + "activate/"):
            self.assertEqual(self.client.post(self.url + path, {}, format="json").status_code, 403)
        site = self.site()
        self.url = ROOT + str(Vendor.objects.get(store_name="Second").pk) + "/"
        self.call(site + "activate/", {}, 404)
        self.call(self.kyc + "start-review/", {}, 404)

    def test_superuser_and_granular_denial(self):
        _grant_permission(self.other, "vendors.review_kyc")
        url = self.url + self.doc() + "verify/"
        self.assertEqual(self.second.post(url, {}, format="json").status_code, 403)
        self.staff.is_superuser = True
        self.staff.save(update_fields=["is_superuser"])
        self.assertEqual(self.admin.get(ROOT).status_code, 403)

    def test_audit_and_freeze(self):
        path = self.doc()
        if "audit" in connections:
            self.call(path)
            self.assertTrue(VendorStatusHistory.objects.filter(
                event="EVIDENCE_ACCESSED", subject_id=path.split("/")[1], actor=self.staff).exists())
        self.submit()
        self.call(self.kyc + "reject/", REASON)
        self.call(path + "verify/", {}, 409)
