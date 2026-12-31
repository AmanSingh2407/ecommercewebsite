"""PostgreSQL invariants not expressible as single-row Django constraints."""

from django.db import migrations


FORWARD = """
ALTER TABLE vendors_vendorstatushistory ADD CONSTRAINT vendor_history_revision_owner
    FOREIGN KEY (vendor_id, kyc_id) REFERENCES vendors_vendorkyc (vendor_id, id);

CREATE FUNCTION mv_require_owner() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    seller uuid;
    lifecycle text;
BEGIN
    IF TG_TABLE_NAME = 'vendors_vendor' THEN
        seller := NEW.id;
    ELSE
        seller := NEW.vendor_id;
    END IF;
    SELECT status INTO lifecycle FROM vendors_vendor WHERE id = seller FOR UPDATE;
    -- The partial unique index already enforces the upper bound.
    IF lifecycle <> 'CLOSED' AND NOT EXISTS (
        SELECT 1 FROM vendors_vendormembership
        WHERE vendor_id = seller AND role = 'OWNER' AND revoked_at IS NULL
    ) THEN
        RAISE EXCEPTION 'A non-closed vendor requires a current owner' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER vendor_owner_at_commit
AFTER INSERT OR UPDATE OF status, id ON vendors_vendor
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION mv_require_owner();

CREATE CONSTRAINT TRIGGER membership_owner_at_commit
AFTER UPDATE OF revoked_at ON vendors_vendormembership
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
WHEN (OLD.role = 'OWNER' AND OLD.revoked_at IS NULL)
EXECUTE FUNCTION mv_require_owner();

CREATE FUNCTION mv_membership_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' OR OLD.revoked_at IS NOT NULL
       OR (NEW.id, NEW.vendor_id, NEW.user_id, NEW.role, NEW.created_at)
          IS DISTINCT FROM (OLD.id, OLD.vendor_id, OLD.user_id, OLD.role, OLD.created_at) THEN
        RAISE EXCEPTION 'Preserve membership periods' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER membership_period BEFORE UPDATE OR DELETE ON vendors_vendormembership
FOR EACH ROW EXECUTE FUNCTION mv_membership_guard();

CREATE FUNCTION mv_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'This record is append-only' USING ERRCODE = '23514';
END $$;
CREATE TRIGGER vendor_history_append BEFORE UPDATE OR DELETE ON vendors_vendorstatushistory
FOR EACH ROW EXECUTE FUNCTION mv_append_only();
CREATE TRIGGER seller_terms_append BEFORE UPDATE OR DELETE ON vendors_selleragreement
FOR EACH ROW EXECUTE FUNCTION mv_append_only();
CREATE TRIGGER seller_acceptance_append BEFORE UPDATE OR DELETE ON vendors_selleragreementacceptance
FOR EACH ROW EXECUTE FUNCTION mv_append_only();

CREATE FUNCTION mv_revision_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' OR OLD.state NOT IN ('DRAFT','SUBMITTED','REVIEWING')
       OR (OLD.id, OLD.vendor_id, OLD.revision, OLD.created_at)
          IS DISTINCT FROM (NEW.id, NEW.vendor_id, NEW.revision, NEW.created_at) THEN
        RAISE EXCEPTION 'Preserve revision history' USING ERRCODE = '23514';
    END IF;
    IF OLD.state <> 'DRAFT' AND
       (OLD.legal_name, OLD.trade_name, OLD.constitution, OLD.pan_cipher, OLD.pan_match,
        OLD.tax_path, OLD.tax_id_cipher, OLD.submitted_at)
       IS DISTINCT FROM
       (NEW.legal_name, NEW.trade_name, NEW.constitution, NEW.pan_cipher, NEW.pan_match,
        NEW.tax_path, NEW.tax_id_cipher, NEW.submitted_at) THEN
        RAISE EXCEPTION 'Submitted profile is frozen' USING ERRCODE = '23514';
    END IF;
    IF NEW.state <> OLD.state AND NOT (
        (OLD.state = 'DRAFT' AND NEW.state IN ('SUBMITTED','WITHDRAWN')) OR
        (OLD.state = 'SUBMITTED' AND NEW.state IN ('REVIEWING','WITHDRAWN')) OR
        (OLD.state = 'REVIEWING' AND NEW.state IN ('APPROVED','REJECTED','CHANGES_REQUESTED'))
    ) THEN
        RAISE EXCEPTION 'Invalid revision transition' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER kyc_revision_freeze BEFORE UPDATE OR DELETE ON vendors_vendorkyc
FOR EACH ROW EXECUTE FUNCTION mv_revision_guard();

CREATE FUNCTION mv_evidence_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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
CREATE TRIGGER kyc_document_freeze BEFORE INSERT OR UPDATE OR DELETE ON vendors_vendordocument
FOR EACH ROW EXECUTE FUNCTION mv_evidence_guard();
CREATE TRIGGER kyc_bank_freeze BEFORE INSERT OR UPDATE OR DELETE ON vendors_vendorbankaccount
FOR EACH ROW EXECUTE FUNCTION mv_evidence_guard();
"""

REVERSE = """
DROP TRIGGER kyc_bank_freeze ON vendors_vendorbankaccount;
DROP TRIGGER kyc_document_freeze ON vendors_vendordocument;
DROP FUNCTION mv_evidence_guard();
DROP TRIGGER kyc_revision_freeze ON vendors_vendorkyc;
DROP FUNCTION mv_revision_guard();
DROP TRIGGER seller_acceptance_append ON vendors_selleragreementacceptance;
DROP TRIGGER seller_terms_append ON vendors_selleragreement;
DROP TRIGGER vendor_history_append ON vendors_vendorstatushistory;
DROP FUNCTION mv_append_only();
DROP TRIGGER membership_period ON vendors_vendormembership;
DROP FUNCTION mv_membership_guard();
DROP TRIGGER membership_owner_at_commit ON vendors_vendormembership;
DROP TRIGGER vendor_owner_at_commit ON vendors_vendor;
DROP FUNCTION mv_require_owner();
ALTER TABLE vendors_vendorstatushistory DROP CONSTRAINT vendor_history_revision_owner;
"""


class PostgreSQLOnly(migrations.RunSQL):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_backwards(app_label, schema_editor, from_state, to_state)


class Migration(migrations.Migration):
    dependencies = [("vendors", "0001_initial")]
    operations = [PostgreSQLOnly([FORWARD], [REVERSE])]
