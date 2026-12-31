from django.core.management.base import BaseCommand

from cart.services import expire_guest_carts


# Command
class Command(BaseCommand):
    help = "Mark expired guest carts abandoned without deleting their data."

    # Command Execution
    def handle(self, **options):
        total = 0
        while count := expire_guest_carts():
            total += count
        self.stdout.write(str(total))
