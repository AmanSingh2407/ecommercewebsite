"""Freeze document review metadata once a VendorDocument is VERIFIED or REJECTED."""

from django.db import migrations


FORWARD = """
CREATE OR REPLACE FUNCTION mv_evidence_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    revision_state text;
    parent_id uuid;
BEGIN
    IF TG_OP = 'INSERT' THEN
        parent_id := NEW.kyc_id;
    ELSE
        parent_id := OLD.kyc_id;
    END IF;
    -- Serialize evidence changes with submission and final review.
    SELECT state INTO revision_state FROM vendors_vendorkyc WHERE id = parent_id FOR UPDATE;
    IF revision_state IS NULL OR revision_state NOT IN ('DRAFT','SUBMITTED','REVIEWING')
       OR (TG_OP <> 'UPDATE' AND revision_state <> 'DRAFT') THEN
        RAISE EXCEPTION 'Evidence set is frozen' USING ERRCODE = '23514';
    END IF;
    IF TG_OP = 'INSERT' THEN
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' THEN
        IF TG_TABLE_NAME = 'vendors_vendordocument' AND OLD.state <> 'REJECTED' THEN
            RAISE EXCEPTION 'Only failed draft attachments can be removed' USING ERRCODE = '23514';
        END IF;
        RETURN OLD;
    END IF;
    IF (OLD.id, OLD.kyc_id, OLD.created_at) IS DISTINCT FROM (NEW.id, NEW.kyc_id, NEW.created_at) THEN
        RAISE EXCEPTION 'Evidence cannot be reassigned' USING ERRCODE = '23514';
    END IF;
    IF TG_TABLE_NAME = 'vendors_vendordocument' THEN
        IF (OLD.kind, OLD.object_ref, OLD.digest, OLD.media_type, OLD.byte_size)
           IS DISTINCT FROM (NEW.kind, NEW.object_ref, NEW.digest, NEW.media_type, NEW.byte_size)
           OR (NEW.state <> OLD.state AND NOT (
               (OLD.state = 'QUARANTINED' AND NEW.state IN ('CLEAN','REJECTED')) OR
               (OLD.state = 'CLEAN' AND NEW.state IN ('VERIFIED','REJECTED'))
           ))
           OR (OLD.state IN ('VERIFIED','REJECTED') AND
               (OLD.rejection_reason, OLD.reviewed_by_id, OLD.reviewed_at)
               IS DISTINCT FROM (NEW.rejection_reason, NEW.reviewed_by_id, NEW.reviewed_at)) THEN
            RAISE EXCEPTION 'Invalid document change' USING ERRCODE = '23514';
        END IF;
    ELSE
        IF (OLD.holder_cipher, OLD.number_cipher, OLD.number_match, OLD.routing_cipher)
           IS DISTINCT FROM (NEW.holder_cipher, NEW.number_cipher, NEW.number_match, NEW.routing_cipher)
           AND (revision_state <> 'DRAFT' OR NEW.state <> 'PENDING') THEN
            RAISE EXCEPTION 'Invalid beneficiary change' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;
"""

REVERSE = """
CREATE OR REPLACE FUNCTION mv_evidence_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    revision_state text;
    parent_id uuid;
BEGIN
    IF TG_OP = 'INSERT' THEN
        parent_id := NEW.kyc_id;
    ELSE
        parent_id := OLD.kyc_id;
    END IF;
    SELECT state INTO revision_state FROM vendors_vendorkyc WHERE id = parent_id FOR UPDATE;
    IF revision_state IS NULL OR revision_state NOT IN ('DRAFT','SUBMITTED','REVIEWING')
       OR (TG_OP <> 'UPDATE' AND revision_state <> 'DRAFT') THEN
        RAISE EXCEPTION 'Evidence set is frozen' USING ERRCODE = '23514';
    END IF;
    IF TG_OP = 'INSERT' THEN
        RETURN NEW;
    END IF;
    IF TG_OP = 'DELETE' THEN
        IF TG_TABLE_NAME = 'vendors_vendordocument' AND OLD.state <> 'REJECTED' THEN
            RAISE EXCEPTION 'Only failed draft attachments can be removed' USING ERRCODE = '23514';
        END IF;
        RETURN OLD;
    END IF;
    IF (OLD.id, OLD.kyc_id, OLD.created_at) IS DISTINCT FROM (NEW.id, NEW.kyc_id, NEW.created_at) THEN
        RAISE EXCEPTION 'Evidence cannot be reassigned' USING ERRCODE = '23514';
    END IF;
    IF TG_TABLE_NAME = 'vendors_vendordocument' THEN
        IF (OLD.kind, OLD.object_ref, OLD.digest, OLD.media_type, OLD.byte_size)
           IS DISTINCT FROM (NEW.kind, NEW.object_ref, NEW.digest, NEW.media_type, NEW.byte_size)
           OR (NEW.state <> OLD.state AND NOT (
               (OLD.state = 'QUARANTINED' AND NEW.state IN ('CLEAN','REJECTED')) OR
               (OLD.state = 'CLEAN' AND NEW.state IN ('VERIFIED','REJECTED'))
           )) THEN
            RAISE EXCEPTION 'Invalid document change' USING ERRCODE = '23514';
        END IF;
    ELSE
        IF (OLD.holder_cipher, OLD.number_cipher, OLD.number_match, OLD.routing_cipher)
           IS DISTINCT FROM (NEW.holder_cipher, NEW.number_cipher, NEW.number_match, NEW.routing_cipher)
           AND (revision_state <> 'DRAFT' OR NEW.state <> 'PENDING') THEN
            RAISE EXCEPTION 'Invalid beneficiary change' USING ERRCODE = '23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;
"""


class PostgreSQLOnly(migrations.RunSQL):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_backwards(app_label, schema_editor, from_state, to_state)


class Migration(migrations.Migration):
    dependencies = [("vendors", "0003_manager_review_corrections")]
    operations = [PostgreSQLOnly([FORWARD], [REVERSE])]
