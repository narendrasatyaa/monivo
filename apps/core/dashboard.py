"""Dashboard aggregation callbacks for Monivo (100% real DB telemetry)."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db.models import Avg, Count, Q
from django.http import HttpRequest
from django.utils import timezone

from apps.core.models import MonitoringConfiguration
from apps.core.services.host_probe import collect_host_snapshot, probe_primary_database
from apps.incidents.models import Incident
from apps.notifications.models import Notification
from apps.servers.models import Server, ServerMetric
from apps.websites.models import MonitoringCheck, Website


def environment_callback(request: HttpRequest) -> list[str]:
    """Return environment badge label and semantic color for Unfold header."""
    env_label = getattr(settings, "MONITOR_ENVIRONMENT", "Local")
    normalized = env_label.lower()
    if normalized == "production":
        return [env_label, "success"]
    if normalized == "staging":
        return [env_label, "warning"]
    return [env_label, "info"]


def dashboard_callback(request: HttpRequest, context: dict[str, Any]) -> dict[str, Any]:
    """Populate live, database-backed monitoring KPIs, charts, incidents, and server health."""
    now = timezone.now()
    since_24h = now - timedelta(hours=24)

    db_health = probe_primary_database()
    config = None
    disk_warning_percent = 85

    website_stats = {
        "total": 0,
        "online": 0,
        "degraded": 0,
        "offline": 0,
        "unknown": 0,
        "avg_response_ms": None,
        "overall_uptime_pct": None,
        "total_checks_24h": 0,
    }
    chart_payload: dict[str, Any] = {
        "website_labels": [],
        "uptime_series": [],
        "response_series": [],
        "up_counts": [],
        "down_counts": [],
        "server_labels": [],
        "disk_series": [],
        "memory_series": [],
        "cpu_series": [],
    }
    registered_websites: list[Website] = []
    recent_incidents: list[Incident] = []
    recent_checks: list[MonitoringCheck] = []
    open_incidents_count = 0
    unread_notifications_count = 0
    primary_server: Server | None = None

    if db_health["status"] == "connected":
        config = MonitoringConfiguration.get_solo()
        disk_warning_percent = config.disk_warning_percent

        # 1. Website summary counts (single fast aggregate query)
        site_agg = Website.objects.filter(is_active=True).aggregate(
            total=Count("id"),
            online=Count("id", filter=Q(current_status=Website.Status.ONLINE)),
            degraded=Count("id", filter=Q(current_status=Website.Status.DEGRADED)),
            offline=Count("id", filter=Q(current_status=Website.Status.OFFLINE)),
            unknown=Count("id", filter=Q(current_status=Website.Status.UNKNOWN)),
            avg_ms=Avg("last_response_time_ms"),
        )
        checks_24h = MonitoringCheck.objects.filter(checked_at__gte=since_24h)
        check_agg = checks_24h.aggregate(
            total=Count("id"),
            success=Count("id", filter=Q(is_success=True)),
            avg_ms=Avg("response_time_ms"),
        )
        total_24h = check_agg["total"] or 0
        uptime_pct = round((check_agg["success"] / total_24h) * 100, 2) if total_24h else None
        avg_resp = (
            round(check_agg["avg_ms"])
            if check_agg["avg_ms"] is not None
            else (round(site_agg["avg_ms"]) if site_agg["avg_ms"] is not None else None)
        )

        website_stats = {
            "total": site_agg["total"] or 0,
            "online": site_agg["online"] or 0,
            "degraded": site_agg["degraded"] or 0,
            "offline": site_agg["offline"] or 0,
            "unknown": site_agg["unknown"] or 0,
            "avg_response_ms": avg_resp,
            "overall_uptime_pct": uptime_pct,
            "total_checks_24h": total_24h,
        }

        # 2. Hourly website uptime, response time, and availability trend (24h)
        # Bucket in Python via zoneinfo instead of SQL TruncHour/CONVERT_TZ so it works
        # reliably on cPanel shared hosting where MySQL timezone tables are not populated.
        hourly_buckets: dict[Any, dict[str, Any]] = defaultdict(
            lambda: {"total": 0, "success": 0, "failed": 0, "resp_sum": 0, "resp_count": 0}
        )
        for checked_at, is_success, response_time_ms in checks_24h.values_list(
            "checked_at", "is_success", "response_time_ms"
        ).iterator(chunk_size=1000):
            if checked_at is None:
                continue
            local_dt = timezone.localtime(checked_at)
            hour_key = local_dt.replace(minute=0, second=0, microsecond=0)
            bucket = hourly_buckets[hour_key]
            bucket["total"] += 1
            if is_success:
                bucket["success"] += 1
            else:
                bucket["failed"] += 1
            if response_time_ms is not None:
                bucket["resp_sum"] += response_time_ms
                bucket["resp_count"] += 1

        for hour_key in sorted(hourly_buckets.keys()):
            bucket = hourly_buckets[hour_key]
            label = hour_key.strftime("%H:%M")
            pct = round((bucket["success"] / bucket["total"]) * 100, 1) if bucket["total"] else 0.0
            avg_ms = (
                round(bucket["resp_sum"] / bucket["resp_count"])
                if bucket["resp_count"]
                else 0
            )
            chart_payload["website_labels"].append(label)
            chart_payload["uptime_series"].append(pct)
            chart_payload["response_series"].append(avg_ms)
            chart_payload["up_counts"].append(bucket["success"])
            chart_payload["down_counts"].append(bucket["failed"])

        # 3. Server resource utilization history (latest 30 snapshots from primary server)
        primary_server = Server.objects.filter(is_active=True).order_by("id").first()
        if primary_server is not None:
            metric_rows = list(
                ServerMetric.objects.filter(server=primary_server, collected_at__gte=since_24h)
                .order_by("-collected_at")
                .values("collected_at", "disk_usage_percent", "memory_usage_percent", "cpu_load_1m")[:30]
            )
            metric_rows.reverse()
            for m in metric_rows:
                chart_payload["server_labels"].append(
                    timezone.localtime(m["collected_at"]).strftime("%H:%M")
                )
                chart_payload["disk_series"].append(m["disk_usage_percent"])
                chart_payload["memory_series"].append(m["memory_usage_percent"])
                chart_payload["cpu_series"].append(m["cpu_load_1m"])

        # 4. Tables & alert badges
        registered_websites = list(
            Website.objects.filter(is_active=True).order_by("name")[:10]
        )
        recent_incidents = list(
            Incident.objects.select_related("website", "server", "database_connection")
            .order_by("-started_at")[:8]
        )
        recent_checks = list(
            MonitoringCheck.objects.select_related("website").order_by("-checked_at")[:10]
        )
        open_incidents_count = Incident.objects.filter(
            status__in=[Incident.Status.OPEN, Incident.Status.ACKNOWLEDGED]
        ).count()
        unread_notifications_count = Notification.objects.filter(
            channel=Notification.Channel.INTERNAL,
            is_read=False,
        ).count()

    host_snapshot = collect_host_snapshot(disk_warning_percent=disk_warning_percent)

    # Derive global operational status banner
    states = [host_snapshot["disk_state"], host_snapshot["memory_state"], host_snapshot["cpu_state"]]
    if db_health["status"] != "connected" or website_stats["offline"] > 0 or "danger" in states:
        overall_status = {"state": "danger", "label": "Attention Required"}
    elif website_stats["degraded"] > 0 or open_incidents_count > 0 or "warning" in states:
        overall_status = {"state": "warning", "label": "Degraded / Warning"}
    else:
        overall_status = {"state": "success", "label": "All Systems Operational"}

    context.update(
        {
            "dashboard_generated_at": timezone.localtime(),
            "overall_status": overall_status,
            "db_health": db_health,
            "host": host_snapshot,
            "primary_server": primary_server,
            "monitoring_config": config,
            "website_stats": website_stats,
            "registered_websites": registered_websites,
            "recent_incidents": recent_incidents,
            "recent_checks": recent_checks,
            "open_incidents_count": open_incidents_count,
            "unread_notifications_count": unread_notifications_count,
            "dashboard_charts_json": json.dumps(chart_payload),
        }
    )
    return context
