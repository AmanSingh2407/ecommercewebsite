"""Run the COM-1 ticket and collector smoke tests on disposable PostgreSQL."""
from datetime import timedelta
from unittest import skipUnless

from django.db import connection
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import NotFound

from accounts.models import User
from . import events, ticket_services


# Ticket Database Tests
@skipUnless(connection.vendor == "postgresql", "Requires repository PostgreSQL migrations")
class TicketDatabaseTests(TestCase):
    databases = {"default"} if connection.vendor == "postgresql" else set()

    def test_thread_persists_and_cross_customer_lookup_fails(self):
        user = User.objects.create(email="customer@example.invalid")
        other = User.objects.create(email="other@example.invalid")
        scope = {"customer_id": user.pk}
        ticket = ticket_services.open_ticket(actor=user, scope=scope,
                                             category="ORDER", subject="Delivery", body="Where is it?")
        self.assertEqual(ticket.messages.get().author_id, user.pk)
        with self.assertRaises(NotFound):
            ticket_services.find_ticket({"customer_id": other.pk}, ticket.pk)
        ticket_services.change_status(scope={}, ticket_id=ticket.pk, target="IN_PROGRESS")
        message = ticket_services.reply(actor=other, scope={}, ticket_id=ticket.pk, admin=True, body="We are checking.")
        self.assertTrue(message.admin_reply)
        self.assertEqual(ticket.messages.count(), 2)

    def test_collector_queries_match_live_schema_and_empty_evidence_generates_nothing(self):
        now = timezone.now()
        self.assertEqual(events.collect_alerts(now - timedelta(minutes=5), now), 0)
