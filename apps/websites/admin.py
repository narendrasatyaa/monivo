"""Django Unfold admin for Website management and filterable Monitoring History."""
from __future__ import annotations

from django.contrib import admin, messages
from django.http import HttpRequest
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import RangeDateFilter

from apps.websites.models import MonitoringCheck, Website
from apps.websites.services.http_checker import check_website
from apps.websites.services.ssl_checker import check_website_ssl


@admin.register(Website)
class WebsiteAdmin(ModelAdmin):
    list_display = (
        "name",
        "environment_badge",
        "status_badge",
        "response_time_display",
        "http_status_display",
        "ssl_badge",
        "last_checked_at",
        "is_active",
        "detail_link",
    )
    list_filter = ("current_status", "environment", "category", "ssl_status", "is_active")
    search_fields = ("name", "url", "category", "description")
    list_select_related = ("server",)
    readonly_fields = (
        "current_status",
        "last_http_status",
        "last_response_time_ms",
        "last_error_message",
        "last_checked_at",
        "last_successful_check_at",
        "ssl_status",
        "ssl_expires_at",
        "ssl_issuer",
        "ssl_checked_at",
        "created_at",
        "updated_at",
    )
    actions = ("action_run_http_check", "action_run_ssl_check")
    compressed_fields = True
    warn_unsaved_form = True

    fieldsets = (
        (
            "Website Identity",
            {
                "fields": (
                    "name",
                    "url",
                    "description",
                    ("environment", "category"),
                    "server",
                    "is_active",
                ),
            },
        ),
        (
            "Monitoring Configuration",
            {
                "fields": (
                    ("monitoring_interval", "expected_http_status"),
                    ("timeout_seconds", "degraded_threshold_ms"),
                ),
            },
        ),
        (
            "Latest Check Snapshot",
            {
                "fields": (
                    ("current_status", "last_http_status", "last_response_time_ms"),
                    "last_error_message",
                    ("last_checked_at", "last_successful_check_at"),
                ),
            },
        ),
        (
            "SSL Certificate",
            {
                "fields": (
                    ("ssl_status", "ssl_expires_at"),
                    ("ssl_issuer", "ssl_checked_at"),
                ),
            },
        ),
    )

    @admin.display(description="Env", ordering="environment")
    def environment_badge(self, obj: Website) -> str:
        return format_html(
            '<span class="dm-badge dm-badge-neutral">{}</span>',
            obj.get_environment_display(),
        )

    @admin.display(description="Status", ordering="current_status")
    def status_badge(self, obj: Website) -> str:
        mapping = {
            Website.Status.ONLINE: ("success", "Online"),
            Website.Status.DEGRADED: ("warning", "Degraded"),
            Website.Status.OFFLINE: ("danger", "Offline"),
            Website.Status.UNKNOWN: ("neutral", "Unknown"),
        }
        variant, label = mapping.get(obj.current_status, ("neutral", obj.current_status))
        return format_html(
            '<span class="dm-badge dm-badge-{0}"><span class="dm-dot dm-dot-{0}"></span>{1}</span>',
            variant,
            label,
        )

    @admin.display(description="Latency", ordering="last_response_time_ms")
    def response_time_display(self, obj: Website) -> str:
        if obj.last_response_time_ms is None:
            return "—"
        return f"{obj.last_response_time_ms} ms"

    @admin.display(description="HTTP", ordering="last_http_status")
    def http_status_display(self, obj: Website) -> str:
        return str(obj.last_http_status) if obj.last_http_status else "—"

    @admin.display(description="SSL", ordering="ssl_status")
    def ssl_badge(self, obj: Website) -> str:
        mapping = {
            Website.SSLStatus.VALID: ("success", "Valid"),
            Website.SSLStatus.EXPIRING: ("warning", "Expiring"),
            Website.SSLStatus.EXPIRED: ("danger", "Expired"),
            Website.SSLStatus.UNAVAILABLE: ("neutral", "N/A"),
        }
        variant, label = mapping.get(obj.ssl_status, ("neutral", "N/A"))
        days = obj.ssl_days_remaining
        if days is not None and obj.ssl_status in (Website.SSLStatus.VALID, Website.SSLStatus.EXPIRING):
            label = f"{label} ({days}d)"
        return format_html('<span class="dm-badge dm-badge-{}">{}</span>', variant, label)

    @admin.display(description="Telemetry")
    def detail_link(self, obj: Website) -> str:
        url = reverse("website_detail", args=[obj.pk])
        return format_html('<a class="dm-btn" href="{}">View Charts</a>', url)

    @admin.action(description="Run HTTP check now for selected websites")
    def action_run_http_check(self, request: HttpRequest, queryset) -> None:
        count = 0
        for site in queryset:
            check_website(site)
            count += 1
        self.message_user(request, f"Completed HTTP checks for {count} website(s).", messages.SUCCESS)

    @admin.action(description="Check SSL certificates now for selected websites")
    def action_run_ssl_check(self, request: HttpRequest, queryset) -> None:
        count = 0
        for site in queryset:
            check_website_ssl(site)
            count += 1
        self.message_user(request, f"Completed SSL checks for {count} website(s).", messages.SUCCESS)


@admin.register(MonitoringCheck)
class MonitoringCheckAdmin(ModelAdmin):
    list_display = (
        "website",
        "result_badge",
        "http_status_code",
        "response_time_display",
        "short_error",
        "checked_at",
    )
    list_filter = (
        "website",
        "result",
        "is_success",
        ("checked_at", RangeDateFilter),
    )
    list_filter_submit = True
    search_fields = ("website__name", "website__url", "error_message")
    list_select_related = ("website",)
    date_hierarchy = "checked_at"
    readonly_fields = (
        "website",
        "http_status_code",
        "response_time_ms",
        "result",
        "is_success",
        "error_message",
        "checked_at",
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj=None) -> bool:
        return False

    @admin.display(description="Result", ordering="result")
    def result_badge(self, obj: MonitoringCheck) -> str:
        mapping = {
            MonitoringCheck.Result.UP: ("success", "Online"),
            MonitoringCheck.Result.DEGRADED: ("warning", "Degraded"),
            MonitoringCheck.Result.DOWN: ("danger", "Offline"),
            MonitoringCheck.Result.TIMEOUT: ("danger", "Timeout"),
            MonitoringCheck.Result.ERROR: ("danger", "Error"),
        }
        variant, label = mapping.get(obj.result, ("neutral", obj.result))
        return format_html(
            '<span class="dm-badge dm-badge-{0}"><span class="dm-dot dm-dot-{0}"></span>{1}</span>',
            variant,
            label,
        )

    @admin.display(description="Response Time", ordering="response_time_ms")
    def response_time_display(self, obj: MonitoringCheck) -> str:
        if obj.response_time_ms is None:
            return "—"
        return f"{obj.response_time_ms} ms"

    @admin.display(description="Error Message")
    def short_error(self, obj: MonitoringCheck) -> str:
        if not obj.error_message:
            return "—"
        return obj.error_message[:90] + ("..." if len(obj.error_message) > 90 else "")
