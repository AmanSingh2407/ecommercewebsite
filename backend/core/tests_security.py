"""Focused unit tests for core.security (MV-1E.2). No database access required."""

from __future__ import annotations

import base64
import hashlib
from io import BytesIO
import os
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
from uuid import uuid4

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase
from PIL import Image

from core.security import (
    ALG_AES_256_GCM,
    BlindIndexService,
    DecryptionError,
    DisabledMalwareScanner,
    EncryptionContext,
    EncryptionError,
    FORMAT_VERSION_1,
    FileValidationError,
    FileValidationPolicy,
    INDEX_TOTAL_BYTES,
    InMemoryTestKeyProvider,
    IndexPurpose,
    InvalidContextError,
    InvalidEnvelopeError,
    KeyConfigurationError,
    KeyUnavailableError,
    LocalDevKeyProvider,
    LocalPrivateStorageBackend,
    LookupKeyRing,
    MAX_PLAINTEXT_BYTES,
    MalwareScanError,
    MatchingError,
    MatchingScope,
    OPAQUE_REF_RE,
    PrivateStorageError,
    ScanResult,
    ScanStatus,
    StorageZone,
    decrypt_bytes,
    decrypt_text,
    encrypt_bytes,
    encrypt_text,
    generate_ephemeral_test_key,
    get_kms_provider,
    get_malware_scanner,
    get_private_storage_backend,
    inspect_envelope_version,
    mask_account_number,
    mask_gstin,
    mask_identity,
    mask_ifsc,
    mask_pan,
    mask_phone,
    match_digests_equal,
    parse_versioned_key_spec,
    rotate_envelope,
    validate_key_separation,
    validate_opaque_ref,
    validate_upload_bytes,
    validate_vendor_security_settings,
)


def _b64_key(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _make_minimal_pdf(*, extra_body: bytes = b"") -> bytes:
    return (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] >>\nendobj\n"
        + extra_body
        + b"xref\n0 4\n0000000000 65535 f \n"
        b"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n0\n%%EOF\n"
    )


def _make_image_bytes(fmt: str, size: tuple[int, int] = (16, 16)) -> bytes:
    buf = BytesIO()
    img = Image.new("RGB", size, color=(32, 96, 160))
    img.save(buf, format=fmt)
    return buf.getvalue()


# Envelope Encryption Tests
class EnvelopeEncryptionTests(SimpleTestCase):
    def setUp(self):
        self.key_v1 = generate_ephemeral_test_key(app_env="development")
        self.key_v2 = generate_ephemeral_test_key(app_env="development")
        self.kms = InMemoryTestKeyProvider({1: self.key_v1}, current_version=1, app_env="development")
        self.vendor_id = uuid4()
        self.record_id = uuid4()
        self.context = EncryptionContext(
            app="vendors",
            model="vendorkyc",
            vendor_id=self.vendor_id,
            record_id=self.record_id,
            field="pan_cipher",
        )

    def test_round_trip_text_and_bytes_and_fresh_nonces(self):
        secret = "ABCDE1234F-शर्मा"
        env_a = encrypt_text(secret, context=self.context, kms=self.kms)
        env_b = encrypt_text(secret, context=self.context, kms=self.kms)
        self.assertNotEqual(env_a, env_b)
        self.assertEqual(decrypt_text(env_a, context=self.context, kms=self.kms), secret)
        self.assertEqual(decrypt_text(env_b, context=self.context, kms=self.kms), secret)

        fmt_ver, alg_id, kek_ver = inspect_envelope_version(env_a)
        self.assertEqual((fmt_ver, alg_id, kek_ver), (FORMAT_VERSION_1, ALG_AES_256_GCM, 1))

        # Empty payload round-trips cleanly.
        empty_env = encrypt_bytes(b"", context=self.context, kms=self.kms)
        self.assertEqual(decrypt_bytes(empty_env, context=self.context, kms=self.kms), b"")

    def test_wrong_context_aad_rejected_on_every_dimension(self):
        envelope = encrypt_text("001234567890", context=self.context, kms=self.kms)
        wrong_contexts = [
            EncryptionContext(app="warehouses", model="vendorkyc", vendor_id=self.vendor_id, record_id=self.record_id, field="pan_cipher"),
            EncryptionContext(app="vendors", model="vendorbankaccount", vendor_id=self.vendor_id, record_id=self.record_id, field="pan_cipher"),
            EncryptionContext(app="vendors", model="vendorkyc", vendor_id=uuid4(), record_id=self.record_id, field="pan_cipher"),
            EncryptionContext(app="vendors", model="vendorkyc", vendor_id=self.vendor_id, record_id=uuid4(), field="pan_cipher"),
            EncryptionContext(app="vendors", model="vendorkyc", vendor_id=self.vendor_id, record_id=self.record_id, field="tax_id_cipher"),
            EncryptionContext(app="vendors", model="vendorkyc", vendor_id=self.vendor_id, record_id=self.record_id, field="pan_cipher", version=2),
        ]
        for wrong in wrong_contexts:
            with self.subTest(wrong=wrong):
                with self.assertRaises(DecryptionError):
                    decrypt_text(envelope, context=wrong, kms=self.kms)

    def test_ciphertext_tampering_and_malformed_envelopes_rejected(self):
        envelope = bytearray(encrypt_text("CANARY-SECRET-PAYLOAD-9876", context=self.context, kms=self.kms))
        # Flip bytes across header, wrapped DEK, nonce, ciphertext, and GCM tag.
        for idx in (0, 1, 5, 10, 40, len(envelope) - 1):
            tampered = bytearray(envelope)
            tampered[idx] ^= 0x01
            with self.subTest(idx=idx):
                with self.assertRaises(DecryptionError):
                    decrypt_text(bytes(tampered), context=self.context, kms=self.kms)

        # Truncated raises InvalidEnvelopeError; trailing byte fails GCM auth.
        with self.assertRaises(InvalidEnvelopeError):
            decrypt_bytes(bytes(envelope[:10]), context=self.context, kms=self.kms)
        with self.assertRaises(DecryptionError):
            decrypt_bytes(bytes(envelope) + b"\x00", context=self.context, kms=self.kms)

        # Unsupported version / algorithm / zero wrapped length.
        bad_ver = bytearray(envelope)
        bad_ver[0] = 0x99
        with self.assertRaises(InvalidEnvelopeError):
            inspect_envelope_version(bytes(bad_ver))

        bad_alg = bytearray(envelope)
        bad_alg[1] = 0x99
        with self.assertRaises(InvalidEnvelopeError):
            inspect_envelope_version(bytes(bad_alg))

        zero_wrap = struct.pack(">BBHH", FORMAT_VERSION_1, ALG_AES_256_GCM, 1, 0) + b"\x00" * 40
        with self.assertRaises(InvalidEnvelopeError):
            inspect_envelope_version(zero_wrap)

        # Oversized plaintext rejected.
        with self.assertRaises(EncryptionError):
            encrypt_bytes(b"A" * (MAX_PLAINTEXT_BYTES + 1), context=self.context, kms=self.kms)

    def test_invalid_context_and_invalid_key_handling(self):
        with self.assertRaises(InvalidContextError):
            EncryptionContext(app="", model="vendorkyc", vendor_id=self.vendor_id, record_id=self.record_id, field="pan_cipher")
        with self.assertRaises(InvalidContextError):
            EncryptionContext(app="vendors", model="bad model!", vendor_id=self.vendor_id, record_id=self.record_id, field="pan_cipher")
        with self.assertRaises(InvalidContextError):
            EncryptionContext(app="vendors", model="vendorkyc", vendor_id=self.vendor_id, record_id=self.record_id, field="pan_cipher", version=0)

        with self.assertRaises(KeyConfigurationError):
            InMemoryTestKeyProvider({1: b"short"}, current_version=1, app_env="development")
        with self.assertRaises(KeyConfigurationError):
            InMemoryTestKeyProvider({1: self.key_v1}, current_version=2, app_env="development")
        with self.assertRaises(KeyConfigurationError):
            parse_versioned_key_spec("1:not-valid-base64!!!", label="KEK")
        with self.assertRaises(KeyConfigurationError):
            parse_versioned_key_spec(f"1:{_b64_key(self.key_v1)},1:{_b64_key(self.key_v2)}", label="KEK")

    def test_key_rotation_compatibility(self):
        env_v1 = encrypt_text("ROTATE-ME-VALUE", context=self.context, kms=self.kms)
        rotated_kms = InMemoryTestKeyProvider(
            {1: self.key_v1, 2: self.key_v2},
            current_version=2,
            app_env="development",
        )
        # Old v1 ciphertext remains decryptable.
        self.assertEqual(decrypt_text(env_v1, context=self.context, kms=rotated_kms), "ROTATE-ME-VALUE")
        # Re-encrypt under active v2.
        env_v2 = rotate_envelope(env_v1, context=self.context, kms=rotated_kms)
        self.assertEqual(inspect_envelope_version(env_v2)[2], 2)
        self.assertEqual(decrypt_text(env_v2, context=self.context, kms=rotated_kms), "ROTATE-ME-VALUE")
        # Once v1 is retired/removed, v1 fails with KeyUnavailableError while v2 succeeds.
        v2_only_kms = InMemoryTestKeyProvider({2: self.key_v2}, current_version=2, app_env="development")
        with self.assertRaises(KeyUnavailableError):
            decrypt_text(env_v1, context=self.context, kms=v2_only_kms)
        self.assertEqual(decrypt_text(env_v2, context=self.context, kms=v2_only_kms), "ROTATE-ME-VALUE")

    def test_local_dev_key_provider_from_env_spec(self):
        spec = f"1:{_b64_key(self.key_v1)},2:{_b64_key(self.key_v2)}"
        provider = LocalDevKeyProvider.from_env_spec(spec, current_version=2, app_env="development")
        self.assertEqual(provider.current_version, 2)
        self.assertEqual(provider.available_versions, frozenset({1, 2}))
        env = encrypt_text("dev-provider-ok", context=self.context, kms=provider)
        self.assertEqual(decrypt_text(env, context=self.context, kms=provider), "dev-provider-ok")


# Blind Index Tests
class BlindIndexTests(SimpleTestCase):
    def setUp(self):
        self.kek = generate_ephemeral_test_key(app_env="development")
        self.pan_v1 = generate_ephemeral_test_key(app_env="development")
        self.pan_v2 = generate_ephemeral_test_key(app_env="development")
        self.bank_v1 = generate_ephemeral_test_key(app_env="development")
        self.bank_v2 = generate_ephemeral_test_key(app_env="development")
        self.pan_ring = LookupKeyRing(IndexPurpose.PAN, {1: self.pan_v1, 2: self.pan_v2}, current_version=2)
        self.bank_ring = LookupKeyRing(IndexPurpose.BANK_ACCOUNT, {1: self.bank_v1, 2: self.bank_v2}, current_version=2)
        self.service = BlindIndexService(
            pan_keys=self.pan_ring,
            bank_keys=self.bank_ring,
            encryption_keys=(self.kek,),
        )

    def test_pan_normalization_and_rotation_candidates(self):
        idx_a = self.service.compute_pan_index("abcde1234f")
        idx_b = self.service.compute_pan_index("  ABCDE1234F  ")
        self.assertEqual(len(idx_a), INDEX_TOTAL_BYTES)
        self.assertTrue(match_digests_equal(idx_a, idx_b))

        idx_v1 = self.service.compute_pan_index("ABCDE1234F", version=1)
        candidates = self.service.compute_pan_candidates("abcde1234f")
        self.assertEqual(len(candidates), 2)
        self.assertIn(idx_a, candidates)
        self.assertIn(idx_v1, candidates)
        self.assertFalse(match_digests_equal(idx_a, idx_v1))

        with self.assertRaises(MatchingError):
            self.service.compute_pan_index("INVALID-PAN")

    def test_bank_leading_zeros_preserved_and_scope_separation(self):
        with_zeros = self.service.compute_bank_index("hdfc0001234", "  00123456  ")
        without_zeros = self.service.compute_bank_index("HDFC0001234", "123456")
        same_zeros = self.service.compute_bank_index("HDFC0001234", "00123456")
        self.assertTrue(match_digests_equal(with_zeros, same_zeros))
        self.assertFalse(match_digests_equal(with_zeros, without_zeros))

        # Vendor-scoped matching produces distinct digests per vendor.
        scoped = BlindIndexService(
            pan_keys=self.pan_ring,
            bank_keys=self.bank_ring,
            pan_scope=MatchingScope.VENDOR_SCOPED,
            bank_scope=MatchingScope.VENDOR_SCOPED,
        )
        v_a = scoped.compute_pan_index("ABCDE1234F", vendor_id="vendor-a")
        v_b = scoped.compute_pan_index("ABCDE1234F", vendor_id="vendor-b")
        self.assertFalse(match_digests_equal(v_a, v_b))
        with self.assertRaises(MatchingError):
            scoped.compute_pan_index("ABCDE1234F")

        with self.assertRaises(MatchingError):
            self.service.compute_bank_index("BADIFSC", "00123456")
        with self.assertRaises(MatchingError):
            self.service.compute_bank_index("HDFC0001234", "0012-3456")

    def test_key_reuse_across_domains_is_rejected(self):
        with self.assertRaises(KeyConfigurationError):
            validate_key_separation(encryption_keys=(self.kek,), pan_keys=(self.kek,), bank_keys=(self.bank_v1,))
        with self.assertRaises(KeyConfigurationError):
            validate_key_separation(encryption_keys=(self.kek,), pan_keys=(self.pan_v1,), bank_keys=(self.pan_v1,))


# Masking Tests
class MaskingTests(SimpleTestCase):
    def test_masking_helpers(self):
        self.assertEqual(mask_pan("abcde1234f"), "******234F")
        self.assertEqual(mask_pan("1234"), "****")
        self.assertEqual(mask_pan(None), "")

        # GSTIN masks chars 0..11 completely, hiding all 10 chars of the embedded PAN.
        masked_gstin = mask_gstin("27ABCDE1234F1Z5")
        self.assertEqual(masked_gstin, "************1Z5")
        self.assertNotIn("ABCDE1234F", masked_gstin)
        self.assertNotIn("F", masked_gstin)

        self.assertEqual(mask_account_number("001234567890"), "********7890")
        self.assertEqual(mask_account_number("0012"), "****")

        self.assertEqual(mask_ifsc("hdfc0001234"), "*******1234")
        self.assertEqual(mask_phone("+91 98765 43210"), "+********3210")
        self.assertEqual(mask_phone("9876543210"), "******3210")
        self.assertEqual(mask_phone("1234"), "****")
        self.assertEqual(mask_identity("Ramesh Kumar"), "R***** K****")
        self.assertEqual(mask_identity(""), "")


# File Validation And Storage Tests
class FileValidationAndStorageTests(SimpleTestCase):
    def test_valid_pdf_jpeg_png_accepted(self):
        pdf = _make_minimal_pdf()
        res_pdf = validate_upload_bytes(pdf, filename="kyc.PDF", declared_content_type="application/pdf")
        self.assertEqual(res_pdf.media_type, "application/pdf")
        self.assertEqual(res_pdf.sha256_digest, hashlib.sha256(pdf).hexdigest())
        self.assertEqual(res_pdf.canonical_extension, ".pdf")

        jpg = _make_image_bytes("JPEG")
        res_jpg = validate_upload_bytes(jpg, filename="cheque.jpg", declared_content_type="image/jpeg")
        self.assertEqual(res_jpg.media_type, "image/jpeg")

        png = _make_image_bytes("PNG")
        res_png = validate_upload_bytes(png, filename="pan.png", declared_content_type="image/png; charset=binary")
        self.assertEqual(res_png.media_type, "image/png")

    def test_file_validation_rejections(self):
        png = _make_image_bytes("PNG")
        with self.assertRaises(FileValidationError):
            validate_upload_bytes(b"")
        with self.assertRaises(FileValidationError):
            validate_upload_bytes(png, policy=FileValidationPolicy(max_bytes=16))
        with self.assertRaises(FileValidationError):
            validate_upload_bytes(png, filename="spoof.pdf")
        with self.assertRaises(FileValidationError):
            validate_upload_bytes(png, filename="../escape.png")
        with self.assertRaises(FileValidationError):
            validate_upload_bytes(png, declared_content_type="application/pdf")
        with self.assertRaises(FileValidationError):
            validate_upload_bytes(b"<html>not a doc</html>", filename="doc.html")
        with self.assertRaises(FileValidationError):
            validate_upload_bytes(png, policy=FileValidationPolicy(allowed_media_types=frozenset({"application/pdf"})))

        # Active/encrypted PDFs and missing EOF marker.
        for bad_token in (b"/JavaScript", b"/JS", b"/OpenAction", b"/Encrypt", b"/EmbeddedFiles"):
            with self.subTest(bad_token=bad_token):
                with self.assertRaises(FileValidationError):
                    validate_upload_bytes(_make_minimal_pdf(extra_body=bad_token + b"\n"), filename="bad.pdf")
        with self.assertRaises(FileValidationError):
            validate_upload_bytes(b"%PDF-1.4\ntruncated", filename="trunc.pdf")

        # Corrupt image with valid magic bytes.
        with self.assertRaises(FileValidationError):
            validate_upload_bytes(b"\x89PNG\r\n\x1a\ncorrupt-body", filename="bad.png")

    def test_private_storage_isolation_opaque_refs_and_quarantine_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            media_root = base / "media"
            media_root.mkdir()
            private_root = base / "private_store"

            # Reject overlap with MEDIA_ROOT in all directions.
            for bad_root in (media_root, media_root / "nested", base):
                with self.subTest(bad_root=str(bad_root)):
                    with self.assertRaises(PrivateStorageError):
                        LocalPrivateStorageBackend(bad_root, media_root=media_root, app_env="development")

            storage = LocalPrivateStorageBackend(private_root, media_root=media_root, app_env="development")
            pdf = _make_minimal_pdf()
            validated = validate_upload_bytes(pdf, filename="proof.pdf", declared_content_type="application/pdf")
            stored = storage.put_quarantine(pdf, validated=validated)
            self.assertRegex(stored.object_ref, OPAQUE_REF_RE)
            self.assertEqual(stored.zone, StorageZone.QUARANTINE)
            self.assertTrue(storage.exists(stored.object_ref, zone=StorageZone.QUARANTINE))
            self.assertFalse(storage.exists(stored.object_ref, zone=StorageZone.CLEAN))

            # Path traversal and invalid refs rejected.
            for bad_ref in ("../secret", "a/b", "file.pdf", "ref with space", ""):
                with self.subTest(bad_ref=bad_ref):
                    with self.assertRaises(PrivateStorageError):
                        validate_opaque_ref(bad_ref)

            # Disabled scanner NEVER marks unscanned docs as clean.
            scanner = DisabledMalwareScanner()
            scan_result = scanner.scan_bytes(pdf, media_type=validated.media_type, sha256_digest=validated.sha256_digest)
            self.assertEqual(scan_result.status, ScanStatus.UNSCANNED)
            self.assertFalse(scan_result.is_clean)
            with self.assertRaises(MalwareScanError):
                storage.promote_to_clean(
                    stored.object_ref,
                    expected_digest=validated.sha256_digest,
                    scan_result=scan_result,
                    media_type=validated.media_type,
                )

            # Other non-CLEAN verdicts also blocked.
            for status in (ScanStatus.PENDING, ScanStatus.INFECTED, ScanStatus.ERROR):
                with self.assertRaises(MalwareScanError):
                    storage.promote_to_clean(
                        stored.object_ref,
                        expected_digest=validated.sha256_digest,
                        scan_result=ScanResult(status=status, scanner_name="test"),
                        media_type=validated.media_type,
                    )

            # Wrong digest blocked even with CLEAN verdict.
            clean_verdict = ScanResult(status=ScanStatus.CLEAN, scanner_name="test", scanner_version="1.0")
            with self.assertRaises(PrivateStorageError):
                storage.promote_to_clean(
                    stored.object_ref,
                    expected_digest="0" * 64,
                    scan_result=clean_verdict,
                    media_type=validated.media_type,
                )

            # CLEAN verdict + matching digest promotes atomically.
            promoted = storage.promote_to_clean(
                stored.object_ref,
                expected_digest=validated.sha256_digest,
                scan_result=clean_verdict,
                media_type=validated.media_type,
            )
            self.assertEqual(promoted.zone, StorageZone.CLEAN)
            self.assertFalse(storage.exists(stored.object_ref, zone=StorageZone.QUARANTINE))
            self.assertEqual(
                storage.open_object(
                    stored.object_ref,
                    zone=StorageZone.CLEAN,
                    expected_digest=validated.sha256_digest,
                ),
                pdf,
            )
            handle = storage.issue_read_handle(stored.object_ref, zone=StorageZone.CLEAN, ttl_seconds=60)
            self.assertIsNone(handle.url)
            self.assertTrue(storage.delete(stored.object_ref, zone=StorageZone.CLEAN))
            self.assertFalse(storage.exists(stored.object_ref, zone=StorageZone.CLEAN))


# Leakage And Production Fail Closed Tests
class LeakageAndProductionFailClosedTests(SimpleTestCase):
    def test_no_sensitive_leakage_in_errors_or_repr(self):
        canary_key = generate_ephemeral_test_key(app_env="development")
        canary_key_b64 = _b64_key(canary_key)
        canary_pan = "ZZZPK9999Q"
        canary_secret = "CANARY-ACCOUNT-009988776655"

        kms = InMemoryTestKeyProvider({1: canary_key}, current_version=1, app_env="development")
        ring = LookupKeyRing(IndexPurpose.PAN, {1: generate_ephemeral_test_key(app_env="development")}, current_version=1)

        self.assertNotIn(canary_key_b64, repr(kms))
        self.assertNotIn(canary_key_b64, repr(ring))

        ctx_a = EncryptionContext(app="vendors", model="vendorbankaccount", vendor_id=uuid4(), record_id=uuid4(), field="number_cipher")
        ctx_b = EncryptionContext(app="vendors", model="vendorbankaccount", vendor_id=uuid4(), record_id=uuid4(), field="number_cipher")
        env = encrypt_text(canary_secret, context=ctx_a, kms=kms)
        with self.assertRaises(DecryptionError) as dec_err:
            decrypt_text(env, context=ctx_b, kms=kms)
        self.assertNotIn(canary_secret, str(dec_err.exception))
        self.assertNotIn(canary_key_b64, str(dec_err.exception))

        with self.assertRaises(MatchingError) as match_err:
            BlindIndexService(pan_keys=ring, bank_keys=LookupKeyRing(IndexPurpose.BANK_ACCOUNT, {1: generate_ephemeral_test_key(app_env="development")}, current_version=1)).compute_pan_index(canary_pan + "BAD")
        self.assertNotIn(canary_pan, str(match_err.exception))

    def test_production_rejects_dev_providers_and_fails_closed(self):
        key_b64 = _b64_key(os.urandom(32))
        with self.assertRaises(KeyConfigurationError):
            generate_ephemeral_test_key(app_env="production")
        with self.assertRaises(KeyConfigurationError):
            LocalDevKeyProvider.from_env_spec(f"1:{key_b64}", current_version=1, app_env="production")
        with self.assertRaises(KeyConfigurationError):
            InMemoryTestKeyProvider({1: os.urandom(32)}, current_version=1, app_env="production")
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PrivateStorageError):
                LocalPrivateStorageBackend(Path(tmp) / "priv", media_root=Path(tmp) / "media", app_env="production")

        prod_dev_settings = SimpleNamespace(
            APP_ENV="production",
            MEDIA_ROOT="/tmp/media",
            VENDOR_CRYPTO_ENABLED=True,
            VENDOR_KMS_PROVIDER="local_dev",
            VENDOR_KMS_DEV_KEYS=f"1:{key_b64}",
            VENDOR_KMS_ACTIVE_VERSION=1,
            VENDOR_LOOKUP_PAN_KEYS=f"1:{_b64_key(os.urandom(32))}",
            VENDOR_LOOKUP_PAN_ACTIVE_VERSION=1,
            VENDOR_LOOKUP_BANK_KEYS=f"1:{_b64_key(os.urandom(32))}",
            VENDOR_LOOKUP_BANK_ACTIVE_VERSION=1,
            PRIVATE_STORAGE_BACKEND="local_dev",
            PRIVATE_STORAGE_ROOT="/tmp/priv",
            AV_SCANNER_ENABLED=False,
            AV_SCANNER_BACKEND="disabled",
        )
        with self.assertRaises(KeyConfigurationError):
            get_kms_provider(prod_dev_settings)
        with self.assertRaises(PrivateStorageError):
            get_private_storage_backend(prod_dev_settings)
        with self.assertRaises(KeyConfigurationError):
            get_malware_scanner(prod_dev_settings)
        with self.assertRaises(ImproperlyConfigured):
            validate_vendor_security_settings(prod_dev_settings)

        # Disabled by default does not raise in production.
        prod_disabled = SimpleNamespace(APP_ENV="production", VENDOR_CRYPTO_ENABLED=False)
        validate_vendor_security_settings(prod_disabled)

        # Development config with valid distinct keys and isolated storage passes;
        # reusing KEK as PAN lookup key fails closed.
        with tempfile.TemporaryDirectory() as tmp:
            priv_dir = Path(tmp) / "priv"
            media_dir = Path(tmp) / "media"
            media_dir.mkdir()
            dev_kek = _b64_key(os.urandom(32))
            dev_pan = _b64_key(os.urandom(32))
            dev_bank = _b64_key(os.urandom(32))
            valid_dev = SimpleNamespace(
                APP_ENV="development",
                MEDIA_ROOT=media_dir,
                VENDOR_CRYPTO_ENABLED=True,
                VENDOR_KMS_PROVIDER="local_dev",
                VENDOR_KMS_DEV_KEYS=f"1:{dev_kek}",
                VENDOR_KMS_ACTIVE_VERSION=1,
                VENDOR_LOOKUP_PAN_KEYS=f"1:{dev_pan}",
                VENDOR_LOOKUP_PAN_ACTIVE_VERSION=1,
                VENDOR_LOOKUP_BANK_KEYS=f"1:{dev_bank}",
                VENDOR_LOOKUP_BANK_ACTIVE_VERSION=1,
                PRIVATE_STORAGE_BACKEND="local_dev",
                PRIVATE_STORAGE_ROOT=priv_dir,
                AV_SCANNER_ENABLED=False,
                AV_SCANNER_BACKEND="disabled",
            )
            validate_vendor_security_settings(valid_dev)

            reused_dev = SimpleNamespace(**{**valid_dev.__dict__, "VENDOR_LOOKUP_PAN_KEYS": f"1:{dev_kek}"})
            with self.assertRaises(ImproperlyConfigured):
                validate_vendor_security_settings(reused_dev)
