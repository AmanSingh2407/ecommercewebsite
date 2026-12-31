"""Focused security integration tests for warehouses/security.py (MV-1E.3).

Uses synthetic data only and requires no database writes.
"""

from __future__ import annotations

from uuid import uuid4

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from core.security import (
    AccessPurpose,
    AuditRecordingError,
    DecryptionError,
    DisabledEvidenceAuditRecorder,
    EncryptionError,
    InMemoryEvidenceAuditRecorder,
    InMemoryTestKeyProvider,
    ScopedRoleAuthorizer,
    SensitiveAccessDeniedError,
    SensitiveAccessRequest,
    generate_ephemeral_test_key,
)
from warehouses.models import Warehouse
from warehouses.security import (
    ADDRESS_FIELDS,
    CONTACT_FIELDS,
    MODEL_WAREHOUSE,
    PERM_REVEAL_ADDRESS,
    PERM_REVEAL_CONTACT,
    decrypt_warehouse_field,
    encrypt_address_line1,
    encrypt_address_line2,
    encrypt_contact_name,
    encrypt_contact_phone,
    encrypt_warehouse_sensitive_fields,
    get_masked_warehouse_contact,
    mask_warehouse_address,
    mask_warehouse_contact,
    reveal_warehouse_address,
    reveal_warehouse_contact,
)


def _wh_request(
    *,
    vendor_id,
    warehouse_id,
    permission,
    fields,
    purpose=AccessPurpose.FULFILLMENT_DISPATCH,
    permissions=None,
    authenticated=True,
    actor_vendor_ids=frozenset(),
    allow_vendor_self_view=False,
    reason_code="DISPATCH_LOOKUP",
) -> SensitiveAccessRequest:
    perms = frozenset({permission}) if permissions is None else permissions
    return SensitiveAccessRequest(
        actor_id=uuid4(),
        actor_is_authenticated=authenticated,
        vendor_id=vendor_id,
        target_model=MODEL_WAREHOUSE,
        record_id=warehouse_id,
        field_names=fields,
        purpose=purpose,
        reason_code=reason_code,
        required_permission=permission,
        permissions=perms,
        actor_vendor_ids=actor_vendor_ids,
        allow_vendor_self_view=allow_vendor_self_view,
    )


# Warehouse Security Integration Tests
class WarehouseSecurityIntegrationTests(SimpleTestCase):
    def setUp(self):
        self.kek = generate_ephemeral_test_key(app_env="development")
        self.kms = InMemoryTestKeyProvider({1: self.kek}, current_version=1, app_env="development")
        self.authorizer = ScopedRoleAuthorizer()
        self.audit = InMemoryEvidenceAuditRecorder()
        self.vendor_id = uuid4()
        self.other_vendor_id = uuid4()
        self.warehouse_id = uuid4()

    def test_encrypt_and_authorized_reveal_round_trip(self):
        bundle = encrypt_warehouse_sensitive_fields(
            contact_name="Priya Sharma",
            contact_phone="+91 98765 43210",
            address_line1="Plot 42, Industrial Park",
            address_line2="Block B, Floor 2",
            vendor_id=self.vendor_id,
            warehouse_id=self.warehouse_id,
            kms=self.kms,
        )

        contact_req = _wh_request(vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, permission=PERM_REVEAL_CONTACT, fields=CONTACT_FIELDS)
        contact = reveal_warehouse_contact(
            contact_name_cipher=bundle.contact_name,
            contact_phone_cipher=bundle.contact_phone,
            vendor_id=self.vendor_id,
            warehouse_id=self.warehouse_id,
            request=contact_req,
            kms=self.kms,
            authorizer=self.authorizer,
            audit_recorder=self.audit,
        )
        self.assertEqual(contact.contact_name, "Priya Sharma")
        self.assertEqual(contact.contact_phone, "+91 98765 43210")
        self.assertNotIn("Priya", repr(contact))
        self.assertNotIn("98765", repr(contact))

        addr_req = _wh_request(vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, permission=PERM_REVEAL_ADDRESS, fields=ADDRESS_FIELDS)
        addr = reveal_warehouse_address(
            address_line1_cipher=bundle.address_line1,
            address_line2_cipher=bundle.address_line2,
            vendor_id=self.vendor_id,
            warehouse_id=self.warehouse_id,
            request=addr_req,
            kms=self.kms,
            authorizer=self.authorizer,
            audit_recorder=self.audit,
        )
        self.assertEqual(addr.address_line1, "Plot 42, Industrial Park")
        self.assertEqual(addr.address_line2, "Block B, Floor 2")
        self.assertNotIn("Plot 42", repr(addr))
        self.assertEqual(len(self.audit.events), 2)

        # Optional blank address_line2 normalizes to None.
        self.assertIsNone(encrypt_address_line2("   ", vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, kms=self.kms))
        with self.assertRaises(EncryptionError):
            encrypt_contact_phone("123", vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, kms=self.kms)

    def test_masking_helpers_and_masked_contact_reveal(self):
        masked_contact = mask_warehouse_contact(contact_name="Priya Sharma", contact_phone="+91 98765 43210")
        self.assertEqual(masked_contact.contact_name_masked, "P**** S*****")
        self.assertEqual(masked_contact.contact_phone_masked, "+********3210")

        masked_addr = mask_warehouse_address(address_line1="Plot 42, Industrial Park", address_line2=None)
        self.assertNotIn("Plot", masked_addr.address_line1_masked)
        self.assertNotIn("42", masked_addr.address_line1_masked)
        self.assertIsNone(masked_addr.address_line2_masked)

        name_c = encrypt_contact_name("Priya Sharma", vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, kms=self.kms)
        phone_c = encrypt_contact_phone("+91 98765 43210", vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, kms=self.kms)
        req = _wh_request(vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, permission=PERM_REVEAL_CONTACT, fields=CONTACT_FIELDS)
        masked = get_masked_warehouse_contact(
            contact_name_cipher=name_c, contact_phone_cipher=phone_c,
            vendor_id=self.vendor_id, warehouse_id=self.warehouse_id,
            request=req, kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit,
        )
        self.assertEqual(masked.contact_phone_masked, "+********3210")

    def test_cross_vendor_record_and_field_context_rejected(self):
        addr_c = encrypt_address_line1("Secret Street 99", vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, kms=self.kms)

        # Cross-vendor request blocked before decryption.
        cross_req = _wh_request(vendor_id=self.other_vendor_id, warehouse_id=self.warehouse_id, permission=PERM_REVEAL_ADDRESS, fields=frozenset({"address_line1"}))
        with self.assertRaises(SensitiveAccessDeniedError):
            decrypt_warehouse_field(ciphertext=addr_c, vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, field="address_line1", request=cross_req, kms=self.kms, authorizer=self.authorizer)

        # Cross-vendor AAD fails GCM auth.
        with self.assertRaises(DecryptionError):
            decrypt_warehouse_field(ciphertext=addr_c, vendor_id=self.other_vendor_id, warehouse_id=self.warehouse_id, field="address_line1", request=cross_req, kms=self.kms, authorizer=self.authorizer)

        # Wrong warehouse record fails GCM auth.
        other_wh = uuid4()
        other_wh_req = _wh_request(vendor_id=self.vendor_id, warehouse_id=other_wh, permission=PERM_REVEAL_ADDRESS, fields=frozenset({"address_line1"}))
        with self.assertRaises(DecryptionError):
            decrypt_warehouse_field(ciphertext=addr_c, vendor_id=self.vendor_id, warehouse_id=other_wh, field="address_line1", request=other_wh_req, kms=self.kms, authorizer=self.authorizer)

        # Wrong field name fails GCM auth.
        line2_req = _wh_request(vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, permission=PERM_REVEAL_ADDRESS, fields=frozenset({"address_line2"}))
        with self.assertRaises(DecryptionError):
            decrypt_warehouse_field(ciphertext=addr_c, vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, field="address_line2", request=line2_req, kms=self.kms, authorizer=self.authorizer)

    def test_authorization_audit_and_write_guards(self):
        canary = "Secret Dock 777"
        addr_c = encrypt_address_line1(canary, vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, kms=self.kms)
        req = _wh_request(vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, permission=PERM_REVEAL_ADDRESS, fields=frozenset({"address_line1"}))

        # Default deny when authorizer omitted.
        with self.assertRaises(SensitiveAccessDeniedError) as err:
            decrypt_warehouse_field(ciphertext=addr_c, vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, field="address_line1", request=req, kms=self.kms)
        self.assertNotIn(canary, str(err.exception))

        # Wrong permission (contact perm cannot reveal address).
        contact_only_req = _wh_request(vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, permission=PERM_REVEAL_CONTACT, fields=frozenset({"address_line1"}))
        with self.assertRaises(SensitiveAccessDeniedError):
            decrypt_warehouse_field(ciphertext=addr_c, vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, field="address_line1", request=contact_only_req, kms=self.kms, authorizer=self.authorizer)

        # Vendor self-view works ONLY for owning vendor.
        own_self_req = _wh_request(
            vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, permission=PERM_REVEAL_ADDRESS,
            fields=frozenset({"address_line1"}), purpose=AccessPurpose.VENDOR_SELF_VIEW,
            permissions=frozenset(), actor_vendor_ids=frozenset({str(self.vendor_id)}), allow_vendor_self_view=True,
        )
        self.assertEqual(
            decrypt_warehouse_field(ciphertext=addr_c, vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, field="address_line1", request=own_self_req, kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit),
            canary,
        )

        # Audit failure fails closed.
        with self.assertRaises(AuditRecordingError):
            decrypt_warehouse_field(
                ciphertext=addr_c, vendor_id=self.vendor_id, warehouse_id=self.warehouse_id, field="address_line1",
                request=req, kms=self.kms, authorizer=self.authorizer, audit_recorder=DisabledEvidenceAuditRecorder(),
            )

        # SensitiveSchemaOnly and ProtectedQuerySet remain intact on Warehouse.
        wh = Warehouse()
        with self.assertRaises(ValidationError):
            wh.save()
        with self.assertRaises(ValidationError):
            wh.save_base()
        with self.assertRaises(ValidationError):
            wh.delete()
        with self.assertRaises(ValidationError):
            Warehouse.objects.update(label="blocked")
