"""Internal, authenticated order placement and fulfillment. No payment capture."""
import json
from datetime import timedelta
from decimal import Decimal, DecimalException
from functools import wraps
from hashlib import sha256
from uuid import UUID

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import Address, User
from authorization.services import has_permission
from cart import services as cart
from catalog.models import Product, ProductPrice, ProductVariant, TaxRate
from catalog.pricing import acquire_store_config_lock, quantize_money, serialize_product_price
from checkout import quotations
from inventory import services as stock
from inventory.models import Inventory, StockReservation
from payments import services as payments
from shipping.models import ShippingMethod, ShippingRate, ShippingZone, ShippingZoneRule
from shipping.services import ShippingError, calculate_shipping_quote

from .models import Order, OrderAddress, OrderItem, OrderStatusHistory, OrderStatus as S, PaymentStatus as P


# Order Error
class OrderError(ValidationError):
    """Safe domain failure. Never return nested database errors to a caller."""


# Idempotency Conflict
class IdempotencyConflict(OrderError):
    pass


# Invalid Transition
class InvalidTransition(OrderError):
    pass


# Atomic
def _atomic(operation):
    @wraps(operation)
    def execute(*args, **kwargs):
        try:
            with transaction.atomic():
                return operation(*args, **kwargs)
        except OrderError:
            raise
        except payments.PaymentError as exc:
            raise OrderError("Payment validation failed.", code=exc.code) from None
        except (ShippingError, cart.CartError) as exc:
            raise OrderError("Checkout selection unavailable.", code=exc.error_code) from exc
        except (ValidationError, IntegrityError, ObjectDoesNotExist, DecimalException) as exc:
            raise OrderError("Order validation failed.", code="order_validation") from exc
    return execute


# Actor
def _actor(user, *, lock=False):
    if not isinstance(user, User) or not user.is_authenticated or not user.pk:
        raise OrderError("Authentication required.", code="unauthorized")
    users = User.objects.select_for_update() if lock else User.objects
    actor = users.get(pk=user.pk)
    cart.validate_active_customer(actor)
    return actor


# Addresses
def _addresses(customer, shipping, billing):
    ids = {shipping, billing}
    owned = {a.pk: a for a in Address.objects.select_for_update()
             .filter(user=customer, pk__in=ids).order_by("pk")}
    if ids != owned.keys():
        raise OrderError("Address unavailable.", code="invalid_address")
    return owned[shipping], owned[billing]


# Save Address
def _save_address(order, address, kind):
    fields = ("full_name", "phone", "address_line_1", "address_line_2", "landmark",
              "city", "state", "postal_code", "country")
    OrderAddress.objects.create(order=order, address_type=kind,
                                **{key: getattr(address, key) for key in fields})


# Calculate Order Totals
def calculate_order_totals(summary, quote):
    """Reconcile live Decimal amounts. Discounts are already reflected in payable prices.
    Order shipping and COD components are net of tax regardless of source inclusivity.
    """
    if quote["currency"] != summary["currency"]:
        raise OrderError("Currency mismatch.", code="currency")
    lines = summary["items"]
    for source, total in (("line_mrp", "mrp_total"), ("line_subtotal", "subtotal"),
                          ("line_tax_amount", "tax_total"), ("line_total", "final_total"),
                          ("line_savings", "savings_total")):
        if sum(line[source] for line in lines) != summary[total]:
            raise OrderError("Item totals do not reconcile.", code="totals")
    shipping_tax = quote["shipping_tax_amount"]
    cod_tax = quote["cod_tax_amount"]
    shipping = quote["shipping_charge"]
    fee = quote["cod_fee"]
    if quote["is_tax_inclusive"]:
        shipping -= shipping_tax
        fee -= cod_tax
    if (min(shipping, fee) < 0 or shipping + fee + shipping_tax + cod_tax != quote["total_shipping_cost"]
            or summary["subtotal"] + summary["tax_total"] != summary["final_total"]):
        raise OrderError("Quote does not reconcile.", code="totals")
    return dict(currency=summary["currency"], mrp_total=summary["mrp_total"],
                subtotal=summary["subtotal"], tax_total=summary["tax_total"],
                discount_total=summary["savings_total"], shipping_charge=shipping,
                shipping_discount=quote["shipping_discount"], shipping_tax=shipping_tax,
                cod_fee=fee, cod_tax=cod_tax,
                grand_total=quantize_money(summary["final_total"] + quote["total_shipping_cost"]))


def _target(line):
    return line["product"].pk, line["variant"].pk if line["variant"] else None


# Lock Stock
def _lock_stock(targets):
    # Inventory writers use the same PK order. Lock only legacy targets.
    products = [p for p, v in targets if v is None]
    variants = [v for _, v in targets if v is not None]
    rows = Inventory.objects.select_for_update().filter(
        offer__isnull=True, warehouse__isnull=True,
    ).filter(
        Q(product_id__in=products, variant__isnull=True) | Q(variant_id__in=variants)
    ).order_by("pk")
    locked = {(row.product_id, row.variant_id): row for row in rows}
    if locked.keys() != set(targets):
        raise OrderError("Inventory changed.", code="inventory")
    return locked


# Save Line
def _save_line(order, line, inventory, price):
    product, variant = line["product"], line["variant"]
    unit = serialize_product_price(price)
    if (not unit or not inventory.is_active or (price.product_id, price.variant_id) != _target(line)
            or unit["currency"] != order.currency or (price.tax_rate and not price.tax_rate.is_active)
            or unit["is_tax_inclusive"] != line["unit_pricing"]["is_tax_inclusive"]
            or unit["tax_rate"] != line["unit_pricing"]["tax_rate"]
            or any(unit[k] != Decimal(line["unit_pricing"][k]) for k in (
                "mrp", "selling_price", "base_price", "tax_amount", "tax_percentage", "final_price"))):
        raise OrderError("Product or price changed.", code="price_changed")
    item = OrderItem(
        order=order, product=product, variant=variant, quantity=line["quantity"],
        product_name=product.name, product_sku=product.sku,
        variant_sku=variant.sku if variant else "", variant_attributes=variant.attributes if variant else {},
        product_image=line["thumbnail"] or "", brand_name=product.brand.name if product.brand else "",
        unit_mrp=unit["mrp"], unit_selling_price=unit["selling_price"],
        unit_base_price=unit["base_price"], unit_tax_amount=unit["tax_amount"],
        tax_percentage=unit["tax_percentage"], tax_rate_code=unit["tax_rate_code"] or "",
        hsn_sac_code=price.tax_rate.hsn_sac_code if price.tax_rate else "",
        is_tax_inclusive=unit["is_tax_inclusive"], line_subtotal=line["line_subtotal"],
        line_discount=line["line_savings"], line_tax=line["line_tax_amount"], line_total=line["line_total"],
    )
    if inventory.track_inventory:
        item.stock_reservation = stock.reserve_stock(
            inventory=inventory, quantity=item.quantity, reference_type="order", reference_id=str(order.pk),
            expires_at=order.payment_expires_at, idempotency_key=f"order:{order.pk}:{item.pk}",
        )
    item.save()


# Delivery
def _delivery(method_id, shipping, summary, cod):
    return calculate_shipping_quote(
        shipping_method=method_id, eligible_subtotal=summary["subtotal"], address=shipping,
        currency=summary["currency"], is_cod=cod, include_tax_context=True,
    )


# Selection
def _selection(summary, quote):
    """IDs that must still be covered by our locks after rebuilding the live cart."""
    return (
        sorted((line["id"], _target(line), line["unit_pricing"]["id"],
                line["unit_pricing"]["tax_rate"]) for line in summary["items"]),
        quote["zone_id"], quote["matched_rule_id"], quote["shipping_method_id"],
        quote["shipping_rate_id"], quote["shipping_tax_rate_id"],
    )


# Lock Selection
def _lock_selection(summary, quote):
    # Follow catalog writer order (tax -> product -> variant -> price), then delivery.
    lines = summary["items"]
    taxes = {line["unit_pricing"]["tax_rate"] for line in lines}
    taxes.add(quote["shipping_tax_rate_id"])
    for model, ids in (
        (TaxRate, taxes - {None}),
        (Product, {line["product"].pk for line in lines}),
        (ProductVariant, {line["variant"].pk for line in lines if line["variant"]}),
    ):
        if ids:
            list(model.objects.select_for_update().filter(pk__in=ids).order_by("pk").values_list("pk", flat=True))
    price_ids = [line["unit_pricing"]["id"] for line in lines]
    prices = {str(p.pk): p for p in ProductPrice.objects.select_for_update(of=("self",))
              .select_related("tax_rate").filter(pk__in=price_ids).order_by("pk")}
    if set(prices) != set(price_ids):
        raise OrderError("Price no longer available.", code="price_changed")
    ShippingZone.objects.select_for_update().get(pk=quote["zone_id"])
    ShippingZoneRule.objects.select_for_update().get(pk=quote["matched_rule_id"])
    method = ShippingMethod.objects.select_for_update().get(pk=quote["shipping_method_id"], is_active=True)
    ShippingRate.objects.select_for_update().get(pk=quote["shipping_rate_id"])
    return prices, method, _lock_stock([_target(line) for line in lines])


# Place Order
@_atomic
def place_order(*, user, shipping_address_id, shipping_method_id, payment_method,
                idempotency_key, billing_address_id=None, customer_note="", quotation_token=None):
    """Return (order, created). Only trusted backend callers can use this service."""
    customer = _actor(user, lock=True)
    if (not isinstance(idempotency_key, str) or not 1 <= len(idempotency_key.strip()) <= 128
            or not isinstance(payment_method, str) or payment_method not in Order.PaymentMethod.values or not isinstance(customer_note, str)
            or type(shipping_address_id) is not int
            or billing_address_id is not None and type(billing_address_id) is not int):
        raise OrderError("Invalid order request.", code="invalid_order")
    try:
        method_id = UUID(str(shipping_method_id))
    except ValueError as exc:
        raise OrderError("Invalid shipping method.", code="shipping") from exc
    key = idempotency_key.strip()
    billing_id = shipping_address_id if billing_address_id is None else billing_address_id
    # The cart is cleared at commit. Only stable submission inputs can be used on retry.
    payload = [customer.pk, shipping_address_id, billing_id, str(method_id), payment_method, customer_note]
    fingerprint = sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()
    existing = Order.objects.filter(customer=customer, idempotency_key=key).first()
    if existing:
        if existing.request_fingerprint != fingerprint:
            raise IdempotencyConflict("Key already used for another request.", code="idempotency_conflict")
        if quotation_token is not None:
            quotations.verify(customer, quotation_token, replay=True)
        return existing, False

    if payment_method == Order.PaymentMethod.ONLINE:
        payments.require_online_quotation(quotation_token)
    if quotation_token is not None:
        quotations.verify(customer, quotation_token)
    acquire_store_config_lock()
    summary = cart.validate_cart_for_checkout(user=customer)
    shipping, billing = _addresses(customer, shipping_address_id, billing_id)
    cod = payment_method == Order.PaymentMethod.COD
    initial = _delivery(method_id, shipping, summary, cod)
    selected = _selection(summary, initial)
    prices, method, locked = _lock_selection(summary, initial)

    # A writer may have committed while we waited. Re-read under the locks before
    # comparing or snapshotting. Never proceed with a newly selected, unlocked row.
    summary = cart.validate_cart_for_checkout(user=customer)
    lines = summary["items"]
    quote = _delivery(method_id, shipping, summary, cod)
    amounts = calculate_order_totals(summary, quote)
    if quotation_token is not None:
        current = quotations.fingerprint(customer, shipping, billing, payment_method, summary, quote, amounts)
        quotations.reconfirm(customer, quotation_token, current)
    if _selection(summary, quote) != selected:
        raise OrderError("Checkout selection changed.", code="price_changed")
    now = timezone.now()
    order = Order.objects.create(
        customer=customer, customer_email=customer.email, customer_note=customer_note,
        idempotency_key=key, request_fingerprint=fingerprint, payment_method=payment_method,
        payment_status=P.UNPAID if cod else P.PENDING, placed_at=now,
        payment_expires_at=now + timedelta(minutes=stock.DEFAULT_RESERVATION_TTL_MINUTES),
        shipping_method=method, carrier_name=method.carrier_name,
        shipping_method_code=quote["shipping_method_code"], shipping_method_name=quote["shipping_method_name"],
        shipping_snapshot=json.loads(json.dumps(quote, cls=DjangoJSONEncoder)),
        estimated_min_days=quote["estimated_min_days"], estimated_max_days=quote["estimated_max_days"],
        **amounts,
    )
    for line in lines:
        _save_line(order, line, locked[_target(line)], prices[line["unit_pricing"]["id"]])
    _save_address(order, shipping, OrderAddress.AddressType.SHIPPING)
    if billing != shipping:
        _save_address(order, billing, OrderAddress.AddressType.BILLING)
    # The new order is still private to this transaction. Any payment failure
    # rolls back the snapshots, reservations and the entire placement.
    try:
        payments._initialize_payment(order=order)
    except payments.PaymentError as exc:
        raise OrderError("Payment could not be initialized.", code=exc.code) from None
    OrderStatusHistory.objects.create(order=order, new_status=S.PENDING, changed_by=customer,
                                      reason="Order placed")
    cart.clear_cart(user=customer)
    return order, True


_NEXT = {S.PENDING: S.CONFIRMED, S.CONFIRMED: S.PROCESSING, S.PROCESSING: S.PACKED,
         S.PACKED: S.SHIPPED, S.SHIPPED: S.DELIVERED}


# Coordinate Stock
def _coordinate_stock(order, target, actor):
    items = list(order.items.order_by("pk"))
    if not items:
        raise InvalidTransition("Order has no items.")
    holds = [i.stock_reservation_id for i in items if i.stock_reservation_id]
    inventory_ids = set(StockReservation.objects.filter(pk__in=holds).values_list("inventory_id", flat=True))
    if target == S.CONFIRMED:
        for item in items:
            if not item.stock_reservation_id:
                inventory_ids.add(stock.resolve_inventory(product=item.product_id, variant=item.variant_id).pk)
    rows = list(Inventory.objects.select_for_update().filter(pk__in=inventory_ids).order_by("pk"))
    inventories = {row.pk: row for row in rows}
    untracked = {(r.product_id, r.variant_id) for r in rows if r.is_active and not r.track_inventory}
    reservations = {r.pk: r for r in StockReservation.objects.select_for_update()
                    .filter(pk__in=holds).order_by("inventory_id", "pk")}
    now = timezone.now()
    if target == S.CONFIRMED and (not order.payment_expires_at or order.payment_expires_at <= now):
        raise InvalidTransition("Order deadline passed.")
    for item in items:
        if not item.stock_reservation_id:
            if target == S.CONFIRMED and (item.product_id, item.variant_id) not in untracked:
                raise InvalidTransition("Missing stock reservation.")
            continue
        hold = reservations.get(item.stock_reservation_id)
        row = inventories.get(hold.inventory_id) if hold else None
        if (not row or hold.reference_type != "order" or hold.reference_id != str(order.pk)
                or hold.quantity != item.quantity or row.product_id != item.product_id
                or row.variant_id != item.variant_id):
            raise InvalidTransition("Reservation does not match the order.")
        if target == S.CONFIRMED:
            if (hold.status != StockReservation.Status.ACTIVE or not row.track_inventory
                    or not row.is_active or hold.expires_at != order.payment_expires_at):
                raise InvalidTransition("Reservation unavailable.")
            stock.consume_reservation(reservation=hold, changed_by=actor)
        elif target == S.EXPIRED:
            stock.expire_reservation(reservation=hold, now=now)
        elif order.status == S.PENDING:
            stock.release_reservation(reservation=hold)
        else:
            if hold.status != StockReservation.Status.CONSUMED or not row.track_inventory:
                raise InvalidTransition("Stock cannot be restored safely.")
            stock.restock_returned_items(
                inventory=row, quantity=item.quantity, reference_type="order_cancel",
                reference_id=str(order.pk), reason=f"Cancelled before processing: {item.pk}", changed_by=actor,
            )


# Confirm Online Capture
def _confirm_online_capture(order, payment, winner):
    """Settlement holds Order -> Payment -> Attempt. Consume inventory in the same transaction."""
    if (not transaction.get_connection().in_atomic_block or order.status != S.PENDING
            or order.payment_method != Order.PaymentMethod.ONLINE or order.payment_status != P.PENDING
            or payment.order_id != order.pk or payment.status != payment.Status.CAPTURED
            or not winner.is_settlement or winner.payment_id != payment.pk
            or payment.captured_amount != order.grand_total):
        raise InvalidTransition("Verified capture required.")
    _coordinate_stock(order, S.CONFIRMED, None)
    now = timezone.now()
    if now >= payment.expires_at:
        raise InvalidTransition("Payment deadline passed.")
    order.confirmed_at, order.payment_expires_at, order.status = now, None, S.CONFIRMED
    order.save()
    order.payment_status = P.PAID
    order._save_payment_status()
    OrderStatusHistory.objects.create(order=order, previous_status=S.PENDING, new_status=S.CONFIRMED,
                                      reason="Verified online payment")


# Transition
@_atomic
def _transition(order, target, actor, reason, *, customer_only=False):
    actor = _actor(actor) if target != S.EXPIRED else None
    try:
        order_id = UUID(str(getattr(order, "pk", order)))
    except ValueError as exc:
        raise OrderError("Invalid order identifier.", code="order_id") from exc
    locked = Order.objects.select_for_update()
    if customer_only:
        locked = locked.filter(customer=actor)
    current = locked.get(pk=order_id)
    if current.order_scope != Order.Scope.LEGACY:
        raise InvalidTransition("Marketplace orders are not supported by legacy order workflows.")
    previous = current.status
    now = timezone.now()
    if actor:
        owner_cancel = (target == S.CANCELLED and current.customer_id == actor.pk
                        and previous == S.PENDING)
        if customer_only and not owner_cancel:
            raise InvalidTransition("Customers can cancel pending orders only.")
        permission = "orders.order.cancel" if target == S.CANCELLED else "orders.order.update"
        if not owner_cancel and not has_permission(actor, permission):
            raise OrderError("Order operation denied.", code="forbidden")
    if target == S.EXPIRED:
        if previous != S.PENDING or not current.payment_expires_at or now < current.payment_expires_at:
            raise InvalidTransition("Order is not due for expiration.")
    elif target == S.CANCELLED:
        if previous not in (S.PENDING, S.CONFIRMED) or not isinstance(reason, str) or not reason.strip():
            raise InvalidTransition("Cancellation requires an eligible order and reason.")
        if previous == S.PENDING and current.payment_expires_at and current.payment_expires_at <= now:
            raise InvalidTransition("Order is due for expiration.")
    elif _NEXT.get(previous) != target:
        raise InvalidTransition("Invalid status transition.")

    if target in (S.CANCELLED, S.EXPIRED):
        if current.payment_status not in (P.UNPAID, P.PENDING, P.FAILED):
            raise InvalidTransition("Payment settlement required.")
        if previous == S.CONFIRMED and (current.payment_method != Order.PaymentMethod.COD
                                        or current.payment_status != P.UNPAID):
            raise InvalidTransition("Only unpaid COD can be restored.")
    elif current.payment_method == Order.PaymentMethod.ONLINE:
        if target == S.CONFIRMED or current.payment_status != P.PAID:
            raise InvalidTransition("Verified payment required.")
    elif current.payment_status not in (P.UNPAID, P.PAID):
        raise InvalidTransition("Incompatible COD payment state.")

    try:
        payments._sync_transition(order=current, target=target, now=now)
    except payments.PaymentError:
        raise InvalidTransition("Payment review required.") from None

    if target in (S.CONFIRMED, S.CANCELLED, S.EXPIRED):
        _coordinate_stock(current, target, actor)
        current.payment_expires_at = None
    if target == S.CONFIRMED:
        current.confirmed_at = now
    elif target == S.CANCELLED:
        current.cancelled_at = now
        current.cancellation_reason = reason
    elif target == S.DELIVERED:
        current.delivered_at = now
    current.status = target
    current.save()
    OrderStatusHistory.objects.create(order=current, previous_status=previous, new_status=target,
                                      changed_by=actor, reason=reason)
    return current


# Confirm Order
def confirm_order(*, order, actor):
    return _transition(order, S.CONFIRMED, actor, "Confirmed")


# Process Order
def process_order(*, order, actor):
    return _transition(order, S.PROCESSING, actor, "Processing")


# Pack Order
def pack_order(*, order, actor):
    return _transition(order, S.PACKED, actor, "Packed")


# Ship Order
def ship_order(*, order, actor):
    return _transition(order, S.SHIPPED, actor, "Shipped")


# Deliver Order
def deliver_order(*, order, actor):
    return _transition(order, S.DELIVERED, actor, "Delivered")


# Cancel Order
def cancel_order(*, order, actor, reason, customer_only=False):
    return _transition(order, S.CANCELLED, actor, reason, customer_only=customer_only)


# Expire Order
def expire_order(*, order):
    """Internal expiry worker entry point. Only due pending orders are eligible."""
    return _transition(order, S.EXPIRED, None, "Reservation deadline passed")


# Expire Due Orders
def expire_due_orders(*, limit=100):
    """Run a bounded batch with a separate atomic transition for each order."""
    if type(limit) is not int or limit < 1:
        raise OrderError("Invalid batch limit.", code="invalid_limit")
    due = Order.objects.filter(
        order_scope=Order.Scope.LEGACY,
        status=S.PENDING, payment_expires_at__lte=timezone.now(),
        payment_status__in=[P.UNPAID, P.PENDING, P.FAILED],
    ).order_by("payment_expires_at", "pk")
    expired = 0
    for pk in list(due.values_list("pk", flat=True)[:limit]):
        try:
            expire_order(order=pk)
        except InvalidTransition:
            if due.filter(pk=pk).exists():
                raise
        else:
            expired += 1
    return expired
