"""Email notification channel using Django SMTP configuration."""
from __future__ import annotations

import logging
import os

from django.conf import settings
from django.core.mail import send_mail

from apps.core.models import MonitoringConfiguration
from apps.core.security import sanitize_error_message
from apps.notifications.models import Notification
from apps.notifications.services.channels.base import BaseNotificationChannel, NotificationPayload

logger = logging.getLogger(__name__)


class EmailNotificationChannel(BaseNotificationChannel):
    channel_name = Notification.Channel.EMAIL

    def _get_recipients(self) -> list[str]:
        raw = os.environ.get("MONITOR_ALERT_EMAILS", "")
        return [addr.strip() for addr in raw.split(",") if addr.strip()]

    def is_enabled(self) -> bool:
        config = MonitoringConfiguration.get_solo()
        return bool(config.email_enabled and self._get_recipients())

    def send(self, payload: NotificationPayload) -> bool:
        recipients = self._get_recipients()
        if not recipients:
            return False
        try:
            sent = send_mail(
                subject=f"[Monivo] {payload.title}",
                message=payload.message,
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@example.com"),
                recipient_list=recipients,
                fail_silently=False,
            )
            return sent > 0
        except Exception as exc:
            logger.warning("Email notification failed: %s", sanitize_error_message(str(exc)))
            return False
