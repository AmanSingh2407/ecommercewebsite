"""Focused MV-1F.2 tests for KYC, Document, and Bank Account services.

Uses synthetic data and test-only in-memory repositories to verify full
workflow logic WITHOUT removing or bypassing ``SensitiveSchemaOnly``.
Default ``Locked*Repository`` enforcement is verified explicitly.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
import tempfile
from unittest import skipUnless
from uuid import UUID, uuid4

from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from accounts.models import User
from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from core.security import (
    AuditRecordingError,
    BlindIndexService,
    DisabledEvidenceAuditRecorder,
    DisabledMalwareScanner,
    EncryptionError,
    FileValidationError,
    InMemoryEvidenceAuditRecorder,
    InMemoryTestKeyProvider,
    IndexPurpose,
    LocalPrivateStorageBackend,
    LookupKeyRing,
    MalwareScanError,
    MalwareScanner,
    MatchingError,
    ScanResult,
    ScanStatus,
    StorageZone,
    generate_ephemeral_test_key,
)
from vendors.bank_services import (
    BankAccountRecordView,
    BankAccountRepository,
    PERM_VERIFY_BANK,
    add_bank_account,
    approve_bank_account,
    get_masked_bank_account,
    reject_bank_account,
    submit_bank_account_verification,
    update_bank_account,
)
from vendors.document_services import (
    DocumentRecordView,
    DocumentRepository,
    get_vendor_documents,
    reject_vendor_document,
    replace_vendor_document,
    upload_vendor_document,
    verify_vendor_document,
)
from vendors.kyc_services import (
    KYCRecordView,
    KYCRepository,
    PERM_REVIEW_KYC,
    REQUIRED_DOCUMENT_KINDS,
    SensitiveWritesDisabledError,
    approve_kyc,
    create_kyc_draft,
    get_kyc_status,
    get_vendor_kyc,
    reject_kyc,
    request_kyc_changes,
    resubmit_kyc,
    start_kyc_review,
    submit_kyc,
    update_kyc_draft,
    withdraw_kyc,
)
from vendors.models import (
    BankState,
    DocumentKind,
    DocumentState,
    IdentityCheck,
    KYCState,
    OPEN_STATES,
    VendorBankAccount,
    VendorDocument,
    VendorKYC,
    VendorStatus,
)
from vendors.services import (
    VendorConflictError,
    VendorPermissionError,
    VendorServiceError,
    VendorValidationError,
    add_vendor_staff,
    register_vendor,
)


def _minimal_pdf() -> bytes:
    return (
        b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] >>\nendobj\n"
        b"xref\n0 4\n0000000000 65535 f \ntrailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n0\n%%EOF\n"
    )


# Stub Scanner
class _StubScanner(MalwareScanner):
    scanner_name = "test_stub"

    def __init__(self, status: ScanStatus):
        self._status = status

    def scan_bytes(self, data: bytes, *, media_type: str, sha256_digest: str) -> ScanResult:
        return ScanResult(status=self._status, scanner_name=self.scanner_name, scanner_version="1.0")


# In Memory KYC Repo
class _InMemoryKYCRepo(KYCRepository):
    def __init__(self):
        self.rows: dict[UUID, KYCRecordView] = {}

    def get_open_revision(self, vendor_id: UUID):
        for r in self.rows.values():
            if r.vendor_id == vendor_id and r.state in OPEN_STATES:
                return r
        return None

    def get_revision(self, vendor_id: UUID, kyc_id: UUID):
        r = self.rows.get(kyc_id)
        return r if r and r.vendor_id == vendor_id else None

    def get_latest_revision_number(self, vendor_id: UUID) -> int:
        revs = [r.revision for r in self.rows.values() if r.vendor_id == vendor_id]
        return max(revs) if revs else 0

    def has_other_vendor_pan_match(self, *, vendor_id: UUID, candidates: list[bytes]) -> bool:
        cset = set(candidates)
        return any(r.vendor_id != vendor_id and r.pan_match in cset for r in self.rows.values())

    def create_draft(self, record: KYCRecordView, *, actor_id, operation_id: UUID, duplicate_candidates=None):
        self.rows[record.id] = record
        return record

    def update_draft(self, record: KYCRecordView, *, duplicate_candidates=None):
        self.rows[record.id] = record
        return record

    def transition_state(self, *, record, new_state, event, actor_id, reason_code, submitted_at=None, reviewer_id=None, valid_until=None, operation_id):
        updated = replace(
            record,
            state=new_state,
            submitted_at=submitted_at if submitted_at is not None else record.submitted_at,
            reviewer_id=reviewer_id if reviewer_id is not None else record.reviewer_id,
            valid_until=valid_until if valid_until is not None else record.valid_until,
        )
        self.rows[record.id] = updated
        return updated


# In Memory Doc Repo
class _InMemoryDocRepo(DocumentRepository):
    def __init__(self, kyc_repo: _InMemoryKYCRepo):
        self.kyc_repo = kyc_repo
        self.rows: dict[UUID, DocumentRecordView] = {}

    def get_kyc_state(self, vendor_id: UUID, kyc_id: UUID):
        r = self.kyc_repo.get_revision(vendor_id, kyc_id)
        return r.state if r else None

    def list_documents(self, vendor_id: UUID, kyc_id: UUID):
        return [d for d in self.rows.values() if d.vendor_id == vendor_id and d.kyc_id == kyc_id]

    def get_document(self, vendor_id: UUID, kyc_id: UUID, document_id: UUID):
        d = self.rows.get(document_id)
        return d if d and d.vendor_id == vendor_id and d.kyc_id == kyc_id else None

    def create_document(self, record: DocumentRecordView, *, actor_id, operation_id: UUID):
        self.rows[record.id] = record
        return record

    def update_review(self, *, record, new_state, rejection_reason, reviewed_by_id, reviewed_at, operation_id):
        updated = replace(record, state=new_state, rejection_reason=rejection_reason, reviewed_by_id=reviewed_by_id, reviewed_at=reviewed_at)
        self.rows[record.id] = updated
        return updated

    def delete_rejected_draft_document(self, record: DocumentRecordView):
        self.rows.pop(record.id, None)


# In Memory Bank Repo
class _InMemoryBankRepo(BankAccountRepository):
    def __init__(self, kyc_repo: _InMemoryKYCRepo):
        self.kyc_repo = kyc_repo
        self.rows: dict[UUID, BankAccountRecordView] = {}

    def get_kyc_state(self, vendor_id: UUID, kyc_id: UUID):
        r = self.kyc_repo.get_revision(vendor_id, kyc_id)
        return r.state if r else None

    def get_for_kyc(self, vendor_id: UUID, kyc_id: UUID):
        for b in self.rows.values():
            if b.vendor_id == vendor_id and b.kyc_id == kyc_id:
                return b
        return None

    def has_other_vendor_bank_match(self, *, vendor_id: UUID, candidates: list[bytes]) -> bool:
        cset = set(candidates)
        return any(b.vendor_id != vendor_id and b.number_match in cset for b in self.rows.values())

    def create_account(self, record: BankAccountRecordView, *, duplicate_candidates=None):
        self.rows[record.id] = record
        return record

    def update_account(self, record: BankAccountRecordView, *, duplicate_candidates=None):
        self.rows[record.id] = record
        return record

    def set_decision(self, *, record, new_state, checked_at, evidence_ref, actor_id, operation_id):
        updated = replace(record, state=new_state, checked_at=checked_at, evidence_ref=evidence_ref)
        self.rows[record.id] = updated
        return updated


def _grant_perm(user, code: str):
    role = Role.objects.create(name=code, code=f"r_{uuid4().hex[:8]}", is_active=True)
    mod, act = code.split(".", 1)
    perm, _ = Permission.objects.get_or_create(code=code, defaults={"name": code, "module": mod, "action": act, "is_active": True})
    RolePermission.objects.create(role=role, permission=perm)
    UserRoleAssignment.objects.create(user=user, role=role, is_active=True)


# Vendor KYC Docs Bank Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity migrations")
class VendorKYCDocsBankTests(TransactionTestCase):
    def setUp(self):
        self.kek = generate_ephemeral_test_key(app_env="development")
        self.pan_k = generate_ephemeral_test_key(app_env="development")
        self.bank_k = generate_ephemeral_test_key(app_env="development")
        self.kms = InMemoryTestKeyProvider({1: self.kek}, current_version=1, app_env="development")
        self.blind = BlindIndexService(
            pan_keys=LookupKeyRing(IndexPurpose.PAN, {1: self.pan_k}, current_version=1),
            bank_keys=LookupKeyRing(IndexPurpose.BANK_ACCOUNT, {1: self.bank_k}, current_version=1),
            encryption_keys=(self.kek,),
        )
        self.audit = InMemoryEvidenceAuditRecorder()

        self.owner_a = User.objects.create_user(email="f2_oa@example.invalid", password="x", status="active")
        self.owner_b = User.objects.create_user(email="f2_ob@example.invalid", password="x", status="active")
        self.staff_a = User.objects.create_user(email="f2_sa@example.invalid", password="x", status="active")
        self.admin = User.objects.create_user(email="f2_adm@example.invalid", password="x", is_staff=True, status="active")
        self.admin_plain = User.objects.create_user(email="f2_admp@example.invalid", password="x", is_staff=True, status="active")
        _grant_perm(self.admin, PERM_REVIEW_KYC)
        _grant_perm(self.admin, PERM_VERIFY_BANK)
        _grant_perm(self.owner_a, PERM_REVIEW_KYC)  # Even with perm, owner_a cannot self-approve!

        self.reg_a = register_vendor(user=self.owner_a, store_name="KYC Store A", slug=f"kyc-a-{uuid4().hex[:5]}", commission_rate=Decimal("10.00"))
        self.reg_b = register_vendor(user=self.owner_b, store_name="KYC Store B", slug=f"kyc-b-{uuid4().hex[:5]}", commission_rate=Decimal("12.00"))
        add_vendor_staff(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, staff_user=self.staff_a)

        self.kyc_repo = _InMemoryKYCRepo()
        self.doc_repo = _InMemoryDocRepo(self.kyc_repo)
        self.bank_repo = _InMemoryBankRepo(self.kyc_repo)

    def test_locked_repositories_preserve_sensitive_schema_only(self):
        # Default repositories MUST block direct persistence.
        with self.assertRaises(SensitiveWritesDisabledError):
            create_kyc_draft(
                actor=self.owner_a, vendor_id=self.reg_a.vendor.pk,
                kms=self.kms, blind_index=self.blind,
                legal_name="Locked Test", constitution="PVT_LTD",
                pan="ABCDE1234F", tax_path="GSTIN", tax_identifier="27ABCDE1234F1Z5",
            )
        for cls in (VendorKYC, VendorDocument, VendorBankAccount):
            with self.assertRaises(ValidationError):
                cls().save()

    def test_kyc_validation_duplicates_isolation_and_admin_review(self):
        # Invalid PAN / GSTIN rejected.
        with self.assertRaises(MatchingError):
            create_kyc_draft(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kms=self.kms, blind_index=self.blind, pan="BADPAN", repository=self.kyc_repo)
        with self.assertRaises(EncryptionError):
            create_kyc_draft(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kms=self.kms, blind_index=self.blind, tax_path="GSTIN", tax_identifier="BADGSTIN", repository=self.kyc_repo)

        # Valid draft + update + masked read + fail-closed audit.
        draft = create_kyc_draft(
            actor=self.owner_a, vendor_id=self.reg_a.vendor.pk,
            kms=self.kms, blind_index=self.blind,
            legal_name="Acme Synthetic Pvt Ltd", constitution="PVT_LTD",
            pan="abcde1234f", tax_path="GSTIN", tax_identifier="27abcde1234f1z5",
            repository=self.kyc_repo,
        )
        # Second open draft denied.
        with self.assertRaises(VendorConflictError):
            create_kyc_draft(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kms=self.kms, blind_index=self.blind, repository=self.kyc_repo)

        # Duplicate PAN on Vendor B blocked without leaking Vendor A info.
        with self.assertRaises(VendorConflictError) as dup_err:
            create_kyc_draft(
                actor=self.owner_b, vendor_id=self.reg_b.vendor.pk,
                kms=self.kms, blind_index=self.blind,
                legal_name="Copycat Co", pan="ABCDE1234F",
                repository=self.kyc_repo,
            )
        self.assertEqual(dup_err.exception.code, "DUPLICATE_IDENTITY")
        self.assertNotIn(str(self.reg_a.vendor.pk), str(dup_err.exception))

        # Masked KYC view works with audit recorder; fails closed if audit fails.
        masked = get_vendor_kyc(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, kms=self.kms, audit_recorder=self.audit, repository=self.kyc_repo)
        self.assertEqual(masked.masked.pan_masked, "******234F")
        self.assertEqual(masked.masked.tax_id_masked, "************1Z5")
        with self.assertRaises(AuditRecordingError):
            get_vendor_kyc(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, kms=self.kms, audit_recorder=DisabledEvidenceAuditRecorder(), repository=self.kyc_repo)

        # Cross-vendor & staff submit denied.
        with self.assertRaises(VendorPermissionError):
            get_kyc_status(actor=self.owner_b, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, repository=self.kyc_repo)
        with self.assertRaises(VendorPermissionError):
            submit_kyc(actor=self.staff_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, repository=self.kyc_repo)

        # Submit -> frozen -> invalid transitions -> self-approval blocked -> admin review -> approve without auto-activating Vendor.
        submitted = submit_kyc(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, repository=self.kyc_repo)
        self.assertEqual(submitted.state, KYCState.SUBMITTED)
        with self.assertRaises(VendorConflictError):
            update_kyc_draft(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, kms=self.kms, blind_index=self.blind, trade_name="Late Edit", repository=self.kyc_repo)
        with self.assertRaises(VendorPermissionError):
            start_kyc_review(actor=self.admin_plain, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, repository=self.kyc_repo)
        with self.assertRaises(VendorPermissionError) as self_err:
            start_kyc_review(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, repository=self.kyc_repo)
        self.assertEqual(self_err.exception.code, "SELF_APPROVAL_DENIED")

        reviewing = start_kyc_review(actor=self.admin, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, repository=self.kyc_repo)
        self.assertEqual(reviewing.state, KYCState.REVIEWING)
        # Cannot approve before identity check + docs + bank verified.
        with self.assertRaises(VendorValidationError):
            approve_kyc(actor=self.admin, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, repository=self.kyc_repo)

        # Simulate verified prerequisites in test-only repo -> approve succeeds & Vendor stays PENDING!
        self.kyc_repo.rows[draft.id] = replace(
            self.kyc_repo.rows[draft.id],
            identity_check=IdentityCheck.PASS,
            document_states={k: DocumentState.VERIFIED for k in REQUIRED_DOCUMENT_KINDS},
            bank_state=BankState.VERIFIED,
        )
        approved = approve_kyc(actor=self.admin, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, repository=self.kyc_repo)
        self.assertEqual(approved.state, KYCState.APPROVED)
        self.reg_a.vendor.refresh_from_db()
        self.assertEqual(self.reg_a.vendor.status, VendorStatus.PENDING)

        # Reject/changes-requested + withdraw + resubmit flow on Vendor B.
        draft_b = create_kyc_draft(
            actor=self.owner_b, vendor_id=self.reg_b.vendor.pk,
            kms=self.kms, blind_index=self.blind,
            legal_name="Vendor B Ltd", constitution="LLP",
            pan="BBBBB5678C", tax_path="EXEMPT",
            repository=self.kyc_repo,
        )
        submit_kyc(actor=self.owner_b, vendor_id=self.reg_b.vendor.pk, kyc_id=draft_b.id, repository=self.kyc_repo)
        start_kyc_review(actor=self.admin, vendor_id=self.reg_b.vendor.pk, kyc_id=draft_b.id, repository=self.kyc_repo)
        with self.assertRaises(VendorValidationError):
            reject_kyc(actor=self.admin, vendor_id=self.reg_b.vendor.pk, kyc_id=draft_b.id, reason_code="bad reason", repository=self.kyc_repo)
        req_chg = request_kyc_changes(actor=self.admin, vendor_id=self.reg_b.vendor.pk, kyc_id=draft_b.id, reason_code="DOC_BLURRY", repository=self.kyc_repo)
        self.assertEqual(req_chg.state, KYCState.CHANGES_REQUESTED)
        rev2 = resubmit_kyc(
            actor=self.owner_b, vendor_id=self.reg_b.vendor.pk,
            kms=self.kms, blind_index=self.blind,
            legal_name="Vendor B Ltd", constitution="LLP",
            pan="BBBBB5678C", tax_path="EXEMPT",
            repository=self.kyc_repo,
        )
        self.assertEqual(rev2.revision, 2)
        withdrawn = withdraw_kyc(actor=self.owner_b, vendor_id=self.reg_b.vendor.pk, kyc_id=rev2.id, repository=self.kyc_repo)
        self.assertEqual(withdrawn.state, KYCState.WITHDRAWN)

    def test_document_upload_av_gate_rejection_and_replacement(self):
        draft = create_kyc_draft(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kms=self.kms, blind_index=self.blind, repository=self.kyc_repo)
        with tempfile.TemporaryDirectory() as tmp:
            priv = Path(tmp) / "priv"
            media = Path(tmp) / "media"
            media.mkdir()
            storage = LocalPrivateStorageBackend(priv, media_root=media, app_env="development")

            # Unsafe PDF rejected.
            with self.assertRaises(FileValidationError):
                upload_vendor_document(
                    actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id,
                    kind=DocumentKind.PAN_PROOF, data=b"%PDF-1.4\n/JavaScript\n%%EOF",
                    filename="bad.pdf", declared_content_type="application/pdf",
                    storage=storage, scanner=_StubScanner(ScanStatus.CLEAN), repository=self.doc_repo,
                )

            # Infected & AV-error rejected and cleaned up from quarantine.
            with self.assertRaises(VendorValidationError):
                upload_vendor_document(
                    actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id,
                    kind=DocumentKind.PAN_PROOF, data=_minimal_pdf(),
                    filename="pan.pdf", declared_content_type="application/pdf",
                    storage=storage, scanner=_StubScanner(ScanStatus.INFECTED), repository=self.doc_repo,
                )
            with self.assertRaises(MalwareScanError):
                upload_vendor_document(
                    actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id,
                    kind=DocumentKind.PAN_PROOF, data=_minimal_pdf(),
                    filename="pan.pdf", declared_content_type="application/pdf",
                    storage=storage, scanner=_StubScanner(ScanStatus.ERROR), repository=self.doc_repo,
                )

            # Disabled scanner keeps document QUARANTINED (never CLEAN) and cannot be verified!
            unscanned = upload_vendor_document(
                actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id,
                kind=DocumentKind.PAN_PROOF, data=_minimal_pdf(),
                filename="pan.pdf", declared_content_type="application/pdf",
                storage=storage, scanner=DisabledMalwareScanner(), repository=self.doc_repo,
            )
            self.assertEqual(unscanned.state, DocumentState.QUARANTINED)
            with self.assertRaises(VendorConflictError):
                verify_vendor_document(actor=self.admin, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, document_id=unscanned.id, repository=self.doc_repo)

            # Rejecting requires non-blank non-PII reason; PAN leak blocked.
            with self.assertRaises(VendorValidationError):
                reject_vendor_document(actor=self.admin, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, document_id=unscanned.id, rejection_reason="   ", repository=self.doc_repo)
            with self.assertRaises(VendorValidationError):
                reject_vendor_document(actor=self.admin, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, document_id=unscanned.id, rejection_reason="Mismatch with ABCDE1234F", repository=self.doc_repo)

            rejected = reject_vendor_document(actor=self.admin, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, document_id=unscanned.id, rejection_reason="Document unreadable", repository=self.doc_repo)
            self.assertEqual(rejected.state, DocumentState.REJECTED)
            self.assertEqual(rejected.reviewed_by_id, self.admin.pk)

            # Replace rejected doc with CLEAN scanned upload and verify!
            clean_doc = replace_vendor_document(
                actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, document_id=rejected.id,
                data=_minimal_pdf(), filename="pan_v2.pdf", declared_content_type="application/pdf",
                storage=storage, scanner=_StubScanner(ScanStatus.CLEAN), repository=self.doc_repo,
            )
            self.assertEqual(clean_doc.state, DocumentState.CLEAN)
            self.assertTrue(storage.exists(clean_doc.object_ref, zone=StorageZone.CLEAN))
            verified = verify_vendor_document(actor=self.admin, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, document_id=clean_doc.id, repository=self.doc_repo)
            self.assertEqual(verified.state, DocumentState.VERIFIED)
            self.assertIsNone(verified.rejection_reason)

            # Safe metadata listing has no object_ref / path.
            listing = get_vendor_documents(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft.id, repository=self.doc_repo)
            self.assertEqual(len(listing), 1)
            self.assertFalse(hasattr(listing[0], "object_ref"))

    def test_bank_account_leading_zeros_duplicates_and_external_gate(self):
        draft_a = create_kyc_draft(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kms=self.kms, blind_index=self.blind, repository=self.kyc_repo)
        draft_b = create_kyc_draft(actor=self.owner_b, vendor_id=self.reg_b.vendor.pk, kms=self.kms, blind_index=self.blind, repository=self.kyc_repo)

        bank_a = add_bank_account(
            actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft_a.id,
            holder_name="Acme Traders", routing_code="hdfc0001234", account_number="001234567890",
            kms=self.kms, blind_index=self.blind, repository=self.bank_repo,
        )
        self.assertEqual(bank_a.state, BankState.PENDING)

        # Duplicate bank account on Vendor B blocked (no vendor disclosure).
        with self.assertRaises(VendorConflictError) as dup:
            add_bank_account(
                actor=self.owner_b, vendor_id=self.reg_b.vendor.pk, kyc_id=draft_b.id,
                holder_name="Copy Co", routing_code="HDFC0001234", account_number="001234567890",
                kms=self.kms, blind_index=self.blind, repository=self.bank_repo,
            )
        self.assertEqual(dup.exception.code, "DUPLICATE_BANK_ACCOUNT")

        # Leading-zero distinction: "1234567890" is NOT a duplicate of "001234567890".
        bank_b = add_bank_account(
            actor=self.owner_b, vendor_id=self.reg_b.vendor.pk, kyc_id=draft_b.id,
            holder_name="Vendor B Co", routing_code="HDFC0001234", account_number="1234567890",
            kms=self.kms, blind_index=self.blind, repository=self.bank_repo,
        )
        self.assertEqual(bank_b.state, BankState.PENDING)

        # Masked bank account hides sensitive digits.
        masked = get_masked_bank_account(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft_a.id, kms=self.kms, audit_recorder=self.audit, repository=self.bank_repo)
        self.assertEqual(masked.masked.account_number_masked, "********7890")
        self.assertEqual(masked.masked.ifsc_masked, "*******1234")

        # External verification disabled by default -> cannot fake submit or approve!
        with self.assertRaises(VendorServiceError) as sub_err:
            submit_bank_account_verification(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft_a.id, repository=self.bank_repo)
        self.assertEqual(sub_err.exception.code, "EXTERNAL_VERIFICATION_DISABLED")
        with self.assertRaises(VendorServiceError) as app_err:
            approve_bank_account(actor=self.admin, vendor_id=self.reg_a.vendor.pk, kyc_id=draft_a.id, repository=self.bank_repo)
        self.assertEqual(app_err.exception.code, "EXTERNAL_VERIFICATION_DISABLED")

        # Update draft bank account works while PENDING & DRAFT.
        updated = update_bank_account(
            actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, kyc_id=draft_a.id,
            holder_name="Acme Traders LLP", routing_code="ICIC0000123", account_number="009988776655",
            kms=self.kms, blind_index=self.blind, repository=self.bank_repo,
        )
        self.assertEqual(updated.id, bank_a.id)

        # Reject bank account (admin only + opaque receipt required).
        rejected = reject_bank_account(actor=self.admin, vendor_id=self.reg_b.vendor.pk, kyc_id=draft_b.id, evidence_ref="bank_chk_001", repository=self.bank_repo)
        self.assertEqual(rejected.state, BankState.FAILED)
