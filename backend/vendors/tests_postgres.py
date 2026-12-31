"""PostgreSQL integrity tests. Only synthetic, non-identifying database fixtures.

Raw SQL exercises constraints independently of the schema-only application guards.
Random octets below are type fixtures, not encrypted data or usable credentials.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from secrets import token_bytes
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from accounts.models import User
from warehouses.models import Warehouse
from .models import (
    SellerAgreement, SellerAgreementAcceptance, Vendor, VendorBankAccount, VendorDocument,
    VendorKYC, VendorMembership, VendorStatusHistory,
)


def execute(sql, params=()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)


def insert(model, **fields):
    """Insert an isolated row using only known model columns and bound values."""
    fields.update(id=uuid4(), created_at=timezone.now(), updated_at=timezone.now())
    assert fields.keys() <= {f.column for f in model._meta.fields}
    columns = ", ".join(connection.ops.quote_name(k) for k in fields)
    values = ", ".join(["%s"] * len(fields))
    execute(f"INSERT INTO {model._meta.db_table} ({columns}) VALUES ({values})", list(fields.values()))
    return fields["id"]


# Seller Postgres Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity migrations")
class SellerPostgresTests(TransactionTestCase):
    def setUp(self):
        self.people = [User.objects.create(email=f"person{i}@example.invalid") for i in range(5)]
        self.a, self.b = self.business(0), self.business(1)

    def business(self, person):
        with transaction.atomic():
            vendor = Vendor.objects.create(
                store_name=f"Demo Store {person}",
                slug=f"demo-store-{person}-{uuid4().hex[:6]}",
                commission_rate=Decimal("10.00"),
            )
            self.member(vendor.id, person, "OWNER")
        return vendor.id

    def member(self, vendor, person, role):
        return insert(VendorMembership, vendor_id=vendor, user_id=self.people[person].pk, role=role)

    def rejected(self, code, action):
        with self.assertRaises(IntegrityError) as error:
            with transaction.atomic():
                action()
        self.assertEqual(error.exception.__cause__.sqlstate, code)

    def immutable(self, model, pk):
        table = model._meta.db_table
        self.rejected("23514", lambda: execute(
            f"UPDATE {table} SET updated_at=now() WHERE id=%s", [pk]))
        self.rejected("23514", lambda: execute(f"DELETE FROM {table} WHERE id=%s", [pk]))

    def race(self, action):
        barrier = Barrier(2, timeout=10)

        def worker(index):
            try:
                with transaction.atomic():
                    execute("SET LOCAL lock_timeout = '10s'")
                    barrier.wait()
                    action(index)
                return "ok"
            except IntegrityError as exc:
                return exc.__cause__.sqlstate
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(worker, [0, 1]), ["ok", "23505"])

    def test_concurrent_owner_slot(self):
        original = VendorMembership.objects.get(vendor_id=self.a)

        def transfer(index):
            # Both transactions act on the same original owner, never the successor.
            execute("""UPDATE vendors_vendormembership SET revoked_at=now()
                       WHERE id=%s AND revoked_at IS NULL""", [original.pk])
            self.member(self.a, 2 + index, "OWNER")

        self.race(transfer)
        self.assertEqual(VendorMembership.objects.filter(vendor_id=self.a, revoked_at=None).count(), 1)

    def test_concurrent_affiliation(self):
        self.race(lambda i: self.member([self.a, self.b][i], 2, "STAFF"))
        self.assertEqual(VendorMembership.objects.filter(user=self.people[2]).count(), 1)

    def test_owner_required_at_commit(self):
        self.rejected("23514", lambda: insert(Vendor, status="PENDING"))
        self.rejected("23514", lambda: execute(
            "UPDATE vendors_vendormembership SET revoked_at=now() WHERE vendor_id=%s", [self.a]))
        self.assertEqual(VendorMembership.objects.filter(vendor_id=self.a, revoked_at=None).count(), 1)

    def test_transfer_and_final_revocation(self):
        old = VendorMembership.objects.get(vendor_id=self.a)
        with transaction.atomic():
            execute("UPDATE vendors_vendormembership SET revoked_at=now() WHERE id=%s", [old.pk])
            self.member(self.a, 2, "OWNER")
        self.rejected("23514", lambda: execute(
            "UPDATE vendors_vendormembership SET revoked_at=NULL WHERE id=%s", [old.pk]))
        self.immutable(VendorMembership, old.pk)
        self.rejected("23514", lambda: execute(
            "UPDATE vendors_vendormembership SET user_id=%s WHERE vendor_id=%s", [self.people[4].pk, self.a]))

    def test_suspension_preserves_owner_and_closure_can_end_membership(self):
        execute("UPDATE vendors_vendor SET status='SUSPENDED' WHERE id=%s", [self.a])
        self.rejected("23514", lambda: execute(
            "UPDATE vendors_vendormembership SET revoked_at=now() WHERE vendor_id=%s", [self.a]))
        with transaction.atomic():
            execute("UPDATE vendors_vendor SET status='CLOSED' WHERE id=%s", [self.a])
            execute("UPDATE vendors_vendormembership SET revoked_at=now() WHERE vendor_id=%s", [self.a])
        self.assertFalse(VendorMembership.objects.filter(vendor_id=self.a, revoked_at=None).exists())

    def revision(self, number=1):
        return insert(VendorKYC, vendor_id=self.a, revision=number, state="DRAFT", identity_check="PENDING")

    def event(self, vendor, revision):
        return insert(VendorStatusHistory, vendor_id=vendor, kyc_id=revision, origin="SYSTEM",
                      event="REVISION_CREATED", sequence=1, operation_id=uuid4())

    def test_composite_fk_and_history(self):
        revision = self.revision()
        self.rejected("23503", lambda: self.event(self.b, revision))
        self.immutable(VendorStatusHistory, self.event(self.a, revision))

    def test_revision_integrity(self):
        self.rejected("23514", lambda: self.revision(0))
        pk = self.revision()
        self.rejected("23505", lambda: self.revision(2))
        self.rejected("23514", lambda: execute(
            "UPDATE vendors_vendorkyc SET vendor_id=%s WHERE id=%s", [self.b, pk]))
        execute("UPDATE vendors_vendorkyc SET state='WITHDRAWN' WHERE id=%s", [pk])
        self.rejected("23505", lambda: self.revision(1))
        self.revision(2)

    def test_evidence_freeze_and_review_transitions(self):
        pk = self.revision()
        doc = insert(VendorDocument, kyc_id=pk, kind="BUSINESS_PROOF", object_ref="fixture-proof",
                     digest="a"*64, media_type="application/pdf", byte_size=100, state="CLEAN")
        bank = insert(VendorBankAccount, kyc_id=pk, state="PENDING", holder_cipher=token_bytes(),
                      number_cipher=token_bytes(), number_match=token_bytes(), routing_cipher=token_bytes())
        execute("""UPDATE vendors_vendorkyc SET state='SUBMITTED', submitted_at=now(),
                   constitution='DEMO', legal_name=%s, pan_cipher=%s, pan_match=%s,
                   tax_path='GSTIN', tax_id_cipher=%s WHERE id=%s""",
                [token_bytes(), token_bytes(), token_bytes(), token_bytes(), pk])
        self.rejected("23514", lambda: execute(
            "UPDATE vendors_vendorbankaccount SET number_cipher=%s WHERE id=%s", [token_bytes(), bank]))
        self.rejected("23514", lambda: execute(
            "UPDATE vendors_vendordocument SET object_ref='changed' WHERE id=%s", [doc]))
        execute("UPDATE vendors_vendorkyc SET state='REVIEWING', reviewer_id=%s WHERE id=%s",
                [self.people[3].pk, pk])
        execute(
            "UPDATE vendors_vendordocument SET state='VERIFIED', reviewed_by_id=%s, reviewed_at=now() WHERE id=%s",
            [self.people[3].pk, doc],
        )
        # Decided document review audit fields are frozen even while KYC stays REVIEWING.
        self.rejected("23514", lambda: execute(
            "UPDATE vendors_vendordocument SET reviewed_by_id=%s WHERE id=%s",
            [self.people[4].pk, doc]))
        self.rejected("23514", lambda: execute(
            "UPDATE vendors_vendordocument SET rejection_reason='sneaky' WHERE id=%s", [doc]))
        execute("""UPDATE vendors_vendorbankaccount SET state='VERIFIED', checked_at=now(),
                   evidence_ref='test-receipt' WHERE id=%s""", [bank])
        execute("UPDATE vendors_vendorkyc SET state='APPROVED', identity_check='PASS' WHERE id=%s", [pk])
        for model, key in [(VendorKYC, pk), (VendorDocument, doc), (VendorBankAccount, bank)]:
            self.immutable(model, key)
        self.rejected("23514", lambda: insert(
            VendorDocument, kyc_id=pk, kind="PAN_PROOF", object_ref="late", digest="b"*64,
            media_type="image/png", byte_size=100, state="CLEAN"))

    def test_document_review_constraints_and_rejected_freeze(self):
        pk = self.revision()
        # Non-rejected cannot hold rejection_reason or reviewer
        self.rejected("23514", lambda: insert(
            VendorDocument, kyc_id=pk, kind="PAN_PROOF", object_ref="d-bad1", digest="1"*64,
            media_type="application/pdf", byte_size=50, state="CLEAN", rejection_reason="Bad"))
        self.rejected("23514", lambda: insert(
            VendorDocument, kyc_id=pk, kind="PAN_PROOF", object_ref="d-bad2", digest="2"*64,
            media_type="application/pdf", byte_size=50, state="CLEAN",
            reviewed_by_id=self.people[3].pk, reviewed_at=timezone.now()))
        # REJECTED requires nonblank trimmed reason, reviewer, and reviewed_at
        self.rejected("23514", lambda: insert(
            VendorDocument, kyc_id=pk, kind="PAN_PROOF", object_ref="d-bad3", digest="3"*64,
            media_type="application/pdf", byte_size=50, state="REJECTED",
            reviewed_by_id=self.people[3].pk, reviewed_at=timezone.now()))
        self.rejected("23514", lambda: insert(
            VendorDocument, kyc_id=pk, kind="PAN_PROOF", object_ref="d-bad4", digest="4"*64,
            media_type="application/pdf", byte_size=50, state="REJECTED",
            rejection_reason="   ", reviewed_by_id=self.people[3].pk, reviewed_at=timezone.now()))
        self.rejected("23514", lambda: insert(
            VendorDocument, kyc_id=pk, kind="PAN_PROOF", object_ref="d-bad5", digest="5"*64,
            media_type="application/pdf", byte_size=50, state="REJECTED",
            rejection_reason="Unreadable copy"))
        # Valid REJECTED document
        rej = insert(
            VendorDocument, kyc_id=pk, kind="PAN_PROOF", object_ref="d-ok", digest="6"*64,
            media_type="application/pdf", byte_size=50, state="REJECTED",
            rejection_reason="Unreadable copy", reviewed_by_id=self.people[3].pk, reviewed_at=timezone.now())
        # Trigger freezes rejection_reason / reviewed_by / reviewed_at even in DRAFT KYC
        self.rejected("23514", lambda: execute(
            "UPDATE vendors_vendordocument SET rejection_reason='Other reason' WHERE id=%s", [rej]))
        self.rejected("23514", lambda: execute(
            "UPDATE vendors_vendordocument SET reviewed_at=now() WHERE id=%s", [rej]))

    def test_vendor_store_identity_and_commission_constraints(self):
        with transaction.atomic():
            v1 = Vendor.objects.create(store_name="Alpha Store", slug="alpha-store", commission_rate=Decimal("0.00"))
            self.member(v1.id, 2, "OWNER")
        with transaction.atomic():
            v2 = Vendor.objects.create(store_name="Beta Store", slug="beta-store", commission_rate=Decimal("100.00"))
            self.member(v2.id, 3, "OWNER")
        # Duplicate slug rejected
        self.rejected("23505", lambda: execute(
            "UPDATE vendors_vendor SET slug='alpha-store' WHERE id=%s", [v2.id]))
        # Invalid slugs rejected
        for bad_slug in ("", "   ", "Alpha-Store", "alpha_store", "-alpha", "alpha-", "alpha--store"):
            self.rejected("23514", lambda: execute(
                "UPDATE vendors_vendor SET slug=%s WHERE id=%s", [bad_slug, v2.id]))
        # Blank or padded store_name rejected
        for bad_name in ("", "   ", " Beta"):
            self.rejected("23514", lambda: execute(
                "UPDATE vendors_vendor SET store_name=%s WHERE id=%s", [bad_name, v2.id]))
        # Commission out of range rejected
        for bad_rate in (Decimal("-0.01"), Decimal("100.01")):
            self.rejected("23514", lambda: execute(
                "UPDATE vendors_vendor SET commission_rate=%s WHERE id=%s", [bad_rate, v2.id]))

    def test_warehouse_country_and_duplicate_active_label(self):
        base = dict(vendor_id=self.a, contact_name=token_bytes(), contact_phone=token_bytes(),
                    address_line1=token_bytes(), city="C", region="R", postal_code="000000",
                    pickup=True, returns=False, default_pickup=False, default_return=False)
        # Invalid country codes rejected (23514 for CHECK, 22001 DataError for varchar(2) overflow)
        for bad_cc in ("in", "12", ""):
            self.rejected("23514", lambda cc=bad_cc: insert(
                Warehouse, label="BadCC", country=cc, state="PENDING", **base))
        with self.assertRaises(DataError) as err:
            with transaction.atomic():
                insert(Warehouse, label="BadCC", country="IND", state="PENDING", **base)
        self.assertEqual(err.exception.__cause__.sqlstate, "22001")
        # Blank / whitespace label rejected
        for bad_lbl in ("", "   "):
            self.rejected("23514", lambda l=bad_lbl: insert(
                Warehouse, label=l, country="IN", state="PENDING", **base))
        # Active warehouse on vendor A + same name on vendor B allowed
        insert(Warehouse, label="Main Hub", country="IN", state="ACTIVE",
               courier_location_ref="ref-123", **base)
        base_b = {**base, "vendor_id": self.b}
        insert(Warehouse, label="Main Hub", country="US", state="ACTIVE", **base_b)
        # Duplicate active on same vendor (exact, different case, padded, different country) rejected
        for dup_lbl, cc in (("Main Hub", "IN"), ("main hub", "IN"), ("  Main Hub  ", "IN"), ("main hub", "US")):
            self.rejected("23505", lambda l=dup_lbl, c=cc: insert(
                Warehouse, label=l, country=c, state="ACTIVE", **base))
        # Pending -> Active transition blocked by duplicate active name
        pend = insert(Warehouse, label="  MAIN HUB ", country="IN", state="PENDING", **base)
        self.rejected("23505", lambda: execute(
            "UPDATE warehouses_warehouse SET state='ACTIVE' WHERE id=%s", [pend]))

    def test_concurrent_warehouse_activation(self):
        base = dict(vendor_id=self.a, contact_name=token_bytes(), contact_phone=token_bytes(),
                    address_line1=token_bytes(), city="C", region="R", postal_code="000000",
                    pickup=True, returns=False, default_pickup=False, default_return=False, state="PENDING")
        p1 = insert(Warehouse, label="Race Hub", country="IN", **base)
        p2 = insert(Warehouse, label="  race hub ", country="US", **base)
        self.race(lambda i: execute(
            "UPDATE warehouses_warehouse SET state='ACTIVE' WHERE id=%s", [[p1, p2][i]]))
        self.assertEqual(Warehouse.objects.filter(vendor_id=self.a, state="ACTIVE").count(), 1)

    def test_timestamp_db_defaults_on_raw_insert(self):
        with transaction.atomic():
            vid = uuid4()
            execute("INSERT INTO vendors_vendor (id, status) VALUES (%s, 'PENDING')", [vid])
            execute("INSERT INTO vendors_vendormembership (id, vendor_id, user_id, role) VALUES (%s, %s, %s, 'OWNER')",
                    [uuid4(), vid, self.people[4].pk])
        with connection.cursor() as cur:
            cur.execute("SELECT created_at, updated_at FROM vendors_vendor WHERE id=%s", [vid])
            c, u = cur.fetchone()
            self.assertIsNotNone(c)
            self.assertIsNotNone(u)
            cur.execute("SELECT created_at, updated_at FROM vendors_vendormembership WHERE vendor_id=%s", [vid])
            mc, mu = cur.fetchone()
            self.assertIsNotNone(mc)
            self.assertIsNotNone(mu)
        # Check Django Now() database default (STATEMENT_TIMESTAMP() on PostgreSQL) on all 9 tables
        with connection.cursor() as cur:
            cur.execute("""
                SELECT count(*) FROM information_schema.columns
                WHERE table_schema='public'
                  AND (table_name LIKE 'vendors\\_%' ESCAPE '\\' OR table_name = 'warehouses_warehouse')
                  AND column_name IN ('created_at', 'updated_at')
                  AND column_default IS NOT NULL
                  AND lower(column_default) IN ('statement_timestamp()', 'current_timestamp')
            """)
            self.assertEqual(cur.fetchone()[0], 18)

    def test_terms_and_acceptance_append_only(self):
        terms = insert(SellerAgreement, effective_at=timezone.now()-timedelta(days=1),
                       version="fixture", object_ref="demo", digest="b"*64)
        owner = VendorMembership.objects.get(vendor_id=self.a)
        acceptance = insert(SellerAgreementAcceptance, agreement_id=terms, membership_id=owner.pk)
        self.immutable(SellerAgreementAcceptance, acceptance)
        self.immutable(SellerAgreement, terms)

    def site(self, seller, pickup, returns):
        return insert(Warehouse, vendor_id=seller, label="Demo", contact_name=token_bytes(),
                      contact_phone=token_bytes(), address_line1=token_bytes(), city="Demo",
                      region="Example", postal_code="000000", country="IN", pickup=True, returns=True,
                      default_pickup=pickup, default_return=returns, state="ACTIVE")

    def test_site_defaults_and_ownership(self):
        site = self.site(self.a, True, True)
        self.site(self.b, True, True)
        self.rejected("23505", lambda: self.site(self.a, True, False))
        self.rejected("23505", lambda: self.site(self.a, False, True))
        self.rejected("23514", lambda: execute(
            "UPDATE warehouses_warehouse SET vendor_id=%s WHERE id=%s", [self.b, site]))
        self.rejected("23514", lambda: execute(
            "UPDATE warehouses_warehouse SET city='Changed' WHERE id=%s", [site]))
        execute("""UPDATE warehouses_warehouse SET default_pickup=false,
                   default_return=false, state='INACTIVE' WHERE id=%s""", [site])
        self.rejected("23514", lambda: execute(
            "UPDATE warehouses_warehouse SET state='PENDING' WHERE id=%s", [site]))
        self.site(self.a, True, True)

    def test_guards_remain_enabled_on_postgresql(self):
        for model in (VendorKYC, VendorDocument, VendorBankAccount, Warehouse):
            with self.assertRaises(ValidationError):
                model.objects.create()
            with self.assertRaises(ValidationError):
                model.objects.all().update(id=uuid4())
