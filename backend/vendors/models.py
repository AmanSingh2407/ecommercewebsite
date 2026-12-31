"""Seller identity and evidence schema. No onboarding or storage services yet."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower, Now, Trim
from django.utils import timezone
from django.utils.text import slugify

from core.models import BaseModel


# Timestamp Default Base
class _TimestampDefaultBase(BaseModel):
    """Add PostgreSQL CURRENT_TIMESTAMP defaults without altering shared core.BaseModel."""

    created_at = models.DateTimeField(auto_now_add=True, db_default=Now())
    updated_at = models.DateTimeField(auto_now=True, db_default=Now())

    class Meta:
        abstract = True


# Protected Query Set
class ProtectedQuerySet(models.QuerySet):
    """Normal bulk paths skip instance validation. SQL needs separate protections."""

    def _deny(self, *args, **kwargs):
        raise ValidationError("Bulk changes and deletion are disabled for seller records.")

    bulk_create = bulk_update = update = delete = _deny


# Sensitive Schema Only
class SensitiveSchemaOnly:
    """Non-model guard until authenticated encryption and private storage are approved."""

    # Save Enforcement
    def save(self, **kwargs):
        raise ValidationError("Sensitive seller writes are disabled.")

    def save_base(self, **kwargs):
        # Also reject fixture loading through Django's raw instance path.
        raise ValidationError("Sensitive seller writes are disabled.")

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Sensitive seller deletion is disabled.")


# Insert Only
class _InsertOnly:
    # Save Enforcement
    def save(self, **kwargs):
        if not self._state.adding or kwargs.get("force_update") or kwargs.get("update_fields"):
            raise ValidationError("This record is append-only.")
        self.full_clean()
        kwargs["force_insert"] = True
        super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("This record is append-only.")


# Nonblank
def _nonblank(instance, fields):
    for name in fields:
        value = getattr(instance, name)
        if value is not None and not str(value).strip():
            raise ValidationError({name: "Blank values are not allowed."})


# Opaque
def _opaque(value):
    if value is not None:
        RegexValidator(
            r"\A[A-Za-z0-9_-]+\Z", "Use an opaque reference, never a URL or path."
        )(value)


# Vendor Status
class VendorStatus(models.TextChoices):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    HOLD = "HOLD"
    SUSPENDED = "SUSPENDED"
    CLOSED = "CLOSED"


# Vendor Store Account Entity
class Vendor(_TimestampDefaultBase):
    """Selling business identity.

    store_name, slug, and commission_rate are nullable in Stage 1 to avoid
    fabricating values for existing rows; Stage 2 may enforce NOT NULL after
    an approved business backfill. Future OrderItem/settlement records MUST
    snapshot commission_rate at order placement time so subsequent rate
    changes never alter historical orders or payouts.
    """

    store_name = models.CharField(max_length=150, null=True, blank=False)
    slug = models.SlugField(max_length=160, unique=True, null=True, blank=False)
    commission_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=False)
    status = models.CharField(max_length=12, choices=VendorStatus, default=VendorStatus.PENDING)

    # Public storefront fields (SPA-6 — strictly separate from legal/KYC/private operational data).
    store_description = models.TextField(max_length=2000, blank=True, default="")
    public_email = models.EmailField(max_length=254, blank=True, default="")
    public_phone = models.CharField(max_length=20, blank=True, default="")
    website_url = models.URLField(max_length=300, blank=True, default="")
    public_address = models.JSONField(default=dict, blank=True)
    social_links = models.JSONField(default=dict, blank=True)
    # Vendor storefront media associations (SPA-12F — strictly separate from personal avatars & KYC).
    logo_asset = models.ForeignKey(
        "media_assets.MediaAsset",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="store_logo_vendors",
    )
    logo_updated_at = models.DateTimeField(null=True, blank=True)
    banner_asset = models.ForeignKey(
        "media_assets.MediaAsset",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="store_banner_vendors",
    )
    banner_updated_at = models.DateTimeField(null=True, blank=True)

    objects = ProtectedQuerySet.as_manager()

    class Meta:
        base_manager_name = "objects"
        constraints = [
            models.CheckConstraint(condition=Q(status__in=VendorStatus.values), name="vendor_status_valid"),
            models.CheckConstraint(
                condition=Q(store_name__isnull=True)
                | (Q(store_name=Trim(F("store_name"))) & ~Q(store_name="")),
                name="vendor_store_name_valid",
            ),
            models.CheckConstraint(
                condition=Q(slug__isnull=True)
                | (
                    Q(slug=Lower(Trim(F("slug"))))
                    & ~Q(slug="")
                    & Q(slug__regex=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
                ),
                name="vendor_slug_norm",
            ),
            models.CheckConstraint(
                condition=Q(commission_rate__isnull=True)
                | Q(commission_rate__gte=Decimal("0.00"), commission_rate__lte=Decimal("100.00")),
                name="vendor_commission_range",
            ),
            models.CheckConstraint(
                condition=Q(website_url="") | Q(website_url__startswith="https://"),
                name="vendor_website_https_chk",
            ),
            models.CheckConstraint(
                condition=Q(public_email=Lower(Trim("public_email"))),
                name="vendor_public_email_norm_chk",
            ),
            models.CheckConstraint(
                condition=Q(public_phone=Trim("public_phone")),
                name="vendor_public_phone_trim_chk",
            ),
        ]
        indexes = [models.Index(fields=["status", "created_at"], name="vendor_status_created")]

    # Model Validation
    def clean(self):
        if self.store_name is not None:
            self.store_name = self.store_name.strip()
            if not self.store_name:
                raise ValidationError({"store_name": "Blank values are not allowed."})
        if self.slug is not None:
            normalized = slugify(self.slug)
            if not normalized:
                raise ValidationError({"slug": "Blank values are not allowed."})
            self.slug = normalized
        if self.public_email:
            self.public_email = self.public_email.strip().lower()
        if self.public_phone:
            self.public_phone = self.public_phone.strip()
        if self.website_url:
            self.website_url = self.website_url.strip()
            if not self.website_url.startswith("https://"):
                raise ValidationError({"website_url": "Website URL must use HTTPS."})
        if not isinstance(self.public_address, dict):
            raise ValidationError({"public_address": "Expected a JSON object."})
        if not isinstance(self.social_links, dict):
            raise ValidationError({"social_links": "Expected a JSON object."})
        if self.commission_rate is not None:
            if self.commission_rate < Decimal("0.00") or self.commission_rate > Decimal("100.00"):
                raise ValidationError({"commission_rate": "Commission rate must be between 0 and 100."})
        if self._state.adding and self.status != VendorStatus.PENDING:
            raise ValidationError("A new vendor must start pending.")
        if not self._state.adding:
            prior = Vendor.objects.values_list("status", flat=True).get(pk=self.pk)
            if prior == self.status:
                return
            if prior == VendorStatus.CLOSED:
                raise ValidationError("A closed vendor cannot reopen.")
            if self.status == VendorStatus.ACTIVE:
                raise ValidationError("Activation requires the future eligibility service.")
            if self.status == VendorStatus.PENDING or (
                self.status == VendorStatus.HOLD and prior == VendorStatus.PENDING
            ):
                raise ValidationError("Invalid vendor transition.")

    _UPDATABLE_FIELDS = frozenset({
        "status",
        "store_name",
        "slug",
        "store_description",
        "public_email",
        "public_phone",
        "website_url",
        "public_address",
        "social_links",
        "logo_asset",
        "logo_updated_at",
        "banner_asset",
        "banner_updated_at",
        "updated_at",
    })

    # Save Enforcement
    def save(self, **kwargs):
        if not self._state.adding:
            requested = kwargs.get("update_fields")
            if requested is None:
                kwargs["update_fields"] = ["status", "updated_at"]
            else:
                field_set = set(requested)
                disallowed = field_set - self._UPDATABLE_FIELDS
                if disallowed:
                    raise ValidationError("Only approved vendor fields may be updated.")
                field_set.add("updated_at")
                kwargs["update_fields"] = sorted(field_set)
        self.full_clean()
        if self._state.adding:
            kwargs["force_insert"] = True
        super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Close vendors instead of deleting them.")


# Membership Role
class MembershipRole(models.TextChoices):
    OWNER = "OWNER"
    STAFF = "STAFF"


# Vendor Owner / Staff Affiliation (One Active Membership Per User)
class VendorMembership(_TimestampDefaultBase):
    vendor = models.ForeignKey(Vendor, models.PROTECT, related_name="memberships", db_index=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="vendor_memberships")
    role = models.CharField(max_length=8, choices=MembershipRole)
    revoked_at = models.DateTimeField(null=True, blank=True)

    objects = ProtectedQuerySet.as_manager()

    class Meta:
        base_manager_name = "objects"
        constraints = [
            # Ensures at most one owner. The last-owner rule needs a transaction.
            models.UniqueConstraint(
                fields=["vendor"], condition=Q(role=MembershipRole.OWNER, revoked_at=None),
                name="vendor_one_current_owner",
            ),
            models.UniqueConstraint(
                fields=["user"], condition=Q(revoked_at=None), name="vendor_one_affiliation",
            ),
            models.CheckConstraint(condition=Q(role__in=MembershipRole.values), name="vendor_member_role"),
            models.CheckConstraint(
                condition=Q(revoked_at=None) | Q(revoked_at__gte=F("created_at")),
                name="vendor_revocation_time",
            ),
        ]
        indexes = [models.Index(fields=["vendor", "revoked_at"], name="vendor_member_period")]

    # Model Validation
    def clean(self):
        if not self._state.adding:
            prior = VendorMembership.objects.get(pk=self.pk)
            if (prior.vendor_id, prior.user_id, prior.role) != (self.vendor_id, self.user_id, self.role):
                raise ValidationError("Membership identity and role are immutable.")
            if prior.revoked_at is not None:
                raise ValidationError("Revoked memberships cannot be changed.")

    # Save Enforcement
    def save(self, **kwargs):
        self.full_clean()
        if self._state.adding:
            kwargs["force_insert"] = True
        else:
            kwargs["update_fields"] = ["revoked_at", "updated_at"]
        super().save(**kwargs)

    # Delete Enforcement
    def delete(self, **kwargs):
        raise ValidationError("Preserve membership history.")


# KYC State
class KYCState(models.TextChoices):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    REVIEWING = "REVIEWING"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    REJECTED = "REJECTED"
    APPROVED = "APPROVED"
    WITHDRAWN = "WITHDRAWN"


# Tax Path
class TaxPath(models.TextChoices):
    GSTIN = "GSTIN"
    ENROLMENT = "ENROLMENT"
    EXEMPT = "EXEMPT"


# Identity Check
class IdentityCheck(models.TextChoices):
    PENDING = "PENDING"
    PASS = "PASS"
    FAIL = "FAIL"


OPEN_STATES = (KYCState.DRAFT, KYCState.SUBMITTED, KYCState.REVIEWING)
REVIEW_STATES = (KYCState.REVIEWING, KYCState.CHANGES_REQUESTED, KYCState.REJECTED, KYCState.APPROVED)


# Versioned Vendor KYC Revision
class VendorKYC(SensitiveSchemaOnly, _TimestampDefaultBase):
    vendor = models.ForeignKey(Vendor, models.PROTECT, related_name="kyc_revisions", db_index=False)
    revision = models.IntegerField()
    state = models.CharField(max_length=20, choices=KYCState, default=KYCState.DRAFT)
    # Binary columns describe storage only. They provide no encryption.
    legal_name = models.BinaryField(null=True, blank=True)
    trade_name = models.CharField(max_length=150, null=True, blank=True)
    constitution = models.CharField(max_length=40, null=True, blank=True)
    pan_cipher = models.BinaryField(null=True, blank=True)
    pan_match = models.BinaryField(null=True, blank=True)
    tax_path = models.CharField(max_length=16, choices=TaxPath, null=True, blank=True)
    tax_id_cipher = models.BinaryField(null=True, blank=True)
    identity_check = models.CharField(max_length=10, choices=IdentityCheck, default=IdentityCheck.PENDING)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, related_name="vendor_reviews", null=True, blank=True,
    )
    valid_until = models.DateTimeField(null=True, blank=True)

    objects = ProtectedQuerySet.as_manager()

    class Meta:
        base_manager_name = "objects"
        constraints = [
            models.UniqueConstraint(fields=["vendor", "revision"], name="kyc_vendor_revision"),
            models.UniqueConstraint(
                fields=["vendor"], condition=Q(state__in=OPEN_STATES), name="kyc_one_open",
            ),
            # Target for the future composite FK from vendor history.
            models.UniqueConstraint(fields=["vendor", "id"], name="kyc_vendor_id_pair"),
            models.CheckConstraint(condition=Q(revision__gte=1), name="kyc_positive_revision"),
            models.CheckConstraint(condition=Q(state__in=KYCState.values), name="kyc_state_valid"),
            models.CheckConstraint(
                condition=Q(state=KYCState.WITHDRAWN)
                | Q(state=KYCState.DRAFT, submitted_at=None)
                | (~Q(state=KYCState.DRAFT) & Q(submitted_at__isnull=False)),
                name="kyc_submission_time",
            ),
            models.CheckConstraint(
                condition=Q(state=KYCState.WITHDRAWN)
                | Q(state__in=REVIEW_STATES, reviewer__isnull=False)
                | Q(state__in=[KYCState.DRAFT, KYCState.SUBMITTED], reviewer=None),
                name="kyc_reviewer_state",
            ),
            models.CheckConstraint(
                condition=Q(tax_path=None) | Q(tax_path__in=TaxPath.values), name="kyc_tax_path",
            ),
            models.CheckConstraint(
                condition=Q(tax_path=None, tax_id_cipher=None)
                | Q(tax_path=TaxPath.EXEMPT, tax_id_cipher=None)
                | Q(tax_path__isnull=False, tax_path__in=[TaxPath.GSTIN, TaxPath.ENROLMENT],
                    tax_id_cipher__isnull=False),
                name="kyc_tax_identifier",
            ),
            models.CheckConstraint(
                condition=Q(pan_cipher=None, pan_match=None)
                | Q(pan_cipher__isnull=False, pan_match__isnull=False),
                name="kyc_pan_pair",
            ),
            models.CheckConstraint(
                condition=Q(identity_check__in=IdentityCheck.values), name="kyc_identity_result",
            ),
            models.CheckConstraint(
                condition=Q(submitted_at=None)
                | Q(legal_name__isnull=False, constitution__isnull=False, pan_cipher__isnull=False,
                    tax_path__isnull=False),
                name="kyc_submission_inputs",
            ),
            models.CheckConstraint(
                condition=~Q(state=KYCState.APPROVED) | Q(identity_check=IdentityCheck.PASS),
                name="kyc_approval_identity",
            ),
            models.CheckConstraint(
                condition=Q(valid_until=None)
                | Q(submitted_at__isnull=False, valid_until__gt=F("submitted_at")),
                name="kyc_validity_period",
            ),
        ]
        indexes = [
            models.Index(fields=["state", "submitted_at"], name="kyc_review_queue"),
            models.Index(fields=["pan_match"], condition=Q(pan_match__isnull=False), name="kyc_pan_lookup"),
        ]

    # Model Validation
    def clean(self):
        _nonblank(self, ("trade_name", "constitution", "tax_path"))
        if not isinstance(self.revision, int) or self.revision < 1:
            raise ValidationError({"revision": "Revision numbers start at one."})
        if not self._state.adding:
            prior = VendorKYC.objects.get(pk=self.pk)
            if prior.vendor_id != self.vendor_id or prior.revision != self.revision:
                raise ValidationError("KYC revision identity is immutable.")
            if prior.state not in OPEN_STATES:
                raise ValidationError("A decided revision is immutable.")
            if prior.state != KYCState.DRAFT:
                if self.state == KYCState.DRAFT:
                    raise ValidationError("Resubmission requires a new revision.")
                fields = ("legal_name", "trade_name", "constitution", "pan_cipher", "pan_match",
                          "tax_path", "tax_id_cipher", "submitted_at")
                if any(getattr(prior, key) != getattr(self, key) for key in fields):
                    raise ValidationError("Submitted evidence is frozen.")


# Document Kind
class DocumentKind(models.TextChoices):
    BUSINESS_PROOF = "BUSINESS_PROOF"
    CANCELLED_CHEQUE = "CANCELLED_CHEQUE"
    PAN_PROOF = "PAN_PROOF"
    TAX_PROOF = "TAX_PROOF"


# Document State
class DocumentState(models.TextChoices):
    QUARANTINED = "QUARANTINED"
    CLEAN = "CLEAN"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


DIGEST_PATTERN = r"^[0-9a-f]{64}$"


# Vendor KYC Verification Documents
class VendorDocument(SensitiveSchemaOnly, _TimestampDefaultBase):
    kyc = models.ForeignKey(VendorKYC, models.PROTECT, related_name="documents", db_index=False)
    kind = models.CharField(max_length=20, choices=DocumentKind)
    object_ref = models.CharField(max_length=255, unique=True, validators=[_opaque])
    digest = models.CharField(max_length=64, validators=[RegexValidator(DIGEST_PATTERN)])
    media_type = models.CharField(max_length=40)
    byte_size = models.BigIntegerField()
    # Optional SPA-12G link to centralized MediaAsset (NULL for legacy private_storage rows).
    media_asset = models.ForeignKey(
        "media_assets.MediaAsset",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="vendor_documents",
    )
    state = models.CharField(max_length=12, choices=DocumentState, default=DocumentState.QUARANTINED)
    # Never store sensitive document contents/identifiers in rejection_reason.
    rejection_reason = models.CharField(max_length=255, null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, related_name="reviewed_vendor_documents",
        null=True, blank=True,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    objects = ProtectedQuerySet.as_manager()

    class Meta:
        base_manager_name = "objects"
        constraints = [
            models.UniqueConstraint(fields=["kyc", "kind", "digest"], name="vendor_doc_unique_content"),
            models.CheckConstraint(condition=Q(kind__in=DocumentKind.values), name="vendor_doc_kind"),
            models.CheckConstraint(condition=Q(byte_size__gt=0), name="vendor_doc_size"),
            models.CheckConstraint(condition=Q(state__in=DocumentState.values), name="vendor_doc_state"),
            models.CheckConstraint(condition=Q(digest__regex=DIGEST_PATTERN), name="vendor_doc_digest"),
            models.CheckConstraint(
                condition=(
                    Q(state=DocumentState.REJECTED, rejection_reason__isnull=False)
                    & Q(rejection_reason=Trim(F("rejection_reason")))
                    & ~Q(rejection_reason="")
                )
                | (~Q(state=DocumentState.REJECTED) & Q(rejection_reason__isnull=True)),
                name="vendor_doc_rejection_reason",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        state__in=[DocumentState.VERIFIED, DocumentState.REJECTED],
                        reviewed_by__isnull=False,
                        reviewed_at__isnull=False,
                    )
                )
                | (
                    ~Q(state__in=[DocumentState.VERIFIED, DocumentState.REJECTED])
                    & Q(reviewed_by__isnull=True, reviewed_at__isnull=True)
                ),
                name="vendor_doc_review_audit",
            ),
        ]
        indexes = [models.Index(fields=["kyc", "state"], name="vendor_doc_review")]


# Bank State
class BankState(models.TextChoices):
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"


# Encrypted Vendor Payout Bank Account
class VendorBankAccount(SensitiveSchemaOnly, _TimestampDefaultBase):
    kyc = models.OneToOneField(VendorKYC, models.PROTECT, related_name="bank_account")
    holder_cipher = models.BinaryField()
    number_cipher = models.BinaryField()
    number_match = models.BinaryField()
    routing_cipher = models.BinaryField()
    state = models.CharField(max_length=10, choices=BankState, default=BankState.PENDING)
    checked_at = models.DateTimeField(null=True, blank=True)
    evidence_ref = models.CharField(max_length=160, null=True, blank=True, validators=[_opaque])
    # Optional SPA-12G link to supporting bank verification proof (NEVER auto-verifies account).
    evidence_media_asset = models.ForeignKey(
        "media_assets.MediaAsset",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="vendor_bank_accounts",
    )

    objects = ProtectedQuerySet.as_manager()

    class Meta:
        base_manager_name = "objects"
        constraints = [
            models.CheckConstraint(condition=Q(state__in=BankState.values), name="vendor_bank_state"),
            models.CheckConstraint(
                condition=Q(state=BankState.PENDING, checked_at=None, evidence_ref=None)
                | (~Q(state=BankState.PENDING)
                   & Q(checked_at__isnull=False, evidence_ref__isnull=False) & ~Q(evidence_ref="")),
                name="vendor_bank_receipt",
            ),
        ]
        indexes = [models.Index(fields=["number_match"], name="vendor_bank_lookup")]


# Seller Agreement Version & Acceptance
class SellerAgreement(_InsertOnly, _TimestampDefaultBase):
    version = models.CharField(max_length=32, unique=True)
    object_ref = models.CharField(max_length=255, unique=True, validators=[_opaque])
    digest = models.CharField(max_length=64, validators=[RegexValidator(DIGEST_PATTERN)])
    effective_at = models.DateTimeField(unique=True)

    objects = ProtectedQuerySet.as_manager()

    class Meta:
        base_manager_name = "objects"
        constraints = [
            models.CheckConstraint(condition=Q(digest__regex=DIGEST_PATTERN), name="seller_terms_digest"),
        ]

    # Model Validation
    def clean(self):
        _nonblank(self, ("version",))
        if self._state.adding and self.effective_at:
            if timezone.is_naive(self.effective_at) or self.effective_at < timezone.now():
                raise ValidationError("Use a future, timezone-aware agreement date.")


# Seller Agreement Acceptance
class SellerAgreementAcceptance(_InsertOnly, _TimestampDefaultBase):
    agreement = models.ForeignKey(SellerAgreement, models.PROTECT, related_name="acceptances")
    membership = models.ForeignKey(
        VendorMembership, models.PROTECT, related_name="agreement_acceptances", db_index=False,
    )

    objects = ProtectedQuerySet.as_manager()

    class Meta:
        base_manager_name = "objects"
        constraints = [
            models.UniqueConstraint(fields=["membership", "agreement"], name="seller_acceptance_once"),
        ]

    # Model Validation
    def clean(self):
        if self._state.adding and self.membership_id:
            if not VendorMembership.objects.filter(
                pk=self.membership_id, role=MembershipRole.OWNER, revoked_at=None,
            ).exists():
                raise ValidationError("A current owner must accept the agreement.")


# Event Origin
class EventOrigin(models.TextChoices):
    HUMAN = "HUMAN"
    SYSTEM = "SYSTEM"


# Vendor Event
class VendorEvent(models.TextChoices):
    SUBMITTED = "SUBMITTED"
    REVIEW_STARTED = "REVIEW_STARTED"
    PAN_CHECKED = "PAN_CHECKED"
    TAX_CHECKED = "TAX_CHECKED"
    DOCUMENT_CHECKED = "DOCUMENT_CHECKED"
    BANK_CHECKED = "BANK_CHECKED"
    APPROVED = "APPROVED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"
    REVISION_CREATED = "REVISION_CREATED"
    REGISTERED = "REGISTERED"
    MEMBER_GRANTED = "MEMBER_GRANTED"
    MEMBER_REVOKED = "MEMBER_REVOKED"
    AGREEMENT_ACCEPTED = "AGREEMENT_ACCEPTED"
    SITE_CHANGED = "SITE_CHANGED"
    ACTIVATED = "ACTIVATED"
    HELD = "HELD"
    SUSPENDED = "SUSPENDED"
    REACTIVATED = "REACTIVATED"
    CLOSED = "CLOSED"
    EVIDENCE_ACCESSED = "EVIDENCE_ACCESSED"
    EVIDENCE_DISPOSED = "EVIDENCE_DISPOSED"
    STORE_PROFILE_UPDATED = "STORE_PROFILE_UPDATED"
    STORE_LOGO_UPDATED = "STORE_LOGO_UPDATED"
    STORE_LOGO_REMOVED = "STORE_LOGO_REMOVED"
    STORE_BANNER_UPDATED = "STORE_BANNER_UPDATED"
    STORE_BANNER_REMOVED = "STORE_BANNER_REMOVED"
    NOTIFICATION_PREFERENCES_UPDATED = "NOTIFICATION_PREFERENCES_UPDATED"
    COUPON_CREATED = "COUPON_CREATED"
    COUPON_UPDATED = "COUPON_UPDATED"
    COUPON_ACTIVATED = "COUPON_ACTIVATED"
    COUPON_DEACTIVATED = "COUPON_DEACTIVATED"


TERMINAL_EVENTS = (
    VendorEvent.APPROVED, VendorEvent.REJECTED, VendorEvent.CHANGES_REQUESTED, VendorEvent.WITHDRAWN,
)
REVISION_EVENTS = TERMINAL_EVENTS + (
    VendorEvent.SUBMITTED, VendorEvent.REVIEW_STARTED, VendorEvent.PAN_CHECKED,
    VendorEvent.TAX_CHECKED, VendorEvent.DOCUMENT_CHECKED, VendorEvent.BANK_CHECKED,
    VendorEvent.REVISION_CREATED,
)
REASON_EVENTS = (
    VendorEvent.CHANGES_REQUESTED, VendorEvent.REJECTED, VendorEvent.WITHDRAWN, VendorEvent.HELD,
    VendorEvent.SUSPENDED, VendorEvent.REACTIVATED, VendorEvent.CLOSED, VendorEvent.MEMBER_REVOKED,
)
HUMAN_DECISIONS = (VendorEvent.APPROVED, VendorEvent.REJECTED, VendorEvent.REACTIVATED)
CODE = RegexValidator(r"\A[A-Z][A-Z0-9_]*\Z", "Use a controlled code.")


# Vendor Status History
class VendorStatusHistory(_InsertOnly, _TimestampDefaultBase):
    vendor = models.ForeignKey(Vendor, models.PROTECT, related_name="history", db_index=False)
    kyc = models.ForeignKey(
        VendorKYC, models.PROTECT, related_name="history", null=True, blank=True, db_index=False,
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, models.PROTECT, related_name="vendor_events",
        null=True, blank=True, db_index=False,
    )
    origin = models.CharField(max_length=8, choices=EventOrigin)
    event = models.CharField(max_length=32, choices=VendorEvent)
    before = models.CharField(max_length=24, null=True, blank=True, validators=[CODE])
    after = models.CharField(max_length=24, null=True, blank=True, validators=[CODE])
    subject_id = models.UUIDField(null=True, blank=True)
    reason = models.CharField(max_length=64, null=True, blank=True, validators=[CODE])
    receipt_ref = models.CharField(max_length=160, null=True, blank=True, validators=[_opaque])
    operation_id = models.UUIDField()
    sequence = models.BigIntegerField()

    objects = ProtectedQuerySet.as_manager()

    class Meta:
        base_manager_name = "objects"
        constraints = [
            models.UniqueConstraint(fields=["vendor", "sequence"], name="vendor_event_sequence"),
            models.UniqueConstraint(fields=["vendor", "operation_id", "event"], name="vendor_event_retry"),
            models.UniqueConstraint(
                fields=["kyc"], condition=Q(event__in=TERMINAL_EVENTS), name="kyc_terminal_event",
            ),
            models.CheckConstraint(condition=Q(sequence__gt=0), name="vendor_event_positive"),
            models.CheckConstraint(
                condition=Q(origin=EventOrigin.HUMAN, actor__isnull=False)
                | (Q(origin=EventOrigin.SYSTEM, actor=None) & ~Q(event__in=HUMAN_DECISIONS)),
                name="vendor_event_actor",
            ),
            models.CheckConstraint(condition=Q(event__in=VendorEvent.values), name="vendor_event_type"),
            models.CheckConstraint(
                condition=~Q(event__in=REVISION_EVENTS) | Q(kyc__isnull=False), name="vendor_event_revision",
            ),
            models.CheckConstraint(
                condition=(~Q(event__in=REASON_EVENTS) & ~Q(after__in=["FAIL", "FAILED", "REJECTED"]))
                | (Q(reason__isnull=False) & ~Q(reason="")),
                name="vendor_event_reason",
            ),
        ]
        indexes = [
            models.Index(fields=["kyc", "sequence"], name="kyc_event_order"),
            models.Index(fields=["actor", "created_at"], name="vendor_event_actor_time"),
        ]

    # Model Validation
    def clean(self):
        _nonblank(self, ("before", "after", "reason"))
        if self.receipt_ref is not None:
            raise ValidationError("Private receipt writes are disabled.")
        if self.kyc_id and not VendorKYC.objects.filter(pk=self.kyc_id, vendor_id=self.vendor_id).exists():
            raise ValidationError("The revision must belong to this vendor.")
        if self.subject_id:
            self._validate_subject()

    def _validate_subject(self):
        from warehouses.models import Warehouse

        if self.event in (VendorEvent.MEMBER_GRANTED, VendorEvent.MEMBER_REVOKED, VendorEvent.AGREEMENT_ACCEPTED):
            valid = VendorMembership.objects.filter(pk=self.subject_id, vendor_id=self.vendor_id)
        elif self.event == VendorEvent.SITE_CHANGED:
            valid = Warehouse.objects.filter(pk=self.subject_id, vendor_id=self.vendor_id)
        elif self.event in (VendorEvent.DOCUMENT_CHECKED, VendorEvent.EVIDENCE_ACCESSED, VendorEvent.EVIDENCE_DISPOSED):
            valid = VendorDocument.objects.filter(pk=self.subject_id, kyc_id=self.kyc_id, kyc__vendor_id=self.vendor_id)
        elif self.event == VendorEvent.BANK_CHECKED:
            valid = VendorBankAccount.objects.filter(pk=self.subject_id, kyc_id=self.kyc_id, kyc__vendor_id=self.vendor_id)
        else:
            raise ValidationError("Unexpected event subject.")
        if not valid.exists():
            raise ValidationError("Invalid event subject.")


# ---------------------------------------------------------------------------
# Seller Notification Preferences (SPA-7)
# ---------------------------------------------------------------------------


# Notification Category
class NotificationCategory(models.TextChoices):
    NEW_ORDER = "NEW_ORDER", "New Order"
    ORDER_STATUS_UPDATE = "ORDER_STATUS_UPDATE", "Order Status Update"
    ORDER_CANCELLED = "ORDER_CANCELLED", "Order Cancelled"
    SHIPMENT_UPDATE = "SHIPMENT_UPDATE", "Shipment Update"
    DELIVERY_UPDATE = "DELIVERY_UPDATE", "Delivery Update"
    RETURN_REQUEST = "RETURN_REQUEST", "Return Request"
    LOW_STOCK_ALERT = "LOW_STOCK_ALERT", "Low Stock Alert"
    OUT_OF_STOCK_ALERT = "OUT_OF_STOCK_ALERT", "Out of Stock Alert"
    CUSTOMER_REVIEW = "CUSTOMER_REVIEW", "Customer Review"
    VENDOR_ACCOUNT_UPDATE = "VENDOR_ACCOUNT_UPDATE", "Vendor Account Update"
    KYC_UPDATE = "KYC_UPDATE", "KYC Update"
    SECURITY_ALERT = "SECURITY_ALERT", "Security Alert"
    MARKETING_ANNOUNCEMENT = "MARKETING_ANNOUNCEMENT", "Marketing Announcement"
    REFUND_UPDATE = "REFUND_UPDATE", "Refund Update (Planned)"
    SETTLEMENT_UPDATE = "SETTLEMENT_UPDATE", "Settlement Update (Planned)"
    PAYOUT_UPDATE = "PAYOUT_UPDATE", "Payout Update (Planned)"


# Notification Channel
class NotificationChannel(models.TextChoices):
    EMAIL = "EMAIL", "Email"
    SMS = "SMS", "SMS"
    IN_APP = "IN_APP", "In-App"
    PUSH = "PUSH", "Push"
    WHATSAPP = "WHATSAPP", "WhatsApp"


# Vendor Notification Preference
class VendorNotificationPreference(_TimestampDefaultBase):
    """Organization-scoped seller notification preference storage (SPA-7).

    Stores explicit seller opt-in/opt-out choices separately from notification
    generation, delivery providers, and mandatory security/OTP communications.
    """

    vendor = models.ForeignKey(
        Vendor, on_delete=models.PROTECT, related_name="notification_preferences", db_index=False,
    )
    category = models.CharField(max_length=40, choices=NotificationCategory.choices)
    channel = models.CharField(max_length=16, choices=NotificationChannel.choices)
    enabled = models.BooleanField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["vendor", "category", "channel"],
                name="vendor_notif_pref_uniq",
            ),
            models.CheckConstraint(
                condition=Q(category__in=NotificationCategory.values),
                name="vendor_notif_pref_cat_chk",
            ),
            models.CheckConstraint(
                condition=Q(channel__in=NotificationChannel.values),
                name="vendor_notif_pref_chn_chk",
            ),
        ]
        indexes = [
            models.Index(fields=["vendor", "category"], name="vendor_notif_pref_ven_cat_idx"),
        ]

    # Model Validation
    def clean(self):
        if not self._state.adding:
            prior_vendor = type(self).objects.values_list("vendor_id", flat=True).get(pk=self.pk)
            if prior_vendor != self.vendor_id:
                raise ValidationError("Notification preference ownership cannot be reassigned.")

    # Save Enforcement
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    # Delete Enforcement
    def delete(self, *args, **kwargs):
        raise ValidationError("Notification preferences cannot be deleted.")

    def __str__(self) -> str:
        return f"{self.vendor_id}:{self.category}:{self.channel}={self.enabled}"
