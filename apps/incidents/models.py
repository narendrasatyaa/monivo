"""Incident model with deduplication keys and lifecycle timestamps."""
from __future__ import annotations

from django.db import models
from django.utils import timezone


class Incident(models.Model):
    """Tracked outage, error, SSL warning, disk warning, or database connectivity incident."""

    class IncidentType(models.TextChoices):
        WEBSITE_DOWN = "website_down", "Website Unavailable"
        HTTP_5XX = "http_5xx", "HTTP 5xx Error"
        TIMEOUT = "timeout", "Connection Timeout"
        SSL_WARNING = "ssl_warning", "SSL Certificate Warning"
        DB_FAILURE = "db_failure", "Database Connection Failure"
        DISK_WARNING = "disk_warning", "Server Storage Warning"

    class Severity(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        RESOLVED = "resolved", "Resolved"

    title = models.CharField(max_length=200)
    incident_type = models.CharField(
        max_length=30,
        choices=IncidentType.choices,
        db_index=True,
    )
    dedup_key = models.CharField(
        max_length=150,
        db_index=True,
        help_text="Deterministic key used to deduplicate recurring alerts for the same root issue.",
    )
    severity = models.CharField(
        max_length=20,
        choices=Severity.choices,
        default=Severity.HIGH,
        db_index=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    description = models.TextField(blank=True)

    website = models.ForeignKey(
        "websites.Website",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="incidents",
    )
    server = models.ForeignKey(
        "servers.Server",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incidents",
    )
    database_connection = models.ForeignKey(
        "databases.DatabaseConnection",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="incidents",
    )

    occurrence_count = models.PositiveIntegerField(default=1)
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_seen_at = models.DateTimeField(default=timezone.now)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [
            models.Index(fields=["dedup_key", "status"], name="inc_dedup_status_idx"),
            models.Index(fields=["status", "-started_at"], name="inc_status_started_idx"),
        ]

    def __str__(self) -> str:
        return f"[{self.get_status_display()}] {self.title}"

    @property
    def target_name(self) -> str:
        if self.website_id:
            return self.website.name
        if self.database_connection_id:
            return self.database_connection.name
        if self.server_id:
            return self.server.name
        return "System"
