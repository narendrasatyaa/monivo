"""Management command to bootstrap default RBAC roles (Django Groups & Permissions)."""
from __future__ import annotations

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

ROLE_DEFINITIONS: dict[str, list[tuple[str, str, list[str]]]] = {
    "Owner": [
        ("auth", "user", ["view", "add", "change", "delete"]),
        ("auth", "group", ["view", "add", "change", "delete"]),
        ("core", "monitoringconfiguration", ["view", "change"]),
        ("websites", "website", ["view", "add", "change", "delete"]),
        ("websites", "monitoringcheck", ["view", "delete"]),
        ("servers", "server", ["view", "add", "change", "delete"]),
        ("servers", "servermetric", ["view", "delete"]),
        ("databases", "databaseconnection", ["view", "add", "change", "delete"]),
        ("databases", "databasechecklog", ["view", "delete"]),
        ("incidents", "incident", ["view", "add", "change", "delete"]),
        ("notifications", "notification", ["view", "change", "delete"]),
    ],
    "Operator (SRE)": [
        ("core", "monitoringconfiguration", ["view"]),
        ("websites", "website", ["view", "add", "change", "delete"]),
        ("websites", "monitoringcheck", ["view"]),
        ("servers", "server", ["view", "add", "change", "delete"]),
        ("servers", "servermetric", ["view"]),
        ("databases", "databaseconnection", ["view"]),
        ("databases", "databasechecklog", ["view"]),
        ("incidents", "incident", ["view", "add", "change"]),
        ("notifications", "notification", ["view", "change"]),
    ],
    "Incident Responder": [
        ("websites", "website", ["view"]),
        ("websites", "monitoringcheck", ["view"]),
        ("servers", "server", ["view"]),
        ("servers", "servermetric", ["view"]),
        ("databases", "databaseconnection", ["view"]),
        ("databases", "databasechecklog", ["view"]),
        ("incidents", "incident", ["view", "change"]),
        ("notifications", "notification", ["view", "change"]),
    ],
    "Viewer (Read-Only)": [
        ("websites", "website", ["view"]),
        ("websites", "monitoringcheck", ["view"]),
        ("servers", "server", ["view"]),
        ("servers", "servermetric", ["view"]),
        ("databases", "databaseconnection", ["view"]),
        ("databases", "databasechecklog", ["view"]),
        ("incidents", "incident", ["view"]),
        ("notifications", "notification", ["view"]),
    ],
}


class Command(BaseCommand):
    help = "Create or update default Monivo RBAC groups and permissions (idempotent)."

    def handle(self, *args, **options) -> None:
        for role_name, specs in ROLE_DEFINITIONS.items():
            group, created = Group.objects.get_or_create(name=role_name)
            perms: list[Permission] = []

            for app_label, model_name, actions in specs:
                codenames = [f"{action}_{model_name}" for action in actions]
                matched = list(
                    Permission.objects.filter(
                        content_type__app_label=app_label,
                        content_type__model=model_name,
                        codename__in=codenames,
                    )
                )
                perms.extend(matched)

            group.permissions.set(perms)
            verb = "Created" if created else "Updated"
            self.stdout.write(
                self.style.SUCCESS(f"{verb} role '{role_name}' ({len(perms)} permissions).")
            )
