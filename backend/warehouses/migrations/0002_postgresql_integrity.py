"""Retain stable site ownership and verified locations on PostgreSQL."""

from django.db import migrations


FORWARD = """
CREATE FUNCTION mv_site_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.state <> 'PENDING' THEN
            RAISE EXCEPTION 'Retire a reviewed warehouse instead' USING ERRCODE = '23514';
        END IF;
        RETURN OLD;
    END IF;
    IF (OLD.id, OLD.vendor_id, OLD.created_at) IS DISTINCT FROM (NEW.id, NEW.vendor_id, NEW.created_at)
       OR (OLD.state <> 'PENDING' AND NEW.state = 'PENDING')
       OR ((OLD.state <> 'PENDING' OR NEW.state = 'ACTIVE') AND
           (OLD.address_line1, OLD.address_line2, OLD.city, OLD.region, OLD.postal_code, OLD.country)
           IS DISTINCT FROM
           (NEW.address_line1, NEW.address_line2, NEW.city, NEW.region, NEW.postal_code, NEW.country)) THEN
        RAISE EXCEPTION 'Cannot reassign or relocate a verified site' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER warehouse_site_guard BEFORE UPDATE OR DELETE ON warehouses_warehouse
FOR EACH ROW EXECUTE FUNCTION mv_site_guard();
"""

REVERSE = """
DROP TRIGGER warehouse_site_guard ON warehouses_warehouse;
DROP FUNCTION mv_site_guard();
"""


class PostgreSQLOnly(migrations.RunSQL):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor == "postgresql":
            super().database_backwards(app_label, schema_editor, from_state, to_state)


class Migration(migrations.Migration):
    dependencies = [("warehouses", "0001_initial")]
    operations = [PostgreSQLOnly([FORWARD], [REVERSE])]
