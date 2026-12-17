"""Incident deduplication, escalation, and auto-resolution service."""
from __future__ import annotations

import logging

from django.db import transaction
from django.utils import timezone

from apps.core.security import sanitize_error_message
from apps.incidents.models import Incident

logger = logging.getLogger(__name__)

_SEVERITY_RANK = {
    Incident.Severity.INFO: 1,
    Incident.Severity.WARNING: 2,
    Incident.Severity.HIGH: 3,
    Incident.Severity.CRITICAL: 4,
}


class IncidentManager:
    """Centralized service for opening, deduplicating, and resolving incidents."""

    @classmethod
    def record_incident(
        cls,
        *,
        dedup_key: str,
        incident_type: str,
        title: str,
        description: str,
        severity: str = Incident.Severity.HIGH,
        website=None,
        server=None,
        database_connection=None,
    ) -> tuple[Incident, bool]:
        """Record an incident with deduplication against active open/acknowledged incidents.

        Returns (incident, created). When an active incident with the same dedup_key exists,
        increments occurrence_count and updates last_seen_at instead of creating a duplicate.
        """
        now = timezone.now()
        clean_desc = sanitize_error_message(description, max_length=1000)

        with transaction.atomic():
            active = (
                Incident.objects.select_for_update()
                .filter(
                    dedup_key=dedup_key,
                    status__in=[Incident.Status.OPEN, Incident.Status.ACKNOWLEDGED],
                )
                .order_by("-started_at")
                .first()
            )

            if active is not None:
                active.occurrence_count += 1
                active.last_seen_at = now
                if clean_desc:
                    active.description = clean_desc
                # Escalate severity if new check is more severe
                if _SEVERITY_RANK.get(severity, 0) > _SEVERITY_RANK.get(active.severity, 0):
                    active.severity = severity
                active.save(
                    update_fields=["occurrence_count", "last_seen_at", "description", "severity"]
                )
                return active, False

            incident = Incident.objects.create(
                title=title[:200],
                incident_type=incident_type,
                dedup_key=dedup_key[:150],
                severity=severity,
                status=Incident.Status.OPEN,
                description=clean_desc,
                website=website,
                server=server,
                database_connection=database_connection,
                occurrence_count=1,
                started_at=now,
                last_seen_at=now,
            )
            logger.warning("Opened incident #%s [%s]: %s", incident.pk, severity, incident.title)
            return incident, True

    @classmethod
    def resolve_by_dedup_key(
        cls,
        *,
        dedup_key: str,
        resolution_note: str = "",
    ) -> list[Incident]:
        """Auto-resolve all active incidents matching dedup_key."""
        now = timezone.now()
        resolved: list[Incident] = []

        with transaction.atomic():
            active_qs = Incident.objects.select_for_update().filter(
                dedup_key=dedup_key,
                status__in=[Incident.Status.OPEN, Incident.Status.ACKNOWLEDGED],
            )
            for incident in active_qs:
                incident.status = Incident.Status.RESOLVED
                incident.resolved_at = now
                incident.last_seen_at = now
                if resolution_note:
                    sep = "\n" if incident.description else ""
                    incident.description = f"{incident.description}{sep}Resolved: {resolution_note}"
                incident.save(
                    update_fields=["status", "resolved_at", "last_seen_at", "description"]
                )
                resolved.append(incident)
                logger.info("Resolved incident #%s: %s", incident.pk, incident.title)

        return resolved
