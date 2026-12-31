from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from accounts.models import User
from vendors.models import Vendor, VendorMembership
from . import return_services as returns
from .return_access import ReturnError
from .return_eligibility import historical_policy
from .return_evidence_services import _validate


# Return Service Tests
class ReturnServiceTests(SimpleTestCase):
    def test_payload_rejects_duplicate_lines_and_protected_values(self):
        line = {"order_item_id": uuid4(), "quantity": 1}
        for rows in ([line, line], [dict(line, quantity=True)], [dict(line, quantity=0)],
                     [dict(line, approved_quantity=1)], [dict(line, refund_amount=100)],
                     [dict(line, warehouse_id=uuid4())]):
            with self.assertRaises(ReturnError):
                returns._payload(rows, uuid4())

    @override_settings(RETURN_ITEM_POLICIES={})
    def test_missing_policy(self):
        with self.assertRaisesRegex(ReturnError, "policy_unavailable"):
            historical_policy(uuid4(), timezone.now())

    def test_historical_restrictions_and_deadline(self):
        pk = uuid4()
        at = timezone.now()
        rule = dict(version="fixture", product_allowed=True, category_allowed=True,
                    deadline=(at - timedelta(seconds=1)).isoformat(), reason_codes=["test"])
        with self.settings(RETURN_ITEM_POLICIES={str(pk): rule}):
            self.assertEqual(historical_policy(pk, at)[1], "window_closed")
            rule.update(deadline=None, category_allowed=False)
            self.assertEqual(historical_policy(pk, at)[1], "restricted_item")
            rule.update(category_allowed=True, product_allowed=False)
            self.assertEqual(historical_policy(pk, at)[1], "restricted_item")

    def test_vendor_requires_explicit_permission(self):
        with patch("orders.return_access.orders._require_vendor_owner") as owner:
            user = User(pk=1, is_superuser=False)
            member = VendorMembership(vendor=Vendor(status="ACTIVE"), role="OWNER")
            owner.return_value = user, member
            with patch("orders.return_access.has_permission", return_value=False):
                with self.assertRaisesRegex(ReturnError, "access_denied"):
                    returns.list_vendor_returns(actor=user)
            member.vendor.status = "SUSPENDED"
            with patch("orders.return_access.has_permission", return_value=True):
                with self.assertRaisesRegex(ReturnError, "access_denied"):
                    returns.list_vendor_returns(actor=user)

    def test_evidence_requires_image_bytes(self):
        with self.assertRaisesRegex(ReturnError, "invalid_evidence"):
            _validate(b"not an image", "sample.png", "image/png")
