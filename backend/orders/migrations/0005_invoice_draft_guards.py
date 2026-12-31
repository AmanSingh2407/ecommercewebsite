from django.db import migrations


def install(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("""
        CREATE FUNCTION public.inv_draft_only() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_TABLE_NAME = 'orders_invoiceitem' THEN
                IF EXISTS (SELECT 1 FROM public.orders_invoice
                           WHERE id = NEW.invoice_id AND status = 'DRAFT'
                           AND NOT is_legal_tax_invoice AND issue_date IS NULL) THEN
                    RETURN NEW;
                END IF;
            ELSIF TG_TABLE_NAME = 'orders_invoice' AND TG_OP = 'INSERT' THEN
                IF NEW.status = 'DRAFT' AND NOT NEW.is_legal_tax_invoice AND NEW.issue_date IS NULL THEN
                    RETURN NEW;
                END IF;
            END IF;
            RAISE EXCEPTION 'Only draft preparation is enabled' USING ERRCODE = '23514';
        END $$;
        REVOKE ALL ON FUNCTION public.inv_draft_only() FROM PUBLIC;
        CREATE TRIGGER inv_draft_header BEFORE INSERT OR UPDATE ON public.orders_invoice
            FOR EACH ROW EXECUTE FUNCTION public.inv_draft_only();
        CREATE TRIGGER inv_draft_line BEFORE INSERT ON public.orders_invoiceitem
            FOR EACH ROW EXECUTE FUNCTION public.inv_draft_only();
        CREATE TRIGGER inv_sequence_disabled BEFORE INSERT OR UPDATE OR DELETE ON public.orders_invoicenumbersequence
            FOR EACH ROW EXECUTE FUNCTION public.inv_draft_only();
        """, params=None)


def remove(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("""
        DROP TRIGGER inv_draft_header ON public.orders_invoice;
        DROP TRIGGER inv_draft_line ON public.orders_invoiceitem;
        DROP TRIGGER inv_sequence_disabled ON public.orders_invoicenumbersequence;
        DROP FUNCTION public.inv_draft_only();
        """, params=None)


class Migration(migrations.Migration):
    dependencies = [("orders", "0004_gst_invoices_coupon_fields")]
    operations = [migrations.RunPython(install, remove)]
