from django.core.management.base import BaseCommand

from cart.services import expire_guest_carts


class Command(BaseCommand):
    help = "Mark expired guest carts abandoned without deleting their data."

    def handle(self, **options):
        total = 0
        while count := expire_guest_carts():
            total += count
        self.stdout.write(str(total))
