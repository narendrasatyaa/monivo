"""SSL/TLS certificate inspection service for HTTPS websites."""
from __future__ import annotations

import logging
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone as dt_timezone
from urllib.parse import urlsplit

from django.utils import timezone

from apps.core.models import MonitoringConfiguration
from apps.core.security import SSRFValidationError, sanitize_error_message, validate_monitoring_url
from apps.websites.models import Website

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SSLCheckOutcome:
    website: Website
    ssl_status: str
    expires_at: datetime | None
    days_remaining: int | None
    issuer: str
    error: str = ""


def _fetch_certificate_info(hostname: str, port: int, timeout: int = 8) -> tuple[datetime, str]:
    """Open a short TLS handshake and return certificate expiry UTC datetime and issuer CN."""
    context = ssl.create_default_context()
    with socket.create_connection((hostname, port), timeout=timeout) as sock:
        with context.wrap_socket(sock, server_hostname=hostname) as ssock:
            cert = ssock.getpeercert()

    not_after_raw = cert.get("notAfter")
    if not not_after_raw:
        raise ValueError("Certificate missing notAfter field.")

    expires_at = datetime.strptime(not_after_raw, "%b %d %H:%M:%S %Y %Z").replace(
        tzinfo=dt_timezone.utc
    )

    issuer_parts: list[str] = []
    for rdn in cert.get("issuer", ()):
        for key, value in rdn:
            if key in ("organizationName", "commonName"):
                issuer_parts.append(str(value))
    issuer = " / ".join(dict.fromkeys(issuer_parts))[:191]
    return expires_at, issuer


def check_website_ssl(website: Website, *, notify: bool = True) -> SSLCheckOutcome:
    """Inspect SSL certificate expiry for an HTTPS website and update status + alerts."""
    parsed = urlsplit(website.url)
    now = timezone.now()

    if parsed.scheme.lower() != "https" or not parsed.hostname:
        website.ssl_status = Website.SSLStatus.UNAVAILABLE
        website.ssl_expires_at = None
        website.ssl_issuer = ""
        website.ssl_checked_at = now
        website.save(update_fields=["ssl_status", "ssl_expires_at", "ssl_issuer", "ssl_checked_at", "updated_at"])
        return SSLCheckOutcome(
            website=website,
            ssl_status=Website.SSLStatus.UNAVAILABLE,
            expires_at=None,
            days_remaining=None,
            issuer="",
            error="Non-HTTPS target.",
        )

    config = MonitoringConfiguration.get_solo()
    warning_days = config.ssl_warning_days
    port = parsed.port or 443
    timeout = min(website.timeout_seconds or config.default_timeout_seconds, 10)

    try:
        validate_monitoring_url(website.url, resolve_dns=True)
        expires_at, issuer = _fetch_certificate_info(parsed.hostname, port, timeout=timeout)
    except (SSRFValidationError, OSError, ssl.SSLError, ValueError) as exc:
        err = sanitize_error_message(str(exc))
        logger.warning("SSL check failed for %s: %s", website.name, err)
        website.ssl_status = Website.SSLStatus.UNAVAILABLE
        website.ssl_checked_at = now
        website.save(update_fields=["ssl_status", "ssl_checked_at", "updated_at"])
        return SSLCheckOutcome(
            website=website,
            ssl_status=Website.SSLStatus.UNAVAILABLE,
            expires_at=website.ssl_expires_at,
            days_remaining=website.ssl_days_remaining,
            issuer=website.ssl_issuer,
            error=err,
        )

    days_remaining = (expires_at - now).days
    if days_remaining < 0:
        ssl_status = Website.SSLStatus.EXPIRED
    elif days_remaining <= warning_days:
        ssl_status = Website.SSLStatus.EXPIRING
    else:
        ssl_status = Website.SSLStatus.VALID

    website.ssl_status = ssl_status
    website.ssl_expires_at = expires_at
    website.ssl_issuer = issuer
    website.ssl_checked_at = now
    website.save(
        update_fields=["ssl_status", "ssl_expires_at", "ssl_issuer", "ssl_checked_at", "updated_at"]
    )

    if notify:
        from apps.incidents.services.manager import IncidentManager
        from apps.notifications.services.dispatcher import NotificationDispatcher

        dedup_key = f"website:{website.pk}:ssl"
        if ssl_status in (Website.SSLStatus.EXPIRED, Website.SSLStatus.EXPIRING):
            severity = "critical" if ssl_status == Website.SSLStatus.EXPIRED else "warning"
            title = (
                f"SSL Certificate Expired: {website.name}"
                if ssl_status == Website.SSLStatus.EXPIRED
                else f"SSL Certificate Expiring Soon: {website.name}"
            )
            desc = (
                f"Certificate for {website.url} expired on {expires_at:%Y-%m-%d}."
                if ssl_status == Website.SSLStatus.EXPIRED
                else f"Certificate for {website.url} expires in {days_remaining} day(s) ({expires_at:%Y-%m-%d})."
            )
            incident, created = IncidentManager.record_incident(
                dedup_key=dedup_key,
                incident_type="ssl_warning",
                title=title,
                description=desc,
                severity=severity,
                website=website,
                server=website.server,
            )
            if created:
                NotificationDispatcher.dispatch(
                    title=title,
                    message=desc,
                    event_type="ssl_expiring",
                    severity="danger" if severity == "critical" else "warning",
                    incident=incident,
                    website=website,
                )
        else:
            IncidentManager.resolve_by_dedup_key(
                dedup_key=dedup_key,
                resolution_note=f"SSL certificate is valid ({days_remaining} days remaining).",
            )

    return SSLCheckOutcome(
        website=website,
        ssl_status=ssl_status,
        expires_at=expires_at,
        days_remaining=days_remaining,
        issuer=issuer,
    )


def check_all_active_ssl(*, website_id: int | None = None) -> list[SSLCheckOutcome]:
    """Run SSL certificate checks across active HTTPS websites."""
    qs = Website.objects.select_related("server").filter(is_active=True, url__istartswith="https://")
    if website_id is not None:
        qs = qs.filter(pk=website_id)
    return [check_website_ssl(site) for site in qs]
