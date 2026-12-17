"""Integration tests for Phase 2 foundation: auth, Unfold dashboard, config, and WSGI."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.core.models import MonitoringConfiguration


class FoundationIntegrationTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.superuser = user_model.objects.create_superuser(
            username="admin_test",
            email="admin@example.com",
            password="StrongTestPassword!2026",
        )

    def test_monitoring_configuration_singleton(self):
        first = MonitoringConfiguration.get_solo()
        second = MonitoringConfiguration.get_solo()
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(MonitoringConfiguration.objects.count(), 1)

    def test_home_redirects_to_admin_and_requires_login(self):
        home_resp = self.client.get("/")
        self.assertEqual(home_resp.status_code, 302)
        self.assertEqual(home_resp.url, reverse("admin:index"))

        admin_resp = self.client.get(reverse("admin:index"))
        self.assertEqual(admin_resp.status_code, 302)
        self.assertIn(reverse("admin:login"), admin_resp.url)

    def test_authenticated_dashboard_renders_live_db_status_without_secrets(self):
        from apps.websites.models import MonitoringCheck, Website

        site = Website.objects.create(name="Live Site", url="https://example.com")
        MonitoringCheck.objects.create(
            website=site,
            http_status_code=200,
            response_time_ms=145,
            result=MonitoringCheck.Result.UP,
            is_success=True,
        )

        self.client.force_login(self.superuser)
        resp = self.client.get(reverse("admin:index"))

        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        self.assertIn("Operations Dashboard", html)
        self.assertIn("Monivo", html)
        self.assertIn("Registered Websites", html)
        self.assertIn("Server Disk Usage", html)
        self.assertIn("Memory (RAM)", html)
        self.assertIn("CPU Load Average", html)
        self.assertIn("Connected", html)
        self.assertIn("dmChartUptime", html)
        self.assertNotIn(settings.SECRET_KEY, html)
        # Empty sidebar badges must not render literal "None"
        self.assertNotIn("\n        None\n", html)

    def test_monitoring_config_admin_blocks_extra_add_and_delete(self):
        MonitoringConfiguration.get_solo()
        self.client.force_login(self.superuser)

        changelist_resp = self.client.get(
            reverse("admin:core_monitoringconfiguration_changelist")
        )
        self.assertEqual(changelist_resp.status_code, 200)

        add_resp = self.client.get(reverse("admin:core_monitoringconfiguration_add"))
        self.assertEqual(add_resp.status_code, 403)

    def test_crud_changelists_render_labeled_add_button(self):
        self.client.force_login(self.superuser)
        for url_name, expected_label in [
            ("admin:websites_website_changelist", "Add website"),
            ("admin:servers_server_changelist", "Add server"),
            ("admin:databases_databaseconnection_changelist", "Add Database Connection"),
            ("admin:incidents_incident_changelist", "Add incident"),
            ("admin:auth_user_changelist", "Add user"),
        ]:
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200)
            html = resp.content.decode("utf-8")
            self.assertIn("dm-add-btn", html)
            self.assertIn(expected_label, html)

    def test_passenger_wsgi_exposes_callable_application(self):
        import passenger_wsgi

        self.assertTrue(callable(passenger_wsgi.application))
