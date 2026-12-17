"""Core abstract base models and global monitoring configuration."""
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class TimeStampedModel(models.Model):
    """Abstract base model providing timezone-aware creation and update timestamps."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class MonitoringConfiguration(models.Model):
    """Global singleton-style configuration for monitoring thresholds and retention."""

    DEFAULT_KEY = "default"

    key = models.CharField(
        max_length=50,
        unique=True,
        default=DEFAULT_KEY,
        editable=False,
    )
    default_timeout_seconds = models.PositiveSmallIntegerField(
        default=10,
        validators=[MinValueValidator(2), MaxValueValidator(60)],
        help_text="Default HTTP request timeout in seconds for website checks.",
    )
    degraded_response_threshold_ms = models.PositiveIntegerField(
        default=2000,
        validators=[MinValueValidator(100), MaxValueValidator(30000)],
        help_text="Response time in milliseconds above which a website is marked degraded.",
    )
    ssl_warning_days = models.PositiveSmallIntegerField(
        default=14,
        validators=[MinValueValidator(1), MaxValueValidator(90)],
        help_text="Trigger SSL expiration warnings when fewer than this many days remain.",
    )
    disk_warning_percent = models.PositiveSmallIntegerField(
        default=85,
        validators=[MinValueValidator(50), MaxValueValidator(99)],
        help_text="Trigger server storage warnings above this usage percentage.",
    )
    history_retention_days = models.PositiveSmallIntegerField(
        default=30,
        validators=[MinValueValidator(7), MaxValueValidator(365)],
        help_text="Number of days to retain detailed monitoring history records.",
    )
    telegram_enabled = models.BooleanField(
        default=False,
        help_text="Enable Telegram Bot notifications (requires TELEGRAM_BOT_TOKEN in .env).",
    )
    email_enabled = models.BooleanField(
        default=False,
        help_text="Enable email notifications (requires SMTP configuration in .env).",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Monitoring Configuration"
        verbose_name_plural = "Monitoring Configuration"

    def __str__(self) -> str:
        return f"Global Monitoring Config (timeout={self.default_timeout_seconds}s, retention={self.history_retention_days}d)"

    @classmethod
    def get_solo(cls) -> "MonitoringConfiguration":
        """Return the active global configuration, creating defaults if absent."""
        config, _ = cls.objects.get_or_create(key=cls.DEFAULT_KEY)
        return config
