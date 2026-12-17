"""Unit & integration tests for Server Monitoring collectors, commands, and views."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.core.services.host_probe import DiskStats
from apps.incidents.models import Incident
from apps.servers.models import Server, ServerMetric
from apps.servers.services.collector import collect_all_server_metrics


class ServerMonitoringTests(TestCase):
    def setUp(self):
        self.superuser = get_user_model().objects.create_superuser(
            username="srv_admin",
            email="srv@example.com",
            password="StrongTestPassword!2026",
        )

    def test_collect_server_metrics_command_auto_registers_and_records(self):
        call_command("collect_server_metrics")
        self.assertEqual(Server.objects.count(), 1)
        self.assertEqual(ServerMetric.objects.count(), 1)
        server = Server.objects.first()
        self.assertTrue(server.python_version)
        self.assertTrue(server.os_info)

    @patch("apps.servers.services.collector.collect_host_snapshot")
    def test_high_disk_usage_opens_and_resolves_storage_incident(self, mock_snap):
        # Disk at 90% (>= 85% default threshold) -> opens disk_warning incident
        mock_snap.return_value = {
            "hostname": "cpanel-host",
            "os_info": "Linux 5.15",
            "python_version": "3.11.13",
            "php_version": None,
            "uptime_seconds": None,
            "disk": DiskStats(total_gb=100.0, used_gb=90.0, available_gb=10.0, usage_percent=90.0),
            "memory": None,
            "cpu": None,
        }
        collect_all_server_metrics()
        self.assertEqual(
            Incident.objects.filter(incident_type=Incident.IncidentType.DISK_WARNING, status=Incident.Status.OPEN).count(),
            1,
        )

        # Disk drops to 65% -> auto-resolves incident
        mock_snap.return_value["disk"] = DiskStats(total_gb=100.0, used_gb=65.0, available_gb=35.0, usage_percent=65.0)
        collect_all_server_metrics()
        self.assertEqual(
            Incident.objects.filter(incident_type=Incident.IncidentType.DISK_WARNING, status=Incident.Status.RESOLVED).count(),
            1,
        )

    def test_server_detail_view_renders_for_authenticated_staff(self):
        call_command("collect_server_metrics")
        server = Server.objects.first()
        url = reverse("server_detail", args=[server.pk])

        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.superuser)
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(server.name, resp.content.decode("utf-8"))
