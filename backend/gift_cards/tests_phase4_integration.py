"""Targeted PostgreSQL tests for FE-1F Phase 4 Marketplace Integration Foundations."""

from __future__ import annotations

import threading
from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless
from uuid import UUID, uuid4

from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import User
from cart.models import Cart
from checkout.models import MarketplaceCheckoutSession, MarketplaceCheckoutStatus, MarketplacePaymentMethod
from core.security.blind_index import IndexPurpose, LookupKeyRing
from gift_cards.integration import (
    compute_checkout_tender_summary,
    consume_checkout_gift_card_for_order,
    handle_gift_card_purchase_payment_event,
    release_checkout_gift_card_reservations,
    reserve_gift_card_for_checkout,
    restore_order_gift_card_refund,
)
from gift_cards.models import (
    GiftCardPurchaseStatus,
    GiftCardReservationStatus,
    OrderTenderAllocation,
    OrderTenderType,
)
from gift_cards.services import (
    GiftCardError,
    create_gift_card_purchase,
    issue_gift_card_internal,
    reconcile_gift_card_balance,
)
from orders.models import Order, OrderScope, PaymentMethod, PaymentStatus
from payments.models import GatewayMode, GatewayOrderState, Payment, PaymentStatus as GatewayPaymentStatus

_TEST_RING = LookupKeyRing.from_env_spec(
    IndexPurpose.GIFT_CARD_CODE,
    "1:CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=",
    current_version=1,
)


def _make_checkout_session(
    customer: User,
    grand_total: Decimal = Decimal("1000.00"),
    currency: str = "INR",
    *,
    cart_status: str = Cart.Status.CONVERTED,
) -> MarketplaceCheckoutSession:
    cart = Cart.objects.create(user=customer, status=cart_status)
    return MarketplaceCheckoutSession.objects.create(
        customer=customer,
        cart=cart,
        idempotency_key=f"chk-{uuid4().hex}",
        request_fingerprint="a" * 64,
        cart_fingerprint="b" * 64,
        status=MarketplaceCheckoutStatus.RESERVED,
        expires_at=timezone.now() + timedelta(minutes=15),
        currency=currency,
        payment_method=MarketplacePaymentMethod.ONLINE,
        mrp_total=grand_total,
        subtotal=grand_total,
        grand_total=grand_total,
    )


def _make_order_and_payment(
    customer: User,
    *,
    session: MarketplaceCheckoutSession | None,
    order_total: Decimal,
    pay_status: str = GatewayPaymentStatus.CAPTURED,
    pay_amount: Decimal | None = None,
    currency: str = "INR",
) -> tuple[Order, Payment]:
    deadline = timezone.now() + timedelta(minutes=15)
    order = Order.objects.create(
        order_scope=OrderScope.MARKETPLACE if session else OrderScope.LEGACY,
        checkout_session=session,
        customer=customer,
        customer_email=customer.email,
        idempotency_key=f"ord-{uuid4().hex}",
        request_fingerprint="c" * 64,
        payment_status=PaymentStatus.PENDING,
        payment_method=PaymentMethod.ONLINE,
        currency=currency,
        mrp_total=order_total,
        subtotal=order_total,
        grand_total=order_total,
        payment_expires_at=deadline,
        shipping_method_code="STD",
        shipping_method_name="Standard",
        estimated_min_days=1,
        estimated_max_days=3,
    )
    p_amt = pay_amount if pay_amount is not None else order_total
    pay = Payment(
        order=order,
        method=PaymentMethod.ONLINE,
        gateway="RAZORPAY",
        gateway_mode=GatewayMode.TEST,
        gateway_order_state=GatewayOrderState.CREATED,
        gateway_order_id=f"order_{uuid4().hex[:14]}",
        gateway_receipt=f"rcpt_{uuid4().hex[:14]}",
        status=pay_status,
        currency=currency,
        amount=order_total,
        amount_minor=int(order_total * 100),
        captured_amount=p_amt if pay_status == GatewayPaymentStatus.CAPTURED else Decimal("0.00"),
        captured_at=timezone.now() if pay_status == GatewayPaymentStatus.CAPTURED else None,
        expires_at=deadline,
    )
    if pay_amount is not None and pay_amount != order_total:
        # Split-tender online payment amount equals remaining payable only.
        pay.amount = pay_amount
        pay.amount_minor = int(pay_amount * 100)
        # Skip model clean check against full Order.grand_total (split-tender Phase 4 foundation).
        Payment.objects.bulk_create([pay])
        return order, Payment.objects.get(pk=pay.pk)
    pay._save_financial_state()
    return order, pay


# Gift Card Phase4 Integration Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL constraints and triggers")
class GiftCardPhase4IntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice = User.objects.create_user(email="gc4_alice@example.invalid", password=uuid4().hex, status="active")
        cls.bob = User.objects.create_user(email="gc4_bob@example.invalid", password=uuid4().hex, status="active")

    def test_partial_reserve_split_tender_consume_and_refund_restoration(self):
        session = _make_checkout_session(self.alice, Decimal("1000.00"), "INR")
        card, _ = issue_gift_card_internal(
            currency="INR", amount_minor=70000, source_id=f"p4-{uuid4().hex}",
            claimed_by=self.alice, key_ring=_TEST_RING,
        )

        # Cross-customer checkout isolation
        with self.assertRaises(GiftCardError) as ctx_own:
            reserve_gift_card_for_checkout(
                session_id=session.pk, card_id=card.pk, customer=self.bob,
                requested_amount_minor=50000, idempotency_key="bob-steal",
                require_live_gate=False,
            )
        self.assertEqual(ctx_own.exception.code, "checkout_not_found")

        # Cannot reserve more than payable balance (even if card had more)
        big_card, _ = issue_gift_card_internal(
            currency="INR", amount_minor=200000, source_id=f"p4b-{uuid4().hex}",
            claimed_by=self.alice, key_ring=_TEST_RING,
        )
        with self.assertRaises(GiftCardError) as ctx_over:
            reserve_gift_card_for_checkout(
                session_id=session.pk, card_id=big_card.pk, customer=self.alice,
                requested_amount_minor=150000, idempotency_key="over-cap",
                require_live_gate=False,
            )
        self.assertEqual(ctx_over.exception.code, "exceeds_payable_amount")

        # Reserve partial 700.00 INR gift card -> 300.00 INR remains payable online
        res_info = reserve_gift_card_for_checkout(
            session_id=session.pk, card_id=card.pk, customer=self.alice,
            requested_amount_minor=70000, idempotency_key="hold-700",
            require_live_gate=False,
        )
        self.assertEqual(res_info["tender_summary"]["order_grand_total_minor"], 100000)
        self.assertEqual(res_info["tender_summary"]["reserved_gift_card_minor"], 70000)
        self.assertEqual(res_info["tender_summary"]["remaining_online_payable_minor"], 30000)
        self.assertTrue(res_info["tender_summary"]["tax_basis_unchanged"])
        self.assertFalse(res_info["tender_summary"]["is_coupon"])

        # Idempotent replay
        replay = reserve_gift_card_for_checkout(
            session_id=session.pk, card_id=card.pk, customer=self.alice,
            requested_amount_minor=70000, idempotency_key="hold-700",
            require_live_gate=False,
        )
        self.assertTrue(replay["reused"])

        # Create order (full 1000.00 INR!) + captured online payment for remaining 300.00 INR
        order, pay = _make_order_and_payment(
            self.alice, session=session, order_total=Decimal("1000.00"),
            pay_status=GatewayPaymentStatus.CAPTURED, pay_amount=Decimal("300.00"),
        )
        consumed = consume_checkout_gift_card_for_order(
            session_id=session.pk, order_id=order.pk, online_payment_id=pay.pk, actor=self.alice,
        )
        self.assertFalse(consumed["reconciliation_required"])
        self.assertEqual(consumed["gift_card_total_minor"], 70000)
        self.assertEqual(consumed["online_total_minor"], 30000)
        order.refresh_from_db()
        self.assertEqual(order.grand_total, Decimal("1000.00"))  # Full taxable value preserved!

        gc_alloc = OrderTenderAllocation.objects.get(order=order, tender_type=OrderTenderType.GIFT_CARD)

        # Refund restoration is policy-gated by default (GC-P04)
        with self.assertRaises(GiftCardError) as ctx_gate:
            restore_order_gift_card_refund(
                tender_allocation_id=gc_alloc.pk, amount_minor=20000, refund_ref="rf-1",
            )
        self.assertEqual(ctx_gate.exception.code, "refund_policy_unresolved")

        # Offline refund foundation: restore 200.00, replay idempotently, block excess 600.00
        r1 = restore_order_gift_card_refund(
            tender_allocation_id=gc_alloc.pk, amount_minor=20000, refund_ref="rf-1",
            require_policy_gate=False,
        )
        self.assertFalse(r1["reused"])
        r2 = restore_order_gift_card_refund(
            tender_allocation_id=gc_alloc.pk, amount_minor=20000, refund_ref="rf-1",
            require_policy_gate=False,
        )
        self.assertTrue(r2["reused"])
        with self.assertRaises(GiftCardError) as ctx_exc:
            restore_order_gift_card_refund(
                tender_allocation_id=gc_alloc.pk, amount_minor=60000, refund_ref="rf-excess",
                require_policy_gate=False,
            )
        self.assertEqual(ctx_exc.exception.code, "refund_exceeds_allocation")

        recon = reconcile_gift_card_balance(card.pk)
        self.assertTrue(recon["balanced"])
        self.assertEqual(recon["card_available_minor"], 20000)

    def test_purchase_payment_webhook_duplicate_and_failed_payment_handling(self):
        # 1. Captured payment activates once; duplicate event is idempotent
        pur, _ = create_gift_card_purchase(
            purchaser=self.alice, currency="INR", amount_minor=50000,
            idempotency_key="wh-1", require_live_gate=False,
        )
        _, pay_ok = _make_order_and_payment(
            self.alice, session=None, order_total=Decimal("500.00"),
            pay_status=GatewayPaymentStatus.CAPTURED,
        )
        ev1 = handle_gift_card_purchase_payment_event(
            purchase_id=pur.pk, payment_id=pay_ok.pk, key_ring=_TEST_RING,
        )
        self.assertEqual(ev1["outcome"], "ACTIVATED")
        self.assertIsNotNone(ev1["one_time_code"])

        ev2 = handle_gift_card_purchase_payment_event(
            purchase_id=pur.pk, payment_id=pay_ok.pk, key_ring=_TEST_RING,
        )
        self.assertEqual(ev2["outcome"], "ALREADY_ACTIVATED")
        self.assertIsNone(ev2["one_time_code"])

        # 2. Failed payment marks purchase FAILED and never activates a card
        pur_fail, _ = create_gift_card_purchase(
            purchaser=self.alice, currency="INR", amount_minor=30000,
            idempotency_key="wh-fail", require_live_gate=False,
        )
        _, pay_fail = _make_order_and_payment(
            self.alice, session=None, order_total=Decimal("300.00"),
            pay_status=GatewayPaymentStatus.FAILED,
        )
        ev_fail = handle_gift_card_purchase_payment_event(
            purchase_id=pur_fail.pk, payment_id=pay_fail.pk, key_ring=_TEST_RING,
        )
        self.assertEqual(ev_fail["outcome"], GiftCardPurchaseStatus.FAILED)
        self.assertIsNone(ev_fail["card"])

    def test_release_on_cancel_and_late_capture_reconciliation_flag(self):
        session = _make_checkout_session(self.alice, Decimal("500.00"), "INR")
        card, _ = issue_gift_card_internal(
            currency="INR", amount_minor=50000, source_id=f"p4rel-{uuid4().hex}",
            claimed_by=self.alice, key_ring=_TEST_RING,
        )
        reserve_gift_card_for_checkout(
            session_id=session.pk, card_id=card.pk, customer=self.alice,
            requested_amount_minor=50000, idempotency_key="hold-rel",
            require_live_gate=False,
        )
        rel = release_checkout_gift_card_reservations(session_id=session.pk, reason="Checkout cancelled")
        self.assertEqual(rel["released_count"], 1)
        card.refresh_from_db()
        self.assertEqual((card.available_balance_minor, card.reserved_balance_minor), (50000, 0))

        # Late confirmation after release routes to reconciliation without debiting card
        order, _ = _make_order_and_payment(
            self.alice, session=session, order_total=Decimal("500.00"),
            pay_status=GatewayPaymentStatus.CAPTURED,
        )
        late = consume_checkout_gift_card_for_order(session_id=session.pk, order_id=order.pk)
        self.assertTrue(late["reconciliation_required"])
        card.refresh_from_db()
        self.assertEqual(card.available_balance_minor, 50000)


# Gift Card Phase4 Concurrency Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row-level locking")
class GiftCardPhase4ConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.alice = User.objects.create_user(
            email=f"gc4c_{uuid4().hex[:6]}@example.invalid", password=uuid4().hex, status="active"
        )
        self.card, _ = issue_gift_card_internal(
            currency="INR", amount_minor=50000, source_id=f"p4c-{uuid4().hex}",
            claimed_by=self.alice, key_ring=_TEST_RING,
        )
        self.s1 = _make_checkout_session(self.alice, Decimal("500.00"), "INR")
        self.s2 = _make_checkout_session(self.alice, Decimal("500.00"), "INR")

    def _fixture_teardown(self):
        with connection.cursor() as cur:
            cur.execute("ALTER TABLE gift_cards_giftcardtransaction DISABLE TRIGGER gc_tx_immutable_guard")
            cur.execute("ALTER TABLE gift_cards_giftcard DISABLE TRIGGER gc_card_no_delete")
            cur.execute("ALTER TABLE checkout_marketplacecheckoutsession DISABLE TRIGGER mco_session_guard")
            cur.execute("DELETE FROM gift_cards_giftcardreservation WHERE gift_card_id = %s", [self.card.pk])
            cur.execute("DELETE FROM gift_cards_giftcardtransaction WHERE gift_card_id = %s", [self.card.pk])
            cur.execute("DELETE FROM gift_cards_giftcard WHERE id = %s", [self.card.pk])
            cur.execute("DELETE FROM checkout_marketplacecheckoutsession WHERE id IN (%s, %s)", [self.s1.pk, self.s2.pk])
            cur.execute("DELETE FROM cart_cart WHERE user_id = %s", [self.alice.pk])
            cur.execute("DELETE FROM accounts_user WHERE id = %s", [self.alice.pk])
            cur.execute("ALTER TABLE checkout_marketplacecheckoutsession ENABLE TRIGGER mco_session_guard")
            cur.execute("ALTER TABLE gift_cards_giftcard ENABLE TRIGGER gc_card_no_delete")
            cur.execute("ALTER TABLE gift_cards_giftcardtransaction ENABLE TRIGGER gc_tx_immutable_guard")

    def test_concurrent_redemption_across_two_checkouts_allows_only_one(self):
        barrier = threading.Barrier(2)
        outcomes: list[str] = []

        def worker(sess_id: UUID, key: str):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                reserve_gift_card_for_checkout(
                    session_id=sess_id, card_id=self.card.pk, customer=self.alice,
                    requested_amount_minor=40000, idempotency_key=key,
                    require_live_gate=False,
                )
                outcomes.append("RESERVED")
            except GiftCardError as exc:
                outcomes.append(exc.code)
            finally:
                close_old_connections()

        t1 = threading.Thread(target=worker, args=(self.s1.pk, "c1"))
        t2 = threading.Thread(target=worker, args=(self.s2.pk, "c2"))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        self.assertEqual(sorted(outcomes), ["RESERVED", "insufficient_balance"])
        recon = reconcile_gift_card_balance(self.card.pk)
        self.assertTrue(recon["balanced"])
        self.assertEqual(recon["card_available_minor"], 10000)
        self.assertEqual(recon["card_reserved_minor"], 40000)
