"""PAY-FIX-1 focused PostgreSQL 16 integrity verification tests."""
import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, close_old_connections, connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import User
from cart.models import Cart
from checkout.models import MarketplaceCheckoutFulfillmentGroup, MarketplaceCheckoutSession
from orders.models import Order, OrderItem, VendorSubOrder
from payments.models import (
    Payment,
    PaymentAttempt,
    PaymentWebhookEvent,
    Refund,
    RefundAllocation,
    RefundAttempt,
    RefundChannel,
    RefundReconciliation,
    RefundSource,
    RefundStatus,
)
from vendors.models import Vendor, VendorMembership
from vendors.tests_postgres import insert
from warehouses.models import Warehouse


def _digest(seed: str) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()


def _make_legacy_order_and_payment(customer, *, key_suffix="", method="ONLINE", amount=Decimal("100.00"), minor=10000):
    now = timezone.now()
    order = Order.objects.create(
        order_scope=Order.Scope.LEGACY,
        customer=customer,
        currency="INR",
        payment_method=method,
        payment_status=("PENDING" if method == "ONLINE" else "UNPAID"),
        customer_email=customer.email,
        idempotency_key=f"leg-{key_suffix or uuid4().hex}",
        request_fingerprint=_digest(f"leg-{uuid4().hex}"),
        shipping_method_code="std",
        shipping_method_name="Standard",
        estimated_min_days=1,
        estimated_max_days=3,
        mrp_total=amount,
        subtotal=amount,
        grand_total=amount,
        payment_expires_at=(now + timedelta(hours=1)) if method == "ONLINE" else None,
    )
    gw = "razorpay" if method == "ONLINE" else None
    mode = "TEST" if method == "ONLINE" else None
    gw_state = "CREATED" if method == "ONLINE" else "NOT_REQUIRED"
    gw_order_id = f"order_{uuid4().hex[:14]}" if method == "ONLINE" else None
    gw_receipt = f"rcpt_{uuid4().hex[:12]}" if method == "ONLINE" else None
    payment = Payment(
        order=order,
        method=method,
        gateway=gw,
        gateway_mode=mode,
        status=Payment.Status.CAPTURED if method == "ONLINE" else Payment.Status.PENDING,
        currency="INR",
        amount=amount,
        amount_minor=minor,
        captured_amount=amount if method == "ONLINE" else Decimal("0"),
        captured_at=now if method == "ONLINE" else None,
        gateway_order_id=gw_order_id,
        gateway_receipt=gw_receipt,
        gateway_order_state=gw_state,
        expires_at=(now + timedelta(hours=1)) if method == "ONLINE" else None,
    )
    payment._save_financial_state()
    attempt = None
    if method == "ONLINE":
        attempt = PaymentAttempt(
            payment=payment,
            attempt_number=1,
            gateway="razorpay",
            gateway_mode="TEST",
            gateway_payment_id=f"pay_{uuid4().hex[:14]}",
            status=PaymentAttempt.Status.CAPTURED,
            amount=amount,
            amount_minor=minor,
            currency="INR",
            observed_amount_minor=minor,
            observed_currency="INR",
            gateway_verified_at=now,
            verification_source="WEBHOOK",
            captured_at=now,
            is_settlement=True,
            idempotency_key=f"att-{uuid4().hex}",
            request_fingerprint=_digest(f"att-{uuid4().hex}"),
        )
        attempt._save_financial_state()
    return order, payment, attempt


def _make_marketplace_stack(owner, customer, *, amount=Decimal("100.00"), minor=10000):
    now = timezone.now()
    vendor = Vendor.objects.create(
        store_name=f"Vendor {uuid4().hex[:6]}",
        slug=f"vend-{uuid4().hex[:10]}",
        commission_rate=Decimal("0"),
    )
    VendorMembership.objects.create(vendor=vendor, user=owner, role="OWNER")
    wh = insert(
        Warehouse,
        vendor_id=vendor.pk,
        label="Main WH",
        contact_name=bytes(32),
        contact_phone=bytes(32),
        address_line1=bytes(32),
        city="Pune",
        region="MH",
        country="IN",
        postal_code="411001",
        pickup=True,
        returns=False,
        default_pickup=False,
        default_return=False,
        state="PENDING",
    )
    cart = Cart.objects.create(user=customer, status=Cart.Status.CONVERTED)
    session = MarketplaceCheckoutSession.objects.create(
        customer=customer,
        cart=cart,
        idempotency_key=f"cs-{uuid4().hex}",
        request_fingerprint=_digest(f"cs-{uuid4().hex}"),
        cart_fingerprint=_digest(f"cf-{uuid4().hex}"),
        currency="INR",
        payment_method="ONLINE",
    )
    shipping = dict(
        shipping_method_code="std",
        shipping_method_name="Standard",
        estimated_min_days=1,
        estimated_max_days=3,
    )
    group = MarketplaceCheckoutFulfillmentGroup.objects.create(
        session=session, vendor=vendor, warehouse_id=wh, **shipping
    )
    from catalog.models import Category, Product, VendorOffer
    from checkout.models import MarketplaceCheckoutItem
    cat = Category.objects.create(name="Test Cat", slug=f"cat-{uuid4().hex[:8]}")
    prod = Product.objects.create(
        name="Test Widget",
        slug=f"prod-{uuid4().hex[:8]}",
        sku=f"PROD-{uuid4().hex[:8]}",
        category=cat,
    )
    offer = VendorOffer.objects.create(
        vendor=vendor,
        product=prod,
        seller_sku=f"SKU-{uuid4().hex[:8].upper()}",
    )
    MarketplaceCheckoutItem.objects.create(
        session=session,
        group=group,
        offer=offer,
        product=prod,
        seller_sku=offer.seller_sku,
        product_name=prod.name,
        product_sku=prod.sku,
        quantity=2,
        unit_mrp=Decimal("50.00"),
        unit_selling_price=Decimal("50.00"),
        unit_base_price=Decimal("50.00"),
        unit_tax_amount=Decimal("0.00"),
        tax_percentage=Decimal("0.00"),
        is_tax_inclusive=False,
        line_subtotal=amount,
        line_tax=Decimal("0.00"),
        line_discount=Decimal("0.00"),
        line_total=amount,
    )
    MarketplaceCheckoutSession.objects.filter(pk=session.pk).update(
        status="RESERVED", expires_at=now + timedelta(hours=1)
    )
    amounts = dict(mrp_total=amount, subtotal=amount, grand_total=amount)
    order = Order.objects.create(
        order_scope=Order.Scope.MARKETPLACE,
        checkout_session=session,
        customer=customer,
        currency="INR",
        payment_method="ONLINE",
        payment_status="PENDING",
        customer_email=customer.email,
        idempotency_key=f"mo-{uuid4().hex}",
        request_fingerprint=_digest(f"mo-{uuid4().hex}"),
        payment_expires_at=now + timedelta(hours=1),
        **shipping,
        **amounts,
    )
    sub = VendorSubOrder.objects.create(
        order=order,
        vendor=vendor,
        warehouse_id=wh,
        fulfillment_group=group,
        currency="INR",
        **shipping,
        **amounts,
    )
    item = OrderItem.objects.create(
        order=order,
        suborder=sub,
        offer=offer,
        seller_sku=offer.seller_sku,
        product=prod,
        product_name=prod.name,
        product_sku=prod.sku,
        quantity=2,
        unit_mrp=Decimal("50.00"),
        unit_selling_price=Decimal("50.00"),
        unit_base_price=Decimal("50.00"),
        unit_tax_amount=Decimal("0.00"),
        tax_percentage=Decimal("0.00"),
        is_tax_inclusive=False,
        line_subtotal=amount,
        line_tax=Decimal("0.00"),
        line_discount=Decimal("0.00"),
        line_total=amount,
        coupon_discount=Decimal("0.00"),
    )
    Order.objects.filter(pk=order.pk).update(status="CANCELLED")
    payment = Payment(
        order=order,
        method="ONLINE",
        gateway="razorpay",
        gateway_mode="TEST",
        status=Payment.Status.CAPTURED,
        currency="INR",
        amount=amount,
        amount_minor=minor,
        captured_amount=amount,
        captured_at=now,
        gateway_order_id=f"order_{uuid4().hex[:14]}",
        gateway_receipt=f"rcpt_{uuid4().hex[:12]}",
        gateway_order_state="CREATED",
        expires_at=now + timedelta(hours=1),
    )
    payment._save_financial_state()
    attempt = PaymentAttempt(
        payment=payment,
        attempt_number=1,
        gateway="razorpay",
        gateway_mode="TEST",
        gateway_payment_id=f"pay_{uuid4().hex[:14]}",
        status=PaymentAttempt.Status.CAPTURED,
        amount=amount,
        amount_minor=minor,
        currency="INR",
        observed_amount_minor=minor,
        observed_currency="INR",
        gateway_verified_at=now,
        verification_source="WEBHOOK",
        captured_at=now,
        is_settlement=True,
        idempotency_key=f"matt-{uuid4().hex}",
        request_fingerprint=_digest(f"matt-{uuid4().hex}"),
    )
    attempt._save_financial_state()
    return order, sub, item, payment, attempt


def _create_marketplace_refund_with_allocation(
    *, order, sub, item, payment, attempt, actor, amount=Decimal("50.00"), qty=1, commit_alloc=True
):
    minor = int(amount * 100)
    refund = Refund.objects.create(
        payment=payment,
        attempt=attempt,
        channel=RefundChannel.ORIGINAL_GATEWAY,
        gateway="razorpay",
        gateway_mode="TEST",
        amount=amount,
        amount_minor=minor,
        currency="INR",
        status=RefundStatus.REQUESTED,
        reason_code="CANCELLATION",
        reason="Order cancelled",
        source_type=RefundSource.ORDER_CANCELLATION,
        source_reference=str(order.pk),
        idempotency_key=f"rf-{uuid4().hex}",
        request_fingerprint=_digest(f"rf-{uuid4().hex}"),
        requested_by=actor,
        requested_at=timezone.now(),
    )
    if commit_alloc:
        RefundAllocation.objects.create(
            refund=refund,
            suborder=sub,
            order_item=item,
            quantity=qty,
            product_amount=amount,
            tax_amount=Decimal("0.00"),
            shipping_amount=Decimal("0.00"),
            shipping_tax=Decimal("0.00"),
            coupon_discount=Decimal("0.00"),
            amount=amount,
        )
    return refund


# Pay Fix1 Database Integrity Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL 16")
class PayFix1DatabaseIntegrityTests(TestCase):
    databases = {"default"} if connection.vendor == "postgresql" else set()

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create(email="pf1-cust@example.invalid", email_verified=True, status="active")
        cls.owner_a = User.objects.create(email="pf1-owner-a@example.invalid", email_verified=True, status="active")
        cls.owner_b = User.objects.create(email="pf1-owner-b@example.invalid", email_verified=True, status="active")
        cls.admin1 = User.objects.create(email="pf1-admin1@example.invalid", email_verified=True, status="active")
        cls.admin2 = User.objects.create(email="pf1-admin2@example.invalid", email_verified=True, status="active")

    def test_issue_4_user_table_reference_is_accounts_user(self):
        self.assertEqual(settings.AUTH_USER_MODEL, "accounts.User")
        self.assertEqual(get_user_model()._meta.db_table, "accounts_user")
        with connection.cursor() as cur:
            cur.execute("""
                SELECT conname, conrelid::regclass::text, confrelid::regclass::text
                FROM pg_constraint
                WHERE contype = 'f'
                  AND conrelid::regclass::text LIKE 'payments_%'
                  AND confrelid::regclass::text LIKE '%user%'
                ORDER BY conname
            """)
            rows = cur.fetchall()
        self.assertTrue(rows, "Expected payment FK constraints pointing to user table")
        for conname, tbl, ref in rows:
            self.assertEqual(ref, "accounts_user", f"{conname} on {tbl} points to {ref}")
            self.assertNotIn("users_user", ref)

    def test_issue_1_composite_fks_and_nullable_semantics(self):
        _, pay_a, att_a = _make_legacy_order_and_payment(self.customer, key_suffix="a")
        _, pay_b, att_b = _make_legacy_order_and_payment(self.customer, key_suffix="b")
        now = timezone.now()

        # Valid webhook event (matching payment + attempt) and nullable variants
        e_valid = PaymentWebhookEvent(
            gateway="razorpay", gateway_mode="TEST", gateway_event_id=f"evt_{uuid4().hex}",
            event_type="payment.captured", payload_digest=_digest("e1"),
            signature_verified_at=now, payment=pay_a, attempt=att_a,
        )
        e_valid._save_financial_state()

        e_null_both = PaymentWebhookEvent(
            gateway="razorpay", gateway_mode="TEST", gateway_event_id=f"evt_{uuid4().hex}",
            event_type="payment.captured", payload_digest=_digest("e2"),
            signature_verified_at=now, payment=None, attempt=None,
        )
        e_null_both._save_financial_state()

        e_null_att = PaymentWebhookEvent(
            gateway="razorpay", gateway_mode="TEST", gateway_event_id=f"evt_{uuid4().hex}",
            event_type="payment.captured", payload_digest=_digest("e3"),
            signature_verified_at=now, payment=pay_a, attempt=None,
        )
        e_null_att._save_financial_state()

        # Duplicate webhook event rejected
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO payments_paymentwebhookevent "
                    "(id, created_at, updated_at, gateway, gateway_mode, gateway_event_id, event_type, "
                    "payload_digest, event_data, signature_verified_at, received_at, status, processing_attempts, error_code) "
                    "VALUES (%s, now(), now(), 'razorpay', 'TEST', %s, 'payment.captured', %s, '{}'::jsonb, now(), now(), 'RECEIVED', 0, '')",
                    [uuid4(), e_valid.gateway_event_id, _digest("dup")],
                )

        # Cross-payment attempt on PaymentWebhookEvent blocked by direct SQL composite FK
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO payments_paymentwebhookevent "
                    "(id, created_at, updated_at, gateway, gateway_mode, gateway_event_id, event_type, "
                    "payload_digest, event_data, signature_verified_at, received_at, status, processing_attempts, error_code, payment_id, attempt_id) "
                    "VALUES (%s, now(), now(), 'razorpay', 'TEST', %s, 'payment.captured', %s, '{}'::jsonb, now(), now(), 'RECEIVED', 0, '', %s, %s)",
                    [uuid4(), f"evt_{uuid4().hex}", _digest("xpay"), pay_a.pk, att_b.pk],
                )

        # payment_id NULL with attempt_id non-NULL blocked by event_parent CHECK
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO payments_paymentwebhookevent "
                    "(id, created_at, updated_at, gateway, gateway_mode, gateway_event_id, event_type, "
                    "payload_digest, event_data, signature_verified_at, received_at, status, processing_attempts, error_code, payment_id, attempt_id) "
                    "VALUES (%s, now(), now(), 'razorpay', 'TEST', %s, 'payment.captured', %s, '{}'::jsonb, now(), now(), 'RECEIVED', 0, '', NULL, %s)",
                    [uuid4(), f"evt_{uuid4().hex}", _digest("nullp"), att_a.pk],
                )

        # Valid LEGACY MANUAL COD refund with attempt_id=NULL (captured COD payment)
        _, cod_pay, _ = _make_legacy_order_and_payment(self.customer, key_suffix="cod", method="COD")
        cod_pay.status = Payment.Status.CAPTURED
        cod_pay.captured_amount = cod_pay.amount
        cod_pay.captured_at = now
        cod_pay._save_financial_state()
        Refund.objects.create(
            payment=cod_pay, attempt=None, channel=RefundChannel.MANUAL,
            amount=Decimal("10.00"), amount_minor=1000, currency="INR",
            reason_code="ADJUSTMENT", reason="COD manual",
            source_type="ADJUSTMENT", source_reference="adj-1",
            idempotency_key=f"cod-rf-{uuid4().hex}", request_fingerprint=_digest("cod-rf"),
            requested_by=self.admin1, requested_at=now,
        )

        # Cross-payment attempt on LEGACY Refund blocked by direct SQL composite FK!
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO payments_refund "
                    "(id, created_at, updated_at, payment_id, attempt_id, refund_number, channel, gateway, gateway_mode, "
                    "amount, amount_minor, currency, status, reason_code, reason, source_type, source_reference, "
                    "idempotency_key, request_fingerprint, requested_by_id, requested_at, reconciliation_required) "
                    "VALUES (%s, now(), now(), %s, %s, %s, 'ORIGINAL_GATEWAY', 'razorpay', 'TEST', "
                    "10.00, 1000, 'INR', 'REQUESTED', 'ADJUSTMENT', 'cross', 'ADJUSTMENT', 'adj-x', %s, %s, %s, now(), false)",
                    [uuid4(), pay_a.pk, att_b.pk, f"mmr_{uuid4().hex}", f"xrf-{uuid4().hex}", _digest("xrf"), self.admin1.pk],
                )

        # Cross-refund attempt on RefundStatusHistory blocked by composite FK rf_history_attempt_pair_fk
        o1, s1, i1, mp1, ma1 = _make_marketplace_stack(self.owner_a, self.customer)
        o2, s2, i2, mp2, ma2 = _make_marketplace_stack(self.owner_b, self.customer)
        rf1 = _create_marketplace_refund_with_allocation(
            order=o1, sub=s1, item=i1, payment=mp1, attempt=ma1, actor=self.admin1
        )
        rf2 = _create_marketplace_refund_with_allocation(
            order=o2, sub=s2, item=i2, payment=mp2, attempt=ma2, actor=self.admin1
        )
        for rf in (rf1, rf2):
            with connection.cursor() as cur:
                cur.execute(
                    "UPDATE payments_refund SET status='APPROVED', approved_by_id=%s, approved_at=clock_timestamp() WHERE id=%s",
                    [self.admin2.pk, rf.pk],
                )
        ra2 = RefundAttempt.objects.create(
            refund=rf2, account_ref="acc_test", provider_key=f"pk_{uuid4().hex}",
            request_fingerprint=_digest("ra2"), initiated_by=self.admin2,
            initiated_at=timezone.now(),
        )
        # Valid nullable attempt_id history rows were auto-created by rf_history() for rf1 REQUESTED/APPROVED
        self.assertTrue(rf1.history.filter(new_status="REQUESTED", attempt__isnull=True).exists())
        self.assertTrue(rf2.history.filter(new_status="PROCESSING", attempt=ra2).exists())
        # Verify composite FK constraint exists and points to payments_refundattempt(refund_id, id)
        with connection.cursor() as cur:
            cur.execute("""
                SELECT pg_get_constraintdef(oid) FROM pg_constraint
                WHERE conname = 'rf_history_attempt_pair_fk'
            """)
            fk_def = cur.fetchone()[0]
        self.assertIn("FOREIGN KEY (refund_id, attempt_id) REFERENCES payments_refundattempt(refund_id, id)", fk_def)

    def test_issue_2_refund_attempt_retry_and_reconciliation_lifecycle(self):
        order, sub, item, payment, attempt = _make_marketplace_stack(self.owner_a, self.customer)
        rf1 = _create_marketplace_refund_with_allocation(
            order=order, sub=sub, item=item, payment=payment, attempt=attempt,
            actor=self.admin1, amount=Decimal("100.00"), qty=2,
        )
        with connection.cursor() as cur:
            cur.execute(
                "UPDATE payments_refund SET status='APPROVED', approved_by_id=%s, approved_at=clock_timestamp() WHERE id=%s",
                [self.admin2.pk, rf1.pk],
            )
        ra1 = RefundAttempt.objects.create(
            refund=rf1, account_ref="acc_test", provider_key=f"pk_{uuid4().hex}",
            request_fingerprint=_digest("ra1"), initiated_by=self.admin2,
            initiated_at=timezone.now(),
        )
        # Second RefundAttempt on the SAME Refund authorization is blocked (model ValidationError + direct SQL UniqueViolation)
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            RefundAttempt.objects.create(
                refund=rf1, account_ref="acc_test", provider_key=f"pk_{uuid4().hex}",
                request_fingerprint=_digest("ra1-dup"), initiated_by=self.admin2,
                initiated_at=timezone.now(),
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO payments_refundattempt "
                    "(id, created_at, updated_at, refund_id, account_ref, provider_key, request_fingerprint, initiated_by_id, initiated_at) "
                    "VALUES (%s, now(), now(), %s, 'acc_test', %s, %s, %s, now())",
                    [uuid4(), rf1.pk, f"pk_{uuid4().hex}", _digest("ra1-sql-dup"), self.admin2.pk],
                )

        # Transport timeout -> UNKNOWN, reconciliation_required=True
        RefundReconciliation.objects.create(
            attempt=ra1, event_reference="ev-timeout", source="TRANSPORT",
            outcome="UNKNOWN", observed_at=timezone.now(),
        )
        rf1.refresh_from_db()
        self.assertEqual(rf1.status, "UNKNOWN")
        self.assertTrue(rf1.reconciliation_required)

        # Cannot resolve UNKNOWN via WEBHOOK (must be PROVIDER_READ)
        with self.assertRaises(IntegrityError), transaction.atomic():
            RefundReconciliation.objects.create(
                attempt=ra1, event_reference="ev-wh-bad", source="WEBHOOK",
                outcome="PENDING", gateway_refund_id=f"rfnd_{uuid4().hex[:10]}",
                observed_at=timezone.now(),
            )

        # Cannot create a fresh Refund while rf1 is UNKNOWN (balance still reserved)
        with self.assertRaises(IntegrityError), transaction.atomic():
            _create_marketplace_refund_with_allocation(
                order=order, sub=sub, item=item, payment=payment, attempt=attempt,
                actor=self.admin1, amount=Decimal("100.00"), qty=2,
            )

        # Confirmed gateway failure via PROVIDER_READ releases reservation
        RefundReconciliation.objects.create(
            attempt=ra1, event_reference="ev-fail", source="PROVIDER_READ",
            outcome="FAILED", gateway_refund_id=f"rfnd_{uuid4().hex[:10]}",
            observed_payment_id=attempt.gateway_payment_id,
            observed_amount_minor=10000, observed_currency="INR",
            failure_code="GATEWAY_DECLINED", observed_at=timezone.now(),
        )
        rf1.refresh_from_db()
        self.assertEqual(rf1.status, "FAILED")
        self.assertFalse(rf1.reconciliation_required)

        # Retry after confirmed failure via FRESH Refund authorization + new RefundAttempt succeeds
        rf2 = _create_marketplace_refund_with_allocation(
            order=order, sub=sub, item=item, payment=payment, attempt=attempt,
            actor=self.admin1, amount=Decimal("100.00"), qty=2,
        )
        with connection.cursor() as cur:
            cur.execute(
                "UPDATE payments_refund SET status='APPROVED', approved_by_id=%s, approved_at=clock_timestamp() WHERE id=%s",
                [self.admin2.pk, rf2.pk],
            )
        ra2 = RefundAttempt.objects.create(
            refund=rf2, account_ref="acc_test", provider_key=f"pk_{uuid4().hex}",
            request_fingerprint=_digest("ra2"), initiated_by=self.admin2,
            initiated_at=timezone.now(),
        )
        RefundReconciliation.objects.create(
            attempt=ra2, event_reference="ev-ok", source="PROVIDER_READ",
            outcome="PROCESSED", gateway_refund_id=f"rfnd_{uuid4().hex[:10]}",
            observed_payment_id=attempt.gateway_payment_id,
            observed_amount_minor=10000, observed_currency="INR",
            observed_at=timezone.now(),
        )
        rf2.refresh_from_db()
        self.assertEqual(rf2.status, "PROCESSED")

        # Duplicate successful refund is rejected (no remaining balance & PROCESSED terminal)
        with self.assertRaises(IntegrityError), transaction.atomic():
            _create_marketplace_refund_with_allocation(
                order=order, sub=sub, item=item, payment=payment, attempt=attempt,
                actor=self.admin1, amount=Decimal("100.00"), qty=2,
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            RefundReconciliation.objects.create(
                attempt=ra2, event_reference="ev-post-final", source="PROVIDER_READ",
                outcome="FAILED", gateway_refund_id=f"rfnd_{uuid4().hex[:10]}",
                observed_payment_id=attempt.gateway_payment_id,
                observed_amount_minor=10000, observed_currency="INR",
                failure_code="LATE", observed_at=timezone.now(),
            )

    def test_issue_3_allocation_over_under_negative_and_exact(self):
        order, sub, item, payment, attempt = _make_marketplace_stack(self.owner_a, self.customer)

        # Immediate over-allocation rejected by rf_line() BEFORE COMMIT!
        with self.assertRaisesMessage(IntegrityError, "exceed refund amount"), transaction.atomic():
            rf = _create_marketplace_refund_with_allocation(
                order=order, sub=sub, item=item, payment=payment, attempt=attempt,
                actor=self.admin1, amount=Decimal("50.00"), qty=1, commit_alloc=False,
            )
            RefundAllocation.objects.create(
                refund=rf, suborder=sub, order_item=item, quantity=2,
                product_amount=Decimal("100.00"), amount=Decimal("100.00"),
            )

        # Negative amount rejected by rf_allocation_nonnegative
        with self.assertRaises(IntegrityError), transaction.atomic():
            rf = _create_marketplace_refund_with_allocation(
                order=order, sub=sub, item=item, payment=payment, attempt=attempt,
                actor=self.admin1, amount=Decimal("50.00"), qty=1, commit_alloc=False,
            )
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO payments_refundallocation "
                    "(id, created_at, updated_at, refund_id, suborder_id, order_item_id, quantity, "
                    "product_amount, tax_amount, shipping_amount, shipping_tax, coupon_discount, amount) "
                    "VALUES (%s, now(), now(), %s, %s, %s, 1, -10.00, 0, 0, 0, 0, -10.00)",
                    [uuid4(), rf.pk, sub.pk, item.pk],
                )

        # Duplicate item allocation on same refund rejected (model ValidationError + direct SQL rf_line_once)
        from django.core.exceptions import ValidationError
        with transaction.atomic():
            rf = _create_marketplace_refund_with_allocation(
                order=order, sub=sub, item=item, payment=payment, attempt=attempt,
                actor=self.admin1, amount=Decimal("100.00"), qty=2, commit_alloc=False,
            )
            RefundAllocation.objects.create(
                refund=rf, suborder=sub, order_item=item, quantity=1,
                product_amount=Decimal("50.00"), amount=Decimal("50.00"),
            )
            with self.assertRaises(ValidationError):
                RefundAllocation.objects.create(
                    refund=rf, suborder=sub, order_item=item, quantity=1,
                    product_amount=Decimal("50.00"), amount=Decimal("50.00"),
                )
            with self.assertRaises(IntegrityError), transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute(
                        "INSERT INTO payments_refundallocation "
                        "(id, created_at, updated_at, refund_id, suborder_id, order_item_id, quantity, "
                        "product_amount, tax_amount, shipping_amount, shipping_tax, coupon_discount, amount) "
                        "VALUES (%s, now(), now(), %s, %s, %s, 1, 50.00, 0, 0, 0, 0, 50.00)",
                        [uuid4(), rf.pk, sub.pk, item.pk],
                    )
            transaction.set_rollback(True)

        # Exact match commits cleanly
        exact_rf = _create_marketplace_refund_with_allocation(
            order=order, sub=sub, item=item, payment=payment, attempt=attempt,
            actor=self.admin1, amount=Decimal("50.00"), qty=1, commit_alloc=True,
        )
        self.assertEqual(exact_rf.allocations.count(), 1)


# Pay Fix1 Concurrency And Deferred Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL 16")
class PayFix1ConcurrencyAndDeferredTests(TransactionTestCase):
    databases = {"default"} if connection.vendor == "postgresql" else set()

    def _fixture_teardown(self):
        # Financial tables use append-only triggers; use TRUNCATE ... CASCADE safely inside isolated test DB.
        with connection.cursor() as cur:
            cur.execute("""
                SELECT tablename FROM pg_tables
                WHERE schemaname = 'public' AND tablename NOT LIKE 'django_%'
            """)
            tables = [row[0] for row in cur.fetchall()]
            if tables:
                cur.execute("SET session_replication_role = 'replica'")
                try:
                    joined = ", ".join(f'public."{t}"' for t in tables)
                    cur.execute(f"TRUNCATE TABLE {joined} CASCADE")
                finally:
                    cur.execute("SET session_replication_role = 'origin'")

    def test_under_allocation_rejected_at_commit_and_concurrent_retry_and_alloc(self):
        customer = User.objects.create(email="pf1c-cust@example.invalid", email_verified=True, status="active")
        owner = User.objects.create(email="pf1c-owner@example.invalid", email_verified=True, status="active")
        admin1 = User.objects.create(email="pf1c-admin1@example.invalid", email_verified=True, status="active")
        admin2 = User.objects.create(email="pf1c-admin2@example.invalid", email_verified=True, status="active")
        with transaction.atomic():
            order, sub, item, payment, attempt = _make_marketplace_stack(owner, customer)

        # 1. Under-allocation rejected at COMMIT by deferred rf_balance()
        with self.assertRaisesMessage(IntegrityError, "must sum to the request"):
            with transaction.atomic():
                rf = _create_marketplace_refund_with_allocation(
                    order=order, sub=sub, item=item, payment=payment, attempt=attempt,
                    actor=admin1, amount=Decimal("100.00"), qty=2, commit_alloc=False,
                )
                RefundAllocation.objects.create(
                    refund=rf, suborder=sub, order_item=item, quantity=1,
                    product_amount=Decimal("50.00"), amount=Decimal("50.00"),
                )

        # 2. Missing allocations rejected at COMMIT by deferred rf_balance()
        with self.assertRaisesMessage(IntegrityError, "must sum to the request"):
            with transaction.atomic():
                _create_marketplace_refund_with_allocation(
                    order=order, sub=sub, item=item, payment=payment, attempt=attempt,
                    actor=admin1, amount=Decimal("50.00"), qty=1, commit_alloc=False,
                )

        # 3. Concurrent refunds competing for the full 100.00 balance -> exactly 1 succeeds
        barrier_alloc = Barrier(2)

        def compete_refund(_idx):
            close_old_connections()
            try:
                barrier_alloc.wait(timeout=5)
                with transaction.atomic():
                    _create_marketplace_refund_with_allocation(
                        order=order, sub=sub, item=item, payment=payment, attempt=attempt,
                        actor=admin1, amount=Decimal("100.00"), qty=2, commit_alloc=True,
                    )
                return "ok"
            except IntegrityError:
                return "rejected"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            alloc_results = list(pool.map(compete_refund, [0, 1]))
        self.assertEqual(sorted(alloc_results), ["ok", "rejected"])

        winning_rf = Refund.objects.get()
        with connection.cursor() as cur:
            cur.execute(
                "UPDATE payments_refund SET status='APPROVED', approved_by_id=%s, approved_at=clock_timestamp() WHERE id=%s",
                [admin2.pk, winning_rf.pk],
            )

        # 4. Concurrent duplicate RefundAttempt inserts on same Refund -> exactly 1 succeeds
        barrier_retry = Barrier(2)

        def compete_attempt(idx):
            close_old_connections()
            try:
                barrier_retry.wait(timeout=5)
                with transaction.atomic():
                    RefundAttempt.objects.create(
                        refund=winning_rf, account_ref="acc_test",
                        provider_key=f"pk_conc_{idx}_{uuid4().hex[:8]}",
                        request_fingerprint=_digest(f"conc-{idx}"),
                        initiated_by=admin2, initiated_at=timezone.now(),
                    )
                return "ok"
            except IntegrityError:
                return "rejected"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            retry_results = list(pool.map(compete_attempt, [0, 1]))
        self.assertEqual(sorted(retry_results), ["ok", "rejected"])
        self.assertEqual(RefundAttempt.objects.filter(refund=winning_rf).count(), 1)

    def test_issue_1_cross_refund_history_fk_bypass_rejected(self):
        customer = User.objects.create(email="pf1h-cust@example.invalid", email_verified=True, status="active")
        owner_a = User.objects.create(email="pf1h-oa@example.invalid", email_verified=True, status="active")
        owner_b = User.objects.create(email="pf1h-ob@example.invalid", email_verified=True, status="active")
        admin1 = User.objects.create(email="pf1h-a1@example.invalid", email_verified=True, status="active")
        admin2 = User.objects.create(email="pf1h-a2@example.invalid", email_verified=True, status="active")
        with transaction.atomic():
            o1, s1, i1, mp1, ma1 = _make_marketplace_stack(owner_a, customer)
            o2, s2, i2, mp2, ma2 = _make_marketplace_stack(owner_b, customer)
            rf1 = _create_marketplace_refund_with_allocation(
                order=o1, sub=s1, item=i1, payment=mp1, attempt=ma1, actor=admin1
            )
            rf2 = _create_marketplace_refund_with_allocation(
                order=o2, sub=s2, item=i2, payment=mp2, attempt=ma2, actor=admin1
            )
        with connection.cursor() as cur:
            cur.execute(
                "UPDATE payments_refund SET status='APPROVED', approved_by_id=%s, approved_at=clock_timestamp() WHERE id=%s",
                [admin2.pk, rf2.pk],
            )
        ra2 = RefundAttempt.objects.create(
            refund=rf2, account_ref="acc_test", provider_key=f"pk_{uuid4().hex}",
            request_fingerprint=_digest("ra2-fk"), initiated_by=admin2, initiated_at=timezone.now(),
        )
        # Fresh transaction with ZERO pending trigger events -> DISABLE TRIGGER rf_keep tests composite FK directly!
        # transaction.atomic() rolls back DISABLE TRIGGER automatically when IntegrityError fires.
        with self.assertRaisesMessage(IntegrityError, "rf_history_attempt_pair_fk"):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute("ALTER TABLE public.payments_refundstatushistory DISABLE TRIGGER rf_keep")
                    cur.execute(
                        "INSERT INTO payments_refundstatushistory "
                        "(id, created_at, updated_at, refund_id, attempt_id, previous_status, new_status, actor_id, reason, event_source) "
                        "VALUES (%s, now(), now(), %s, %s, 'REQUESTED', 'APPROVED', %s, 'cross', 'INTERNAL')",
                        [uuid4(), rf1.pk, ra2.pk, admin2.pk],
                    )
        with connection.cursor() as cur:
            cur.execute("""
                SELECT tgenabled FROM pg_trigger
                WHERE tgrelid = 'public.payments_refundstatushistory'::regclass AND tgname = 'rf_keep'
            """)
            self.assertEqual(cur.fetchone()[0], "O")
