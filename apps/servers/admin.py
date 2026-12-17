"""Django Unfold admin registrations for Server Monitoring."""
from __future__ import annotations

from django.contrib import admin, messages
from django.http import HttpRequest
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import RangeDateFilter

from apps.servers.models import Server, ServerMetric
from apps.servers.services.collector import get_collector_for_server


@admin.register(Server)
class ServerAdmin(ModelAdmin):
    list_display = (
        "name",
        "hostname",
        "environment",
        "os_info",
        "python_version",
        "php_display",
        "last_collected_at",
        "is_active",
        "detail_link",
    )
    list_filter = ("environment", "collector_type", "is_active")
    search_fields = ("name", "hostname", "os_info", "hosting_info")
    readonly_fields = ("os_info", "python_version", "php_version", "last_collected_at", "created_at", "updated_at")
    actions = ("action_collect_metrics",)
    compressed_fields = True
    warn_unsaved_form = True

    @admin.display(description="PHP")
    def php_display(self, obj: Server) -> str:
        if obj.php_version:
            return obj.php_version
        return format_html('<span class="dm-badge dm-badge-neutral">Unavailable</span>')

    @admin.display(description="Telemetry")
    def detail_link(self, obj: Server) -> str:
        url = reverse("server_detail", args=[obj.pk])
        return format_html('<a class="dm-btn" href="{}">View Charts</a>', url)

    @admin.action(description="Collect server metrics now for selected servers")
    def action_collect_metrics(self, request: HttpRequest, queryset) -> None:
        collected = 0
        for server in queryset:
            collector = get_collector_for_server(server)
            if collector is not None:
                collector.collect(server)
                collected += 1
        self.message_user(request, f"Collected telemetry for {collected} server(s).", messages.SUCCESS)


@admin.register(ServerMetric)
class ServerMetricAdmin(ModelAdmin):
    list_display = (
        "server",
        "disk_display",
        "memory_display",
        "cpu_display",
        "collected_at",
    )
    list_filter = ("server", ("collected_at", RangeDateFilter))
    list_filter_submit = True
    list_select_related = ("server",)
    readonly_fields = (
        "server",
        "uptime_seconds",
        "cpu_load_1m",
        "cpu_load_5m",
        "cpu_load_15m",
        "memory_total_mb",
        "memory_used_mb",
        "memory_usage_percent",
        "disk_total_gb",
        "disk_used_gb",
        "disk_available_gb",
        "disk_usage_percent",
        "metric_availability",
        "collected_at",
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj=None) -> bool:
        return False

    @admin.display(description="Disk", ordering="disk_usage_percent")
    def disk_display(self, obj: ServerMetric) -> str:
        if obj.disk_usage_percent is None:
            return format_html('<span class="dm-badge dm-badge-neutral">Unavailable</span>')
        return f"{obj.disk_usage_percent}% ({obj.disk_used_gb}/{obj.disk_total_gb} GB)"

    @admin.display(description="Memory", ordering="memory_usage_percent")
    def memory_display(self, obj: ServerMetric) -> str:
        if obj.memory_usage_percent is None:
            return format_html('<span class="dm-badge dm-badge-neutral">Unavailable</span>')
        return f"{obj.memory_usage_percent}%"

    @admin.display(description="CPU (1m)", ordering="cpu_load_1m")
    def cpu_display(self, obj: ServerMetric) -> str:
        if obj.cpu_load_1m is None:
            return format_html('<span class="dm-badge dm-badge-neutral">Unavailable</span>')
        return f"{obj.cpu_load_1m}"
