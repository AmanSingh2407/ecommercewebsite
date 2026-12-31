from datetime import datetime, timedelta, UTC
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase, override_settings
from django.urls import resolve
from rest_framework.test import APIClient

from orders.models import VendorSubOrder
from . import courier_services as courier, fulfillment_services as fs, shiprocket
from .models import Shipment, ShipmentEventSource, ShipmentStatus
from .packing_slip import packing_slip


def payload(*, status=7):
    now = datetime.now(UTC) - timedelta(minutes=2)
    return {
        "awb": "TEST-AWB", "current_status_id": 8, "shipment_status_id": status, "sr_order_id": 14,
        "pickup_address_id": 21, "is_return": 0, "date": now.strftime(shiprocket.SCAN_FORMAT),
        "current_timestamp": now.strftime(shiprocket.SENT_FORMAT),
    }


@override_settings(SHIPROCKET_TRACKING_ENABLED=True, SHIPROCKET_ACCOUNTS={
    "test-carrier": {"webhook_token": "synthetic-token-" * 3, "scan_timezone": "UTC"},
})
# Shiprocket Tests
class ShiprocketTests(SimpleTestCase):
    url = "/api/v1/shipping/courier/events/test-carrier/"

    def test_disabled_and_unauthenticated_webhooks_reject_before_ingest(self):
        api = APIClient()
        with patch.object(courier, "ingest_notice") as ingest:
            with self.settings(SHIPROCKET_TRACKING_ENABLED=False):
                self.assertEqual(api.post(self.url, {}, format="json").status_code, 404)
            for token in ("", "wrong"):
                self.assertEqual(api.post(self.url, {}, format="json", HTTP_X_API_KEY=token).status_code, 403)
            ingest.assert_not_called()

    def test_webhook_checks_json_and_rejects_duplicate_keys(self):
        api = APIClient()
        key = {"HTTP_X_API_KEY": "synthetic-token-" * 3}
        with patch.object(courier, "ingest_notice") as ingest:
            response = api.post(self.url, '{"awb":"ONE","awb":"TWO"}', content_type="application/json", **key)
            self.assertEqual(response.status_code, 400)
            ingest.assert_not_called()
            self.assertEqual(api.post(self.url, payload(), format="json", **key).status_code, 200)
            self.assertEqual(ingest.call_args.kwargs["account"], "test-carrier")

    def test_shipment_status_uses_correct_field_and_skips_reverse_or_test_pings(self):
        body = payload()
        zone = ZoneInfo("UTC")
        self.assertEqual(shiprocket.parse_tracking_webhook(body, zone).status_id, 7)
        self.assertIsNone(shiprocket.parse_tracking_webhook({**body, "is_return": 1}, zone))
        self.assertIsNone(shiprocket.parse_tracking_webhook({"awb": "123456", "shipment_status_id": 7}, zone))
        self.assertIsNone(shiprocket.parse_tracking_webhook({**body, "shipment_status_id": 1200}, zone))
        self.assertEqual(shiprocket.assignment_request(321)[2], {"shipment_id": 321, "is_return": 0})

    def test_deduplication_is_scoped_to_bound_shipment_and_conflict_fails(self):
        zone = ZoneInfo("UTC")
        body = payload()
        update = shiprocket.parse_tracking_webhook(body, zone)
        with patch.object(courier.CourierShipmentLink.objects, "filter") as links,              patch.object(courier.CourierTrackingNotice.objects, "get_or_create") as write:
            link = links.return_value.first.return_value
            write.return_value = SimpleNamespace(occurred_at=update.occurred_at, status_id=7), False
            courier.ingest_notice(account="test-carrier", payload=body, zone=zone)
            links.assert_called_once_with(pickup__account="test-carrier", pickup__provider_pickup_id=21,
                                          awb="TEST-AWB", provider_order_id=14)
            write.assert_called_once_with(link=link, provider_sent_at=update.sent_at,
                                          defaults={"occurred_at": update.occurred_at, "status_id": 7})
            with self.assertRaisesRegex(fs.ShipmentError, "Conflicting replay"):
                courier.ingest_notice(account="test-carrier", payload={**body, "shipment_status_id": 17}, zone=zone)

    def test_sync_reuses_trusted_lifecycle_and_never_replays_a_scan(self):
        occurrence = datetime.now(UTC)
        shipment = Shipment(carrier_code="shiprocket", awb_number="TEST-AWB")
        notice = SimpleNamespace(link=SimpleNamespace(awb="TEST-AWB",
                                      pickup=SimpleNamespace(account="test-carrier")),
                                 occurred_at=occurrence, status_id=7)
        event = object()
        with (
            patch.object(fs, "_lock_shipment_hierarchy", return_value=(None, None, None, None, shipment)),
            patch.object(type(shipment), "events") as timeline,
            patch.object(courier.CourierTrackingNotice.objects, "select_related") as notices,
            patch.object(courier.ShipmentEvent.objects, "filter") as previous,
            patch.object(fs, "record_shipment_event", return_value=(shipment, event, True, {})) as apply,
        ):
            timeline.order_by.return_value.values_list.return_value.first.return_value = None
            notices.return_value.filter.return_value.first.return_value = notice
            previous.return_value.first.side_effect = [None, event]
            args = dict(actor=object(), shipment_id=shipment.pk, notice_id=uuid4())
            self.assertIs(courier.sync_notice.__wrapped__(**args), event)
            self.assertIs(courier.sync_notice.__wrapped__(**args), event)
            apply.assert_called_once()
            self.assertEqual(apply.call_args.kwargs["new_status"], ShipmentStatus.DELIVERED)
            self.assertTrue(apply.call_args.kwargs["carrier_verified"])


# Dispatch Tests
class DispatchTests(SimpleTestCase):
    def test_pickup_warehouse_requires_original_active_vendor_site_and_complete_address(self):
        sub = VendorSubOrder(warehouse_id=uuid4(), vendor_id=uuid4(), order_id=uuid4())
        with patch.object(fs.Warehouse.objects, "select_for_update") as warehouse,              patch.object(fs.OrderAddress.objects, "filter") as address:
            query = warehouse.return_value
            row = query.filter.return_value.values.return_value
            row.first.return_value = None
            with self.assertRaisesRegex(fs.ShipmentError, "pickup warehouse"):
                fs._validate_dispatch_origin(sub)
            query.filter.assert_called_once_with(pk=sub.warehouse_id, vendor_id=sub.vendor_id,
                                                 state="ACTIVE", pickup=True)
            row.first.return_value = {"address_line1": b"fixture"}
            address.return_value.values.return_value.first.return_value = {"postal_code": ""}
            with self.assertRaisesRegex(fs.ShipmentError, "shipping address"):
                fs._validate_dispatch_origin(sub)

    def test_manual_delivery_rejected_before_scope_or_database_access(self):
        with self.assertRaisesRegex(fs.ShipmentError, "trusted carrier"):
            fs.record_shipment_event.__wrapped__(
                shipment_id=uuid4(), new_status=ShipmentStatus.DELIVERED, event_source=ShipmentEventSource.MANUAL,
                occurred_at=datetime.now(UTC), actor=object(),
            )

    def test_duplicate_line_rejected_without_allocating(self):
        item = uuid4()
        with self.assertRaisesRegex(fs.ShipmentError, "Duplicate"):
            fs.create_shipment.__wrapped__(
                suborder_id=uuid4(), items=[(item, 1), (item, 1)], idempotency_key="test", actor=object())

    def test_packing_pdf_is_generated_from_allocated_quantity(self):
        sub = SimpleNamespace(order=SimpleNamespace(order_number="ORDER-TEST"), suborder_number="SUB-TEST")
        shipment = SimpleNamespace(suborder=sub, warehouse_id=uuid4(), shipment_number="SHIP-TEST", status="CREATED")
        item = SimpleNamespace(order_item=SimpleNamespace(product_name="<Product> & Co", seller_sku="SKU",
                               variant_sku=""), quantity=2)
        self.assertTrue(packing_slip(shipment, [item]).startswith(b"%PDF-"))
        self.assertEqual(resolve(f"/api/v1/vendor/shipments/{uuid4()}/packing-slip/").url_name,
                         "mkt-vendor-packing-slip")

    def test_vendor_shipment_lookup_masks_foreign_ids(self):
        ident = uuid4()
        vendor = uuid4()
        with patch.object(fs, "_require_vendor_owner", return_value=(None, SimpleNamespace(vendor_id=vendor))),              patch.object(Shipment.objects, "filter") as rows:
            rows.return_value.select_related.return_value.first.return_value = None
            with self.assertRaisesRegex(fs.ShipmentError, "Shipment not found"):
                fs.get_shipment(actor=object(), shipment_id=ident)
            rows.assert_called_once_with(pk=ident, suborder__vendor_id=vendor)
