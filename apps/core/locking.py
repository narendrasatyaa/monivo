"""Non-blocking advisory file lock for safe cPanel Cron Job execution."""
from __future__ import annotations

import fcntl
import logging
import os
from pathlib import Path
from types import TracebackType

from django.conf import settings

logger = logging.getLogger(__name__)


class CronLock:
    """Prevent overlapping Cron executions using POSIX fcntl.flock.

    Usage:
        with CronLock("check_websites") as lock:
            if not lock.acquired:
                return
            ...
    """

    def __init__(self, name: str, lock_dir: Path | None = None) -> None:
        safe_name = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in name)
        self.name = safe_name
        self.lock_dir = Path(lock_dir) if lock_dir is not None else Path(settings.MONITOR_LOCK_DIR)
        self.lock_path = self.lock_dir / f"{self.name}.lock"
        self._file = None
        self.acquired = False

    def __enter__(self) -> "CronLock":
        self.lock_dir.mkdir(parents=True, exist_ok=True)
        self._file = open(self.lock_path, "a+", encoding="utf-8")
        try:
            fcntl.flock(self._file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._file.seek(0)
            self._file.truncate()
            self._file.write(f"{os.getpid()}\n")
            self._file.flush()
            self.acquired = True
        except BlockingIOError:
            self.acquired = False
            self._file.close()
            self._file = None
            logger.warning("Cron lock '%s' is already held by another process.", self.name)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        if self._file is not None:
            try:
                if self.acquired:
                    fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
            finally:
                self._file.close()
                self._file = None
                self.acquired = False
