"""Telegram Bot notification channel (activated via MonitoringConfiguration + .env)."""
from __future__ import annotations

import logging
import os

import requests

from apps.core.models import MonitoringConfiguration
from apps.core.security import sanitize_error_message
from apps.notifications.models import Notification
from apps.notifications.services.channels.base import BaseNotificationChannel, NotificationPayload

logger = logging.getLogger(__name__)


class TelegramNotificationChannel(BaseNotificationChannel):
    channel_name = Notification.Channel.TELEGRAM

    def is_enabled(self) -> bool:
        config = MonitoringConfiguration.get_solo()
        return bool(
            config.telegram_enabled
            and os.environ.get("TELEGRAM_BOT_TOKEN")
            and os.environ.get("TELEGRAM_CHAT_ID")
        )

    def send(self, payload: NotificationPayload) -> bool:
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
        if not token or not chat_id:
            return False

        endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
        text = f"[Monivo | {payload.severity.upper()}]\n{payload.title}\n\n{payload.message}"
        try:
            resp = requests.post(
                endpoint,
                json={"chat_id": chat_id, "text": text},
                timeout=(3, 5),
            )
            ok = resp.status_code == 200
            if not ok:
                logger.warning("Telegram notification returned HTTP %s", resp.status_code)
            return ok
        except requests.RequestException as exc:
            logger.warning("Telegram notification failed: %s", sanitize_error_message(str(exc)))
            return False
