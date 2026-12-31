"""Targeted PostgreSQL API & security tests for FE-1F Phase 2 Customer Gift Card APIs."""

from __future__ import annotations

from datetime import timedelta
from unittest import skipUnless
from uuid import uuid4

from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from accounts.models import User
from core.security.blind_index import IndexPurpose, LookupKeyRing
from gift_cards.codes import generate_gift_card_pin
from gift_cards.models import GiftCardStatus
from gift_cards.services import (
    issue_gift_card_internal,
    reserve_gift_card_balance,
    suspend_gift_card,
)

BASE_URL = "/api/v1/gift-cards/"
_TEST_KEY_SPEC = "1:CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC="
_TEST_RING = LookupKeyRing.from_env_spec(IndexPurpose.GIFT_CARD_CODE, _TEST_KEY_SPEC, current_version=1)


def _auth_client(user: User) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


# Gift Card Feature Gate Tests
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity constraints")
class GiftCardFeatureGateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cust = User.objects.create_user(
            email="gc_api_gate@example.invalid", password=uuid4().hex, status="active"
        )

    def test_all_endpoints_return_404_when_gift_cards_disabled(self):
        client = _auth_client(self.cust)
        uid = uuid4()
        self.assertEqual(client.get(BASE_URL).status_code, 404)
        self.assertEqual(client.get(f"{BASE_URL}{uid}/").status_code, 404)
        self.assertEqual(client.get(f"{BASE_URL}{uid}/transactions/").status_code, 404)
        self.assertEqual(client.get(f"{BASE_URL}purchases/").status_code, 404)
        self.assertEqual(client.get(f"{BASE_URL}purchases/{uid}/").status_code, 404)
        self.assertEqual(
            client.post(f"{BASE_URL}purchase/", {"currency": "INR", "amount_minor": 10000}, format="json").status_code,
            404,
        )
        self.assertEqual(
            client.post(f"{BASE_URL}balance/", {"code": "0123456789ABCDEFGHJK"}, format="json").status_code,
            404,
        )
        self.assertEqual(
            client.post(
                f"{BASE_URL}redeem/",
                {"amount_minor": 1000, "currency": "INR", "code": "0123456789ABCDEFGHJK"},
                format="json",
            ).status_code,
            404,
        )


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL integrity constraints")
@override_settings(
    GIFT_CARDS_ENABLED=True,
    GIFT_CARD_LIVE_PURCHASE_ENABLED=False,
    GIFT_CARD_LIVE_REDEMPTION_ENABLED=False,
    GIFT_CARD_LOOKUP_KEYS=_TEST_KEY_SPEC,
    GIFT_CARD_LOOKUP_ACTIVE_VERSION=1,
    CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}},
)
# Gift Card Customer API Tests
class GiftCardCustomerAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice = User.objects.create_user(
            email="gc_alice@example.invalid", password=uuid4().hex, status="active", first_name="Alice"
        )
        cls.bob = User.objects.create_user(
            email="gc_bob@example.invalid", password=uuid4().hex, status="active", first_name="Bob"
        )
        cls.alice_pin = generate_gift_card_pin()
        cls.alice_card, cls.alice_code = issue_gift_card_internal(
            currency="INR",
            amount_minor=50000,
            source_id=f"api-alice-{uuid4().hex}",
            claimed_by=cls.alice,
            pin=cls.alice_pin,
            key_ring=_TEST_RING,
        )
        reserve_gift_card_balance(
            card_id=cls.alice_card.pk,
            customer=cls.alice,
            amount_minor=15000,
            idempotency_key="api-alice-hold",
            require_live_gate=False,
        )
        cls.alice_card.refresh_from_db()

        cls.expired_card, cls.expired_code = issue_gift_card_internal(
            currency="INR",
            amount_minor=20000,
            source_id=f"api-exp-{uuid4().hex}",
            claimed_by=cls.alice,
            expires_at=timezone.now() - timedelta(minutes=5),
            key_ring=_TEST_RING,
        )
        cls.susp_card, cls.susp_code = issue_gift_card_internal(
            currency="INR",
            amount_minor=20000,
            source_id=f"api-susp-{uuid4().hex}",
            claimed_by=cls.alice,
            key_ring=_TEST_RING,
        )
        suspend_gift_card(card_id=cls.susp_card.pk, reason="Internal fraud review note")

        cls.bob_card, cls.bob_code = issue_gift_card_internal(
            currency="INR",
            amount_minor=30000,
            source_id=f"api-bob-{uuid4().hex}",
            claimed_by=cls.bob,
            key_ring=_TEST_RING,
        )

    def setUp(self):
        cache.clear()

    def test_auth_required_and_cross_customer_isolation(self):
        anon = APIClient()
        self.assertEqual(anon.get(BASE_URL).status_code, 401)

        alice_c = _auth_client(self.alice)
        listed = alice_c.get(BASE_URL)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed["Cache-Control"], "private, no-store")
        ids = {row["id"] for row in listed.data["results"]}
        self.assertEqual(ids, {str(self.alice_card.pk), str(self.expired_card.pk), str(self.susp_card.pk)})
        self.assertNotIn(str(self.bob_card.pk), ids)

        # Sensitive fields never leaked
        forbidden = {
            "code_blind_index", "code_key_version", "pin_hash",
            "suspension_reason", "original_purchaser", "code",
        }
        for row in listed.data["results"]:
            self.assertTrue(forbidden.isdisjoint(set(row.keys())))
            self.assertTrue(row["masked_code"].startswith("XXXX-XXXX-XXXX-"))

        # Cross-customer detail and transaction access return 404
        self.assertEqual(alice_c.get(f"{BASE_URL}{self.bob_card.pk}/").status_code, 404)
        self.assertEqual(alice_c.get(f"{BASE_URL}{self.bob_card.pk}/transactions/").status_code, 404)

    def test_detail_and_transaction_history(self):
        alice_c = _auth_client(self.alice)
        detail = alice_c.get(f"{BASE_URL}{self.alice_card.pk}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["available_balance_minor"], 35000)
        self.assertEqual(detail.data["reserved_balance_minor"], 15000)

        txs = alice_c.get(f"{BASE_URL}{self.alice_card.pk}/transactions/")
        self.assertEqual(txs.status_code, 200)
        self.assertEqual(txs.data["count"], 2)
        self.assertEqual([t["tx_type"] for t in txs.data["results"]], ["RESERVE", "ISSUE_ACTIVATE"])
        # Internal actor/source fields omitted
        for row in txs.data["results"]:
            self.assertNotIn("actor_id", row)
            self.assertNotIn("source_domain", row)
            self.assertNotIn("source_id", row)

    def test_balance_check_valid_expired_suspended_wrong_pin_and_other_owner(self):
        alice_c = _auth_client(self.alice)

        # Valid active card with correct PIN
        ok = alice_c.post(
            f"{BASE_URL}balance/",
            {"code": self.alice_code, "pin": self.alice_pin},
            format="json",
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.data["available_balance_minor"], 35000)
        self.assertEqual(ok.data["reserved_balance_minor"], 15000)
        self.assertTrue(ok.data["is_usable"])
        self.assertFalse(ok.data["live_redemption_enabled"])

        # Expired card reported accurately as EXPIRED & not usable
        exp = alice_c.post(f"{BASE_URL}balance/", {"code": self.expired_code}, format="json")
        self.assertEqual(exp.status_code, 200)
        self.assertEqual(exp.data["status"], GiftCardStatus.EXPIRED)
        self.assertFalse(exp.data["is_usable"])

        # Suspended card reported as SUSPENDED without leaking internal suspension_reason
        susp = alice_c.post(f"{BASE_URL}balance/", {"code": self.susp_code}, format="json")
        self.assertEqual(susp.status_code, 200)
        self.assertEqual(susp.data["status"], GiftCardStatus.SUSPENDED)
        self.assertFalse(susp.data["is_usable"])
        self.assertNotIn("suspension_reason", susp.data)

        # Wrong PIN, invalid code, and another customer's card return identical masked 404
        wrong_pin = alice_c.post(
            f"{BASE_URL}balance/",
            {"code": self.alice_code, "pin": "000000" if self.alice_pin != "000000" else "111111"},
            format="json",
        )
        bad_code = alice_c.post(
            f"{BASE_URL}balance/",
            {"code": "0000-0000-0000-0000-0000"},
            format="json",
        )
        bob_probe = alice_c.post(f"{BASE_URL}balance/", {"code": self.bob_code}, format="json")
        for r in (wrong_pin, bad_code, bob_probe):
            self.assertEqual(r.status_code, 404)
            self.assertEqual(r.data["error_code"], "gift_card_unavailable")

    def test_purchase_and_redeem_fail_closed_when_live_flags_false(self):
        alice_c = _auth_client(self.alice)
        pur = alice_c.post(
            f"{BASE_URL}purchase/",
            {"currency": "INR", "amount_minor": 50000},
            format="json",
            HTTP_IDEMPOTENCY_KEY="p-blocked-1",
        )
        self.assertEqual(pur.status_code, 409)
        self.assertEqual(pur.data["error_code"], "gift_card_purchase_disabled")

        # Client-supplied balance/status rejected by strict serializer
        tamper = alice_c.post(
            f"{BASE_URL}purchase/",
            {"currency": "INR", "amount_minor": 50000, "status": "ACTIVATED"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="p-tamper-1",
        )
        self.assertEqual(tamper.status_code, 400)

        red = alice_c.post(
            f"{BASE_URL}redeem/",
            {"card_id": str(self.alice_card.pk), "amount_minor": 5000, "currency": "INR"},
            format="json",
        )
        self.assertEqual(red.status_code, 409)
        self.assertEqual(red.data["error_code"], "gift_card_redemption_disabled")

    @override_settings(GIFT_CARD_LIVE_PURCHASE_ENABLED=True)
    def test_purchase_idempotency_conflict_and_history_isolation(self):
        alice_c = _auth_client(self.alice)
        bob_c = _auth_client(self.bob)

        r1 = alice_c.post(
            f"{BASE_URL}purchase/",
            {"currency": "INR", "amount_minor": 25000},
            format="json",
            HTTP_IDEMPOTENCY_KEY="idem-abc-1",
        )
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r1.data["status"], "PENDING_PAYMENT")
        self.assertTrue(r1.data["payment_required"])

        # Replay returns 200 with same purchase ID
        r2 = alice_c.post(
            f"{BASE_URL}purchase/",
            {"currency": "INR", "amount_minor": 25000},
            format="json",
            HTTP_IDEMPOTENCY_KEY="idem-abc-1",
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.data["id"], r1.data["id"])

        # Same idempotency key with different amount returns 409
        conflict = alice_c.post(
            f"{BASE_URL}purchase/",
            {"currency": "INR", "amount_minor": 99000},
            format="json",
            HTTP_IDEMPOTENCY_KEY="idem-abc-1",
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.data["error_code"], "idempotency_conflict")

        # Bob cannot view Alice's purchase
        self.assertEqual(bob_c.get(f"{BASE_URL}purchases/{r1.data['id']}/").status_code, 404)
        self.assertEqual(alice_c.get(f"{BASE_URL}purchases/").data["count"], 1)

    @override_settings(
        GIFT_CARD_LIVE_REDEMPTION_ENABLED=True,
    )
    def test_standalone_redeem_without_checkout_session_is_blocked(self):
        alice_c = _auth_client(self.alice)
        resp = alice_c.post(
            f"{BASE_URL}redeem/",
            {"card_id": str(self.alice_card.pk), "amount_minor": 5000, "currency": "INR"},
            format="json",
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data["error_code"], "checkout_session_required")
        self.alice_card.refresh_from_db()
        self.assertEqual(self.alice_card.available_balance_minor, 35000)

    @override_settings(
        CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "gc-lookup-throt"}},
    )
    def test_balance_lookup_throttling_returns_429(self):
        cache.clear()
        alice_c = _auth_client(self.alice)
        for _ in range(5):
            r = alice_c.post(
                f"{BASE_URL}balance/",
                {"code": "0000-0000-0000-0000-0000"},
                format="json",
            )
            self.assertEqual(r.status_code, 404)
        r_limit = alice_c.post(
            f"{BASE_URL}balance/",
            {"code": "0000-0000-0000-0000-0000"},
            format="json",
        )
        self.assertEqual(r_limit.status_code, 429)
