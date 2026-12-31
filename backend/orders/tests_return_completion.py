from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from inventory.models import StockMovement

from . import return_restock_services as stock, return_services as returns
from .models import Order, ReturnRequest, VendorSubOrder
from .return_access import ReturnError


# Return Restock Tests
class ReturnRestockTests(SimpleTestCase):
    def setUp(self):
        self.actor = User(pk=1)
        order_id, vendor_id, warehouse_id = uuid4(), uuid4(), uuid4()
        order = SimpleNamespace(checkout_session_id=uuid4())
        sub = SimpleNamespace(pk=uuid4(), order_id=order_id, order=order,
                              vendor_id=vendor_id, warehouse_id=warehouse_id)
        self.request = SimpleNamespace(status="PARTIALLY_ACCEPTED", suborder=sub, reverse_shipments=object())
        self.hold = SimpleNamespace(
            status="CONSUMED", quantity=3, inventory_id=uuid4(),
            reference_type=stock.CHECKOUT_REFERENCE_TYPE, reference_id=str(order.checkout_session_id),
        )
        item = SimpleNamespace(suborder_id=sub.pk, order_id=order_id, offer_id=uuid4(),
                               stock_reservation=self.hold, quantity=3)
        self.inspection = SimpleNamespace(pk=uuid4(), accepted_quantity=1, received_quantity=2,
                                          disposition="RESTOCKABLE",
                                          item=SimpleNamespace(approved_quantity=3, order_item=item))
        self.inventory = SimpleNamespace(pk=self.hold.inventory_id)
        self.movement = StockMovement(inventory_id=self.hold.inventory_id, quantity=1)
        self.admin = self.enterContext(patch.object(stock, "admin", return_value=self.actor))
        self.enterContext(patch.object(stock, "locked", return_value=self.request))
        self.one = self.enterContext(patch.object(stock, "one", side_effect=[
            self.inspection, object(), self.inventory, self.inspection,
        ]))
        self.enterContext(patch.object(stock.Inventory.objects, "select_for_update"))
        self.prior = self.enterContext(patch.object(stock.StockMovement.objects, "filter"))
        self.apply = self.enterContext(patch.object(stock, "restock_returned_items",
                                                   return_value=(self.inventory, self.movement)))
        self.ids = dict(request_id=uuid4(), item_id=uuid4())

    def restock(self):
        return stock.restock_return_line.__wrapped__(actor=self.actor, **self.ids)

    def test_only_accepted_units_are_written_once(self):
        self.prior.side_effect = [[], [self.movement]]
        self.assertIs(self.restock(), self.movement)
        self.assertIs(self.restock(), self.movement)
        self.assertEqual(self.one.call_args_list[1].kwargs["warehouse_id"], self.request.suborder.warehouse_id)
        self.apply.assert_called_once_with(
            inventory=self.inventory, quantity=1, reference_type="RETURN_INSPECTION",
            reference_id=str(self.inspection.pk), changed_by=self.actor, allow_marketplace=True,
        )
        self.assertEqual(self.admin.call_args_list[0].args[1], "inventory.offer.manage")
        self.assertEqual(self.admin.call_args_list[1].args[1], "orders.return.inspect")

    def test_requires_finalized_inspection_and_consumed_original_stock(self):
        self.request.status = "RECEIVED"
        with self.assertRaisesRegex(ReturnError, "invalid_transition"):
            self.restock()
        self.request.status = "PARTIALLY_ACCEPTED"
        self.one.side_effect = None
        self.one.return_value = self.inspection
        self.inspection.disposition = "QUARANTINE"
        with self.assertRaisesRegex(ReturnError, "restock_ineligible"):
            self.restock()
        self.inspection.disposition = "RESTOCKABLE"
        self.hold.status = "RELEASED"
        with self.assertRaisesRegex(ReturnError, "restock_evidence_unavailable"):
            self.restock()
        self.apply.assert_not_called()

    def test_conflicting_movement_blocks_replay(self):
        self.movement.quantity = 2
        self.prior.return_value = [self.movement]
        with self.assertRaisesRegex(ReturnError, "return_conflict"):
            self.restock()
        self.apply.assert_not_called()


# Return Refund Read Tests
class ReturnRefundReadTests(SimpleTestCase):
    def test_ceiling_uses_captured_line_amounts_and_rounds_down(self):
        line = dict(accepted_quantity=1, approved_quantity=2, order_item__quantity=3,
                    order_item__line_subtotal=Decimal("10.01"), order_item__line_tax=Decimal("2.00"))
        self.assertEqual(returns.snapshot_refund_caps(line), {
            "product_ceiling": Decimal("3.33"), "tax_ceiling": Decimal("0.66"),
        })
        self.assertIsNone(returns.snapshot_refund_caps(dict(line, accepted_quantity=3)))
        self.assertIsNone(returns.snapshot_refund_caps(dict(line, accepted_quantity=None)))

    def test_refunds_query_is_bound_to_return_order_and_suborder(self):
        order = Order()
        sub = VendorSubOrder(order=order, currency="INR")
        request = ReturnRequest(suborder=sub)
        rows = returns._return_refunds(request)
        sql, values = rows.query.sql_with_params()
        self.assertIn('"payments_refund"."return_request_id"', sql)
        self.assertIn('"payments_payment"."order_id"', sql)
        self.assertIn("RETURN", values)
        self.assertIn(str(request.pk), values)
        self.assertIn(order.pk.hex, values)

    @override_settings(MARKETPLACE_RETURNS_ENABLED=True, CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    })
    def test_vendor_and_customer_reads_preserve_not_found_boundary(self):
        user = User(pk=1)
        api = APIClient()
        api.force_authenticate(user)
        for mode, guard in (("vendor", "vendor_id"), ("orders/marketplace", "customer")):
            with patch(f"orders.return_access.{guard}", return_value=user), patch.object(
                returns, f"_{'vendor' if mode == 'vendor' else 'customer'}_requests"
            ) as scope:
                scope.return_value.filter.return_value.first.return_value = None
                response = api.get(f"/api/v1/{mode}/returns/{uuid4()}/refunds/")
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.data["error_code"], "not_found")
                self.assertEqual(response["Cache-Control"], "private, no-store")
