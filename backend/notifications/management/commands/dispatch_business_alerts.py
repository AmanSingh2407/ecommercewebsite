from django.core.management.base import BaseCommand, CommandError

from notifications.delivery import dispatch_alerts
from notifications.providers import DeliveryUnavailable


# Command
class Command(BaseCommand):
    help = "Dispatch authorized transactional alerts when explicitly enabled in deployment settings."

    # CLI Arguments
    def add_arguments(self, parser):
        parser.add_argument("--limit", default=25, type=int)

    # Command Execution
    def handle(self, *args, **options):
        try:
            count = dispatch_alerts(limit=options["limit"])
        except (DeliveryUnavailable, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Attempted {count} notification submissions.")
