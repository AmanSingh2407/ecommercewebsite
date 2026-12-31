"""Management command to expire due stock reservations safely."""

from django.core.management.base import BaseCommand

from inventory.services import expire_due_reservations


# Command
class Command(BaseCommand):
    """Expire ACTIVE StockReservation records whose expires_at timestamp has passed."""

    help = "Expire due active stock reservations and release held stock safely."

    # CLI Arguments
    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Optional maximum number of distinct inventories to process in this run.",
        )

    # Command Execution
    def handle(self, *args, **options):
        limit = options.get("limit")
        summary = expire_due_reservations(limit=limit)
        self.stdout.write(
            self.style.SUCCESS(
                "Expired {expired_count} reservation(s), released {released_quantity} unit(s) "
                "across {inventories_updated} inventory record(s).".format(**summary)
            )
        )
