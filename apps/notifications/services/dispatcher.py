"""Multi-channel notification dispatcher for Monivo."""
from __future__ import annotations

import logging

from apps.notifications.services.channels.base import BaseNotificationChannel, NotificationPayload
from apps.notifications.services.channels.email import EmailNotificationChannel
from apps.notifications.services.channels.internal import InternalNotificationChannel
from apps.notifications.services.channels.telegram import TelegramNotificationChannel

logger = logging.getLogger(__name__)


class NotificationDispatcher:
    """Routes monitoring alerts to the internal center and any enabled external channels."""

    @classmethod
    def get_channels(cls) -> list[BaseNotificationChannel]:
        return [
            InternalNotificationChannel(),
            TelegramNotificationChannel(),
            EmailNotificationChannel(),
        ]

    @classmethod
    def dispatch(
        cls,
        *,
        title: str,
        message: str,
        event_type: str,
        severity: str = "info",
        incident=None,
        website=None,
    ) -> dict[str, bool]:
        payload = NotificationPayload(
            title=title,
            message=message,
            event_type=event_type,
            severity=severity,
            incident=incident,
            website=website,
        )
        results: dict[str, bool] = {}
        for channel in cls.get_channels():
            try:
                if channel.is_enabled():
                    results[channel.channel_name] = channel.send(payload)
            except Exception:  # pragma: no cover - defensive guard
                logger.exception("Notification channel '%s' failed.", channel.channel_name)
                results[channel.channel_name] = False
        return results
