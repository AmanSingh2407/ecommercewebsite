"""Dry-run orphan media cleanup planning command (SPA-12C).

Deletion remains intentionally disabled until retention policies (SPA-12A M07)
and explicit cleanup authorization are approved.
"""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError

from core.security.exceptions import SecurityError
from media_assets.services import MediaServiceError, plan_orphan_cleanup
from media_assets.storage import get_media_storage_adapter


# Command
class Command(BaseCommand):
    help = "Generate a sanitized dry-run orphan media cleanup report (never deletes objects)."

    # CLI Arguments
    def add_arguments(self, parser):
        parser.add_argument(
            "--grace-seconds",
            type=int,
            default=86400,
            help="Minimum age (seconds) before non-active assets appear as candidates.",
        )
        parser.add_argument(
            "--execute",
            action="store_true",
            default=False,
            help="Reserved destructive flag (currently disabled pending retention policy sign-off).",
        )

    # Command Execution
    def handle(self, *args, **options):
        if options["execute"]:
            raise CommandError(
                "Permanent orphan deletion is disabled pending SPA-12A M07 retention policy approval."
            )
        try:
            adapter = get_media_storage_adapter()
            report = plan_orphan_cleanup(
                adapter=adapter,
                grace_seconds=options["grace_seconds"],
            )
        except (SecurityError, MediaServiceError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(report, indent=2))
