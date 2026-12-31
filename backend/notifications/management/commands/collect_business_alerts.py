from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_datetime

from notifications.events import collect_alerts


# Command
class Command(BaseCommand):
    help = "Collect committed marketplace notification evidence for a bounded ISO 8601 window. No delivery."

    # CLI Arguments
    def add_arguments(self, parser):
        parser.add_argument("--start", required=True)
        parser.add_argument("--end", required=True)

    # Command Execution
    def handle(self, *args, **options):
        try:
            created = collect_alerts(parse_datetime(options["start"]), parse_datetime(options["end"]))
        except (ValidationError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Collected {created} new notification events.")
