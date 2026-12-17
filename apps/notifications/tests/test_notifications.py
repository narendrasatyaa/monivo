"""Unit tests for Notification Center and pluggable channel dispatcher."""
import os
from unittest.mock import MagicMock, patch

from django.test import TestCase

from apps.core.models import MonitoringConfiguration
from apps.notifications.models import Notification
from apps.notifications.services.dispatcher import NotificationDispatcher


class NotificationDispatcherTests(TestCase):
    def test_dispatches_to_internal_channel_by_default(self):
        results = NotificationDispatcher.dispatch(
            title="Disk Warning",
            message="Disk usage reached 88%",
            event_type=Notification.EventType.DISK_FULL,
            severity=Notification.Severity.WARNING,
        )
        self.assertEqual(results, {"internal": True})
        self.assertEqual(Notification.objects.count(), 1)
        notif = Notification.objects.first()
        self.assertFalse(notif.is_read)

    @patch("apps.notifications.services.channels.telegram.requests.post")
    def test_telegram_channel_fires_when_enabled_and_configured(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200)
        cfg = MonitoringConfiguration.get_solo()
        cfg.telegram_enabled = True
        cfg.save()

        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "fake-token", "TELEGRAM_CHAT_ID": "12345"}):
            results = NotificationDispatcher.dispatch(
                title="Site Down",
                message="Demo site returned HTTP 500",
                event_type=Notification.EventType.DOWNTIME,
                severity=Notification.Severity.DANGER,
            )

        self.assertTrue(results.get("internal"))
        self.assertTrue(results.get("telegram"))
        mock_post.assert_called_once()
