"""Additive vendor storefront logo/banner MediaAsset FKs, audit events & PG integrity trigger (SPA-12F)."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

_EVENT_CHOICES = [
    ("SUBMITTED", "Submitted"),
    ("REVIEW_STARTED", "Review Started"),
    ("PAN_CHECKED", "Pan Checked"),
    ("TAX_CHECKED", "Tax Checked"),
    ("DOCUMENT_CHECKED", "Document Checked"),
    ("BANK_CHECKED", "Bank Checked"),
    ("APPROVED", "Approved"),
    ("CHANGES_REQUESTED", "Changes Requested"),
    ("REJECTED", "Rejected"),
    ("WITHDRAWN", "Withdrawn"),
    ("REVISION_CREATED", "Revision Created"),
    ("REGISTERED", "Registered"),
    ("MEMBER_GRANTED", "Member Granted"),
    ("MEMBER_REVOKED", "Member Revoked"),
    ("AGREEMENT_ACCEPTED", "Agreement Accepted"),
    ("SITE_CHANGED", "Site Changed"),
    ("ACTIVATED", "Activated"),
    ("HELD", "Held"),
    ("SUSPENDED", "Suspended"),
    ("REACTIVATED", "Reactivated"),
    ("CLOSED", "Closed"),
    ("EVIDENCE_ACCESSED", "Evidence Accessed"),
    ("EVIDENCE_DISPOSED", "Evidence Disposed"),
    ("STORE_PROFILE_UPDATED", "Store Profile Updated"),
    ("STORE_LOGO_UPDATED", "Store Logo Updated"),
    ("STORE_LOGO_REMOVED", "Store Logo Removed"),
    ("STORE_BANNER_UPDATED", "Store Banner Updated"),
    ("STORE_BANNER_REMOVED", "Store Banner Removed"),
    ("NOTIFICATION_PREFERENCES_UPDATED", "Notification Preferences Updated"),
    ("COUPON_CREATED", "Coupon Created"),
    ("COUPON_UPDATED", "Coupon Updated"),
    ("COUPON_ACTIVATED", "Coupon Activated"),
    ("COUPON_DEACTIVATED", "Coupon Deactivated"),
]
_EVENT_VALUES = [c[0] for c in _EVENT_CHOICES]

_FORWARD_SQL = """
CREATE OR REPLACE FUNCTION vendors_vendor_store_media_guard()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_owner_scope text;
    v_owner_vendor_id uuid;
    v_purpose text;
    v_visibility text;
    v_storage_zone text;
    v_processing_status text;
    v_scan_status text;
    v_sanitized boolean;
    v_check_id uuid;
    v_expected_purpose text;
    v_slot integer;
BEGIN
    FOR v_slot IN 1..2 LOOP
        IF v_slot = 1 THEN
            IF NEW.logo_asset_id IS NULL THEN CONTINUE; END IF;
            IF TG_OP = 'UPDATE' AND NEW.logo_asset_id IS NOT DISTINCT FROM OLD.logo_asset_id THEN
                CONTINUE;
            END IF;
            v_check_id := NEW.logo_asset_id;
            v_expected_purpose := 'STORE_LOGO';
        ELSE
            IF NEW.banner_asset_id IS NULL THEN CONTINUE; END IF;
            IF TG_OP = 'UPDATE' AND NEW.banner_asset_id IS NOT DISTINCT FROM OLD.banner_asset_id THEN
                CONTINUE;
            END IF;
            v_check_id := NEW.banner_asset_id;
            v_expected_purpose := 'STORE_BANNER';
        END IF;

        SELECT owner_scope, owner_vendor_id, purpose,
               visibility, storage_zone, processing_status, scan_status, sanitized
          INTO v_owner_scope, v_owner_vendor_id, v_purpose,
               v_visibility, v_storage_zone, v_processing_status, v_scan_status, v_sanitized
          FROM media_assets_mediaasset
         WHERE id = v_check_id;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'Referenced storefront MediaAsset does not exist.'
                USING ERRCODE = 'foreign_key_violation';
        END IF;

        IF v_owner_scope <> 'VENDOR'
           OR v_owner_vendor_id IS DISTINCT FROM NEW.id
           OR v_purpose <> v_expected_purpose
           OR v_visibility <> 'PRIVATE'
           OR v_storage_zone <> 'CLEAN'
           OR v_processing_status <> 'READY'
           OR v_scan_status <> 'CLEAN'
           OR v_sanitized IS NOT TRUE THEN
            RAISE EXCEPTION 'Storefront % asset violates ownership, purpose, or security readiness invariants.', v_expected_purpose
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
    END LOOP;

    RETURN NEW;
END;
$$;

REVOKE EXECUTE ON FUNCTION vendors_vendor_store_media_guard() FROM PUBLIC;

DROP TRIGGER IF EXISTS vendors_vendor_store_media_guard_trg ON vendors_vendor;
CREATE TRIGGER vendors_vendor_store_media_guard_trg
BEFORE INSERT OR UPDATE OF logo_asset_id, banner_asset_id ON vendors_vendor
FOR EACH ROW EXECUTE FUNCTION vendors_vendor_store_media_guard();
"""

_REVERSE_SQL = """
DROP TRIGGER IF EXISTS vendors_vendor_store_media_guard_trg ON vendors_vendor;
DROP FUNCTION IF EXISTS vendors_vendor_store_media_guard();
"""


class PostgreSQLOnly(migrations.RunSQL):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_backwards(app_label, schema_editor, from_state, to_state)


class Migration(migrations.Migration):
    dependencies = [
        ("vendors", "0007_coupon_audit_events"),
        ("media_assets", "0002_postgresql_integrity"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="vendor",
            name="logo_asset",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="store_logo_vendors",
                to="media_assets.mediaasset",
            ),
        ),
        migrations.AddField(
            model_name="vendor",
            name="logo_updated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="vendor",
            name="banner_asset",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="store_banner_vendors",
                to="media_assets.mediaasset",
            ),
        ),
        migrations.AddField(
            model_name="vendor",
            name="banner_updated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RemoveConstraint(
            model_name="vendorstatushistory",
            name="vendor_event_type",
        ),
        migrations.AlterField(
            model_name="vendorstatushistory",
            name="event",
            field=models.CharField(choices=_EVENT_CHOICES, max_length=32),
        ),
        migrations.AddConstraint(
            model_name="vendorstatushistory",
            constraint=models.CheckConstraint(
                condition=models.Q(("event__in", _EVENT_VALUES)),
                name="vendor_event_type",
            ),
        ),
        PostgreSQLOnly(sql=_FORWARD_SQL, reverse_sql=_REVERSE_SQL),
    ]
