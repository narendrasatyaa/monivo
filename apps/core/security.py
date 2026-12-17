"""Security utilities: SSRF URL validator, error sanitizer, and secret masking."""
from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError

ALLOWED_URL_SCHEMES = frozenset({"http", "https"})
BLOCKED_HOSTNAMES = frozenset({"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"})
BLOCKED_HOSTNAME_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")

# Cloud metadata endpoints commonly targeted by SSRF
BLOCKED_METADATA_IPS = frozenset({
    ipaddress.ip_address("169.254.169.254"),
    ipaddress.ip_address("100.100.100.200"),
    ipaddress.ip_address("fd00:ec2::254"),
})

_UNIX_PATH_RE = re.compile(r"(?:/[A-Za-z0-9._-]+){2,}")
_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\(?:[^\\\s]+\\)+[^\\\s]*")
_URL_CREDS_RE = re.compile(r"(https?://)([^/\s@]+):([^/\s@]+)@")
_SECRET_KV_RE = re.compile(
    r"(?i)(password|passwd|pwd|secret|token|api[_-]?key)\s*[:=]\s*[^\s,;\"']+"
)


class SSRFValidationError(ValidationError):
    """Raised when a target URL violates SSRF protection rules."""


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if an IP address is private, local, reserved, or non-routable."""
    # Unwrap IPv4-mapped IPv6 addresses (e.g., ::ffff:127.0.0.1)
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped

    if ip_obj in BLOCKED_METADATA_IPS:
        return True

    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    )


def validate_ip_address(ip_str: str) -> None:
    """Validate that a single IP string is publicly routable."""
    if getattr(settings, "MONITOR_ALLOW_PRIVATE_URLS", False):
        return

    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError as exc:
        raise SSRFValidationError("Invalid IP address resolved for target URL.") from exc

    if _is_disallowed_ip(ip_obj):
        raise SSRFValidationError(
            "Target resolves to a private, loopback, or restricted IP address."
        )


def validate_monitoring_url(url: str, *, resolve_dns: bool = True) -> str:
    """Validate a monitoring target URL against SSRF and open-proxy abuse.

    Checks scheme, embedded credentials, blocked local hostnames, IP literals,
    and (when resolve_dns=True) all DNS-resolved IP addresses.
    """
    if not url or not isinstance(url, str):
        raise SSRFValidationError("A valid HTTP or HTTPS URL is required.")

    cleaned = url.strip()
    parsed = urlsplit(cleaned)

    if parsed.scheme.lower() not in ALLOWED_URL_SCHEMES:
        raise SSRFValidationError("Only http:// and https:// URLs are permitted.")

    if parsed.username is not None or parsed.password is not None:
        raise SSRFValidationError("Embedded credentials in monitoring URLs are not allowed.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise SSRFValidationError("URL must include a valid hostname.")

    allow_private = getattr(settings, "MONITOR_ALLOW_PRIVATE_URLS", False)
    if not allow_private:
        if hostname in BLOCKED_HOSTNAMES or hostname.endswith(BLOCKED_HOSTNAME_SUFFIXES):
            raise SSRFValidationError("Local or internal hostnames are not permitted.")

    # Check if hostname is an IP literal directly
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        is_ip_literal = False
    else:
        is_ip_literal = True

    if is_ip_literal:
        validate_ip_address(hostname)
        return cleaned

    if resolve_dns and not allow_private:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        try:
            addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise SSRFValidationError("Target hostname could not be resolved.") from exc

        if not addr_info:
            raise SSRFValidationError("Target hostname did not resolve to any IP address.")

        for _, _, _, _, sockaddr in addr_info:
            resolved_ip = sockaddr[0]
            validate_ip_address(resolved_ip)

    return cleaned


def sanitize_error_message(message: str | None, max_length: int = 500) -> str:
    """Strip sensitive tokens, credentials, and internal filesystem paths from error text."""
    if not message:
        return ""

    sanitized = str(message)
    sanitized = _URL_CREDS_RE.sub(r"\1[REDACTED]@", sanitized)
    sanitized = _SECRET_KV_RE.sub(r"\1=[REDACTED]", sanitized)
    sanitized = _UNIX_PATH_RE.sub("[path]", sanitized)
    sanitized = _WIN_PATH_RE.sub("[path]", sanitized)
    sanitized = " ".join(sanitized.split())

    if len(sanitized) > max_length:
        return sanitized[: max_length - 3] + "..."
    return sanitized


def mask_sensitive_value(value: str | None) -> str:
    """Return a masked representation so raw secrets are never displayed in UI/logs."""
    if not value:
        return ""
    if len(value) <= 4:
        return "****"
    return f"{value[:2]}{'*' * (len(value) - 4)}{value[-2:]}"
