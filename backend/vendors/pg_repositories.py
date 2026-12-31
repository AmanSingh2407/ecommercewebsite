"""Controlled PostgreSQL repositories for Vendor KYC, Documents, and Bank Accounts (MV-1F.4).

SECURITY DESIGN:
- ``SensitiveSchemaOnly`` remains **globally enabled** on ``VendorKYC``,
  ``VendorDocument``, and ``VendorBankAccount`` (direct ``save()``,
  ``save_base()``, ``delete()``, and bulk QuerySet writes remain blocked).
- Every mutating repository method requires BOTH:
  1. Explicit caller opt-in to the PostgreSQL repository class (default
     services still use ``Locked*Repository``).
  2. ``settings.VENDOR_SENSITIVE_WRITES_ENABLED is True`` (defaults to ``False``).
- In ``APP_ENV=production``, writes additionally fail closed unless
  ``VENDOR_CRYPTO_ENABLED is True``.
- All writes execute parameterized SQL so every PostgreSQL CHECK, UNIQUE,
  composite FK, partial index, RLS policy, and BEFORE/AFTER trigger fires
  natively inside the active transaction.
- Paired ``VendorStatusHistory`` events run inside the **same atomic
  transaction** using ``compute_vendor_audit_lock_key()``.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import struct
from uuid import UUID, uuid4

from django.conf import settings
from django.db import IntegrityError, connections, transaction
from django.db.models import Max
from django.utils import timezone

from vendors.audit import compute_vendor_audit_lock_key
from vendors.bank_services import BankAccountRecordView, BankAccountRepository
from vendors.document_services import DocumentRecordView, DocumentRepository
from vendors.kyc_services import (
    KYCRecordView,
    KYCRepository,
    SensitiveWritesDisabledError,
)
from vendors.models import (
    BankState,
    DocumentState,
    EventOrigin,
    OPEN_STATES,
    VendorBankAccount,
    VendorDocument,
    VendorEvent,
    VendorKYC,
    VendorStatusHistory,
)
from vendors.services import VendorConflictError, VendorValidationError


# Sensitive Vendor Write Feature Gate
def require_sensitive_writes_enabled() -> None:
    """Enforce default-off ``VENDOR_SENSITIVE_WRITES_ENABLED`` and production gate."""
    if not bool(getattr(settings, "VENDOR_SENSITIVE_WRITES_ENABLED", False)):
        raise SensitiveWritesDisabledError()
    app_env = str(getattr(settings, "APP_ENV", "development")).strip().lower()
    if app_env == "production" and not bool(getattr(settings, "VENDOR_CRYPTO_ENABLED", False)):
        raise SensitiveWritesDisabledError(
            "Production sensitive writes require VENDOR_CRYPTO_ENABLED=True with approved providers."
        )


# Compute Blind Index Lock Key
def compute_blind_index_lock_key(domain: str, match_digest: bytes) -> int:
    """Deterministic signed 64-bit advisory lock key serializing duplicate blind-index writes."""
    payload = f"mv-dup:{domain}:v1:".encode("ascii") + bytes(match_digest)
    digest = hashlib.blake2b(payload, digest_size=8).digest()
    return struct.unpack(">q", digest)[0]


# Acquire Vendor Lock
def _acquire_vendor_lock(vendor_id: UUID, *, using: str) -> None:
    conn = connections[using]
    if conn.vendor == "postgresql":
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", [compute_vendor_audit_lock_key(vendor_id)])


# Acquire Dup Lock
def _acquire_dup_lock(domain: str, match_digest: bytes | None, *, using: str, candidates: list[bytes] | None = None) -> None:
    """Acquire sorted transaction-scoped advisory locks across all active+retired digests.

    Sorting lock keys ascending prevents deadlocks when two concurrent writers
    lock overlapping candidate sets during blind-index key rotation.
    """
    digests = list(candidates) if candidates else ([match_digest] if match_digest is not None else [])
    if not digests:
        return
    conn = connections[using]
    if conn.vendor != "postgresql":
        return
    keys = sorted({compute_blind_index_lock_key(domain, bytes(d)) for d in digests})
    with conn.cursor() as cur:
        for key in keys:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", [key])


# Append-Only Vendor Status History Write
def _append_history_sql(
    *,
    using: str,
    vendor_id: UUID,
    kyc_id: UUID | None,
    actor_id: object,
    event: str,
    before: str | None = None,
    after: str | None = None,
    subject_id: UUID | None = None,
    reason: str | None = None,
    operation_id: UUID,
) -> None:
    """Append a metadata-only business history event inside the active transaction."""
    conn = connections[using]
    _acquire_vendor_lock(vendor_id, using=using)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT sequence FROM public.vendors_vendorstatushistory "
            "WHERE vendor_id = %s AND operation_id = %s AND event = %s LIMIT 1",
            [vendor_id, operation_id, event],
        )
        if cur.fetchone() is not None:
            return
        cur.execute(
            "SELECT COALESCE(MAX(sequence), 0) + 1 FROM public.vendors_vendorstatushistory WHERE vendor_id = %s",
            [vendor_id],
        )
        next_seq = cur.fetchone()[0]
        cur.execute(
            """
            INSERT INTO public.vendors_vendorstatushistory (
                id, vendor_id, kyc_id, actor_id, origin, event,
                before, after, subject_id, reason, receipt_ref,
                operation_id, sequence
            ) VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, NULL,
                %s, %s
            )
            """,
            [
                uuid4(), vendor_id, kyc_id, actor_id, EventOrigin.HUMAN, event,
                before, after, subject_id, reason,
                operation_id, next_seq,
            ],
        )


# Fetch KYC Row
def _fetch_kyc_row(using: str, where_sql: str, params: list[object], *, include_match: bool = True) -> KYCRecordView | None:
    with connections[using].cursor() as cur:
        cur.execute(
            f"""
            SELECT id, vendor_id, revision, state, legal_name, trade_name, constitution,
                   pan_cipher, {"pan_match" if include_match else "NULL"}, tax_path, tax_id_cipher, identity_check,
                   submitted_at, reviewer_id, valid_until
            FROM public.vendors_vendorkyc
            WHERE {where_sql}
            LIMIT 1
            """,
            params,
        )
        row = cur.fetchone()
    if row is None:
        return None
    (
        kid, vid, rev, state, legal, trade, const,
        pan_c, pan_m, tax_p, tax_c, id_chk,
        sub_at, rev_id, valid_u,
    ) = row
    return KYCRecordView(
        id=kid,
        vendor_id=vid,
        revision=rev,
        state=state,
        legal_name_cipher=bytes(legal) if legal is not None else None,
        trade_name=trade,
        constitution=const,
        pan_cipher=bytes(pan_c) if pan_c is not None else None,
        pan_match=bytes(pan_m) if pan_m is not None else None,
        tax_path=tax_p,
        tax_id_cipher=bytes(tax_c) if tax_c is not None else None,
        identity_check=id_chk,
        submitted_at=sub_at,
        reviewer_id=rev_id,
        valid_until=valid_u,
    )


# Postgre Sqlkyc Repository
class PostgreSQLKYCRepository(KYCRepository):
    """Controlled PostgreSQL implementation of ``KYCRepository``."""

    def __init__(self, *, using: str = "default", load_related_states: bool = True, include_match: bool = True) -> None:
        self._include_match = include_match
        self._using = using
        self._load_related_states = load_related_states

    def _hydrate_related(self, view: KYCRecordView | None) -> KYCRecordView | None:
        if view is None or not self._load_related_states:
            return view
        doc_states: dict[str, str] = {}
        bank_state: str | None = None
        with connections[self._using].cursor() as cur:
            cur.execute(
                "SELECT kind, state FROM public.vendors_vendordocument WHERE kyc_id = %s",
                [view.id],
            )
            for kind, st in cur.fetchall():
                doc_states[kind] = st
            cur.execute(
                "SELECT state FROM public.vendors_vendorbankaccount WHERE kyc_id = %s LIMIT 1",
                [view.id],
            )
            brow = cur.fetchone()
            bank_state = brow[0] if brow else None
        return KYCRecordView(
            id=view.id, vendor_id=view.vendor_id, revision=view.revision, state=view.state,
            legal_name_cipher=view.legal_name_cipher, trade_name=view.trade_name,
            constitution=view.constitution, pan_cipher=view.pan_cipher, pan_match=view.pan_match,
            tax_path=view.tax_path, tax_id_cipher=view.tax_id_cipher,
            identity_check=view.identity_check, submitted_at=view.submitted_at,
            reviewer_id=view.reviewer_id, valid_until=view.valid_until,
            document_states=doc_states, bank_state=bank_state,
        )

    def get_open_revision(self, vendor_id: UUID) -> KYCRecordView | None:
        return self._hydrate_related(
            _fetch_kyc_row(self._using, "vendor_id = %s AND state = ANY(%s)", [vendor_id, list(OPEN_STATES)],
                           include_match=self._include_match)
        )

    def get_revision(self, vendor_id: UUID, kyc_id: UUID) -> KYCRecordView | None:
        return self._hydrate_related(
            _fetch_kyc_row(self._using, "id = %s AND vendor_id = %s", [kyc_id, vendor_id],
                           include_match=self._include_match)
        )

    def get_latest_revision_number(self, vendor_id: UUID) -> int:
        with connections[self._using].cursor() as cur:
            cur.execute(
                "SELECT COALESCE(MAX(revision), 0) FROM public.vendors_vendorkyc WHERE vendor_id = %s",
                [vendor_id],
            )
            return int(cur.fetchone()[0])

    def has_other_vendor_pan_match(self, *, vendor_id: UUID, candidates: list[bytes]) -> bool:
        if not candidates:
            return False
        with connections[self._using].cursor() as cur:
            cur.execute(
                "SELECT 1 FROM public.vendors_vendorkyc WHERE pan_match = ANY(%s) AND vendor_id <> %s LIMIT 1",
                [candidates, vendor_id],
            )
            return cur.fetchone() is not None

    def create_draft(self, record: KYCRecordView, *, actor_id: object, operation_id: UUID, duplicate_candidates: list[bytes] | None = None) -> KYCRecordView:
        require_sensitive_writes_enabled()
        if record.state != "DRAFT" or record.revision < 1:
            raise VendorValidationError("New KYC record must start in DRAFT with revision >= 1.", code="INVALID_KYC_DRAFT")
        check_candidates = list(duplicate_candidates) if duplicate_candidates else ([record.pan_match] if record.pan_match is not None else [])
        try:
            with transaction.atomic(using=self._using):
                _acquire_dup_lock("pan", record.pan_match, using=self._using, candidates=check_candidates)
                _acquire_vendor_lock(record.vendor_id, using=self._using)
                if check_candidates and self.has_other_vendor_pan_match(
                    vendor_id=record.vendor_id, candidates=check_candidates
                ):
                    raise VendorConflictError("Identity conflict detected.", code="DUPLICATE_IDENTITY")
                with connections[self._using].cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO public.vendors_vendorkyc (
                            id, vendor_id, revision, state, legal_name, trade_name, constitution,
                            pan_cipher, pan_match, tax_path, tax_id_cipher, identity_check,
                            submitted_at, reviewer_id, valid_until
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            NULL, NULL, NULL
                        )
                        """,
                        [
                            record.id, record.vendor_id, record.revision, record.state,
                            record.legal_name_cipher, record.trade_name, record.constitution,
                            record.pan_cipher, record.pan_match, record.tax_path,
                            record.tax_id_cipher, record.identity_check,
                        ],
                    )
                _append_history_sql(
                    using=self._using, vendor_id=record.vendor_id, kyc_id=record.id,
                    actor_id=actor_id, event=VendorEvent.REVISION_CREATED,
                    after=record.state, operation_id=operation_id,
                )
            return record
        except VendorConflictError:
            raise
        except IntegrityError as exc:
            msg = str(exc).lower()
            if "kyc_one_open" in msg:
                raise VendorConflictError("An open KYC revision already exists for this vendor.", code="OPEN_REVISION_EXISTS") from exc
            raise VendorConflictError("KYC draft conflicted with database constraints.", code="KYC_CONFLICT") from exc

    def update_draft(self, record: KYCRecordView, *, duplicate_candidates: list[bytes] | None = None) -> KYCRecordView:
        require_sensitive_writes_enabled()
        if record.state != "DRAFT":
            raise VendorConflictError("Only DRAFT KYC revisions can be updated.", code="KYC_FROZEN")
        check_candidates = list(duplicate_candidates) if duplicate_candidates else ([record.pan_match] if record.pan_match is not None else [])
        try:
            with transaction.atomic(using=self._using):
                _acquire_dup_lock("pan", record.pan_match, using=self._using, candidates=check_candidates)
                if check_candidates and self.has_other_vendor_pan_match(
                    vendor_id=record.vendor_id, candidates=check_candidates
                ):
                    raise VendorConflictError("Identity conflict detected.", code="DUPLICATE_IDENTITY")
                with connections[self._using].cursor() as cur:
                    cur.execute(
                        """
                        UPDATE public.vendors_vendorkyc
                        SET legal_name = %s,
                            trade_name = %s,
                            constitution = %s,
                            pan_cipher = %s,
                            pan_match = %s,
                            tax_path = %s,
                            tax_id_cipher = %s,
                            updated_at = NOW()
                        WHERE id = %s AND vendor_id = %s AND state = 'DRAFT'
                        """,
                        [
                            record.legal_name_cipher, record.trade_name, record.constitution,
                            record.pan_cipher, record.pan_match, record.tax_path,
                            record.tax_id_cipher, record.id, record.vendor_id,
                        ],
                    )
                    if cur.rowcount != 1:
                        raise VendorConflictError("KYC revision not found or frozen.", code="KYC_FROZEN")
            return record
        except VendorConflictError:
            raise
        except IntegrityError as exc:
            raise VendorConflictError("KYC update rejected by database constraints.", code="KYC_FROZEN") from exc

    def transition_state(
        self,
        *,
        record: KYCRecordView,
        new_state: str,
        event: str,
        actor_id: object,
        reason_code: str | None,
        submitted_at: datetime | None = None,
        reviewer_id: object | None = None,
        valid_until: datetime | None = None,
        operation_id: UUID,
    ) -> KYCRecordView:
        require_sensitive_writes_enabled()
        try:
            with transaction.atomic(using=self._using):
                with connections[self._using].cursor() as cur:
                    cur.execute(
                        """
                        UPDATE public.vendors_vendorkyc
                        SET state = %s,
                            submitted_at = COALESCE(%s, submitted_at),
                            reviewer_id = COALESCE(%s, reviewer_id),
                            valid_until = COALESCE(%s, valid_until),
                            updated_at = NOW()
                        WHERE id = %s AND vendor_id = %s AND state = %s
                        """,
                        [new_state, submitted_at, reviewer_id, valid_until, record.id, record.vendor_id, record.state],
                    )
                    if cur.rowcount != 1:
                        raise VendorConflictError("KYC revision state changed concurrently.", code="KYC_CONFLICT")
                _append_history_sql(
                    using=self._using, vendor_id=record.vendor_id, kyc_id=record.id,
                    actor_id=actor_id, event=event, before=record.state, after=new_state,
                    reason=reason_code, operation_id=operation_id,
                )
            return self.get_revision(record.vendor_id, record.id) or record
        except VendorConflictError:
            raise
        except IntegrityError as exc:
            raise VendorConflictError("KYC transition rejected by database constraints.", code="INVALID_KYC_TRANSITION") from exc


# Postgre SQL Document Repository
class PostgreSQLDocumentRepository(DocumentRepository):
    """Controlled PostgreSQL implementation of ``DocumentRepository``."""

    def __init__(self, *, using: str = "default", metadata_only: bool = False) -> None:
        self._storage = "NULL, NULL" if metadata_only else "d.object_ref, d.digest"
        self._reason = "NULL" if metadata_only else "d.rejection_reason"
        self._using = using

    def _row_to_view(self, row, vendor_id: UUID) -> DocumentRecordView:
        did, kid, kind, oref, digest, mtype, bsize, state, reason, rev_by, rev_at = row
        return DocumentRecordView(
            id=did, kyc_id=kid, vendor_id=vendor_id, kind=kind, object_ref=oref,
            digest=digest, media_type=mtype, byte_size=bsize, state=state,
            rejection_reason=reason, reviewed_by_id=rev_by, reviewed_at=rev_at,
        )

    def get_kyc_state(self, vendor_id: UUID, kyc_id: UUID) -> str | None:
        with connections[self._using].cursor() as cur:
            cur.execute(
                "SELECT state FROM public.vendors_vendorkyc WHERE id = %s AND vendor_id = %s LIMIT 1",
                [kyc_id, vendor_id],
            )
            row = cur.fetchone()
            return row[0] if row else None

    def list_documents(self, vendor_id: UUID, kyc_id: UUID) -> list[DocumentRecordView]:
        with connections[self._using].cursor() as cur:
            cur.execute(
                f"""
                SELECT d.id, d.kyc_id, d.kind, {self._storage}, d.media_type,
                       d.byte_size, d.state, {self._reason}, d.reviewed_by_id, d.reviewed_at
                FROM public.vendors_vendordocument d
                JOIN public.vendors_vendorkyc k ON k.id = d.kyc_id
                WHERE d.kyc_id = %s AND k.vendor_id = %s
                ORDER BY d.created_at, d.id
                """,
                [kyc_id, vendor_id],
            )
            return [self._row_to_view(r, vendor_id) for r in cur.fetchall()]

    def get_document(self, vendor_id: UUID, kyc_id: UUID, document_id: UUID) -> DocumentRecordView | None:
        with connections[self._using].cursor() as cur:
            cur.execute(
                f"""
                SELECT d.id, d.kyc_id, d.kind, {self._storage}, d.media_type,
                       d.byte_size, d.state, {self._reason}, d.reviewed_by_id, d.reviewed_at
                FROM public.vendors_vendordocument d
                JOIN public.vendors_vendorkyc k ON k.id = d.kyc_id
                WHERE d.id = %s AND d.kyc_id = %s AND k.vendor_id = %s
                LIMIT 1
                """,
                [document_id, kyc_id, vendor_id],
            )
            row = cur.fetchone()
            return self._row_to_view(row, vendor_id) if row else None

    def create_document(self, record: DocumentRecordView, *, actor_id: object, operation_id: UUID) -> DocumentRecordView:
        require_sensitive_writes_enabled()
        try:
            with transaction.atomic(using=self._using):
                with connections[self._using].cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO public.vendors_vendordocument (
                            id, kyc_id, kind, object_ref, digest, media_type,
                            byte_size, state, rejection_reason, reviewed_by_id, reviewed_at
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s,
                            %s, %s, NULL, NULL, NULL
                        )
                        """,
                        [
                            record.id, record.kyc_id, record.kind, record.object_ref,
                            record.digest, record.media_type, record.byte_size, record.state,
                        ],
                    )
            return record
        except IntegrityError as exc:
            raise VendorConflictError("Document metadata conflicted with database constraints.", code="DOCUMENT_CONFLICT") from exc

    def update_review(
        self,
        *,
        record: DocumentRecordView,
        new_state: str,
        rejection_reason: str | None,
        reviewed_by_id: object,
        reviewed_at: datetime,
        operation_id: UUID,
    ) -> DocumentRecordView:
        require_sensitive_writes_enabled()
        try:
            with transaction.atomic(using=self._using):
                with connections[self._using].cursor() as cur:
                    cur.execute(
                        """
                        UPDATE public.vendors_vendordocument
                        SET state = %s,
                            rejection_reason = %s,
                            reviewed_by_id = %s,
                            reviewed_at = %s,
                            updated_at = NOW()
                        WHERE id = %s AND kyc_id = %s AND state = %s
                        """,
                        [new_state, rejection_reason, reviewed_by_id, reviewed_at, record.id, record.kyc_id, record.state],
                    )
                    if cur.rowcount != 1:
                        raise VendorConflictError("Document review state changed concurrently.", code="DOCUMENT_FROZEN")
                _append_history_sql(
                    using=self._using, vendor_id=record.vendor_id, kyc_id=record.kyc_id,
                    actor_id=reviewed_by_id, event=VendorEvent.DOCUMENT_CHECKED,
                    before=record.state, after=new_state, subject_id=record.id,
                    reason=("DOC_REJECTED" if new_state == DocumentState.REJECTED else None),
                    operation_id=operation_id,
                )
            return self.get_document(record.vendor_id, record.kyc_id, record.id) or record
        except VendorConflictError:
            raise
        except IntegrityError as exc:
            raise VendorConflictError("Document review update rejected by database constraints.", code="DOCUMENT_FROZEN") from exc

    def delete_rejected_draft_document(self, record: DocumentRecordView) -> None:
        require_sensitive_writes_enabled()
        try:
            with transaction.atomic(using=self._using):
                with connections[self._using].cursor() as cur:
                    cur.execute(
                        "DELETE FROM public.vendors_vendordocument WHERE id = %s AND kyc_id = %s AND state = 'REJECTED'",
                        [record.id, record.kyc_id],
                    )
                    if cur.rowcount != 1:
                        raise VendorConflictError("Only rejected draft documents can be deleted.", code="DOCUMENT_NOT_REPLACEABLE")
        except IntegrityError as exc:
            raise VendorConflictError("Document deletion rejected by database trigger.", code="DOCUMENT_FROZEN") from exc


# Postgre SQL Bank Account Repository
class PostgreSQLBankAccountRepository(BankAccountRepository):
    """Controlled PostgreSQL implementation of ``BankAccountRepository``."""

    def __init__(self, *, using: str = "default", include_evidence: bool = True) -> None:
        self._include_evidence = include_evidence
        self._using = using

    def get_kyc_state(self, vendor_id: UUID, kyc_id: UUID) -> str | None:
        with connections[self._using].cursor() as cur:
            cur.execute(
                "SELECT state FROM public.vendors_vendorkyc WHERE id = %s AND vendor_id = %s LIMIT 1",
                [kyc_id, vendor_id],
            )
            row = cur.fetchone()
            return row[0] if row else None

    def get_for_kyc(self, vendor_id: UUID, kyc_id: UUID) -> BankAccountRecordView | None:
        with connections[self._using].cursor() as cur:
            cur.execute(
                f"""
                SELECT b.id, b.kyc_id, b.holder_cipher, b.number_cipher, b.number_match,
                       b.routing_cipher, b.state, b.checked_at, {"b.evidence_ref" if self._include_evidence else "NULL"}
                FROM public.vendors_vendorbankaccount b
                JOIN public.vendors_vendorkyc k ON k.id = b.kyc_id
                WHERE b.kyc_id = %s AND k.vendor_id = %s
                LIMIT 1
                """,
                [kyc_id, vendor_id],
            )
            row = cur.fetchone()
        if row is None:
            return None
        bid, kid, h, n, nm, r, state, chk, eref = row
        return BankAccountRecordView(
            id=bid, kyc_id=kid, vendor_id=vendor_id,
            holder_cipher=bytes(h), number_cipher=bytes(n), number_match=bytes(nm),
            routing_cipher=bytes(r), state=state, checked_at=chk, evidence_ref=eref,
        )

    def has_other_vendor_bank_match(self, *, vendor_id: UUID, candidates: list[bytes]) -> bool:
        if not candidates:
            return False
        with connections[self._using].cursor() as cur:
            cur.execute(
                """
                SELECT 1
                FROM public.vendors_vendorbankaccount b
                JOIN public.vendors_vendorkyc k ON k.id = b.kyc_id
                WHERE b.number_match = ANY(%s) AND k.vendor_id <> %s
                LIMIT 1
                """,
                [candidates, vendor_id],
            )
            return cur.fetchone() is not None

    def create_account(self, record: BankAccountRecordView, *, duplicate_candidates: list[bytes] | None = None) -> BankAccountRecordView:
        require_sensitive_writes_enabled()
        if record.state != BankState.PENDING or record.checked_at is not None or record.evidence_ref is not None:
            raise VendorConflictError("Bank decision is final.", code="BANK_FROZEN")
        check_candidates = list(duplicate_candidates) if duplicate_candidates else [record.number_match]
        try:
            with transaction.atomic(using=self._using):
                _acquire_dup_lock("bank", record.number_match, using=self._using, candidates=check_candidates)
                if self.has_other_vendor_bank_match(vendor_id=record.vendor_id, candidates=check_candidates):
                    raise VendorConflictError("Bank account conflict detected.", code="DUPLICATE_BANK_ACCOUNT")
                with connections[self._using].cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO public.vendors_vendorbankaccount (
                            id, kyc_id, holder_cipher, number_cipher, number_match,
                            routing_cipher, state
                        )
                        SELECT %s, k.id, %s, %s, %s, %s, 'PENDING'
                        FROM public.vendors_vendorkyc k
                        WHERE k.id = %s AND k.vendor_id = %s AND k.state = 'DRAFT'
                        """,
                        [
                            record.id, record.holder_cipher, record.number_cipher, record.number_match,
                            record.routing_cipher, record.kyc_id, record.vendor_id,
                        ],
                    )
                    if cur.rowcount != 1:
                        raise VendorConflictError("KYC draft unavailable.", code="KYC_FROZEN")
            return record
        except VendorConflictError:
            raise
        except IntegrityError as exc:
            raise VendorConflictError("Bank account creation rejected by database constraints.", code="BANK_CONFLICT") from exc

    def update_account(self, record: BankAccountRecordView, *, duplicate_candidates: list[bytes] | None = None) -> BankAccountRecordView:
        require_sensitive_writes_enabled()
        if record.state != BankState.PENDING or record.checked_at is not None or record.evidence_ref is not None:
            raise VendorConflictError("Bank decision is final.", code="BANK_FROZEN")
        check_candidates = list(duplicate_candidates) if duplicate_candidates else [record.number_match]
        try:
            with transaction.atomic(using=self._using):
                _acquire_dup_lock("bank", record.number_match, using=self._using, candidates=check_candidates)
                if self.has_other_vendor_bank_match(vendor_id=record.vendor_id, candidates=check_candidates):
                    raise VendorConflictError("Bank account conflict detected.", code="DUPLICATE_BANK_ACCOUNT")
                with connections[self._using].cursor() as cur:
                    cur.execute(
                        """
                        UPDATE public.vendors_vendorbankaccount
                        SET holder_cipher = %s,
                            number_cipher = %s,
                            number_match = %s,
                            routing_cipher = %s,
                            updated_at = NOW()
                        WHERE id = %s AND kyc_id = %s AND state = 'PENDING'
                          AND EXISTS (
                              SELECT 1 FROM public.vendors_vendorkyc k
                              WHERE k.id = kyc_id AND k.vendor_id = %s AND k.state = 'DRAFT'
                          )
                        """,
                        [
                            record.holder_cipher, record.number_cipher, record.number_match,
                            record.routing_cipher, record.id, record.kyc_id, record.vendor_id,
                        ],
                    )
                    if cur.rowcount != 1:
                        raise VendorConflictError("Bank account is frozen or missing.", code="BANK_FROZEN")
            return record
        except VendorConflictError:
            raise
        except IntegrityError as exc:
            raise VendorConflictError("Bank account update rejected by database constraints.", code="BANK_FROZEN") from exc

    def set_decision(
        self,
        *,
        record: BankAccountRecordView,
        new_state: str,
        checked_at: datetime,
        evidence_ref: str,
        actor_id: object,
        operation_id: UUID,
    ) -> BankAccountRecordView:
        require_sensitive_writes_enabled()
        try:
            with transaction.atomic(using=self._using):
                with connections[self._using].cursor() as cur:
                    cur.execute(
                        """
                        UPDATE public.vendors_vendorbankaccount
                        SET state = %s,
                            checked_at = %s,
                            evidence_ref = %s,
                            updated_at = NOW()
                        WHERE id = %s AND kyc_id = %s AND state = 'PENDING'
                        """,
                        [new_state, checked_at, evidence_ref, record.id, record.kyc_id],
                    )
                    if cur.rowcount != 1:
                        raise VendorConflictError("Bank account decision already finalized.", code="BANK_DECIDED")
                _append_history_sql(
                    using=self._using, vendor_id=record.vendor_id, kyc_id=record.kyc_id,
                    actor_id=actor_id, event=VendorEvent.BANK_CHECKED,
                    before=record.state, after=new_state, subject_id=record.id,
                    reason=("BANK_FAILED" if new_state == BankState.FAILED else None),
                    operation_id=operation_id,
                )
            return self.get_for_kyc(record.vendor_id, record.kyc_id) or record
        except VendorConflictError:
            raise
        except IntegrityError as exc:
            raise VendorConflictError("Bank decision rejected by database constraints.", code="BANK_CONFLICT") from exc
