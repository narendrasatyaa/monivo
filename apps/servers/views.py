"""Authenticated views for Server Monitoring detail analytics & manual collection."""
from __future__ import annotations

import json
from datetime import timedelta

from django.contrib import admin, messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.services.host_probe import format_uptime
from apps.servers.models import Server, ServerMetric
from apps.servers.services.collector import get_collector_for_server


@staff_member_required
@permission_required("servers.view_server", raise_exception=True)
def server_detail_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Render per-server specifications, resource trends (Chart.js), and recent snapshots."""
    server = get_object_or_404(Server, pk=pk)

    try:
        range_hours = int(request.GET.get("hours", "24"))
    except ValueError:
        range_hours = 24
    if range_hours not in (6, 24, 72, 168):
        range_hours = 24

    since = timezone.now() - timedelta(hours=range_hours)
    metrics_rows = list(
        ServerMetric.objects.filter(server=server, collected_at__gte=since)
        .order_by("-collected_at")[:60]
    )
    latest_metric = metrics_rows[0] if metrics_rows else server.metrics.order_by("-collected_at").first()

    chart_rows = list(reversed(metrics_rows))
    labels = [timezone.localtime(m.collected_at).strftime("%d %b %H:%M") for m in chart_rows]
    disk_series = [m.disk_usage_percent for m in chart_rows]
    memory_series = [m.memory_usage_percent for m in chart_rows]
    cpu_series = [m.cpu_load_1m for m in chart_rows]

    context = {
        **admin.site.each_context(request),
        "title": f"{server.name} — Server Telemetry",
        "server": server,
        "range_hours": range_hours,
        "latest_metric": latest_metric,
        "latest_uptime": format_uptime(latest_metric.uptime_seconds) if latest_metric else None,
        "recent_metrics": server.metrics.order_by("-collected_at")[:30],
        "chart_data_json": json.dumps(
            {
                "labels": labels,
                "disk": disk_series,
                "memory": memory_series,
                "cpu": cpu_series,
            }
        ),
    }
    return render(request, "monitoring/server_detail.html", context)


@staff_member_required
@permission_required("servers.change_server", raise_exception=True)
@require_POST
def server_collect_now_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Trigger immediate metric collection for a server from its detail view."""
    server = get_object_or_404(Server, pk=pk)
    collector = get_collector_for_server(server)
    if collector is None:
        messages.warning(request, f"No active collector configured for {server.name}.")
    else:
        collector.collect(server)
        messages.success(request, f"Collected fresh telemetry snapshot for {server.name}.")
    return redirect("server_detail", pk=server.pk)
