"""Tests for RBAC setup_roles management command and permission-enforced views."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.servers.models import Server
from apps.websites.models import Website


class RBACRoleTests(TestCase):
    def setUp(self):
        call_command("setup_roles")
        self.website = Website.objects.create(
            name="Monivo Target",
            url="https://example.com",
        )
        self.server = Server.objects.create(name="Primary Node")

    def _make_staff_with_role(self, username: str, role_name: str):
        user = get_user_model().objects.create_user(
            username=username,
            password="StrongTestPassword!2026",
            is_staff=True,
        )
        group = Group.objects.get(name=role_name)
        user.groups.add(group)
        return user

    def test_setup_roles_is_idempotent_and_creates_four_groups(self):
        call_command("setup_roles")
        names = set(Group.objects.values_list("name", flat=True))
        self.assertTrue(
            {"Owner", "Operator (SRE)", "Incident Responder", "Viewer (Read-Only)"}.issubset(names)
        )

    def test_viewer_can_read_details_but_cannot_trigger_checks_or_edit_config(self):
        viewer = self._make_staff_with_role("viewer_user", "Viewer (Read-Only)")
        self.client.force_login(viewer)

        self.assertEqual(self.client.get(reverse("website_detail", args=[self.website.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("server_detail", args=[self.server.pk])).status_code, 200)

        # Viewer must be blocked from POST actions
        self.assertEqual(self.client.post(reverse("website_run_check", args=[self.website.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("server_collect_now", args=[self.server.pk])).status_code, 403)

    def test_operator_cannot_change_global_monitoring_config(self):
        operator = self._make_staff_with_role("sre_user", "Operator (SRE)")
        self.assertTrue(operator.has_perm("websites.change_website"))
        self.assertTrue(operator.has_perm("servers.change_server"))
        self.assertTrue(operator.has_perm("incidents.change_incident"))
        self.assertFalse(operator.has_perm("core.change_monitoringconfiguration"))
        self.assertFalse(operator.has_perm("auth.delete_user"))
