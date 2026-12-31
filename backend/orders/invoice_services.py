"""GST tax breakdown, financial reconciliation & draft seller Invoice services (MV-1F.15A).

Important compliance & policy boundaries:
- Never hardcodes GST rates, assumes warehouse state alone equals supplier state,
  or assumes every vendor is GST-registered.
- Separates internal ``DRAFT`` invoice preparation from legal tax invoice
  issuance (``issue_invoice()`` fails closed while ``MARKETPLACE_INVOICES_ENABLED``
  is False / statutory policy is unapproved).
- Keeps live checkout coupon application fail-closed until pre-/post-tax
  discount treatment is formally approved.
- Uses Python ``Decimal`` via ``catalog.pricing.quantize_money`` (zero floats).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import F
from django.utils import timezone

from accounts.models import User
from authorization.services import has_permission
from cart import services as cart_svc
from catalog.pricing import ZERO, calculate_price_breakdown, quantize_money
from core.security.masking import mask_gstin
from orders.models import (
    Invoice,
    InvoiceItem,
    InvoiceStatus,
    OrderAddress,
    OrderItem,
    OrderScope,
    VendorSubOrder,
)
from vendors.models import MembershipRole, VendorMembership, VendorStatus
from vendors.security import EncryptionError, normalize_gstin
from vendors.services import VendorPermissionError, get_current_vendor_membership

PERM_INVOICE_VIEW = "orders.invoice.view"
PERM_INVOICE_MANAGE = "orders.invoice.manage"

VALID_SUPPLY_TYPES = frozenset({"INTRA_STATE", "INTER_STATE", "INTRA_UT", "EXEMPT"})


# Tax Invoice Error
class TaxInvoiceError(Exception):
    """Safe domain error for GST breakdown, reconciliation, and invoice services."""

    def __init__(self, message: str, *, code: str = "tax_invoice_error"):
        super().__init__(message)
        self.code = code


# UUID
def _uuid(value, name: str) -> UUID:
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value).strip())
    except (ValueError, AttributeError, TypeError) as exc:
        raise TaxInvoiceError(f"Invalid {name}.", code="invalid_identifier") from exc


# Dec
def _dec(value, name: str) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise TaxInvoiceError(f"Invalid numeric type for {name}.", code="invalid_amount")
    try:
        d = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise TaxInvoiceError(f"Invalid decimal for {name}.", code="invalid_amount") from exc
    if not d.is_finite() or d < ZERO:
        raise TaxInvoiceError(f"{name} must be a non-negative finite decimal.", code="invalid_amount")
    try:
        return quantize_money(d)
    except ValidationError as exc:
        raise TaxInvoiceError(f"Invalid precision for {name}.", code="invalid_amount") from exc


# Require Customer
def _require_customer(user) -> User:
    if not isinstance(user, User) or not user.is_authenticated or not user.pk:
        raise TaxInvoiceError("Authentication required.", code="authentication_required")
    db_user = User.objects.filter(pk=user.pk).first()
    if db_user is None:
        raise TaxInvoiceError("Authentication required.", code="authentication_required")
    try:
        cart_svc.validate_active_customer(db_user)
    except cart_svc.CartError as exc:
        raise TaxInvoiceError("Active customer account required.", code="inactive_customer") from exc
    return db_user


# Require Admin Perm
def _require_admin_perm(actor, perm_code: str) -> User:
    db_actor = _require_customer(actor)
    if db_actor.is_superuser:
        raise TaxInvoiceError("Superuser bypass is not allowed for invoice operations.", code="access_denied")
    if VendorMembership.objects.filter(user_id=db_actor.pk, revoked_at__isnull=True).exists():
        raise TaxInvoiceError("Vendor-affiliated accounts cannot use admin invoice operations.", code="access_denied")
    if not has_permission(db_actor, perm_code):
        raise TaxInvoiceError("Missing required invoice permission.", code="access_denied")
    return db_actor


# Require Vendor Owner
def _require_vendor_owner(actor) -> tuple[User, VendorMembership]:
    db_actor = _require_customer(actor)
    try:
        membership = get_current_vendor_membership(user=db_actor)
    except VendorPermissionError as exc:
        raise TaxInvoiceError("Access denied.", code="owner_required") from exc
    if membership is None or membership.role != MembershipRole.OWNER or membership.vendor.status != VendorStatus.ACTIVE:
        raise TaxInvoiceError("Active vendor owner membership required.", code="owner_required")
    return db_actor, membership


# ---------------------------------------------------------------------------
# GST Context & Tax Component Breakdown
# ---------------------------------------------------------------------------


# Intra-State vs Inter-State GST Context Resolution
def resolve_invoice_tax_context(
    *,
    vendor_id,
    supplier_state: str = "",
    place_of_supply_state: str = "",
    is_gst_registered: bool = False,
    is_union_territory: bool = False,
) -> dict:
    """Resolve supply classification explicitly (never assumes warehouse state == registration)."""
    _uuid(vendor_id, "vendor_id")
    sup = (supplier_state or "").strip()
    pos = (place_of_supply_state or "").strip()
    if not is_gst_registered:
        return {
            "is_gst_registered": False,
            "supplier_state": sup,
            "place_of_supply_state": pos,
            "supply_type": "EXEMPT",
            "authoritative_finalization_allowed": False,
        }
    if not sup or not pos:
        raise TaxInvoiceError(
            "Explicit supplier_state and place_of_supply_state are required for GST-registered suppliers.",
            code="tax_context_incomplete",
        )
    if sup.lower() == pos.lower():
        supply_type = "INTRA_UT" if is_union_territory else "INTRA_STATE"
    else:
        supply_type = "INTER_STATE"
    return {
        "is_gst_registered": True,
        "supplier_state": sup,
        "place_of_supply_state": pos,
        "supply_type": supply_type,
        "authoritative_finalization_allowed": bool(getattr(settings, "MARKETPLACE_GST_ENABLED", False)),
    }


# Calculate Tax Breakdown
def calculate_tax_breakdown(
    *,
    taxable_value,
    tax_percentage,
    supply_type: str,
    is_gst_registered: bool = True,
    cess_amount="0.00",
    tax_amount_override=None,
) -> dict:
    """Deterministic CGST/SGST/IGST/UTGST/Cess split with exact penny reconciliation."""
    if supply_type not in VALID_SUPPLY_TYPES:
        raise TaxInvoiceError("Unsupported or unresolved GST supply_type.", code="tax_policy_unresolved")
    tv = _dec(taxable_value, "taxable_value")
    pct = _dec(tax_percentage, "tax_percentage")
    cess = _dec(cess_amount, "cess_amount")
    if pct > Decimal("100.00"):
        raise TaxInvoiceError("tax_percentage must be between 0 and 100.", code="invalid_tax_rate")
    if not is_gst_registered and (pct > ZERO or cess > ZERO):
        raise TaxInvoiceError("Unregistered supplier cannot charge GST or cess.", code="unregistered_supplier_tax")
    if supply_type == "EXEMPT" and (pct > ZERO or cess > ZERO):
        raise TaxInvoiceError("EXEMPT supply cannot carry positive tax percentage or cess.", code="invalid_tax_breakdown")

    if tax_amount_override is not None:
        base_tax = _dec(tax_amount_override, "tax_amount_override")
    else:
        base_tax = quantize_money(tv * pct / Decimal("100"))

    if base_tax and (not is_gst_registered or supply_type == "EXEMPT" or not pct or not tv):
        raise TaxInvoiceError("Tax amount conflicts with the supplied evidence.", code="invalid_tax_breakdown")

    cgst = sgst = igst = utgst = ZERO
    if supply_type == "EXEMPT" or base_tax == ZERO:
        pass
    elif supply_type == "INTER_STATE":
        igst = base_tax
    elif supply_type == "INTRA_STATE":
        half = quantize_money(base_tax / Decimal("2"))
        # Assign exact penny remainder deterministically to SGST so cgst + sgst == base_tax.
        cgst = half
        sgst = base_tax - half
    elif supply_type == "INTRA_UT":
        half = quantize_money(base_tax / Decimal("2"))
        cgst = half
        utgst = base_tax - half

    total_tax = quantize_money(cgst + sgst + igst + utgst + cess)
    return {
        "taxable_value": tv,
        "tax_percentage": pct,
        "supply_type": supply_type,
        "cgst_amount": cgst,
        "sgst_amount": sgst,
        "igst_amount": igst,
        "utgst_amount": utgst,
        "cess_amount": cess,
        "tax_amount": total_tax,
        "line_total": quantize_money(tv + total_tax),
    }


# ---------------------------------------------------------------------------
# Centralized Financial Reconciliation
# ---------------------------------------------------------------------------


# Calculate Discounted Financial Summary
def calculate_discounted_financial_summary(
    *,
    lines: list[dict],
    currency: str,
    shipping_charge="0.00",
    shipping_discount="0.00",
    shipping_tax="0.00",
    cod_fee="0.00",
    cod_tax="0.00",
    coupon_discount="0.00",
    allow_preview_coupon: bool = False,
) -> dict:
    """Reconcile merchandise, product discount, coupon discount, taxes, shipping, and COD.

    Authoritative non-zero coupon tax recalculation remains fail-closed unless
    explicitly requested in read-only preview mode (``allow_preview_coupon=True``).
    """
    curr = (currency or "").strip().upper()
    if len(curr) != 3 or not curr.isalpha():
        raise TaxInvoiceError("Valid 3-letter ISO currency is required.", code="invalid_currency")
    ship = _dec(shipping_charge, "shipping_charge")
    ship_disc = _dec(shipping_discount, "shipping_discount")
    ship_tax = _dec(shipping_tax, "shipping_tax")
    cod = _dec(cod_fee, "cod_fee")
    cod_t = _dec(cod_tax, "cod_tax")
    cpn = _dec(coupon_discount, "coupon_discount")
    if cpn > ZERO and not allow_preview_coupon:
        raise TaxInvoiceError(
            "Pre-/post-tax coupon treatment is not yet approved for authoritative totals.",
            code="coupon_tax_policy_unresolved",
        )

    gross_mrp = prod_disc = taxable = prod_tax = ZERO
    for row in lines:
        mrp = _dec(row["mrp_total"], "mrp_total")
        sub = _dec(row["line_subtotal"], "line_subtotal")
        tax = _dec(row["line_tax"], "line_tax")
        gross_mrp += mrp
        taxable += sub
        prod_tax += tax
        prod_disc += max(ZERO, quantize_money(mrp - sub - tax))

    if cpn > quantize_money(taxable + prod_tax):
        raise TaxInvoiceError("Coupon discount exceeds merchandise payable total.", code="invalid_discount")

    grand = quantize_money(taxable + prod_tax + ship + ship_tax + cod + cod_t - cpn)
    return {
        "currency": curr,
        "gross_merchandise_total": gross_mrp,
        "product_discount_total": prod_disc,
        "coupon_discount_total": cpn,
        "taxable_value": taxable,
        "product_tax_total": prod_tax,
        "shipping_charge": ship,
        "shipping_discount": ship_disc,
        "shipping_tax": ship_tax,
        "cod_fee": cod,
        "cod_tax": cod_t,
        "grand_total": grand,
        "tax_policy_resolved": False if cpn > ZERO else True,
    }


# Validate Financial Reconciliation
def validate_financial_reconciliation(*, expected_grand_total, computed_summary: dict) -> bool:
    expected = _dec(expected_grand_total, "expected_grand_total")
    actual = _dec(computed_summary["grand_total"], "grand_total")
    if expected != actual:
        raise TaxInvoiceError(
            f"Financial reconciliation mismatch: expected {expected}, computed {actual}.",
            code="reconciliation_mismatch",
        )
    return True


# ---------------------------------------------------------------------------
# Concurrency-Safe Invoice Numbering & Draft Preparation
# ---------------------------------------------------------------------------


# Next Invoice Number
def next_invoice_number(**kwargs):
    # The old shortened vendor prefix collided across registrations and vendors.
    raise TaxInvoiceError("Legal numbering disabled.", code="invoice_issuance_disabled")


# Validate HSN SAC
def validate_hsn_sac(value: str) -> str:
    """Validate draft code syntax. An empty snapshot is allowed pending applicability policy."""
    if not isinstance(value, str):
        raise TaxInvoiceError("Invalid HSN/SAC format.", code="invalid_hsn_sac")
    code = value.strip()
    if code and not re.fullmatch(r"[0-9]{4}(?:[0-9]{2}){0,2}", code):
        raise TaxInvoiceError("Invalid HSN/SAC format.", code="invalid_hsn_sac")
    return code


# Supplier GSTIN Snapshot
def supplier_gstin_snapshot(context: dict) -> str:
    """Validate draft identifier evidence and return only a masked value."""
    gstin = context.get("supplier_gstin", "")
    masked = context.get("supplier_gstin_masked", "")
    if not isinstance(gstin, str) or not isinstance(masked, str):
        raise TaxInvoiceError("Invalid supplier GSTIN evidence.", code="invalid_gstin")
    masked = masked.strip().upper()
    if not context["supplier_is_gst_registered"]:
        if gstin.strip() or masked:
            raise TaxInvoiceError("GSTIN conflicts with registration evidence.", code="invalid_gstin")
        return ""
    if gstin.strip():
        try:
            normalized = normalize_gstin(gstin)
        except EncryptionError:
            raise TaxInvoiceError("Invalid supplier GSTIN format.", code="invalid_gstin") from None
        # GSTIN uses a base-36 check character.
        alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        checksum = 0
        for index, char in enumerate(normalized[:-1]):
            quotient, remainder = divmod(alphabet.index(char) * (1 + index % 2), 36)
            checksum += quotient + remainder
        expected_mask = mask_gstin(normalized)
        if normalized[-1] != alphabet[-checksum % 36] or (masked and masked != expected_mask):
            raise TaxInvoiceError("Invalid supplier GSTIN evidence.", code="invalid_gstin")
        return expected_mask
    if not re.fullmatch(r"\*{12}[1-9A-Z]Z[0-9A-Z]", masked):
        raise TaxInvoiceError("Masked supplier GSTIN evidence required.", code="invalid_gstin")
    return masked


# Reconcile Order Line
def reconcile_order_line(item: OrderItem) -> Decimal:
    """Check captured line amounts against the checkout's per-unit pricing arithmetic."""
    if type(item.quantity) is not int or item.quantity < 1 or type(item.is_tax_inclusive) is not bool:
        raise TaxInvoiceError("Invalid source item evidence.", code="reconciliation_mismatch")
    try:
        unit = calculate_price_breakdown(
            mrp=item.unit_mrp, selling_price=item.unit_selling_price,
            tax_percentage=item.tax_percentage, is_tax_inclusive=item.is_tax_inclusive,
        )
    except ValidationError as exc:
        raise TaxInvoiceError("Invalid source item pricing.", code="reconciliation_mismatch") from exc

    qty = item.quantity
    if (
        item.unit_base_price != unit["base_price"]
        or item.unit_tax_amount != unit["tax_amount"]
        or item.line_subtotal != unit["base_price"] * qty
        or item.line_tax != unit["tax_amount"] * qty
        or item.line_total != unit["final_price"] * qty
        or item.line_discount != unit["discount_amount"] * qty
        or unit["final_price"] > unit["mrp"]
    ):
        raise TaxInvoiceError("Source line amounts disagree.", code="reconciliation_mismatch")
    return unit["mrp"] * qty


# Trusted Context
def _trusted_context(sub):
    # Only independently verified, suborder-specific records. No KYC or warehouse inference.
    contexts = getattr(settings, "INVOICE_DRAFT_CONTEXTS", {})
    ctx = contexts.get(str(sub.pk), {}) if isinstance(contexts, dict) else {}
    required = ("supplier_legal_name", "supplier_state", "place_of_supply_state")
    if (not isinstance(ctx, dict) or ctx.get("vendor_id") != str(sub.vendor_id)
            or any(not isinstance(ctx.get(k), str) or not ctx[k].strip() for k in required)
            or type(ctx.get("supplier_is_gst_registered")) is not bool
            or type(ctx.get("is_union_territory")) is not bool):
        raise TaxInvoiceError("Verified supplier and supply context required.", code="tax_context_incomplete")
    return ctx


# Prepare Invoice
@transaction.atomic
def prepare_invoice(*, suborder_id, actor, admin_mode=False) -> Invoice:
    if not admin_mode:
        raise TaxInvoiceError("Administrative preparation only.", code="access_denied")
    _require_admin_perm(actor, PERM_INVOICE_MANAGE)
    sid = _uuid(suborder_id, "suborder_id")
    # Serialize preparations without granting UPDATE on financial tables.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [sid.int >> 65])
    sub = VendorSubOrder.objects.select_related("order").filter(pk=sid).first()
    if sub is None:
        raise TaxInvoiceError("Vendor suborder not found.", code="not_found")
    if sub.order.order_scope != OrderScope.MARKETPLACE:
        raise TaxInvoiceError("Marketplace suborder required.", code="legacy_order")

    # Prepare a non-statutory DRAFT invoice snapshot only; legal GST tax invoice
    # issuance (issue_date, is_legal_tax_invoice) remains disabled pending approval.
    existing = Invoice.objects.filter(suborder=sub, vendor_id=sub.vendor_id).exclude(status=InvoiceStatus.CANCELLED).first()
    if existing is not None:
        if (existing.status != InvoiceStatus.DRAFT or existing.is_legal_tax_invoice
                or existing.issue_date or existing.order_id != sub.order_id):
            raise TaxInvoiceError("Invoice conflict.", code="invoice_conflict")
        return existing

    ctx = _trusted_context(sub)
    supplier_legal_name = ctx["supplier_legal_name"]
    supplier_gstin_masked = supplier_gstin_snapshot(ctx)
    supplier_is_gst_registered = ctx["supplier_is_gst_registered"]
    supplier_state = ctx["supplier_state"]
    place_of_supply_state = ctx["place_of_supply_state"]
    is_union_territory = ctx["is_union_territory"]
    today = timezone.localdate()
    year = today.year - (today.month < 4)
    financial_year = f"{year}-{(year + 1) % 100:02d}"

    tax_ctx = resolve_invoice_tax_context(
        vendor_id=sub.vendor_id,
        supplier_state=supplier_state,
        place_of_supply_state=place_of_supply_state,
        is_gst_registered=supplier_is_gst_registered,
        is_union_territory=is_union_territory,
    )
    items = list(OrderItem.objects.filter(suborder=sub).order_by("id"))
    if not items:
        raise TaxInvoiceError("Suborder has no items.", code="empty_items")

    ship_addr = OrderAddress.objects.filter(order=sub.order, address_type=OrderAddress.AddressType.SHIPPING).first()
    if not ship_addr:
        raise TaxInvoiceError("Shipping snapshot required.", code="address_incomplete")
    bill_addr = OrderAddress.objects.filter(order=sub.order, address_type=OrderAddress.AddressType.BILLING).first() or ship_addr
    addr_dict = lambda a: {} if a is None else {
        "full_name": a.full_name, "address_line_1": a.address_line_1, "address_line_2": a.address_line_2,
        "city": a.city, "state": a.state, "postal_code": a.postal_code, "country": a.country,
    }

    cgst_t = sgst_t = igst_t = utgst_t = cess_t = tax_t = ZERO
    taxable_t = gross_t = prod_disc_t = ZERO
    item_payloads = []
    if not supplier_is_gst_registered and (sub.shipping_tax or sub.cod_tax):
        raise TaxInvoiceError("Tax context mismatch.", code="unregistered_supplier_tax")
    if sub.order.coupon_discount_total or sub.coupon_discount_total or any(i.coupon_discount for i in items):
        raise TaxInvoiceError("Coupon policy unresolved.", code="coupon_tax_policy_unresolved")
    for oi in items:
        if oi.order_id != sub.order_id or oi.suborder_id != sub.pk:
            raise TaxInvoiceError("Invalid source item.", code="reconciliation_mismatch")
        gross_t += reconcile_order_line(oi)
        hsn_sac = validate_hsn_sac(oi.hsn_sac_code)
        bd = calculate_tax_breakdown(
            taxable_value=oi.line_subtotal,
            tax_percentage=oi.tax_percentage,
            supply_type=tax_ctx["supply_type"],
            is_gst_registered=supplier_is_gst_registered,
            tax_amount_override=oi.line_tax,
        )
        prod_disc_t += oi.line_discount
        taxable_t += bd["taxable_value"]
        cgst_t += bd["cgst_amount"]
        sgst_t += bd["sgst_amount"]
        igst_t += bd["igst_amount"]
        utgst_t += bd["utgst_amount"]
        cess_t += bd["cess_amount"]
        tax_t += bd["tax_amount"]
        item_payloads.append((oi, bd, hsn_sac))

    grand = quantize_money(taxable_t + tax_t + sub.shipping_charge + sub.shipping_tax + sub.cod_fee + sub.cod_tax)
    if (gross_t, prod_disc_t, taxable_t, tax_t, grand, sub.currency) != (
        sub.mrp_total, sub.discount_total, sub.subtotal, sub.tax_total, sub.grand_total, sub.order.currency
    ):
        raise TaxInvoiceError("Source totals disagree.", code="reconciliation_mismatch")
    inv_num = f"DRAFT-{uuid4().hex.upper()}"
    try:
        inv = Invoice.objects.create(
            order=sub.order,
            suborder=sub,
            vendor_id=sub.vendor_id,
            invoice_number=inv_num,
            financial_year=financial_year.strip(),
            status=InvoiceStatus.DRAFT,
            is_legal_tax_invoice=False,
            supplier_legal_name=(supplier_legal_name or "").strip(),
            supplier_gstin_masked=supplier_gstin_masked,
            supplier_is_gst_registered=bool(supplier_is_gst_registered),
            supplier_state=tax_ctx["supplier_state"],
            place_of_supply_state=tax_ctx["place_of_supply_state"],
            buyer_name=bill_addr.full_name,
            buyer_gstin="",
            billing_address_snapshot=addr_dict(bill_addr),
            shipping_address_snapshot=addr_dict(ship_addr),
            currency=sub.currency,
            gross_merchandise_total=gross_t,
            product_discount_total=prod_disc_t,
            coupon_discount_total=ZERO,
            taxable_value=taxable_t,
            cgst_total=cgst_t,
            sgst_total=sgst_t,
            igst_total=igst_t,
            utgst_total=utgst_t,
            cess_total=cess_t,
            tax_total=tax_t,
            shipping_charge=sub.shipping_charge,
            shipping_discount=sub.shipping_discount,
            shipping_tax=sub.shipping_tax,
            cod_fee=sub.cod_fee,
            cod_tax=sub.cod_tax,
            grand_total=grand,
        )
        for oi, bd, hsn_sac in item_payloads:
            InvoiceItem.objects.create(
                invoice=inv,
                order_item=oi,
                product_name=oi.product_name,
                seller_sku=oi.seller_sku,
                variant_sku=oi.variant_sku,
                hsn_sac_code=hsn_sac,
                quantity=oi.quantity,
                unit_price=oi.unit_selling_price,
                product_discount=oi.line_discount,
                coupon_discount=oi.coupon_discount,
                taxable_value=bd["taxable_value"],
                tax_percentage=bd["tax_percentage"],
                cgst_amount=bd["cgst_amount"],
                sgst_amount=bd["sgst_amount"],
                igst_amount=bd["igst_amount"],
                utgst_amount=bd["utgst_amount"],
                cess_amount=bd["cess_amount"],
                tax_amount=bd["tax_amount"],
                line_total=bd["line_total"],
            )
    except (IntegrityError, ValidationError) as exc:
        raise TaxInvoiceError("Invoice preparation conflict.", code="invoice_conflict") from exc
    return inv


# Issue Invoice
def issue_invoice(*, invoice_id, actor, admin_mode: bool = False):
    """Fail-closed placeholder: legal tax invoice issuance requires approved compliance policy."""
    raise TaxInvoiceError(
        "Legal tax invoice issuance is disabled until statutory GST/e-invoice policies are approved.",
        code="invoice_issuance_disabled",
    )


# ---------------------------------------------------------------------------
# Scoped Read Services (Customer, Vendor OWNER, Unaffiliated Admin)
# ---------------------------------------------------------------------------


# Scoped Invoices
def scoped_invoices(actor, mode):
    qs = Invoice.objects.select_related("order", "suborder").only(
        *(field.name for field in Invoice._meta.concrete_fields if not field.is_relation),
        "vendor_id", "order__order_number", "suborder__suborder_number",
    ).filter(
        order__order_scope=OrderScope.MARKETPLACE, suborder__order_id=F("order_id"),
        suborder__vendor_id=F("vendor_id"),
    )
    if mode == "admin":
        _require_admin_perm(actor, PERM_INVOICE_VIEW)
        return qs
    if mode == "vendor":
        _, membership = _require_vendor_owner(actor)
        return qs.filter(vendor_id=membership.vendor_id)
    if mode == "customer":
        return qs.filter(order__customer_id=_require_customer(actor).pk, status=InvoiceStatus.ISSUED,
                         is_legal_tax_invoice=True, issue_date__isnull=False)
    raise TaxInvoiceError("Invalid access mode.", code="invalid_mode")


# Get Invoice
def get_invoice(*, actor, invoice_id, mode="vendor"):
    inv = scoped_invoices(actor, mode).filter(pk=_uuid(invoice_id, "invoice_id")).first()
    if inv is None:
        raise TaxInvoiceError("Invoice not found.", code="not_found")
    return inv


# Paginate
def _paginate(qs, page: int, page_size: int) -> dict:
    if type(page) is not int or page < 1 or type(page_size) is not int or not (1 <= page_size <= 50):
        raise TaxInvoiceError("Invalid pagination parameters.", code="invalid_pagination")
    total = qs.count()
    offset = (page - 1) * page_size
    return {"count": total, "page": page, "page_size": page_size, "results": list(qs[offset : offset + page_size])}


# List Customer Invoices
def list_customer_invoices(*, user, order_id=None, page: int = 1, page_size: int = 20) -> dict:
    qs = scoped_invoices(user, "customer")
    if order_id is not None:
        qs = qs.filter(order_id=_uuid(order_id, "order_id"))
    return _paginate(qs.order_by("-created_at", "-id"), page, page_size)


# List Vendor Invoices
def list_vendor_invoices(*, actor, suborder_id=None, page: int = 1, page_size: int = 20) -> dict:
    qs = scoped_invoices(actor, "vendor")
    if suborder_id is not None:
        qs = qs.filter(suborder_id=_uuid(suborder_id, "suborder_id"))
    return _paginate(qs.order_by("-created_at", "-id"), page, page_size)


# List Admin Invoices
def list_admin_invoices(*, actor, vendor_id=None, order_id=None, status: str | None = None, page: int = 1, page_size: int = 20) -> dict:
    qs = scoped_invoices(actor, "admin")
    if vendor_id is not None:
        qs = qs.filter(vendor_id=_uuid(vendor_id, "vendor_id"))
    if order_id is not None:
        qs = qs.filter(order_id=_uuid(order_id, "order_id"))
    if status is not None:
        if status not in InvoiceStatus.values:
            raise TaxInvoiceError("Invalid status filter.", code="invalid_status")
        qs = qs.filter(status=status)
    return _paginate(qs.order_by("-created_at", "-id"), page, page_size)


# Invoice Page
def invoice_page(actor, mode, *, page, page_size, **filters):
    lookups = {
        "invoice_number": "invoice_number", "order_number": "order__order_number",
        "suborder_number": "suborder__suborder_number", "status": "status",
        "financial_year": "financial_year", "date_from": "created_at__date__gte",
        "date_to": "created_at__date__lte",
    }
    if mode == "admin":
        lookups["vendor_id"] = "vendor_id"
    qs = scoped_invoices(actor, mode).filter(**{lookups[k]: v for k, v in filters.items()})
    return _paginate(qs.order_by("-created_at", "-id"), page, page_size)
