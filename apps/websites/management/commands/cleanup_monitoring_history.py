"""Management command to prune old monitoring history records."""
from __future__ import annotations

import logging

from django.core.management.base import BaseCommand

from apps.core.locking import CronLock
from apps.websites.services.cleanup import cleanup_old_monitoring_data

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Remove historical monitoring checks, metrics, and read notifications beyond retention window."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--days",
            type=int,
            default=None,
            help="Override retention window in days (defaults to MonitoringConfiguration).",
        )

    def handle(self, *args, **options) -> None:
        days: int | None = options["days"]

        with CronLock("cleanup_monitoring_history") as lock:
            if not lock.acquired:
                self.stdout.write(
                    self.style.WARNING("Another cleanup_monitoring_history run is in progress. Skipping.")
                )
                return

            result = cleanup_old_monitoring_data(retention_days=days)
            summary = (
                f"Retention cleanup ({result['retention_days']}d): "
                f"checks={result['monitoring_checks_deleted']}, "
                f"server_metrics={result['server_metrics_deleted']}, "
                f"db_logs={result['database_logs_deleted']}, "
                f"notifications={result['read_notifications_deleted']}"
            )
            logger.info(summary)
            self.stdout.write(self.style.SUCCESS(summary))
