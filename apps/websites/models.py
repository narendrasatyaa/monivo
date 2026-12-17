"""Website and MonitoringCheck models for HTTP & SSL monitoring."""
from __future__ import annotations

from datetime import timedelta

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel
from apps.core.security import validate_monitoring_url


class Website(TimeStampedModel):
    """A demo website or web application registered for availability monitoring."""

    class Environment(models.TextChoices):
        PRODUCTION = "production", "Production"
        STAGING = "staging", "Staging"
        DEMO = "demo", "Demo"

    class Status(models.TextChoices):
        ONLINE = "online", "Online"
        DEGRADED = "degraded", "Degraded"
        OFFLINE = "offline", "Offline"
        UNKNOWN = "unknown", "Unknown"

    class SSLStatus(models.TextChoices):
        VALID = "valid", "Valid"
        EXPIRING = "expiring", "Expiring Soon"
        EXPIRED = "expired", "Expired"
        UNAVAILABLE = "unavailable", "Unavailable"

    name = models.CharField(max_length=150, db_index=True)
    url = models.URLField(max_length=500, help_text="Full http:// or https:// target URL.")
    description = models.TextField(blank=True)
    environment = models.CharField(
        max_length=20,
        choices=Environment.choices,
        default=Environment.DEMO,
        db_index=True,
    )
    category = models.CharField(
        max_length=80,
        blank=True,
        default="Web App",
        db_index=True,
        help_text="Logical grouping such as Skripsi Demo, Landing Page, or API.",
    )
    server = models.ForeignKey(
        "servers.Server",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="websites",
        help_text="Optional host server running this website.",
    )
    monitoring_interval = models.PositiveSmallIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(1440)],
        help_text="Check frequency in minutes.",
    )
    expected_http_status = models.PositiveSmallIntegerField(
        default=200,
        validators=[MinValueValidator(100), MaxValueValidator(599)],
        help_text="Expected HTTP status code for a healthy response.",
    )
    timeout_seconds = models.PositiveSmallIntegerField(
        default=10,
        validators=[MinValueValidator(2), MaxValueValidator(60)],
        help_text="Maximum request timeout in seconds.",
    )
    degraded_threshold_ms = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(100), MaxValueValidator(30000)],
        help_text="Optional per-site degraded threshold (ms). Leave blank to use global config.",
    )
    is_active = models.BooleanField(default=True, db_index=True)

    # Read-optimized latest telemetry snapshot (updated after every check)
    current_status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UNKNOWN,
        db_index=True,
    )
    last_http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    last_response_time_ms = models.PositiveIntegerField(null=True, blank=True)
    last_error_message = models.CharField(max_length=500, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_successful_check_at = models.DateTimeField(null=True, blank=True)

    # SSL certificate telemetry
    ssl_status = models.CharField(
        max_length=20,
        choices=SSLStatus.choices,
        default=SSLStatus.UNAVAILABLE,
        db_index=True,
    )
    ssl_expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    ssl_issuer = models.CharField(max_length=191, blank=True)
    ssl_checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["is_active", "current_status"], name="web_active_status_idx"),
            models.Index(fields=["is_active", "last_checked_at"], name="web_active_checked_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_environment_display()})"

    def clean(self) -> None:
        super().clean()
        if self.url:
            # Validate scheme, credentials, hostnames & IP literals on save (DNS is re-checked at request time)
            self.url = validate_monitoring_url(self.url, resolve_dns=False)

    @property
    def ssl_days_remaining(self) -> int | None:
        if not self.ssl_expires_at:
            return None
        delta = self.ssl_expires_at - timezone.now()
        return delta.days

    def is_due_for_check(self, now=None) -> bool:
        """Return True if this active website is due for a monitoring check."""
        if not self.is_active:
            return False
        if self.last_checked_at is None:
            return True
        now = now or timezone.now()
        next_due = self.last_checked_at + timedelta(minutes=self.monitoring_interval)
        # Allow a 20-second grace window so cron jitter doesn't skip checks
        return now >= (next_due - timedelta(seconds=20))


class MonitoringCheck(models.Model):
    """Structured historical record of a single website HTTP check."""

    class Result(models.TextChoices):
        UP = "up", "Online"
        DEGRADED = "degraded", "Degraded"
        DOWN = "down", "Offline"
        TIMEOUT = "timeout", "Timeout"
        ERROR = "error", "Error"

    website = models.ForeignKey(
        Website,
        on_delete=models.CASCADE,
        related_name="checks",
    )
    http_status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    response_time_ms = models.PositiveIntegerField(null=True, blank=True)
    result = models.CharField(
        max_length=20,
        choices=Result.choices,
        db_index=True,
    )
    is_success = models.BooleanField(default=False, db_index=True)
    error_message = models.TextField(blank=True)
    checked_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-checked_at"]
        verbose_name = "Monitoring Check"
        verbose_name_plural = "Monitoring History"
        indexes = [
            models.Index(fields=["website", "-checked_at"], name="chk_site_time_idx"),
            models.Index(fields=["result", "-checked_at"], name="chk_result_time_idx"),
            models.Index(fields=["is_success", "-checked_at"], name="chk_success_time_idx"),
        ]

    def __str__(self) -> str:
        status_str = str(self.http_status_code) if self.http_status_code else "N/A"
        return f"{self.website.name} [{self.get_result_display()} / {status_str}]"
