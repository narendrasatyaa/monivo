"""Django Unfold UI/UX configuration for Monivo - Monitor Everything.

Palette: Neutral Monochrome / Charcoal Slate (Vercel & Linear inspired),
reserving saturated colors strictly for semantic monitoring statuses
(green=online, amber=warning, red=offline). Native Light/Dark toggle enabled.
"""
from django.templatetags.static import static
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

UNFOLD = {
    "SITE_TITLE": "Monivo - Monitor Everything",
    "SITE_HEADER": "Monivo",
    "SITE_SUBHEADER": "Monitor Everything",
    "SITE_ICON": lambda request: static("img/logo-monivo.png"),
    "SITE_FAVICONS": [
        {
            "rel": "icon",
            "sizes": "32x32",
            "type": "image/png",
            "href": lambda request: static("img/logo-monivo.png"),
        },
    ],
    "SITE_URL": "/admin/",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "SHOW_BACK_BUTTON": True,
    "DASHBOARD_CALLBACK": "apps.core.dashboard.dashboard_callback",
    "ENVIRONMENT": "apps.core.dashboard.environment_callback",
    "STYLES": [
        lambda request: static("css/custom.css"),
    ],
    "SCRIPTS": [
        lambda request: static("unfold/js/chart/chart.js"),
        lambda request: static("js/dashboard_charts.js"),
    ],
    "COLORS": {
        "base": {
            "50": "oklch(98.5% 0 0)",
            "100": "oklch(96.7% 0.001 286.375)",
            "200": "oklch(92% 0.004 286.32)",
            "300": "oklch(87.1% 0.006 286.286)",
            "400": "oklch(70.5% 0.015 286.067)",
            "500": "oklch(55.2% 0.016 285.938)",
            "600": "oklch(44.2% 0.017 285.786)",
            "700": "oklch(37% 0.013 285.805)",
            "800": "oklch(27.4% 0.006 286.033)",
            "900": "oklch(17.5% 0.005 285.885)",
            "950": "oklch(12.5% 0.004 285.823)",
        },
        "primary": {
            "50": "oklch(98% 0.002 250)",
            "100": "oklch(95.5% 0.004 250)",
            "200": "oklch(90.5% 0.007 255)",
            "300": "oklch(82% 0.012 255)",
            "400": "oklch(72% 0.016 255)",
            "500": "oklch(56% 0.018 258)",
            "600": "oklch(28% 0.015 260)",
            "700": "oklch(22% 0.014 260)",
            "800": "oklch(18% 0.012 260)",
            "900": "oklch(14% 0.010 260)",
            "950": "oklch(10% 0.008 260)",
        },
        "font": {
            "subtle-light": "var(--color-base-500)",
            "subtle-dark": "var(--color-base-400)",
            "default-light": "var(--color-base-700)",
            "default-dark": "var(--color-base-300)",
            "important-light": "var(--color-base-950)",
            "important-dark": "var(--color-base-50)",
        },
    },
    "SIDEBAR": {
        "show_search": False,
        "show_all_applications": False,
        "navigation": [
            {
                "title": _("Overview"),
                "separator": False,
                "collapsible": False,
                "items": [
                    {
                        "title": _("Dashboard"),
                        "icon": "dashboard",
                        "link": reverse_lazy("admin:index"),
                    },
                ],
            },
            {
                "title": _("Website Monitoring"),
                "separator": True,
                "collapsible": False,
                "items": [
                    {
                        "title": _("Websites"),
                        "icon": "language",
                        "link": reverse_lazy("admin:websites_website_changelist"),
                    },
                    {
                        "title": _("Monitoring History"),
                        "icon": "history",
                        "link": reverse_lazy("admin:websites_monitoringcheck_changelist"),
                    },
                ],
            },
            {
                "title": _("Infrastructure"),
                "separator": True,
                "collapsible": False,
                "items": [
                    {
                        "title": _("Servers"),
                        "icon": "dns",
                        "link": reverse_lazy("admin:servers_server_changelist"),
                    },
                    {
                        "title": _("Server Metrics"),
                        "icon": "monitoring",
                        "link": reverse_lazy("admin:servers_servermetric_changelist"),
                    },
                    {
                        "title": _("Databases"),
                        "icon": "database",
                        "link": reverse_lazy("admin:databases_databaseconnection_changelist"),
                    },
                    {
                        "title": _("DB Check Logs"),
                        "icon": "receipt_long",
                        "link": reverse_lazy("admin:databases_databasechecklog_changelist"),
                    },
                ],
            },
            {
                "title": _("Alerts & Incidents"),
                "separator": True,
                "collapsible": False,
                "items": [
                    {
                        "title": _("Incidents"),
                        "icon": "warning",
                        "link": reverse_lazy("admin:incidents_incident_changelist"),
                        "badge": "apps.incidents.admin.open_incidents_badge",
                    },
                    {
                        "title": _("Notifications"),
                        "icon": "notifications",
                        "link": reverse_lazy("admin:notifications_notification_changelist"),
                        "badge": "apps.notifications.admin.unread_notifications_badge",
                    },
                ],
            },
            {
                "title": _("System & Access"),
                "separator": True,
                "collapsible": False,
                "items": [
                    {
                        "title": _("Monitoring Config"),
                        "icon": "tune",
                        "link": reverse_lazy("admin:core_monitoringconfiguration_changelist"),
                    },
                    {
                        "title": _("Users"),
                        "icon": "group",
                        "link": reverse_lazy("admin:auth_user_changelist"),
                    },
                    {
                        "title": _("Groups"),
                        "icon": "shield_person",
                        "link": reverse_lazy("admin:auth_group_changelist"),
                    },
                ],
            },
        ],
    },
}
