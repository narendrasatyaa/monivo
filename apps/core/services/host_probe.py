"""Safe, read-only host and cPanel account telemetry probes.

On cPanel / CloudLinux shared hosting, prioritizes per-account resource telemetry
via local `uapi` (ResourceUsage / Quota) and Linux cgroups so Disk, Memory, and
Process metrics match cPanel Statistics accurately instead of reporting the whole
shared physical node. On VPS / local dev, seamlessly falls back to standard OS probes.
"""
from __future__ import annotations

import json
import logging
import os
import platform
import re
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import django
from django.conf import settings
from django.db import DatabaseError, connection

from apps.core.security import sanitize_error_message

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DiskStats:
    total_gb: float
    used_gb: float
    available_gb: float
    usage_percent: float
    source: str = "host"


@dataclass(frozen=True)
class MemoryStats:
    total_gb: float
    used_gb: float
    available_gb: float
    usage_percent: float
    source: str = "host"

    @property
    def used_display(self) -> str:
        if self.used_gb < 1.0:
            return f"{round(self.used_gb * 1024, 1)} MB"
        return f"{self.used_gb} GB"


@dataclass(frozen=True)
class CpuLoadStats:
    load_1m: float
    load_5m: float
    load_15m: float
    cpu_count: int | None
    load_percent: float | None
    account_cpu_percent: float | None = None
    entry_processes_used: int | None = None
    entry_processes_max: int | None = None
    total_processes_used: int | None = None
    total_processes_max: int | None = None
    source: str = "host"


def format_uptime(seconds: int | None) -> str | None:
    """Format uptime seconds into a compact human-readable string like '3d 14h 22m'."""
    if seconds is None or seconds < 0:
        return None
    days, rem = divmod(int(seconds), 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    return " ".join(parts)


def _to_float(value: Any) -> float | None:
    if value is None or value == "" or str(value).lower() in ("unlimited", "infinity", "max"):
        return None
    try:
        num = float(value)
        return num if num >= 0 else None
    except (TypeError, ValueError):
        return None


def _run_uapi_json(module: str, func: str, timeout: float = 2.5) -> dict[str, Any] | None:
    """Invoke local cPanel UAPI CLI safely and return parsed JSON result dict."""
    uapi_bin = shutil.which("uapi")
    if not uapi_bin:
        return None
    try:
        proc = subprocess.run(
            [uapi_bin, "--output=json", module, func],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        payload = json.loads(proc.stdout)
        result = payload.get("result")
        if isinstance(result, dict) and result.get("status") == 1:
            return result
        return None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _collect_cpanel_uapi_metrics() -> dict[str, Any] | None:
    """Read cPanel account-level Disk, Memory, CPU, and Process usage via UAPI."""
    res_usage = _run_uapi_json("ResourceUsage", "get_usages")
    quota_info = _run_uapi_json("Quota", "get_quota_info")
    if res_usage is None and quota_info is None:
        return None

    parsed: dict[str, Any] = {
        "disk": None,
        "memory": None,
        "cpu_percent": None,
        "entry_processes": None,
        "total_processes": None,
    }

    gb = 1024**3
    items = (res_usage or {}).get("data") or []
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("id") or "").lower()
            desc = str(item.get("description") or "").lower()
            usage = _to_float(item.get("usage"))
            maximum = _to_float(item.get("maximum"))

            # Disk Usage (account quota in bytes)
            if item_id == "disk_usage" and usage is not None and maximum and maximum > 0:
                total_gb = round(maximum / gb, 2)
                used_gb = round(usage / gb, 2)
                avail_gb = round(max(maximum - usage, 0) / gb, 2)
                pct = round(min((usage / maximum) * 100, 100.0), 1)
                parsed["disk"] = DiskStats(
                    total_gb=total_gb,
                    used_gb=used_gb,
                    available_gb=avail_gb,
                    usage_percent=pct,
                    source="cpanel_quota",
                )
                continue

            # Physical Memory Usage (CloudLinux LVE pmem)
            if (
                item_id in ("lvepmem", "lve_pmem", "pmem", "physical_memory", "lve_mem")
                or ("physical memory" in desc)
            ) and usage is not None and maximum and maximum > 0:
                total_gb = round(maximum / gb, 2)
                used_gb = round(usage / gb, 2)
                avail_gb = round(max(maximum - usage, 0) / gb, 2)
                pct = round(min((usage / maximum) * 100, 100.0), 1)
                parsed["memory"] = MemoryStats(
                    total_gb=total_gb,
                    used_gb=used_gb,
                    available_gb=avail_gb,
                    usage_percent=pct,
                    source="cpanel_lve",
                )
                continue

            # Account CPU Usage (CloudLinux LVE CPU)
            if (item_id in ("lvecpu", "lve_cpu", "cpu_usage") or "cpu usage" in desc) and usage is not None:
                if maximum and maximum > 0:
                    parsed["cpu_percent"] = round(min((usage / maximum) * 100, 100.0), 1)
                else:
                    parsed["cpu_percent"] = round(min(usage, 100.0), 1)
                continue

            # Entry Processes (CloudLinux LVE EP)
            if (
                item_id in ("lveep", "lve_ep", "entry_processes")
                or "entry process" in desc
            ) and usage is not None and maximum and maximum > 0:
                parsed["entry_processes"] = (int(usage), int(maximum))
                continue

            # Number of Processes (CloudLinux LVE NPROC)
            if (
                item_id in ("lvenproc", "lve_nproc", "nproc", "lvemproc")
                or "number of process" in desc
            ) and usage is not None and maximum and maximum > 0:
                parsed["total_processes"] = (int(usage), int(maximum))
                continue

    # Fallback Disk from Quota.get_quota_info (in megabytes) if ResourceUsage lacked it
    if parsed["disk"] is None and isinstance((quota_info or {}).get("data"), dict):
        qdata = quota_info["data"]
        mb_used = _to_float(qdata.get("megabytes_used"))
        mb_limit = _to_float(qdata.get("megabyte_limit"))
        if mb_used is not None and mb_limit and mb_limit > 0:
            total_gb = round(mb_limit / 1024, 2)
            used_gb = round(mb_used / 1024, 2)
            avail_gb = round(max(mb_limit - mb_used, 0) / 1024, 2)
            pct = round(min((mb_used / mb_limit) * 100, 100.0), 1)
            parsed["disk"] = DiskStats(
                total_gb=total_gb,
                used_gb=used_gb,
                available_gb=avail_gb,
                usage_percent=pct,
                source="cpanel_quota",
            )

    return parsed


def _probe_memory_cgroup() -> MemoryStats | None:
    """Read container/account memory usage from Linux cgroup v2 or v1 when capped."""
    gb = 1024**3
    # cgroup v2
    cur_v2 = Path("/sys/fs/cgroup/memory.current")
    max_v2 = Path("/sys/fs/cgroup/memory.max")
    if cur_v2.is_file() and max_v2.is_file():
        try:
            max_raw = max_v2.read_text(encoding="utf-8").strip()
            if max_raw != "max":
                used_bytes = int(cur_v2.read_text(encoding="utf-8").strip())
                limit_bytes = int(max_raw)
                if 0 < limit_bytes < 10**15:
                    avail = max(limit_bytes - used_bytes, 0)
                    return MemoryStats(
                        total_gb=round(limit_bytes / gb, 2),
                        used_gb=round(used_bytes / gb, 2),
                        available_gb=round(avail / gb, 2),
                        usage_percent=round(min((used_bytes / limit_bytes) * 100, 100.0), 1),
                        source="cgroup",
                    )
        except (OSError, ValueError):
            pass

    # cgroup v1
    cur_v1 = Path("/sys/fs/cgroup/memory/memory.usage_in_bytes")
    max_v1 = Path("/sys/fs/cgroup/memory/memory.limit_in_bytes")
    if cur_v1.is_file() and max_v1.is_file():
        try:
            used_bytes = int(cur_v1.read_text(encoding="utf-8").strip())
            limit_bytes = int(max_v1.read_text(encoding="utf-8").strip())
            if 0 < limit_bytes < 10**15:
                avail = max(limit_bytes - used_bytes, 0)
                return MemoryStats(
                    total_gb=round(limit_bytes / gb, 2),
                    used_gb=round(used_bytes / gb, 2),
                    available_gb=round(avail / gb, 2),
                    usage_percent=round(min((used_bytes / limit_bytes) * 100, 100.0), 1),
                    source="cgroup",
                )
        except (OSError, ValueError):
            pass

    return None


def probe_disk_usage(path: Path | None = None, *, cpanel_data: dict[str, Any] | None = None) -> DiskStats | None:
    """Collect storage usage (cPanel account quota first, then host filesystem)."""
    if cpanel_data and cpanel_data.get("disk") is not None:
        return cpanel_data["disk"]

    target = path or settings.BASE_DIR
    try:
        usage = shutil.disk_usage(target)
        if usage.total <= 0:
            return None
        gb = 1024**3
        total_gb = round(usage.total / gb, 2)
        used_gb = round(usage.used / gb, 2)
        available_gb = round(usage.free / gb, 2)
        usage_percent = round((usage.used / usage.total) * 100, 1)
        return DiskStats(
            total_gb=total_gb,
            used_gb=used_gb,
            available_gb=available_gb,
            usage_percent=usage_percent,
            source="host",
        )
    except OSError:
        return None


def probe_cpu_load(*, cpanel_data: dict[str, Any] | None = None) -> CpuLoadStats | None:
    """Collect CPU load average plus cPanel LVE account CPU/process metrics when available."""
    try:
        load_1m, load_5m, load_15m = os.getloadavg()
        cpu_count = os.cpu_count()
        load_pct = None
        if cpu_count and cpu_count > 0:
            load_pct = round(min((load_1m / cpu_count) * 100, 100.0), 1)
    except (OSError, AttributeError):
        if not cpanel_data:
            return None
        load_1m = load_5m = load_15m = 0.0
        cpu_count = None
        load_pct = None

    acct_cpu = cpanel_data.get("cpu_percent") if cpanel_data else None
    ep = cpanel_data.get("entry_processes") if cpanel_data else None
    nproc = cpanel_data.get("total_processes") if cpanel_data else None
    source = "cpanel_lve" if (acct_cpu is not None or ep is not None or nproc is not None) else "host"

    return CpuLoadStats(
        load_1m=round(load_1m, 2),
        load_5m=round(load_5m, 2),
        load_15m=round(load_15m, 2),
        cpu_count=cpu_count,
        load_percent=load_pct,
        account_cpu_percent=acct_cpu,
        entry_processes_used=ep[0] if ep else None,
        entry_processes_max=ep[1] if ep else None,
        total_processes_used=nproc[0] if nproc else None,
        total_processes_max=nproc[1] if nproc else None,
        source=source,
    )


def _probe_memory_linux() -> MemoryStats | None:
    proc_meminfo = Path("/proc/meminfo")
    if not proc_meminfo.is_file():
        return None
    try:
        values_kb: dict[str, int] = {}
        for line in proc_meminfo.read_text(encoding="utf-8").splitlines():
            parts = line.split(":")
            if len(parts) != 2:
                continue
            key = parts[0].strip()
            match = re.search(r"(\d+)", parts[1])
            if match:
                values_kb[key] = int(match.group(1))
        total_kb = values_kb.get("MemTotal")
        if not total_kb or total_kb <= 0:
            return None
        available_kb = values_kb.get("MemAvailable")
        if available_kb is None:
            available_kb = (
                values_kb.get("MemFree", 0)
                + values_kb.get("Buffers", 0)
                + values_kb.get("Cached", 0)
            )
        used_kb = max(total_kb - available_kb, 0)
        gb = 1024**2
        return MemoryStats(
            total_gb=round(total_kb / gb, 2),
            used_gb=round(used_kb / gb, 2),
            available_gb=round(available_kb / gb, 2),
            usage_percent=round((used_kb / total_kb) * 100, 1),
            source="host",
        )
    except OSError:
        return None


def _probe_memory_macos() -> MemoryStats | None:
    try:
        total_proc = subprocess.run(
            ["sysctl", "-n", "hw.memsize"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        vm_proc = subprocess.run(
            ["vm_stat"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if total_proc.returncode != 0 or vm_proc.returncode != 0:
            return None

        total_bytes = int(total_proc.stdout.strip())
        if total_bytes <= 0:
            return None

        page_match = re.search(r"page size of (\d+) bytes", vm_proc.stdout)
        page_size = int(page_match.group(1)) if page_match else 4096

        stats: dict[str, int] = {}
        for line in vm_proc.stdout.splitlines():
            m = re.match(r"^([^:]+):\s+(\d+)\.", line.strip())
            if m:
                stats[m.group(1).strip()] = int(m.group(2))

        active = stats.get("Pages active", 0)
        wired = stats.get("Pages wired down", 0)
        compressed = stats.get("Pages occupied by compressor", 0)
        used_bytes = (active + wired + compressed) * page_size
        used_bytes = min(max(used_bytes, 0), total_bytes)
        available_bytes = max(total_bytes - used_bytes, 0)

        gb = 1024**3
        return MemoryStats(
            total_gb=round(total_bytes / gb, 2),
            used_gb=round(used_bytes / gb, 2),
            available_gb=round(available_bytes / gb, 2),
            usage_percent=round((used_bytes / total_bytes) * 100, 1),
            source="host",
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def probe_memory_usage(*, cpanel_data: dict[str, Any] | None = None) -> MemoryStats | None:
    """Collect RAM usage (cPanel LVE first, then Linux cgroup, then host OS)."""
    if cpanel_data and cpanel_data.get("memory") is not None:
        return cpanel_data["memory"]

    system = platform.system().lower()
    if system == "linux":
        cgroup_mem = _probe_memory_cgroup()
        if cgroup_mem is not None:
            return cgroup_mem
        return _probe_memory_linux()
    if system == "darwin":
        return _probe_memory_macos()
    return None


def probe_server_uptime_seconds() -> int | None:
    """Collect host uptime in seconds, returning None if restricted."""
    system = platform.system().lower()
    if system == "linux":
        proc_uptime = Path("/proc/uptime")
        try:
            raw = proc_uptime.read_text(encoding="utf-8").strip().split()[0]
            return int(float(raw))
        except (OSError, ValueError, IndexError):
            return None

    if system == "darwin":
        try:
            proc = subprocess.run(
                ["sysctl", "-n", "kern.boottime"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            if proc.returncode != 0:
                return None
            match = re.search(r"sec\s*=\s*(\d+)", proc.stdout)
            if not match:
                return None
            boot_ts = int(match.group(1))
            return max(int(time.time()) - boot_ts, 0)
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    return None


def probe_php_version() -> str | None:
    """Detect installed PHP CLI version if accessible on the host."""
    php_bin = shutil.which("php")
    if not php_bin:
        return None
    try:
        proc = subprocess.run(
            [php_bin, "-r", "echo PHP_VERSION;"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def probe_primary_database() -> dict[str, Any]:
    """Check primary Django database connectivity, latency, version, and size.

    Never exposes passwords, usernames, or internal connection strings.
    """
    db_conf = settings.DATABASES.get("default", {})
    engine_raw = db_conf.get("ENGINE", "")
    if "mysql" in engine_raw:
        engine_label = "MySQL / MariaDB"
    elif "postgresql" in engine_raw:
        engine_label = "PostgreSQL"
    elif "sqlite" in engine_raw:
        engine_label = "SQLite"
    else:
        engine_label = "Unknown"

    db_name = str(db_conf.get("NAME", "-"))
    start = time.monotonic()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
            latency_ms = round((time.monotonic() - start) * 1000, 1)

            db_version: str | None = None
            db_size_mb: float | None = None
            table_count: int | None = None

            if "mysql" in engine_raw:
                try:
                    cursor.execute("SELECT VERSION()")
                    row = cursor.fetchone()
                    if row and row[0]:
                        db_version = str(row[0])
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
                        db_size_mb = float(row[0]) if row[0] is not None else 0.0
                        table_count = int(row[1]) if row[1] is not None else 0
                except DatabaseError:
                    pass

        return {
            "status": "connected",
            "label": "Connected",
            "engine": engine_label,
            "version": db_version,
            "name": db_name,
            "latency_ms": latency_ms,
            "size_mb": db_size_mb,
            "table_count": table_count,
            "error": "",
        }
    except DatabaseError as exc:
        logger.error("Primary database probe failed: %s", sanitize_error_message(str(exc)))
        return {
            "status": "error",
            "label": "Connection Error",
            "engine": engine_label,
            "version": None,
            "name": db_name,
            "latency_ms": None,
            "size_mb": None,
            "table_count": None,
            "error": "Database connectivity check failed.",
        }


def collect_host_snapshot(disk_warning_percent: int = 85) -> dict[str, Any]:
    """Assemble a complete, safe live snapshot of host & cPanel account health."""
    cpanel_data = _collect_cpanel_uapi_metrics()
    is_cpanel = cpanel_data is not None

    disk = probe_disk_usage(cpanel_data=cpanel_data)
    memory = probe_memory_usage(cpanel_data=cpanel_data)
    cpu = probe_cpu_load(cpanel_data=cpanel_data)
    uptime_seconds = probe_server_uptime_seconds()

    disk_state = "neutral"
    if disk is not None:
        if disk.usage_percent >= max(disk_warning_percent + 8, 95):
            disk_state = "danger"
        elif disk.usage_percent >= disk_warning_percent:
            disk_state = "warning"
        else:
            disk_state = "success"

    memory_state = "neutral"
    if memory is not None:
        if memory.usage_percent >= 92:
            memory_state = "danger"
        elif memory.usage_percent >= 80:
            memory_state = "warning"
        else:
            memory_state = "success"

    # Evaluate CPU/Process health: on cPanel shared hosting, prioritize account LVE metrics
    # rather than triggering false warnings from other tenants' shared node CPU load.
    cpu_state = "neutral"
    if cpu is not None:
        if cpu.account_cpu_percent is not None:
            if cpu.account_cpu_percent >= 90:
                cpu_state = "danger"
            elif cpu.account_cpu_percent >= 75:
                cpu_state = "warning"
            else:
                cpu_state = "success"
        elif cpu.entry_processes_used is not None and cpu.entry_processes_max:
            ep_pct = (cpu.entry_processes_used / cpu.entry_processes_max) * 100
            if ep_pct >= 90:
                cpu_state = "danger"
            elif ep_pct >= 75:
                cpu_state = "warning"
            else:
                cpu_state = "success"
        elif cpu.load_percent is not None:
            if is_cpanel:
                # Shared node load is informational unless critically saturated
                cpu_state = "warning" if cpu.load_percent >= 95 else "success"
            elif cpu.load_percent >= 90:
                cpu_state = "danger"
            elif cpu.load_percent >= 70:
                cpu_state = "warning"
            else:
                cpu_state = "success"

    try:
        hostname = socket.gethostname()
    except OSError:
        hostname = None

    os_label = f"{platform.system()} {platform.release()} ({platform.machine()})"

    return {
        "is_cpanel": is_cpanel,
        "hostname": hostname,
        "os_info": os_label,
        "python_version": platform.python_version(),
        "django_version": django.get_version(),
        "php_version": probe_php_version(),
        "uptime_seconds": uptime_seconds,
        "uptime_display": format_uptime(uptime_seconds),
        "environment": getattr(settings, "MONITOR_ENVIRONMENT", "Local"),
        "timezone": getattr(settings, "TIME_ZONE", "UTC"),
        "disk": disk,
        "disk_state": disk_state,
        "memory": memory,
        "memory_state": memory_state,
        "cpu": cpu,
        "cpu_state": cpu_state,
    }
