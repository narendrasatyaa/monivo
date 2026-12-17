"""Unit & integration tests for Database Monitoring service and commands."""
from django.core.management import call_command
from django.test import TestCase

from apps.databases.models import DatabaseCheckLog, DatabaseConnection
from apps.databases.services.db_checker import check_database_connection
from apps.incidents.models import Incident
from apps.notifications.models import Notification


class DatabaseMonitoringTests(TestCase):
    def test_check_databases_command_monitors_default_mysql(self):
        call_command("check_databases")
        self.assertEqual(DatabaseConnection.objects.count(), 1)
        self.assertEqual(DatabaseCheckLog.objects.count(), 1)

        db_conn = DatabaseConnection.objects.first()
        self.assertEqual(db_conn.current_status, DatabaseConnection.Status.CONNECTED)
        self.assertIsNotNone(db_conn.last_successful_connection_at)
        self.assertIsNotNone(db_conn.last_latency_ms)

    def test_invalid_database_alias_logs_error_and_opens_incident(self):
        broken = DatabaseConnection.objects.create(
            name="Broken External DB",
            django_alias="nonexistent_alias",
            engine=DatabaseConnection.Engine.MYSQL,
            database_name="missing_db",
        )
        outcome = check_database_connection(broken)
        self.assertFalse(outcome.is_connected)
        broken.refresh_from_db()
        self.assertEqual(broken.current_status, DatabaseConnection.Status.ERROR)
        self.assertEqual(DatabaseCheckLog.objects.filter(database_connection=broken, is_connected=False).count(), 1)
        self.assertEqual(Incident.objects.filter(incident_type=Incident.IncidentType.DB_FAILURE).count(), 1)
        self.assertEqual(Notification.objects.filter(event_type=Notification.EventType.DB_ERROR).count(), 1)
