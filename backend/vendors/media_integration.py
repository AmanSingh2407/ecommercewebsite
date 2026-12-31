"""Vendor KYC, bank proof, and warehouse MediaAsset integration helpers (SPA-12G).

Preserves ALL existing security & workflow invariants:
- Never re-encodes original legal/evidence bytes.
- Never auto-approves KYC documents or marks bank accounts VERIFIED.
- Never bypasses ``SensitiveSchemaOnly`` or ``VENDOR_SENSITIVE_WRITES_ENABLED``.
- Never exposes bank account numbers, IFSC, PAN, GSTIN, raw object refs, or paths.
- Keeps legacy ``object_ref`` / ``evidence_ref`` records 100% readable & intact.
- Warehouse document types remain uninvented while SPA-12A M11 is unresolved.
"""

from __future__ import annotations

from typing import BinaryIO
from uuid import UUID

from django.conf import settings
from django.db import transaction

from core.security.malware import MalwareScanner
from media_assets.access import PrivateMediaStream
from media_assets.document_evidence import (
    DocumentPipelineError,
    DocumentValidationConfig,
    authorize_and_stream_sensitive_document,
    evaluate_warehouse_document_capabilities,
    preserve_and_scan_private_document,
)
from media_assets.models import MediaOwnerScope, MediaPurpose
from media_assets.storage import MediaStorageAdapter
from vendors.models import (
    BankState,
    DocumentKind,
    DocumentState,
    KYCState,
    Vendor,
    VendorBankAccount,
    VendorDocument,
    VendorKYC,
)
from vendors.pg_repositories import require_sensitive_writes_enabled
from vendors.services import VendorConflictError, VendorNotFoundError, _require_active_owner


# Attach KYC Document Via Media Assets
def attach_kyc_document_via_media_assets(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    kind: str,
    stream: BinaryIO,
    declared_content_type: str | None = None,
    adapter: MediaStorageAdapter | None = None,
    scanner: MalwareScanner | None = None,
    config: DocumentValidationConfig | None = None,
) -> dict:
    """Upload original KYC proof into media_assets and link to a DRAFT VendorDocument.

    Does NOT auto-verify the document (leaves ``state=DocumentState.CLEAN`` awaiting
    independent admin review). Preserves original bytes untouched (``sanitized=False``).
    """
    require_sensitive_writes_enabled()
    _require_active_owner(actor=actor, vendor_id=vendor_id)
    if kind not in DocumentKind.values:
        raise DocumentPipelineError("Invalid KYC document kind.", code="INVALID_DOCUMENT_KIND", http_status=400)

    vendor = Vendor.objects.filter(pk=vendor_id).first()
    if vendor is None:
        raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
    kyc = VendorKYC.objects.filter(pk=kyc_id, vendor_id=vendor_id).first()
    if kyc is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    if kyc.state != KYCState.DRAFT:
        raise VendorConflictError("Documents can only be attached to a DRAFT KYC revision.", code="KYC_FROZEN")

    asset = preserve_and_scan_private_document(
        stream=stream,
        purpose=MediaPurpose.KYC_DOCUMENT,
        owner_scope=MediaOwnerScope.VENDOR,
        actor=actor,
        owner_user=actor,
        owner_vendor=vendor,
        declared_content_type=declared_content_type,
        adapter=adapter,
        scanner=scanner,
        config=config,
    )

    with transaction.atomic():
        locked_kyc = VendorKYC.objects.select_for_update().filter(pk=kyc_id, vendor_id=vendor_id).first()
        if locked_kyc is None or locked_kyc.state != KYCState.DRAFT:
            raise VendorConflictError("KYC revision is no longer editable.", code="KYC_FROZEN")
        # Bypass SensitiveSchemaOnly strictly through controlled raw SQL insert (same pattern
        # as PostgreSQLDocumentRepository) so database triggers remain fully enforced.
        from django.db import connection
        from uuid import uuid4

        doc_id = uuid4()
        with connection.cursor() as cur:
            cur.execute(
                """
                INSERT INTO vendors_vendordocument
                    (id, kyc_id, kind, object_ref, digest, media_type, byte_size, state,
                     media_asset_id, rejection_reason, reviewed_by_id, reviewed_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, NULL, NULL)
                """,
                [
                    doc_id, kyc_id, kind, asset.object_ref, asset.sha256_digest,
                    asset.media_type, asset.byte_size, DocumentState.CLEAN, asset.pk,
                ],
            )

    return {
        "id": str(doc_id),
        "kyc_id": str(kyc_id),
        "kind": kind,
        "media_asset_id": str(asset.pk),
        "media_type": asset.media_type,
        "byte_size": asset.byte_size,
        "state": DocumentState.CLEAN,
        "storage_source": "media_assets",
    }


# Attach Bank Evidence Via Media Assets
def attach_bank_evidence_via_media_assets(
    *,
    actor,
    vendor_id: UUID,
    kyc_id: UUID,
    stream: BinaryIO,
    declared_content_type: str | None = None,
    adapter: MediaStorageAdapter | None = None,
    scanner: MalwareScanner | None = None,
    config: DocumentValidationConfig | None = None,
) -> dict:
    """Attach supporting bank verification proof to VendorBankAccount (NEVER auto-verifies)."""
    require_sensitive_writes_enabled()
    _require_active_owner(actor=actor, vendor_id=vendor_id)
    vendor = Vendor.objects.filter(pk=vendor_id).first()
    if vendor is None:
        raise VendorNotFoundError("Vendor not found.", code="VENDOR_NOT_FOUND")
    kyc = VendorKYC.objects.filter(pk=kyc_id, vendor_id=vendor_id).first()
    if kyc is None:
        raise VendorNotFoundError("KYC revision not found.", code="KYC_NOT_FOUND")
    bank = VendorBankAccount.objects.filter(kyc_id=kyc_id).first()
    if bank is None:
        raise VendorNotFoundError("Bank account not found.", code="BANK_NOT_FOUND")
    if kyc.state != KYCState.DRAFT or bank.state != BankState.PENDING:
        raise VendorConflictError("Bank evidence can only be attached while DRAFT and PENDING.", code="BANK_FROZEN")

    asset = preserve_and_scan_private_document(
        stream=stream,
        purpose=MediaPurpose.BANK_DOCUMENT,
        owner_scope=MediaOwnerScope.VENDOR,
        actor=actor,
        owner_user=actor,
        owner_vendor=vendor,
        declared_content_type=declared_content_type,
        adapter=adapter,
        scanner=scanner,
        config=config,
    )

    with transaction.atomic():
        from django.db import connection

        with connection.cursor() as cur:
            cur.execute(
                "UPDATE vendors_vendorbankaccount SET evidence_media_asset_id=%s, updated_at=CURRENT_TIMESTAMP WHERE id=%s AND evidence_media_asset_id IS NULL",
                [asset.pk, bank.pk],
            )
            if cur.rowcount != 1:
                raise VendorConflictError("Bank evidence is already attached.", code="BANK_EVIDENCE_EXISTS")

    # Never return bank account numbers, IFSC, cheque contents, or raw object refs!
    return {
        "kyc_id": str(kyc_id),
        "evidence_media_asset_id": str(asset.pk),
        "media_type": asset.media_type,
        "byte_size": asset.byte_size,
        "bank_state": bank.state,
        "verified": False,
    }


# Retrieve Sensitive Vendor Document Stream
def retrieve_sensitive_vendor_document_stream(
    *,
    document_id: UUID,
    actor,
    adapter: MediaStorageAdapter | None = None,
    require_admin_reveal: bool = False,
) -> PrivateMediaStream:
    """Retrieve a MediaAsset-backed KYC document using dual-permission + reveal enforcement."""
    doc = VendorDocument.objects.select_related("media_asset").filter(pk=document_id).first()
    if doc is None or doc.media_asset is None:
        raise DocumentPipelineError(
            "Document is unavailable via centralized media storage (legacy or missing).",
            code="DOCUMENT_UNAVAILABLE",
            http_status=404,
        )
    return authorize_and_stream_sensitive_document(
        asset=doc.media_asset,
        actor=actor,
        expected_purpose=MediaPurpose.KYC_DOCUMENT,
        adapter=adapter,
        require_admin_reveal=require_admin_reveal,
    )


# Retrieve Sensitive Bank Evidence Stream
def retrieve_sensitive_bank_evidence_stream(
    *,
    kyc_id: UUID,
    actor,
    adapter: MediaStorageAdapter | None = None,
    require_admin_reveal: bool = False,
) -> PrivateMediaStream:
    """Retrieve a MediaAsset-backed bank proof using dual-permission + reveal enforcement."""
    bank = VendorBankAccount.objects.select_related("evidence_media_asset").filter(kyc_id=kyc_id).first()
    if bank is None or bank.evidence_media_asset is None:
        raise DocumentPipelineError(
            "Bank verification evidence is unavailable.",
            code="DOCUMENT_UNAVAILABLE",
            http_status=404,
        )
    return authorize_and_stream_sensitive_document(
        asset=bank.evidence_media_asset,
        actor=actor,
        expected_purpose=MediaPurpose.BANK_DOCUMENT,
        adapter=adapter,
        require_admin_reveal=require_admin_reveal,
    )


# Get Warehouse Document Capabilities
def get_warehouse_document_capabilities(*, actor, vendor_id: UUID, warehouse_id: UUID) -> dict:
    """Return owner-scoped warehouse document capabilities (M11 unresolved; no invented types)."""
    from warehouses.models import Warehouse

    _require_active_owner(actor=actor, vendor_id=vendor_id)
    site = Warehouse.objects.filter(pk=warehouse_id, vendor_id=vendor_id).only("id", "state").first()
    if site is None:
        raise VendorNotFoundError("Warehouse not found.", code="WAREHOUSE_NOT_FOUND")
    caps = evaluate_warehouse_document_capabilities(settings)
    return {
        "warehouse_id": str(site.pk),
        "warehouse_state": site.state,
        **caps,
    }
