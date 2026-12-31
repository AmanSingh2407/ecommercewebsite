"""Additive MediaAsset FKs & PostgreSQL integrity triggers for VendorDocument & VendorBankAccount (SPA-12G)."""

import django.db.models.deletion
from django.db import migrations, models

_FORWARD_SQL = """
CREATE OR REPLACE FUNCTION vendors_document_media_asset_guard()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_vendor_id uuid;
    v_owner_scope text;
    v_owner_vendor_id uuid;
    v_purpose text;
    v_visibility text;
    v_storage_zone text;
    v_processing_status text;
    v_scan_status text;
    v_sanitized boolean;
    v_sha256 text;
    v_byte_size bigint;
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.media_asset_id IS NOT NULL
       AND NEW.media_asset_id IS DISTINCT FROM OLD.media_asset_id THEN
        RAISE EXCEPTION 'VendorDocument media_asset link is immutable once set.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.media_asset_id IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT vendor_id INTO v_vendor_id FROM vendors_vendorkyc WHERE id = NEW.kyc_id;
    SELECT owner_scope, owner_vendor_id, purpose, visibility, storage_zone,
           processing_status, scan_status, sanitized, sha256_digest, byte_size
      INTO v_owner_scope, v_owner_vendor_id, v_purpose, v_visibility, v_storage_zone,
           v_processing_status, v_scan_status, v_sanitized, v_sha256, v_byte_size
      FROM media_assets_mediaasset
     WHERE id = NEW.media_asset_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Referenced KYC MediaAsset does not exist.'
            USING ERRCODE = 'foreign_key_violation';
    END IF;

    IF v_owner_scope <> 'VENDOR'
       OR v_owner_vendor_id IS DISTINCT FROM v_vendor_id
       OR v_purpose <> 'KYC_DOCUMENT'
       OR v_visibility <> 'PRIVATE'
       OR v_storage_zone <> 'CLEAN'
       OR v_processing_status <> 'READY'
       OR v_scan_status <> 'CLEAN'
       OR v_sanitized IS NOT FALSE
       OR v_sha256 IS DISTINCT FROM NEW.digest
       OR v_byte_size IS DISTINCT FROM NEW.byte_size THEN
        RAISE EXCEPTION 'KYC document MediaAsset violates ownership, original-byte preservation, or integrity invariants.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    RETURN NEW;
END;
$$;

REVOKE EXECUTE ON FUNCTION vendors_document_media_asset_guard() FROM PUBLIC;

DROP TRIGGER IF EXISTS vendors_document_media_asset_guard_trg ON vendors_vendordocument;
CREATE TRIGGER vendors_document_media_asset_guard_trg
BEFORE INSERT OR UPDATE OF media_asset_id ON vendors_vendordocument
FOR EACH ROW EXECUTE FUNCTION vendors_document_media_asset_guard();

CREATE OR REPLACE FUNCTION vendors_bank_media_asset_guard()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_vendor_id uuid;
    v_owner_scope text;
    v_owner_vendor_id uuid;
    v_purpose text;
    v_visibility text;
    v_storage_zone text;
    v_processing_status text;
    v_scan_status text;
    v_sanitized boolean;
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.evidence_media_asset_id IS NOT NULL
       AND NEW.evidence_media_asset_id IS DISTINCT FROM OLD.evidence_media_asset_id THEN
        RAISE EXCEPTION 'VendorBankAccount evidence_media_asset link is immutable once set.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF NEW.evidence_media_asset_id IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT vendor_id INTO v_vendor_id FROM vendors_vendorkyc WHERE id = NEW.kyc_id;
    SELECT owner_scope, owner_vendor_id, purpose, visibility, storage_zone,
           processing_status, scan_status, sanitized
      INTO v_owner_scope, v_owner_vendor_id, v_purpose, v_visibility, v_storage_zone,
           v_processing_status, v_scan_status, v_sanitized
      FROM media_assets_mediaasset
     WHERE id = NEW.evidence_media_asset_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Referenced bank evidence MediaAsset does not exist.'
            USING ERRCODE = 'foreign_key_violation';
    END IF;

    IF v_owner_scope <> 'VENDOR'
       OR v_owner_vendor_id IS DISTINCT FROM v_vendor_id
       OR v_purpose <> 'BANK_DOCUMENT'
       OR v_visibility <> 'PRIVATE'
       OR v_storage_zone <> 'CLEAN'
       OR v_processing_status <> 'READY'
       OR v_scan_status <> 'CLEAN'
       OR v_sanitized IS NOT FALSE THEN
        RAISE EXCEPTION 'Bank evidence MediaAsset violates ownership, original-byte preservation, or integrity invariants.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    RETURN NEW;
END;
$$;

REVOKE EXECUTE ON FUNCTION vendors_bank_media_asset_guard() FROM PUBLIC;

DROP TRIGGER IF EXISTS vendors_bank_media_asset_guard_trg ON vendors_vendorbankaccount;
CREATE TRIGGER vendors_bank_media_asset_guard_trg
BEFORE INSERT OR UPDATE OF evidence_media_asset_id ON vendors_vendorbankaccount
FOR EACH ROW EXECUTE FUNCTION vendors_bank_media_asset_guard();
"""

_REVERSE_SQL = """
DROP TRIGGER IF EXISTS vendors_bank_media_asset_guard_trg ON vendors_vendorbankaccount;
DROP FUNCTION IF EXISTS vendors_bank_media_asset_guard();
DROP TRIGGER IF EXISTS vendors_document_media_asset_guard_trg ON vendors_vendordocument;
DROP FUNCTION IF EXISTS vendors_document_media_asset_guard();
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
        ("vendors", "0008_store_media_assets"),
        ("media_assets", "0002_postgresql_integrity"),
    ]

    operations = [
        migrations.AddField(
            model_name="vendordocument",
            name="media_asset",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="vendor_documents",
                to="media_assets.mediaasset",
            ),
        ),
        migrations.AddField(
            model_name="vendorbankaccount",
            name="evidence_media_asset",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="vendor_bank_accounts",
                to="media_assets.mediaasset",
            ),
        ),
        PostgreSQLOnly(sql=_FORWARD_SQL, reverse_sql=_REVERSE_SQL),
    ]
