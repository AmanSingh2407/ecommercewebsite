from datetime import datetime, timedelta, UTC
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from accounts.models import User
from orders.marketplace_services import MarketplaceOrderError
from . import events, providers, ticket_services as service
from .models import AlertKind, SupportTicket, TicketMessage


# Ticket Tests
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class TicketTests(SimpleTestCase):
    def setUp(self):
        self.user = User(pk=1)
        self.vendor = uuid4()
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def test_vendor_and_customer_predicates_mask_foreign_ticket(self):
        ticket = uuid4()
        for prefix, scope in (("support", {"customer_id": 1}), ("vendor/support", {"vendor_id": self.vendor})):
            with patch.object(service, "scope_for", return_value=(self.user, scope)),                  patch.object(SupportTicket.objects, "filter") as rows:
                rows.return_value.first.return_value = None
                result = self.api.get(f"/api/v1/{prefix}/tickets/{ticket}/")
                self.assertEqual(result.status_code, 404)
                rows.assert_called_once_with(pk=ticket, **scope)
                self.assertEqual(result["Cache-Control"], "private, no-store")

    def test_status_only_admin_and_granular_permissions(self):
        base = f"/api/v1/admin/support/tickets/{uuid4()}/"
        with patch.object(service.access, "_require_admin_perm",
                          side_effect=MarketplaceOrderError("denied")) as guard:
            self.assertEqual(self.api.post(base+"status/", {"target": "CLOSED"}, format="json").status_code, 403)
        guard.assert_called_once_with(self.user, "support.ticket.manage")
        self.assertEqual(self.api.post(f"/api/v1/support/tickets/{uuid4()}/status/", {}).status_code, 404)

    def test_initial_message_and_status_are_controlled(self):
        ticket = SupportTicket(customer_id=1, status="OPEN")
        with patch.object(SupportTicket.objects, "create", return_value=ticket),              patch.object(TicketMessage.objects, "create") as create:
            service.open_ticket.__wrapped__(actor=self.user, scope={"customer_id": 1},
                                           category="ORDER", subject="Item", body="Question")
            create.assert_called_once_with(ticket=ticket, author=self.user, body="Question")
        with patch.object(service, "find_ticket", return_value=ticket),              patch.object(ticket, "save") as save:
            with self.assertRaises(ValidationError):
                service.change_status.__wrapped__(scope={}, ticket_id=ticket.pk, target="CLOSED")
            save.assert_not_called()
            service.change_status.__wrapped__(scope={}, ticket_id=ticket.pk, target="IN_PROGRESS")
            self.assertEqual(ticket.status, "IN_PROGRESS")

    def test_attachment_checks_ticket_before_storage(self):
        ticket = SupportTicket(status="CLOSED")
        with patch.object(service, "find_ticket", return_value=ticket),              patch.object(service, "preserve_and_scan_private_document") as pipeline:
            with self.assertRaises(ValidationError):
                service.attach(actor=self.user, scope={"customer_id": 1}, ticket_id=ticket.pk, upload=object())
            pipeline.assert_not_called()


# Alert Tests
class AlertTests(SimpleTestCase):
    def test_collector_deduplicates_across_overlapping_runs(self):
        now = timezone.now()
        source = (AlertKind.RETURN_APPROVED, uuid4(), now, {"customer_id": 7})
        with patch.object(events, "candidates", return_value=[source]),              patch.object(events.BusinessAlert.objects, "get_or_create") as save:
            save.side_effect = [(object(), True), (object(), False)]
            self.assertEqual(events.collect_alerts(now-timedelta(minutes=1), now), 1)
            self.assertEqual(events.collect_alerts(now-timedelta(minutes=1), now), 0)
            self.assertEqual(save.call_args_list[0], save.call_args_list[1])

    def test_provider_configuration_disabled_and_otp_never_appears_in_repr(self):
        with self.assertRaises(providers.DeliveryUnavailable):
            providers.prepare_otp_request(channel="SMS", recipient="+919000000001", code="123456")
        with self.settings(COM_NOTIFICATION_DELIVERY_ENABLED=True, COM_NOTIFICATION_PROVIDERS={
            "msg91_key": "fixture-token", "sms_templates": {"OTP": "fixture-template"},
        }):
            req = providers.prepare_otp_request(channel="SMS", recipient="+919000000001", code="123456")
        self.assertEqual(req.body["recipients"], [{"mobiles": "919000000001", "OTP": "123456"}])
        for secret in ("123456", "fixture-token", "919000000001"):
            self.assertNotIn(secret, repr(req))

    def test_unreleased_payout_has_no_delivery_template_even_when_configured(self):
        with self.settings(COM_NOTIFICATION_DELIVERY_ENABLED=True, COM_NOTIFICATION_PROVIDERS={
            "business_channels": {"PAYOUT_RELEASED": ["EMAIL"]},
        }):
            with self.assertRaises(providers.DeliveryUnavailable):
                providers.prepare_business_request(SimpleNamespace(kind=AlertKind.PAYOUT_RELEASED), "EMAIL")
