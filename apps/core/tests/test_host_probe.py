"""Unit tests for safe read-only host and server telemetry probes."""
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.core.services.host_probe import (
    collect_host_snapshot,
    format_uptime,
    probe_cpu_load,
    probe_disk_usage,
    probe_php_version,
)


class HostProbeTests(SimpleTestCase):
    def test_format_uptime(self):
        self.assertIsNone(format_uptime(None))
        self.assertIsNone(format_uptime(-5))
        self.assertEqual(format_uptime(45), "0m")
        self.assertEqual(format_uptime(3665), "1h 1m")
        self.assertEqual(format_uptime(90061), "1d 1h 1m")

    def test_probe_disk_usage_returns_valid_stats(self):
        stats = probe_disk_usage()
        self.assertIsNotNone(stats)
        self.assertGreater(stats.total_gb, 0)
        self.assertGreaterEqual(stats.usage_percent, 0)
        self.assertLessEqual(stats.usage_percent, 100)

    @patch("apps.core.services.host_probe.shutil.disk_usage", side_effect=PermissionError("denied"))
    def test_probe_disk_usage_gracefully_returns_none_when_restricted(self, _mock):
        self.assertIsNone(probe_disk_usage())

    @patch("apps.core.services.host_probe.os.getloadavg", side_effect=OSError("restricted"))
    def test_probe_cpu_load_gracefully_returns_none_when_restricted(self, _mock):
        self.assertIsNone(probe_cpu_load())

    @patch("apps.core.services.host_probe.shutil.which", return_value=None)
    def test_probe_php_version_returns_none_when_absent(self, _mock):
        self.assertIsNone(probe_php_version())

    @patch("apps.core.services.host_probe._collect_cpanel_uapi_metrics", return_value=None)
    @patch("apps.core.services.host_probe.probe_disk_usage", return_value=None)
    @patch("apps.core.services.host_probe.probe_memory_usage", return_value=None)
    @patch("apps.core.services.host_probe.probe_cpu_load", return_value=None)
    @patch("apps.core.services.host_probe.probe_server_uptime_seconds", return_value=None)
    @patch("apps.core.services.host_probe.probe_php_version", return_value=None)
    def test_collect_host_snapshot_handles_all_unavailable_gracefully(self, *_mocks):
        snapshot = collect_host_snapshot(disk_warning_percent=85)
        self.assertIsNone(snapshot["disk"])
        self.assertIsNone(snapshot["memory"])
        self.assertIsNone(snapshot["cpu"])
        self.assertIsNone(snapshot["uptime_display"])
        self.assertIsNone(snapshot["php_version"])
        self.assertEqual(snapshot["disk_state"], "neutral")
        self.assertTrue(snapshot["python_version"])
        self.assertTrue(snapshot["os_info"])

    @patch("apps.core.services.host_probe._run_uapi_json")
    def test_cpanel_uapi_account_metrics_override_shared_host_metrics(self, mock_uapi):
        def fake_uapi(module, func, timeout=2.5):
            if module == "ResourceUsage":
                return {
                    "status": 1,
                    "data": [
                        {
                            "id": "disk_usage",
                            "description": "Disk Usage",
                            "usage": 5136322560,
                            "maximum": "26843545600",
                        },
                        {
                            "id": "lvepmem",
                            "description": "Physical Memory Usage",
                            "usage": 154717388,
                            "maximum": 3221225472,
                        },
                        {
                            "id": "lveep",
                            "description": "Entry Processes",
                            "usage": 3,
                            "maximum": 40,
                        },
                        {
                            "id": "lvenproc",
                            "description": "Number Of Processes",
                            "usage": 8,
                            "maximum": 80,
                        },
                    ],
                }
            return None

        mock_uapi.side_effect = fake_uapi
        snapshot = collect_host_snapshot(disk_warning_percent=85)

        self.assertTrue(snapshot["is_cpanel"])
        self.assertEqual(snapshot["disk"].source, "cpanel_quota")
        self.assertEqual(snapshot["disk"].total_gb, 25.0)
        self.assertEqual(snapshot["disk"].used_gb, 4.78)
        self.assertEqual(snapshot["disk"].usage_percent, 19.1)

        self.assertEqual(snapshot["memory"].source, "cpanel_lve")
        self.assertEqual(snapshot["memory"].total_gb, 3.0)
        self.assertEqual(snapshot["memory"].usage_percent, 4.8)
        self.assertIn("MB", snapshot["memory"].used_display)

        self.assertEqual(snapshot["cpu"].source, "cpanel_lve")
        self.assertEqual(snapshot["cpu"].entry_processes_used, 3)
        self.assertEqual(snapshot["cpu"].entry_processes_max, 40)
        self.assertEqual(snapshot["cpu"].total_processes_used, 8)
        self.assertEqual(snapshot["cpu"].total_processes_max, 80)
        self.assertEqual(snapshot["cpu_state"], "success")
