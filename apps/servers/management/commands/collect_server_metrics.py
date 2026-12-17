"""Management command to collect server resource metrics safely via Cron Job."""
from __future__ import annotations

import logging

from django.core.management.base import BaseCommand

from apps.core.locking import CronLock
from apps.servers.services.collector import collect_all_server_metrics

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Collect host/server resource metrics (disk, memory, CPU, uptime, runtime versions)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--server-id",
            type=int,
            default=None,
            help="Collect metrics only for a specific server ID.",
        )

    def handle(self, *args, **options) -> None:
        server_id: int | None = options["server_id"]

        with CronLock("collect_server_metrics") as lock:
            if not lock.acquired:
                self.stdout.write(
                    self.style.WARNING("Another collect_server_metrics run is in progress. Skipping.")
                )
                return

            metrics = collect_all_server_metrics(server_id=server_id)
            summary = f"Collected server metrics for {len(metrics)} server(s)."
            logger.info(summary)
            self.stdout.write(self.style.SUCCESS(summary))
