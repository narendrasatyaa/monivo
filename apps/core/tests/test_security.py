"""Unit tests for SSRF validation, error sanitization, and secret masking."""
from unittest.mock import patch
import socket

from django.test import SimpleTestCase

from apps.core.security import (
    SSRFValidationError,
    mask_sensitive_value,
    sanitize_error_message,
    validate_monitoring_url,
)


class SSRFValidationTests(SimpleTestCase):
    @patch("apps.core.security.socket.getaddrinfo")
    def test_allows_public_https_url(self, mock_getaddrinfo):
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
        ]
        result = validate_monitoring_url("https://example.com/health")
        self.assertEqual(result, "https://example.com/health")

    def test_rejects_disallowed_schemes(self):
        for bad_url in ["ftp://example.com", "file:///etc/passwd", "javascript:alert(1)"]:
            with self.assertRaises(SSRFValidationError):
                validate_monitoring_url(bad_url, resolve_dns=False)

    def test_rejects_embedded_credentials(self):
        with self.assertRaises(SSRFValidationError):
            validate_monitoring_url("https://admin:secret@example.com", resolve_dns=False)

    def test_rejects_local_and_internal_hostnames(self):
        for bad_url in [
            "http://localhost/admin",
            "http://api.localhost/",
            "http://printer.local/",
            "http://metadata.internal/",
        ]:
            with self.assertRaises(SSRFValidationError):
                validate_monitoring_url(bad_url, resolve_dns=False)

    def test_rejects_private_loopback_and_metadata_ip_literals(self):
        for bad_url in [
            "http://127.0.0.1:8000/",
            "http://[::1]/",
            "http://10.0.0.1/",
            "http://172.16.5.10/",
            "http://192.168.1.1/",
            "http://169.254.169.254/latest/meta-data/",
            "http://[::ffff:127.0.0.1]/",
        ]:
            with self.assertRaises(SSRFValidationError):
                validate_monitoring_url(bad_url, resolve_dns=False)

    @patch("apps.core.security.socket.getaddrinfo")
    def test_rejects_domain_resolving_to_private_ip(self, mock_getaddrinfo):
        mock_getaddrinfo.return_value = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80)),
        ]
        with self.assertRaises(SSRFValidationError):
            validate_monitoring_url("https://rebind.example.com")

    @patch("apps.core.security.socket.getaddrinfo")
    def test_rejects_unresolvable_hostname(self, mock_getaddrinfo):
        mock_getaddrinfo.side_effect = socket.gaierror("DNS failed")
        with self.assertRaises(SSRFValidationError):
            validate_monitoring_url("https://nonexistent.invalid")


class ErrorSanitizerTests(SimpleTestCase):
    def test_sanitizes_paths_and_credentials(self):
        raw = (
            "Failed reading /home/cpaneluser/app/config.py for "
            "https://dbuser:superpass@host.test with token=abc12345"
        )
        cleaned = sanitize_error_message(raw)
        self.assertNotIn("/home/cpaneluser", cleaned)
        self.assertNotIn("superpass", cleaned)
        self.assertNotIn("abc12345", cleaned)
        self.assertIn("[path]", cleaned)
        self.assertIn("[REDACTED]", cleaned)

    def test_truncates_long_messages(self):
        long_msg = "x" * 600
        cleaned = sanitize_error_message(long_msg, max_length=100)
        self.assertEqual(len(cleaned), 100)
        self.assertTrue(cleaned.endswith("..."))


class SecretMaskingTests(SimpleTestCase):
    def test_masks_sensitive_strings(self):
        self.assertEqual(mask_sensitive_value(""), "")
        self.assertEqual(mask_sensitive_value("abc"), "****")
        self.assertEqual(mask_sensitive_value("my-db-secret"), "my********et")
