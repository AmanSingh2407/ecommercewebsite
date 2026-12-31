"""Focused MV-1F.3 tests for warehouses/services.py.

Uses synthetic data and test-only in-memory repositories to verify full
warehouse workflows without bypassing ``SensitiveSchemaOnly``.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from threading import Lock
from unittest import skipUnless
from uuid import UUID, uuid4

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase

from accounts.models import User
from authorization.models import Permission, Role, RolePermission, UserRoleAssignment
from core.security import (
    AuditRecordingError,
    DisabledEvidenceAuditRecorder,
    EncryptionError,
    InMemoryEvidenceAuditRecorder,
    InMemoryTestKeyProvider,
    generate_ephemeral_test_key,
)
from vendors.services import add_vendor_staff, register_vendor
from warehouses.models import Warehouse, WarehouseState
from warehouses.services import (
    DUPLICATE_WAREHOUSE_MESSAGE,
    PERM_APPROVE_WAREHOUSE,
    WarehouseConflictError,
    WarehousePermissionError,
    WarehouseRecordView,
    WarehouseRepository,
    WarehouseValidationError,
    WarehouseWritesDisabledError,
    activate_warehouse,
    create_warehouse,
    deactivate_warehouse,
    get_default_pickup_warehouse,
    get_default_return_warehouse,
    get_iso3166_alpha2_codes,
    get_warehouse,
    list_vendor_warehouses,
    normalize_courier_location_ref,
    reject_warehouse,
    replace_warehouse,
    set_default_pickup_warehouse,
    set_default_return_warehouse,
    update_warehouse,
    validate_country_code,
    validate_postal_code,
)


# In Memory Warehouse Repo
class _InMemoryWarehouseRepo(WarehouseRepository):
    def __init__(self):
        self.rows: dict[UUID, WarehouseRecordView] = {}
        self._lock = Lock()

    def get_warehouse(self, vendor_id: UUID, warehouse_id: UUID):
        r = self.rows.get(warehouse_id)
        return r if r and r.vendor_id == vendor_id else None

    def list_for_vendor(self, vendor_id: UUID):
        return [r for r in self.rows.values() if r.vendor_id == vendor_id]

    def has_active_label_conflict(self, *, vendor_id: UUID, label: str, exclude_id=None) -> bool:
        norm = label.strip().lower()
        return any(
            r.vendor_id == vendor_id
            and r.state == WarehouseState.ACTIVE
            and r.id != exclude_id
            and r.label.strip().lower() == norm
            for r in self.rows.values()
        )

    def get_default_pickup(self, vendor_id: UUID):
        return next((r for r in self.rows.values() if r.vendor_id == vendor_id and r.default_pickup), None)

    def get_default_return(self, vendor_id: UUID):
        return next((r for r in self.rows.values() if r.vendor_id == vendor_id and r.default_return), None)

    def create_warehouse(self, record, *, actor_id, operation_id):
        with self._lock:
            self.rows[record.id] = record
        return record

    def update_warehouse(self, record):
        with self._lock:
            self.rows[record.id] = record
        return record

    def transition_state(self, *, record, new_state, actor_id, reason_code, clear_defaults=False, operation_id):
        with self._lock:
            updated = replace(
                record,
                state=new_state,
                default_pickup=False if clear_defaults else record.default_pickup,
                default_return=False if clear_defaults else record.default_return,
            )
            self.rows[record.id] = updated
        return updated

    def assign_default_pickup(self, *, vendor_id: UUID, warehouse_id: UUID):
        with self._lock:
            for k, r in list(self.rows.items()):
                if r.vendor_id == vendor_id:
                    self.rows[k] = replace(r, default_pickup=(k == warehouse_id))
            return self.rows[warehouse_id]

    def assign_default_return(self, *, vendor_id: UUID, warehouse_id: UUID):
        with self._lock:
            for k, r in list(self.rows.items()):
                if r.vendor_id == vendor_id:
                    self.rows[k] = replace(r, default_return=(k == warehouse_id))
            return self.rows[warehouse_id]


def _grant_perm(user, code: str):
    role = Role.objects.create(name=code, code=f"w_{uuid4().hex[:8]}", is_active=True)
    mod, act = code.split(".", 1)
    perm, _ = Permission.objects.get_or_create(code=code, defaults={"name": code, "module": mod, "action": act, "is_active": True})
    RolePermission.objects.create(role=role, permission=perm)
    UserRoleAssignment.objects.create(user=user, role=role, is_active=True)


# Warehouse Validation Unit Tests
class WarehouseValidationUnitTests(SimpleTestCase):
    def test_iso3166_country_postal_and_courier_ref_validation(self):
        codes = get_iso3166_alpha2_codes()
        self.assertGreaterEqual(len(codes), 240)
        self.assertEqual(validate_country_code("IN"), "IN")
        self.assertEqual(validate_country_code("US"), "US")
        for bad in ("in", "IND", "12", "XX", "ZZ", ""):
            with self.subTest(bad=bad):
                with self.assertRaises(WarehouseValidationError):
                    validate_country_code(bad)

        self.assertEqual(validate_postal_code("110001", "IN"), "110001")
        for bad_pin in ("012345", "12345", "ABC123"):
            with self.assertRaises(WarehouseValidationError):
                validate_postal_code(bad_pin, "IN")
        self.assertEqual(validate_postal_code("94107", "US"), "94107")

        self.assertIsNone(normalize_courier_location_ref("   "))
        self.assertEqual(normalize_courier_location_ref("  sr_loc:01-A  "), "sr_loc:01-A")
        for bad_ref in ("https://api.courier/loc", "../escape", "bad space"):
            with self.assertRaises(WarehouseValidationError):
                normalize_courier_location_ref(bad_ref)


# Warehouse Service Postgres Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity migrations")
class WarehouseServicePostgresTests(TransactionTestCase):
    def setUp(self):
        self.kek = generate_ephemeral_test_key(app_env="development")
        self.kms = InMemoryTestKeyProvider({1: self.kek}, current_version=1, app_env="development")
        self.audit = InMemoryEvidenceAuditRecorder()
        self.repo = _InMemoryWarehouseRepo()

        self.owner_a = User.objects.create_user(email="wh_oa@example.invalid", password="x", status="active")
        self.owner_b = User.objects.create_user(email="wh_ob@example.invalid", password="x", status="active")
        self.staff_a = User.objects.create_user(email="wh_sa@example.invalid", password="x", status="active")
        self.admin = User.objects.create_user(email="wh_adm@example.invalid", password="x", is_staff=True, status="active")
        _grant_perm(self.admin, PERM_APPROVE_WAREHOUSE)
        _grant_perm(self.owner_a, PERM_APPROVE_WAREHOUSE)  # Cannot self-approve!

        self.reg_a = register_vendor(user=self.owner_a, store_name="WH Store A", slug=f"wha-{uuid4().hex[:5]}", commission_rate=Decimal("10.00"))
        self.reg_b = register_vendor(user=self.owner_b, store_name="WH Store B", slug=f"whb-{uuid4().hex[:5]}", commission_rate=Decimal("10.00"))
        add_vendor_staff(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, staff_user=self.staff_a)

    def _create_sample(self, owner, vendor_id, label="Main Hub", **kw):
        defaults = dict(
            contact_name="Priya Sharma",
            contact_phone="+91 98765 43210",
            address_line1="Plot 42, Industrial Park",
            address_line2="Block B",
            city="New Delhi",
            region="Delhi",
            postal_code="110001",
            country="IN",
            pickup=True,
            returns=True,
            kms=self.kms,
            repository=self.repo,
        )
        defaults.update(kw)
        return create_warehouse(actor=owner, vendor_id=vendor_id, label=label, **defaults)

    def test_locked_repository_preserves_sensitive_schema_only(self):
        with self.assertRaises(WarehouseWritesDisabledError):
            create_warehouse(
                actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, label="Locked",
                contact_name="Priya", contact_phone="+919876543210",
                address_line1="Line 1", city="Delhi", region="DL", postal_code="110001", country="IN",
                pickup=True, kms=self.kms,
            )
        with self.assertRaises(ValidationError):
            Warehouse().save()

    def test_full_warehouse_lifecycle_duplicates_defaults_and_security(self):
        # Invalid contact phone & missing purpose rejected.
        with self.assertRaises(EncryptionError):
            self._create_sample(self.owner_a, self.reg_a.vendor.pk, contact_phone="12")
        with self.assertRaises(WarehouseValidationError):
            self._create_sample(self.owner_a, self.reg_a.vendor.pk, pickup=False, returns=False)

        wh1 = self._create_sample(self.owner_a, self.reg_a.vendor.pk, label="  Main Hub  ", courier_location_ref="sr_001")
        wh2 = self._create_sample(self.owner_a, self.reg_a.vendor.pk, label="  main hub  ", country="US", postal_code="94107", city="SF", region="CA")
        wh_b = self._create_sample(self.owner_b, self.reg_b.vendor.pk, label="Main Hub")

        # Self-approval & staff approval blocked; cross-vendor read blocked.
        with self.assertRaises(WarehousePermissionError):
            activate_warehouse(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh1.id, repository=self.repo)
        with self.assertRaises(WarehousePermissionError):
            activate_warehouse(actor=self.staff_a, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh1.id, repository=self.repo)
        with self.assertRaises(WarehousePermissionError):
            get_warehouse(actor=self.owner_b, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh1.id, repository=self.repo)

        # Activate wh1; same vendor case-insensitive duplicate wh2 rejected with exact message!
        activate_warehouse(actor=self.admin, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh1.id, repository=self.repo)
        with self.assertRaises(WarehouseConflictError) as dup_err:
            activate_warehouse(actor=self.admin, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh2.id, repository=self.repo)
        self.assertEqual(str(dup_err.exception), DUPLICATE_WAREHOUSE_MESSAGE)

        # Different vendor CAN activate same warehouse label!
        activate_warehouse(actor=self.admin, vendor_id=self.reg_b.vendor.pk, warehouse_id=wh_b.id, repository=self.repo)

        # Verified address is immutable; replace_warehouse creates new PENDING site.
        with self.assertRaises(WarehouseConflictError):
            update_warehouse(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh1.id, city="Mumbai", kms=self.kms, repository=self.repo)
        wh3 = replace_warehouse(
            actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, old_warehouse_id=wh1.id,
            label="Mumbai Hub", contact_name="Priya", contact_phone="+919876543210",
            address_line1="Plot 99", city="Mumbai", region="MH", postal_code="400001", country="IN",
            pickup=True, returns=False, kms=self.kms, repository=self.repo,
        )
        activate_warehouse(actor=self.admin, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh3.id, repository=self.repo)

        # Default pickup & return assignment (same warehouse allowed for both; returns=False denied for return default).
        set_default_pickup_warehouse(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh1.id, repository=self.repo)
        set_default_return_warehouse(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh1.id, repository=self.repo)
        with self.assertRaises(WarehouseConflictError):
            set_default_return_warehouse(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh3.id, repository=self.repo)

        # Masked retrieval succeeds with audit; fails closed if audit fails.
        dto = get_warehouse(
            actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh1.id,
            kms=self.kms, include_masked_details=True, audit_recorder=self.audit, repository=self.repo,
        )
        self.assertEqual(dto.contact.contact_phone_masked, "+********3210")
        with self.assertRaises(AuditRecordingError):
            get_warehouse(
                actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh1.id,
                kms=self.kms, include_masked_details=True, audit_recorder=DisabledEvidenceAuditRecorder(), repository=self.repo,
            )

        # Concurrent default pickup assignment leaves exactly one default pickup.
        from django.db import connections

        def assign(wid):
            try:
                set_default_pickup_warehouse(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, warehouse_id=wid, repository=self.repo)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(assign, [wh1.id, wh3.id, wh1.id, wh3.id]))
        defaults = [w for w in list_vendor_warehouses(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, repository=self.repo) if w.default_pickup]
        self.assertEqual(len(defaults), 1)

        # Deactivating default clears BOTH default flags atomically (no invented fallback).
        set_default_pickup_warehouse(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh1.id, repository=self.repo)
        deactivate_warehouse(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh1.id, repository=self.repo)
        self.assertIsNone(get_default_pickup_warehouse(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, repository=self.repo))
        self.assertIsNone(get_default_return_warehouse(actor=self.owner_a, vendor_id=self.reg_a.vendor.pk, repository=self.repo))

        # Reject pending warehouse (admin-only).
        rejected = reject_warehouse(actor=self.admin, vendor_id=self.reg_a.vendor.pk, warehouse_id=wh2.id, reason_code="ADDRESS_UNVERIFIABLE", repository=self.repo)
        self.assertEqual(rejected.state, WarehouseState.REJECTED)
