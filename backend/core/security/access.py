"""Authorization and evidence audit contracts for sensitive field access.

These interfaces enforce least-privilege access control and fail-closed audit
logging around decryption without bypassing ``SensitiveSchemaOnly`` guards on
database models. No plaintext sensitive values are ever stored in requests,
decisions, exceptions, or audit events.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
import re
from uuid import UUID, uuid4

from .exceptions import SecurityError
from .private_storage import OPAQUE_REF_RE

_CODE_RE = re.compile(r"\A[A-Z][A-Z0-9_]{0,63}\Z")
_EVIDENCE_EVENTS = frozenset({"EVIDENCE_ACCESSED", "EVIDENCE_DISPOSED"})
_VALID_ORIGINS = frozenset({"HUMAN", "SYSTEM"})


# Sensitive Access Denied Error
class SensitiveAccessDeniedError(SecurityError):
    """Raised when an actor is not authorized to decrypt or reveal sensitive data."""


# Audit Recording Error
class AuditRecordingError(SecurityError):
    """Raised when a required sensitive-access audit event cannot be recorded."""


# Access Purpose
class AccessPurpose(StrEnum):
    """Controlled business purposes permitting sensitive field decryption."""

    KYC_REVIEW = "KYC_REVIEW"
    BANK_VERIFICATION = "BANK_VERIFICATION"
    COMPLIANCE_AUDIT = "COMPLIANCE_AUDIT"
    FULFILLMENT_DISPATCH = "FULFILLMENT_DISPATCH"
    RETURN_PICKUP = "RETURN_PICKUP"
    VENDOR_SELF_VIEW = "VENDOR_SELF_VIEW"
    EVIDENCE_DISPOSAL = "EVIDENCE_DISPOSAL"


# Normalize ID
def _normalize_id(value: str | int | UUID, label: str) -> str:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if not isinstance(value, str) or not value.strip():
        raise SensitiveAccessDeniedError(f"Invalid {label} identifier.")
    cleaned = value.strip()
    try:
        return str(UUID(cleaned))
    except ValueError:
        return cleaned


def _validate_reason_code(value: str) -> str:
    if not isinstance(value, str) or not _CODE_RE.match(value.strip()):
        raise SensitiveAccessDeniedError("A controlled uppercase reason code is required.")
    return value.strip()


# Sensitive Access Request
@dataclass(frozen=True, slots=True)
class SensitiveAccessRequest:
    """Immutable authorization context for a sensitive reveal/decryption attempt."""

    actor_id: str | UUID | None
    actor_is_authenticated: bool
    vendor_id: str | UUID
    target_model: str
    record_id: str | UUID
    field_names: frozenset[str]
    purpose: AccessPurpose
    reason_code: str
    required_permission: str
    permissions: frozenset[str] = field(default_factory=frozenset)
    actor_vendor_ids: frozenset[str] = field(default_factory=frozenset)
    allow_vendor_self_view: bool = False
    origin: str = "HUMAN"
    operation_id: UUID = field(default_factory=uuid4)
    kyc_id: str | UUID | None = None
    subject_id: str | UUID | None = None

    def __post_init__(self) -> None:
        vendor_id = _normalize_id(self.vendor_id, "vendor_id")
        record_id = _normalize_id(self.record_id, "record_id")
        reason_code = _validate_reason_code(self.reason_code)
        if not isinstance(self.purpose, AccessPurpose):
            raise SensitiveAccessDeniedError("A valid AccessPurpose is required.")
        if not isinstance(self.required_permission, str) or not self.required_permission.strip():
            raise SensitiveAccessDeniedError("A required permission code must be specified.")
        if self.origin not in _VALID_ORIGINS:
            raise SensitiveAccessDeniedError("Invalid access origin.")
        if not self.field_names:
            raise SensitiveAccessDeniedError("At least one target field name is required.")
        normalized_vendors = frozenset(_normalize_id(v, "actor_vendor_id") for v in self.actor_vendor_ids)
        object.__setattr__(self, "vendor_id", vendor_id)
        object.__setattr__(self, "record_id", record_id)
        object.__setattr__(self, "reason_code", reason_code)
        object.__setattr__(self, "actor_vendor_ids", normalized_vendors)
        if self.actor_id is not None:
            object.__setattr__(self, "actor_id", _normalize_id(self.actor_id, "actor_id"))
        if self.kyc_id is not None:
            object.__setattr__(self, "kyc_id", _normalize_id(self.kyc_id, "kyc_id"))
        if self.subject_id is not None:
            object.__setattr__(self, "subject_id", _normalize_id(self.subject_id, "subject_id"))

    def __repr__(self) -> str:
        return (
            f"SensitiveAccessRequest(target_model={self.target_model!r}, "
            f"fields={sorted(self.field_names)!r}, purpose={self.purpose.value!r}, "
            f"origin={self.origin!r})"
        )


# Sensitive Access Decision
@dataclass(frozen=True, slots=True)
class SensitiveAccessDecision:
    """Authorization outcome without leaking sensitive field values."""

    allowed: bool
    reason_code: str
    denied_reason: str | None = None


# Sensitive Access Authorizer
class SensitiveAccessAuthorizer(ABC):
    """Provider-independent policy interface guarding sensitive field reveals."""

    @abstractmethod
    def authorize(self, request: SensitiveAccessRequest) -> SensitiveAccessDecision:
        """Return an explicit allow/deny decision for the given access request."""


# Default Deny Authorizer
class DefaultDenyAuthorizer(SensitiveAccessAuthorizer):
    """Fail-closed default policy that denies all sensitive data reveals."""

    def authorize(self, request: SensitiveAccessRequest) -> SensitiveAccessDecision:
        return SensitiveAccessDecision(
            allowed=False,
            reason_code="DEFAULT_DENY",
            denied_reason="Sensitive data access is denied by default policy.",
        )


# Scoped Role Authorizer
class ScopedRoleAuthorizer(SensitiveAccessAuthorizer):
    """Development/test RBAC policy enforcing vendor scoping and explicit permissions.

    Rules:
    1. Reject unauthenticated actors or human requests without an ``actor_id``.
    2. For ``AccessPurpose.VENDOR_SELF_VIEW``, allow only if ``allow_vendor_self_view``
       is enabled and ``request.vendor_id`` belongs to ``request.actor_vendor_ids``.
    3. For privileged staff/platform purposes, require ``request.required_permission``
       in ``request.permissions``.
    """

    def authorize(self, request: SensitiveAccessRequest) -> SensitiveAccessDecision:
        if not request.actor_is_authenticated:
            return SensitiveAccessDecision(
                allowed=False,
                reason_code="UNAUTHENTICATED",
                denied_reason="Authentication is required for sensitive data access.",
            )
        if request.origin == "HUMAN" and request.actor_id is None:
            return SensitiveAccessDecision(
                allowed=False,
                reason_code="MISSING_ACTOR",
                denied_reason="A human actor identifier is required.",
            )

        if request.purpose == AccessPurpose.VENDOR_SELF_VIEW:
            if request.allow_vendor_self_view and request.vendor_id in request.actor_vendor_ids:
                return SensitiveAccessDecision(allowed=True, reason_code="VENDOR_SELF_AUTHORIZED")
            return SensitiveAccessDecision(
                allowed=False,
                reason_code="CROSS_VENDOR_DENIED",
                denied_reason="Access to another vendor's sensitive data is denied.",
            )

        if request.required_permission in request.permissions:
            return SensitiveAccessDecision(allowed=True, reason_code="PERMISSION_GRANTED")

        return SensitiveAccessDecision(
            allowed=False,
            reason_code="MISSING_PERMISSION",
            denied_reason="Actor lacks the required permission for sensitive data access.",
        )


# Evidence Audit Event
@dataclass(frozen=True, slots=True)
class EvidenceAuditEvent:
    """Metadata-only audit record compatible with ``VendorStatusHistory`` schema.

    Never carries plaintext PII, ciphertext, or storage paths.
    """

    event: str
    vendor_id: str
    kyc_id: str | None
    subject_id: str | None
    actor_id: str | None
    origin: str
    reason_code: str
    operation_id: UUID
    field_names: frozenset[str] = field(default_factory=frozenset)
    receipt_ref: str | None = None
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __post_init__(self) -> None:
        if self.event not in _EVIDENCE_EVENTS:
            raise AuditRecordingError("Unsupported evidence audit event type.")
        if self.origin not in _VALID_ORIGINS:
            raise AuditRecordingError("Invalid audit event origin.")
        if self.origin == "HUMAN" and not self.actor_id:
            raise AuditRecordingError("Human audit events require an actor_id.")
        if self.origin == "SYSTEM" and self.actor_id is not None:
            raise AuditRecordingError("System audit events must not include an actor_id.")
        if not _CODE_RE.match(self.reason_code):
            raise AuditRecordingError("Audit event reason_code must be a controlled uppercase code.")
        if self.receipt_ref is not None and not OPAQUE_REF_RE.match(self.receipt_ref):
            raise AuditRecordingError("Audit receipt_ref must be an opaque identifier.")

    def to_history_payload(self, *, sequence: int) -> dict[str, object]:
        """Return a draft dict aligned with ``vendors.models.VendorStatusHistory``.

        NOTE: Does NOT write to the database or bypass ``SensitiveSchemaOnly``
        or ``VendorStatusHistory.clean()`` (which currently blocks ``receipt_ref``).
        """
        if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1:
            raise AuditRecordingError("Audit sequence must be a positive integer.")
        return {
            "vendor_id": self.vendor_id,
            "kyc_id": self.kyc_id,
            "actor_id": self.actor_id,
            "origin": self.origin,
            "event": self.event,
            "subject_id": self.subject_id,
            "reason": self.reason_code,
            "receipt_ref": self.receipt_ref,
            "operation_id": self.operation_id,
            "sequence": sequence,
        }


# Evidence Audit Recorder
class EvidenceAuditRecorder(ABC):
    """Interface for recording ``EVIDENCE_ACCESSED`` / ``EVIDENCE_DISPOSED`` events."""

    @abstractmethod
    def record(self, event: EvidenceAuditEvent) -> None:
        """Persist or dispatch the metadata-only audit event."""


# Disabled Evidence Audit Recorder
class DisabledEvidenceAuditRecorder(EvidenceAuditRecorder):
    """Default placeholder while ``SensitiveSchemaOnly`` database writes remain locked."""

    def record(self, event: EvidenceAuditEvent) -> None:
        raise AuditRecordingError(
            "Evidence audit persistence is disabled while SensitiveSchemaOnly guards are active."
        )


# In Memory Evidence Audit Recorder
class InMemoryEvidenceAuditRecorder(EvidenceAuditRecorder):
    """In-memory recorder exclusively for development and automated tests."""

    def __init__(self) -> None:
        self.events: list[EvidenceAuditEvent] = []

    def record(self, event: EvidenceAuditEvent) -> None:
        if not isinstance(event, EvidenceAuditEvent):
            raise AuditRecordingError("Expected an EvidenceAuditEvent instance.")
        self.events.append(event)


# Authorize And Audit
def authorize_and_audit(
    *,
    request: SensitiveAccessRequest,
    authorizer: SensitiveAccessAuthorizer,
    audit_recorder: EvidenceAuditRecorder | None = None,
    audit_event_type: str = "EVIDENCE_ACCESSED",
) -> SensitiveAccessDecision:
    """Enforce fail-closed authorization and optional fail-closed audit recording."""
    if not isinstance(request, SensitiveAccessRequest):
        raise SensitiveAccessDeniedError("A valid SensitiveAccessRequest is required.")
    if not isinstance(authorizer, SensitiveAccessAuthorizer):
        raise SensitiveAccessDeniedError("A valid SensitiveAccessAuthorizer is required.")

    decision = authorizer.authorize(request)
    if not isinstance(decision, SensitiveAccessDecision) or not decision.allowed:
        raise SensitiveAccessDeniedError(
            decision.denied_reason if isinstance(decision, SensitiveAccessDecision) and decision.denied_reason
            else "Sensitive data access was denied."
        )

    if audit_recorder is not None:
        if not isinstance(audit_recorder, EvidenceAuditRecorder):
            raise AuditRecordingError("A valid EvidenceAuditRecorder is required.")
        event = EvidenceAuditEvent(
            event=audit_event_type,
            vendor_id=request.vendor_id,
            kyc_id=request.kyc_id,
            subject_id=request.subject_id,
            actor_id=request.actor_id,
            origin=request.origin,
            reason_code=request.reason_code,
            operation_id=request.operation_id,
            field_names=request.field_names,
        )
        # Fail closed: if audit recording raises, caller must NOT reveal plaintext.
        audit_recorder.record(event)

    return decision
