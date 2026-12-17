"""Retention cleanup service for keeping shared hosting MySQL storage lean."""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from apps.core.models import MonitoringConfiguration
from apps.websites.models import MonitoringCheck


def cleanup_old_monitoring_data(*, retention_days: int | None = None) -> dict[str, int]:
    """Delete historical telemetry older than retention_days across all monitoring tables."""
    if retention_days is None:
        retention_days = MonitoringConfiguration.get_solo().history_retention_days

    cutoff = timezone.now() - timedelta(days=retention_days)

    from apps.databases.models import DatabaseCheckLog
    from apps.notifications.models import Notification
    from apps.servers.models import ServerMetric

    checks_deleted, _ = MonitoringCheck.objects.filter(checked_at__lt=cutoff).delete()
    metrics_deleted, _ = ServerMetric.objects.filter(collected_at__lt=cutoff).delete()
    db_logs_deleted, _ = DatabaseCheckLog.objects.filter(checked_at__lt=cutoff).delete()
    notifs_deleted, _ = Notification.objects.filter(is_read=True, created_at__lt=cutoff).delete()

    return {
        "retention_days": retention_days,
        "monitoring_checks_deleted": checks_deleted,
        "server_metrics_deleted": metrics_deleted,
        "database_logs_deleted": db_logs_deleted,
        "read_notifications_deleted": notifs_deleted,
    }
