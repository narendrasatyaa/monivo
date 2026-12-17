"""Django Unfold admin registrations for core settings and auth models."""
from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group, User
from django.http import HttpRequest
from unfold.admin import ModelAdmin
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from apps.core.models import MonitoringConfiguration

# Set cleaner SaaS console titles instead of generic "Django administration"
admin.site.site_title = "Monivo - Monitor Everything"
admin.site.site_header = "Monivo"
admin.site.index_title = "Operations Dashboard"

# Re-register User and Group using Django Unfold styling
admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm
    compressed_fields = True
    warn_unsaved_form = True


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    compressed_fields = True
    warn_unsaved_form = True


@admin.register(MonitoringConfiguration)
class MonitoringConfigurationAdmin(ModelAdmin):
    list_display = (
        "key",
        "default_timeout_seconds",
        "degraded_response_threshold_ms",
        "ssl_warning_days",
        "disk_warning_percent",
        "history_retention_days",
        "updated_at",
    )
    readonly_fields = ("key", "updated_at")
    compressed_fields = True
    warn_unsaved_form = True

    fieldsets = (
        (
            "Website & HTTP Monitoring Defaults",
            {
                "fields": (
                    "default_timeout_seconds",
                    "degraded_response_threshold_ms",
                    "ssl_warning_days",
                ),
            },
        ),
        (
            "Storage & History Retention",
            {
                "fields": (
                    "disk_warning_percent",
                    "history_retention_days",
                ),
            },
        ),
        (
            "Notification Channels",
            {
                "fields": (
                    "telegram_enabled",
                    "email_enabled",
                ),
            },
        ),
        (
            "Metadata",
            {
                "fields": ("key", "updated_at"),
            },
        ),
    )

    def has_add_permission(self, request: HttpRequest) -> bool:
        if MonitoringConfiguration.objects.exists():
            return False
        return super().has_add_permission(request)

    def has_delete_permission(self, request: HttpRequest, obj=None) -> bool:
        return False
