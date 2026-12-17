"""Management command to run HTTP availability checks for due websites."""
from __future__ import annotations

import logging

from django.core.management.base import BaseCommand

from apps.core.locking import CronLock
from apps.websites.services.http_checker import check_due_websites

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run HTTP monitoring checks for active websites due for inspection."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--force",
            action="store_true",
            help="Check all active websites immediately regardless of monitoring interval.",
        )
        parser.add_argument(
            "--website-id",
            type=int,
            default=None,
            help="Check only a specific website by ID.",
        )

    def handle(self, *args, **options) -> None:
        force: bool = options["force"]
        website_id: int | None = options["website_id"]
        lock_name = f"check_websites_{website_id}" if website_id else "check_websites"

        with CronLock(lock_name) as lock:
            if not lock.acquired:
                self.stdout.write(
                    self.style.WARNING("Another check_websites run is in progress. Skipping.")
                )
                return

            outcomes = check_due_websites(force=force, website_id=website_id)
            online = sum(1 for o in outcomes if o.new_status == "online")
            degraded = sum(1 for o in outcomes if o.new_status == "degraded")
            offline = sum(1 for o in outcomes if o.new_status == "offline")

            summary = (
                f"Checked {len(outcomes)} website(s): "
                f"online={online}, degraded={degraded}, offline={offline}"
            )
            logger.info(summary)
            self.stdout.write(self.style.SUCCESS(summary))
