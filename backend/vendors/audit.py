"""Controlled persistent audit recorder targeting ``VendorStatusHistory``.

Safety properties:
- Records metadata-only ``EVIDENCE_ACCESSED`` and ``EVIDENCE_DISPOSED`` events
  (zero plaintext PII, ciphertext, or storage paths).
- Preserves ``VendorStatusHistory._InsertOnly`` and ``VendorStatusHistory.clean()``
  (including rejection of ``receipt_ref`` writes while disabled) and relies on
  PostgreSQL's ``vendor_history_append`` trigger for immutability.
- Serializes per-vendor ``sequence`` allocation on PostgreSQL using a
  transaction-scoped advisory lock (``pg_advisory_xact_lock``) derived from the
  vendor UUID — requiring **zero** ``UPDATE`` / ``UPDATE (id)`` privilege on
  ``vendors_vendor`` and avoiding row-lock deadlocks with business writes.
- Enforces bounded ``SET LOCAL lock_timeout`` and ``statement_timeout``.
- Enforces idempotency via ``(vendor_id, operation_id, event)`` and rejects
  conflicting payloads reusing the same operation ID.
- Runs **all** validation queries explicitly against ``self._using`` so
  cross-alias calls (e.g. ``using="audit"``) never leak queries to ``"default"``
  and safely reject uncommitted parent rows.
- Fails closed when invoked inside an uncommitted outer transaction unless an
  independent connection alias is used or ``allow_in_transaction=True`` is
  explicitly requested for isolated rollback-based tests.
"""

from __future__ import annotations

import hashlib
import struct
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import DatabaseError, IntegrityError, OperationalError, connections, models, transaction
from django.db.models import Max

from core.security import AuditRecordingError, EvidenceAuditEvent, EvidenceAuditRecorder
from vendors.models import Vendor, VendorDocument, VendorKYC, VendorStatusHistory

_SUPPORTED_EVENTS = frozenset({"EVIDENCE_ACCESSED", "EVIDENCE_DISPOSED"})
_LOCK_DOMAIN_PREFIX = b"mv-vendor-audit-seq:v1:"
DEFAULT_LOCK_TIMEOUT_MS = 5000
DEFAULT_STATEMENT_TIMEOUT_MS = 10000


# Compute Vendor Audit Lock Key
def compute_vendor_audit_lock_key(vendor_uuid: UUID) -> int:
    """Derive a deterministic signed 64-bit PostgreSQL advisory lock key.

    LOCK CONTRACT: Every future ``VendorStatusHistory`` writer (including MV-1F
    onboarding and KYC transition services) MUST acquire
    ``pg_advisory_xact_lock(compute_vendor_audit_lock_key(vendor_id))`` before
    computing ``MAX(sequence)`` and inserting into ``vendors_vendorstatushistory``.
    """
    digest = hashlib.blake2b(_LOCK_DOMAIN_PREFIX + vendor_uuid.bytes, digest_size=8).digest()
    return struct.unpack(">q", digest)[0]


# As UUID
def _as_uuid(value: str | UUID | None, label: str) -> UUID | None:
    if value is None:
        return None
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value).strip())
    except (ValueError, AttributeError) as exc:
        raise AuditRecordingError(f"Audit event {label} must be a valid UUID.") from exc


def _extract_sqlstate(exc: BaseException) -> str | None:
    cause = getattr(exc, "__cause__", None) or exc
    return getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None)


# Vendor Status History Audit Recorder
class VendorStatusHistoryAuditRecorder(EvidenceAuditRecorder):
    """Append-only, concurrency-safe, idempotent audit recorder for ``VendorStatusHistory``."""

    def __init__(
        self,
        *,
        using: str = "default",
        allow_in_transaction: bool = False,
        lock_timeout_ms: int = DEFAULT_LOCK_TIMEOUT_MS,
        statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS,
    ) -> None:
        if not isinstance(lock_timeout_ms, int) or isinstance(lock_timeout_ms, bool) or not (10 <= lock_timeout_ms <= 60000):
            raise AuditRecordingError("lock_timeout_ms must be between 10 and 60000.")
        if not isinstance(statement_timeout_ms, int) or isinstance(statement_timeout_ms, bool) or not (10 <= statement_timeout_ms <= 120000):
            raise AuditRecordingError("statement_timeout_ms must be between 10 and 120000.")
        self._using = using
        self._allow_in_transaction = bool(allow_in_transaction)
        self._lock_timeout_ms = lock_timeout_ms
        self._statement_timeout_ms = statement_timeout_ms
        self.last_recorded_id: UUID | None = None
        self.last_recorded_sequence: int | None = None
        self.last_was_duplicate: bool = False
        self.last_error_code: str | None = None

    def _validate_event_shape(self, event: EvidenceAuditEvent) -> tuple[UUID, UUID | None, UUID | None, int | str | None]:
        if not isinstance(event, EvidenceAuditEvent):
            raise AuditRecordingError("Expected an EvidenceAuditEvent instance.")
        if event.event not in _SUPPORTED_EVENTS:
            raise AuditRecordingError("Unsupported evidence audit event type.")
        # Never bypass VendorStatusHistory.clean()'s disabled receipt_ref guard.
        if event.receipt_ref is not None:
            raise AuditRecordingError("Private receipt writes are disabled on VendorStatusHistory.")
        vendor_uuid = _as_uuid(event.vendor_id, "vendor_id")
        kyc_uuid = _as_uuid(event.kyc_id, "kyc_id")
        subject_uuid = _as_uuid(event.subject_id, "subject_id")
        actor_pk: int | str | None = None
        if event.origin == "HUMAN":
            if event.actor_id is None or not str(event.actor_id).strip():
                raise AuditRecordingError("Human audit events require an actor_id.")
            raw_actor = str(event.actor_id).strip()
            actor_pk = int(raw_actor) if raw_actor.isdigit() else raw_actor
        elif event.actor_id is not None:
            raise AuditRecordingError("System audit events must not include an actor_id.")
        if subject_uuid is not None and kyc_uuid is None:
            raise AuditRecordingError("Document subject audit events require a kyc_id.")
        return vendor_uuid, kyc_uuid, subject_uuid, actor_pk

    def _assert_commit_safety(self) -> None:
        conn = connections[self._using]
        if conn.in_atomic_block and not self._allow_in_transaction:
            raise AuditRecordingError(
                "Cannot record durable access audit inside an uncommitted outer transaction; "
                "use a dedicated autocommit audit connection alias."
            )

    def _acquire_vendor_lock(self, vendor_uuid: UUID) -> None:
        conn = connections[self._using]
        if conn.vendor != "postgresql":
            raise AuditRecordingError("Persistent audit sequencing requires PostgreSQL.")
        lock_key = compute_vendor_audit_lock_key(vendor_uuid)
        with conn.cursor() as cursor:
            # Parameterized SET LOCAL is not supported by PG; integers are strictly range-checked above.
            cursor.execute(f"SET LOCAL lock_timeout = '{self._lock_timeout_ms}ms'")
            cursor.execute(f"SET LOCAL statement_timeout = '{self._statement_timeout_ms}ms'")
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock_key])

    def _verify_relationships(
        self,
        *,
        vendor_uuid: UUID,
        kyc_uuid: UUID | None,
        subject_uuid: UUID | None,
        actor_pk: int | str | None,
    ) -> None:
        # Read-only existence checks using only minimal columns (no UPDATE/encrypted columns).
        if not Vendor.objects.using(self._using).filter(pk=vendor_uuid).only("id").exists():
            raise AuditRecordingError("Audit target vendor was not found or is uncommitted.")
        if actor_pk is not None:
            user_model = get_user_model()
            if not user_model.objects.using(self._using).filter(pk=actor_pk).only("id").exists():
                raise AuditRecordingError("Audit actor was not found or is uncommitted.")
        if kyc_uuid is not None:
            if not VendorKYC.objects.using(self._using).filter(pk=kyc_uuid, vendor_id=vendor_uuid).only("id").exists():
                raise AuditRecordingError("Audit KYC revision does not belong to the target vendor or is uncommitted.")
        if subject_uuid is not None:
            if not VendorDocument.objects.using(self._using).filter(
                pk=subject_uuid, kyc_id=kyc_uuid
            ).only("id").exists():
                raise AuditRecordingError("Audit document subject does not belong to the target KYC revision.")

    def _matches_existing(
        self,
        existing: VendorStatusHistory,
        *,
        kyc_uuid: UUID | None,
        subject_uuid: UUID | None,
        actor_pk: int | str | None,
        origin: str,
        reason_code: str,
    ) -> bool:
        existing_actor = str(existing.actor_id) if existing.actor_id is not None else None
        requested_actor = str(actor_pk) if actor_pk is not None else None
        return (
            existing.kyc_id == kyc_uuid
            and existing.subject_id == subject_uuid
            and existing_actor == requested_actor
            and existing.origin == origin
            and existing.reason == reason_code
            and existing.receipt_ref is None
        )

    def _insert_history(self, history: VendorStatusHistory) -> None:
        # Enforce full validation parity with VendorStatusHistory.clean() and
        # _InsertOnly.save() on EVERY alias (default and cross-alias audit).
        if not history._state.adding:
            raise AuditRecordingError("Audit records are append-only.")
        if history.event not in _SUPPORTED_EVENTS:
            raise AuditRecordingError("Unsupported evidence audit event type.")
        if history.before is not None or history.after is not None:
            raise AuditRecordingError("Evidence audit events must not carry status transitions.")
        if history.receipt_ref is not None:
            raise AuditRecordingError("Private receipt writes are disabled on VendorStatusHistory.")
        if not isinstance(history.reason, str) or not history.reason.strip():
            raise AuditRecordingError("Audit event reason must not be blank.")
        if history.origin == "HUMAN" and history.actor_id is None:
            raise AuditRecordingError("Human audit events require an actor_id.")
        if history.origin == "SYSTEM" and history.actor_id is not None:
            raise AuditRecordingError("System audit events must not include an actor_id.")
        if history.sequence < 1:
            raise AuditRecordingError("Audit sequence must be positive.")

        if self._using == "default":
            # Uses _InsertOnly.save() -> full_clean() -> force_insert=True.
            history.save(using=self._using)
            return

        # Cross-alias safety: VendorStatusHistory.clean() queries default manager without
        # .using(self._using). Equivalent field validation runs here, ownership checks
        # already executed on self._using in _verify_relationships(), and PostgreSQL
        # CHECK/UNIQUE/composite FK/RLS/append triggers enforce DB invariants at commit.
        # ForeignKey.validate routes reads through the instance's database hint.
        # Bind this unsaved event before validation as well as on insert.
        history._state.db = self._using
        history.clean_fields(exclude=None)
        models.Model.save(history, using=self._using, force_insert=True)

    def _classify_db_error(self, exc: BaseException) -> tuple[str, str]:
        code = _extract_sqlstate(exc)
        if code == "55P03":
            return "LOCK_TIMEOUT", "Audit recording timed out waiting for sequence lock."
        if code == "40P01":
            return "DEADLOCK", "Audit recording aborted due to a database deadlock."
        if code == "57014":
            return "STATEMENT_TIMEOUT", "Audit recording timed out."
        if code in {"23505"}:
            return "DUPLICATE_CONFLICT", "Audit event conflicted with an existing sequence or operation."
        if code in {"42501"}:
            return "PERMISSION_DENIED", "Audit database role lacks required permission."
        if isinstance(exc, OperationalError):
            return "CONNECTION_UNAVAILABLE", "Audit database connection is unavailable."
        return "PERSISTENCE_ERROR", "Failed to persist evidence audit event."

    def record(self, event: EvidenceAuditEvent) -> None:
        """Persist an append-only audit row safely and idempotently."""
        self.last_error_code = None
        vendor_uuid, kyc_uuid, subject_uuid, actor_pk = self._validate_event_shape(event)
        self._assert_commit_safety()

        try:
            with transaction.atomic(using=self._using):
                self._acquire_vendor_lock(vendor_uuid)

                existing = (
                    VendorStatusHistory.objects.using(self._using)
                    .filter(vendor_id=vendor_uuid, operation_id=event.operation_id, event=event.event)
                    .first()
                )
                if existing is not None:
                    if not self._matches_existing(
                        existing,
                        kyc_uuid=kyc_uuid,
                        subject_uuid=subject_uuid,
                        actor_pk=actor_pk,
                        origin=event.origin,
                        reason_code=event.reason_code,
                    ):
                        self.last_error_code = "IDEMPOTENCY_CONFLICT"
                        raise AuditRecordingError(
                            "Conflicting audit event already exists for this operation identifier."
                        )
                    self.last_recorded_id = existing.pk
                    self.last_recorded_sequence = existing.sequence
                    self.last_was_duplicate = True
                    return

                self._verify_relationships(
                    vendor_uuid=vendor_uuid,
                    kyc_uuid=kyc_uuid,
                    subject_uuid=subject_uuid,
                    actor_pk=actor_pk,
                )

                max_seq = (
                    VendorStatusHistory.objects.using(self._using)
                    .filter(vendor_id=vendor_uuid)
                    .aggregate(max_seq=Max("sequence"))["max_seq"]
                )
                next_seq = (max_seq or 0) + 1

                history = VendorStatusHistory(
                    vendor_id=vendor_uuid,
                    kyc_id=kyc_uuid,
                    actor_id=actor_pk,
                    origin=event.origin,
                    event=event.event,
                    subject_id=subject_uuid,
                    reason=event.reason_code,
                    receipt_ref=None,
                    operation_id=event.operation_id,
                    sequence=next_seq,
                )
                self._insert_history(history)

                self.last_recorded_id = history.pk
                self.last_recorded_sequence = history.sequence
                self.last_was_duplicate = False
        except AuditRecordingError:
            raise
        except ObjectDoesNotExist as exc:
            self.last_error_code = "TARGET_NOT_FOUND"
            raise AuditRecordingError("Audit target vendor was not found.") from exc
        except (ValidationError, IntegrityError, OperationalError, DatabaseError) as exc:
            err_code, msg = self._classify_db_error(exc)
            self.last_error_code = err_code
            raise AuditRecordingError(msg) from exc


# Prepare Disposed Audit Payload
def prepare_disposed_audit_payload(event: EvidenceAuditEvent, *, sequence: int) -> dict[str, object]:
    """Validate and format an ``EVIDENCE_DISPOSED`` draft payload without DB writes."""
    if not isinstance(event, EvidenceAuditEvent) or event.event != "EVIDENCE_DISPOSED":
        raise AuditRecordingError("Expected an EVIDENCE_DISPOSED audit event.")
    if event.receipt_ref is not None:
        raise AuditRecordingError("Private receipt writes are disabled on VendorStatusHistory.")
    return event.to_history_payload(sequence=sequence)
