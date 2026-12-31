"""Focused security integration tests for vendors/security.py (MV-1E.3).

Uses synthetic data only and requires no database writes.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from core.security import (
    AccessPurpose,
    AuditRecordingError,
    BlindIndexService,
    DecryptionError,
    DefaultDenyAuthorizer,
    DisabledEvidenceAuditRecorder,
    EncryptionError,
    INDEX_TOTAL_BYTES,
    InMemoryEvidenceAuditRecorder,
    InMemoryTestKeyProvider,
    IndexPurpose,
    KeyConfigurationError,
    LookupKeyRing,
    MatchingError,
    MatchingScope,
    ScopedRoleAuthorizer,
    SensitiveAccessDeniedError,
    SensitiveAccessRequest,
    generate_ephemeral_test_key,
    get_kms_provider,
    match_digests_equal,
)
from vendors.models import VendorBankAccount, VendorDocument, VendorKYC, VendorStatusHistory
from vendors.security import (
    BANK_ENCRYPTED_FIELDS,
    MODEL_VENDOR_BANK_ACCOUNT,
    MODEL_VENDOR_KYC,
    PERM_REVEAL_BANK,
    PERM_REVEAL_KYC,
    build_evidence_accessed_event,
    build_evidence_disposed_event,
    compute_bank_match_candidates,
    compute_pan_match_candidates,
    decrypt_bank_field,
    decrypt_kyc_field,
    encrypt_bank_account_bundle,
    encrypt_bank_holder,
    encrypt_ifsc,
    encrypt_legal_name,
    encrypt_pan_bundle,
    encrypt_tax_identifier,
    get_masked_bank_summary,
    get_masked_kyc_summary,
    mask_bank_account_fields,
    mask_kyc_fields,
)


def _kyc_request(
    *,
    vendor_id,
    kyc_id,
    fields=frozenset({"legal_name", "pan_cipher", "tax_id_cipher"}),
    purpose=AccessPurpose.KYC_REVIEW,
    permissions=frozenset({PERM_REVEAL_KYC}),
    actor_id=None,
    authenticated=True,
    actor_vendor_ids=frozenset(),
    allow_vendor_self_view=False,
    reason_code="KYC_REVIEW_CHECK",
) -> SensitiveAccessRequest:
    return SensitiveAccessRequest(
        actor_id=actor_id or uuid4(),
        actor_is_authenticated=authenticated,
        vendor_id=vendor_id,
        target_model=MODEL_VENDOR_KYC,
        record_id=kyc_id,
        field_names=fields,
        purpose=purpose,
        reason_code=reason_code,
        required_permission=PERM_REVEAL_KYC,
        permissions=permissions,
        actor_vendor_ids=actor_vendor_ids,
        allow_vendor_self_view=allow_vendor_self_view,
        kyc_id=kyc_id,
    )


def _bank_request(
    *,
    vendor_id,
    bank_account_id,
    fields=BANK_ENCRYPTED_FIELDS,
    purpose=AccessPurpose.BANK_VERIFICATION,
    permissions=frozenset({PERM_REVEAL_BANK}),
    actor_id=None,
    authenticated=True,
    actor_vendor_ids=frozenset(),
    allow_vendor_self_view=False,
    reason_code="BANK_VERIFICATION_CHECK",
) -> SensitiveAccessRequest:
    return SensitiveAccessRequest(
        actor_id=actor_id or uuid4(),
        actor_is_authenticated=authenticated,
        vendor_id=vendor_id,
        target_model=MODEL_VENDOR_BANK_ACCOUNT,
        record_id=bank_account_id,
        field_names=fields,
        purpose=purpose,
        reason_code=reason_code,
        required_permission=PERM_REVEAL_BANK,
        permissions=permissions,
        actor_vendor_ids=actor_vendor_ids,
        allow_vendor_self_view=allow_vendor_self_view,
    )


# Vendor Security Integration Tests
class VendorSecurityIntegrationTests(SimpleTestCase):
    def setUp(self):
        self.kek_v1 = generate_ephemeral_test_key(app_env="development")
        self.pan_v1 = generate_ephemeral_test_key(app_env="development")
        self.pan_v2 = generate_ephemeral_test_key(app_env="development")
        self.bank_v1 = generate_ephemeral_test_key(app_env="development")
        self.bank_v2 = generate_ephemeral_test_key(app_env="development")

        self.kms = InMemoryTestKeyProvider({1: self.kek_v1}, current_version=1, app_env="development")
        self.pan_ring = LookupKeyRing(IndexPurpose.PAN, {1: self.pan_v1, 2: self.pan_v2}, current_version=2)
        self.bank_ring = LookupKeyRing(IndexPurpose.BANK_ACCOUNT, {1: self.bank_v1, 2: self.bank_v2}, current_version=2)
        self.blind_index = BlindIndexService(
            pan_keys=self.pan_ring,
            bank_keys=self.bank_ring,
            encryption_keys=(self.kek_v1,),
        )
        self.authorizer = ScopedRoleAuthorizer()
        self.audit = InMemoryEvidenceAuditRecorder()

        self.vendor_id = uuid4()
        self.other_vendor_id = uuid4()
        self.kyc_id = uuid4()
        self.bank_id = uuid4()

    def test_kyc_fields_encrypt_decrypt_round_trip(self):
        legal_cipher = encrypt_legal_name("Acme Synthetic Traders Pvt Ltd", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms)
        pan_pair = encrypt_pan_bundle("abcde1234f", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms, blind_index=self.blind_index)
        gstin_cipher = encrypt_tax_identifier("GSTIN", "27abcde1234f1z5", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms)
        enrol_cipher = encrypt_tax_identifier("ENROLMENT", "enr20260001ab", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms)
        exempt_cipher = encrypt_tax_identifier("EXEMPT", None, vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms)

        self.assertIsNone(exempt_cipher)
        self.assertEqual(len(pan_pair.match_index), INDEX_TOTAL_BYTES)

        req = _kyc_request(vendor_id=self.vendor_id, kyc_id=self.kyc_id)
        self.assertEqual(
            decrypt_kyc_field(ciphertext=legal_cipher, vendor_id=self.vendor_id, kyc_id=self.kyc_id, field="legal_name", request=req, kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit),
            "Acme Synthetic Traders Pvt Ltd",
        )
        self.assertEqual(
            decrypt_kyc_field(ciphertext=pan_pair.cipher, vendor_id=self.vendor_id, kyc_id=self.kyc_id, field="pan_cipher", request=req, kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit),
            "ABCDE1234F",
        )
        self.assertEqual(
            decrypt_kyc_field(ciphertext=gstin_cipher, vendor_id=self.vendor_id, kyc_id=self.kyc_id, field="tax_id_cipher", request=req, kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit),
            "27ABCDE1234F1Z5",
        )
        self.assertEqual(
            decrypt_kyc_field(ciphertext=enrol_cipher, vendor_id=self.vendor_id, kyc_id=self.kyc_id, field="tax_id_cipher", request=req, kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit),
            "ENR20260001AB",
        )
        self.assertEqual(len(self.audit.events), 4)
        self.assertTrue(all(ev.event == "EVIDENCE_ACCESSED" for ev in self.audit.events))

        # Invalid tax_path / exempt with identifier rejected.
        with self.assertRaises(EncryptionError):
            encrypt_tax_identifier("EXEMPT", "27ABCDE1234F1Z5", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms)
        with self.assertRaises(EncryptionError):
            encrypt_tax_identifier("GSTIN", "NOTAGSTIN", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms)

    def test_bank_fields_encrypt_decrypt_and_leading_zero_matching(self):
        holder_cipher = encrypt_bank_holder("Synthetic Holder Name", vendor_id=self.vendor_id, bank_account_id=self.bank_id, kms=self.kms)
        bundle = encrypt_bank_account_bundle("hdfc0001234", "001234567890", vendor_id=self.vendor_id, bank_account_id=self.bank_id, kms=self.kms, blind_index=self.blind_index)
        ifsc_cipher = encrypt_ifsc("hdfc0001234", vendor_id=self.vendor_id, bank_account_id=self.bank_id, kms=self.kms)

        req = _bank_request(vendor_id=self.vendor_id, bank_account_id=self.bank_id)
        self.assertEqual(
            decrypt_bank_field(ciphertext=holder_cipher, vendor_id=self.vendor_id, bank_account_id=self.bank_id, field="holder_cipher", request=req, kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit),
            "Synthetic Holder Name",
        )
        self.assertEqual(
            decrypt_bank_field(ciphertext=bundle.number_cipher, vendor_id=self.vendor_id, bank_account_id=self.bank_id, field="number_cipher", request=req, kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit),
            "001234567890",
        )
        self.assertEqual(
            decrypt_bank_field(ciphertext=bundle.routing_cipher, vendor_id=self.vendor_id, bank_account_id=self.bank_id, field="routing_cipher", request=req, kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit),
            "HDFC0001234",
        )
        self.assertEqual(
            decrypt_bank_field(ciphertext=ifsc_cipher, vendor_id=self.vendor_id, bank_account_id=self.bank_id, field="routing_cipher", request=req, kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit),
            "HDFC0001234",
        )

        # Matching candidates preserve leading zeros and include active + retired versions.
        candidates_with_zeros = compute_bank_match_candidates("HDFC0001234", "001234567890", blind_index=self.blind_index)
        candidates_no_zeros = compute_bank_match_candidates("HDFC0001234", "1234567890", blind_index=self.blind_index)
        self.assertIn(bundle.number_match, candidates_with_zeros)
        self.assertFalse(any(match_digests_equal(bundle.number_match, c) for c in candidates_no_zeros))

    def test_pan_matching_rotation_and_scope(self):
        pair = encrypt_pan_bundle("ABCDE1234F", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms, blind_index=self.blind_index)
        candidates = compute_pan_match_candidates("  abcde1234f  ", blind_index=self.blind_index)
        self.assertEqual(len(candidates), 2)
        self.assertIn(pair.match_index, candidates)

        # Vendor-scoped blind index prevents matching across different vendors.
        scoped = BlindIndexService(
            pan_keys=self.pan_ring,
            bank_keys=self.bank_ring,
            encryption_keys=(self.kek_v1,),
            pan_scope=MatchingScope.VENDOR_SCOPED,
        )
        pair_a = encrypt_pan_bundle("ABCDE1234F", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms, blind_index=scoped)
        other_candidates = compute_pan_match_candidates("ABCDE1234F", blind_index=scoped, vendor_id=self.other_vendor_id)
        self.assertFalse(any(match_digests_equal(pair_a.match_index, c) for c in other_candidates))

        with self.assertRaises(MatchingError):
            encrypt_pan_bundle("INVALID-PAN", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms, blind_index=self.blind_index)

    def test_wrong_vendor_record_and_field_context_rejected(self):
        pan_cipher = encrypt_pan_bundle("ABCDE1234F", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms, blind_index=self.blind_index).cipher

        # Cross-vendor request rejected before decryption.
        cross_vendor_req = _kyc_request(vendor_id=self.other_vendor_id, kyc_id=self.kyc_id)
        with self.assertRaises(SensitiveAccessDeniedError):
            decrypt_kyc_field(ciphertext=pan_cipher, vendor_id=self.vendor_id, kyc_id=self.kyc_id, field="pan_cipher", request=cross_vendor_req, kms=self.kms, authorizer=self.authorizer)

        # Cross-vendor ciphertext with valid request for other_vendor fails GCM AAD.
        with self.assertRaises(DecryptionError):
            decrypt_kyc_field(ciphertext=pan_cipher, vendor_id=self.other_vendor_id, kyc_id=self.kyc_id, field="pan_cipher", request=cross_vendor_req, kms=self.kms, authorizer=self.authorizer)

        # Wrong record_id ciphertext fails GCM AAD.
        other_kyc = uuid4()
        other_kyc_req = _kyc_request(vendor_id=self.vendor_id, kyc_id=other_kyc)
        with self.assertRaises(DecryptionError):
            decrypt_kyc_field(ciphertext=pan_cipher, vendor_id=self.vendor_id, kyc_id=other_kyc, field="pan_cipher", request=other_kyc_req, kms=self.kms, authorizer=self.authorizer)

        # Wrong field name fails GCM AAD.
        with self.assertRaises(DecryptionError):
            decrypt_kyc_field(ciphertext=pan_cipher, vendor_id=self.vendor_id, kyc_id=self.kyc_id, field="legal_name", request=_kyc_request(vendor_id=self.vendor_id, kyc_id=self.kyc_id), kms=self.kms, authorizer=self.authorizer)

        # Request missing requested field is denied.
        narrow_req = _kyc_request(vendor_id=self.vendor_id, kyc_id=self.kyc_id, fields=frozenset({"legal_name"}))
        with self.assertRaises(SensitiveAccessDeniedError):
            decrypt_kyc_field(ciphertext=pan_cipher, vendor_id=self.vendor_id, kyc_id=self.kyc_id, field="pan_cipher", request=narrow_req, kms=self.kms, authorizer=self.authorizer)

    def test_masked_responses_hide_sensitive_values(self):
        masked_kyc = mask_kyc_fields(legal_name="Acme Synthetic Ltd", pan="ABCDE1234F", tax_path="GSTIN", tax_identifier="27ABCDE1234F1Z5")
        self.assertEqual(masked_kyc.pan_masked, "******234F")
        self.assertEqual(masked_kyc.tax_id_masked, "************1Z5")
        self.assertNotIn("ABCDE1234F", masked_kyc.tax_id_masked)

        masked_bank = mask_bank_account_fields(holder_name="Ramesh Kumar", account_number="001234567890", routing_code="HDFC0001234")
        self.assertEqual(masked_bank.account_number_masked, "********7890")
        self.assertEqual(masked_bank.ifsc_masked, "*******1234")

        # Authorized masked summary helpers decrypt internally and return masked data only.
        legal_c = encrypt_legal_name("Acme Synthetic Ltd", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms)
        pan_c = encrypt_pan_bundle("ABCDE1234F", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms, blind_index=self.blind_index).cipher
        gstin_c = encrypt_tax_identifier("GSTIN", "27ABCDE1234F1Z5", vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms)
        summary = get_masked_kyc_summary(
            legal_name_cipher=legal_c, pan_cipher=pan_c, tax_path="GSTIN", tax_id_cipher=gstin_c,
            vendor_id=self.vendor_id, kyc_id=self.kyc_id, request=_kyc_request(vendor_id=self.vendor_id, kyc_id=self.kyc_id),
            kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit,
        )
        self.assertEqual(summary.pan_masked, "******234F")
        self.assertEqual(summary.tax_id_masked, "************1Z5")

        holder_c = encrypt_bank_holder("Ramesh Kumar", vendor_id=self.vendor_id, bank_account_id=self.bank_id, kms=self.kms)
        bank_b = encrypt_bank_account_bundle("HDFC0001234", "001234567890", vendor_id=self.vendor_id, bank_account_id=self.bank_id, kms=self.kms, blind_index=self.blind_index)
        bank_summary = get_masked_bank_summary(
            holder_cipher=holder_c, number_cipher=bank_b.number_cipher, routing_cipher=bank_b.routing_cipher,
            vendor_id=self.vendor_id, bank_account_id=self.bank_id, request=_bank_request(vendor_id=self.vendor_id, bank_account_id=self.bank_id),
            kms=self.kms, authorizer=self.authorizer, audit_recorder=self.audit,
        )
        self.assertEqual(bank_summary.account_number_masked, "********7890")
        self.assertEqual(bank_summary.ifsc_masked, "*******1234")

    def test_unauthorized_access_audit_fail_closed_and_no_leakage(self):
        canary = "CANARY-PAN-ZZZPK9999Q"
        pan_cipher = encrypt_legal_name(canary, vendor_id=self.vendor_id, kyc_id=self.kyc_id, kms=self.kms)
        req = _kyc_request(vendor_id=self.vendor_id, kyc_id=self.kyc_id, fields=frozenset({"legal_name"}))

        # Default authorizer denies when omitted.
        with self.assertRaises(SensitiveAccessDeniedError) as err1:
            decrypt_kyc_field(ciphertext=pan_cipher, vendor_id=self.vendor_id, kyc_id=self.kyc_id, field="legal_name", request=req, kms=self.kms)
        self.assertNotIn(canary, str(err1.exception))

        # Unauthenticated or missing-permission actor denied.
        for bad_req in (
            _kyc_request(vendor_id=self.vendor_id, kyc_id=self.kyc_id, fields=frozenset({"legal_name"}), authenticated=False),
            _kyc_request(vendor_id=self.vendor_id, kyc_id=self.kyc_id, fields=frozenset({"legal_name"}), permissions=frozenset()),
            _kyc_request(vendor_id=self.vendor_id, kyc_id=self.kyc_id, fields=frozenset({"legal_name"}), purpose=AccessPurpose.VENDOR_SELF_VIEW, actor_vendor_ids=frozenset({str(self.other_vendor_id)}), allow_vendor_self_view=True),
        ):
            with self.assertRaises(SensitiveAccessDeniedError):
                decrypt_kyc_field(ciphertext=pan_cipher, vendor_id=self.vendor_id, kyc_id=self.kyc_id, field="legal_name", request=bad_req, kms=self.kms, authorizer=self.authorizer)

        # Disabled audit recorder fails closed before returning plaintext.
        with self.assertRaises(AuditRecordingError):
            decrypt_kyc_field(
                ciphertext=pan_cipher, vendor_id=self.vendor_id, kyc_id=self.kyc_id, field="legal_name",
                request=req, kms=self.kms, authorizer=self.authorizer, audit_recorder=DisabledEvidenceAuditRecorder(),
            )

        # Missing security configuration fails closed.
        with self.assertRaises(KeyConfigurationError):
            get_kms_provider(SimpleNamespace(APP_ENV="development", VENDOR_CRYPTO_ENABLED=False))

    def test_evidence_audit_events_and_write_guards_preserved(self):
        doc_id = uuid4()
        actor_id = uuid4()
        accessed = build_evidence_accessed_event(
            vendor_id=self.vendor_id, kyc_id=self.kyc_id, document_id=doc_id, actor_id=actor_id, reason_code="KYC_DOC_INSPECTION",
        )
        disposed = build_evidence_disposed_event(
            vendor_id=self.vendor_id, kyc_id=self.kyc_id, document_id=doc_id, actor_id=None, origin="SYSTEM", reason_code="RETENTION_EXPIRED",
        )
        self.assertEqual(accessed.to_history_payload(sequence=1)["event"], "EVIDENCE_ACCESSED")
        self.assertEqual(disposed.to_history_payload(sequence=2)["event"], "EVIDENCE_DISPOSED")
        self.assertIsNone(disposed.to_history_payload(sequence=2)["receipt_ref"])

        # VendorStatusHistory still blocks receipt_ref writes.
        hist = VendorStatusHistory(
            vendor_id=self.vendor_id, origin="SYSTEM", event="EVIDENCE_DISPOSED",
            reason="RETENTION_EXPIRED", receipt_ref="opaque_ref_123", operation_id=uuid4(), sequence=1,
        )
        with self.assertRaises(ValidationError):
            hist.clean()

        # SensitiveSchemaOnly guards remain intact on all sensitive vendor models.
        for instance in (VendorKYC(), VendorDocument(), VendorBankAccount()):
            with self.subTest(model=instance.__class__.__name__):
                with self.assertRaises(ValidationError):
                    instance.save()
                with self.assertRaises(ValidationError):
                    instance.save_base()
                with self.assertRaises(ValidationError):
                    instance.delete()
        with self.assertRaises(ValidationError):
            VendorKYC.objects.update(trade_name="blocked")
        with self.assertRaises(ValidationError):
            VendorBankAccount.objects.delete()
