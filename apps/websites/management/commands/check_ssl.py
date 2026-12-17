"""Management command to inspect SSL certificate expiration for HTTPS websites."""
from __future__ import annotations

import logging

from django.core.management.base import BaseCommand

from apps.core.locking import CronLock
from apps.websites.services.ssl_checker import check_all_active_ssl

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Check SSL certificate expiration for active HTTPS websites."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--website-id",
            type=int,
            default=None,
            help="Check SSL certificate only for a specific website ID.",
        )

    def handle(self, *args, **options) -> None:
        website_id: int | None = options["website_id"]

        with CronLock("check_ssl") as lock:
            if not lock.acquired:
                self.stdout.write(
                    self.style.WARNING("Another check_ssl run is in progress. Skipping.")
                )
                return

            outcomes = check_all_active_ssl(website_id=website_id)
            valid = sum(1 for o in outcomes if o.ssl_status == "valid")
            expiring = sum(1 for o in outcomes if o.ssl_status == "expiring")
            expired = sum(1 for o in outcomes if o.ssl_status == "expired")
            unavailable = sum(1 for o in outcomes if o.ssl_status == "unavailable")

            summary = (
                f"Checked SSL for {len(outcomes)} website(s): "
                f"valid={valid}, expiring={expiring}, expired={expired}, unavailable={unavailable}"
            )
            logger.info(summary)
            self.stdout.write(self.style.SUCCESS(summary))
