"""Authenticated views for Website Monitoring detail analytics & manual checks."""
from __future__ import annotations

import json
from datetime import timedelta

from django.contrib import admin, messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import permission_required
from django.db.models import Avg, Count, Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.websites.models import MonitoringCheck, Website
from apps.websites.services.http_checker import check_website
from apps.websites.services.ssl_checker import check_website_ssl


@staff_member_required
@permission_required("websites.view_website", raise_exception=True)
def website_detail_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Render comprehensive per-website monitoring telemetry, Chart.js graphs, and history."""
    website = get_object_or_404(Website.objects.select_related("server"), pk=pk)

    try:
        range_hours = int(request.GET.get("hours", "24"))
    except ValueError:
        range_hours = 24
    if range_hours not in (6, 24, 72, 168):
        range_hours = 24

    since = timezone.now() - timedelta(hours=range_hours)
    checks_qs = MonitoringCheck.objects.filter(website=website, checked_at__gte=since)

    agg = checks_qs.aggregate(
        total=Count("id"),
        success=Count("id", filter=Q(is_success=True)),
        avg_ms=Avg("response_time_ms"),
    )
    total_checks = agg["total"] or 0
    uptime_pct = round((agg["success"] / total_checks) * 100, 2) if total_checks else None
    avg_response_ms = round(agg["avg_ms"]) if agg["avg_ms"] is not None else None

    # Latest 60 points in chronological order for clean Chart.js plotting
    chart_rows = list(
        checks_qs.order_by("-checked_at")
        .values("checked_at", "response_time_ms", "is_success", "http_status_code", "result")[:60]
    )
    chart_rows.reverse()

    labels = [timezone.localtime(r["checked_at"]).strftime("%d %b %H:%M") for r in chart_rows]
    response_series = [r["response_time_ms"] if r["response_time_ms"] is not None else 0 for r in chart_rows]
    uptime_series = [100 if r["is_success"] else 0 for r in chart_rows]

    recent_checks = MonitoringCheck.objects.filter(website=website).order_by("-checked_at")[:50]
    related_incidents = website.incidents.order_by("-started_at")[:10]

    context = {
        **admin.site.each_context(request),
        "title": f"{website.name} — Monitoring Detail",
        "website": website,
        "range_hours": range_hours,
        "total_checks": total_checks,
        "uptime_pct": uptime_pct,
        "avg_response_ms": avg_response_ms,
        "recent_checks": recent_checks,
        "related_incidents": related_incidents,
        "chart_data_json": json.dumps(
            {
                "labels": labels,
                "response_ms": response_series,
                "uptime": uptime_series,
            }
        ),
    }
    return render(request, "monitoring/website_detail.html", context)


@staff_member_required
@permission_required("websites.change_website", raise_exception=True)
@require_POST
def website_run_check_view(request: HttpRequest, pk: int) -> HttpResponse:
    """Trigger an immediate HTTP (+ optional SSL) check from the Website detail page."""
    website = get_object_or_404(Website, pk=pk)
    outcome = check_website(website)
    if website.url.lower().startswith("https://"):
        check_website_ssl(website)

    if outcome.new_status == Website.Status.ONLINE:
        messages.success(
            request,
            f"Check passed for {website.name}: HTTP {outcome.http_status_code} in {outcome.response_time_ms} ms.",
        )
    elif outcome.new_status == Website.Status.DEGRADED:
        messages.warning(
            request,
            f"{website.name} is degraded: HTTP {outcome.http_status_code} in {outcome.response_time_ms} ms.",
        )
    else:
        messages.error(
            request,
            f"{website.name} check failed: {outcome.error_message or 'Unavailable'}",
        )
    return redirect("website_detail", pk=website.pk)
