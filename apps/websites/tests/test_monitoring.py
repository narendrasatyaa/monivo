"""Unit & integration tests for Website Monitoring, HTTP/SSL engines, cleanup, and views."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock, patch

import requests
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.security import SSRFValidationError
from apps.incidents.models import Incident
from apps.notifications.models import Notification
from apps.websites.models import MonitoringCheck, Website
from apps.websites.services.cleanup import cleanup_old_monitoring_data
from apps.websites.services.http_checker import check_website
from apps.websites.services.ssl_checker import check_website_ssl


def _mock_response(status_code: int = 200, headers: dict | None = None, is_redirect: bool = False):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.is_redirect = is_redirect
    resp.is_permanent_redirect = False
    resp.close = MagicMock()
    return resp


class WebsiteMonitoringTests(TestCase):
    def setUp(self):
        self.website = Website.objects.create(
            name="Skripsi Portal Demo",
            url="https://example.com",
            environment=Website.Environment.DEMO,
            category="Skripsi",
            monitoring_interval=5,
            expected_http_status=200,
            timeout_seconds=10,
            degraded_threshold_ms=1000,
            is_active=True,
        )
        self.superuser = get_user_model().objects.create_superuser(
            username="ops_admin",
            email="ops@example.com",
            password="StrongTestPassword!2026",
        )

    def test_website_clean_rejects_private_ssrf_url(self):
        bad_site = Website(name="Local Probe", url="http://127.0.0.1:8080/admin")
        with self.assertRaises(SSRFValidationError):
            bad_site.clean()

    @patch("apps.websites.services.http_checker.validate_monitoring_url", side_effect=lambda u, **kw: u)
    def test_http_check_online_then_5xx_dedup_then_recovery(self, _mock_ssrf):
        session = MagicMock()

        # 1. Initial healthy 200 check
        session.get.return_value = _mock_response(200)
        outcome_ok = check_website(self.website, session=session)
        self.assertEqual(outcome_ok.new_status, Website.Status.ONLINE)
        self.assertEqual(outcome_ok.http_status_code, 200)
        self.assertEqual(Incident.objects.count(), 0)

        # 2. First HTTP 503 failure -> opens incident + sends 1 downtime notification
        session.get.return_value = _mock_response(503)
        outcome_down_1 = check_website(self.website, session=session)
        self.assertEqual(outcome_down_1.new_status, Website.Status.OFFLINE)
        self.assertEqual(Incident.objects.count(), 1)
        inc = Incident.objects.first()
        self.assertEqual(inc.incident_type, Incident.IncidentType.HTTP_5XX)
        self.assertEqual(inc.occurrence_count, 1)
        self.assertEqual(Notification.objects.filter(event_type=Notification.EventType.DOWNTIME).count(), 1)

        # 3. Repeated HTTP 503 -> deduplicated (still 1 incident, occurrence_count=2, no duplicate alert)
        check_website(self.website, session=session)
        self.assertEqual(Incident.objects.count(), 1)
        inc.refresh_from_db()
        self.assertEqual(inc.occurrence_count, 2)
        self.assertEqual(Notification.objects.filter(event_type=Notification.EventType.DOWNTIME).count(), 1)

        # 4. Recovery HTTP 200 -> resolves incident and emits recovery notification
        session.get.return_value = _mock_response(200)
        outcome_rec = check_website(self.website, session=session)
        self.assertEqual(outcome_rec.new_status, Website.Status.ONLINE)
        inc.refresh_from_db()
        self.assertEqual(inc.status, Incident.Status.RESOLVED)
        self.assertIsNotNone(inc.resolved_at)
        self.assertEqual(Notification.objects.filter(event_type=Notification.EventType.RECOVERED).count(), 1)

    @patch("apps.websites.services.http_checker.validate_monitoring_url", side_effect=lambda u, **kw: u)
    def test_http_check_timeout_creates_timeout_incident(self, _mock_ssrf):
        session = MagicMock()
        session.get.side_effect = requests.Timeout("Read timed out")

        outcome = check_website(self.website, session=session)
        self.assertEqual(outcome.new_status, Website.Status.OFFLINE)
        self.assertEqual(outcome.check.result, MonitoringCheck.Result.TIMEOUT)
        inc = Incident.objects.first()
        self.assertIsNotNone(inc)
        self.assertEqual(inc.incident_type, Incident.IncidentType.TIMEOUT)

    @patch("apps.websites.services.http_checker._perform_safe_http_get")
    def test_slow_response_marks_degraded_and_notifies(self, mock_get):
        mock_get.return_value = (_mock_response(200), 1500)
        outcome = check_website(self.website)
        self.assertEqual(outcome.new_status, Website.Status.DEGRADED)
        self.assertEqual(outcome.check.result, MonitoringCheck.Result.DEGRADED)
        self.assertTrue(outcome.check.is_success)
        self.assertEqual(Notification.objects.filter(event_type=Notification.EventType.SLOW_RESPONSE).count(), 1)

    def test_redirect_to_localhost_is_blocked_by_ssrf_policy(self):
        session = MagicMock()
        session.get.return_value = _mock_response(
            302,
            headers={"Location": "http://127.0.0.1/internal"},
            is_redirect=True,
        )
        with patch("apps.core.security.socket.getaddrinfo") as mock_dns:
            mock_dns.return_value = [(2, 1, 6, "", ("93.184.216.34", 443))]
            outcome = check_website(self.website, session=session)

        self.assertEqual(outcome.new_status, Website.Status.OFFLINE)
        self.assertIn("SSRF", outcome.error_message)

    @patch("apps.websites.services.ssl_checker.validate_monitoring_url", side_effect=lambda u, **kw: u)
    @patch("apps.websites.services.ssl_checker._fetch_certificate_info")
    def test_ssl_expiring_opens_incident_and_valid_resolves(self, mock_cert, _mock_ssrf):
        # Expiring in 5 days (default threshold 14d)
        mock_cert.return_value = (timezone.now() + timedelta(days=5), "Let's Encrypt")
        res = check_website_ssl(self.website)
        self.assertEqual(res.ssl_status, Website.SSLStatus.EXPIRING)
        self.assertEqual(Incident.objects.filter(incident_type=Incident.IncidentType.SSL_WARNING, status=Incident.Status.OPEN).count(), 1)
        self.assertEqual(Notification.objects.filter(event_type=Notification.EventType.SSL_EXPIRING).count(), 1)

        # Renewed for 85 days -> auto-resolves
        mock_cert.return_value = (timezone.now() + timedelta(days=85), "Let's Encrypt")
        res2 = check_website_ssl(self.website)
        self.assertEqual(res2.ssl_status, Website.SSLStatus.VALID)
        self.assertEqual(Incident.objects.filter(incident_type=Incident.IncidentType.SSL_WARNING, status=Incident.Status.RESOLVED).count(), 1)

    def test_cleanup_old_monitoring_data_prunes_only_expired_rows(self):
        old_time = timezone.now() - timedelta(days=45)
        recent_time = timezone.now() - timedelta(hours=2)

        MonitoringCheck.objects.create(
            website=self.website,
            http_status_code=200,
            response_time_ms=120,
            result=MonitoringCheck.Result.UP,
            is_success=True,
            checked_at=old_time,
        )
        MonitoringCheck.objects.create(
            website=self.website,
            http_status_code=200,
            response_time_ms=110,
            result=MonitoringCheck.Result.UP,
            is_success=True,
            checked_at=recent_time,
        )

        stats = cleanup_old_monitoring_data(retention_days=30)
        self.assertEqual(stats["monitoring_checks_deleted"], 1)
        self.assertEqual(MonitoringCheck.objects.count(), 1)

    def test_website_detail_view_requires_auth_and_renders_charts(self):
        url = reverse("website_detail", args=[self.website.pk])
        anon = self.client.get(url)
        self.assertEqual(anon.status_code, 302)

        self.client.force_login(self.superuser)
        MonitoringCheck.objects.create(
            website=self.website,
            http_status_code=200,
            response_time_ms=180,
            result=MonitoringCheck.Result.UP,
            is_success=True,
        )
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Skripsi Portal Demo", resp.content.decode("utf-8"))
        self.assertIn("dmWebsiteResponseChart", resp.content.decode("utf-8"))

    @patch("apps.websites.services.http_checker.check_website")
    def test_management_commands_execute_cleanly(self, mock_check):
        mock_check.return_value = MagicMock(new_status="online")
        call_command("check_websites", "--force")
        call_command("cleanup_monitoring_history", "--days", "30")
        mock_check.assert_called_once()
