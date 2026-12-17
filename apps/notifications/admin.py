"""Django Unfold admin for Notification Center."""
from __future__ import annotations

from django.contrib import admin, messages
from django.http import HttpRequest
from django.utils import timezone
from django.utils.html import format_html
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import RangeDateFilter

from apps.notifications.models import Notification


def unread_notifications_badge(request: HttpRequest) -> str:
    """Return unread internal notification count badge for Unfold sidebar (empty when 0)."""
    count = Notification.objects.filter(
        channel=Notification.Channel.INTERNAL,
        is_read=False,
    ).count()
    return str(count) if count > 0 else ""


@admin.register(Notification)
class NotificationAdmin(ModelAdmin):
    list_display = (
        "title",
        "event_type",
        "severity_badge",
        "channel",
        "read_badge",
        "website",
        "created_at",
    )
    list_filter = (
        "is_read",
        "severity",
        "event_type",
        "channel",
        ("created_at", RangeDateFilter),
    )
    list_filter_submit = True
    search_fields = ("title", "message", "website__name")
    list_select_related = ("website", "incident")
    readonly_fields = (
        "title",
        "message",
        "event_type",
        "severity",
        "channel",
        "delivery_status",
        "incident",
        "website",
        "created_at",
        "read_at",
    )
    actions = ("action_mark_read", "action_mark_unread")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    @admin.display(description="Severity", ordering="severity")
    def severity_badge(self, obj: Notification) -> str:
        mapping = {
            Notification.Severity.SUCCESS: ("success", "Success"),
            Notification.Severity.WARNING: ("warning", "Warning"),
            Notification.Severity.DANGER: ("danger", "Alert"),
            Notification.Severity.INFO: ("neutral", "Info"),
        }
        variant, label = mapping.get(obj.severity, ("neutral", obj.severity))
        return format_html('<span class="dm-badge dm-badge-{}">{}</span>', variant, label)

    @admin.display(description="State", ordering="is_read")
    def read_badge(self, obj: Notification) -> str:
        if obj.is_read:
            return format_html('<span class="dm-badge dm-badge-neutral">Read</span>')
        return format_html(
            '<span class="dm-badge dm-badge-warning"><span class="dm-dot dm-dot-warning"></span>Unread</span>'
        )

    @admin.action(description="Mark selected notifications as read")
    def action_mark_read(self, request: HttpRequest, queryset) -> None:
        updated = queryset.filter(is_read=False).update(is_read=True, read_at=timezone.now())
        self.message_user(request, f"Marked {updated} notification(s) as read.", messages.SUCCESS)

    @admin.action(description="Mark selected notifications as unread")
    def action_mark_unread(self, request: HttpRequest, queryset) -> None:
        updated = queryset.filter(is_read=True).update(is_read=False, read_at=None)
        self.message_user(request, f"Marked {updated} notification(s) as unread.", messages.SUCCESS)
