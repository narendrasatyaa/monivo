"""Safe database monitoring service (never exposes credentials in DB, UI, or logs)."""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

import pymysql
from django.conf import settings
from django.db import DatabaseError, connections
from django.utils import timezone

from apps.core.security import sanitize_error_message
from apps.databases.models import DatabaseCheckLog, DatabaseConnection

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DatabaseCheckOutcome:
    log: DatabaseCheckLog
    is_connected: bool
    latency_ms: int | None
    database_size_mb: float | None
    error_message: str


def _check_django_alias(alias: str) -> tuple[bool, int | None, float | None, int | None, str, str]:
    """Check a configured Django database alias cleanly."""
    if alias not in settings.DATABASES:
        return False, None, None, None, "", f"Django database alias '{alias}' is not configured."

    conn = connections[alias]
    engine_raw = settings.DATABASES[alias].get("ENGINE", "")
    start = time.monotonic()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
            latency_ms = int((time.monotonic() - start) * 1000)

            version = ""
            size_mb: float | None = None
            table_count: int | None = None

            if "mysql" in engine_raw:
                try:
                    cursor.execute("SELECT VERSION()")
                    row = cursor.fetchone()
                    if row and row[0]:
                        version = str(row[0])[:100]
                except DatabaseError:
                    pass

                try:
                    cursor.execute(
                        """
                        SELECT
                            ROUND(SUM(data_length + index_length) / 1024 / 1024, 2) AS size_mb,
                            COUNT(*) AS table_count
                        FROM information_schema.TABLES
                        WHERE table_schema = DATABASE()
                        """
                    )
                    row = cursor.fetchone()
                    if row:
                        size_mb = float(row[0]) if row[0] is not None else 0.0
                        table_count = int(row[1]) if row[1] is not None else 0
                except DatabaseError:
                    pass

        return True, latency_ms, size_mb, table_count, version, ""
    except DatabaseError as exc:
        return False, None, None, None, "", sanitize_error_message(f"Database connection error: {exc}")


def _check_external_mysql(db_conn: DatabaseConnection) -> tuple[bool, int | None, float | None, int | None, str, str]:
    """Check an optional external MySQL/MariaDB database using credentials read strictly from .env."""
    prefix = (db_conn.credential_env_prefix or "").strip()
    if not prefix:
        return False, None, None, None, "", "External DB requires credential_env_prefix in .env."

    user = os.environ.get(f"{prefix}_USER", "")
    password = os.environ.get(f"{prefix}_PASSWORD", "")
    if not user:
        return False, None, None, None, "", f"Environment variable {prefix}_USER is not configured."

    start = time.monotonic()
    connection = None
    try:
        connection = pymysql.connect(
            host=db_conn.host or "127.0.0.1",
            port=int(db_conn.port or 3306),
            user=user,
            password=password,
            database=db_conn.database_name,
            connect_timeout=5,
            read_timeout=5,
            charset="utf8mb4",
        )
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
            latency_ms = int((time.monotonic() - start) * 1000)

            version = ""
            size_mb: float | None = None
            table_count: int | None = None

            try:
                cursor.execute("SELECT VERSION()")
                row = cursor.fetchone()
                if row and row[0]:
                    version = str(row[0])[:100]
            except pymysql.MySQLError:
                pass

            try:
                cursor.execute(
                    """
                    SELECT
                        ROUND(SUM(data_length + index_length) / 1024 / 1024, 2) AS size_mb,
                        COUNT(*) AS table_count
                    FROM information_schema.TABLES
                    WHERE table_schema = DATABASE()
                    """
                )
                row = cursor.fetchone()
                if row:
                    size_mb = float(row[0]) if row[0] is not None else 0.0
                    table_count = int(row[1]) if row[1] is not None else 0
            except pymysql.MySQLError:
                pass

        return True, latency_ms, size_mb, table_count, version, ""
    except pymysql.MySQLError as exc:
        return False, None, None, None, "", sanitize_error_message(f"MySQL error: {exc}")
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


def check_database_connection(
    db_conn: DatabaseConnection,
    *,
    notify: bool = True,
) -> DatabaseCheckOutcome:
    """Test connectivity for a DatabaseConnection, record history log, and sync incidents."""
    now = timezone.now()

    if db_conn.django_alias:
        is_connected, latency_ms, size_mb, table_count, version, error_msg = _check_django_alias(
            db_conn.django_alias
        )
    else:
        is_connected, latency_ms, size_mb, table_count, version, error_msg = _check_external_mysql(
            db_conn
        )

    log = DatabaseCheckLog.objects.create(
        database_connection=db_conn,
        is_connected=is_connected,
        latency_ms=latency_ms,
        database_size_mb=size_mb,
        error_message=error_msg,
        checked_at=now,
    )

    db_conn.current_status = (
        DatabaseConnection.Status.CONNECTED if is_connected else DatabaseConnection.Status.ERROR
    )
    db_conn.last_latency_ms = latency_ms
    if size_mb is not None:
        db_conn.database_size_mb = size_mb
    if table_count is not None:
        db_conn.table_count = table_count
    if version:
        db_conn.database_version = version
    db_conn.last_error_message = error_msg[:500]
    db_conn.last_checked_at = now
    if is_connected:
        db_conn.last_successful_connection_at = now

    db_conn.save(
        update_fields=[
            "current_status",
            "last_latency_ms",
            "database_size_mb",
            "table_count",
            "database_version",
            "last_error_message",
            "last_checked_at",
            "last_successful_connection_at",
            "updated_at",
        ]
    )

    if notify:
        from apps.incidents.services.manager import IncidentManager
        from apps.notifications.services.dispatcher import NotificationDispatcher

        dedup_key = f"database:{db_conn.pk}:connectivity"
        if not is_connected:
            incident, created = IncidentManager.record_incident(
                dedup_key=dedup_key,
                incident_type="db_failure",
                title=f"Database Connection Failure: {db_conn.name}",
                description=error_msg or "Unable to connect to monitored database.",
                severity="critical",
                server=db_conn.server,
                database_connection=db_conn,
            )
            if created:
                NotificationDispatcher.dispatch(
                    title=incident.title,
                    message=f"Database '{db_conn.name}' ({db_conn.database_name}) failed: {error_msg}",
                    event_type="db_error",
                    severity="danger",
                    incident=incident,
                )
        else:
            IncidentManager.resolve_by_dedup_key(
                dedup_key=dedup_key,
                resolution_note=f"Database connection restored ({latency_ms} ms).",
            )

    return DatabaseCheckOutcome(
        log=log,
        is_connected=is_connected,
        latency_ms=latency_ms,
        database_size_mb=size_mb,
        error_message=error_msg,
    )


def ensure_default_database_record() -> DatabaseConnection:
    """Auto-register the primary Django database connection record if absent."""
    existing = DatabaseConnection.objects.filter(django_alias="default").first()
    if existing is not None:
        return existing

    db_conf = settings.DATABASES.get("default", {})
    engine_raw = db_conf.get("ENGINE", "")
    if "postgresql" in engine_raw:
        engine = DatabaseConnection.Engine.POSTGRESQL
    elif "sqlite" in engine_raw:
        engine = DatabaseConnection.Engine.SQLITE
    else:
        engine = DatabaseConnection.Engine.MYSQL

    return DatabaseConnection.objects.create(
        name="Primary Application Database",
        django_alias="default",
        engine=engine,
        database_name=str(db_conf.get("NAME", "demohub_monitor")),
        host=str(db_conf.get("HOST", "127.0.0.1")),
        port=int(db_conf.get("PORT") or 3306),
        is_active=True,
    )


def check_all_databases(*, db_id: int | None = None) -> list[DatabaseCheckOutcome]:
    """Run connectivity checks across all active DatabaseConnection targets."""
    if db_id is None and not DatabaseConnection.objects.exists():
        ensure_default_database_record()

    qs = DatabaseConnection.objects.select_related("server").filter(is_active=True)
    if db_id is not None:
        qs = qs.filter(pk=db_id)

    return [check_database_connection(conn) for conn in qs]
