"""Abstract notification channel contract for extensible alerting."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class NotificationPayload:
    title: str
    message: str
    event_type: str
    severity: str
    incident: object | None = None
    website: object | None = None


class BaseNotificationChannel(ABC):
    """Interface implemented by Internal, Telegram, Email, or future alert channels."""

    channel_name: str = "base"

    @abstractmethod
    def is_enabled(self) -> bool:
        """Return True if this channel is configured and active."""

    @abstractmethod
    def send(self, payload: NotificationPayload) -> bool:
        """Deliver notification and return True on success."""
