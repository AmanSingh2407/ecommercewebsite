"""Stateless estimates from live customer data. Only Orders commits a purchase."""
from uuid import UUID

from django.core.exceptions import ValidationError

from accounts.models import Address, User
from cart import services as cart
from orders.models import Order
from orders.services import calculate_order_totals
from payments import services as payments
from shipping import services as shipping

from . import quotations


# Checkout Error
class CheckoutError(ValidationError):
    pass


# Summary
def _summary(user):
    if not isinstance(user, User) or not user.pk:
        raise cart.InvalidCartUserError("Authentication required.")
    cart.validate_active_customer(user)
    return cart.get_cart_summary(user=user)


# Items
def _items(summary):
    for line in summary["items"]:
        product, variant = line["product"], line["variant"]
        yield {
            "product_id": product.pk,
            "product_name": product.name,
            "variant_id": variant.pk if variant else None,
            "variant_sku": variant.sku if variant else None,
            "quantity": line["quantity"],
            "is_available": line["is_available"],
            "line_subtotal": line["line_subtotal"],
            "line_tax": line["line_tax_amount"],
            "line_total": line["line_total"],
        }


# Initialize Checkout
def initialize_checkout(*, user):
    """Eligibility here means ready to request a quote, pending destination checks."""
    summary = _summary(user)
    addresses = list(Address.objects.filter(user=user).order_by("-is_default", "pk").values(
        "id", "address_type", "city", "state", "postal_code", "country", "is_default"
    ))
    cod = shipping.is_cod_enabled()
    online = payments.online_available(summary["currency"])
    if online:
        try:
            quotations._config()
        except quotations.SigningUnavailable:
            online = False
    try:
        cart.validate_checkout_summary(summary)
    except cart.CartValidationError as exc:
        reason = exc.error_code
    else:
        reason = "address_required" if not addresses else None
        if not reason and not (cod or online):
            reason = "payment_unavailable"
    return {
        "cart": {**{k: summary[k] for k in (
            "currency", "total_items", "total_quantity", "mrp_total", "subtotal",
            "tax_total", "savings_total", "final_total", "has_unavailable_items",
        )}, "items": list(_items(summary))},
        "addresses": addresses,
        "checkout_eligible": reason is None,
        "reason": reason,
        "payment_capabilities": [
            {"method": Order.PaymentMethod.COD, "enabled": cod},
            {"method": Order.PaymentMethod.ONLINE, "enabled": online},
        ],
    }


# Preview Checkout
def preview_checkout(*, user, shipping_address_id, shipping_method_id, payment_method,
                     billing_address_id=None):
    """No cart creation, row locks, reservations, order records or persisted quotes."""
    summary = cart.validate_checkout_summary(_summary(user))
    cod = payment_method == Order.PaymentMethod.COD
    if not cod and payment_method != Order.PaymentMethod.ONLINE:
        raise CheckoutError("Payment unavailable.", code="payment_unavailable")
    if not cod:
        payments.online_gateway(summary["currency"])
    try:
        method = UUID(str(shipping_method_id))
    except ValueError as exc:
        raise CheckoutError("Invalid method.", code="invalid_method") from exc
    billing_id = shipping_address_id if billing_address_id is None else billing_address_id
    if any(type(pk) is not int or not 0 < pk < 2**63 for pk in (shipping_address_id, billing_id)):
        raise CheckoutError("Address unavailable.", code="invalid_address")
    ids = {shipping_address_id, billing_id}
    addresses = Address.objects.filter(user=user).in_bulk(ids)
    if addresses.keys() != ids:
        raise CheckoutError("Address unavailable.", code="invalid_address")
    quote = shipping.calculate_shipping_quote(
        shipping_method=method, address=addresses[shipping_address_id],
        eligible_subtotal=summary["subtotal"], currency=summary["currency"], is_cod=cod,
        include_tax_context=True,
    )
    amounts = calculate_order_totals(summary, quote)
    if not cod:
        payments.online_gateway(summary["currency"], amounts["grand_total"])
    digest = quotations.fingerprint(user, addresses[shipping_address_id], addresses[billing_id],
                                    payment_method, summary, quote, amounts)
    token, expires = quotations.issue(user, digest)
    return {
        "quotation_token": token,
        "quotation_expires_at": expires,
        "items": list(_items(summary)),
        "financials": amounts,
        "shipping_method_id": quote["shipping_method_id"],
        "shipping_method_name": quote["shipping_method_name"],
        "estimated_min_days": quote["estimated_min_days"],
        "estimated_max_days": quote["estimated_max_days"],
        "payment_method": payment_method,
        "checkout_eligible": True,
    }
