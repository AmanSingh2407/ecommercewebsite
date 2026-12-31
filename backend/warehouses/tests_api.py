"""JWT warehouse integration tests using real PostgreSQL constraints and test-only approvals."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import UUID

from django.core.cache import cache
from django.db import DatabaseError, IntegrityError, connection, connections, transaction
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from core.security import AuditRecordingError, decrypt_text
from core.security.kms import get_kms_provider
from vendors.models import VendorEvent, VendorStatusHistory
from vendors.services import add_vendor_staff, register_vendor
from vendors.tests_kyc_api import authenticated, key_spec
from warehouses.models import Warehouse
from warehouses.pg_repositories import PostgreSQLWarehouseRepository
from warehouses.security import build_warehouse_context
from warehouses.services import PERM_APPROVE_WAREHOUSE, activate_warehouse, create_warehouse, update_warehouse
from warehouses.tests_services import _grant_perm

BASE = "/api/v1/vendors/warehouses/"
SITE = dict(label="  North Hub  ", contact_name="Sample Contact", contact_phone="+919000000001",
            address_line1="123 Example Road", address_line2="Building Five", city="Delhi", region="Delhi",
            postal_code="110001", country="IN", pickup=True, returns=True)


# Warehouse API Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL warehouse triggers")
class WarehouseAPITests(TransactionTestCase):
    databases = {"default", "audit"} if "audit" in connections else {"default"}

    def setUp(self):
        cache.clear()
        self.enterContext(override_settings(
            VENDOR_SENSITIVE_WRITES_ENABLED=True, VENDOR_CRYPTO_ENABLED=True,
            VENDOR_KMS_PROVIDER="local_dev", VENDOR_KMS_DEV_KEYS=key_spec(), VENDOR_KMS_ACTIVE_VERSION=1,
        ))
        self.owner, self.other, self.staff, self.reviewer = [
            User.objects.create_user(email=f"wh-{name}@example.invalid", status="active",
                                     is_staff=name == "reviewer", password=key_spec())
            for name in ("owner", "other", "staff", "reviewer")
        ]
        _grant_perm(self.reviewer, PERM_APPROVE_WAREHOUSE)
        self.vendor = register_vendor(user=self.owner, store_name="Warehouse A", commission_rate=Decimal("10")).vendor
        self.second = register_vendor(user=self.other, store_name="Warehouse B", commission_rate=Decimal("10")).vendor
        add_vendor_staff(actor=self.owner, vendor_id=self.vendor.pk, staff_user=self.staff)
        self.client = authenticated(self.owner)
        self.foreign = authenticated(self.other)

    def call(self, method, expected, path="", data=None, client=None):
        action = getattr(client or self.client, method)
        result = action(BASE + path) if method in ("get", "delete") else action(
            BASE + path, data if data is not None else {}, format="json"
        )
        self.assertEqual(result.status_code, expected, result.data)
        for secret in ("vendor_id", "cipher", "courier_location_ref", SITE["contact_name"],
                       SITE["contact_phone"], SITE["address_line1"], SITE["address_line2"]):
            self.assertNotIn(secret, result.content.decode())
        return result.data

    def create(self, *, active=False, foreign=False, **changes):
        site = self.call("post", 201, data={**SITE, **changes}, client=self.foreign if foreign else self.client)
        self.assertEqual(site["state"], "PENDING")
        if active:
            activate_warehouse(actor=self.reviewer, vendor_id=(self.second if foreign else self.vendor).pk,
                               warehouse_id=UUID(site["id"]), repository=PostgreSQLWarehouseRepository())
        return site["id"]

    def test_create_edit_encryption_and_history(self):
        wid = self.create()
        row = Warehouse.objects.get(pk=wid)
        self.assertEqual(row.vendor_id, self.vendor.pk)
        self.assertEqual(row.label, "North Hub")
        self.assertFalse(row.default_pickup or row.default_return)
        for field in ("contact_name", "contact_phone", "address_line1", "address_line2"):
            data = bytes(getattr(row, field))
            self.assertNotIn(SITE[field].encode(), data)
            ctx = build_warehouse_context(vendor_id=row.vendor_id, warehouse_id=row.id, field=field)
            self.assertEqual(decrypt_text(data, context=ctx, kms=get_kms_provider()), SITE[field])
        changed = self.call("patch", 200, f"{wid}/", {"city": "Mumbai", "postal_code": "400001",
                                                      "address_line2": "", "label": "  West  "})
        self.assertEqual((changed["label"], changed["city"]), ("West", "Mumbai"))
        row.refresh_from_db()
        self.assertIsNone(row.address_line2)
        self.assertTrue(VendorStatusHistory.objects.filter(vendor=self.vendor, event=VendorEvent.SITE_CHANGED,
                                                           subject_id=wid, after="PENDING").exists())

    @skipUnless("audit" in connections, "Requires an independent disposable audit connection")
    def test_audited_masking(self):
        wid = self.create()
        detail = self.call("get", 200, f"{wid}/")
        self.assertEqual(detail["contact"]["contact_phone_masked"], "+********0001")
        self.assertEqual(detail["address"]["address_line1_masked"], "1** E****** R***")
        self.assertEqual(VendorStatusHistory.objects.filter(
            vendor=self.vendor, event=VendorEvent.EVIDENCE_ACCESSED).count(), 2)
        with patch("vendors.audit.VendorStatusHistoryAuditRecorder.record", side_effect=AuditRecordingError("offline")):
            self.call("get", 503, f"{wid}/")
        self.call("get", 404, f"{wid}/", client=self.foreign)

    def test_validation_and_gates(self):
        for changes in ({"country": "ZZ"}, {"country": "in"}, {"postal_code": "012345"},
                        {"postal_code": "1234"}, {"contact_phone": "12"}, {"contact_phone": "bad123456"},
                        {"label": "   "}, {"pickup": False, "returns": False}, {"contact_name": " "},
                        {"vendor_id": str(self.second.pk)}, {"default_pickup": True}, {"default_return": True},
                        {"state": "ACTIVE"}, {"reviewer_id": 1}, {"courier_location_ref": "sr_001"}):
            self.call("post", 400, data={**SITE, **changes})
        self.call("post", 400, data={})
        with override_settings(VENDOR_SENSITIVE_WRITES_ENABLED=False):
            self.call("post", 503, data=SITE)
        self.assertFalse(Warehouse.objects.exists())
        self.create(country="GB", postal_code="SW1A 1AA")

    def test_permissions_and_vendor_scope(self):
        self.call("get", 401, client=APIClient())
        wid = self.create(active=True)
        staff = authenticated(self.staff)
        self.assertEqual(self.call("get", 200, client=staff)["count"], 1)
        self.assertIsNone(self.call("get", 200, f"{wid}/", client=staff)["contact"])
        self.call("post", 403, data=SITE, client=staff)
        self.call("patch", 403, f"{wid}/", {"label": "Other"}, staff)
        self.call("post", 403, f"{wid}/deactivate/", client=staff)
        self.call("delete", 405, f"{wid}/")
        self.assertEqual(self.call("get", 200, client=self.foreign)["count"], 0)
        self.call("patch", 404, f"{wid}/", {"label": "Other"}, self.foreign)
        for action in ("set-default-pickup", "set-default-return", "deactivate", "replace"):
            self.call("post", 404, f"{wid}/{action}/", SITE if action == "replace" else {}, self.foreign)
        self.call("patch", 400, f"{wid}/", {"courier_location_ref": "sr_001"})
        self.call("post", 400, f"{wid}/set-default-return/", {"default_return": True})

    def test_internal_courier_reference_survives_owner_edit(self):
        trusted = dict(actor=self.owner, vendor_id=self.vendor.pk, kms=get_kms_provider(),
                       repository=PostgreSQLWarehouseRepository())
        row = create_warehouse(**trusted, **SITE, courier_location_ref="synthetic:original")
        update_warehouse(**trusted, warehouse_id=row.id, update_courier_ref=True,
                         courier_location_ref="synthetic:location-01")
        wid = row.id
        self.call("patch", 400, f"{wid}/", {"courier_location_ref": "other"})
        self.call("patch", 200, f"{wid}/", {"label": "Edited"})
        self.assertEqual(Warehouse.objects.get(pk=wid).courier_location_ref, "synthetic:location-01")

    def test_active_label_and_address_constraints(self):
        self.create(active=True)
        self.create(active=True, foreign=True, label="north hub")
        wid = self.create(active=True, label="East")
        conflict = self.call("patch", 409, f"{wid}/", {"label": "  nORTH hUb "})
        self.assertEqual(conflict["detail"], "Duplicate warehouse name.")
        self.call("patch", 409, f"{wid}/", {"address_line1": "New address"})
        self.call("patch", 409, f"{wid}/", {"city": "Mumbai"})
        for column, value in (("label", " NORTH HUB "), ("city", "Mumbai")):
            with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(f"UPDATE warehouses_warehouse SET {column}=%s WHERE id=%s", [value, wid])
        self.assertEqual(Warehouse.objects.get(pk=wid).label, "East")

    def test_defaults_and_deactivation(self):
        wid = self.create(active=True)
        alternate = self.create(active=True, label="Alternate")
        pickup = self.create(active=True, label="Pickup", returns=False)
        returns = self.create(active=True, label="Returns", pickup=False)
        self.call("post", 409, f"{pickup}/set-default-return/")
        self.call("post", 409, f"{returns}/set-default-pickup/")
        for kind in ("pickup", "return"):
            self.call("post", 200, f"{wid}/set-default-{kind}/")
            self.assertEqual(self.call("get", 200, f"default-{kind}/")["warehouse"]["id"], wid)
            with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(f"UPDATE warehouses_warehouse SET default_{kind}=true WHERE id=%s", [alternate])
        row = self.call("post", 200, f"{wid}/deactivate/")
        self.assertEqual(row["state"], "INACTIVE")
        self.assertFalse(row["default_pickup"] or row["default_return"])
        for kind in ("pickup", "return"):
            self.assertEqual(self.call("get", 200, f"default-{kind}/"), {"warehouse": None})
            self.call("post", 409, f"{wid}/set-default-{kind}/")
        self.call("post", 409, f"{wid}/deactivate/")

    def test_replace_rollback_and_history(self):
        wid = self.create(active=True)
        payload = dict(SITE, deactivate_old=True)
        before = VendorStatusHistory.objects.count()
        with patch.object(PostgreSQLWarehouseRepository, "transition_state", side_effect=DatabaseError()):
            self.call("post", 503, f"{wid}/replace/", payload)
        self.assertEqual(Warehouse.objects.count(), 1)
        self.assertEqual(VendorStatusHistory.objects.count(), before)
        self.assertEqual(Warehouse.objects.get(pk=wid).state, "ACTIVE")
        new = self.call("post", 201, f"{wid}/replace/", payload)
        self.assertNotEqual(new["id"], wid)
        self.assertEqual(new["state"], "PENDING")
        self.assertEqual(Warehouse.objects.get(pk=wid).state, "INACTIVE")
        self.assertTrue(VendorStatusHistory.objects.filter(event="SITE_CHANGED", subject_id=wid,
                                                           reason="SITE_REPLACED").exists())
        self.call("post", 409, f"{new['id']}/set-default-pickup/")

    def test_concurrent_defaults(self):
        ids = [self.create(active=True, label=label) for label in ("North", "South")]
        for kind in ("pickup", "return"):
            barrier = Barrier(2)

            def assign(wid):
                try:
                    client = authenticated(self.owner)
                    barrier.wait(timeout=10)
                    return client.post(f"{BASE}{wid}/set-default-{kind}/", {}, format="json").status_code
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(list(pool.map(assign, ids)), [200, 200])
            self.assertEqual(Warehouse.objects.filter(vendor=self.vendor, **{"default_" + kind: True}).count(), 1)

    def test_search_order_and_pagination(self):
        self.create(active=True, label="Beta", returns=False)
        self.create(label="Alpha", city="Mumbai", region="Maharashtra")
        first = self.call("get", 200, "?page_size=1&ordering=label")
        self.assertEqual((first["count"], first["results"][0]["label"]), (2, "Alpha"))
        self.assertTrue(first["next"])
        for query in ("search=maharashtra", "search=mUmbai", "search=Alpha", "state=PENDING&returns=true"):
            self.assertEqual(self.call("get", 200, "?" + query)["count"], 1)
        self.assertEqual(self.call("get", 200, "?pickup=true&returns=false")["results"][0]["label"], "Beta")
        self.assertEqual(self.call("get", 200, "?search=Sample")["count"], 0)
        self.call("get", 400, "?ordering=contact_name")
        self.call("get", 400, "?vendor_id=1")
