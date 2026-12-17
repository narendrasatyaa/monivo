"""Internal database notification channel (always enabled)."""
from __future__ import annotations

from apps.notifications.models import Notification
from apps.notifications.services.channels.base import BaseNotificationChannel, NotificationPayload


class InternalNotificationChannel(BaseNotificationChannel):
    channel_name = Notification.Channel.INTERNAL

    def is_enabled(self) -> bool:
        return True

    def send(self, payload: NotificationPayload) -> bool:
        Notification.objects.create(
            title=payload.title[:200],
            message=payload.message,
            event_type=payload.event_type,
            severity=payload.severity,
            channel=Notification.Channel.INTERNAL,
            delivery_status=Notification.DeliveryStatus.SENT,
            incident=payload.incident,
            website=payload.website,
        )
        return True
