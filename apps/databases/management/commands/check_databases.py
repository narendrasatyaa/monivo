"""Management command to run database connectivity checks safely via Cron Job."""
from __future__ import annotations

import logging

from django.core.management.base import BaseCommand

from apps.core.locking import CronLock
from apps.databases.services.db_checker import check_all_databases

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Check database connectivity, latency, and size for active DatabaseConnections."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--db-id",
            type=int,
            default=None,
            help="Check only a specific DatabaseConnection ID.",
        )

    def handle(self, *args, **options) -> None:
        db_id: int | None = options["db_id"]

        with CronLock("check_databases") as lock:
            if not lock.acquired:
                self.stdout.write(
                    self.style.WARNING("Another check_databases run is in progress. Skipping.")
                )
                return

            outcomes = check_all_databases(db_id=db_id)
            ok = sum(1 for o in outcomes if o.is_connected)
            failed = len(outcomes) - ok
            summary = f"Checked {len(outcomes)} database(s): connected={ok}, errors={failed}"
            logger.info(summary)
            self.stdout.write(self.style.SUCCESS(summary))
