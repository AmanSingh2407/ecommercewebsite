"""Additive account-scoped profile picture MediaAsset FK & PostgreSQL integrity trigger (SPA-12F)."""

import django.db.models.deletion
from django.db import migrations, models

_FORWARD_SQL = """
CREATE OR REPLACE FUNCTION accounts_user_profile_picture_guard()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_owner_scope text;
    v_owner_user_id bigint;
    v_owner_vendor_id uuid;
    v_purpose text;
    v_visibility text;
    v_storage_zone text;
    v_processing_status text;
    v_scan_status text;
    v_sanitized boolean;
BEGIN
    IF NEW.profile_picture_asset_id IS NULL THEN
        RETURN NEW;
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.profile_picture_asset_id IS NOT DISTINCT FROM OLD.profile_picture_asset_id THEN
        RETURN NEW;
    END IF;

    SELECT owner_scope, owner_user_id, owner_vendor_id, purpose,
           visibility, storage_zone, processing_status, scan_status, sanitized
      INTO v_owner_scope, v_owner_user_id, v_owner_vendor_id, v_purpose,
           v_visibility, v_storage_zone, v_processing_status, v_scan_status, v_sanitized
      FROM media_assets_mediaasset
     WHERE id = NEW.profile_picture_asset_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Referenced profile picture MediaAsset does not exist.'
            USING ERRCODE = 'foreign_key_violation';
    END IF;

    IF v_owner_scope <> 'USER'
       OR v_owner_user_id IS DISTINCT FROM NEW.id
       OR v_owner_vendor_id IS NOT NULL
       OR v_purpose <> 'PROFILE_PICTURE'
       OR v_visibility <> 'PRIVATE'
       OR v_storage_zone <> 'CLEAN'
       OR v_processing_status <> 'READY'
       OR v_scan_status <> 'CLEAN'
       OR v_sanitized IS NOT TRUE THEN
        RAISE EXCEPTION 'Profile picture asset violates ownership, purpose, or security readiness invariants.'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;

    RETURN NEW;
END;
$$;

REVOKE EXECUTE ON FUNCTION accounts_user_profile_picture_guard() FROM PUBLIC;

DROP TRIGGER IF EXISTS accounts_user_profile_picture_guard_trg ON accounts_user;
CREATE TRIGGER accounts_user_profile_picture_guard_trg
BEFORE INSERT OR UPDATE OF profile_picture_asset_id ON accounts_user
FOR EACH ROW EXECUTE FUNCTION accounts_user_profile_picture_guard();
"""

_REVERSE_SQL = """
DROP TRIGGER IF EXISTS accounts_user_profile_picture_guard_trg ON accounts_user;
DROP FUNCTION IF EXISTS accounts_user_profile_picture_guard();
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
        ("accounts", "0002_remove_membership_unique_user_tenant_membership_and_more"),
        ("media_assets", "0002_postgresql_integrity"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="profile_picture_asset",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="profile_picture_users",
                to="media_assets.mediaasset",
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="profile_picture_updated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        PostgreSQLOnly(sql=_FORWARD_SQL, reverse_sql=_REVERSE_SQL),
    ]
