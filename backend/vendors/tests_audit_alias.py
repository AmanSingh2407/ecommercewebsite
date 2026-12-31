"""Unit tests for AuditAliasRouter, DATABASES['audit'] config, and advisory lock keys."""

from __future__ import annotations

from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from config.db_routers import AUDIT_DB_ALIAS, AuditAliasRouter, build_audit_database_config
from vendors.audit import VendorStatusHistoryAuditRecorder, compute_vendor_audit_lock_key
from core.security import AuditRecordingError


# Audit Alias Config Tests
class AuditAliasConfigTests(SimpleTestCase):
    def setUp(self):
        self.business_db = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": "ecom_db_test",
            "USER": "ecom_runtime",
            "PASSWORD": "business-secret-placeholder",
            "HOST": "127.0.0.1",
            "PORT": "5432",
        }

    def test_router_blocks_migrations_on_audit_alias_only(self):
        router = AuditAliasRouter()
        self.assertFalse(router.allow_migrate(AUDIT_DB_ALIAS, "vendors", "vendor"))
        self.assertFalse(router.allow_migrate(AUDIT_DB_ALIAS, "auth"))
        self.assertIsNone(router.allow_migrate("default", "vendors", "vendor"))
        self.assertIsNone(router.db_for_read(object))
        self.assertIsNone(router.db_for_write(object))
        self.assertIsNone(router.allow_relation(object, object))

    def test_disabled_by_default_returns_none(self):
        self.assertIsNone(
            build_audit_database_config(
                enabled=False,
                business_db=self.business_db,
                audit_user="",
                audit_password="",
            )
        )

    def test_valid_config_targets_same_db_with_separate_credentials(self):
        cfg = build_audit_database_config(
            enabled=True,
            business_db=self.business_db,
            audit_user="ecom_audit_writer",
            audit_password="audit-secret-placeholder",
            conn_max_age=0,
        )
        self.assertEqual(cfg["NAME"], "ecom_db_test")
        self.assertEqual(cfg["USER"], "ecom_audit_writer")
        self.assertEqual(cfg["HOST"], "127.0.0.1")
        self.assertFalse(cfg["ATOMIC_REQUESTS"])
        self.assertEqual(cfg["TEST"], {"MIRROR": "default"})

    def test_invalid_configs_fail_closed(self):
        # Missing password or user.
        with self.assertRaises(ImproperlyConfigured):
            build_audit_database_config(enabled=True, business_db=self.business_db, audit_user="ecom_audit_writer", audit_password="")
        with self.assertRaises(ImproperlyConfigured):
            build_audit_database_config(enabled=True, business_db=self.business_db, audit_user="", audit_password="pw")
        # Reused business DB user.
        with self.assertRaises(ImproperlyConfigured):
            build_audit_database_config(enabled=True, business_db=self.business_db, audit_user="ecom_runtime", audit_password="pw")
        # Mismatched DB name.
        with self.assertRaises(ImproperlyConfigured):
            build_audit_database_config(enabled=True, business_db=self.business_db, audit_user="ecom_audit_writer", audit_password="pw", audit_name="other_db")
        # Invalid timeout bounds on recorder.
        with self.assertRaises(AuditRecordingError):
            VendorStatusHistoryAuditRecorder(lock_timeout_ms=0)
        with self.assertRaises(AuditRecordingError):
            VendorStatusHistoryAuditRecorder(statement_timeout_ms=999999)

    def test_advisory_lock_key_deterministic_signed_int64(self):
        vid_a = uuid4()
        vid_b = uuid4()
        key_a1 = compute_vendor_audit_lock_key(vid_a)
        key_a2 = compute_vendor_audit_lock_key(vid_a)
        key_b = compute_vendor_audit_lock_key(vid_b)
        self.assertEqual(key_a1, key_a2)
        self.assertNotEqual(key_a1, key_b)
        self.assertTrue(-(2**63) <= key_a1 <= 2**63 - 1)
