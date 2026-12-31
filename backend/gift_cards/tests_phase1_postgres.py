"""Targeted PostgreSQL tests for FE-1F Phase 1 Gift Card foundation."""

from __future__ import annotations

import threading
from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import User
from core.security.blind_index import IndexPurpose, LookupKeyRing
from gift_cards.codes import (
    generate_gift_card_code,
    generate_gift_card_pin,
    hash_gift_card_pin,
    mask_gift_card_code,
    normalize_gift_card_code,
    verify_gift_card_pin,
)
from gift_cards.models import (
    GiftCard,
    GiftCardPurchase,
    GiftCardPurchaseStatus,
    GiftCardReservation,
    GiftCardReservationStatus,
    GiftCardStatus,
    GiftCardTransaction,
)
from gift_cards.services import (
    GiftCardError,
    activate_gift_card_from_purchase,
    consume_gift_card_reservation,
    create_gift_card_purchase,
    expire_due_gift_cards,
    expire_gift_card_reservations,
    issue_gift_card_internal,
    lookup_gift_card_by_code,
    reactivate_gift_card,
    reconcile_gift_card_balance,
    release_gift_card_reservation,
    reserve_gift_card_balance,
    restore_gift_card_balance,
    suspend_gift_card,
)
from orders.models import Order, OrderScope, PaymentMethod, PaymentStatus
from payments.models import GatewayMode, GatewayOrderState, Payment, PaymentStatus as GatewayPaymentStatus

_KEY_RING_V1 = LookupKeyRing.from_env_spec(
    IndexPurpose.GIFT_CARD_CODE,
    "1:CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=",
    current_version=1,
)
_KEY_RING_V2 = LookupKeyRing.from_env_spec(
    IndexPurpose.GIFT_CARD_CODE,
    "1:CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=,2:DDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD=",
    current_version=2,
)


# Gift Card Phase1 Foundation Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity constraints and triggers")
class GiftCardPhase1FoundationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="gc_cust@example.invalid", password=uuid4().hex, status="active", first_name="Asha"
        )
        cls.other_cust = User.objects.create_user(
            email="gc_other@example.invalid", password=uuid4().hex, status="active", first_name="Bharat"
        )

    def _make_captured_online_payment(self, amount_minor: int, currency: str = "INR") -> Payment:
        amount = Decimal(amount_minor) / Decimal("100")
        deadline = timezone.now() + timedelta(minutes=15)
        order = Order.objects.create(
            order_scope=OrderScope.LEGACY,
            customer=self.customer,
            customer_email=self.customer.email,
            idempotency_key=f"gc-pay-{uuid4().hex}",
            request_fingerprint="a" * 64,
            payment_status=PaymentStatus.PENDING,
            payment_method=PaymentMethod.ONLINE,
            currency=currency,
            mrp_total=amount,
            subtotal=amount,
            grand_total=amount,
            payment_expires_at=deadline,
            shipping_method_code="DIGITAL",
            shipping_method_name="Digital",
            estimated_min_days=0,
            estimated_max_days=0,
        )
        pay = Payment(
            order=order,
            method=PaymentMethod.ONLINE,
            gateway="RAZORPAY",
            gateway_mode=GatewayMode.TEST,
            gateway_order_state=GatewayOrderState.CREATED,
            gateway_order_id=f"order_{uuid4().hex[:14]}",
            gateway_receipt=f"rcpt_{uuid4().hex[:14]}",
            status=GatewayPaymentStatus.CAPTURED,
            currency=currency,
            amount=amount,
            amount_minor=amount_minor,
            captured_amount=amount,
            captured_at=timezone.now(),
            expires_at=deadline,
        )
        pay._save_financial_state()
        return pay

    def test_code_generation_pin_masking_and_rotation_safe_lookup(self):
        code = generate_gift_card_code()
        norm = normalize_gift_card_code(code.lower().replace("-", " "))
        self.assertEqual(mask_gift_card_code(norm), f"XXXX-XXXX-XXXX-{norm[-4:]}")

        pin = generate_gift_card_pin()
        pin_hash = hash_gift_card_pin(pin)
        self.assertTrue(verify_gift_card_pin(pin, pin_hash))
        self.assertFalse(verify_gift_card_pin("000000" if pin != "000000" else "111111", pin_hash))

        card, plaintext = issue_gift_card_internal(
            currency="INR",
            amount_minor=50000,
            source_id=f"iss-{uuid4().hex}",
            claimed_by=self.customer,
            pin=pin,
            key_ring=_KEY_RING_V1,
        )
        # Never stores plaintext code or PIN
        self.assertNotEqual(card.code_last4, plaintext)
        self.assertNotEqual(card.pin_hash, pin)
        self.assertEqual(card.code_key_version, 1)

        # Found under v1 AND after rotation under v2 (which retains v1)
        self.assertEqual(lookup_gift_card_by_code(plaintext, key_ring=_KEY_RING_V1).pk, card.pk)
        self.assertEqual(lookup_gift_card_by_code(plaintext, key_ring=_KEY_RING_V2).pk, card.pk)

    def test_feature_gates_fail_closed_by_default(self):
        with self.assertRaises(GiftCardError) as ctx:
            create_gift_card_purchase(
                purchaser=self.customer,
                currency="INR",
                amount_minor=10000,
                idempotency_key="gate-test",
            )
        self.assertEqual(ctx.exception.code, "gift_card_purchase_disabled")

        card, _ = issue_gift_card_internal(
            currency="INR",
            amount_minor=10000,
            source_id=f"iss-{uuid4().hex}",
            claimed_by=self.customer,
            key_ring=_KEY_RING_V1,
        )
        with self.assertRaises(GiftCardError) as ctx2:
            reserve_gift_card_balance(
                card_id=card.pk,
                customer=self.customer,
                amount_minor=5000,
                idempotency_key="res-gate",
            )
        self.assertEqual(ctx2.exception.code, "gift_card_redemption_disabled")

    def test_purchase_verified_activation_and_duplicate_prevention(self):
        purchase, reused = create_gift_card_purchase(
            purchaser=self.customer,
            currency="INR",
            amount_minor=100000,
            idempotency_key="pur-1",
            require_live_gate=False,
        )
        self.assertFalse(reused)
        # Idempotent replay
        purchase_again, reused2 = create_gift_card_purchase(
            purchaser=self.customer,
            currency="INR",
            amount_minor=100000,
            idempotency_key="pur-1",
            require_live_gate=False,
        )
        self.assertTrue(reused2)
        self.assertEqual(purchase_again.pk, purchase.pk)

        # Cannot activate without verified CAPTURED payment
        with self.assertRaises(GiftCardError) as ctx:
            activate_gift_card_from_purchase(purchase_id=purchase.pk, key_ring=_KEY_RING_V1)
        self.assertEqual(ctx.exception.code, "payment_not_verified")

        pay = self._make_captured_online_payment(100000, "INR")
        purchase.payment = pay
        purchase.save(update_fields=["payment", "updated_at"])

        card, code, already = activate_gift_card_from_purchase(
            purchase_id=purchase.pk, key_ring=_KEY_RING_V1
        )
        self.assertFalse(already)
        self.assertIsNotNone(code)
        self.assertEqual(card.status, GiftCardStatus.ACTIVE)
        self.assertEqual(card.available_balance_minor, 100000)

        # Second activation call returns same card without plaintext code or duplicate ledger row
        card2, code2, already2 = activate_gift_card_from_purchase(
            purchase_id=purchase.pk, key_ring=_KEY_RING_V1
        )
        self.assertTrue(already2)
        self.assertIsNone(code2)
        self.assertEqual(card2.pk, card.pk)
        self.assertEqual(GiftCardTransaction.objects.filter(gift_card=card).count(), 1)

    def test_partial_redemption_release_expiry_refund_and_reconciliation(self):
        card, _ = issue_gift_card_internal(
            currency="INR",
            amount_minor=100000,
            source_id=f"iss-{uuid4().hex}",
            claimed_by=self.customer,
            key_ring=_KEY_RING_V1,
        )

        # Reject wrong owner and currency mismatch
        with self.assertRaises(GiftCardError) as ctx_own:
            reserve_gift_card_balance(
                card_id=card.pk, customer=self.other_cust, amount_minor=1000,
                idempotency_key="bad-own", require_live_gate=False,
            )
        self.assertEqual(ctx_own.exception.code, "ownership_denied")

        with self.assertRaises(GiftCardError) as ctx_curr:
            reserve_gift_card_balance(
                card_id=card.pk, customer=self.customer, amount_minor=1000,
                currency="USD", idempotency_key="bad-curr", require_live_gate=False,
            )
        self.assertEqual(ctx_curr.exception.code, "currency_mismatch")

        # Partial reserve 40000, then release
        r1, _ = reserve_gift_card_balance(
            card_id=card.pk, customer=self.customer, amount_minor=40000,
            idempotency_key="r1", require_live_gate=False,
        )
        card.refresh_from_db()
        self.assertEqual((card.available_balance_minor, card.reserved_balance_minor), (60000, 40000))
        release_gift_card_reservation(reservation_id=r1.pk, reason="Checkout cancelled")
        card.refresh_from_db()
        self.assertEqual((card.available_balance_minor, card.reserved_balance_minor), (100000, 0))

        # Reserve 60000, consume -> 40000 remaining
        r2, _ = reserve_gift_card_balance(
            card_id=card.pk, customer=self.customer, amount_minor=60000,
            idempotency_key="r2", require_live_gate=False,
        )
        consume_gift_card_reservation(reservation_id=r2.pk)
        card.refresh_from_db()
        self.assertEqual((card.available_balance_minor, card.reserved_balance_minor, card.status), (40000, 0, GiftCardStatus.ACTIVE))

        # Reserve remaining 40000, consume -> DEPLETED
        r3, _ = reserve_gift_card_balance(
            card_id=card.pk, customer=self.customer, amount_minor=40000,
            idempotency_key="r3", require_live_gate=False,
        )
        consume_gift_card_reservation(reservation_id=r3.pk)
        card.refresh_from_db()
        self.assertEqual((card.available_balance_minor, card.reserved_balance_minor, card.status), (0, 0, GiftCardStatus.DEPLETED))

        # Refund restoration re-activates card
        card = restore_gift_card_balance(
            card_id=card.pk, amount_minor=25000,
            source_domain="order_refund", source_id="ref-1",
        )
        self.assertEqual((card.available_balance_minor, card.status), (25000, GiftCardStatus.ACTIVE))

        # Cannot exceed initial amount
        with self.assertRaises(GiftCardError) as ctx_cap:
            restore_gift_card_balance(
                card_id=card.pk, amount_minor=90000,
                source_domain="order_refund", source_id="ref-too-big",
            )
        self.assertEqual(ctx_cap.exception.code, "balance_cap_exceeded")

        # Reservation expiry batch job
        now = timezone.now()
        r_exp, _ = reserve_gift_card_balance(
            card_id=card.pk, customer=self.customer, amount_minor=5000,
            idempotency_key="r-exp", expires_at=now + timedelta(seconds=10),
            require_live_gate=False, now=now,
        )
        exp_res = expire_gift_card_reservations(now=now + timedelta(seconds=20))
        self.assertEqual(exp_res["expired_count"], 1)
        r_exp.refresh_from_db()
        self.assertEqual(r_exp.status, GiftCardReservationStatus.EXPIRED)

        # Ledger reconciliation invariant passes
        recon = reconcile_gift_card_balance(card.pk)
        self.assertTrue(recon["balanced"])
        self.assertTrue(recon["sequence_contiguous"])

    def test_suspend_reactivate_expiry_and_db_immutability_triggers(self):
        card, _ = issue_gift_card_internal(
            currency="INR",
            amount_minor=20000,
            source_id=f"iss-{uuid4().hex}",
            claimed_by=self.customer,
            expires_at=timezone.now() + timedelta(days=5),
            key_ring=_KEY_RING_V1,
        )
        card = suspend_gift_card(card_id=card.pk, reason="Suspected fraud review")
        self.assertEqual(card.status, GiftCardStatus.SUSPENDED)

        with self.assertRaises(GiftCardError):
            reserve_gift_card_balance(
                card_id=card.pk, customer=self.customer, amount_minor=1000,
                idempotency_key="while-susp", require_live_gate=False,
            )

        card = reactivate_gift_card(card_id=card.pk)
        self.assertEqual(card.status, GiftCardStatus.ACTIVE)

        # Expire card past deadline
        exp_info = expire_due_gift_cards(now=timezone.now() + timedelta(days=6))
        self.assertGreaterEqual(exp_info["expired_count"], 1)
        card.refresh_from_db()
        self.assertEqual(card.status, GiftCardStatus.EXPIRED)

        # DB trigger blocks UPDATE and DELETE on immutable ledger rows
        from django.db import transaction

        tx = GiftCardTransaction.objects.filter(gift_card=card).first()
        with self.assertRaises(ValidationError):
            tx.reason = "tamper"
            tx.save()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute("UPDATE gift_cards_giftcardtransaction SET reason = 'hack' WHERE id = %s", [tx.pk])
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute("DELETE FROM gift_cards_giftcardtransaction WHERE id = %s", [tx.pk])
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                with connection.cursor() as cur:
                    cur.execute("DELETE FROM gift_cards_giftcard WHERE id = %s", [card.pk])


# Gift Card Concurrency Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row-level locking")
class GiftCardConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            email=f"gc_conc_{uuid4().hex[:6]}@example.invalid",
            password=uuid4().hex,
            status="active",
        )
        self.card, _ = issue_gift_card_internal(
            currency="INR",
            amount_minor=10000,
            source_id=f"conc-{uuid4().hex}",
            claimed_by=self.customer,
            key_ring=_KEY_RING_V1,
        )

    def _fixture_teardown(self):
        with connection.cursor() as cur:
            # Disable immutable triggers solely inside disposable test teardown for cleanup.
            cur.execute("ALTER TABLE gift_cards_giftcardtransaction DISABLE TRIGGER gc_tx_immutable_guard")
            cur.execute("ALTER TABLE gift_cards_giftcard DISABLE TRIGGER gc_card_no_delete")
            cur.execute("DELETE FROM gift_cards_giftcardreservation WHERE gift_card_id = %s", [self.card.pk])
            cur.execute("DELETE FROM gift_cards_giftcardtransaction WHERE gift_card_id = %s", [self.card.pk])
            cur.execute("DELETE FROM gift_cards_giftcard WHERE id = %s", [self.card.pk])
            cur.execute("DELETE FROM accounts_user WHERE id = %s", [self.customer.pk])
            cur.execute("ALTER TABLE gift_cards_giftcard ENABLE TRIGGER gc_card_no_delete")
            cur.execute("ALTER TABLE gift_cards_giftcardtransaction ENABLE TRIGGER gc_tx_immutable_guard")

    def test_concurrent_double_spend_allows_exactly_one_reservation(self):
        barrier = threading.Barrier(2)
        outcomes: list[str] = []

        def worker(idx: int):
            from django.db import close_old_connections

            close_old_connections()
            try:
                barrier.wait(timeout=5)
                reserve_gift_card_balance(
                    card_id=self.card.pk,
                    customer=self.customer,
                    amount_minor=8000,
                    idempotency_key=f"conc-res-{idx}",
                    require_live_gate=False,
                )
                outcomes.append("RESERVED")
            except GiftCardError as exc:
                outcomes.append(exc.code)
            finally:
                close_old_connections()

        t1 = threading.Thread(target=worker, args=(1,))
        t2 = threading.Thread(target=worker, args=(2,))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        self.assertEqual(sorted(outcomes), ["RESERVED", "insufficient_balance"])
        recon = reconcile_gift_card_balance(self.card.pk)
        self.assertTrue(recon["balanced"])
        self.assertEqual(recon["card_available_minor"], 2000)
        self.assertEqual(recon["card_reserved_minor"], 8000)
