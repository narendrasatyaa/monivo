"""Extensible server metric collectors (shared hosting ready + multi-VPS interface)."""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod

from django.conf import settings
from django.utils import timezone

from apps.core.models import MonitoringConfiguration
from apps.core.services.host_probe import collect_host_snapshot
from apps.servers.models import Server, ServerMetric

logger = logging.getLogger(__name__)


class BaseServerCollector(ABC):
    """Abstract collector contract so future VPS/agent collectors plug in cleanly."""

    @abstractmethod
    def collect(self, server: Server) -> ServerMetric:
        """Collect current telemetry for the given Server and persist a ServerMetric."""


class LocalSharedHostingCollector(BaseServerCollector):
    """Collects safe, permission-aware metrics from the local shared hosting or dev machine."""

    def collect(self, server: Server) -> ServerMetric:
        config = MonitoringConfiguration.get_solo()
        snapshot = collect_host_snapshot(disk_warning_percent=config.disk_warning_percent)
        now = timezone.now()

        disk = snapshot["disk"]
        memory = snapshot["memory"]
        cpu = snapshot["cpu"]

        availability = {
            "uptime": snapshot["uptime_seconds"] is not None,
            "cpu": cpu is not None,
            "memory": memory is not None,
            "disk": disk is not None,
            "php": snapshot["php_version"] is not None,
        }

        metric = ServerMetric.objects.create(
            server=server,
            uptime_seconds=snapshot["uptime_seconds"],
            cpu_load_1m=cpu.load_1m if cpu else None,
            cpu_load_5m=cpu.load_5m if cpu else None,
            cpu_load_15m=cpu.load_15m if cpu else None,
            memory_total_mb=round(memory.total_gb * 1024, 1) if memory else None,
            memory_used_mb=round(memory.used_gb * 1024, 1) if memory else None,
            memory_usage_percent=memory.usage_percent if memory else None,
            disk_total_gb=disk.total_gb if disk else None,
            disk_used_gb=disk.used_gb if disk else None,
            disk_available_gb=disk.available_gb if disk else None,
            disk_usage_percent=disk.usage_percent if disk else None,
            metric_availability=availability,
            collected_at=now,
        )

        server.hostname = snapshot["hostname"] or server.hostname
        server.os_info = snapshot["os_info"][:191]
        server.python_version = snapshot["python_version"]
        server.php_version = snapshot["php_version"] or ""
        server.last_collected_at = now
        server.save(
            update_fields=[
                "hostname",
                "os_info",
                "python_version",
                "php_version",
                "last_collected_at",
                "updated_at",
            ]
        )

        _evaluate_storage_threshold(
            server=server,
            disk_usage_percent=metric.disk_usage_percent,
            disk_available_gb=metric.disk_available_gb,
            threshold_percent=config.disk_warning_percent,
        )
        return metric


def _evaluate_storage_threshold(
    *,
    server: Server,
    disk_usage_percent: float | None,
    disk_available_gb: float | None,
    threshold_percent: int,
) -> None:
    if disk_usage_percent is None:
        return

    from apps.incidents.services.manager import IncidentManager
    from apps.notifications.services.dispatcher import NotificationDispatcher

    dedup_key = f"server:{server.pk}:disk_usage"
    if disk_usage_percent >= threshold_percent:
        severity = "critical" if disk_usage_percent >= 95 else "warning"
        title = f"High Disk Usage on {server.name} ({disk_usage_percent}%)"
        desc = (
            f"Server '{server.name}' disk utilization reached {disk_usage_percent}% "
            f"(threshold {threshold_percent}%, {disk_available_gb} GB remaining)."
        )
        incident, created = IncidentManager.record_incident(
            dedup_key=dedup_key,
            incident_type="disk_warning",
            title=title,
            description=desc,
            severity=severity,
            server=server,
        )
        if created:
            NotificationDispatcher.dispatch(
                title=title,
                message=desc,
                event_type="disk_full",
                severity="danger" if severity == "critical" else "warning",
                incident=incident,
            )
    else:
        IncidentManager.resolve_by_dedup_key(
            dedup_key=dedup_key,
            resolution_note=f"Disk usage returned below threshold ({disk_usage_percent}%).",
        )


def get_collector_for_server(server: Server) -> BaseServerCollector | None:
    if server.collector_type == Server.CollectorType.LOCAL_SHARED_HOSTING:
        return LocalSharedHostingCollector()
    logger.info("Collector type '%s' for server '%s' is not enabled yet.", server.collector_type, server.name)
    return None


def ensure_default_local_server() -> Server:
    """Return existing active local server or create a default one automatically."""
    existing = Server.objects.filter(
        collector_type=Server.CollectorType.LOCAL_SHARED_HOSTING
    ).first()
    if existing is not None:
        return existing

    env_setting = getattr(settings, "MONITOR_ENVIRONMENT", "Local").lower()
    env_choice = (
        Server.Environment.SHARED_HOSTING
        if env_setting == "production"
        else Server.Environment.LOCAL
    )
    return Server.objects.create(
        name="Primary Hosting Server",
        environment=env_choice,
        collector_type=Server.CollectorType.LOCAL_SHARED_HOSTING,
        hosting_info="Auto-registered primary host",
        is_active=True,
    )


def collect_all_server_metrics(*, server_id: int | None = None) -> list[ServerMetric]:
    """Collect metrics for active servers (auto-registering primary local host if empty)."""
    if server_id is None and not Server.objects.exists():
        ensure_default_local_server()

    qs = Server.objects.filter(is_active=True)
    if server_id is not None:
        qs = qs.filter(pk=server_id)

    collected: list[ServerMetric] = []
    for server in qs:
        collector = get_collector_for_server(server)
        if collector is None:
            continue
        collected.append(collector.collect(server))
    return collected
