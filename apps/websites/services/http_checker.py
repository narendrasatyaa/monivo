"""SSRF-protected HTTP monitoring engine for Monivo."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from urllib.parse import urljoin

import requests
from django.conf import settings
from django.utils import timezone

from apps.core.models import MonitoringConfiguration
from apps.core.security import (
    SSRFValidationError,
    sanitize_error_message,
    validate_monitoring_url,
)
from apps.websites.models import MonitoringCheck, Website

logger = logging.getLogger(__name__)

MAX_REDIRECT_HOPS = 5


def _get_user_agent() -> str:
    site_url = getattr(settings, "MONITOR_SITE_URL", "https://monivo.local")
    return f"Monivo/1.0 (+{site_url})"


@dataclass(frozen=True)
class HTTPCheckOutcome:
    check: MonitoringCheck
    previous_status: str
    new_status: str
    http_status_code: int | None
    response_time_ms: int | None
    error_message: str


def _perform_safe_http_get(
    url: str,
    timeout_seconds: int,
    session: requests.Session | None = None,
) -> tuple[requests.Response, int]:
    """Execute an HTTP GET with SSRF re-validation on the initial URL and every redirect hop.

    Uses streaming and closes the response immediately without buffering large bodies,
    protecting shared hosting RAM limits.
    """
    client = session or requests.Session()
    current_url = url
    headers = {
        "User-Agent": _get_user_agent(),
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    }
    timeout_tuple = (min(timeout_seconds, 5), timeout_seconds)
    start = time.monotonic()

    for hop in range(MAX_REDIRECT_HOPS + 1):
        # Validate URL and resolved DNS IP right before every request hop
        validate_monitoring_url(current_url, resolve_dns=True)

        resp = client.get(
            current_url,
            headers=headers,
            timeout=timeout_tuple,
            allow_redirects=False,
            stream=True,
        )

        # Handle redirects manually so each Location target is SSRF-validated
        if resp.is_redirect or resp.is_permanent_redirect:
            location = resp.headers.get("Location")
            resp.close()
            if not location:
                elapsed_ms = int((time.monotonic() - start) * 1000)
                return resp, elapsed_ms
            if hop >= MAX_REDIRECT_HOPS:
                raise requests.TooManyRedirects(f"Exceeded {MAX_REDIRECT_HOPS} redirects.")
            current_url = urljoin(current_url, location)
            continue

        elapsed_ms = int((time.monotonic() - start) * 1000)
        resp.close()
        return resp, elapsed_ms

    raise requests.TooManyRedirects(f"Exceeded {MAX_REDIRECT_HOPS} redirects.")


def check_website(
    website: Website,
    *,
    session: requests.Session | None = None,
    notify: bool = True,
) -> HTTPCheckOutcome:
    """Run a single HTTP monitoring check, persist history, update snapshot, and trigger incidents."""
    config = MonitoringConfiguration.get_solo()
    degraded_threshold_ms = (
        website.degraded_threshold_ms
        if website.degraded_threshold_ms is not None
        else config.degraded_response_threshold_ms
    )
    timeout_seconds = website.timeout_seconds or config.default_timeout_seconds
    previous_status = website.current_status
    checked_at = timezone.now()

    http_status_code: int | None = None
    response_time_ms: int | None = None
    result = MonitoringCheck.Result.ERROR
    new_status = Website.Status.OFFLINE
    is_success = False
    error_message = ""
    incident_type: str | None = None

    try:
        response, response_time_ms = _perform_safe_http_get(
            website.url,
            timeout_seconds=timeout_seconds,
            session=session,
        )
        http_status_code = response.status_code

        if http_status_code == website.expected_http_status:
            is_success = True
            if response_time_ms >= degraded_threshold_ms:
                result = MonitoringCheck.Result.DEGRADED
                new_status = Website.Status.DEGRADED
                error_message = (
                    f"Slow response: {response_time_ms} ms (threshold {degraded_threshold_ms} ms)."
                )
            else:
                result = MonitoringCheck.Result.UP
                new_status = Website.Status.ONLINE
        elif 500 <= http_status_code <= 599:
            result = MonitoringCheck.Result.DOWN
            new_status = Website.Status.OFFLINE
            error_message = f"HTTP {http_status_code} server error (expected {website.expected_http_status})."
            incident_type = "http_5xx"
        else:
            result = MonitoringCheck.Result.DOWN
            new_status = Website.Status.OFFLINE
            error_message = f"Unexpected HTTP {http_status_code} (expected {website.expected_http_status})."
            incident_type = "website_down"

    except SSRFValidationError as exc:
        result = MonitoringCheck.Result.ERROR
        new_status = Website.Status.OFFLINE
        error_message = sanitize_error_message(f"Blocked by SSRF policy: {exc.message}")
        incident_type = "website_down"
    except requests.Timeout:
        result = MonitoringCheck.Result.TIMEOUT
        new_status = Website.Status.OFFLINE
        error_message = f"Connection timed out after {timeout_seconds}s."
        incident_type = "timeout"
    except requests.exceptions.SSLError as exc:
        result = MonitoringCheck.Result.ERROR
        new_status = Website.Status.OFFLINE
        error_message = sanitize_error_message(f"SSL handshake failed: {exc}")
        incident_type = "website_down"
    except requests.RequestException as exc:
        result = MonitoringCheck.Result.ERROR
        new_status = Website.Status.OFFLINE
        error_message = sanitize_error_message(f"Request failed: {exc}")
        incident_type = "website_down"
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.exception("Unexpected error checking website id=%s", website.pk)
        result = MonitoringCheck.Result.ERROR
        new_status = Website.Status.OFFLINE
        error_message = sanitize_error_message(f"Unexpected monitoring error: {exc}")
        incident_type = "website_down"

    check = MonitoringCheck.objects.create(
        website=website,
        http_status_code=http_status_code,
        response_time_ms=response_time_ms,
        result=result,
        is_success=is_success,
        error_message=error_message,
        checked_at=checked_at,
    )

    website.current_status = new_status
    website.last_http_status = http_status_code
    website.last_response_time_ms = response_time_ms
    website.last_error_message = error_message[:500]
    website.last_checked_at = checked_at
    if is_success:
        website.last_successful_check_at = checked_at

    website.save(
        update_fields=[
            "current_status",
            "last_http_status",
            "last_response_time_ms",
            "last_error_message",
            "last_checked_at",
            "last_successful_check_at",
            "updated_at",
        ]
    )

    if notify:
        _handle_incidents_and_notifications(
            website=website,
            previous_status=previous_status,
            new_status=new_status,
            incident_type=incident_type,
            error_message=error_message,
            response_time_ms=response_time_ms,
            degraded_threshold_ms=degraded_threshold_ms,
        )

    return HTTPCheckOutcome(
        check=check,
        previous_status=previous_status,
        new_status=new_status,
        http_status_code=http_status_code,
        response_time_ms=response_time_ms,
        error_message=error_message,
    )


def _handle_incidents_and_notifications(
    *,
    website: Website,
    previous_status: str,
    new_status: str,
    incident_type: str | None,
    error_message: str,
    response_time_ms: int | None,
    degraded_threshold_ms: int,
) -> None:
    """Sync website check outcome with Incident Management and Notification Center."""
    from apps.incidents.services.manager import IncidentManager
    from apps.notifications.services.dispatcher import NotificationDispatcher

    if new_status == Website.Status.OFFLINE and incident_type:
        severity = "critical" if incident_type in ("website_down", "http_5xx") else "high"
        title_map = {
            "http_5xx": f"HTTP 5xx Server Error on {website.name}",
            "timeout": f"Connection Timeout on {website.name}",
            "website_down": f"Website Unavailable: {website.name}",
        }
        incident, created = IncidentManager.record_incident(
            dedup_key=f"website:{website.pk}:availability",
            incident_type=incident_type,
            title=title_map.get(incident_type, f"Website Issue: {website.name}"),
            description=error_message or "Website failed availability check.",
            severity=severity,
            website=website,
            server=website.server,
        )
        if created:
            NotificationDispatcher.dispatch(
                title=incident.title,
                message=f"{website.name} ({website.url}) is down: {error_message}",
                event_type="downtime",
                severity="danger",
                incident=incident,
                website=website,
            )
        return

    # Website succeeded (either online or degraded) -> resolve any open availability incident
    resolved_incidents = IncidentManager.resolve_by_dedup_key(
        dedup_key=f"website:{website.pk}:availability",
        resolution_note=f"Website recovered with status '{new_status}'.",
    )
    if resolved_incidents:
        NotificationDispatcher.dispatch(
            title=f"Website Recovered: {website.name}",
            message=(
                f"{website.name} ({website.url}) is back online"
                f"{f' ({response_time_ms} ms)' if response_time_ms is not None else ''}."
            ),
            event_type="recovered",
            severity="success",
            incident=resolved_incidents[0],
            website=website,
        )

    # Emit slow-response notification on transition into degraded state
    if new_status == Website.Status.DEGRADED and previous_status != Website.Status.DEGRADED:
        NotificationDispatcher.dispatch(
            title=f"Degraded Performance: {website.name}",
            message=(
                f"{website.name} responded in {response_time_ms} ms "
                f"(threshold {degraded_threshold_ms} ms)."
            ),
            event_type="slow_response",
            severity="warning",
            website=website,
        )


def check_due_websites(*, force: bool = False, website_id: int | None = None) -> list[HTTPCheckOutcome]:
    """Check all active websites due for inspection (sequentially for shared-hosting safety)."""
    qs = Website.objects.select_related("server").filter(is_active=True)
    if website_id is not None:
        qs = qs.filter(pk=website_id)

    now = timezone.now()
    outcomes: list[HTTPCheckOutcome] = []

    with requests.Session() as session:
        for website in qs:
            if not force and website_id is None and not website.is_due_for_check(now=now):
                continue
            outcome = check_website(website, session=session)
            outcomes.append(outcome)

    return outcomes
