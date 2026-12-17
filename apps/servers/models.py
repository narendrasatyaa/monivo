"""Server and ServerMetric models designed for shared hosting and future multi-VPS expansion."""
from __future__ import annotations

from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel


class Server(TimeStampedModel):
    """Registered server or hosting environment monitored by Monivo."""

    class Environment(models.TextChoices):
        SHARED_HOSTING = "shared_hosting", "cPanel Shared Hosting"
        VPS = "vps", "VPS"
        CLOUD = "cloud", "Cloud Instance"
        LOCAL = "local", "Local Development"

    class CollectorType(models.TextChoices):
        LOCAL_SHARED_HOSTING = "local_shared_hosting", "Local / Shared Hosting Collector"
        REMOTE_AGENT = "remote_agent", "Remote Agent (Future)"

    name = models.CharField(max_length=150, unique=True)
    hostname = models.CharField(max_length=191, blank=True)
    environment = models.CharField(
        max_length=30,
        choices=Environment.choices,
        default=Environment.SHARED_HOSTING,
        db_index=True,
    )
    collector_type = models.CharField(
        max_length=30,
        choices=CollectorType.choices,
        default=CollectorType.LOCAL_SHARED_HOSTING,
    )
    os_info = models.CharField(max_length=191, blank=True)
    python_version = models.CharField(max_length=40, blank=True)
    php_version = models.CharField(max_length=40, blank=True)
    hosting_info = models.CharField(
        max_length=191,
        blank=True,
        help_text="Provider or plan note (e.g., cPanel Shared Hosting - Primary Node).",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    last_collected_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_environment_display()})"


class ServerMetric(models.Model):
    """Time-series host resource snapshot; unavailable metrics are stored safely as NULL."""

    server = models.ForeignKey(
        Server,
        on_delete=models.CASCADE,
        related_name="metrics",
    )
    uptime_seconds = models.BigIntegerField(null=True, blank=True)
    cpu_load_1m = models.FloatField(null=True, blank=True)
    cpu_load_5m = models.FloatField(null=True, blank=True)
    cpu_load_15m = models.FloatField(null=True, blank=True)
    memory_total_mb = models.FloatField(null=True, blank=True)
    memory_used_mb = models.FloatField(null=True, blank=True)
    memory_usage_percent = models.FloatField(null=True, blank=True)
    disk_total_gb = models.FloatField(null=True, blank=True)
    disk_used_gb = models.FloatField(null=True, blank=True)
    disk_available_gb = models.FloatField(null=True, blank=True)
    disk_usage_percent = models.FloatField(null=True, blank=True)
    metric_availability = models.JSONField(default=dict, blank=True)
    collected_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-collected_at"]
        indexes = [
            models.Index(fields=["server", "-collected_at"], name="srv_metric_time_idx"),
        ]

    def __str__(self) -> str:
        disk_str = f"{self.disk_usage_percent}%" if self.disk_usage_percent is not None else "N/A"
        return f"{self.server.name} @ {self.collected_at:%Y-%m-%d %H:%M} (Disk: {disk_str})"
