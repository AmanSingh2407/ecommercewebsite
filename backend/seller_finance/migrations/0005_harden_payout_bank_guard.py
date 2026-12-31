"""Harden fin2_payout_bank_guard() to close FIN-GAP-01 (FIN-2A).

Enforces at the PostgreSQL BEFORE INSERT level on seller_finance_payoutrequest:
1. Bank account belongs to the payout's vendor (via VendorKYC).
2. VendorBankAccount.state = 'VERIFIED'.
3. VendorKYC.state = 'APPROVED' and not expired (valid_until IS NULL OR > clock_timestamp()).
4. Vendor.status = 'ACTIVE'.

Existing payout history and financial records remain completely unchanged.
"""

from django.db import migrations

FORWARD = """
CREATE OR REPLACE FUNCTION public.fin2_payout_bank_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM public.vendors_vendorbankaccount b
        JOIN public.vendors_vendorkyc k ON k.id = b.kyc_id
        JOIN public.vendors_vendor v ON v.id = k.vendor_id
        WHERE b.id = NEW.bank_account_id
          AND k.vendor_id = NEW.vendor_id
          AND b.state = 'VERIFIED'
          AND k.state = 'APPROVED'
          AND (k.valid_until IS NULL OR k.valid_until > clock_timestamp())
          AND v.status = 'ACTIVE'
    ) THEN
        RAISE EXCEPTION 'Payout requires an ACTIVE vendor, APPROVED non-expired KYC, and VERIFIED vendor-owned bank account'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

REVOKE ALL ON FUNCTION public.fin2_payout_bank_guard() FROM PUBLIC;
"""

REVERSE = """
CREATE OR REPLACE FUNCTION public.fin2_payout_bank_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM public.vendors_vendorbankaccount b
        JOIN public.vendors_vendorkyc k ON k.id = b.kyc_id
        WHERE b.id = NEW.bank_account_id AND k.vendor_id = NEW.vendor_id
    ) THEN
        RAISE EXCEPTION 'Payout bank reference is outside seller scope' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END $$;

REVOKE ALL ON FUNCTION public.fin2_payout_bank_guard() FROM PUBLIC;
"""


def install(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(FORWARD, params=None)


def uninstall(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(REVERSE, params=None)


class Migration(migrations.Migration):
    dependencies = [
        ("seller_finance", "0004_settlement_payout_guards"),
        ("vendors", "0009_document_bank_media_assets"),
    ]

    operations = [
        migrations.RunPython(install, uninstall),
    ]
