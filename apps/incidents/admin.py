"""Django Unfold admin for Incident Management."""
from __future__ import annotations

from django.contrib import admin, messages
from django.http import HttpRequest
from django.utils import timezone
from django.utils.html import format_html
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import RangeDateFilter

from apps.incidents.models import Incident


def open_incidents_badge(request: HttpRequest) -> str:
    """Return active open incident count badge for Unfold sidebar (empty when 0)."""
    count = Incident.objects.filter(status__in=[Incident.Status.OPEN, Incident.Status.ACKNOWLEDGED]).count()
    return str(count) if count > 0 else ""


@admin.register(Incident)
class IncidentAdmin(ModelAdmin):
    list_display = (
        "title",
        "target_display",
        "incident_type",
        "severity_badge",
        "status_badge",
        "occurrence_count",
        "started_at",
        "resolved_at",
    )
    list_filter = (
        "status",
        "severity",
        "incident_type",
        ("started_at", RangeDateFilter),
    )
    list_filter_submit = True
    search_fields = ("title", "description", "dedup_key", "website__name", "server__name")
    list_select_related = ("website", "server", "database_connection")
    readonly_fields = ("dedup_key", "occurrence_count", "started_at", "last_seen_at")
    actions = ("action_acknowledge", "action_resolve")
    compressed_fields = True
    warn_unsaved_form = True

    fieldsets = (
        (
            "Incident Details",
            {
                "fields": (
                    "title",
                    ("incident_type", "severity", "status"),
                    "description",
                ),
            },
        ),
        (
            "Affected Resource",
            {
                "fields": ("website", "server", "database_connection"),
            },
        ),
        (
            "Lifecycle & Deduplication",
            {
                "fields": (
                    ("dedup_key", "occurrence_count"),
                    ("started_at", "last_seen_at", "resolved_at"),
                ),
            },
        ),
    )

    @admin.display(description="Target")
    def target_display(self, obj: Incident) -> str:
        return obj.target_name

    @admin.display(description="Severity", ordering="severity")
    def severity_badge(self, obj: Incident) -> str:
        mapping = {
            Incident.Severity.CRITICAL: ("danger", "Critical"),
            Incident.Severity.HIGH: ("danger", "High"),
            Incident.Severity.WARNING: ("warning", "Warning"),
            Incident.Severity.INFO: ("neutral", "Info"),
        }
        variant, label = mapping.get(obj.severity, ("neutral", obj.severity))
        return format_html('<span class="dm-badge dm-badge-{}">{}</span>', variant, label)

    @admin.display(description="Status", ordering="status")
    def status_badge(self, obj: Incident) -> str:
        mapping = {
            Incident.Status.OPEN: ("danger", "Open"),
            Incident.Status.ACKNOWLEDGED: ("warning", "Acknowledged"),
            Incident.Status.RESOLVED: ("success", "Resolved"),
        }
        variant, label = mapping.get(obj.status, ("neutral", obj.status))
        return format_html(
            '<span class="dm-badge dm-badge-{0}"><span class="dm-dot dm-dot-{0}"></span>{1}</span>',
            variant,
            label,
        )

    @admin.action(description="Mark selected incidents as Acknowledged")
    def action_acknowledge(self, request: HttpRequest, queryset) -> None:
        updated = queryset.filter(status=Incident.Status.OPEN).update(
            status=Incident.Status.ACKNOWLEDGED
        )
        self.message_user(request, f"Acknowledged {updated} incident(s).", messages.SUCCESS)

    @admin.action(description="Mark selected incidents as Resolved")
    def action_resolve(self, request: HttpRequest, queryset) -> None:
        updated = queryset.exclude(status=Incident.Status.RESOLVED).update(
            status=Incident.Status.RESOLVED,
            resolved_at=timezone.now(),
        )
        self.message_user(request, f"Resolved {updated} incident(s).", messages.SUCCESS)
