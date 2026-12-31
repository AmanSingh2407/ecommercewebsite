from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError

from payments.gateways.exceptions import GatewayError
from payments.services import PaymentError
from payments.webhooks import process_next_event


# Command
class Command(BaseCommand):
    help = "Process a bounded batch of signed Test Mode events using read-only provider verification."

    # CLI Arguments
    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=settings.PAYMENTS_RECONCILIATION_BATCH_SIZE)

    # Command Execution
    def handle(self, *args, **options):
        if not 1 <= options["limit"] <= 500:
            raise CommandError("Batch limit must be between 1 and 500.")
        count = 0
        try:
            while count < options["limit"] and process_next_event():
                count += 1
        except (GatewayError, PaymentError, DatabaseError):
            raise CommandError("Payment verification unavailable.") from None
        self.stdout.write(f"Events claimed: {count}")
