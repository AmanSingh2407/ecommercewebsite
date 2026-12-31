"""PostgreSQL append-only & delete-protection triggers for media_assets (SPA-12B)."""

from django.db import migrations

_SQL_UP = """
CREATE OR REPLACE FUNCTION media_audit_event_immutable()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'MediaAuditEvent rows are append-only and cannot be modified or deleted.'
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$;

REVOKE EXECUTE ON FUNCTION media_audit_event_immutable() FROM PUBLIC;

DROP TRIGGER IF EXISTS media_audit_event_no_update_delete ON media_assets_mediaauditevent;
CREATE TRIGGER media_audit_event_no_update_delete
BEFORE UPDATE OR DELETE ON media_assets_mediaauditevent
FOR EACH ROW EXECUTE FUNCTION media_audit_event_immutable();

CREATE OR REPLACE FUNCTION media_asset_no_delete()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'MediaAsset rows cannot be deleted directly; transition to DISPOSED instead.'
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$;

REVOKE EXECUTE ON FUNCTION media_asset_no_delete() FROM PUBLIC;

DROP TRIGGER IF EXISTS media_asset_no_delete_trg ON media_assets_mediaasset;
CREATE TRIGGER media_asset_no_delete_trg
BEFORE DELETE ON media_assets_mediaasset
FOR EACH ROW EXECUTE FUNCTION media_asset_no_delete();
"""

_SQL_DOWN = """
DROP TRIGGER IF EXISTS media_asset_no_delete_trg ON media_assets_mediaasset;
DROP FUNCTION IF EXISTS media_asset_no_delete();
DROP TRIGGER IF EXISTS media_audit_event_no_update_delete ON media_assets_mediaauditevent;
DROP FUNCTION IF EXISTS media_audit_event_immutable();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("media_assets", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=_SQL_UP, reverse_sql=_SQL_DOWN),
    ]
