"""Focused RBAC and persistent audit integration tests (MV-1E.4).

Uses synthetic data only. PostgreSQL tests exercise real row-level locking,
concurrent sequence allocation, idempotency, and append-only triggers without
weakening ``SensitiveSchemaOnly`` guards.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from secrets import token_bytes
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, connections, transaction
from django.test import SimpleTestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import User
from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from core.security import (
    AccessPurpose,
    AuditRecordingError,
    DisabledEvidenceAuditRecorder,
    InMemoryTestKeyProvider,
    SensitiveAccessDeniedError,
    SensitiveAccessRequest,
    generate_ephemeral_test_key,
)
from vendors.audit import VendorStatusHistoryAuditRecorder, prepare_disposed_audit_payload
from vendors.models import (
    MembershipRole,
    Vendor,
    VendorBankAccount,
    VendorDocument,
    VendorKYC,
    VendorMembership,
    VendorStatusHistory,
)
from vendors.rbac import VendorRBACAuthorizer, build_trusted_access_request
from vendors.security import (
    MODEL_VENDOR_KYC,
    PERM_REVEAL_KYC,
    build_evidence_accessed_event,
    build_evidence_disposed_event,
    decrypt_kyc_field,
    encrypt_legal_name,
)
from warehouses.models import Warehouse


def _raw_insert(model, **fields):
    fields.update(id=uuid4(), created_at=timezone.now(), updated_at=timezone.now())
    assert fields.keys() <= {f.column for f in model._meta.fields}
    columns = ", ".join(connection.ops.quote_name(k) for k in fields)
    placeholders = ", ".join(["%s"] * len(fields))
    with connection.cursor() as cursor:
        cursor.execute(
            f"INSERT INTO {model._meta.db_table} ({columns}) VALUES ({placeholders})",
            list(fields.values()),
        )
    return fields["id"]


def _grant_permission(user, perm_code: str, *, role_active=True, perm_active=True, assignment_active=True, expires_at=None):
    role = Role.objects.create(name=f"Role {uuid4().hex[:6]}", code=f"r_{uuid4().hex[:8]}", is_active=role_active)
    module, action = perm_code.split(".", 1)
    perm, _ = Permission.objects.get_or_create(
        code=perm_code,
        defaults={"name": perm_code, "module": module, "action": action, "is_active": perm_active},
    )
    if perm.is_active != perm_active:
        perm.is_active = perm_active
        perm.save(update_fields=["is_active"])
    RolePermission.objects.create(role=role, permission=perm)
    UserRoleAssignment.objects.create(user=user, role=role, is_active=assignment_active, expires_at=expires_at)
    return role, perm


# Audit Guards Unit Tests
class AuditGuardsUnitTests(SimpleTestCase):
    def test_sensitive_guards_and_disposed_payload_preparation(self):
        vendor_id = uuid4()
        kyc_id = uuid4()
        doc_id = uuid4()

        disposed = build_evidence_disposed_event(
            vendor_id=vendor_id,
            kyc_id=kyc_id,
            document_id=doc_id,
            actor_id=None,
            origin="SYSTEM",
            reason_code="RETENTION_EXPIRED",
        )
        payload = prepare_disposed_audit_payload(disposed, sequence=3)
        self.assertEqual(payload["event"], "EVIDENCE_DISPOSED")
        self.assertEqual(payload["sequence"], 3)
        self.assertIsNone(payload["receipt_ref"])

        with_receipt = build_evidence_disposed_event(
            vendor_id=vendor_id,
            kyc_id=kyc_id,
            document_id=doc_id,
            actor_id=None,
            origin="SYSTEM",
            reason_code="RETENTION_EXPIRED",
            receipt_ref="opaque_receipt_001",
        )
        with self.assertRaises(AuditRecordingError):
            prepare_disposed_audit_payload(with_receipt, sequence=4)

        for instance in (VendorKYC(), VendorDocument(), VendorBankAccount(), Warehouse()):
            with self.subTest(model=instance.__class__.__name__):
                with self.assertRaises(ValidationError):
                    instance.save()
                with self.assertRaises(ValidationError):
                    instance.save_base()
                with self.assertRaises(ValidationError):
                    instance.delete()

        hist = VendorStatusHistory(
            vendor_id=vendor_id,
            origin="SYSTEM",
            event="EVIDENCE_DISPOSED",
            reason="RETENTION_EXPIRED",
            receipt_ref="opaque_receipt_001",
            operation_id=uuid4(),
            sequence=1,
        )
        with self.assertRaises(ValidationError):
            hist.clean()


# Vendor RBAC And Audit Postgres Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity migrations")
class VendorRBACAndAuditPostgresTests(TransactionTestCase):
    def setUp(self):
        self.kek = generate_ephemeral_test_key(app_env="development")
        self.kms = InMemoryTestKeyProvider({1: self.kek}, current_version=1, app_env="development")
        self.authorizer = VendorRBACAuthorizer()

        self.owner_a = User.objects.create_user(email="owner_a@example.invalid", password="x", status="active")
        self.staff_a_plain = User.objects.create_user(email="staff_a_plain@example.invalid", password="x", status="active")
        self.staff_a_perm = User.objects.create_user(email="staff_a_perm@example.invalid", password="x", status="active")
        self.owner_b = User.objects.create_user(email="owner_b@example.invalid", password="x", status="active")
        self.revoked_owner_user = User.objects.create_user(email="revoked@example.invalid", password="x", status="active")
        self.admin_no_perm = User.objects.create_user(email="admin_noperm@example.invalid", password="x", is_staff=True, status="active")
        self.admin_with_perm = User.objects.create_user(email="admin_perm@example.invalid", password="x", is_staff=True, status="active")
        self.admin_expired = User.objects.create_user(email="admin_exp@example.invalid", password="x", is_staff=True, status="active")
        self.superuser = User.objects.create_superuser(email="super@example.invalid", password="x")

        _grant_permission(self.staff_a_perm, PERM_REVEAL_KYC)
        _grant_permission(self.admin_with_perm, PERM_REVEAL_KYC)
        _grant_permission(self.admin_expired, PERM_REVEAL_KYC, expires_at=timezone.now() - timedelta(minutes=5))

        with transaction.atomic():
            self.vendor_a = Vendor.objects.create(
                store_name="Synthetic Vendor A",
                slug=f"vendor-a-{uuid4().hex[:6]}",
                commission_rate=Decimal("10.00"),
            )
            VendorMembership.objects.create(vendor=self.vendor_a, user=self.owner_a, role=MembershipRole.OWNER)
            VendorMembership.objects.create(vendor=self.vendor_a, user=self.staff_a_plain, role=MembershipRole.STAFF)
            VendorMembership.objects.create(vendor=self.vendor_a, user=self.staff_a_perm, role=MembershipRole.STAFF)

            self.vendor_b = Vendor.objects.create(
                store_name="Synthetic Vendor B",
                slug=f"vendor-b-{uuid4().hex[:6]}",
                commission_rate=Decimal("12.00"),
            )
            VendorMembership.objects.create(vendor=self.vendor_b, user=self.owner_b, role=MembershipRole.OWNER)

            # Create a revoked STAFF membership for revoked_owner_user on vendor_a.
            revoked = VendorMembership.objects.create(
                vendor=self.vendor_a, user=self.revoked_owner_user, role=MembershipRole.STAFF
            )
            revoked.revoked_at = timezone.now()
            revoked.save()

        # Synthetic schema-only KYC + Document fixtures via raw SQL (never touching SensitiveSchemaOnly).
        self.kyc_a_id = _raw_insert(
            VendorKYC, vendor_id=self.vendor_a.id, revision=1, state="DRAFT",
            identity_check="PENDING", legal_name=token_bytes(16),
        )
        self.kyc_b_id = _raw_insert(
            VendorKYC, vendor_id=self.vendor_b.id, revision=1, state="DRAFT",
            identity_check="PENDING", legal_name=token_bytes(16),
        )
        self.doc_a_id = _raw_insert(
            VendorDocument,
            kyc_id=self.kyc_a_id,
            kind="PAN_PROOF",
            object_ref=f"opaque_{uuid4().hex}",
            digest="a" * 64,
            media_type="application/pdf",
            byte_size=128,
            state="QUARANTINED",
        )

    def _req(self, user, vendor_id, kyc_id, *, purpose=AccessPurpose.VENDOR_SELF_VIEW, allow_self=True, perm=PERM_REVEAL_KYC):
        return build_trusted_access_request(
            user=user,
            vendor_id=vendor_id,
            target_model=MODEL_VENDOR_KYC,
            record_id=kyc_id,
            field_names=frozenset({"legal_name"}),
            purpose=purpose,
            reason_code="KYC_INSPECTION",
            required_permission=perm,
            allow_vendor_self_view=allow_self,
            kyc_id=kyc_id,
            subject_id=self.doc_a_id if vendor_id == self.vendor_a.id and kyc_id == self.kyc_a_id else None,
        )

    def test_owner_staff_revoked_cross_vendor_and_admin_authorization(self):
        # Owner allowed on own vendor.
        self.assertTrue(self.authorizer.authorize(self._req(self.owner_a, self.vendor_a.id, self.kyc_a_id)).allowed)
        # Owner denied on another vendor (cross-vendor isolation).
        self.assertFalse(self.authorizer.authorize(self._req(self.owner_a, self.vendor_b.id, self.kyc_b_id)).allowed)

        # Staff without permission denied; staff with explicit permission allowed on own vendor only.
        self.assertFalse(self.authorizer.authorize(self._req(self.staff_a_plain, self.vendor_a.id, self.kyc_a_id)).allowed)
        self.assertTrue(self.authorizer.authorize(self._req(self.staff_a_perm, self.vendor_a.id, self.kyc_a_id)).allowed)
        self.assertFalse(self.authorizer.authorize(self._req(self.staff_a_perm, self.vendor_b.id, self.kyc_b_id)).allowed)

        # Revoked membership denied.
        self.assertFalse(self.authorizer.authorize(self._req(self.revoked_owner_user, self.vendor_a.id, self.kyc_a_id)).allowed)

        # Privileged admin checks: is_staff alone denied; expired role denied; active RBAC role allowed.
        self.assertFalse(
            self.authorizer.authorize(self._req(self.admin_no_perm, self.vendor_a.id, self.kyc_a_id, purpose=AccessPurpose.KYC_REVIEW, allow_self=False)).allowed
        )
        self.assertFalse(
            self.authorizer.authorize(self._req(self.admin_expired, self.vendor_a.id, self.kyc_a_id, purpose=AccessPurpose.KYC_REVIEW, allow_self=False)).allowed
        )
        self.assertTrue(
            self.authorizer.authorize(self._req(self.admin_with_perm, self.vendor_a.id, self.kyc_a_id, purpose=AccessPurpose.KYC_REVIEW, allow_self=False)).allowed
        )
        # Unknown permission denied even for active admin/superuser.
        self.assertFalse(
            self.authorizer.authorize(self._req(self.admin_with_perm, self.vendor_a.id, self.kyc_a_id, purpose=AccessPurpose.KYC_REVIEW, allow_self=False, perm="vendors.nonexistent")).allowed
        )
        # Superuser bypass is DISABLED by default; explicit opt-in required.
        self.assertFalse(
            self.authorizer.authorize(self._req(self.superuser, self.vendor_a.id, self.kyc_a_id, purpose=AccessPurpose.KYC_REVIEW, allow_self=False)).allowed
        )
        self.assertTrue(
            VendorRBACAuthorizer(allow_superuser=True).authorize(self._req(self.superuser, self.vendor_a.id, self.kyc_a_id, purpose=AccessPurpose.KYC_REVIEW, allow_self=False)).allowed
        )

        # Client-supplied spoofed permissions/vendor_ids MUST be ignored.
        spoofed = SensitiveAccessRequest(
            actor_id=self.staff_a_plain.pk,
            actor_is_authenticated=True,
            vendor_id=self.vendor_b.id,
            target_model=MODEL_VENDOR_KYC,
            record_id=self.kyc_b_id,
            field_names=frozenset({"legal_name"}),
            purpose=AccessPurpose.VENDOR_SELF_VIEW,
            reason_code="SPOOF_ATTEMPT",
            required_permission=PERM_REVEAL_KYC,
            permissions=frozenset({PERM_REVEAL_KYC}),
            actor_vendor_ids=frozenset({str(self.vendor_b.id)}),
            allow_vendor_self_view=True,
        )
        self.assertFalse(self.authorizer.authorize(spoofed).allowed)

    def test_persistent_audit_integrity_idempotency_and_rollback_safety(self):
        recorder = VendorStatusHistoryAuditRecorder()
        op_id = uuid4()
        event = build_evidence_accessed_event(
            vendor_id=self.vendor_a.id,
            kyc_id=self.kyc_a_id,
            document_id=self.doc_a_id,
            actor_id=self.admin_with_perm.pk,
            reason_code="KYC_DOC_INSPECTION",
            operation_id=op_id,
        )

        # Outer uncommitted transaction must fail closed!
        with transaction.atomic():
            with self.assertRaises(AuditRecordingError):
                recorder.record(event)

        # Committed record succeeds with sequence=1.
        recorder.record(event)
        self.assertEqual(recorder.last_recorded_sequence, 1)
        self.assertFalse(recorder.last_was_duplicate)

        # Idempotent replay returns existing row without creating a duplicate.
        recorder.record(event)
        self.assertTrue(recorder.last_was_duplicate)
        self.assertEqual(recorder.last_recorded_sequence, 1)
        self.assertEqual(VendorStatusHistory.objects.filter(vendor_id=self.vendor_a.id).count(), 1)

        # Conflicting replay with same operation_id + event is rejected.
        conflicting = build_evidence_accessed_event(
            vendor_id=self.vendor_a.id,
            kyc_id=self.kyc_a_id,
            document_id=self.doc_a_id,
            actor_id=self.admin_with_perm.pk,
            reason_code="DIFFERENT_REASON",
            operation_id=op_id,
        )
        with self.assertRaises(AuditRecordingError):
            recorder.record(conflicting)

        # Cross-vendor KYC mismatch is rejected.
        cross_kyc = build_evidence_accessed_event(
            vendor_id=self.vendor_a.id,
            kyc_id=self.kyc_b_id,
            document_id=self.doc_a_id,
            actor_id=self.admin_with_perm.pk,
            reason_code="KYC_DOC_INSPECTION",
        )
        with self.assertRaises(AuditRecordingError):
            recorder.record(cross_kyc)

        # PostgreSQL append-only trigger blocks UPDATE/DELETE directly.
        with connection.cursor() as cursor:
            with self.assertRaises(IntegrityError):
                cursor.execute("UPDATE vendors_vendorstatushistory SET reason = 'TAMPERED' WHERE vendor_id = %s", [self.vendor_a.id])
            with self.assertRaises(IntegrityError):
                cursor.execute("DELETE FROM vendors_vendorstatushistory WHERE vendor_id = %s", [self.vendor_a.id])

        # Full end-to-end authorized decrypt + persistent audit + failure blocks disclosure.
        canary = "CANARY-LEGAL-NAME-PRIVATE"
        cipher = encrypt_legal_name(canary, vendor_id=self.vendor_a.id, kyc_id=self.kyc_a_id, kms=self.kms)
        req = self._req(self.owner_a, self.vendor_a.id, self.kyc_a_id)
        revealed = decrypt_kyc_field(
            ciphertext=cipher,
            vendor_id=self.vendor_a.id,
            kyc_id=self.kyc_a_id,
            field="legal_name",
            request=req,
            kms=self.kms,
            authorizer=self.authorizer,
            audit_recorder=recorder,
        )
        self.assertEqual(revealed, canary)
        self.assertEqual(VendorStatusHistory.objects.filter(vendor_id=self.vendor_a.id).count(), 2)

        # Failed audit blocks plaintext disclosure and never leaks canary.
        with self.assertRaises(AuditRecordingError) as fail_err:
            decrypt_kyc_field(
                ciphertext=cipher,
                vendor_id=self.vendor_a.id,
                kyc_id=self.kyc_a_id,
                field="legal_name",
                request=req,
                kms=self.kms,
                authorizer=self.authorizer,
                audit_recorder=DisabledEvidenceAuditRecorder(),
            )
        self.assertNotIn(canary, str(fail_err.exception))

    def test_concurrent_audit_event_sequencing(self):
        worker_count = 6
        barrier = Barrier(worker_count)

        def write_one(_idx):
            try:
                rec = VendorStatusHistoryAuditRecorder()
                ev = build_evidence_accessed_event(
                    vendor_id=self.vendor_a.id,
                    kyc_id=self.kyc_a_id,
                    document_id=self.doc_a_id,
                    actor_id=self.admin_with_perm.pk,
                    reason_code="CONCURRENT_REVIEW",
                )
                barrier.wait(timeout=10)
                rec.record(ev)
                return rec.last_recorded_sequence
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=worker_count) as pool:
            sequences = list(pool.map(write_one, range(worker_count)))

        self.assertEqual(sorted(sequences), list(range(1, worker_count + 1)))
        db_sequences = list(
            VendorStatusHistory.objects.filter(vendor_id=self.vendor_a.id)
            .order_by("sequence")
            .values_list("sequence", flat=True)
        )
        self.assertEqual(db_sequences, list(range(1, worker_count + 1)))
