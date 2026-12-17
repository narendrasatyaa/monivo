"""Notification model for internal alerting and multi-channel delivery logs."""
from __future__ import annotations

from django.db import models
from django.utils import timezone


class Notification(models.Model):
    """Alert emitted by monitoring checks (internal center + future Telegram/Email hooks)."""

    class EventType(models.TextChoices):
        DOWNTIME = "downtime", "Website Downtime"
        RECOVERED = "recovered", "Website Recovered"
        SLOW_RESPONSE = "slow_response", "Slow Response"
        SSL_EXPIRING = "ssl_expiring", "SSL Expiring"
        DISK_FULL = "disk_full", "Storage Warning"
        DB_ERROR = "db_error", "Database Error"

    class Severity(models.TextChoices):
        INFO = "info", "Info"
        SUCCESS = "success", "Success"
        WARNING = "warning", "Warning"
        DANGER = "danger", "Danger"

    class Channel(models.TextChoices):
        INTERNAL = "internal", "Internal"
        TELEGRAM = "telegram", "Telegram"
        EMAIL = "email", "Email"

    class DeliveryStatus(models.TextChoices):
        SENT = "sent", "Sent"
        PENDING = "pending", "Pending"
        FAILED = "failed", "Failed"

    title = models.CharField(max_length=200)
    message = models.TextField()
    event_type = models.CharField(
        max_length=30,
        choices=EventType.choices,
        db_index=True,
    )
    severity = models.CharField(
        max_length=20,
        choices=Severity.choices,
        default=Severity.INFO,
        db_index=True,
    )
    channel = models.CharField(
        max_length=20,
        choices=Channel.choices,
        default=Channel.INTERNAL,
        db_index=True,
    )
    delivery_status = models.CharField(
        max_length=20,
        choices=DeliveryStatus.choices,
        default=DeliveryStatus.SENT,
    )
    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)

    incident = models.ForeignKey(
        "incidents.Incident",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    website = models.ForeignKey(
        "websites.Website",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["is_read", "-created_at"], name="notif_read_created_idx"),
            models.Index(fields=["event_type", "-created_at"], name="notif_event_created_idx"),
        ]

    def __str__(self) -> str:
        return f"[{self.get_event_type_display()}] {self.title}"
