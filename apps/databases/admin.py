"""Django Unfold admin for Database Monitoring (zero credential exposure)."""
from __future__ import annotations

from django.contrib import admin, messages
from django.http import HttpRequest
from django.utils.html import format_html
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import RangeDateFilter

from apps.databases.models import DatabaseCheckLog, DatabaseConnection
from apps.databases.services.db_checker import check_database_connection


@admin.register(DatabaseConnection)
class DatabaseConnectionAdmin(ModelAdmin):
    list_display = (
        "name",
        "database_name",
        "engine",
        "status_badge",
        "size_display",
        "latency_display",
        "last_successful_connection_at",
        "is_active",
    )
    list_filter = ("current_status", "engine", "is_active")
    search_fields = ("name", "database_name", "host")
    list_select_related = ("server",)
    readonly_fields = (
        "current_status",
        "database_version",
        "database_size_mb",
        "table_count",
        "last_latency_ms",
        "last_error_message",
        "last_successful_connection_at",
        "last_checked_at",
        "created_at",
        "updated_at",
    )
    actions = ("action_check_databases",)
    compressed_fields = True
    warn_unsaved_form = True

    fieldsets = (
        (
            "Database Target (No Passwords Stored Here)",
            {
                "fields": (
                    "name",
                    "server",
                    ("engine", "database_name"),
                    ("django_alias", "credential_env_prefix"),
                    ("host", "port"),
                    "is_active",
                ),
            },
        ),
        (
            "Latest Telemetry",
            {
                "fields": (
                    ("current_status", "database_version"),
                    ("database_size_mb", "table_count", "last_latency_ms"),
                    "last_error_message",
                    ("last_successful_connection_at", "last_checked_at"),
                ),
            },
        ),
    )

    @admin.display(description="Status", ordering="current_status")
    def status_badge(self, obj: DatabaseConnection) -> str:
        mapping = {
            DatabaseConnection.Status.CONNECTED: ("success", "Connected"),
            DatabaseConnection.Status.ERROR: ("danger", "Error"),
            DatabaseConnection.Status.UNKNOWN: ("neutral", "Unknown"),
        }
        variant, label = mapping.get(obj.current_status, ("neutral", obj.current_status))
        return format_html(
            '<span class="dm-badge dm-badge-{0}"><span class="dm-dot dm-dot-{0}"></span>{1}</span>',
            variant,
            label,
        )

    @admin.display(description="Size", ordering="database_size_mb")
    def size_display(self, obj: DatabaseConnection) -> str:
        if obj.database_size_mb is None:
            return format_html('<span class="dm-badge dm-badge-neutral">Unavailable</span>')
        return f"{obj.database_size_mb} MB"

    @admin.display(description="Latency", ordering="last_latency_ms")
    def latency_display(self, obj: DatabaseConnection) -> str:
        if obj.last_latency_ms is None:
            return "—"
        return f"{obj.last_latency_ms} ms"

    @admin.action(description="Test connection now for selected databases")
    def action_check_databases(self, request: HttpRequest, queryset) -> None:
        count = 0
        for db_conn in queryset:
            check_database_connection(db_conn)
            count += 1
        self.message_user(request, f"Completed connectivity checks for {count} database(s).", messages.SUCCESS)


@admin.register(DatabaseCheckLog)
class DatabaseCheckLogAdmin(ModelAdmin):
    list_display = (
        "database_connection",
        "connected_badge",
        "latency_display",
        "database_size_mb",
        "short_error",
        "checked_at",
    )
    list_filter = (
        "database_connection",
        "is_connected",
        ("checked_at", RangeDateFilter),
    )
    list_filter_submit = True
    list_select_related = ("database_connection",)
    readonly_fields = (
        "database_connection",
        "is_connected",
        "latency_ms",
        "database_size_mb",
        "error_message",
        "checked_at",
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj=None) -> bool:
        return False

    @admin.display(description="Status", ordering="is_connected")
    def connected_badge(self, obj: DatabaseCheckLog) -> str:
        if obj.is_connected:
            return format_html(
                '<span class="dm-badge dm-badge-success"><span class="dm-dot dm-dot-success"></span>Connected</span>'
            )
        return format_html(
            '<span class="dm-badge dm-badge-danger"><span class="dm-dot dm-dot-danger"></span>Error</span>'
        )

    @admin.display(description="Latency", ordering="latency_ms")
    def latency_display(self, obj: DatabaseCheckLog) -> str:
        return f"{obj.latency_ms} ms" if obj.latency_ms is not None else "—"

    @admin.display(description="Error")
    def short_error(self, obj: DatabaseCheckLog) -> str:
        if not obj.error_message:
            return "—"
        return obj.error_message[:90] + ("..." if len(obj.error_message) > 90 else "")
