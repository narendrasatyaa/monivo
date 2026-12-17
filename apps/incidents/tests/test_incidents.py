"""Unit tests for Incident deduplication, escalation, and auto-resolution."""
from django.test import TestCase

from apps.incidents.models import Incident
from apps.incidents.services.manager import IncidentManager


class IncidentManagerTests(TestCase):
    def test_deduplication_escalation_and_new_incident_after_resolve(self):
        inc1, created1 = IncidentManager.record_incident(
            dedup_key="site:1:availability",
            incident_type=Incident.IncidentType.TIMEOUT,
            title="Timeout on Demo",
            description="Timed out",
            severity=Incident.Severity.WARNING,
        )
        self.assertTrue(created1)
        self.assertEqual(inc1.occurrence_count, 1)

        # Duplicate with higher severity escalates instead of creating second row
        inc2, created2 = IncidentManager.record_incident(
            dedup_key="site:1:availability",
            incident_type=Incident.IncidentType.HTTP_5XX,
            title="HTTP 500 on Demo",
            description="Server error 500",
            severity=Incident.Severity.CRITICAL,
        )
        self.assertFalse(created2)
        self.assertEqual(inc1.pk, inc2.pk)
        self.assertEqual(inc2.occurrence_count, 2)
        self.assertEqual(inc2.severity, Incident.Severity.CRITICAL)

        # Auto-resolve closes active incident
        resolved = IncidentManager.resolve_by_dedup_key(dedup_key="site:1:availability")
        self.assertEqual(len(resolved), 1)
        self.assertEqual(resolved[0].status, Incident.Status.RESOLVED)

        # New outage after resolution creates a fresh incident
        inc3, created3 = IncidentManager.record_incident(
            dedup_key="site:1:availability",
            incident_type=Incident.IncidentType.WEBSITE_DOWN,
            title="Down again",
            description="Connection refused",
            severity=Incident.Severity.CRITICAL,
        )
        self.assertTrue(created3)
        self.assertNotEqual(inc3.pk, inc1.pk)
        self.assertEqual(Incident.objects.count(), 2)
