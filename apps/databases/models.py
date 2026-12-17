"""DatabaseConnection and DatabaseCheckLog models (credentials never stored in DB)."""
from __future__ import annotations

from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel


class DatabaseConnection(TimeStampedModel):
    """Monitored database target.

    Credentials are NEVER stored in the database or exposed to the frontend.
    Connections use either a configured Django DATABASES alias (e.g. 'default')
    or an environment-variable prefix (e.g. 'EXT_DB_1' -> EXT_DB_1_USER / EXT_DB_1_PASSWORD).
    """

    class Engine(models.TextChoices):
        MYSQL = "mysql", "MySQL"
        MARIADB = "mariadb", "MariaDB"
        POSTGRESQL = "postgresql", "PostgreSQL"
        SQLITE = "sqlite", "SQLite"

    class Status(models.TextChoices):
        CONNECTED = "connected", "Connected"
        ERROR = "error", "Connection Error"
        UNKNOWN = "unknown", "Unknown"

    name = models.CharField(max_length=150, unique=True)
    server = models.ForeignKey(
        "servers.Server",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="databases",
    )
    django_alias = models.CharField(
        max_length=50,
        blank=True,
        default="default",
        help_text="Django DATABASES alias (e.g., 'default'). Leave blank for external env-configured DB.",
    )
    engine = models.CharField(
        max_length=20,
        choices=Engine.choices,
        default=Engine.MYSQL,
        db_index=True,
    )
    database_name = models.CharField(max_length=150)
    host = models.CharField(max_length=191, blank=True, default="127.0.0.1")
    port = models.PositiveIntegerField(null=True, blank=True, default=3306)
    credential_env_prefix = models.CharField(
        max_length=60,
        blank=True,
        help_text=(
            "Optional .env prefix for external MySQL monitoring (reads <PREFIX>_USER and "
            "<PREFIX>_PASSWORD from environment only). Never enter raw passwords here."
        ),
    )
    is_active = models.BooleanField(default=True, db_index=True)

    # Latest telemetry snapshot
    current_status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UNKNOWN,
        db_index=True,
    )
    database_version = models.CharField(max_length=100, blank=True)
    database_size_mb = models.FloatField(null=True, blank=True)
    table_count = models.PositiveIntegerField(null=True, blank=True)
    last_latency_ms = models.PositiveIntegerField(null=True, blank=True)
    last_error_message = models.CharField(max_length=500, blank=True)
    last_successful_connection_at = models.DateTimeField(null=True, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Database Connection"
        verbose_name_plural = "Database Connections"

    def __str__(self) -> str:
        return f"{self.name} ({self.database_name})"


class DatabaseCheckLog(models.Model):
    """Historical log of database connectivity checks and sanitized connection errors."""

    database_connection = models.ForeignKey(
        DatabaseConnection,
        on_delete=models.CASCADE,
        related_name="check_logs",
    )
    is_connected = models.BooleanField(default=False, db_index=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    database_size_mb = models.FloatField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    checked_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-checked_at"]
        verbose_name = "Database Check Log"
        verbose_name_plural = "Database Connection History"
        indexes = [
            models.Index(fields=["database_connection", "-checked_at"], name="db_log_conn_time_idx"),
            models.Index(fields=["is_connected", "-checked_at"], name="db_log_status_time_idx"),
        ]

    def __str__(self) -> str:
        state = "Connected" if self.is_connected else "Error"
        return f"{self.database_connection.name} [{state}] @ {self.checked_at:%Y-%m-%d %H:%M}"
