"""Root URL configuration for Monivo."""
from django.contrib import admin
from django.urls import path
from django.views.generic import RedirectView

from apps.servers.views import server_collect_now_view, server_detail_view
from apps.websites.views import website_detail_view, website_run_check_view

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="admin:index", permanent=False), name="home"),
    # Authenticated custom monitoring detail & Chart.js views
    path("admin/monitoring/websites/<int:pk>/", website_detail_view, name="website_detail"),
    path("admin/monitoring/websites/<int:pk>/check/", website_run_check_view, name="website_run_check"),
    path("admin/monitoring/servers/<int:pk>/", server_detail_view, name="server_detail"),
    path("admin/monitoring/servers/<int:pk>/collect/", server_collect_now_view, name="server_collect_now"),
    path("admin/", admin.site.urls),
]
